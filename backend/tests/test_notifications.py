"""Comprehensive isolated Pytest suite for Phase 4A notification APIs.

Uses Phase4FakeDatabase so real MongoDB Atlas data is never touched.
"""

from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.notification_model import (
    NOTIFICATION_TYPE_DANGER,
    NOTIFICATION_TYPE_INFO,
    NOTIFICATION_TYPE_SUCCESS,
    NOTIFICATION_TYPE_WARNING,
    NOTIFICATIONS_COLLECTION,
)
from tests.test_reports import Phase4FakeDatabase, _register_and_login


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


def _seed_notification(
    fake_db: Phase4FakeDatabase,
    user_id: str,
    title: str,
    notif_type: str = NOTIFICATION_TYPE_INFO,
    read: bool = False,
    minutes_ago: int = 0,
    link: str | None = None,
) -> str:
    now = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    res = fake_db[NOTIFICATIONS_COLLECTION].insert_one(
        {
            "user_id": user_id,
            "type": notif_type,
            "title": title,
            "message": f"Message for {title}",
            "link": link,
            "read": read,
            "read_at": now if read else None,
            "created_at": now,
        }
    )
    return str(res.inserted_id)


def test_notifications_require_authentication(client: FlaskClient) -> None:
    assert client.get("/api/notifications").status_code == 401
    assert client.get("/api/notifications/unread-count").status_code == 401
    assert client.patch(f"/api/notifications/{ObjectId()}/read").status_code == 401
    assert client.post("/api/notifications/read-all").status_code == 401
    assert client.delete(f"/api/notifications/{ObjectId()}").status_code == 401


def test_empty_notifications_list_and_unread_count(client: FlaskClient) -> None:
    _uid, headers = _register_and_login(client, "empty@example.com", "Empty User")

    list_resp = client.get("/api/notifications", headers=headers)
    assert list_resp.status_code == 200
    data = list_resp.get_json()["data"]
    assert data["items"] == []
    assert data["unread_count"] == 0
    assert data["pagination"] == {"page": 1, "limit": 20, "total": 0, "total_pages": 0}

    count_resp = client.get("/api/notifications/unread-count", headers=headers)
    assert count_resp.status_code == 200
    assert count_resp.get_json()["data"]["unread_count"] == 0


def test_list_filter_sort_pagination_and_no_user_id_leak(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_id, headers = _register_and_login(client, "feed@example.com", "Feed User")
    _seed_notification(fake_db, user_id, "Old Read", NOTIFICATION_TYPE_SUCCESS, read=True, minutes_ago=30)
    _seed_notification(fake_db, user_id, "Mid Unread", NOTIFICATION_TYPE_WARNING, read=False, minutes_ago=10)
    _seed_notification(fake_db, user_id, "New Unread", NOTIFICATION_TYPE_DANGER, read=False, minutes_ago=1, link="/results/123")

    resp_all = client.get("/api/notifications?filter=all&page=1&limit=2", headers=headers)
    assert resp_all.status_code == 200
    data_all = resp_all.get_json()["data"]
    assert [n["title"] for n in data_all["items"]] == ["New Unread", "Mid Unread"]
    assert data_all["unread_count"] == 2
    assert data_all["pagination"] == {"page": 1, "limit": 2, "total": 3, "total_pages": 2}
    assert all("user_id" not in n for n in data_all["items"])

    resp_unread = client.get("/api/notifications?filter=unread", headers=headers)
    assert resp_unread.status_code == 200
    data_unread = resp_unread.get_json()["data"]
    assert len(data_unread["items"]) == 2
    assert all(not n["read"] for n in data_unread["items"])
    assert data_unread["unread_count"] == 2


def test_mark_single_notification_read_is_idempotent(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_id, headers = _register_and_login(client, "mark@example.com", "Mark User")
    notif_id = _seed_notification(fake_db, user_id, "Unread Alert", NOTIFICATION_TYPE_INFO)

    first = client.patch(f"/api/notifications/{notif_id}/read", headers=headers)
    assert first.status_code == 200
    n1 = first.get_json()["data"]["notification"]
    assert n1["read"] is True
    assert n1["read_at"] is not None

    second = client.patch(f"/api/notifications/{notif_id}/read", headers=headers)
    assert second.status_code == 200
    n2 = second.get_json()["data"]["notification"]
    assert n2["read"] is True
    assert n2["read_at"] == n1["read_at"]

    count_resp = client.get("/api/notifications/unread-count", headers=headers)
    assert count_resp.get_json()["data"]["unread_count"] == 0


def test_mark_all_read_only_affects_current_user(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_a, headers_a = _register_and_login(client, "a@example.com", "User A")
    user_b, headers_b = _register_and_login(client, "b@example.com", "User B")

    _seed_notification(fake_db, user_a, "A1")
    _seed_notification(fake_db, user_a, "A2")
    _seed_notification(fake_db, user_b, "B1")

    resp = client.post("/api/notifications/read-all", headers=headers_a)
    assert resp.status_code == 200
    assert resp.get_json()["data"] == {"modified_count": 2, "unread_count": 0}

    assert client.get("/api/notifications/unread-count", headers=headers_a).get_json()["data"]["unread_count"] == 0
    assert client.get("/api/notifications/unread-count", headers=headers_b).get_json()["data"]["unread_count"] == 1


def test_delete_notification_and_isolation(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_a, headers_a = _register_and_login(client, "del_a@example.com", "Del A")
    _user_b, headers_b = _register_and_login(client, "del_b@example.com", "Del B")

    notif_id = _seed_notification(fake_db, user_a, "Private Alert")

    # User B cannot read, mark read, or delete User A's notification.
    assert client.patch(f"/api/notifications/{notif_id}/read", headers=headers_b).status_code == 404
    assert client.delete(f"/api/notifications/{notif_id}", headers=headers_b).status_code == 404

    # Invalid ID returns 404.
    assert client.patch("/api/notifications/not-valid/read", headers=headers_a).status_code == 404
    assert client.delete("/api/notifications/not-valid", headers=headers_a).status_code == 404

    # User A deletes successfully; repeating returns 404.
    del_resp = client.delete(f"/api/notifications/{notif_id}", headers=headers_a)
    assert del_resp.status_code == 200
    assert del_resp.get_json()["data"]["id"] == notif_id
    assert client.delete(f"/api/notifications/{notif_id}", headers=headers_a).status_code == 404


@pytest.mark.parametrize(
    "query",
    [
        "filter=invalid",
        "page=0",
        "page=abc",
        "limit=0",
        "limit=101",
    ],
)
def test_notifications_reject_invalid_query_params(client: FlaskClient, query: str) -> None:
    _uid, headers = _register_and_login(client, "qerr@example.com", "Query Err")
    resp = client.get(f"/api/notifications?{query}", headers=headers)
    assert resp.status_code == 400


def test_notifications_pushdown_tie_breaking_and_unread_count_reuse(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    """Verify MongoDB pushdown, deterministic _id sort, out-of-range page, and unread reuse."""
    user_id, headers = _register_and_login(client, "notifpd@example.com", "Notif PD")
    same_ts = datetime(2026, 12, 25, 9, 0, 0, tzinfo=timezone.utc)
    col = fake_db[NOTIFICATIONS_COLLECTION]

    seeded_ids: list[str] = []
    for idx in range(3):
        res = col.insert_one(
            {
                "user_id": user_id,
                "type": NOTIFICATION_TYPE_INFO,
                "title": f"Same TS {idx}",
                "message": "body",
                "link": None,
                "read": idx == 0,
                "read_at": same_ts if idx == 0 else None,
                "created_at": same_ts,
            }
        )
        seeded_ids.append(str(res.inserted_id))

    col.op_log.clear()
    p1 = client.get("/api/notifications?filter=all&page=1&limit=2", headers=headers).get_json()["data"]
    p2 = client.get("/api/notifications?filter=all&page=2&limit=2", headers=headers).get_json()["data"]
    assert [i["id"] for i in p1["items"]] + [i["id"] for i in p2["items"]] == list(reversed(seeded_ids))
    assert p1["unread_count"] == 2 and p2["unread_count"] == 2
    ops = [name for name, _ in col.op_log]
    assert "count_documents" in ops and "sort" in ops and "skip" in ops and "limit" in ops
    assert next(arg for name, arg in col.op_log if name == "sort") == [
        ("created_at", -1),
        ("_id", -1),
    ]

    # When filter=unread, count_documents is called once (reusing unread_count as total).
    col.op_log.clear()
    unread = client.get("/api/notifications?filter=unread&page=1&limit=1", headers=headers).get_json()["data"]
    assert unread["unread_count"] == 2
    assert unread["pagination"] == {"page": 1, "limit": 1, "total": 2, "total_pages": 2}
    count_calls = [name for name, _ in col.op_log if name == "count_documents"]
    assert len(count_calls) == 1

    # Out-of-range page preserves total, total_pages, and global unread_count.
    oor = client.get("/api/notifications?filter=all&page=9&limit=2", headers=headers).get_json()["data"]
    assert oor["items"] == []
    assert oor["unread_count"] == 2
    assert oor["pagination"] == {"page": 9, "limit": 2, "total": 3, "total_pages": 2}
