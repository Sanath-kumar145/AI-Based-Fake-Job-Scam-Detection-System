"""Comprehensive isolated tests for Auth-2 Firebase Google Authentication.

All tests mock Firebase Admin SDK initialization and `verify_id_token` using an
in-memory FakeDatabase supporting `$or`, `$exists`, and sparse unique indexes.
No real Firebase project, service-account keys, or MongoDB Atlas cluster are used.
"""

import copy
import json
import logging
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from firebase_admin import auth as firebase_auth
from flask import Flask
from flask.testing import FlaskClient
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.user_model import ROLE_ADMIN, USERS_COLLECTION
from app.services.firebase_auth_service import reset_firebase_cache
from tests.test_auth import FakeCollection, FakeDatabase

TEST_FIREBASE_PROJECT_ID = "jobshield-test-project"
TEST_FAKE_CREDENTIALS_JSON = json.dumps(
    {
        "type": "service_account",
        "project_id": TEST_FIREBASE_PROJECT_ID,
        "private_key_id": "dummy-key-id",
        "private_key": "DUMMY_NOT_A_REAL_KEY",
        "client_email": "firebase-adminsdk@jobshield-test-project.iam.gserviceaccount.com",
    }
)


def _fb_matches_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, expected in query.items():
        if key == "$or":
            if not any(_fb_matches_filter(doc, clause) for clause in expected):
                return False
            continue
        if isinstance(expected, dict) and "$exists" in expected:
            exists = key in doc
            if exists != bool(expected["$exists"]):
                return False
            continue
        if doc.get(key) != expected:
            return False
    return True


class FirebaseFakeCollection(FakeCollection):
    """Extends FakeCollection with $or/$exists matching and sparse unique checks."""

    def _check_unique(self, doc: dict[str, Any], ignore_id: Any = None) -> None:
        for field in self._unique_fields:
            if field not in doc or doc.get(field) is None:
                continue
            for existing in self.docs:
                if ignore_id is not None and existing.get("_id") == ignore_id:
                    continue
                if existing.get(field) == doc.get(field):
                    raise DuplicateKeyError(f"Duplicate value on {field}")

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if _fb_matches_filter(doc, query):
                return copy.deepcopy(doc)
        return None

    def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        return_document: Any = ReturnDocument.BEFORE,
    ) -> dict[str, Any] | None:
        for idx, doc in enumerate(self.docs):
            if _fb_matches_filter(doc, query):
                before = copy.deepcopy(doc)
                updated = copy.deepcopy(doc)
                if "$set" in update:
                    updated.update(copy.deepcopy(update["$set"]))
                self._check_unique(updated, ignore_id=doc.get("_id"))
                self.docs[idx] = updated
                return (
                    copy.deepcopy(updated)
                    if return_document == ReturnDocument.AFTER
                    else before
                )
        return None


class FirebaseFakeDatabase(FakeDatabase):
    """FakeDatabase using FirebaseFakeCollection."""

    def __getitem__(self, name: str) -> FirebaseFakeCollection:
        if name not in self._collections:
            self._collections[name] = FirebaseFakeCollection(name)
        return self._collections[name]  # type: ignore[return-value]


def _make_firebase_claims(
    *,
    uid: str = "fb-uid-12345",
    email: str = "FirebaseUser@Example.com",
    name: str = "Firebase Sample User",
    email_verified: bool = True,
    provider: str = "google.com",
    google_sub: str | None = "google-sub-99999",
    aud: str = TEST_FIREBASE_PROJECT_ID,
    iss: str = f"https://securetoken.google.com/{TEST_FIREBASE_PROJECT_ID}",
) -> dict[str, Any]:
    identities: dict[str, list[str]] = {}
    if google_sub is not None:
        identities["google.com"] = [google_sub]
    return {
        "uid": uid,
        "sub": uid,
        "email": email,
        "name": name,
        "email_verified": email_verified,
        "aud": aud,
        "iss": iss,
        "firebase": {
            "sign_in_provider": provider,
            "identities": identities,
        },
    }


@pytest.fixture(autouse=True)
def _clean_firebase_state():
    reset_firebase_cache()
    yield
    reset_firebase_cache()


@pytest.fixture
def fake_db() -> FirebaseFakeDatabase:
    return FirebaseFakeDatabase()


@pytest.fixture
def app(fake_db: FirebaseFakeDatabase) -> Flask:
    application = create_app("testing")
    application.config["FIREBASE_PROJECT_ID"] = TEST_FIREBASE_PROJECT_ID
    application.config["FIREBASE_CREDENTIALS_JSON"] = TEST_FAKE_CREDENTIALS_JSON
    application.extensions["mongo_db"] = fake_db
    application.extensions["mongo_state"] = "connected"
    ensure_mongo_indexes(fake_db, app=application)  # type: ignore[arg-type]
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def _patch_firebase_sdk(verify_return=None, verify_side_effect=None):
    """Patch Firebase Admin Certificate, initialize_app, and verify_id_token."""
    mock_fb_app = MagicMock()
    verify_kwargs: dict[str, Any] = {}
    if verify_side_effect is not None:
        verify_kwargs["side_effect"] = verify_side_effect
    else:
        verify_kwargs["return_value"] = verify_return
    return (
        patch(
            "app.services.firebase_auth_service.firebase_credentials.Certificate",
            return_value=MagicMock(),
        ),
        patch(
            "app.services.firebase_auth_service.firebase_admin.initialize_app",
            return_value=mock_fb_app,
        ),
        patch(
            "app.services.firebase_auth_service.firebase_auth.verify_id_token",
            **verify_kwargs,
        ),
    )


def test_firebase_uid_unique_sparse_index_created(
    fake_db: FirebaseFakeDatabase, app: Flask
) -> None:
    """users collection defines sparse unique indexes for both firebase_uid and google_sub."""
    indexes = {idx["name"]: idx for idx in fake_db[USERS_COLLECTION].indexes}
    assert indexes["uniq_users_firebase_uid"]["unique"] is True
    assert indexes["uniq_users_firebase_uid"]["sparse"] is True
    assert indexes["uniq_users_firebase_uid"]["keys"] == [("firebase_uid", 1)]
    assert indexes["uniq_users_google_sub"]["unique"] is True
    assert indexes["uniq_users_google_sub"]["sparse"] is True


def test_valid_firebase_google_token_creates_user_and_issues_jwt(
    client: FlaskClient, fake_db: FirebaseFakeDatabase
) -> None:
    """Valid Firebase Google ID token registers a standard user and ignores spoofed fields."""
    claims = _make_firebase_claims()
    p1, p2, p3 = _patch_firebase_sdk(verify_return=claims)
    with p1, p2, p3 as mock_verify:
        resp = client.post(
            "/api/auth/google",
            json={
                "id_token": "mock-valid-firebase-token",
                "email": "attacker@evil.com",
                "full_name": "Spoofed Admin",
                "uid": "spoofed-uid",
                "role": "admin",
            },
        )

    assert resp.status_code == 200
    mock_verify.assert_called_once()
    assert mock_verify.call_args.kwargs["check_revoked"] is True
    body = resp.get_json()
    assert body["success"] is True
    token = body["data"]["access_token"]
    assert isinstance(token, str) and token

    user = body["data"]["user"]
    assert user["email"] == "firebaseuser@example.com"
    assert user["full_name"] == "Firebase Sample User"
    assert user["role"] == "user"
    assert user["is_active"] is True
    assert "firebase_uid" not in user
    assert "google_sub" not in user
    assert "password_hash" not in user
    assert "token_version" not in user

    # Verify issued Flask JWT works against /api/auth/me.
    me_resp = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me_resp.status_code == 200
    assert me_resp.get_json()["data"]["user"]["email"] == "firebaseuser@example.com"

    stored = fake_db[USERS_COLLECTION].find_one({"firebase_uid": "fb-uid-12345"})
    assert stored is not None
    assert stored["google_sub"] == "google-sub-99999"
    assert "password_hash" not in stored


def test_firebase_invalid_expired_and_revoked_tokens_rejected(
    client: FlaskClient,
) -> None:
    """Invalid, expired, and revoked Firebase ID tokens return 401 without GIS fallback."""
    for exc in (
        firebase_auth.InvalidIdTokenError("bad-token-secret-material"),
        firebase_auth.ExpiredIdTokenError("expired-token-secret", None),
        firebase_auth.RevokedIdTokenError("revoked-token-secret"),
    ):
        reset_firebase_cache()
        p1, p2, p3 = _patch_firebase_sdk(verify_side_effect=exc)
        with (
            p1,
            p2,
            p3,
            patch(
                "app.services.auth_service.verify_google_id_token"
            ) as mock_legacy_gis,
        ):
            resp = client.post(
                "/api/auth/google", json={"id_token": "bad-firebase-token"}
            )
        assert resp.status_code == 401
        mock_legacy_gis.assert_not_called()
        assert resp.get_json()["success"] is False


def test_firebase_unverified_email_and_unsupported_provider_rejected(
    client: FlaskClient,
) -> None:
    """Rejects unverified emails, non-google.com providers, and wrong project audience."""
    cases = [
        _make_firebase_claims(email_verified=False),
        _make_firebase_claims(provider="password"),
        _make_firebase_claims(provider="anonymous"),
        _make_firebase_claims(provider="github.com"),
        _make_firebase_claims(aud="wrong-project-id"),
        _make_firebase_claims(iss="https://securetoken.google.com/wrong-project-id"),
    ]
    for claims in cases:
        reset_firebase_cache()
        p1, p2, p3 = _patch_firebase_sdk(verify_return=claims)
        with p1, p2, p3:
            resp = client.post(
                "/api/auth/google", json={"id_token": "mock-firebase-token"}
            )
        assert resp.status_code == 401
        assert resp.get_json()["success"] is False


def test_existing_gis_google_account_safely_linked_without_duplication(
    client: FlaskClient, fake_db: FirebaseFakeDatabase
) -> None:
    """Legacy GIS user (matching google_sub) is linked to firebase_uid preserving role & data."""
    inserted = fake_db[USERS_COLLECTION].insert_one(
        {
            "full_name": "Existing GIS Admin",
            "email": "gis.admin@example.com",
            "phone": "9998887776",
            "google_sub": "legacy-google-sub-42",
            "role": ROLE_ADMIN,
            "is_active": True,
            "token_version": 3,
        }
    )
    claims = _make_firebase_claims(
        uid="fb-new-uid-42",
        email="gis.admin@example.com",
        name="New Google Display Name",
        google_sub="legacy-google-sub-42",
    )
    p1, p2, p3 = _patch_firebase_sdk(verify_return=claims)
    with p1, p2, p3:
        resp = client.post("/api/auth/google", json={"id_token": "mock-link-token"})

    assert resp.status_code == 200
    body = resp.get_json()
    user = body["data"]["user"]
    assert user["id"] == str(inserted.inserted_id)
    assert user["full_name"] == "Existing GIS Admin"
    assert user["phone"] == "9998887776"
    assert user["role"] == ROLE_ADMIN
    assert "firebase_uid" not in user
    assert "google_sub" not in user

    assert len(fake_db[USERS_COLLECTION].docs) == 1
    stored = fake_db[USERS_COLLECTION].find_one({"_id": inserted.inserted_id})
    assert stored is not None
    assert stored["firebase_uid"] == "fb-new-uid-42"
    assert stored["google_sub"] == "legacy-google-sub-42"
    assert stored["token_version"] == 3


def test_email_password_account_collision_never_auto_linked(
    client: FlaskClient, fake_db: FirebaseFakeDatabase
) -> None:
    """Firebase Google login with email matching an existing password account returns 409."""
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Password User",
            "email": "existing.pw@example.com",
            "phone": "9876543210",
            "password": "ExamplePassword123",
        },
    )
    assert reg.status_code == 201

    claims = _make_firebase_claims(
        uid="fb-attacker-uid",
        email="existing.pw@example.com",
        google_sub="some-google-sub",
    )
    p1, p2, p3 = _patch_firebase_sdk(verify_return=claims)
    with p1, p2, p3:
        resp = client.post("/api/auth/google", json={"id_token": "mock-collision"})

    assert resp.status_code == 409
    stored = fake_db[USERS_COLLECTION].find_one({"email": "existing.pw@example.com"})
    assert stored is not None
    assert "firebase_uid" not in stored
    assert "google_sub" not in stored
    assert check_password_hash(stored["password_hash"], "ExamplePassword123")


def test_conflicting_firebase_uid_on_gis_account_returns_409(
    client: FlaskClient, fake_db: FirebaseFakeDatabase
) -> None:
    """Never overwrites an existing firebase_uid when google_sub already maps elsewhere."""
    fake_db[USERS_COLLECTION].insert_one(
        {
            "full_name": "Original User",
            "email": "conflict@example.com",
            "phone": None,
            "google_sub": "shared-sub-7",
            "firebase_uid": "original-fb-uid",
            "role": "user",
            "is_active": True,
            "token_version": 0,
        }
    )
    claims = _make_firebase_claims(
        uid="different-fb-uid",
        email="conflict@example.com",
        google_sub="shared-sub-7",
    )
    p1, p2, p3 = _patch_firebase_sdk(verify_return=claims)
    with p1, p2, p3:
        resp = client.post("/api/auth/google", json={"id_token": "mock-conflict"})

    assert resp.status_code == 409
    stored = fake_db[USERS_COLLECTION].find_one({"google_sub": "shared-sub-7"})
    assert stored is not None
    assert stored["firebase_uid"] == "original-fb-uid"


def test_duplicate_firebase_uid_insert_conflict_handled_safely(
    client: FlaskClient, fake_db: FirebaseFakeDatabase
) -> None:
    """Concurrent DuplicateKeyError falls back safely to lookup or 409 without 500."""
    claims = _make_firebase_claims(
        uid="dup-uid-1", email="dup@example.com", google_sub="dup-sub-1"
    )
    users_col = fake_db[USERS_COLLECTION]
    p1, p2, p3 = _patch_firebase_sdk(verify_return=claims)
    with (
        p1,
        p2,
        p3,
        patch.object(users_col, "insert_one", side_effect=DuplicateKeyError("dup")),
    ):
        resp = client.post("/api/auth/google", json={"id_token": "mock-dup"})

    assert resp.status_code == 409
    assert resp.get_json()["success"] is False


def test_suspended_firebase_and_gis_accounts_rejected(
    client: FlaskClient, fake_db: FirebaseFakeDatabase
) -> None:
    """Inactive users cannot sign in via Firebase or link a legacy GIS account."""
    fake_db[USERS_COLLECTION].insert_one(
        {
            "full_name": "Suspended User",
            "email": "suspended@example.com",
            "phone": None,
            "google_sub": "suspended-sub",
            "role": "user",
            "is_active": False,
            "token_version": 0,
        }
    )
    claims = _make_firebase_claims(
        uid="fb-suspended-uid",
        email="suspended@example.com",
        google_sub="suspended-sub",
    )
    p1, p2, p3 = _patch_firebase_sdk(verify_return=claims)
    with p1, p2, p3:
        resp = client.post("/api/auth/google", json={"id_token": "mock-suspended"})

    assert resp.status_code == 403
    stored = fake_db[USERS_COLLECTION].find_one({"google_sub": "suspended-sub"})
    assert stored is not None
    assert "firebase_uid" not in stored


def test_token_version_invalidation_and_rate_limit_preserved(
    fake_db: FirebaseFakeDatabase,
) -> None:
    """Firebase-issued JWT honors token_version invalidation and /api/auth/google rate limit."""
    from app.config import TestingConfig

    original_enabled = TestingConfig.RATELIMIT_ENABLED
    original_limit = TestingConfig.RATE_LIMIT_AUTH_GOOGLE
    TestingConfig.RATELIMIT_ENABLED = True
    TestingConfig.RATE_LIMIT_AUTH_GOOGLE = "2 per minute"
    try:
        limited_app = create_app("testing")
        limited_app.config["FIREBASE_PROJECT_ID"] = TEST_FIREBASE_PROJECT_ID
        limited_app.config["FIREBASE_CREDENTIALS_JSON"] = TEST_FAKE_CREDENTIALS_JSON
        limited_app.extensions["mongo_db"] = fake_db
        limited_app.extensions["mongo_state"] = "connected"
        ensure_mongo_indexes(fake_db, app=limited_app)  # type: ignore[arg-type]
        limited_client = limited_app.test_client()

        claims = _make_firebase_claims(uid="fb-tv-1", email="tv@example.com", google_sub="tv-sub-1")
        p1, p2, p3 = _patch_firebase_sdk(verify_return=claims)
        with p1, p2, p3:
            r1 = limited_client.post("/api/auth/google", json={"id_token": "tok-1"})
            r2 = limited_client.post("/api/auth/google", json={"id_token": "tok-2"})
            r3 = limited_client.post("/api/auth/google", json={"id_token": "tok-3"})

        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429

        token = r1.get_json()["data"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert limited_client.get("/api/auth/me", headers=headers).status_code == 200

        # Simulate token_version bump (e.g. account suspension / revocation).
        for doc in fake_db[USERS_COLLECTION].docs:
            if doc.get("firebase_uid") == "fb-tv-1":
                doc["token_version"] = 1
        assert limited_client.get("/api/auth/me", headers=headers).status_code == 401
    finally:
        TestingConfig.RATELIMIT_ENABLED = original_enabled
        TestingConfig.RATE_LIMIT_AUTH_GOOGLE = original_limit


def test_no_credentials_or_tokens_leaked_in_logs_or_errors(
    client: FlaskClient, app: Flask, caplog: pytest.LogCaptureFixture
) -> None:
    """Service-account secrets, raw tokens, and exception messages never leak."""
    raw_token = "SUPER_SECRET_FIREBASE_TOKEN_ABC123"
    app.config["FIREBASE_CREDENTIALS_JSON"] = '{"private_key":"SECRET_KEY_XYZ","type":"invalid"}'
    reset_firebase_cache()

    with caplog.at_level(logging.DEBUG):
        resp = client.post("/api/auth/google", json={"id_token": raw_token})

    assert resp.status_code == 503
    body_text = json.dumps(resp.get_json())
    assert raw_token not in body_text
    assert "SECRET_KEY_XYZ" not in body_text
    assert raw_token not in caplog.text
    assert "SECRET_KEY_XYZ" not in caplog.text
