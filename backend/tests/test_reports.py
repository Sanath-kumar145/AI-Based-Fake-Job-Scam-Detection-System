"""Comprehensive isolated Pytest suite for Phase 4A scam report APIs.

Uses an in-memory FakeDatabase so real MongoDB Atlas data is never touched.
"""

import copy
import re
from datetime import datetime, timezone
from typing import Any

import pytest
from bson import ObjectId
from flask import Flask
from flask.testing import FlaskClient
from pymongo.errors import DuplicateKeyError

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.analysis_model import ANALYSES_COLLECTION
from app.models.notification_model import (
    NOTIFICATION_TYPE_DANGER,
    NOTIFICATION_TYPE_INFO,
    NOTIFICATION_TYPE_SUCCESS,
    NOTIFICATIONS_COLLECTION,
)
from app.models.report_model import (
    REPORT_STATUS_CONFIRMED_SCAM,
    REPORT_STATUS_DISMISSED,
    REPORT_STATUS_PENDING,
    REPORT_STATUS_REVIEWED,
    REPORTS_COLLECTION,
)
from app.models.user_model import ROLE_ADMIN, USERS_COLLECTION
from tests.test_analyses import FakeCursor, _matches_query
from tests.test_auth import FakeCollection, FakeDatabase, FakeUpdateResult


class FakeDeleteResult:
    """Minimal stand-in for PyMongo DeleteResult."""

    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


def _matches_phase4_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    """Evaluate simple MongoDB query filters including $or, $regex, and $gt."""
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches_phase4_filter(doc, clause) for clause in expected):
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
                else:
                    raise NotImplementedError(f"Unsupported operator: {op}")
        else:
            if actual != expected:
                return False
    return True


class Phase4FakeCollection(FakeCollection):
    """FakeCollection supporting $or/$regex queries, partial unique indexes, and bulk ops."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self._partial_unique_indexes: list[tuple[list[str], dict[str, Any]]] = []
        self.op_log: list[tuple[str, Any]] = []

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        index_name = super().create_index(keys, **kwargs)
        if kwargs.get("unique") and len(keys) > 1:
            fields = [k for k, _ in keys]
            partial = kwargs.get("partialFilterExpression") or {}
            self._partial_unique_indexes.append((fields, partial))
        return index_name

    def _matches_partial(self, doc: dict[str, Any], partial: dict[str, Any]) -> bool:
        for field, cond in partial.items():
            val = doc.get(field)
            if isinstance(cond, dict) and cond.get("$type") == "string":
                if not isinstance(val, str):
                    return False
            elif val != cond:
                return False
        return True

    def _check_unique(self, doc: dict[str, Any], ignore_id: Any = None) -> None:
        super()._check_unique(doc, ignore_id=ignore_id)
        for fields, partial in self._partial_unique_indexes:
            if partial and not self._matches_partial(doc, partial):
                continue
            key_tuple = tuple(doc.get(f) for f in fields)
            for existing in self.docs:
                if ignore_id is not None and existing.get("_id") == ignore_id:
                    continue
                if partial and not self._matches_partial(existing, partial):
                    continue
                if tuple(existing.get(f) for f in fields) == key_tuple:
                    raise DuplicateKeyError(f"Duplicate compound key on {fields}")

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if _matches_query(doc, query):
                return copy.deepcopy(doc)
        return None

    def find(
        self,
        query: dict[str, Any],
        projection: dict[str, Any] | None = None,
    ) -> FakeCursor:
        self.op_log.append(("find", copy.deepcopy(query)))
        matched = [copy.deepcopy(doc) for doc in self.docs if _matches_query(doc, query)]
        if projection:
            include_keys = {k for k, v in projection.items() if v}
            if include_keys:
                matched = [
                    {k: v for k, v in doc.items() if k == "_id" or k in include_keys}
                    for doc in matched
                ]
        return FakeCursor(matched, log=self.op_log)

    def count_documents(self, query: dict[str, Any]) -> int:
        self.op_log.append(("count_documents", copy.deepcopy(query)))
        return sum(1 for doc in self.docs if _matches_query(doc, query))

    def update_one(self, query: dict[str, Any], update: dict[str, Any]) -> FakeUpdateResult:
        for doc in self.docs:
            if _matches_query(doc, query):
                modified = 0
                if "$set" in update:
                    candidate = copy.deepcopy(doc)
                    candidate.update(update["$set"])
                    self._check_unique(candidate, ignore_id=doc.get("_id"))
                    for k, v in update["$set"].items():
                        if doc.get(k) != v:
                            doc[k] = v
                            modified = 1
                return FakeUpdateResult(1, modified)
        return FakeUpdateResult(0, 0)

    def update_many(self, query: dict[str, Any], update: dict[str, Any]) -> FakeUpdateResult:
        matched = 0
        modified = 0
        for doc in self.docs:
            if _matches_query(doc, query):
                matched += 1
                if "$set" in update:
                    changed = False
                    for k, v in update["$set"].items():
                        if doc.get(k) != v:
                            doc[k] = v
                            changed = True
                    if changed:
                        modified += 1
        return FakeUpdateResult(matched, modified)

    def delete_one(self, query: dict[str, Any]) -> FakeDeleteResult:
        for idx, doc in enumerate(self.docs):
            if _matches_query(doc, query):
                del self.docs[idx]
                return FakeDeleteResult(1)
        return FakeDeleteResult(0)


class Phase4FakeDatabase(FakeDatabase):
    """FakeDatabase using Phase4FakeCollection instances."""

    def __getitem__(self, name: str) -> Phase4FakeCollection:
        if name not in self._collections:
            self._collections[name] = Phase4FakeCollection(name)
        return self._collections[name]  # type: ignore[return-value]


@pytest.fixture
def fake_db() -> Phase4FakeDatabase:
    return Phase4FakeDatabase()


@pytest.fixture
def app(fake_db: Phase4FakeDatabase) -> Flask:
    application = create_app("testing")
    application.extensions["mongo_db"] = fake_db
    application.extensions["mongo_state"] = "connected"
    ensure_mongo_indexes(fake_db, app=application)  # type: ignore[arg-type]
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def _register_and_login(
    client: FlaskClient,
    email: str,
    full_name: str = "Test User",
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


def _promote_to_admin(fake_db: Phase4FakeDatabase, user_id: str) -> None:
    fake_db[USERS_COLLECTION].update_one(
        {"_id": ObjectId(user_id)},
        {"$set": {"role": ROLE_ADMIN}},
    )


def _create_high_risk_analysis(client: FlaskClient, headers: dict[str, str]) -> dict[str, Any]:
    resp = client.post(
        "/api/analyses",
        headers=headers,
        json={
            "source_type": "text",
            "job_title": "Remote Data Entry Clerk",
            "company_name": "Apex Staffing Scam",
            "contact_email": "hr.apex2026@gmail.com",
            "salary_range": "$60/hr guaranteed",
            "job_description": (
                "Urgent hiring! Pay a $200 registration fee via wire transfer or crypto wallet. "
                "Immediate interview on Telegram only."
            ),
        },
    )
    assert resp.status_code == 201
    return resp.get_json()["data"]["analysis"]


def test_phase4_indexes_created(fake_db: Phase4FakeDatabase, app: Flask) -> None:
    del app
    report_indexes = {idx["name"] for idx in fake_db[REPORTS_COLLECTION].indexes}
    notif_indexes = {idx["name"] for idx in fake_db[NOTIFICATIONS_COLLECTION].indexes}

    assert "idx_reports_user_date" in report_indexes
    assert "idx_reports_status_date" in report_indexes
    assert "idx_reports_user_status_date" in report_indexes
    assert "idx_reports_date_id" in report_indexes
    assert "uniq_reports_user_analysis" in report_indexes
    assert "idx_notifications_user_date" in notif_indexes
    assert "idx_notifications_user_read_date" in notif_indexes


def test_high_risk_analysis_does_not_auto_create_notification(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_id, headers = _register_and_login(client, "alice@example.com", "Alice")
    _create_high_risk_analysis(client, headers)

    notifs = list(fake_db[NOTIFICATIONS_COLLECTION].find({"user_id": user_id}))
    assert notifs == []


def test_submit_report_linked_to_analysis_snapshots_and_notifies(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_id, headers = _register_and_login(client, "alice@example.com", "Alice Smith")
    analysis = _create_high_risk_analysis(client, headers)

    resp = client.post(
        "/api/reports",
        headers=headers,
        json={
            "analysis_id": analysis["id"],
            "reason": "Upfront payment / registration fee requested",
            "details": "They asked for $200 on Telegram.",
            # Client-supplied identity/admin fields must be ignored.
            "user_id": "attacker-id",
            "role": "admin",
            "reported_by": "Fake Reporter",
            "reporter_email": "fake@evil.com",
            "status": REPORT_STATUS_CONFIRMED_SCAM,
            "admin_notes": "Auto-confirmed",
            "risk_score": 1,
        },
    )
    assert resp.status_code == 201
    report = resp.get_json()["data"]["report"]

    assert report["analysis_id"] == analysis["id"]
    assert report["job_title"] == analysis["job_title"]
    assert report["company_name"] == analysis["company_name"]
    assert report["risk_score"] == analysis["risk_score"]
    assert report["status"] == REPORT_STATUS_PENDING
    assert report["admin_notes"] == ""
    assert "user_id" not in report
    assert "reported_by" not in report
    assert "reporter_email" not in report
    assert "reviewed_by" not in report

    # Analysis flag updated to reported=True.
    stored_analysis = fake_db[ANALYSES_COLLECTION].find_one({"_id": ObjectId(analysis["id"])})
    assert stored_analysis is not None
    assert stored_analysis["reported"] is True

    # Stored identity matches authenticated user, not client payload.
    stored_report = fake_db[REPORTS_COLLECTION].find_one({"_id": ObjectId(report["id"])})
    assert stored_report is not None
    assert stored_report["user_id"] == user_id
    assert stored_report["reported_by"] == "Alice Smith"
    assert stored_report["reporter_email"] == "alice@example.com"

    # Notification created automatically.
    notifs = list(fake_db[NOTIFICATIONS_COLLECTION].find({"user_id": user_id}))
    assert len(notifs) == 1
    assert notifs[0]["type"] == NOTIFICATION_TYPE_INFO
    assert notifs[0]["read"] is False
    assert notifs[0]["link"] == f"/results/{analysis['id']}"


def test_submit_standalone_reports_allowed_multiple_times(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_id, headers = _register_and_login(client, "bob@example.com", "Bob")

    for idx in range(2):
        resp = client.post(
            "/api/reports",
            headers=headers,
            json={
                "job_title": f"Suspicious Job {idx}",
                "company_name": "Shell Corp",
                "job_description": "Pay fee before onboarding.",
                "job_url": "https://example.com/scam-job",
                "reason": "Phishing URL or malicious redirect",
                "details": "Redirected to credential form.",
            },
        )
        assert resp.status_code == 201
        report = resp.get_json()["data"]["report"]
        assert report["analysis_id"] is None
        assert report["risk_score"] is None
        assert report["job_url"] == "https://example.com/scam-job"

    notifs = list(fake_db[NOTIFICATIONS_COLLECTION].find({"user_id": user_id}))
    assert len(notifs) == 2
    assert all(n["link"] is None for n in notifs)


def test_duplicate_report_for_same_analysis_returns_409(client: FlaskClient) -> None:
    _uid, headers = _register_and_login(client, "dup@example.com", "Dup User")
    analysis = _create_high_risk_analysis(client, headers)

    first = client.post(
        "/api/reports",
        headers=headers,
        json={"analysis_id": analysis["id"], "reason": "Registration fee"},
    )
    assert first.status_code == 201

    second = client.post(
        "/api/reports",
        headers=headers,
        json={"analysis_id": analysis["id"], "reason": "Reporting again"},
    )
    assert second.status_code == 409


def test_cannot_report_another_users_analysis(client: FlaskClient) -> None:
    _uid_a, headers_a = _register_and_login(client, "owner@example.com", "Owner")
    _uid_b, headers_b = _register_and_login(client, "other@example.com", "Other")
    analysis_a = _create_high_risk_analysis(client, headers_a)

    resp = client.post(
        "/api/reports",
        headers=headers_b,
        json={"analysis_id": analysis_a["id"], "reason": "Trying cross-user report"},
    )
    assert resp.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"job_title": "Missing reason"},
        {"reason": "Missing job title for standalone"},
        {"analysis_id": "not-an-object-id", "reason": "Bad analysis id"},
        {"job_title": "Bad URL", "job_url": "ftp://example.com/job", "reason": "Bad scheme"},
        {"job_title": "Space URL", "job_url": "https://example.com/bad url", "reason": "Bad URL"},
        {"job_title": "A" * 201, "reason": "Too long title"},
        {"job_title": "Valid", "reason": "R" * 251},
        {"job_title": "Valid", "reason": "Valid reason", "details": "D" * 2001},
    ],
)
def test_report_validation_rejects_invalid_payloads(
    client: FlaskClient, payload: dict[str, Any]
) -> None:
    _uid, headers = _register_and_login(client, "val@example.com", "Validator")
    resp = client.post("/api/reports", headers=headers, json=payload)
    assert resp.status_code == 400


def test_user_reports_list_filter_pagination_and_isolation(client: FlaskClient) -> None:
    _uid_a, headers_a = _register_and_login(client, "usera@example.com", "User A")
    _uid_b, headers_b = _register_and_login(client, "userb@example.com", "User B")

    rep_ids_a: list[str] = []
    for idx in range(3):
        r = client.post(
            "/api/reports",
            headers=headers_a,
            json={"job_title": f"A Job {idx}", "reason": "Fee requested"},
        )
        assert r.status_code == 201
        rep_ids_a.append(r.get_json()["data"]["report"]["id"])

    r_b = client.post(
        "/api/reports",
        headers=headers_b,
        json={"job_title": "B Job", "reason": "Impersonation"},
    )
    assert r_b.status_code == 201

    # User A pagination.
    list_a = client.get("/api/reports?page=1&limit=2", headers=headers_a)
    assert list_a.status_code == 200
    data_a = list_a.get_json()["data"]
    assert len(data_a["items"]) == 2
    assert data_a["pagination"] == {"page": 1, "limit": 2, "total": 3, "total_pages": 2}
    assert all(item["job_title"].startswith("A Job") for item in data_a["items"])

    # Invalid status filter returns 400.
    bad_status = client.get("/api/reports?status=pending", headers=headers_a)
    assert bad_status.status_code == 400

    # Cross-user single report fetch returns 404.
    assert client.get(f"/api/reports/{rep_ids_a[0]}", headers=headers_a).status_code == 200
    assert client.get(f"/api/reports/{rep_ids_a[0]}", headers=headers_b).status_code == 404
    assert client.get("/api/reports/invalid-id", headers=headers_a).status_code == 404


def test_reports_require_authentication(client: FlaskClient) -> None:
    assert client.post("/api/reports", json={"job_title": "X", "reason": "Y"}).status_code == 401
    assert client.get("/api/reports").status_code == 401
    assert client.get(f"/api/reports/{ObjectId()}").status_code == 401
    assert client.get("/api/admin/reports").status_code == 401
    assert client.patch(f"/api/admin/reports/{ObjectId()}", json={"status": "Reviewed"}).status_code == 401


def test_admin_endpoints_forbidden_for_regular_user(client: FlaskClient) -> None:
    _uid, headers = _register_and_login(client, "normal@example.com", "Normal")
    rep = client.post(
        "/api/reports",
        headers=headers,
        json={"job_title": "Test Job", "reason": "Spam"},
    )
    rep_id = rep.get_json()["data"]["report"]["id"]

    assert client.get("/api/admin/reports", headers=headers).status_code == 403
    assert (
        client.patch(
            f"/api/admin/reports/{rep_id}",
            headers=headers,
            json={"status": REPORT_STATUS_REVIEWED, "role": "admin"},
        ).status_code
        == 403
    )


def test_admin_queue_search_update_notifications_and_strict_analysis_ownership(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    admin_id, admin_headers = _register_and_login(client, "admin@example.com", "Admin")
    _promote_to_admin(fake_db, admin_id)

    user_id, user_headers = _register_and_login(client, "reporter@example.com", "Reporter One")
    analysis = _create_high_risk_analysis(client, user_headers)

    rep_resp = client.post(
        "/api/reports",
        headers=user_headers,
        json={
            "analysis_id": analysis["id"],
            "reason": "Upfront payment (crypto)",
            "details": "Asked to pay in USDT.",
        },
    )
    assert rep_resp.status_code == 201
    rep_id = rep_resp.get_json()["data"]["report"]["id"]

    # Admin strictly cannot open another user's protected analysis.
    assert client.get(f"/api/analyses/{analysis['id']}", headers=admin_headers).status_code == 404

    # Admin sees all reports including reporter identity and snapshotted details.
    admin_list = client.get("/api/admin/reports", headers=admin_headers)
    assert admin_list.status_code == 200
    items = admin_list.get_json()["data"]["items"]
    assert len(items) == 1
    assert items[0]["reported_by"] == "Reporter One"
    assert items[0]["reporter_email"] == "reporter@example.com"
    assert items[0]["job_title"] == analysis["job_title"]

    # Search with regex special characters safely matches literal text.
    search_resp = client.get("/api/admin/reports?q=(crypto)", headers=admin_headers)
    assert search_resp.status_code == 200
    assert len(search_resp.get_json()["data"]["items"]) == 1

    # Lowercase status rejected (Title Case required).
    bad_update = client.patch(
        f"/api/admin/reports/{rep_id}",
        headers=admin_headers,
        json={"status": "confirmed scam"},
    )
    assert bad_update.status_code == 400

    # Notes-only update does NOT trigger a status-change notification.
    notes_only = client.patch(
        f"/api/admin/reports/{rep_id}",
        headers=admin_headers,
        json={"admin_notes": "Investigating domain WHOIS."},
    )
    assert notes_only.status_code == 200
    assert len(list(fake_db[NOTIFICATIONS_COLLECTION].find({"user_id": user_id}))) == 1

    # Transition to Reviewed -> info notification.
    rev = client.patch(
        f"/api/admin/reports/{rep_id}",
        headers=admin_headers,
        json={"status": REPORT_STATUS_REVIEWED},
    )
    assert rev.status_code == 200
    assert rev.get_json()["data"]["report"]["reviewed_by"] == admin_id

    # Transition to Confirmed Scam -> danger notification.
    conf = client.patch(
        f"/api/admin/reports/{rep_id}",
        headers=admin_headers,
        json={
            "status": REPORT_STATUS_CONFIRMED_SCAM,
            "admin_notes": "Verified fraudulent payment instructions.",
        },
    )
    assert conf.status_code == 200
    updated_report = conf.get_json()["data"]["report"]
    assert updated_report["status"] == REPORT_STATUS_CONFIRMED_SCAM
    assert updated_report["admin_notes"] == "Verified fraudulent payment instructions."

    # Transition to Dismissed -> success notification.
    dism = client.patch(
        f"/api/admin/reports/{rep_id}",
        headers=admin_headers,
        json={"status": REPORT_STATUS_DISMISSED},
    )
    assert dism.status_code == 200

    notifs = list(fake_db[NOTIFICATIONS_COLLECTION].find({"user_id": user_id}))
    # 1 submission + 3 status transitions (Reviewed, Confirmed Scam, Dismissed).
    assert len(notifs) == 4
    types_seen = [n["type"] for n in notifs]
    assert NOTIFICATION_TYPE_INFO in types_seen
    assert NOTIFICATION_TYPE_DANGER in types_seen
    assert NOTIFICATION_TYPE_SUCCESS in types_seen


def test_reports_return_503_when_db_unavailable(app: Flask, client: FlaskClient) -> None:
    _uid, headers = _register_and_login(client, "dbdown@example.com", "DB Down")
    app.extensions["mongo_db"] = None
    app.extensions["mongo_state"] = "disconnected"

    # Auth middleware fails closed when blocklist DB is unavailable (401).
    resp = client.get("/api/reports", headers=headers)
    assert resp.status_code in {401, 503}


def test_update_nonexistent_or_invalid_admin_report_returns_404(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    admin_id, admin_headers = _register_and_login(client, "admin2@example.com", "Admin 2")
    _promote_to_admin(fake_db, admin_id)

    assert (
        client.patch(
            f"/api/admin/reports/{ObjectId()}",
            headers=admin_headers,
            json={"status": REPORT_STATUS_REVIEWED},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            "/api/admin/reports/bad-id",
            headers=admin_headers,
            json={"status": REPORT_STATUS_REVIEWED},
        ).status_code
        == 404
    )


def test_reports_pushdown_tie_breaking_and_admin_pagination(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    """Verify MongoDB pushdown, stable _id tie-breaking, and out-of-range pagination."""
    admin_id, admin_headers = _register_and_login(client, "admin_pd@example.com", "Admin PD")
    _promote_to_admin(fake_db, admin_id)
    user_id, user_headers = _register_and_login(client, "user_pd@example.com", "User PD")

    same_ts = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
    col = fake_db[REPORTS_COLLECTION]
    seeded_ids: list[str] = []
    for idx in range(4):
        res = col.insert_one(
            {
                "user_id": user_id,
                "analysis_id": None,
                "job_title": f"Tie Report {idx}",
                "company_name": "Acme Corp",
                "job_description": None,
                "job_url": None,
                "risk_score": None,
                "reported_by": "User PD",
                "reporter_email": "user_pd@example.com",
                "reason": "Fee requested",
                "details": "",
                "status": REPORT_STATUS_PENDING if idx % 2 == 0 else REPORT_STATUS_REVIEWED,
                "admin_notes": "",
                "reviewed_by": None,
                "reviewed_at": None,
                "submitted_at": same_ts,
                "updated_at": same_ts,
            }
        )
        seeded_ids.append(str(res.inserted_id))

    # User pagination + pushdown check
    col.op_log.clear()
    u_p1 = client.get("/api/reports?page=1&limit=2", headers=user_headers).get_json()["data"]
    u_p2 = client.get("/api/reports?page=2&limit=2", headers=user_headers).get_json()["data"]
    assert [i["id"] for i in u_p1["items"]] + [i["id"] for i in u_p2["items"]] == list(
        reversed(seeded_ids)
    )
    ops = [name for name, _ in col.op_log]
    assert "count_documents" in ops and "sort" in ops and "skip" in ops and "limit" in ops
    assert next(arg for name, arg in col.op_log if name == "sort") == [
        ("submitted_at", -1),
        ("_id", -1),
    ]

    # User status filter + out-of-range page
    u_pend = client.get("/api/reports?status=Pending", headers=user_headers).get_json()["data"]
    assert u_pend["pagination"]["total"] == 2
    assert all(i["status"] == REPORT_STATUS_PENDING for i in u_pend["items"])
    u_oor = client.get("/api/reports?page=9&limit=2", headers=user_headers).get_json()["data"]
    assert u_oor["items"] == []
    assert u_oor["pagination"] == {"page": 9, "limit": 2, "total": 4, "total_pages": 2}

    # Admin multi-page pagination + pushdown check
    col.op_log.clear()
    a_p2 = client.get("/api/admin/reports?page=2&limit=2", headers=admin_headers).get_json()["data"]
    assert [i["id"] for i in a_p2["items"]] == [seeded_ids[1], seeded_ids[0]]
    assert a_p2["pagination"] == {"page": 2, "limit": 2, "total": 4, "total_pages": 2}
    admin_ops = [name for name, _ in col.op_log]
    assert "count_documents" in admin_ops and "sort" in admin_ops and "skip" in admin_ops and "limit" in admin_ops
