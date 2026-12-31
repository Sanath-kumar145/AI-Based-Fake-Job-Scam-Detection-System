"""Comprehensive isolated Pytest suite for Phase 3A job analysis APIs.

Uses an in-memory FakeDatabase (extending FakeCollection with find/delete_one)
so no real MongoDB Atlas cluster or external webpages are ever contacted.
"""

import copy
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from bson import ObjectId
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.analysis_model import (
    ANALYSES_COLLECTION,
    ANALYSIS_ENGINE_RULES,
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_HIGH_RISK,
    CLASSIFICATION_SUSPICIOUS,
)
from tests.test_auth import FakeCollection, FakeDatabase, _to_utc


class FakeDeleteResult:
    """Minimal stand-in for PyMongo DeleteResult."""

    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


def _matches_query(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    """Evaluate MongoDB query operators used across analyses/reports/notifications."""
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches_query(doc, clause) for clause in expected):
                return False
            continue

        actual = doc.get(key)
        if isinstance(expected, dict):
            if "$regex" in expected:
                flags = re.IGNORECASE if "i" in expected.get("$options", "") else 0
                if actual is None or re.search(expected["$regex"], str(actual), flags) is None:
                    return False
                continue
            for op, operand in expected.items():
                if op == "$gt":
                    if actual is None or not (_to_utc(actual) > _to_utc(operand)):
                        return False
                elif op == "$gte":
                    if actual is None or not (_to_utc(actual) >= _to_utc(operand)):
                        return False
                elif op == "$lt":
                    if actual is None or not (_to_utc(actual) < _to_utc(operand)):
                        return False
                else:
                    raise NotImplementedError(f"Unsupported operator: {op}")
        else:
            if actual != expected:
                return False
    return True


def _sort_key_value(val: Any) -> Any:
    if val is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return _to_utc(val)


class FakeCursor:
    """Chainable stand-in for PyMongo Cursor supporting sort/skip/limit."""

    def __init__(
        self,
        docs: list[dict[str, Any]],
        log: list[tuple[str, Any]] | None = None,
    ) -> None:
        self._docs = docs
        self._skip = 0
        self._limit: int | None = None
        self._log = log

    def sort(self, keys: list[tuple[str, int]] | str, direction: int = 1) -> "FakeCursor":
        spec = [(keys, direction)] if isinstance(keys, str) else list(keys)
        if self._log is not None:
            self._log.append(("sort", spec))
        for field, order in reversed(spec):
            reverse = order == -1
            self._docs.sort(
                key=lambda d, f=field: _sort_key_value(d.get(f)),
                reverse=reverse,
            )
        return self

    def skip(self, count: int) -> "FakeCursor":
        self._skip = max(0, int(count))
        if self._log is not None:
            self._log.append(("skip", self._skip))
        return self

    def limit(self, count: int) -> "FakeCursor":
        self._limit = max(0, int(count))
        if self._log is not None:
            self._log.append(("limit", self._limit))
        return self

    def __iter__(self):
        sliced = self._docs[self._skip :]
        if self._limit is not None and self._limit > 0:
            sliced = sliced[: self._limit]
        return iter(sliced)


def _eval_expr(doc: dict[str, Any], expr: Any) -> Any:
    if isinstance(expr, str) and expr.startswith("$"):
        return doc.get(expr[1:])
    if isinstance(expr, dict):
        if "$lt" in expr:
            a, b = (_eval_expr(doc, x) for x in expr["$lt"])
            return a is not None and a < b
        if "$gte" in expr:
            a, b = (_eval_expr(doc, x) for x in expr["$gte"])
            return a is not None and a >= b
        if "$and" in expr:
            return all(_eval_expr(doc, sub) for sub in expr["$and"])
        if "$cond" in expr:
            cond, yes_val, no_val = expr["$cond"]
            return _eval_expr(doc, yes_val) if _eval_expr(doc, cond) else _eval_expr(doc, no_val)
        raise NotImplementedError(f"Unsupported agg expression: {expr}")
    return expr


class AnalysisFakeCollection(FakeCollection):
    """Extends FakeCollection with FakeCursor, count_documents, aggregate, and delete_one."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.op_log: list[tuple[str, Any]] = []

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if _matches_query(doc, query):
                return copy.deepcopy(doc)
        return None

    def find(self, query: dict[str, Any]) -> FakeCursor:
        self.op_log.append(("find", copy.deepcopy(query)))
        matched = [copy.deepcopy(doc) for doc in self.docs if _matches_query(doc, query)]
        return FakeCursor(matched, log=self.op_log)

    def count_documents(self, query: dict[str, Any]) -> int:
        self.op_log.append(("count_documents", copy.deepcopy(query)))
        return sum(1 for doc in self.docs if _matches_query(doc, query))

    def aggregate(self, pipeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.op_log.append(("aggregate", copy.deepcopy(pipeline)))
        docs = [copy.deepcopy(d) for d in self.docs]
        for stage in pipeline:
            if "$match" in stage:
                docs = [d for d in docs if _matches_query(d, stage["$match"])]
            elif "$group" in stage:
                if not docs:
                    return []
                spec = stage["$group"]
                result: dict[str, Any] = {"_id": spec.get("_id")}
                for field, acc in spec.items():
                    if field == "_id":
                        continue
                    if "$sum" in acc:
                        result[field] = sum(_eval_expr(d, acc["$sum"]) for d in docs)
                    elif "$avg" in acc:
                        vals = [
                            _eval_expr(d, acc["$avg"])
                            for d in docs
                            if _eval_expr(d, acc["$avg"]) is not None
                        ]
                        result[field] = (sum(vals) / len(vals)) if vals else None
                return [result]
        return docs

    def delete_one(self, query: dict[str, Any]) -> FakeDeleteResult:
        for idx, doc in enumerate(self.docs):
            if _matches_query(doc, query):
                del self.docs[idx]
                return FakeDeleteResult(1)
        return FakeDeleteResult(0)


class AnalysisFakeDatabase(FakeDatabase):
    """FakeDatabase using AnalysisFakeCollection instances."""

    def __getitem__(self, name: str) -> AnalysisFakeCollection:
        if name not in self._collections:
            self._collections[name] = AnalysisFakeCollection(name)
        return self._collections[name]  # type: ignore[return-value]


@pytest.fixture
def fake_db() -> AnalysisFakeDatabase:
    return AnalysisFakeDatabase()


@pytest.fixture
def app(fake_db: AnalysisFakeDatabase) -> Flask:
    application = create_app("testing")
    application.extensions["mongo_db"] = fake_db
    application.extensions["mongo_state"] = "connected"
    ensure_mongo_indexes(fake_db, app=application)  # type: ignore[arg-type]
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def _register_and_login(
    client: FlaskClient, email: str, full_name: str = "Test User"
) -> tuple[str, dict[str, str]]:
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "phone": "9876543210",
            "password": "ExamplePassword123",
        },
    )
    assert reg.status_code == 201
    user_id = reg.get_json()["data"]["user"]["id"]
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "ExamplePassword123"},
    )
    assert login.status_code == 200
    token = login.get_json()["data"]["access_token"]
    return user_id, {"Authorization": f"Bearer {token}"}


def _high_risk_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "source_type": "text",
        "job_title": "Remote Data Entry Specialist",
        "company_name": "Apex Global Staffing",
        "website": "http://apex-careers-fast.xyz",
        "contact_email": "hr.apexglobal2026@gmail.com",
        "salary_range": "$55/hr guaranteed",
        "application_link": "https://bit.ly/apex-instant-hire",
        "job_description": (
            "Urgent hiring! No experience required and guaranteed employment. "
            "Pay a $150 registration fee and advance payment via crypto wallet or "
            "wire transfer. Immediate interview on Telegram only."
        ),
    }
    payload.update(overrides)
    return payload


def _genuine_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "source_type": "text",
        "job_title": "Frontend Software Engineer",
        "company_name": "Stripe Inc.",
        "website": "https://stripe.com/jobs",
        "contact_email": "recruiting@stripe.com",
        "salary_range": "$145,000 - $185,000/yr",
        "application_link": "https://stripe.com/jobs/listing/frontend",
        "job_description": (
            "Build accessible React and TypeScript interfaces for our dashboard team. "
            "Requirements: 3+ years experience with JavaScript, React, CSS, and automated testing."
        ),
    }
    payload.update(overrides)
    return payload


def _suspicious_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "source_type": "text",
        "job_title": "Customer Success Coordinator",
        "company_name": "BrightPath Consulting",
        "website": "https://brightpath-consulting.com",
        "contact_email": "brightpath.hr@gmail.com",
        "salary_range": "$60,000 - $72,000/yr",
        "application_link": "https://brightpath-consulting.com/careers",
        "job_description": (
            "Support small business clients via email and HubSpot. "
            "Urgent start! Small refundable deposit requested for badge issuance. "
            "Interview coordination may occur via WhatsApp."
        ),
    }
    payload.update(overrides)
    return payload


def test_analyses_indexes_created(fake_db: AnalysisFakeDatabase, app: Flask) -> None:
    """Required indexes exist on the analyses collection."""
    indexes = {idx["name"]: idx for idx in fake_db[ANALYSES_COLLECTION].indexes}
    assert indexes["idx_analyses_user_date"]["keys"] == [
        ("user_id", 1),
        ("analyzed_at", -1),
    ]
    assert indexes["idx_analyses_user_risk"]["keys"] == [
        ("user_id", 1),
        ("risk_score", 1),
    ]


def test_create_high_risk_text_analysis_and_persistence(
    client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """High-risk text analysis computes honest rules-only output and persists under JWT user."""
    user_id, headers = _register_and_login(client, "usera@example.com")
    resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_high_risk_payload(
            user_id="spoofed-user-id",
            risk_score=1,
            classification="Potentially Genuine",
            analysis_engine="fake-ml",
            model_version="v9.9",
        ),
    )

    assert resp.status_code == 201
    body = resp.get_json()
    assert body["success"] is True
    analysis = body["data"]["analysis"]

    assert analysis["source_type"] == "text"
    assert analysis["risk_score"] >= 70
    assert analysis["classification"] == CLASSIFICATION_HIGH_RISK
    assert analysis["analysis_engine"] == ANALYSIS_ENGINE_RULES
    assert analysis["model_version"] is None
    assert analysis["confidence"] is None
    assert analysis["ml_probability"] is None
    assert len(analysis["flagged_keywords"]) >= 4
    assert len(analysis["warnings"]) >= 3
    assert len(analysis["verification"]) == 4
    assert len(analysis["feature_breakdown"]) == 5
    assert analysis["reported"] is False
    assert "user_id" not in analysis

    stored = fake_db[ANALYSES_COLLECTION].find_one({"user_id": user_id})
    assert stored is not None
    assert stored["user_id"] == user_id
    assert stored["risk_score"] == analysis["risk_score"]
    assert stored["analysis_engine"] == ANALYSIS_ENGINE_RULES


def test_risk_classifications_genuine_and_suspicious(client: FlaskClient) -> None:
    """Genuine postings score <40 and suspicious postings score 40-69."""
    _uid, headers = _register_and_login(client, "tiers@example.com")

    gen_resp = client.post("/api/analyses", headers=headers, json=_genuine_payload())
    assert gen_resp.status_code == 201
    gen = gen_resp.get_json()["data"]["analysis"]
    assert gen["risk_score"] < 40
    assert gen["classification"] == CLASSIFICATION_GENUINE

    susp_resp = client.post("/api/analyses", headers=headers, json=_suspicious_payload())
    assert susp_resp.status_code == 201
    susp = susp_resp.get_json()["data"]["analysis"]
    assert 40 <= susp["risk_score"] < 70
    assert susp["classification"] == CLASSIFICATION_SUSPICIOUS


def test_create_url_metadata_analysis_does_not_fabricate_description(
    client: FlaskClient,
) -> None:
    """URL mode inspects metadata only, stores submitted URL, and keeps description empty."""
    _uid, headers = _register_and_login(client, "url@example.com")

    sus_url_resp = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "url",
            "job_url": "http://bit.ly/fake-fast-hire",
            "job_description": "should be ignored in url mode",
        },
    )
    assert sus_url_resp.status_code == 201
    sus_analysis = sus_url_resp.get_json()["data"]["analysis"]
    assert sus_analysis["source_type"] == "url"
    assert sus_analysis["job_url"] == "http://bit.ly/fake-fast-hire"
    assert sus_analysis["job_description"] == ""
    assert sus_analysis["risk_score"] >= 40
    assert sus_analysis["analysis_engine"] == ANALYSIS_ENGINE_RULES
    assert sus_analysis["model_version"] is None
    assert "no external webpage was fetched" in sus_analysis["summary"].lower()

    clean_url_resp = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "url",
            "job_url": "https://stripe.com/jobs/listing/engineer",
        },
    )
    assert clean_url_resp.status_code == 201
    clean_analysis = clean_url_resp.get_json()["data"]["analysis"]
    assert clean_analysis["risk_score"] < 40
    assert clean_analysis["classification"] == CLASSIFICATION_GENUINE


@pytest.mark.parametrize(
    "bad_payload",
    [
        {},
        {"source_type": "invalid"},
        {"source_type": "text", "company_name": "Only Company"},
        {"source_type": "url"},
        {"source_type": "url", "job_url": "javascript:alert(1)"},
        {"source_type": "url", "job_url": "ftp://example.com/job"},
        {"source_type": "url", "job_url": "not-a-url"},
        {"source_type": "url", "job_url": "https://example.com/" + "a" * 2050},
        {"source_type": "text", "job_title": "Valid", "website": "not-a-url"},
        {"source_type": "text", "job_title": "Valid", "application_link": "http://bad host.com"},
        {"source_type": "text", "job_title": "Valid", "contact_email": "not-an-email"},
        {"source_type": "text", "job_title": "x" * 201},
        {"source_type": "text", "job_title": "Valid", "job_description": "d" * 20_001},
    ],
)
def test_validation_rejects_bad_payloads(
    client: FlaskClient, bad_payload: dict[str, Any]
) -> None:
    """Malformed analysis payloads return 400 with consistent JSON error envelope."""
    _uid, headers = _register_and_login(client, "val@example.com")
    resp = client.post("/api/analyses", headers=headers, json=bad_payload)
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"] == "Bad Request"


def test_list_pagination_search_risk_and_date_filters(
    client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """GET /api/analyses supports pagination, search, risk tier, date filter, and summary."""
    _uid, headers = _register_and_login(client, "list@example.com")

    client.post("/api/analyses", headers=headers, json=_genuine_payload())
    client.post("/api/analyses", headers=headers, json=_suspicious_payload())
    client.post("/api/analyses", headers=headers, json=_high_risk_payload())

    # Backdate the genuine record to 20 days ago to verify days=7 filter.
    fake_db[ANALYSES_COLLECTION].update_one(
        {"company_name": "Stripe Inc."},
        {"$set": {"analyzed_at": datetime.now(timezone.utc) - timedelta(days=20)}},
    )

    # Full pagination check (limit=2)
    p1 = client.get("/api/analyses?page=1&limit=2", headers=headers)
    assert p1.status_code == 200
    data1 = p1.get_json()["data"]
    assert len(data1["items"]) == 2
    assert data1["pagination"] == {"page": 1, "limit": 2, "total": 3, "total_pages": 2}
    assert data1["summary"]["total"] == 3
    assert data1["summary"]["genuine"] == 1
    assert data1["summary"]["suspicious"] == 1
    assert data1["summary"]["high_risk"] == 1
    assert isinstance(data1["summary"]["avg_risk_score"], int)

    # Search filter
    q_resp = client.get("/api/analyses?q=brightpath", headers=headers)
    assert q_resp.status_code == 200
    assert len(q_resp.get_json()["data"]["items"]) == 1
    assert q_resp.get_json()["data"]["items"][0]["company_name"] == "BrightPath Consulting"

    # Risk filter
    r_resp = client.get("/api/analyses?risk=high", headers=headers)
    assert r_resp.status_code == 200
    items = r_resp.get_json()["data"]["items"]
    assert len(items) == 1 and items[0]["risk_score"] >= 70

    # Date filter (7 days excludes 20-day-old Stripe entry)
    d_resp = client.get("/api/analyses?days=7", headers=headers)
    assert d_resp.status_code == 200
    assert d_resp.get_json()["data"]["pagination"]["total"] == 2

    # Invalid query params
    assert client.get("/api/analyses?page=0", headers=headers).status_code == 400
    assert client.get("/api/analyses?limit=99", headers=headers).status_code == 400
    assert client.get("/api/analyses?risk=extreme", headers=headers).status_code == 400
    assert client.get("/api/analyses?days=5", headers=headers).status_code == 400


def test_get_delete_and_user_data_isolation(client: FlaskClient) -> None:
    """User B cannot list, retrieve, or delete User A's analysis (receives 404)."""
    _ua, headers_a = _register_and_login(client, "alice@example.com", "Alice")
    _ub, headers_b = _register_and_login(client, "bob@example.com", "Bob")

    created = client.post("/api/analyses", headers=headers_a, json=_genuine_payload())
    analysis_id = created.get_json()["data"]["analysis"]["id"]

    # User A can retrieve
    get_a = client.get(f"/api/analyses/{analysis_id}", headers=headers_a)
    assert get_a.status_code == 200
    assert get_a.get_json()["data"]["analysis"]["id"] == analysis_id

    # User B sees empty list and 404 on get/delete
    list_b = client.get("/api/analyses", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.get_json()["data"]["items"] == []
    assert list_b.get_json()["data"]["summary"]["total"] == 0

    assert client.get(f"/api/analyses/{analysis_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/analyses/{analysis_id}", headers=headers_b).status_code == 404

    # Invalid ID returns 404
    assert client.get("/api/analyses/not-an-object-id", headers=headers_a).status_code == 404
    assert client.delete("/api/analyses/not-an-object-id", headers=headers_a).status_code == 404

    # User A deletes own record -> subsequent get/delete return 404
    del_a = client.delete(f"/api/analyses/{analysis_id}", headers=headers_a)
    assert del_a.status_code == 200
    assert client.get(f"/api/analyses/{analysis_id}", headers=headers_a).status_code == 404
    assert client.delete(f"/api/analyses/{analysis_id}", headers=headers_a).status_code == 404


def test_unauthorized_requests_rejected(client: FlaskClient) -> None:
    """All /api/analyses endpoints require a valid Bearer JWT."""
    assert client.post("/api/analyses", json=_genuine_payload()).status_code == 401
    assert client.get("/api/analyses").status_code == 401
    assert client.get("/api/analyses/507f1f77bcf86cd799439011").status_code == 401
    assert client.delete("/api/analyses/507f1f77bcf86cd799439011").status_code == 401


def test_database_unavailable_returns_503(
    app: Flask, client: FlaskClient
) -> None:
    """When MongoDB is unavailable, analysis endpoints return 503 safely."""
    _uid, headers = _register_and_login(client, "dbdown@example.com")
    app.extensions["mongo_db"] = None

    # Auth middleware fails closed on blocklist check when DB is down (401);
    # test service layer directly with no DB to confirm 503 path as well.
    from app.services.analysis_service import create_analysis, list_analyses

    with app.app_context():
        create_res = create_analysis("507f1f77bcf86cd799439011", _genuine_payload())
        list_res = list_analyses("507f1f77bcf86cd799439011", {})
    assert create_res.status_code == 503
    assert list_res.status_code == 503


# ---------------------------------------------------------------------------
# Phase 3D.2 – Rules engine & URL validation regression tests
# ---------------------------------------------------------------------------


def _factor_score(analysis: dict[str, Any], factor_name: str) -> int:
    for item in analysis["feature_breakdown"]:
        if item["factor"] == factor_name:
            return int(item["score"])
    raise AssertionError(f"Factor not found: {factor_name}")


def _warning_titles(analysis: dict[str, Any]) -> set[str]:
    return {w["title"] for w in analysis["warnings"]}


def test_organizational_subdomain_and_trusted_ats_matching(client: FlaskClient) -> None:
    """Same organizational subdomains and trusted ATS links receive no mismatch penalty."""
    _uid, headers = _register_and_login(client, "domains@example.com")

    # 1. Organizational subdomain (company.com vs jobs.company.com)
    sub_resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(
            company_name="Company Inc.",
            website="https://company.com",
            application_link="https://jobs.company.com/roles/123",
            contact_email="recruiting@careers.company.com",
        ),
    )
    assert sub_resp.status_code == 201
    sub = sub_resp.get_json()["data"]["analysis"]
    assert _factor_score(sub, "URL & Domain Metadata") == 8
    assert _factor_score(sub, "Email Credibility") == 6
    assert "Application Link and Website Domain Mismatch" not in _warning_titles(sub)
    assert sub["risk_score"] == 5

    # 2. Multi-part public suffix organizational subdomain (co.uk)
    uk_resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(
            company_name="Acme UK Ltd",
            website="https://www.acme.co.uk",
            application_link="https://careers.acme.co.uk/apply",
            contact_email="talent@acme.co.uk",
        ),
    )
    assert uk_resp.status_code == 201
    uk = uk_resp.get_json()["data"]["analysis"]
    assert _factor_score(uk, "URL & Domain Metadata") == 8
    assert _factor_score(uk, "Email Credibility") == 6
    assert "Application Link and Website Domain Mismatch" not in _warning_titles(uk)

    # 3. Trusted ATS subdomain (boards.greenhouse.io, jobs.lever.co)
    for ats_link in (
        "https://boards.greenhouse.io/stripe/jobs/1234",
        "https://jobs.lever.co/stripe/frontend",
    ):
        ats_resp = client.post(
            "/api/analyses",
            headers=headers,
            json=_genuine_payload(application_link=ats_link),
        )
        assert ats_resp.status_code == 201
        ats = ats_resp.get_json()["data"]["analysis"]
        assert _factor_score(ats, "URL & Domain Metadata") == 8
        assert "Application Link and Website Domain Mismatch" not in _warning_titles(ats)
        assert ats["risk_score"] == 5


def test_unrelated_and_lookalike_ats_application_links_warn_without_fraud_label(
    client: FlaskClient,
) -> None:
    """Lookalike ATS and unrelated domains get a mismatch warning (+24 URL), not fraud."""
    _uid, headers = _register_and_login(client, "lookalike@example.com")

    for bad_app_link in (
        "https://fake-greenhouse.io/jobs/stripe",
        "https://greenhouse.io.evil.com/jobs/stripe",
        "https://unrelated-site.example/apply",
    ):
        resp = client.post(
            "/api/analyses",
            headers=headers,
            json=_genuine_payload(application_link=bad_app_link),
        )
        assert resp.status_code == 201
        analysis = resp.get_json()["data"]["analysis"]
        assert _factor_score(analysis, "URL & Domain Metadata") == 32
        assert analysis["risk_score"] == 10
        assert analysis["classification"] == CLASSIFICATION_GENUINE
        assert "Application Link and Website Domain Mismatch" in _warning_titles(analysis)


def test_tlds_do_not_falsely_escalate_and_zip_mov_have_no_penalty(
    client: FlaskClient,
) -> None:
    """Clean .zip/.mov have 0 penalty; clean .xyz adds supporting +18 only."""
    _uid, headers = _register_and_login(client, "tlds@example.com")

    for clean_tld_url in (
        "https://acme.zip/careers",
        "https://acme.mov/careers",
    ):
        resp = client.post(
            "/api/analyses",
            headers=headers,
            json={"source_type": "url", "job_url": clean_tld_url},
        )
        assert resp.status_code == 201
        data = resp.get_json()["data"]["analysis"]
        assert _factor_score(data, "URL & Domain Metadata") == 8
        assert data["risk_score"] == 10
        assert data["classification"] == CLASSIFICATION_GENUINE

    # Clean .xyz in URL-only mode stays Potentially Genuine (21/100)
    xyz_url = client.post(
        "/api/analyses",
        headers=headers,
        json={"source_type": "url", "job_url": "https://company.xyz/jobs"},
    )
    assert xyz_url.status_code == 201
    xyz_data = xyz_url.get_json()["data"]["analysis"]
    assert _factor_score(xyz_data, "URL & Domain Metadata") == 26
    assert xyz_data["risk_score"] == 21
    assert xyz_data["classification"] == CLASSIFICATION_GENUINE

    # Clean .xyz in text mode stays Potentially Genuine (9/100)
    xyz_text = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(
            website="https://company.xyz",
            application_link="https://careers.company.xyz/role",
            contact_email="hr@company.xyz",
        ),
    )
    assert xyz_text.status_code == 201
    xyz_t = xyz_text.get_json()["data"]["analysis"]
    assert _factor_score(xyz_t, "URL & Domain Metadata") == 26
    assert xyz_t["risk_score"] == 9
    assert xyz_t["classification"] == CLASSIFICATION_GENUINE


def test_punycode_standalone_warns_only_and_corroborated_adds_supporting_penalty(
    client: FlaskClient,
) -> None:
    """Standalone xn-- adds 0 risk penalty (low warning); mismatch + xn-- adds +20."""
    _uid, headers = _register_and_login(client, "puny@example.com")

    clean_puny = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(
            website="https://xn--mnchen-3ya.de",
            application_link="https://jobs.xn--mnchen-3ya.de/apply",
            contact_email="hr@xn--mnchen-3ya.de",
        ),
    )
    assert clean_puny.status_code == 201
    cp = clean_puny.get_json()["data"]["analysis"]
    assert _factor_score(cp, "URL & Domain Metadata") == 8
    assert cp["risk_score"] == 5
    assert cp["classification"] == CLASSIFICATION_GENUINE
    puny_warn = next(w for w in cp["warnings"] if w["title"] == "Internationalized / Punycode Domain")
    assert puny_warn["severity"] == "low"

    corroborated_puny = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(
            application_link="https://xn--pypal-4ve.com/apply",
        ),
    )
    assert corroborated_puny.status_code == 201
    mp = corroborated_puny.get_json()["data"]["analysis"]
    # 8 (https) + 24 (mismatch) + 20 (punycode supporting) = 52
    assert _factor_score(mp, "URL & Domain Metadata") == 52
    assert mp["risk_score"] == 15
    assert mp["classification"] == CLASSIFICATION_GENUINE
    puny_warn_2 = next(w for w in mp["warnings"] if w["title"] == "Internationalized / Punycode Domain")
    assert puny_warn_2["severity"] == "medium"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://bad..com/jobs",
        "https://-bad.com/jobs",
        "https://bad-.com/jobs",
        "https://bad.123/jobs",
        "https://bad./jobs",
    ],
)
def test_validate_url_rejects_malformed_hostnames(
    client: FlaskClient, bad_url: str
) -> None:
    _uid, headers = _register_and_login(client, "malformed@example.com")
    resp = client.post(
        "/api/analyses",
        headers=headers,
        json={"source_type": "url", "job_url": bad_url},
    )
    assert resp.status_code == 400


def test_validate_url_accepts_legitimate_long_tld(client: FlaskClient) -> None:
    _uid, headers = _register_and_login(client, "longtld@example.com")
    resp = client.post(
        "/api/analyses",
        headers=headers,
        json={"source_type": "url", "job_url": "https://careers.acme.technology/jobs/123"},
    )
    assert resp.status_code == 201
    assert resp.get_json()["data"]["analysis"]["classification"] == CLASSIFICATION_GENUINE


def test_urgency_deadlines_incomplete_info_and_salary_ambiguity(
    client: FlaskClient,
) -> None:
    """Ordinary deadlines and regional salaries stay clean; incomplete info adds 0 penalty."""
    _uid, headers = _register_and_login(client, "meta@example.com")

    # Ordinary hiring deadline + regional non-USD salary
    norm_resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(
            salary_range="₹12,00,000/yr",
            job_description=(
                "Build accessible React and TypeScript interfaces for our product team. "
                "Requirements: 3+ years experience with JavaScript and testing. "
                "Application deadline: January 30."
            ),
        ),
    )
    assert norm_resp.status_code == 201
    norm = norm_resp.get_json()["data"]["analysis"]
    assert norm["flagged_keywords"] == []
    assert _factor_score(norm, "Salary Anomaly Rules") == 10
    assert "Ambiguous Salary Format" not in _warning_titles(norm)
    assert "Incomplete / Unverified Job Information" not in _warning_titles(norm)

    # Observed fictional sparse example (rules-only: 15/100 with transparent warnings)
    obs_resp = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "text",
            "job_title": "data entry",
            "company_name": "xys",
            "website": "https://xys.com",
            "contact_email": "hr@xys.com",
            "salary_range": "10000",
            "application_link": "https://xys.carirresr",
            "job_description": "immediate joining",
        },
    )
    assert obs_resp.status_code == 201
    obs = obs_resp.get_json()["data"]["analysis"]
    assert _factor_score(obs, "Rule-Based Scam Keywords") == 6
    assert _factor_score(obs, "URL & Domain Metadata") == 32
    assert _factor_score(obs, "Email Credibility") == 6
    assert _factor_score(obs, "Salary Anomaly Rules") == 32
    assert _factor_score(obs, "Contact Channel Risk") == 10
    assert obs["risk_score"] == 15
    assert obs["classification"] == CLASSIFICATION_GENUINE
    titles = _warning_titles(obs)
    assert "Application Link and Website Domain Mismatch" in titles
    assert "Ambiguous Salary Format" in titles
    assert "Incomplete / Unverified Job Information" in titles
    incomplete_warn = next(
        w for w in obs["warnings"] if w["title"] == "Incomplete / Unverified Job Information"
    )
    assert "unverified evidence" in incomplete_warn["detail"].lower()


def test_high_risk_dual_url_and_unrealistic_promises_preserved(client: FlaskClient) -> None:
    """High-risk payment scam inspects both HTTP website and shortener app link."""
    _uid, headers = _register_and_login(client, "hr3d2@example.com")
    resp = client.post("/api/analyses", headers=headers, json=_high_risk_payload())
    assert resp.status_code == 201
    hr = resp.get_json()["data"]["analysis"]
    # Dual URL picks worst of http+xyz (12+30+18=60) and bit.ly (8+38=46) -> 60;
    # shortener does not double-count mismatch penalty, so rules total = 96.54 -> 97.
    assert _factor_score(hr, "URL & Domain Metadata") == 60
    assert hr["risk_score"] == 97
    assert hr["classification"] == CLASSIFICATION_HIGH_RISK
    https_check = next(v for v in hr["verification"] if v["label"] == "HTTPS Protocol")
    assert https_check["status"] == "fail"

    promise_resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_high_risk_payload(
            job_description=(
                "Easy money and unlimited income! Pay a registration fee via "
                "crypto wallet and contact us on Telegram immediately."
            )
        ),
    )
    assert promise_resp.status_code == 201
    pr = promise_resp.get_json()["data"]["analysis"]
    phrases = {kw["phrase"] for kw in pr["flagged_keywords"]}
    assert "easy money" in phrases
    assert "unlimited income" in phrases
    assert pr["classification"] == CLASSIFICATION_HIGH_RISK


# ---------------------------------------------------------------------------
# Phase 3D.3 – URL validation, IDNA normalization, shorteners & consistency
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://stripe.com\\@evil.com/jobs",
        "https://example.com/\x00jobs",
        "https://example.com/\x1fjobs",
        "https://example.com:0/jobs",
        "https://example.com:99999/jobs",
        "https://münchen..de/jobs",
        "https://.münchen.de/jobs",
    ],
)
def test_validate_url_rejects_backslashes_controls_and_invalid_ports(
    client: FlaskClient, bad_url: str
) -> None:
    _uid, headers = _register_and_login(client, "urlsec@example.com")
    resp = client.post(
        "/api/analyses",
        headers=headers,
        json={"source_type": "url", "job_url": bad_url},
    )
    assert resp.status_code == 400


def test_unicode_idn_normalized_to_punycode_with_low_warning_only(
    client: FlaskClient,
) -> None:
    """Raw Unicode IDN normalizes to ASCII punycode with low warning and 0 penalty."""
    _uid, headers = _register_and_login(client, "idn@example.com")
    resp = client.post(
        "/api/analyses",
        headers=headers,
        json={"source_type": "url", "job_url": "https://münchen.de/jobs"},
    )
    assert resp.status_code == 201
    analysis = resp.get_json()["data"]["analysis"]
    assert analysis["job_url"] == "https://xn--mnchen-3ya.de/jobs"
    assert _factor_score(analysis, "URL & Domain Metadata") == 8
    assert analysis["risk_score"] == 10
    assert analysis["classification"] == CLASSIFICATION_GENUINE
    warn = next(
        w for w in analysis["warnings"] if w["title"] == "Internationalized / Punycode Domain"
    )
    assert warn["severity"] == "low"


def test_non_standard_port_warns_without_increasing_score(client: FlaskClient) -> None:
    _uid, headers = _register_and_login(client, "port@example.com")
    resp = client.post(
        "/api/analyses",
        headers=headers,
        json={"source_type": "url", "job_url": "https://stripe.com:8443/jobs"},
    )
    assert resp.status_code == 201
    analysis = resp.get_json()["data"]["analysis"]
    assert _factor_score(analysis, "URL & Domain Metadata") == 8
    assert analysis["risk_score"] == 10
    warn = next(w for w in analysis["warnings"] if w["title"] == "Non-Standard Port in URL")
    assert warn["severity"] == "low"
    assert "8443" in warn["detail"]


def test_embedded_credentials_and_raw_ip_urls_still_analyzed_and_flagged(
    client: FlaskClient,
) -> None:
    _uid, headers = _register_and_login(client, "ipcreds@example.com")

    cred_resp = client.post(
        "/api/analyses",
        headers=headers,
        json={"source_type": "url", "job_url": "https://stripe.com:pass@evil.example/jobs"},
    )
    assert cred_resp.status_code == 201
    cred = cred_resp.get_json()["data"]["analysis"]
    assert _factor_score(cred, "URL & Domain Metadata") == 40
    short_check = next(v for v in cred["verification"] if v["label"] == "URL Shortener & TLD Check")
    assert short_check["status"] == "fail"

    ip_resp = client.post(
        "/api/analyses",
        headers=headers,
        json={"source_type": "url", "job_url": "http://203.0.113.10/apply"},
    )
    assert ip_resp.status_code == 201
    ip_data = ip_resp.get_json()["data"]["analysis"]
    # 12 (non-https) + 30 (http) + 36 (ip) = 78
    assert _factor_score(ip_data, "URL & Domain Metadata") == 78
    ip_check = next(v for v in ip_data["verification"] if v["label"] == "URL Shortener & TLD Check")
    assert ip_check["status"] == "fail"


def test_expanded_shorteners_subdomain_matching_and_lookalike_rejection(
    client: FlaskClient,
) -> None:
    _uid, headers = _register_and_login(client, "short@example.com")

    for short_url in (
        "https://ow.ly/abc12",
        "https://sub.bit.ly/abc12",
        "https://lnkd.in/abc12",
    ):
        resp = client.post(
            "/api/analyses",
            headers=headers,
            json={"source_type": "url", "job_url": short_url},
        )
        assert resp.status_code == 201
        data = resp.get_json()["data"]["analysis"]
        assert _factor_score(data, "URL & Domain Metadata") == 46

    for non_short_url in (
        "https://notbit.ly/abc12",
        "https://fake-ow.ly/abc12",
    ):
        resp = client.post(
            "/api/analyses",
            headers=headers,
            json={"source_type": "url", "job_url": non_short_url},
        )
        assert resp.status_code == 201
        data = resp.get_json()["data"]["analysis"]
        assert _factor_score(data, "URL & Domain Metadata") == 8


def test_job_url_mismatch_and_per_url_punycode_scoping(client: FlaskClient) -> None:
    """job_url is checked against website; punycode corroboration stays scoped per URL."""
    _uid, headers = _register_and_login(client, "crossurl@example.com")

    # 1. Text mode with matching website + application_link, but unrelated job_url
    mm_resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(job_url="https://unrelated.example/post"),
    )
    assert mm_resp.status_code == 201
    mm = mm_resp.get_json()["data"]["analysis"]
    assert _factor_score(mm, "URL & Domain Metadata") == 32
    assert "Job URL and Website Domain Mismatch" in _warning_titles(mm)

    # 2. Text mode with trusted ATS job_url -> no mismatch warning
    ats_resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(job_url="https://boards.greenhouse.io/stripe/jobs/123"),
    )
    assert ats_resp.status_code == 201
    ats = ats_resp.get_json()["data"]["analysis"]
    assert _factor_score(ats, "URL & Domain Metadata") == 8
    assert "Job URL and Website Domain Mismatch" not in _warning_titles(ats)

    # 3. Duplicate normalized URLs (www. vs bare) -> single clean score
    dup_resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(
            website="https://stripe.com/jobs",
            application_link="https://www.stripe.com/jobs",
        ),
    )
    assert dup_resp.status_code == 201
    assert _factor_score(dup_resp.get_json()["data"]["analysis"], "URL & Domain Metadata") == 8

    # 4. Clean punycode website + unrelated HTTP application_link:
    # HTTP belongs to application_link, NOT the punycode website -> NO +20 punycode penalty!
    iso_resp = client.post(
        "/api/analyses",
        headers=headers,
        json=_genuine_payload(
            website="https://xn--mnchen-3ya.de",
            application_link="http://unrelated.example/apply",
            contact_email="hr@xn--mnchen-3ya.de",
        ),
    )
    assert iso_resp.status_code == 201
    iso = iso_resp.get_json()["data"]["analysis"]
    # http (12+30=42) + mismatch (24) = 66 (no +20 punycode penalty!)
    assert _factor_score(iso, "URL & Domain Metadata") == 66
    puny_warn = next(
        w for w in iso["warnings"] if w["title"] == "Internationalized / Punycode Domain"
    )
    assert puny_warn["severity"] == "low"


# ---------------------------------------------------------------------------
# Phase 3D.4D – MongoDB pagination pushdown, tie-breaking & query tests
# ---------------------------------------------------------------------------


def test_analyses_pushdown_object_id_search_boundaries_and_tie_breaking(
    client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """Verify MongoDB pushdown ops, risk boundaries, ObjectId search, and stable sort."""
    user_id, headers = _register_and_login(client, "pushdown@example.com")
    same_ts = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
    col = fake_db[ANALYSES_COLLECTION]

    # Seed exact risk boundaries: 39 (genuine), 40 (suspicious), 69 (suspicious), 70 (high)
    seeded_ids: list[str] = []
    for score in (39, 40, 69, 70):
        res = col.insert_one(
            {
                "user_id": user_id,
                "source_type": "text",
                "job_title": f"Boundary Role {score}",
                "company_name": "Acme Corp",
                "contact_email": "hr@acme.com",
                "job_url": None,
                "risk_score": score,
                "classification": (
                    CLASSIFICATION_HIGH_RISK
                    if score >= 70
                    else (CLASSIFICATION_SUSPICIOUS if score >= 40 else CLASSIFICATION_GENUINE)
                ),
                "analyzed_at": same_ts,
                "created_at": same_ts,
                "updated_at": same_ts,
            }
        )
        seeded_ids.append(str(res.inserted_id))

    col.op_log.clear()
    page1 = client.get("/api/analyses?page=1&limit=2", headers=headers)
    assert page1.status_code == 200
    d1 = page1.get_json()["data"]
    assert d1["pagination"] == {"page": 1, "limit": 2, "total": 4, "total_pages": 2}
    assert d1["summary"] == {
        "total": 4,
        "genuine": 1,
        "suspicious": 2,
        "high_risk": 1,
        "avg_risk_score": round((39 + 40 + 69 + 70) / 4),
    }

    # Confirm actual MongoDB pushdown operations were invoked (no full-collection Python slice).
    ops = [name for name, _ in col.op_log]
    assert "count_documents" in ops
    assert "sort" in ops
    assert "skip" in ops
    assert "limit" in ops
    assert "aggregate" in ops
    sort_spec = next(arg for name, arg in col.op_log if name == "sort")
    assert sort_spec == [("analyzed_at", -1), ("_id", -1)]

    page2 = client.get("/api/analyses?page=2&limit=2", headers=headers)
    assert page2.status_code == 200
    ids_p1 = [i["id"] for i in d1["items"]]
    ids_p2 = [i["id"] for i in page2.get_json()["data"]["items"]]
    assert len(set(ids_p1) & set(ids_p2)) == 0
    assert ids_p1 + ids_p2 == list(reversed(seeded_ids))

    # Out-of-range page returns empty items with accurate metadata.
    oor = client.get("/api/analyses?page=5&limit=2", headers=headers).get_json()["data"]
    assert oor["items"] == []
    assert oor["pagination"] == {"page": 5, "limit": 2, "total": 4, "total_pages": 2}

    # Exact risk boundary checks.
    assert [
        i["risk_score"]
        for i in client.get("/api/analyses?risk=genuine", headers=headers).get_json()["data"]["items"]
    ] == [39]
    assert sorted(
        i["risk_score"]
        for i in client.get("/api/analyses?risk=suspicious", headers=headers).get_json()["data"]["items"]
    ) == [40, 69]
    assert [
        i["risk_score"]
        for i in client.get("/api/analyses?risk=high", headers=headers).get_json()["data"]["items"]
    ] == [70]

    # Exact ObjectId search.
    oid_resp = client.get(f"/api/analyses?q={seeded_ids[1]}", headers=headers)
    assert oid_resp.status_code == 200
    oid_items = oid_resp.get_json()["data"]["items"]
    assert len(oid_items) == 1 and oid_items[0]["id"] == seeded_ids[1]

    # Empty user sees total_pages=1 (preserves existing analyses contract).
    _u2, headers2 = _register_and_login(client, "emptyana@example.com")
    empty_data = client.get("/api/analyses", headers=headers2).get_json()["data"]
    assert empty_data["items"] == []
    assert empty_data["pagination"]["total"] == 0
    assert empty_data["pagination"]["total_pages"] == 1
    assert empty_data["summary"]["avg_risk_score"] == 0


def test_api_entities_parsing_compatibility_and_non_interference(
    client: FlaskClient,
) -> None:
    """POST /api/analyses preserves entities schema with improved parser outputs."""
    _uid, headers = _register_and_login(client, "parserapi@example.com")

    # 1. Description-only submission with labeled metadata and structured sections.
    desc_only = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "text",
            "job_description": (
                "Job Title: Full-Stack Engineer\n"
                "Company: Vertex Systems\n"
                "CTC: ₹8–12 LPA\n"
                "Employment: Full-Time\n"
                "Responsibilities:\n"
                "- Build REST APIs using Flask and MongoDB\n"
                "- Develop responsive React interfaces\n"
                "Requirements:\n"
                "- Minimum of 2 years experience with Python, React, and Go\n"
                "- Good teamwork and Google Workspace familiarity\n"
            ),
        },
    )
    assert desc_only.status_code == 201
    analysis = desc_only.get_json()["data"]["analysis"]
    # Form fields remain null/unchanged while entities carry parsed display values.
    assert analysis["job_title"] is None
    assert analysis["company_name"] is None
    assert analysis["salary_range"] is None
    entities = analysis["entities"]
    assert set(entities.keys()) == {
        "title",
        "company",
        "salary",
        "experience",
        "employment_type",
        "skills",
        "responsibilities",
    }
    assert entities["title"] == "Full-Stack Engineer"
    assert entities["company"] == "Vertex Systems"
    assert entities["salary"] == "₹8–12 LPA"
    assert entities["experience"] == "Minimum of 2 years"
    assert entities["employment_type"] == "Full-Time"
    assert set(entities["skills"]) == {"Python", "React", "Go"}
    assert len(entities["responsibilities"]) == 2

    # 2. URL mode returns empty text-derived entities even when description is sent.
    url_resp = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "url",
            "job_url": "https://stripe.com/jobs/listing/backend-engineer",
            "job_description": "Job Title: Python Engineer\nSalary: $150,000/yr",
        },
    )
    assert url_resp.status_code == 201
    url_entities = url_resp.get_json()["data"]["analysis"]["entities"]
    assert url_entities == {
        "title": None,
        "company": None,
        "salary": None,
        "experience": None,
        "employment_type": None,
        "skills": [],
        "responsibilities": [],
    }


def test_create_analysis_accepts_persists_and_validates_skills_and_experience(
    client: FlaskClient,
) -> None:
    _uid, headers = _register_and_login(client, "skills_exp@example.com")

    ok = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "text",
            "job_title": "Data Analyst",
            "required_skills": "SQL, Python, Tableau",
            "experience": "2-4 years",
            "job_description": "Analyze product metrics and build dashboards with SQL.",
        },
    )
    assert ok.status_code == 201
    created = ok.get_json()["data"]["analysis"]
    assert created["required_skills"] == "SQL, Python, Tableau"
    assert created["experience"] == "2-4 years"
    assert created["entities"]["experience"] == "2-4 years"
    assert created["entities"]["skills"][:3] == ["SQL", "Python", "Tableau"]

    too_long_skills = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "text",
            "job_title": "Data Analyst",
            "required_skills": "x" * 501,
        },
    )
    assert too_long_skills.status_code == 400

    too_long_exp = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "text",
            "job_title": "Data Analyst",
            "experience": "x" * 201,
        },
    )
    assert too_long_exp.status_code == 400
