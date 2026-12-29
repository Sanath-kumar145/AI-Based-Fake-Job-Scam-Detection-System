"""Unit tests for Google Signup & Signin (POST /api/auth/google).

IMPORTANT: These tests MOCK Google's `verify_oauth2_token` verification call and
use an in-memory FakeDatabase. They do NOT verify real Google OAuth tokens or
touch MongoDB Atlas.
"""

import logging
from unittest.mock import patch

import pytest
from flask import Flask
from flask.testing import FlaskClient
from google.auth.exceptions import TransportError
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.user_model import ROLE_ADMIN, USERS_COLLECTION
from tests.test_auth import FakeDatabase

TEST_GOOGLE_CLIENT_ID = "test-client-id.apps.googleusercontent.com"


def _make_google_claims(
    sub: str = "google-sub-12345",
    email: str = "GoogleUser@Example.com",
    name: str = "Google Sample User",
    email_verified: bool = True,
    iss: str = "https://accounts.google.com",
    aud: str = TEST_GOOGLE_CLIENT_ID,
) -> dict:
    return {
        "sub": sub,
        "email": email,
        "name": name,
        "email_verified": email_verified,
        "iss": iss,
        "aud": aud,
    }


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def app(fake_db: FakeDatabase) -> Flask:
    application = create_app("testing")
    application.config["GOOGLE_CLIENT_ID"] = TEST_GOOGLE_CLIENT_ID
    application.extensions["mongo_db"] = fake_db
    application.extensions["mongo_state"] = "connected"
    ensure_mongo_indexes(fake_db, app=application)  # type: ignore[arg-type]
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def test_google_sub_unique_sparse_index_created(
    fake_db: FakeDatabase, app: Flask
) -> None:
    """users collection defines a unique sparse index on google_sub."""
    indexes = {idx["name"]: idx for idx in fake_db[USERS_COLLECTION].indexes}
    assert indexes["uniq_users_google_sub"]["unique"] is True
    assert indexes["uniq_users_google_sub"]["sparse"] is True
    assert indexes["uniq_users_google_sub"]["keys"] == [("google_sub", 1)]


def test_google_signup_success_ignores_client_spoofed_fields(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """New verified Google user is created with role='user', phone=None, and JWT issued."""
    claims = _make_google_claims()
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ) as mock_verify:
        resp = client.post(
            "/api/auth/google",
            json={
                "id_token": "mock-valid-google-id-token",
                "email": "spoofed@evil.com",
                "full_name": "Spoofed Admin",
                "role": "admin",
            },
        )

    assert resp.status_code == 200
    mock_verify.assert_called_once()
    body = resp.get_json()
    assert body["success"] is True
    assert body["message"] == "Google authentication successful"
    assert isinstance(body["data"]["access_token"], str)

    user = body["data"]["user"]
    assert user["email"] == "googleuser@example.com"
    assert user["full_name"] == "Google Sample User"
    assert user["phone"] is None
    assert user["role"] == "user"
    assert user["is_active"] is True
    assert "password_hash" not in user
    assert "google_sub" not in user

    stored = fake_db[USERS_COLLECTION].find_one({"google_sub": "google-sub-12345"})
    assert stored is not None
    assert stored["role"] == "user"
    assert "password_hash" not in stored


def test_google_signin_existing_google_account(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Existing Google user signs in by google_sub without duplicating records."""
    claims = _make_google_claims()
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        first = client.post("/api/auth/google", json={"id_token": "tok-1"})
        second = client.post("/api/auth/google", json={"id_token": "tok-2"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.get_json()["data"]["user"]["id"] == second.get_json()["data"]["user"]["id"]
    assert len(fake_db[USERS_COLLECTION].docs) == 1


def test_google_signin_preserves_existing_admin_role(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Existing Google account promoted to admin keeps its admin role on signin."""
    claims = _make_google_claims(sub="admin-google-sub", email="admin@example.com")
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        client.post("/api/auth/google", json={"id_token": "tok-1"})
        fake_db[USERS_COLLECTION].update_one(
            {"google_sub": "admin-google-sub"}, {"$set": {"role": ROLE_ADMIN}}
        )
        resp = client.post("/api/auth/google", json={"id_token": "tok-2"})

    assert resp.status_code == 200
    assert resp.get_json()["data"]["user"]["role"] == ROLE_ADMIN
    token = resp.get_json()["data"]["access_token"]
    admin_resp = client.get(
        "/api/users/admin-check", headers={"Authorization": f"Bearer {token}"}
    )
    assert admin_resp.status_code == 200


def test_google_invalid_token_rejected_and_not_logged(
    client: FlaskClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Invalid Google token returns 401 and raw token is never logged."""
    secret_tok = "raw-google-id-token-must-not-log"
    with caplog.at_level(logging.WARNING):
        with patch(
            "app.services.google_auth_service.google_id_token.verify_oauth2_token",
            side_effect=ValueError(f"Bad signature for {secret_tok}"),
        ):
            resp = client.post("/api/auth/google", json={"id_token": secret_tok})

    assert resp.status_code == 401
    assert resp.get_json()["success"] is False
    assert secret_tok not in resp.get_data(as_text=True)
    assert secret_tok not in caplog.text


def test_google_expired_token_rejected(client: FlaskClient) -> None:
    """Expired Google token raises ValueError inside google-auth and returns 401."""
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        side_effect=ValueError("Token expired"),
    ):
        resp = client.post("/api/auth/google", json={"id_token": "expired-token"})

    assert resp.status_code == 401
    assert resp.get_json()["message"] == "Invalid or expired Google ID token."


def test_google_incorrect_audience_rejected(client: FlaskClient) -> None:
    """Token minted for a different OAuth audience is rejected with 401."""
    claims = _make_google_claims(aud="different-client.apps.googleusercontent.com")
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        resp = client.post("/api/auth/google", json={"id_token": "wrong-aud-token"})

    assert resp.status_code == 401
    assert resp.get_json()["message"] == "Invalid Google token audience."


def test_google_invalid_issuer_rejected(client: FlaskClient) -> None:
    """Token with unexpected issuer is rejected with 401."""
    claims = _make_google_claims(iss="https://evil-issuer.example.com")
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        resp = client.post("/api/auth/google", json={"id_token": "wrong-iss-token"})

    assert resp.status_code == 401
    assert resp.get_json()["message"] == "Invalid Google token issuer."


def test_google_unverified_email_rejected(client: FlaskClient) -> None:
    """Unverified Google emails are rejected with 401."""
    claims = _make_google_claims(email_verified=False)
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        resp = client.post("/api/auth/google", json={"id_token": "unverified-token"})

    assert resp.status_code == 401
    assert resp.get_json()["message"] == "Google account email must be verified."


def test_google_inactive_user_rejected(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Inactive Google accounts cannot sign in."""
    claims = _make_google_claims(sub="inactive-sub", email="inactive@example.com")
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        client.post("/api/auth/google", json={"id_token": "tok-1"})
        fake_db[USERS_COLLECTION].update_one(
            {"google_sub": "inactive-sub"}, {"$set": {"is_active": False}}
        )
        resp = client.post("/api/auth/google", json={"id_token": "tok-2"})

    assert resp.status_code == 403
    assert resp.get_json()["success"] is False


def test_google_conflicting_sub_and_no_autolink_preserves_password_hash(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """Existing email/password user is NOT auto-linked and password_hash stays intact;
    conflicting google_sub for an existing email is rejected with 409."""
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Local User",
            "email": "shared@example.com",
            "phone": "9876543210",
            "password": "LocalPassword123",
        },
    )
    assert reg.status_code == 201
    original_user = fake_db[USERS_COLLECTION].find_one({"email": "shared@example.com"})
    original_hash = original_user["password_hash"]

    # Attempt Google login with matching email but no link -> must NOT auto-link.
    claims = _make_google_claims(sub="attacker-sub", email="shared@example.com")
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        conflict_local = client.post("/api/auth/google", json={"id_token": "tok-local"})

    assert conflict_local.status_code == 409
    after_user = fake_db[USERS_COLLECTION].find_one({"email": "shared@example.com"})
    assert after_user["password_hash"] == original_hash
    assert check_password_hash(after_user["password_hash"], "LocalPassword123")
    assert "google_sub" not in after_user

    # Existing email/password login still works.
    local_login = client.post(
        "/api/auth/login",
        json={"email": "shared@example.com", "password": "LocalPassword123"},
    )
    assert local_login.status_code == 200

    # Different google_sub for an email already tied to another google_sub -> 409.
    first_google = _make_google_claims(sub="real-sub-1", email="linked@example.com")
    conflicting_google = _make_google_claims(sub="other-sub-2", email="linked@example.com")
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=first_google,
    ):
        assert client.post("/api/auth/google", json={"id_token": "tok-a"}).status_code == 200
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=conflicting_google,
    ):
        conflict_resp = client.post("/api/auth/google", json={"id_token": "tok-b"})
    assert conflict_resp.status_code == 409
    linked = fake_db[USERS_COLLECTION].find_one({"email": "linked@example.com"})
    assert linked["google_sub"] == "real-sub-1"


def test_google_jwt_logout_and_revocation_work(client: FlaskClient) -> None:
    """JWT issued by Google auth can access /api/auth/me and is revoked on logout."""
    claims = _make_google_claims(sub="logout-sub", email="logout@example.com")
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        auth_resp = client.post("/api/auth/google", json={"id_token": "tok-logout"})

    token = auth_resp.get_json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/auth/me", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    revoked = client.get("/api/auth/me", headers=headers)
    assert revoked.status_code == 401
    assert revoked.get_json()["message"] == "Authentication token has been revoked."


def test_google_only_user_cannot_use_password_endpoints_unexpectedly(
    client: FlaskClient,
) -> None:
    """Google-only accounts fail password login generically (401) and change-password safely (400)."""
    claims = _make_google_claims(sub="gonly-sub", email="gonly@example.com")
    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        auth_resp = client.post("/api/auth/google", json={"id_token": "tok-gonly"})
    token = auth_resp.get_json()["data"]["access_token"]

    pw_login = client.post(
        "/api/auth/login",
        json={"email": "gonly@example.com", "password": "SomePassword123"},
    )
    assert pw_login.status_code == 401

    pw_change = client.put(
        "/api/users/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "SomePassword123", "new_password": "NewPassword456"},
    )
    assert pw_change.status_code == 400


def test_google_missing_client_id_and_missing_token_and_transport_error(
    app: Flask, client: FlaskClient
) -> None:
    """Returns 503 when GOOGLE_CLIENT_ID missing or transport fails; 400 when id_token missing."""
    missing_tok = client.post("/api/auth/google", json={})
    assert missing_tok.status_code == 400

    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        side_effect=TransportError("network unreachable"),
    ):
        transport_resp = client.post("/api/auth/google", json={"id_token": "tok"})
    assert transport_resp.status_code == 503

    app.config["GOOGLE_CLIENT_ID"] = None
    unconfigured = client.post("/api/auth/google", json={"id_token": "tok"})
    assert unconfigured.status_code == 503


def test_google_concurrent_duplicate_key_handled(
    client: FlaskClient, fake_db: FakeDatabase
) -> None:
    """DuplicateKeyError during insert resolves cleanly when same google_sub won race."""
    claims = _make_google_claims(sub="race-sub", email="race@example.com")
    users_col = fake_db[USERS_COLLECTION]
    original_insert = users_col.insert_one

    def racing_insert(doc):
        # Simulate another request inserting the exact same Google user first.
        original_insert(doc)
        raise DuplicateKeyError("concurrent insert")

    with patch(
        "app.services.google_auth_service.google_id_token.verify_oauth2_token",
        return_value=claims,
    ):
        with patch.object(users_col, "insert_one", side_effect=racing_insert):
            resp = client.post("/api/auth/google", json={"id_token": "tok-race"})

    assert resp.status_code == 200
    assert resp.get_json()["data"]["user"]["email"] == "race@example.com"
