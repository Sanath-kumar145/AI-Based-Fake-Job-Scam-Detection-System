"""Comprehensive isolated tests for Auth-4 server-enforced session management.

Covers MongoDB session creation, indexes, inactivity timeout (30m), absolute
lifetime (8h), activity throttling, passive background polling, keepalive,
revocation on logout/password change/reset/suspension, missing sessions,
admin authorization, and Firebase Google login session creation.
"""

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask
from flask.testing import FlaskClient
from flask_jwt_extended import create_access_token, decode_token

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.session_model import SESSIONS_COLLECTION
from app.models.user_model import ROLE_ADMIN, USERS_COLLECTION
from app.services.firebase_auth_service import reset_firebase_cache
from app.services.session_service import create_session
from tests.test_analyses import AnalysisFakeDatabase
from tests.test_auth import FakeDatabase, RecordingEmailService
from tests.test_firebase_auth import (
    TEST_FAKE_CREDENTIALS_JSON,
    TEST_FIREBASE_PROJECT_ID,
    FirebaseFakeDatabase,
    _make_firebase_claims,
)


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register(client: FlaskClient, email: str, password: str = "ExamplePassword123") -> str:
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Session User",
            "email": email,
            "phone": "9876543210",
            "password": password,
        },
    )
    assert resp.status_code == 201
    return resp.get_json()["data"]["user"]["id"]


def _login(client: FlaskClient, email: str, password: str = "ExamplePassword123") -> dict[str, Any]:
    resp = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200
    return resp.get_json()["data"]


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


def test_session_indexes_and_policy_defaults(
    app: Flask, fake_db: AnalysisFakeDatabase
) -> None:
    """Required session indexes exist and default policy matches 30m/8h/2m/60s."""
    indexes = {idx["name"]: idx for idx in fake_db[SESSIONS_COLLECTION].indexes}
    assert indexes["uniq_sessions_sid"]["unique"] is True
    assert indexes["uniq_sessions_sid"]["keys"] == [("sid", 1)]
    assert indexes["idx_sessions_user_revoked"]["keys"] == [
        ("user_id", 1),
        ("revoked", 1),
    ]
    assert indexes["ttl_sessions_absolute_expires_at"]["expireAfterSeconds"] == 0

    assert app.config["SESSION_IDLE_TIMEOUT_MINUTES"] == 30
    assert app.config["SESSION_ABSOLUTE_TIMEOUT_MINUTES"] == 480
    assert app.config["SESSION_WARNING_SECONDS"] == 120
    assert app.config["SESSION_ACTIVITY_THROTTLE_SECONDS"] == 60
    assert app.config["JWT_ACCESS_TOKEN_EXPIRES"] == timedelta(minutes=480)


def test_password_login_creates_valid_session_without_exposing_sid(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """Password login issues sid-bound JWT, stores no raw token, and hides sid in JSON."""
    _register(client, "sesspw@example.com")
    data = _login(client, "sesspw@example.com")
    token = data["access_token"]
    session_meta = data["session"]

    assert "sid" not in session_meta
    assert session_meta["idle_timeout_seconds"] == 1800
    assert session_meta["warning_seconds"] == 120
    assert session_meta["absolute_timeout_seconds"] == 28800

    with app.app_context():
        claims = decode_token(token)
    sid = claims["sid"]
    assert isinstance(sid, str) and len(sid) >= 20

    stored = fake_db[SESSIONS_COLLECTION].find_one({"sid": sid})
    assert stored is not None
    assert stored["auth_method"] == "password"
    assert stored["revoked"] is False
    assert token not in str(stored)

    me_resp = client.get("/api/auth/me", headers=_auth_header(token))
    assert me_resp.status_code == 200
    me_data = me_resp.get_json()["data"]
    assert "session" in me_data and "sid" not in me_data["session"]


def test_firebase_google_login_creates_session(
    fake_db: AnalysisFakeDatabase,
) -> None:
    """Firebase Google login creates a dedicated session with auth_method='firebase_google'."""
    fb_db = FirebaseFakeDatabase()
    fb_app = create_app("testing")
    fb_app.config["FIREBASE_PROJECT_ID"] = TEST_FIREBASE_PROJECT_ID
    fb_app.config["FIREBASE_CREDENTIALS_JSON"] = TEST_FAKE_CREDENTIALS_JSON
    fb_app.extensions["mongo_db"] = fb_db
    fb_app.extensions["mongo_state"] = "connected"
    ensure_mongo_indexes(fb_db, app=fb_app)  # type: ignore[arg-type]
    fb_client = fb_app.test_client()

    reset_firebase_cache()
    try:
        claims = _make_firebase_claims(
            uid="fb-sess-uid", email="fbsess@example.com", google_sub="fb-sess-sub"
        )
        with (
            patch(
                "app.services.firebase_auth_service.firebase_credentials.Certificate",
                return_value=MagicMock(),
            ),
            patch(
                "app.services.firebase_auth_service.firebase_admin.initialize_app",
                return_value=MagicMock(),
            ),
            patch(
                "app.services.firebase_auth_service.firebase_auth.verify_id_token",
                return_value=claims,
            ),
        ):
            resp = fb_client.post(
                "/api/auth/google", json={"id_token": "mock-firebase-session-tok"}
            )
        assert resp.status_code == 200
        body = resp.get_json()["data"]
        token = body["access_token"]
        assert "session" in body and "sid" not in body["session"]

        with fb_app.app_context():
            sid = decode_token(token)["sid"]
        stored = fb_db[SESSIONS_COLLECTION].find_one({"sid": sid})
        assert stored is not None
        assert stored["auth_method"] == "firebase_google"
        assert fb_client.get("/api/auth/me", headers=_auth_header(token)).status_code == 200
    finally:
        reset_firebase_cache()


def test_inactivity_expiration_and_absolute_expiration_enforced(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """Backend explicitly rejects both idle (>30m) and absolute (>8h) expired sessions."""
    _register(client, "timeout@example.com")
    token = _login(client, "timeout@example.com")["access_token"]
    with app.app_context():
        sid = decode_token(token)["sid"]

    # 1. Idle expiration (31 min since last activity, absolute still valid).
    stale_time = datetime.now(timezone.utc) - timedelta(minutes=31)
    for doc in fake_db[SESSIONS_COLLECTION].docs:
        if doc["sid"] == sid:
            doc["last_activity_at"] = stale_time

    idle_resp = client.get("/api/auth/me", headers=_auth_header(token))
    assert idle_resp.status_code == 401
    assert "inactivity" in idle_resp.get_json()["message"].lower()

    # 2. Absolute expiration (recent activity 1 min ago, absolute expired 1 min ago).
    now = datetime.now(timezone.utc)
    for doc in fake_db[SESSIONS_COLLECTION].docs:
        if doc["sid"] == sid:
            doc["created_at"] = now - timedelta(hours=8, minutes=5)
            doc["last_activity_at"] = now - timedelta(minutes=1)
            doc["absolute_expires_at"] = now - timedelta(minutes=1)

    abs_resp = client.get("/api/auth/me", headers=_auth_header(token))
    assert abs_resp.status_code == 401
    assert "maximum lifetime" in abs_resp.get_json()["message"].lower()


def test_missing_and_revoked_sessions_rejected(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """JWT without sid, deleted session doc, or revoked session are all rejected with 401."""
    user_id = _register(client, "missing@example.com")

    # 1. JWT missing sid claim.
    with app.app_context():
        no_sid_token = create_access_token(
            identity=user_id, additional_claims={"role": "user", "tv": 0}
        )
    assert client.get("/api/auth/me", headers=_auth_header(no_sid_token)).status_code == 401

    # 2. Session deleted from DB (missing session).
    token = _login(client, "missing@example.com")["access_token"]
    with app.app_context():
        sid = decode_token(token)["sid"]
    fake_db[SESSIONS_COLLECTION].docs = [
        d for d in fake_db[SESSIONS_COLLECTION].docs if d["sid"] != sid
    ]
    assert client.get("/api/auth/me", headers=_auth_header(token)).status_code == 401

    # 3. Explicitly revoked session.
    token2 = _login(client, "missing@example.com")["access_token"]
    with app.app_context():
        sid2 = decode_token(token2)["sid"]
    for doc in fake_db[SESSIONS_COLLECTION].docs:
        if doc["sid"] == sid2:
            doc["revoked"] = True
    assert client.get("/api/auth/me", headers=_auth_header(token2)).status_code == 401


def test_activity_update_throttling_and_keepalive_never_extends_absolute(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """Normal requests throttle writes to 60s; keepalive forces touch; absolute never moves."""
    _register(client, "throttle@example.com")
    token = _login(client, "throttle@example.com")["access_token"]
    with app.app_context():
        sid = decode_token(token)["sid"]

    session_doc = next(d for d in fake_db[SESSIONS_COLLECTION].docs if d["sid"] == sid)
    original_abs = session_doc["absolute_expires_at"]
    recent_ts = datetime.now(timezone.utc) - timedelta(seconds=10)
    session_doc["last_activity_at"] = recent_ts

    # Within 60s throttle -> last_activity_at NOT overwritten.
    assert client.get("/api/auth/me", headers=_auth_header(token)).status_code == 200
    assert session_doc["last_activity_at"] == recent_ts

    # Beyond 60s throttle -> passive unread-count poll STILL does NOT update last_activity_at!
    old_ts = datetime.now(timezone.utc) - timedelta(seconds=120)
    session_doc["last_activity_at"] = old_ts
    assert (
        client.get("/api/notifications/unread-count", headers=_auth_header(token)).status_code
        == 200
    )
    assert session_doc["last_activity_at"] == old_ts

    # Normal authenticated request past throttle -> DOES update last_activity_at.
    assert client.get("/api/auth/me", headers=_auth_header(token)).status_code == 200
    assert session_doc["last_activity_at"] > old_ts
    assert session_doc["absolute_expires_at"] == original_abs

    # Keepalive forces immediate update even inside throttle window, never extends absolute.
    near_ts = datetime.now(timezone.utc) - timedelta(seconds=5)
    session_doc["last_activity_at"] = near_ts
    ka_resp = client.post("/api/auth/session/keepalive", headers=_auth_header(token))
    assert ka_resp.status_code == 200
    assert "sid" not in ka_resp.get_json()["data"]["session"]
    assert session_doc["last_activity_at"] > near_ts
    assert session_doc["absolute_expires_at"] == original_abs


def test_logout_revokes_only_current_session(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """Logout revokes current sid + JTI blocklist without killing sibling sessions."""
    _register(client, "logoutone@example.com")
    tok1 = _login(client, "logoutone@example.com")["access_token"]
    tok2 = _login(client, "logoutone@example.com")["access_token"]
    with app.app_context():
        sid1 = decode_token(tok1)["sid"]
        sid2 = decode_token(tok2)["sid"]

    assert client.post("/api/auth/logout", headers=_auth_header(tok1)).status_code == 200
    s1 = fake_db[SESSIONS_COLLECTION].find_one({"sid": sid1})
    s2 = fake_db[SESSIONS_COLLECTION].find_one({"sid": sid2})
    assert s1 is not None and s1["revoked"] is True and s1["revoked_reason"] == "logout"
    assert s2 is not None and s2["revoked"] is False

    assert client.get("/api/auth/me", headers=_auth_header(tok1)).status_code == 401
    assert client.get("/api/auth/me", headers=_auth_header(tok2)).status_code == 200


def test_password_change_and_reset_revoke_all_user_sessions(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """Password change and password reset revoke every active session for the user."""
    _register(client, "pwrevoke@example.com")
    tok_a = _login(client, "pwrevoke@example.com")["access_token"]
    tok_b = _login(client, "pwrevoke@example.com")["access_token"]

    change_resp = client.put(
        "/api/users/change-password",
        headers=_auth_header(tok_a),
        json={"current_password": "ExamplePassword123", "new_password": "NewPassword456"},
    )
    assert change_resp.status_code == 200
    assert client.get("/api/auth/me", headers=_auth_header(tok_a)).status_code == 401
    assert client.get("/api/auth/me", headers=_auth_header(tok_b)).status_code == 401
    assert all(
        d["revoked"] is True and d["revoked_reason"] == "password_change"
        for d in fake_db[SESSIONS_COLLECTION].docs
    )

    # New login -> test password reset revokes it too.
    tok_c = _login(client, "pwrevoke@example.com", password="NewPassword456")["access_token"]
    recorder = RecordingEmailService()
    with patch("app.services.auth_service.get_email_service", return_value=recorder):
        client.post("/api/auth/forgot-password", json={"email": "pwrevoke@example.com"})
    from urllib.parse import parse_qs, urlparse

    reset_token = parse_qs(urlparse(recorder.messages[0][1]).query)["token"][0]
    reset_resp = client.post(
        "/api/auth/reset-password",
        json={"token": reset_token, "new_password": "ResetPassword789"},
    )
    assert reset_resp.status_code == 200
    assert client.get("/api/auth/me", headers=_auth_header(tok_c)).status_code == 401


def test_account_suspension_revokes_sessions_and_preserves_admin_auth(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """Admin suspension revokes target user's sessions; role checks remain strict."""
    admin_id = _register(client, "sessadmin@example.com")
    target_id = _register(client, "sesstarget@example.com")
    for doc in fake_db[USERS_COLLECTION].docs:
        if str(doc["_id"]) == admin_id:
            doc["role"] = ROLE_ADMIN

    admin_tok = _login(client, "sessadmin@example.com")["access_token"]
    target_tok = _login(client, "sesstarget@example.com")["access_token"]

    # Normal user cannot access admin endpoints.
    assert client.get("/api/users/admin-check", headers=_auth_header(target_tok)).status_code == 403
    assert client.get("/api/users/admin-check", headers=_auth_header(admin_tok)).status_code == 200

    # Admin suspends target user -> revokes target's active session.
    suspend_resp = client.patch(
        f"/api/admin/users/{target_id}/status",
        headers=_auth_header(admin_tok),
        json={"is_active": False},
    )
    assert suspend_resp.status_code == 200
    assert client.get("/api/auth/me", headers=_auth_header(target_tok)).status_code in (401, 403)
    target_sessions = [
        d for d in fake_db[SESSIONS_COLLECTION].docs if d["user_id"] == target_id
    ]
    assert target_sessions and all(
        d["revoked"] is True and d["revoked_reason"] == "account_suspended"
        for d in target_sessions
    )


def test_keepalive_performs_single_update_and_rejects_expired_or_revoked(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """POST /api/auth/session/keepalive uses passive auth and performs exactly one update."""
    _register(client, "kasingle@example.com")
    token = _login(client, "kasingle@example.com")["access_token"]
    with app.app_context():
        sid = decode_token(token)["sid"]

    sessions_col = fake_db[SESSIONS_COLLECTION]
    session_doc = next(d for d in sessions_col.docs if d["sid"] == sid)
    original_abs = session_doc["absolute_expires_at"]
    stale_ts = datetime.now(timezone.utc) - timedelta(minutes=5)
    session_doc["last_activity_at"] = stale_ts

    # Verify exactly ONE update_one call occurs (passive decorator does not double-touch).
    with patch.object(
        sessions_col, "update_one", wraps=sessions_col.update_one
    ) as mock_update:
        resp = client.post("/api/auth/session/keepalive", headers=_auth_header(token))
    assert resp.status_code == 200
    assert mock_update.call_count == 1
    assert session_doc["last_activity_at"] > stale_ts
    assert session_doc["absolute_expires_at"] == original_abs

    # Idle-expired session is rejected by keepalive.
    session_doc["last_activity_at"] = datetime.now(timezone.utc) - timedelta(minutes=31)
    assert (
        client.post("/api/auth/session/keepalive", headers=_auth_header(token)).status_code
        == 401
    )

    # Absolute-expired session is rejected by keepalive even with recent activity.
    now = datetime.now(timezone.utc)
    session_doc["last_activity_at"] = now - timedelta(minutes=1)
    session_doc["absolute_expires_at"] = now - timedelta(seconds=5)
    assert (
        client.post("/api/auth/session/keepalive", headers=_auth_header(token)).status_code
        == 401
    )

    # Revoked session is rejected by keepalive.
    session_doc["absolute_expires_at"] = now + timedelta(hours=7)
    session_doc["revoked"] = True
    assert (
        client.post("/api/auth/session/keepalive", headers=_auth_header(token)).status_code
        == 401
    )


def test_cross_user_session_ownership_rejected(
    app: Flask, client: FlaskClient, fake_db: AnalysisFakeDatabase
) -> None:
    """A JWT belonging to User B cannot reuse User A's session ID."""
    _register(client, "owner.a@example.com")
    user_b_id = _register(client, "attacker.b@example.com")
    token_a = _login(client, "owner.a@example.com")["access_token"]
    with app.app_context():
        sid_a = decode_token(token_a)["sid"]
        forged_b = create_access_token(
            identity=user_b_id,
            additional_claims={"role": "user", "tv": 0, "sid": sid_a},
        )

    assert client.get("/api/auth/me", headers=_auth_header(forged_b)).status_code == 401
    assert (
        client.post("/api/auth/session/keepalive", headers=_auth_header(forged_b)).status_code
        == 401
    )
    # Legitimate owner A's session remains unaffected.
    assert client.get("/api/auth/me", headers=_auth_header(token_a)).status_code == 200


