"""Comprehensive isolated Pytest suite for Phase 4F-A backend admin APIs.

Uses an in-memory AdminFakeDatabase supporting MongoDB aggregation stages
($match, $unwind, $group, $sort, $limit, $dateToString, $toLower, $eq, $in)
so real MongoDB Atlas data is never touched.
"""

import copy
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from bson import ObjectId
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.analysis_model import ANALYSES_COLLECTION
from app.models.report_model import (
    REPORT_STATUS_CONFIRMED_SCAM,
    REPORT_STATUS_DISMISSED,
    REPORT_STATUS_PENDING,
    REPORT_STATUS_REVIEWED,
    REPORTS_COLLECTION,
)
from app.models.user_model import ROLE_ADMIN, USERS_COLLECTION
from tests.test_analyses import FakeCursor, _matches_query
from tests.test_auth import FakeDatabase, FakeUpdateResult, _to_utc
from tests.test_reports import Phase4FakeCollection


def _matches_admin_query(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, expected in query.items():
        if isinstance(expected, dict) and "$in" in expected:
            if doc.get(key) not in expected["$in"]:
                return False
            continue
        if not _matches_query(doc, {key: expected}):
            return False
    return True


def _eval_admin_expr(doc: dict[str, Any], expr: Any) -> Any:
    if isinstance(expr, str) and expr.startswith("$"):
        parts = expr[1:].split(".")
        val: Any = doc
        for part in parts:
            if isinstance(val, dict):
                val = val.get(part)
            else:
                return None
        return val
    if isinstance(expr, dict):
        if "$lt" in expr:
            a, b = (_eval_admin_expr(doc, x) for x in expr["$lt"])
            return a is not None and a < b
        if "$gte" in expr:
            a, b = (_eval_admin_expr(doc, x) for x in expr["$gte"])
            return a is not None and a >= b
        if "$eq" in expr:
            a, b = (_eval_admin_expr(doc, x) for x in expr["$eq"])
            return a == b
        if "$and" in expr:
            return all(_eval_admin_expr(doc, sub) for sub in expr["$and"])
        if "$cond" in expr:
            cond, yes_val, no_val = expr["$cond"]
            return (
                _eval_admin_expr(doc, yes_val)
                if _eval_admin_expr(doc, cond)
                else _eval_admin_expr(doc, no_val)
            )
        if "$toLower" in expr:
            raw = _eval_admin_expr(doc, expr["$toLower"])
            return str(raw).lower() if raw is not None else None
        if "$dateToString" in expr:
            spec = expr["$dateToString"]
            dt = _eval_admin_expr(doc, spec["date"])
            if isinstance(dt, datetime):
                dt = _to_utc(dt)
                return dt.strftime(spec["format"])
            return None
        raise NotImplementedError(f"Unsupported admin agg expr: {expr}")
    return expr


class AdminFakeCollection(Phase4FakeCollection):
    """Extends Phase4FakeCollection with $inc and aggregation pipeline support."""

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if _matches_admin_query(doc, query):
                return copy.deepcopy(doc)
        return None

    def find(self, query: dict[str, Any]) -> FakeCursor:
        self.op_log.append(("find", copy.deepcopy(query)))
        matched = [
            copy.deepcopy(doc) for doc in self.docs if _matches_admin_query(doc, query)
        ]
        return FakeCursor(matched, log=self.op_log)

    def count_documents(self, query: dict[str, Any]) -> int:
        self.op_log.append(("count_documents", copy.deepcopy(query)))
        return sum(1 for doc in self.docs if _matches_admin_query(doc, query))

    def update_one(self, query: dict[str, Any], update: dict[str, Any]) -> FakeUpdateResult:
        for doc in self.docs:
            if _matches_admin_query(doc, query):
                candidate = copy.deepcopy(doc)
                if "$set" in update:
                    candidate.update(copy.deepcopy(update["$set"]))
                if "$inc" in update:
                    for field, delta in update["$inc"].items():
                        current = candidate.get(field, 0)
                        if current is None:
                            current = 0
                        candidate[field] = current + delta
                self._check_unique(candidate, ignore_id=doc.get("_id"))
                doc.clear()
                doc.update(candidate)
                return FakeUpdateResult(1, 1)
        return FakeUpdateResult(0, 0)

    def aggregate(self, pipeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.op_log.append(("aggregate", copy.deepcopy(pipeline)))
        docs = [copy.deepcopy(d) for d in self.docs]
        for stage in pipeline:
            if "$match" in stage:
                docs = [d for d in docs if _matches_admin_query(d, stage["$match"])]
            elif "$unwind" in stage:
                field_path = stage["$unwind"]
                assert isinstance(field_path, str) and field_path.startswith("$")
                field_name = field_path[1:]
                unwound: list[dict[str, Any]] = []
                for d in docs:
                    items = d.get(field_name)
                    if isinstance(items, list):
                        for item in items:
                            cloned = copy.deepcopy(d)
                            cloned[field_name] = item
                            unwound.append(cloned)
                docs = unwound
            elif "$group" in stage:
                spec = stage["$group"]
                id_expr = spec.get("_id")
                buckets: dict[Any, list[dict[str, Any]]] = defaultdict(list)
                for d in docs:
                    key = None if id_expr is None else _eval_admin_expr(d, id_expr)
                    buckets[key].append(d)
                grouped: list[dict[str, Any]] = []
                for key, group_docs in buckets.items():
                    row: dict[str, Any] = {"_id": key}
                    for out_field, acc in spec.items():
                        if out_field == "_id":
                            continue
                        if "$sum" in acc:
                            row[out_field] = sum(
                                _eval_admin_expr(gd, acc["$sum"]) for gd in group_docs
                            )
                        elif "$avg" in acc:
                            vals = [
                                _eval_admin_expr(gd, acc["$avg"])
                                for gd in group_docs
                                if _eval_admin_expr(gd, acc["$avg"]) is not None
                            ]
                            row[out_field] = (sum(vals) / len(vals)) if vals else None
                    grouped.append(row)
                docs = grouped
            elif "$sort" in stage:
                sort_spec = stage["$sort"]
                for field, direction in reversed(list(sort_spec.items())):
                    docs.sort(
                        key=lambda d, f=field: (
                            d.get(f) is None,
                            str(d.get(f)) if not isinstance(d.get(f), (int, float)) else d.get(f),
                        ),
                        reverse=(direction == -1),
                    )
            elif "$limit" in stage:
                docs = docs[: int(stage["$limit"])]
            else:
                raise NotImplementedError(f"Unsupported agg stage: {stage}")
        return docs


class AdminFakeDatabase(FakeDatabase):
    def __getitem__(self, name: str) -> AdminFakeCollection:
        if name not in self._collections:
            self._collections[name] = AdminFakeCollection(name)
        return self._collections[name]  # type: ignore[return-value]


@pytest.fixture
def fake_db() -> AdminFakeDatabase:
    return AdminFakeDatabase()


@pytest.fixture
def app(fake_db: AdminFakeDatabase) -> Flask:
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


def _promote_admin(fake_db: AdminFakeDatabase, user_id: str) -> None:
    fake_db[USERS_COLLECTION].update_one(
        {"_id": ObjectId(user_id)},
        {"$set": {"role": ROLE_ADMIN}},
    )


def test_admin_endpoints_require_auth_and_admin_role(
    client: FlaskClient, fake_db: AdminFakeDatabase
) -> None:
    del fake_db
    # Unauthenticated -> 401
    assert client.get("/api/admin/analytics/overview").status_code == 401
    assert client.get("/api/admin/users").status_code == 401
    assert (
        client.patch(
            f"/api/admin/users/{ObjectId()}/status",
            json={"is_active": False},
        ).status_code
        == 401
    )
    assert client.get("/api/admin/model-evaluation").status_code == 401

    # Normal user -> 403
    _uid, user_headers = _register_and_login(client, "member@example.com", "Member")
    assert client.get("/api/admin/analytics/overview", headers=user_headers).status_code == 403
    assert client.get("/api/admin/users", headers=user_headers).status_code == 403
    assert (
        client.patch(
            f"/api/admin/users/{ObjectId()}/status",
            headers=user_headers,
            json={"is_active": False},
        ).status_code
        == 403
    )
    assert client.get("/api/admin/model-evaluation", headers=user_headers).status_code == 403


def test_overview_empty_database_and_validation(
    client: FlaskClient, fake_db: AdminFakeDatabase
) -> None:
    admin_id, admin_headers = _register_and_login(client, "admin_empty@example.com", "Admin")
    _promote_admin(fake_db, admin_id)

    resp = client.get("/api/admin/analytics/overview", headers=admin_headers)
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["days"] == 14
    assert data["scans"] == {
        "total": 0,
        "genuine": 0,
        "suspicious": 0,
        "high_risk": 0,
        "avg_risk_score": 0,
        "recent_window_total": 0,
        "previous_window_total": 0,
        "change_pct": 0.0,
    }
    assert data["reports"] == {
        "total": 0,
        "pending": 0,
        "reviewed": 0,
        "confirmed_scam": 0,
        "dismissed": 0,
    }
    assert data["users"] == {"total": 1, "active": 1, "inactive": 0}
    assert len(data["trend"]) == 14
    assert all(
        row["genuine"] == 0 and row["suspicious"] == 0 and row["high_risk"] == 0
        for row in data["trend"]
    )
    assert data["top_keywords"] == []

    # Invalid days parameter
    assert client.get("/api/admin/analytics/overview?days=0", headers=admin_headers).status_code == 400
    assert client.get("/api/admin/analytics/overview?days=91", headers=admin_headers).status_code == 400
    assert client.get("/api/admin/analytics/overview?days=abc", headers=admin_headers).status_code == 400


def test_overview_aggregations_boundaries_trend_keywords_and_reports(
    client: FlaskClient, fake_db: AdminFakeDatabase
) -> None:
    admin_id, admin_headers = _register_and_login(client, "admin_agg@example.com", "Admin Agg")
    _promote_admin(fake_db, admin_id)
    user_a, _ = _register_and_login(client, "agg_a@example.com", "User A")
    user_b, _ = _register_and_login(client, "agg_b@example.com", "User B")
    fake_db[USERS_COLLECTION].update_one(
        {"_id": ObjectId(user_b)}, {"$set": {"is_active": False}}
    )

    now = datetime.now(timezone.utc)
    today = now.replace(hour=12, minute=0, second=0, microsecond=0)
    prev_window_day = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=10)

    # 3 recent scans in 7-day window (39=genuine, 40=suspicious, 70=high_risk)
    # 2 previous scans in prior 7-day window (69=suspicious, 85=high_risk)
    analyses = fake_db[ANALYSES_COLLECTION]
    for uid, score, ts, kws in [
        (user_a, 39, today, []),
        (user_a, 40, today, [{"phrase": "Telegram"}]),
        (user_a, 70, today - timedelta(days=2), [{"phrase": "registration fee"}, {"phrase": "telegram"}]),
        (user_b, 69, prev_window_day, [{"phrase": "Registration Fee"}]),
        (user_b, 85, prev_window_day - timedelta(days=1), [{"phrase": "registration fee"}]),
    ]:
        analyses.insert_one(
            {
                "user_id": uid,
                "job_description": "PRIVATE_DESC_MUST_NOT_LEAK",
                "risk_score": score,
                "flagged_keywords": kws,
                "analyzed_at": ts,
                "created_at": ts,
                "updated_at": ts,
            }
        )

    # Seed reports across all 4 statuses
    reports = fake_db[REPORTS_COLLECTION]
    for status in (
        REPORT_STATUS_PENDING,
        REPORT_STATUS_PENDING,
        REPORT_STATUS_REVIEWED,
        REPORT_STATUS_CONFIRMED_SCAM,
        REPORT_STATUS_DISMISSED,
    ):
        reports.insert_one(
            {
                "user_id": user_a,
                "status": status,
                "submitted_at": today,
                "updated_at": today,
            }
        )

    resp = client.get("/api/admin/analytics/overview?days=7", headers=admin_headers)
    assert resp.status_code == 200
    raw_text = resp.get_data(as_text=True)
    assert "PRIVATE_DESC_MUST_NOT_LEAK" not in raw_text
    assert "agg_a@example.com" not in raw_text

    data = resp.get_json()["data"]
    assert data["days"] == 7
    assert data["scans"] == {
        "total": 5,
        "genuine": 1,
        "suspicious": 2,
        "high_risk": 2,
        "avg_risk_score": round((39 + 40 + 70 + 69 + 85) / 5),
        "recent_window_total": 3,
        "previous_window_total": 2,
        "change_pct": 50.0,
    }
    assert data["reports"] == {
        "total": 5,
        "pending": 2,
        "reviewed": 1,
        "confirmed_scam": 1,
        "dismissed": 1,
    }
    assert data["users"] == {"total": 3, "active": 2, "inactive": 1}
    assert len(data["trend"]) == 7
    assert data["trend"][-1] == {
        "date": today.strftime("%Y-%m-%d"),
        "genuine": 1,
        "suspicious": 1,
        "high_risk": 0,
    }
    assert data["top_keywords"][0] == {"keyword": "registration fee", "count": 3}
    assert data["top_keywords"][1] == {"keyword": "telegram", "count": 2}


def test_admin_users_list_search_pagination_and_sensitive_field_exclusion(
    client: FlaskClient, fake_db: AdminFakeDatabase
) -> None:
    admin_id, admin_headers = _register_and_login(client, "admin_u@example.com", "Admin U")
    _promote_admin(fake_db, admin_id)
    user_a, _ = _register_and_login(client, "alice.smith@example.com", "Alice Smith")
    _user_b, _ = _register_and_login(client, "bob.jones@example.com", "Bob Jones")

    # Add Google metadata to verify google_sub is never returned.
    fake_db[USERS_COLLECTION].update_one(
        {"_id": ObjectId(user_a)},
        {"$set": {"google_sub": "secret-google-sub-123"}},
    )
    # Seed 2 scans for Alice.
    for _ in range(2):
        fake_db[ANALYSES_COLLECTION].insert_one(
            {
                "user_id": user_a,
                "risk_score": 50,
                "analyzed_at": datetime.now(timezone.utc),
            }
        )

    p1 = client.get("/api/admin/users?page=1&limit=2", headers=admin_headers)
    assert p1.status_code == 200
    d1 = p1.get_json()["data"]
    assert d1["pagination"] == {"page": 1, "limit": 2, "total": 3, "total_pages": 2}
    assert len(d1["items"]) == 2
    for u in d1["items"]:
        assert set(u.keys()) == {
            "id",
            "full_name",
            "email",
            "role",
            "is_active",
            "created_at",
            "scans_count",
        }
        assert "password_hash" not in u
        assert "token_version" not in u
        assert "password_changed_at" not in u
        assert "google_sub" not in u

    search = client.get("/api/admin/users?q=alice.smith", headers=admin_headers)
    assert search.status_code == 200
    items = search.get_json()["data"]["items"]
    assert len(items) == 1
    assert items[0]["email"] == "alice.smith@example.com"
    assert items[0]["scans_count"] == 2

    # Invalid pagination rejected
    assert client.get("/api/admin/users?page=0", headers=admin_headers).status_code == 400
    assert client.get("/api/admin/users?limit=101", headers=admin_headers).status_code == 400


def test_admin_user_status_updates_self_guard_and_access_restriction(
    client: FlaskClient, fake_db: AdminFakeDatabase
) -> None:
    admin_id, admin_headers = _register_and_login(client, "admin_s@example.com", "Admin S")
    _promote_admin(fake_db, admin_id)
    target_id, target_headers = _register_and_login(client, "target@example.com", "Target")

    # Strict boolean validation
    for bad_body in [{}, {"is_active": "false"}, {"is_active": 0}, {"is_active": 1}, {"is_active": None}]:
        assert (
            client.patch(
                f"/api/admin/users/{target_id}/status",
                headers=admin_headers,
                json=bad_body,
            ).status_code
            == 400
        )

    # Admin self-suspension blocked
    self_resp = client.patch(
        f"/api/admin/users/{admin_id}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert self_resp.status_code == 400

    # Invalid and missing user IDs -> 404
    assert (
        client.patch(
            "/api/admin/users/not-a-valid-id/status",
            headers=admin_headers,
            json={"is_active": False},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/admin/users/{ObjectId()}/status",
            headers=admin_headers,
            json={"is_active": False},
        ).status_code
        == 404
    )

    # Suspend target user -> existing JWT blocked immediately AND login blocked (403)
    susp = client.patch(
        f"/api/admin/users/{target_id}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert susp.status_code == 200
    assert susp.get_json()["data"]["user"]["is_active"] is False
    assert client.get("/api/auth/me", headers=target_headers).status_code in {401, 403}
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "target@example.com", "password": "ExamplePassword123"},
        ).status_code
        == 403
    )

    # Reactivate -> login works again
    react = client.patch(
        f"/api/admin/users/{target_id}/status",
        headers=admin_headers,
        json={"is_active": True},
    )
    assert react.status_code == 200
    assert react.get_json()["data"]["user"]["is_active"] is True
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "target@example.com", "password": "ExamplePassword123"},
        ).status_code
        == 200
    )


def test_admin_model_evaluation_real_metadata_and_error_handling(
    app: Flask, client: FlaskClient, fake_db: AdminFakeDatabase, tmp_path: Path
) -> None:
    admin_id, admin_headers = _register_and_login(client, "admin_ml@example.com", "Admin ML")
    _promote_admin(fake_db, admin_id)

    # 1. Real saved metadata.json
    real_resp = client.get("/api/admin/model-evaluation", headers=admin_headers)
    assert real_resp.status_code == 200
    data = real_resp.get_json()["data"]
    assert data["task_type"] == "binary"
    assert data["class_labels"] == ["genuine", "fraudulent"]
    assert data["model_version"] == "emscad-tfidf-v1.0"
    serving = data["serving_aligned_model"]
    assert serving is not None
    assert "confusion_matrix" in serving["test_metrics"]
    assert serving["test_metrics"]["confusion_matrix"]["tp"] == 32

    # 2. Missing metadata -> 404
    app.config["ML_METADATA_PATH"] = str(tmp_path / "missing.json")
    assert client.get("/api/admin/model-evaluation", headers=admin_headers).status_code == 404

    # 3. Corrupt metadata -> 503
    bad_file = tmp_path / "corrupt.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    app.config["ML_METADATA_PATH"] = str(bad_file)
    assert client.get("/api/admin/model-evaluation", headers=admin_headers).status_code == 503


def test_existing_admin_reports_api_remains_functional(
    client: FlaskClient, fake_db: AdminFakeDatabase
) -> None:
    admin_id, admin_headers = _register_and_login(client, "admin_rep@example.com", "Admin Rep")
    _promote_admin(fake_db, admin_id)
    _uid, user_headers = _register_and_login(client, "repuser@example.com", "Rep User")

    created = client.post(
        "/api/reports",
        headers=user_headers,
        json={"job_title": "Check Job", "reason": "Upfront fee"},
    )
    assert created.status_code == 201
    list_resp = client.get("/api/admin/reports", headers=admin_headers)
    assert list_resp.status_code == 200
    assert list_resp.get_json()["data"]["pagination"]["total"] == 1
