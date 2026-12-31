"""Isolated Pytest suite for Phase 2 Flask-SocketIO real-time notifications.

Uses Phase4FakeDatabase so real MongoDB Atlas data is never touched.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from bson import ObjectId
from flask import Flask
from flask.testing import FlaskClient
from flask_jwt_extended import create_access_token, decode_token

from app import create_app
from app.extensions import ensure_mongo_indexes, socketio
from app.models.notification_model import (
    NOTIFICATION_TYPE_INFO,
    NOTIFICATIONS_COLLECTION,
)
from app.models.session_model import SESSIONS_COLLECTION
from app.models.user_model import USERS_COLLECTION
from app.sockets import (
    EVENT_NOTIFICATION_DELETED,
    EVENT_NOTIFICATION_NEW,
    EVENT_NOTIFICATION_READ,
    EVENT_NOTIFICATION_READ_ALL,
    emit_notification_event,
)
from tests.test_reports import Phase4FakeDatabase, _register_and_login


@pytest.fixture
def fake_db() -> Phase4FakeDatabase:
    return Phase4FakeDatabase()


@pytest.fixture
def app(fake_db: Phase4FakeDatabase) -> Flask:
    application = create_app("testing")
    application.config["SOCKETIO_ENABLED"] = True
    application.extensions["mongo_db"] = fake_db
    application.extensions["mongo_state"] = "connected"
    ensure_mongo_indexes(fake_db, app=application)  # type: ignore[arg-type]
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def _extract_token(headers: dict[str, str]) -> str:
    return headers["Authorization"].split(" ", 1)[1]


def _make_admin(
    client: FlaskClient,
    fake_db: Phase4FakeDatabase,
    email: str,
) -> tuple[str, dict[str, str]]:
    uid, _headers = _register_and_login(client, email, "Admin User")
    fake_db[USERS_COLLECTION].update_one(
        {"_id": ObjectId(uid)},
        {"$set": {"role": "admin"}},
    )
    login_resp = client.post(
        "/api/auth/login",
        json={"email": email, "password": "ExamplePassword123"},
    )
    assert login_resp.status_code == 200
    token = login_resp.get_json()["data"]["access_token"]
    return uid, {"Authorization": f"Bearer {token}"}


def _collect_events(sio_client, event_name: str) -> list[dict]:
    return [item for item in sio_client.get_received("/") if item.get("name") == event_name]


def _assert_no_private_keys(payload: dict) -> None:
    forbidden = {"user_id", "token", "access_token", "jwt", "sid", "jti"}
    assert not (forbidden & set(payload.keys()))
    if isinstance(payload.get("notification"), dict):
        assert not (forbidden & set(payload["notification"].keys()))


def test_socket_rejects_unauthenticated_and_malformed_handshakes(app: Flask) -> None:
    c_none = socketio.test_client(app)
    assert not c_none.is_connected()

    c_empty = socketio.test_client(app, auth={})
    assert not c_empty.is_connected()

    c_blank = socketio.test_client(app, auth={"token": "   "})
    assert not c_blank.is_connected()

    c_invalid = socketio.test_client(app, auth={"token": "not-a-valid-jwt"})
    assert not c_invalid.is_connected()


def test_socket_rejects_query_string_token_only(
    app: Flask, client: FlaskClient
) -> None:
    _uid, headers = _register_and_login(client, "qs@example.com", "QS User")
    token = _extract_token(headers)

    sio_client = socketio.test_client(app, query_string=f"token={token}")
    assert not sio_client.is_connected()


def test_socket_rejects_expired_jwt(app: Flask, client: FlaskClient) -> None:
    uid, headers = _register_and_login(client, "exp@example.com", "Expired User")
    with app.app_context():
        claims = decode_token(_extract_token(headers))
        expired_token = create_access_token(
            identity=uid,
            additional_claims={"tv": 0, "sid": claims["sid"]},
            expires_delta=timedelta(seconds=-5),
        )

    sio_client = socketio.test_client(app, auth={"token": expired_token})
    assert not sio_client.is_connected()


def test_socket_rejects_revoked_token_after_logout(
    app: Flask, client: FlaskClient
) -> None:
    _uid, headers = _register_and_login(client, "revoked@example.com", "Revoked User")
    token = _extract_token(headers)

    logout_resp = client.post("/api/auth/logout", headers=headers)
    assert logout_resp.status_code == 200

    sio_client = socketio.test_client(app, auth={"token": token})
    assert not sio_client.is_connected()


def test_socket_rejects_stale_token_version_and_inactive_user(
    app: Flask, client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    uid, headers = _register_and_login(client, "tv@example.com", "TV User")
    token = _extract_token(headers)

    fake_db[USERS_COLLECTION].update_one(
        {"_id": ObjectId(uid)},
        {"$set": {"token_version": 1}},
    )
    assert not socketio.test_client(app, auth={"token": token}).is_connected()

    fake_db[USERS_COLLECTION].update_one(
        {"_id": ObjectId(uid)},
        {"$set": {"token_version": 0, "is_active": False}},
    )
    assert not socketio.test_client(app, auth={"token": token}).is_connected()


def test_socket_rejects_invalid_and_expired_sessions(
    app: Flask, client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    uid, headers = _register_and_login(client, "sess@example.com", "Sess User")
    token = _extract_token(headers)
    with app.app_context():
        sid = decode_token(token)["sid"]

    # Expired idle timestamp
    stale_time = datetime.now(timezone.utc) - timedelta(hours=2)
    fake_db[SESSIONS_COLLECTION].update_one(
        {"sid": sid},
        {"$set": {"last_activity_at": stale_time}},
    )
    assert not socketio.test_client(app, auth={"token": token}).is_connected()

    # Revoked session
    fake_db[SESSIONS_COLLECTION].update_one(
        {"sid": sid},
        {"$set": {"last_activity_at": datetime.now(timezone.utc), "revoked": True}},
    )
    assert not socketio.test_client(app, auth={"token": token}).is_connected()

    # Missing session
    with app.app_context():
        no_sess_token = create_access_token(
            identity=uid,
            additional_claims={"tv": 0, "sid": "nonexistent-session-id"},
        )
    assert not socketio.test_client(app, auth={"token": no_sess_token}).is_connected()


def test_socket_valid_connect_is_passive_and_does_not_extend_activity(
    app: Flask, client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    _uid, headers = _register_and_login(client, "passive@example.com", "Passive User")
    token = _extract_token(headers)
    with app.app_context():
        sid = decode_token(token)["sid"]

    earlier = datetime.now(timezone.utc) - timedelta(minutes=15)
    fake_db[SESSIONS_COLLECTION].update_one(
        {"sid": sid},
        {"$set": {"last_activity_at": earlier}},
    )

    sio_client = socketio.test_client(app, auth={"token": token})
    assert sio_client.is_connected()

    session_after = fake_db[SESSIONS_COLLECTION].find_one({"sid": sid})
    assert session_after is not None
    assert session_after["last_activity_at"] == earlier

    sio_client.disconnect()


def test_socket_user_room_isolation_and_ignores_client_room_claims(
    app: Flask, client: FlaskClient
) -> None:
    uid_a, headers_a = _register_and_login(client, "usera@example.com", "User A")
    uid_b, headers_b = _register_and_login(client, "userb@example.com", "User B")
    token_a = _extract_token(headers_a)
    token_b = _extract_token(headers_b)

    # User B tries to spoof User A's user_id/room in handshake auth payload.
    sio_a = socketio.test_client(app, auth={"token": token_a})
    sio_b = socketio.test_client(
        app,
        auth={"token": token_b, "user_id": uid_a, "room": f"user:{uid_a}"},
    )
    assert sio_a.is_connected()
    assert sio_b.is_connected()

    # Clear initial empty buffer.
    sio_a.get_received("/")
    sio_b.get_received("/")

    # User A submits a report -> backend auto-creates notification for User A only.
    rep_resp = client.post(
        "/api/reports",
        headers=headers_a,
        json={
            "job_title": "Suspicious Data Entry",
            "company_name": "QuickCash LLC",
            "reason": "Asked for registration fee",
            "details": "Requested wire transfer.",
        },
    )
    assert rep_resp.status_code == 201

    events_a = _collect_events(sio_a, EVENT_NOTIFICATION_NEW)
    events_b = _collect_events(sio_b, EVENT_NOTIFICATION_NEW)
    assert len(events_a) == 1
    assert len(events_b) == 0

    payload_a = events_a[0]["args"][0]
    _assert_no_private_keys(payload_a)
    assert payload_a["notification"]["type"] == NOTIFICATION_TYPE_INFO
    assert payload_a["unread_count"] == 1

    sio_a.disconnect()
    sio_b.disconnect()


def test_socket_emits_admin_status_read_read_all_and_delete_events(
    app: Flask, client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_id, user_headers = _register_and_login(
        client, "flow@example.com", "Flow User"
    )
    _admin_id, admin_headers = _make_admin(client, fake_db, "admin_sio@example.com")

    sio_user = socketio.test_client(
        app, auth={"token": _extract_token(user_headers)}
    )
    assert sio_user.is_connected()
    sio_user.get_received("/")

    # 1. User submits report -> notification:new (#1)
    rep_resp = client.post(
        "/api/reports",
        headers=user_headers,
        json={
            "job_title": "Remote Crypto Task",
            "company_name": "TaskPay",
            "reason": "Crypto deposit requested",
        },
    )
    assert rep_resp.status_code == 201
    report_id = rep_resp.get_json()["data"]["report"]["id"]

    new_events = _collect_events(sio_user, EVENT_NOTIFICATION_NEW)
    assert len(new_events) == 1
    notif_1_id = new_events[0]["args"][0]["notification"]["id"]
    assert new_events[0]["args"][0]["unread_count"] == 1

    # 2. Admin confirms scam -> notification:new (#2) to reporting user
    patch_rep = client.patch(
        f"/api/admin/reports/{report_id}",
        headers=admin_headers,
        json={"status": "Confirmed Scam", "admin_notes": "Verified scam pattern."},
    )
    assert patch_rep.status_code == 200

    admin_new = _collect_events(sio_user, EVENT_NOTIFICATION_NEW)
    assert len(admin_new) == 1
    notif_2_payload = admin_new[0]["args"][0]
    _assert_no_private_keys(notif_2_payload)
    assert notif_2_payload["notification"]["type"] == "danger"
    assert notif_2_payload["unread_count"] == 2
    notif_2_id = notif_2_payload["notification"]["id"]

    # 3. Mark single notification read -> notification:read (idempotent repeat emits nothing)
    read_resp = client.patch(
        f"/api/notifications/{notif_1_id}/read", headers=user_headers
    )
    assert read_resp.status_code == 200
    read_events = _collect_events(sio_user, EVENT_NOTIFICATION_READ)
    assert len(read_events) == 1
    _assert_no_private_keys(read_events[0]["args"][0])
    assert read_events[0]["args"][0]["notification"]["read"] is True
    assert read_events[0]["args"][0]["unread_count"] == 1

    repeat_resp = client.patch(
        f"/api/notifications/{notif_1_id}/read", headers=user_headers
    )
    assert repeat_resp.status_code == 200
    assert _collect_events(sio_user, EVENT_NOTIFICATION_READ) == []

    # 4. Mark all read -> notification:read_all
    all_resp = client.post("/api/notifications/read-all", headers=user_headers)
    assert all_resp.status_code == 200
    all_events = _collect_events(sio_user, EVENT_NOTIFICATION_READ_ALL)
    assert len(all_events) == 1
    assert all_events[0]["args"][0] == {"modified_count": 1, "unread_count": 0}

    # 5. Delete notification -> notification:deleted
    del_resp = client.delete(
        f"/api/notifications/{notif_2_id}", headers=user_headers
    )
    assert del_resp.status_code == 200
    del_events = _collect_events(sio_user, EVENT_NOTIFICATION_DELETED)
    assert len(del_events) == 1
    assert del_events[0]["args"][0] == {"id": notif_2_id, "unread_count": 0}

    assert fake_db[NOTIFICATIONS_COLLECTION].count_documents({"user_id": user_id}) == 1
    sio_user.disconnect()


def test_socket_emit_failure_does_not_break_rest_or_persistence(
    app: Flask, client: FlaskClient, fake_db: Phase4FakeDatabase, caplog
) -> None:
    uid, headers = _register_and_login(client, "resilient@example.com", "Resilient User")
    secret_uri = "redis://default:SuperSecretRedisPass@redis.internal:6379/0"

    with patch.object(
        socketio, "emit", side_effect=ConnectionError(f"Failed {secret_uri}")
    ):
        rep_resp = client.post(
            "/api/reports",
            headers=headers,
            json={
                "job_title": "Broker Failure Test",
                "company_name": "SafeCorp",
                "reason": "Testing resilience",
            },
        )
        assert rep_resp.status_code == 201
        assert "SuperSecretRedisPass" not in caplog.text

        list_resp = client.get("/api/notifications", headers=headers)
        assert list_resp.status_code == 200
        items = list_resp.get_json()["data"]["items"]
        assert len(items) == 1
        notif_id = items[0]["id"]

        assert (
            client.patch(f"/api/notifications/{notif_id}/read", headers=headers).status_code
            == 200
        )
        assert (
            client.delete(f"/api/notifications/{notif_id}", headers=headers).status_code
            == 200
        )

    assert fake_db[NOTIFICATIONS_COLLECTION].count_documents({"user_id": uid}) == 0


def test_socket_disabled_rejects_connect_and_skips_emit(
    client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    disabled_app = create_app("testing")
    disabled_app.config["SOCKETIO_ENABLED"] = False
    disabled_app.extensions["mongo_db"] = fake_db
    disabled_app.extensions["mongo_state"] = "connected"

    uid, headers = _register_and_login(
        disabled_app.test_client(), "disabled@example.com", "Disabled User"
    )
    assert not socketio.test_client(
        disabled_app, auth={"token": _extract_token(headers)}
    ).is_connected()

    with disabled_app.app_context():
        assert emit_notification_event(uid, EVENT_NOTIFICATION_NEW, {"ok": True}) is False


def test_production_rejects_wildcard_cors_for_socketio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SECRET_KEY", "test-sio-secret-key")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-sio-jwt-secret")
    from app.config import ProductionConfig

    monkeypatch.setattr(ProductionConfig, "CORS_ORIGINS", ["*"])
    with pytest.raises(RuntimeError, match="Wildcard CORS origin"):
        create_app("production")


def test_new_report_notifies_active_admin_only_via_db_and_socketio(
    app: Flask, client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    user_id, user_headers = _register_and_login(
        client, "reporter@example.com", "Reporter User"
    )
    other_id, other_headers = _register_and_login(
        client, "bystander@example.com", "Bystander User"
    )
    admin_id, admin_headers = _make_admin(client, fake_db, "active_admin@example.com")
    inactive_admin_id, _inactive_headers = _make_admin(
        client, fake_db, "inactive_admin@example.com"
    )
    fake_db[USERS_COLLECTION].update_one(
        {"_id": ObjectId(inactive_admin_id)},
        {"$set": {"is_active": False}},
    )

    sio_user = socketio.test_client(app, auth={"token": _extract_token(user_headers)})
    sio_other = socketio.test_client(app, auth={"token": _extract_token(other_headers)})
    sio_admin = socketio.test_client(app, auth={"token": _extract_token(admin_headers)})
    assert sio_user.is_connected()
    assert sio_other.is_connected()
    assert sio_admin.is_connected()
    sio_user.get_received("/")
    sio_other.get_received("/")
    sio_admin.get_received("/")

    rep_resp = client.post(
        "/api/reports",
        headers=user_headers,
        json={
            "job_title": "Suspicious Fee Listing",
            "company_name": "FeeJobs Co",
            "reason": "Demanded upfront training fee",
        },
    )
    assert rep_resp.status_code == 201
    report_id = rep_resp.get_json()["data"]["report"]["id"]

    # Submitter gets existing confirmation notification (info)
    user_events = _collect_events(sio_user, EVENT_NOTIFICATION_NEW)
    assert len(user_events) == 1
    user_payload = user_events[0]["args"][0]
    _assert_no_private_keys(user_payload)
    assert user_payload["notification"]["type"] == NOTIFICATION_TYPE_INFO
    assert user_payload["notification"]["title"] == "Report Submitted Successfully"

    # Active admin gets exactly one warning notification with link=/admin
    admin_events = _collect_events(sio_admin, EVENT_NOTIFICATION_NEW)
    assert len(admin_events) == 1
    admin_payload = admin_events[0]["args"][0]
    _assert_no_private_keys(admin_payload)
    assert admin_payload["notification"]["type"] == "warning"
    assert admin_payload["notification"]["title"] == "New Suspicious Job Report"
    assert (
        admin_payload["notification"]["message"]
        == "A new suspicious job report has been submitted and is waiting for review."
    )
    assert admin_payload["notification"]["link"] == "/admin"
    assert admin_payload["unread_count"] == 1

    # Unrelated user and inactive admin receive nothing
    assert _collect_events(sio_other, EVENT_NOTIFICATION_NEW) == []
    assert fake_db[NOTIFICATIONS_COLLECTION].count_documents({"user_id": other_id}) == 0
    assert (
        fake_db[NOTIFICATIONS_COLLECTION].count_documents({"user_id": inactive_admin_id})
        == 0
    )
    assert fake_db[NOTIFICATIONS_COLLECTION].count_documents({"user_id": admin_id}) == 1
    assert fake_db[NOTIFICATIONS_COLLECTION].count_documents({"user_id": user_id}) == 1

    # Admin status update notification to reporting user still works
    patch_resp = client.patch(
        f"/api/admin/reports/{report_id}",
        headers=admin_headers,
        json={"status": "Reviewed"},
    )
    assert patch_resp.status_code == 200
    status_events = _collect_events(sio_user, EVENT_NOTIFICATION_NEW)
    assert len(status_events) == 1
    assert status_events[0]["args"][0]["notification"]["title"] == "Report Reviewed"
    assert _collect_events(sio_admin, EVENT_NOTIFICATION_NEW) == []

    # Admin submitting a report does not get a duplicate self-review notification
    self_rep = client.post(
        "/api/reports",
        headers=admin_headers,
        json={
            "job_title": "Admin Submitted Sample",
            "company_name": "SampleCorp",
            "reason": "Self-report check",
        },
    )
    assert self_rep.status_code == 201
    self_events = _collect_events(sio_admin, EVENT_NOTIFICATION_NEW)
    assert len(self_events) == 1
    assert self_events[0]["args"][0]["notification"]["title"] == "Report Submitted Successfully"

    sio_user.disconnect()
    sio_other.disconnect()
    sio_admin.disconnect()


def test_admin_notification_lookup_failure_does_not_break_report_submission(
    app: Flask, client: FlaskClient, fake_db: Phase4FakeDatabase
) -> None:
    from pymongo.errors import PyMongoError

    user_id, user_headers = _register_and_login(
        client, "failadmin@example.com", "Fail Admin Lookup"
    )
    _make_admin(client, fake_db, "existing_admin@example.com")

    with patch.object(
        fake_db[USERS_COLLECTION],
        "find",
        side_effect=PyMongoError("Simulated read error"),
    ):
        rep_resp = client.post(
            "/api/reports",
            headers=user_headers,
            json={
                "job_title": "Resilient Report",
                "company_name": "SafeCo",
                "reason": "Verify admin lookup failure safety",
            },
        )
    assert rep_resp.status_code == 201
    assert fake_db[NOTIFICATIONS_COLLECTION].count_documents({"user_id": user_id}) == 1

