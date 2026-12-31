"""Comprehensive Pytest suite for Milestone 3 authentication and profiles.

All tests run against an isolated in-memory fake MongoDB database and a fake
EmailService so real Atlas data and external email servers are never touched.
"""

import copy
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from bson import ObjectId
from flask import Flask
from flask.testing import FlaskClient
from flask_jwt_extended import create_access_token
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.token_model import (
    PASSWORD_RESET_TOKENS_COLLECTION,
    TOKEN_BLOCKLIST_COLLECTION,
    hash_reset_token,
)
from app.models.user_model import ROLE_ADMIN, USERS_COLLECTION
from app.services.email_service import EmailDeliveryResult, EmailService
from app.services.session_service import create_session


class FakeInsertResult:
    """Minimal stand-in for PyMongo InsertOneResult."""

    def __init__(self, inserted_id: Any) -> None:
        self.inserted_id = inserted_id


class FakeUpdateResult:
    """Minimal stand-in for PyMongo UpdateResult."""

    def __init__(self, matched_count: int, modified_count: int) -> None:
        self.matched_count = matched_count
        self.modified_count = modified_count


def _to_utc(value: Any) -> Any:
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _matches_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, expected in query.items():
        actual = doc.get(key)
        if isinstance(expected, dict):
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


class FakeCollection:
    """Thread-safe-enough in-memory MongoDB collection supporting unique indexes."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []
        self._unique_fields: set[str] = set()

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        index_meta = {"keys": keys, **kwargs}
        self.indexes.append(index_meta)
        if kwargs.get("unique") and len(keys) == 1:
            self._unique_fields.add(keys[0][0])
        return kwargs.get("name", "idx")

    def _check_unique(self, doc: dict[str, Any], ignore_id: Any = None) -> None:
        for field in self._unique_fields:
            if field not in doc:
                continue
            for existing in self.docs:
                if ignore_id is not None and existing.get("_id") == ignore_id:
                    continue
                if existing.get(field) == doc.get(field):
                    raise DuplicateKeyError(f"Duplicate value on {field}")

    def insert_one(self, document: dict[str, Any]) -> FakeInsertResult:
        stored = copy.deepcopy(document)
        if "_id" not in stored:
            stored["_id"] = ObjectId()
        self._check_unique(stored)
        self.docs.append(stored)
        return FakeInsertResult(stored["_id"])

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if _matches_filter(doc, query):
                return copy.deepcopy(doc)
        return None

    def update_one(
        self, query: dict[str, Any], update: dict[str, Any]
    ) -> FakeUpdateResult:
        for doc in self.docs:
            if _matches_filter(doc, query):
                candidate = copy.deepcopy(doc)
                if "$set" in update:
                    candidate.update(copy.deepcopy(update["$set"]))
                if "$inc" in update:
                    for field, delta in update["$inc"].items():
                        current = candidate.get(field, 0)
                        if current is None:
                            current = 0
                        candidate[field] = current + delta
                if "$unset" in update:
                    for field in update["$unset"]:
                        candidate.pop(field, None)
                self._check_unique(candidate, ignore_id=doc["_id"])
                doc.clear()
                doc.update(candidate)
                return FakeUpdateResult(1, 1)
        return FakeUpdateResult(0, 0)

    def update_many(
        self, query: dict[str, Any], update: dict[str, Any]
    ) -> FakeUpdateResult:
        matched = 0
        for doc in self.docs:
            if _matches_filter(doc, query):
                if "$set" in update:
                    doc.update(copy.deepcopy(update["$set"]))
                matched += 1
        return FakeUpdateResult(matched, matched)

    def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        return_document: Any = ReturnDocument.BEFORE,
    ) -> dict[str, Any] | None:
        for doc in self.docs:
            if _matches_filter(doc, query):
                before = copy.deepcopy(doc)
                candidate = copy.deepcopy(doc)
                if "$set" in update:
                    candidate.update(copy.deepcopy(update["$set"]))
                self._check_unique(candidate, ignore_id=doc["_id"])
                doc.clear()
                doc.update(candidate)
                if return_document == ReturnDocument.AFTER:
                    return copy.deepcopy(doc)
                return before
        return None


class FakeDatabase:
    """In-memory MongoDB database container mapping collection names to FakeCollection."""

    def __init__(self) -> None:
        self._collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        if name not in self._collections:
            self._collections[name] = FakeCollection(name)
        return self._collections[name]


class RecordingEmailService(EmailService):
    """Fake email service that records outgoing reset links in memory."""

    def __init__(self, mode: str = "sent") -> None:
        self.mode = mode
        self.messages: list[tuple[str, str]] = []

    def send_password_reset_email(
        self, recipient_email: str, reset_link: str
    ) -> EmailDeliveryResult:
        if self.mode == "not_configured":
            return EmailDeliveryResult(
                sent=False,
                status="not_configured",
                message="Email delivery service is not configured.",
            )
        self.messages.append((recipient_email, reset_link))
        return EmailDeliveryResult(sent=True, status="sent", message="Sent.")


def _extract_token_from_link(reset_link: str) -> str:
    parsed = urlparse(reset_link)
    return parse_qs(parsed.query)["token"][0]


def _register_sample_user(
    client: FlaskClient,
    email: str = "user@example.com",
    password: str = "ExamplePassword123",
    full_name: str = "Sample User",
    phone: str = "9876543210",
    extra: dict[str, Any] | None = None,
):
    payload: dict[str, Any] = {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "password": password,
    }
    if extra:
        payload.update(extra)
    return client.post("/api/auth/register", json=payload)


def _login_user(
    client: FlaskClient,
    email: str = "user@example.com",
    password: str = "ExamplePassword123",
):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def fake_email() -> RecordingEmailService:
    return RecordingEmailService()


@pytest.fixture
def app(fake_db: FakeDatabase, fake_email: RecordingEmailService) -> Flask:
    application = create_app("testing")
    application.extensions["mongo_db"] = fake_db
    application.extensions["mongo_state"] = "connected"
    application.extensions["email_service"] = fake_email
    ensure_mongo_indexes(fake_db, app=application)  # type: ignore[arg-type]
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def test_mongo_indexes_created(fake_db: FakeDatabase, app: Flask) -> None:
    """Required unique and TTL indexes are registered on all auth collections."""
    user_indexes = {idx["name"]: idx for idx in fake_db[USERS_COLLECTION].indexes}
    assert user_indexes["uniq_users_email"]["unique"] is True

    blocklist_indexes = {
        idx["name"]: idx for idx in fake_db[TOKEN_BLOCKLIST_COLLECTION].indexes
    }
    assert blocklist_indexes["uniq_blocklist_jti"]["unique"] is True
    assert blocklist_indexes["ttl_blocklist_expires_at"]["expireAfterSeconds"] == 0

    reset_indexes = {
        idx["name"]: idx for idx in fake_db[PASSWORD_RESET_TOKENS_COLLECTION].indexes
    }
    assert reset_indexes["uniq_reset_token_hash"]["unique"] is True
    assert reset_indexes["ttl_reset_expires_at"]["expireAfterSeconds"] == 0


def test_register_success_and_password_hashing(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Registration normalizes email, hashes password, forces role='user', and sanitizes output."""
    response = _register_sample_user(
        client,
        email="  USER@Example.COM ",
        extra={"role": "admin", "is_active": False},
    )

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["success"] is True
    user = payload["data"]["user"]
    assert user["email"] == "user@example.com"
    assert user["role"] == "user"
    assert user["is_active"] is True
    assert "password" not in user
    assert "password_hash" not in user

    stored = fake_db[USERS_COLLECTION].find_one({"email": "user@example.com"})
    assert stored is not None
    assert stored["role"] == "user"
    assert stored["is_active"] is True
    assert stored["password_hash"] != "ExamplePassword123"
    assert check_password_hash(stored["password_hash"], "ExamplePassword123")


def test_register_duplicate_email_rejected(client: FlaskClient) -> None:
    """Duplicate email registration fails with 409 regardless of casing."""
    first = _register_sample_user(client, email="dup@example.com")
    second = _register_sample_user(client, email="  DUP@example.com ")

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.get_json()["success"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"full_name": "A", "email": "a@example.com", "phone": "9876543210", "password": "Password1"},
        {"full_name": "Valid User", "email": "not-an-email", "phone": "9876543210", "password": "Password1"},
        {"full_name": "Valid User", "email": "a@example.com", "phone": "12", "password": "Password1"},
        {"full_name": "Valid User", "email": "a@example.com", "phone": "9876543210", "password": "short1"},
        {"full_name": "Valid User", "email": "a@example.com", "phone": "9876543210", "password": "OnlyLettersPassword"},
    ],
)
def test_register_invalid_data(client: FlaskClient, payload: dict[str, Any]) -> None:
    """Invalid registration payloads return consistent 400 JSON errors."""
    response = client.post("/api/auth/register", json=payload)

    assert response.status_code == 400
    body = response.get_json()
    assert body["success"] is False
    assert body["error"] == "Bad Request"


def test_register_non_json_rejected(client: FlaskClient) -> None:
    """Non-JSON requests return 400."""
    response = client.post("/api/auth/register", data="plain text")
    assert response.status_code == 400
    assert response.get_json()["success"] is False


def test_login_success_and_me_endpoint(client: FlaskClient) -> None:
    """Valid login returns JWT and sanitized user; /api/auth/me works with it."""
    _register_sample_user(client)
    login_resp = _login_user(client, email="USER@example.com")

    assert login_resp.status_code == 200
    body = login_resp.get_json()
    assert body["success"] is True
    assert body["message"] == "Login successful"
    token = body["data"]["access_token"]
    assert isinstance(token, str) and len(token) > 20
    assert "password_hash" not in body["data"]["user"]
    assert body["data"]["user"]["role"] == "user"

    me_resp = client.get("/api/auth/me", headers=_auth_header(token))
    assert me_resp.status_code == 200
    assert me_resp.get_json()["data"]["user"]["email"] == "user@example.com"


def test_login_invalid_credentials_no_enumeration(client: FlaskClient) -> None:
    """Wrong password and unknown email produce identical generic 401 responses."""
    _register_sample_user(client)
    wrong_pw = _login_user(client, email="user@example.com", password="WrongPassword1")
    unknown = _login_user(client, email="ghost@example.com", password="WrongPassword1")

    assert wrong_pw.status_code == 401
    assert unknown.status_code == 401
    assert wrong_pw.get_json() == unknown.get_json()


def test_login_inactive_user_rejected(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Inactive users cannot log in even with valid credentials."""
    _register_sample_user(client)
    fake_db[USERS_COLLECTION].update_one(
        {"email": "user@example.com"}, {"$set": {"is_active": False}}
    )
    response = _login_user(client)

    assert response.status_code == 403
    assert response.get_json()["success"] is False


def test_jwt_missing_invalid_and_expired_tokens(app: Flask, client: FlaskClient) -> None:
    """Protected routes reject missing, malformed, and expired JWT tokens with 401."""
    missing = client.get("/api/auth/me")
    assert missing.status_code == 401
    assert missing.get_json()["message"] == "Authentication token is required."

    invalid = client.get("/api/auth/me", headers=_auth_header("not.a.valid.jwt"))
    assert invalid.status_code == 401
    assert invalid.get_json()["message"] == "Invalid authentication token."

    with app.app_context():
        expired_token = create_access_token(
            identity=str(ObjectId()),
            expires_delta=timedelta(seconds=-10),
        )
    expired = client.get("/api/auth/me", headers=_auth_header(expired_token))
    assert expired.status_code == 401
    assert expired.get_json()["message"] == "Authentication token has expired."


def test_logout_revokes_token_in_blocklist(client: FlaskClient) -> None:
    """Revoked JWT tokens cannot be reused after POST /api/auth/logout."""
    _register_sample_user(client)
    token = _login_user(client).get_json()["data"]["access_token"]

    logout_resp = client.post("/api/auth/logout", headers=_auth_header(token))
    assert logout_resp.status_code == 200
    assert logout_resp.get_json()["success"] is True

    me_after = client.get("/api/auth/me", headers=_auth_header(token))
    assert me_after.status_code == 401
    assert me_after.get_json()["message"] == "Authentication token has been revoked."

    profile_after = client.get("/api/users/profile", headers=_auth_header(token))
    assert profile_after.status_code == 401


def test_profile_get_update_and_prevent_role_escalation(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Users can read and update own name/phone, but cannot alter role/status/password."""
    _register_sample_user(client)
    token = _login_user(client).get_json()["data"]["access_token"]

    get_resp = client.get("/api/users/profile", headers=_auth_header(token))
    assert get_resp.status_code == 200
    assert get_resp.get_json()["data"]["user"]["full_name"] == "Sample User"

    update_resp = client.put(
        "/api/users/profile",
        headers=_auth_header(token),
        json={
            "full_name": "Updated Name",
            "phone": "+91 9876543211",
            "role": "admin",
            "is_active": False,
            "password_hash": "tampered",
        },
    )
    assert update_resp.status_code == 200
    user = update_resp.get_json()["data"]["user"]
    assert user["full_name"] == "Updated Name"
    assert user["phone"] == "+91 9876543211"
    assert user["role"] == "user"
    assert user["is_active"] is True

    stored = fake_db[USERS_COLLECTION].find_one({"email": "user@example.com"})
    assert stored is not None
    assert stored["role"] == "user"
    assert stored["is_active"] is True
    assert stored["password_hash"] != "tampered"

    only_disallowed = client.put(
        "/api/users/profile",
        headers=_auth_header(token),
        json={"role": "admin"},
    )
    assert only_disallowed.status_code == 400


def test_change_password_flow(client: FlaskClient) -> None:
    """Change password verifies current password and updates hash securely."""
    _register_sample_user(client)
    token = _login_user(client).get_json()["data"]["access_token"]

    bad_current = client.put(
        "/api/users/change-password",
        headers=_auth_header(token),
        json={"current_password": "WrongPassword1", "new_password": "NewPassword456"},
    )
    assert bad_current.status_code == 401

    same_pw = client.put(
        "/api/users/change-password",
        headers=_auth_header(token),
        json={"current_password": "ExamplePassword123", "new_password": "ExamplePassword123"},
    )
    assert same_pw.status_code == 400

    success = client.put(
        "/api/users/change-password",
        headers=_auth_header(token),
        json={"current_password": "ExamplePassword123", "new_password": "NewPassword456"},
    )
    assert success.status_code == 200

    assert _login_user(client, password="ExamplePassword123").status_code == 401
    assert _login_user(client, password="NewPassword456").status_code == 200


def test_forgot_and_reset_password_flow(
    client: FlaskClient, fake_db: FakeDatabase, fake_email: RecordingEmailService
) -> None:
    """Forgot-password hashes tokens, hides them from API, and reset consumes them atomically."""
    _register_sample_user(client)

    unknown_resp = client.post(
        "/api/auth/forgot-password", json={"email": "nobody@example.com"}
    )
    known_resp = client.post(
        "/api/auth/forgot-password", json={"email": "user@example.com"}
    )

    assert unknown_resp.status_code == 200
    assert known_resp.status_code == 200
    assert unknown_resp.get_json() == known_resp.get_json()
    assert "data" not in known_resp.get_json()

    # Only the registered user receives a reset email.
    assert len(fake_email.messages) == 1
    recipient, reset_link = fake_email.messages[0]
    assert recipient == "user@example.com"
    raw_token = _extract_token_from_link(reset_link)

    # Only the SHA-256 hash is stored in MongoDB, never the raw token.
    stored_token = fake_db[PASSWORD_RESET_TOKENS_COLLECTION].find_one(
        {"token_hash": hash_reset_token(raw_token)}
    )
    assert stored_token is not None
    assert stored_token["used"] is False
    assert raw_token not in str(stored_token)

    reset_resp = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token, "new_password": "ResetPassword789"},
    )
    assert reset_resp.status_code == 200

    # Reusing the same token must fail.
    reuse_resp = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherPassword999"},
    )
    assert reuse_resp.status_code == 400

    assert _login_user(client, password="ExamplePassword123").status_code == 401
    assert _login_user(client, password="ResetPassword789").status_code == 200


def test_forgot_password_when_email_not_configured(
    app: Flask, client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Missing SMTP config logs safely and returns the generic response."""
    app.extensions["email_service"] = RecordingEmailService(mode="not_configured")
    _register_sample_user(client)

    resp = client.post("/api/auth/forgot-password", json={"email": "user@example.com"})
    assert resp.status_code == 200
    assert "data" not in resp.get_json()
    assert len(fake_db[PASSWORD_RESET_TOKENS_COLLECTION].docs) == 1


def test_expired_reset_token_rejected(
    client: FlaskClient, fake_db: FakeDatabase, fake_email: RecordingEmailService
) -> None:
    """Expired reset tokens are rejected with 400 and do not change password."""
    _register_sample_user(client)
    client.post("/api/auth/forgot-password", json={"email": "user@example.com"})
    raw_token = _extract_token_from_link(fake_email.messages[0][1])

    fake_db[PASSWORD_RESET_TOKENS_COLLECTION].update_one(
        {"token_hash": hash_reset_token(raw_token)},
        {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}},
    )

    resp = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token, "new_password": "ExpiredAttempt123"},
    )
    assert resp.status_code == 400
    assert _login_user(client, password="ExamplePassword123").status_code == 200


def test_role_based_authorization(client: FlaskClient, fake_db: FakeDatabase) -> None:
    """Regular users receive 403 on admin-only endpoint; admins receive 200."""
    _register_sample_user(client, email="normal@example.com")
    _register_sample_user(client, email="admin@example.com")

    # Promote admin directly in the database (never allowed via API).
    fake_db[USERS_COLLECTION].update_one(
        {"email": "admin@example.com"}, {"$set": {"role": ROLE_ADMIN}}
    )

    user_token = _login_user(client, email="normal@example.com").get_json()["data"]["access_token"]
    admin_token = _login_user(client, email="admin@example.com").get_json()["data"]["access_token"]

    user_resp = client.get("/api/users/admin-check", headers=_auth_header(user_token))
    assert user_resp.status_code == 403
    assert user_resp.get_json()["success"] is False

    admin_resp = client.get("/api/users/admin-check", headers=_auth_header(admin_token))
    assert admin_resp.status_code == 200
    assert admin_resp.get_json()["data"]["role"] == ROLE_ADMIN


# ---------------------------------------------------------------------------
# Phase 3D.4B – JWT session invalidation regression tests
# ---------------------------------------------------------------------------


def test_password_change_invalidates_old_jwt_and_sets_audit_timestamp(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Changing password immediately revokes prior JWTs and allows new login."""
    _register_sample_user(client)
    old_token = _login_user(client).get_json()["data"]["access_token"]
    assert client.get("/api/auth/me", headers=_auth_header(old_token)).status_code == 200

    change_resp = client.put(
        "/api/users/change-password",
        headers=_auth_header(old_token),
        json={"current_password": "ExamplePassword123", "new_password": "NewPassword456"},
    )
    assert change_resp.status_code == 200

    # Prior JWT must be rejected immediately (same second, no iat race).
    me_old = client.get("/api/auth/me", headers=_auth_header(old_token))
    assert me_old.status_code == 401
    assert me_old.get_json()["success"] is False

    stored = fake_db[USERS_COLLECTION].find_one({"email": "user@example.com"})
    assert stored is not None
    assert stored["token_version"] == 1
    assert isinstance(stored.get("password_changed_at"), datetime)

    # New login immediately works in the same second.
    new_token = _login_user(client, password="NewPassword456").get_json()["data"]["access_token"]
    assert client.get("/api/auth/me", headers=_auth_header(new_token)).status_code == 200


def test_password_reset_invalidates_multiple_existing_jwts(
    client: FlaskClient, fake_db: FakeDatabase, fake_email: RecordingEmailService
) -> None:
    """Resetting password invalidates all prior sessions while keeping reset single-use."""
    _register_sample_user(client)
    tok_desktop = _login_user(client).get_json()["data"]["access_token"]
    tok_mobile = _login_user(client).get_json()["data"]["access_token"]

    assert client.get("/api/auth/me", headers=_auth_header(tok_desktop)).status_code == 200
    assert client.get("/api/auth/me", headers=_auth_header(tok_mobile)).status_code == 200

    client.post("/api/auth/forgot-password", json={"email": "user@example.com"})
    raw_token = _extract_token_from_link(fake_email.messages[0][1])

    reset_resp = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token, "new_password": "ResetPassword789"},
    )
    assert reset_resp.status_code == 200

    # Both pre-reset tokens must fail immediately.
    assert client.get("/api/auth/me", headers=_auth_header(tok_desktop)).status_code == 401
    assert client.get("/api/auth/me", headers=_auth_header(tok_mobile)).status_code == 401

    # Single-use reset token still rejects reuse.
    assert (
        client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "ThirdPassword999"},
        ).status_code
        == 400
    )

    stored = fake_db[USERS_COLLECTION].find_one({"email": "user@example.com"})
    assert stored is not None
    assert stored["token_version"] == 1
    assert isinstance(stored.get("password_changed_at"), datetime)

    fresh_token = _login_user(client, password="ResetPassword789").get_json()["data"]["access_token"]
    assert client.get("/api/auth/me", headers=_auth_header(fresh_token)).status_code == 200


def test_password_change_does_not_affect_other_user_sessions(client: FlaskClient) -> None:
    """User A changing password never invalidates User B's active JWT."""
    _register_sample_user(client, email="alice@example.com")
    _register_sample_user(client, email="bob@example.com")

    token_a = _login_user(client, email="alice@example.com").get_json()["data"]["access_token"]
    token_b = _login_user(client, email="bob@example.com").get_json()["data"]["access_token"]

    resp = client.put(
        "/api/users/change-password",
        headers=_auth_header(token_a),
        json={"current_password": "ExamplePassword123", "new_password": "AliceNewPassword1"},
    )
    assert resp.status_code == 200
    assert client.get("/api/auth/me", headers=_auth_header(token_a)).status_code == 401
    assert client.get("/api/auth/me", headers=_auth_header(token_b)).status_code == 200


def test_legacy_user_and_legacy_jwt_compatibility_and_invalidation(
    app: Flask, client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Legacy users/JWTs lacking token_version and tv stay valid until password change."""
    reg = _register_sample_user(client, email="legacy@example.com")
    user_id = reg.get_json()["data"]["user"]["id"]

    # Simulate legacy MongoDB record without token_version.
    fake_db[USERS_COLLECTION].update_one(
        {"email": "legacy@example.com"},
        {"$unset": {"token_version": ""}},
    )

    # Simulate legacy JWT without 'tv' claim (bound to a valid active session).
    with app.app_context():
        sid, _meta = create_session(
            fake_db, user_id=user_id, auth_method="password"  # type: ignore[arg-type]
        )
        legacy_token = create_access_token(
            identity=user_id,
            additional_claims={"role": "user", "sid": sid},
        )

    assert client.get("/api/auth/me", headers=_auth_header(legacy_token)).status_code == 200

    # Password change increments missing token_version (0 -> 1) and invalidates legacy token.
    change_resp = client.put(
        "/api/users/change-password",
        headers=_auth_header(legacy_token),
        json={"current_password": "ExamplePassword123", "new_password": "LegacyNewPassword1"},
    )
    assert change_resp.status_code == 200
    assert client.get("/api/auth/me", headers=_auth_header(legacy_token)).status_code == 401

    stored = fake_db[USERS_COLLECTION].find_one({"email": "legacy@example.com"})
    assert stored is not None and stored["token_version"] == 1


@pytest.mark.parametrize("bad_tv", ["1", "0", True, False, None, 1.5])
def test_malformed_tv_claim_rejected_with_401(
    app: Flask, client: FlaskClient, fake_db: FakeDatabase, bad_tv: Any
) -> None:
    """Non-integer or boolean 'tv' claims must fail closed with HTTP 401."""
    reg = _register_sample_user(client, email="badtv@example.com")
    user_id = reg.get_json()["data"]["user"]["id"]

    with app.app_context():
        sid, _meta = create_session(
            fake_db, user_id=user_id, auth_method="password"  # type: ignore[arg-type]
        )
        tampered = create_access_token(
            identity=user_id,
            additional_claims={"role": "user", "tv": bad_tv, "sid": sid},
        )

    resp = client.get("/api/auth/me", headers=_auth_header(tampered))
    assert resp.status_code == 401
    assert resp.get_json()["success"] is False


def test_logout_blocklist_does_not_increment_token_version(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Explicit logout revokes only that token JTI without invalidating sibling sessions."""
    _register_sample_user(client, email="logouttv@example.com")
    tok1 = _login_user(client, email="logouttv@example.com").get_json()["data"]["access_token"]
    tok2 = _login_user(client, email="logouttv@example.com").get_json()["data"]["access_token"]

    assert client.post("/api/auth/logout", headers=_auth_header(tok1)).status_code == 200
    assert client.get("/api/auth/me", headers=_auth_header(tok1)).status_code == 401
    assert client.get("/api/auth/me", headers=_auth_header(tok2)).status_code == 200

    stored = fake_db[USERS_COLLECTION].find_one({"email": "logouttv@example.com"})
    assert stored is not None and stored["token_version"] == 0


def test_internal_session_fields_not_exposed_in_serialized_user(
    client: FlaskClient,
) -> None:
    """token_version and password_changed_at never leak in auth/profile responses."""
    reg = _register_sample_user(client, email="privacy@example.com")
    reg_user = reg.get_json()["data"]["user"]
    assert "token_version" not in reg_user
    assert "password_changed_at" not in reg_user

    token = _login_user(client, email="privacy@example.com").get_json()["data"]["access_token"]
    me_user = client.get("/api/auth/me", headers=_auth_header(token)).get_json()["data"]["user"]
    assert "token_version" not in me_user
    assert "password_changed_at" not in me_user

    prof_user = client.get("/api/users/profile", headers=_auth_header(token)).get_json()["data"]["user"]
    assert "token_version" not in prof_user
    assert "password_changed_at" not in prof_user


def test_profile_location_bio_validation_and_persistence(
    client: FlaskClient,
) -> None:
    """Users can save/clear location & bio; invalid lengths/types return 400."""
    _register_sample_user(client, email="locbio@example.com")
    token = _login_user(client, email="locbio@example.com").get_json()["data"]["access_token"]

    upd = client.put(
        "/api/users/profile",
        headers=_auth_header(token),
        json={"location": "  Bengaluru,   India  ", "bio": "Looking for backend roles.\n"},
    )
    assert upd.status_code == 200
    user = upd.get_json()["data"]["user"]
    assert user["location"] == "Bengaluru, India"
    assert user["bio"] == "Looking for backend roles."
    assert user["has_password"] is True
    assert "password_hash" not in user

    refetched = client.get("/api/users/profile", headers=_auth_header(token)).get_json()["data"]["user"]
    assert refetched["location"] == "Bengaluru, India"
    assert refetched["bio"] == "Looking for backend roles."

    for bad_payload in (
        {"location": "x" * 121},
        {"location": 123},
        {"location": "bad\x00loc"},
        {"bio": "b" * 501},
        {"bio": ["not-a-string"]},
        {"bio": "bad\x07bio"},
    ):
        resp = client.put("/api/users/profile", headers=_auth_header(token), json=bad_payload)
        assert resp.status_code == 400


def test_alert_preferences_defaults_updates_validation_and_isolation(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Legacy users get safe defaults; updates validate booleans and stay isolated."""
    _register_sample_user(client, email="prefsa@example.com")
    _register_sample_user(client, email="prefsb@example.com")

    # Simulate legacy user document missing location, bio, and alert_preferences.
    fake_db[USERS_COLLECTION].update_one(
        {"email": "prefsa@example.com"},
        {"$unset": {"location": "", "bio": "", "alert_preferences": ""}},
    )

    tok_a = _login_user(client, email="prefsa@example.com").get_json()["data"]["access_token"]
    tok_b = _login_user(client, email="prefsb@example.com").get_json()["data"]["access_token"]

    get_a = client.get("/api/users/preferences", headers=_auth_header(tok_a))
    assert get_a.status_code == 200
    assert get_a.get_json()["data"]["alert_preferences"] == {
        "email_alerts": True,
        "high_risk_push": True,
        "weekly_digest": False,
    }

    # Partial update modifies only the requested key and ignores spoofed fields.
    put_a = client.put(
        "/api/users/preferences",
        headers=_auth_header(tok_a),
        json={"email_alerts": False, "weekly_digest": True, "role": "admin"},
    )
    assert put_a.status_code == 200
    prefs_a = put_a.get_json()["data"]["alert_preferences"]
    assert prefs_a == {
        "email_alerts": False,
        "high_risk_push": True,
        "weekly_digest": True,
    }
    assert put_a.get_json()["data"]["user"]["role"] == "user"

    # Cross-user isolation: User B remains at defaults.
    prefs_b = client.get("/api/users/preferences", headers=_auth_header(tok_b)).get_json()["data"]["alert_preferences"]
    assert prefs_b == {
        "email_alerts": True,
        "high_risk_push": True,
        "weekly_digest": False,
    }

    # Invalid boolean values and empty/disallowed payloads return 400.
    for bad_payload in (
        {},
        {"role": "admin"},
        {"email_alerts": "true"},
        {"high_risk_push": 1},
        {"weekly_digest": None},
    ):
        resp = client.put("/api/users/preferences", headers=_auth_header(tok_a), json=bad_payload)
        assert resp.status_code == 400


def test_has_password_indicator_for_google_only_user(
    app: Flask, client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Google-only accounts report has_password=False without leaking password_hash."""
    from unittest.mock import patch

    app.config["GOOGLE_CLIENT_ID"] = "test-cid.apps.googleusercontent.com"
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value={
            "sub": "google-haspw-sub",
            "email": "googleonly@example.com",
            "name": "Google Only",
            "email_verified": True,
            "iss": "https://accounts.google.com",
            "aud": "test-cid.apps.googleusercontent.com",
        },
    ):
        resp = client.post("/api/auth/google", json={"id_token": "mock-token"})

    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["user"]["has_password"] is False
    assert "password_hash" not in data["user"]

    profile = client.get("/api/users/profile", headers=_auth_header(data["access_token"])).get_json()["data"]["user"]
    assert profile["has_password"] is False
    assert "password_hash" not in profile
