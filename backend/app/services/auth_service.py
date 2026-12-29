"""Authentication, profile management, and password reset business logic."""

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from bson import ObjectId
from flask import current_app
from flask_jwt_extended import create_access_token
from pymongo import ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import get_db
from app.models.token_model import (
    PASSWORD_RESET_TOKENS_COLLECTION,
    TOKEN_BLOCKLIST_COLLECTION,
    build_blocklist_document,
    build_reset_token_document,
    hash_reset_token,
)
from app.models.user_model import (
    UPDATABLE_PROFILE_FIELDS,
    USERS_COLLECTION,
    build_google_user_document,
    build_user_document,
    serialize_user,
    utc_now,
)
from app.services.email_service import EmailService, get_email_service
from app.services.google_auth_service import verify_google_id_token
from app.utils.validators import (
    validate_email_field,
    validate_full_name,
    validate_password,
    validate_phone,
)


@dataclass(frozen=True)
class ServiceResult:
    """Structured outcome returned by auth service operations."""

    ok: bool
    message: str
    status_code: int
    data: dict[str, Any] | None = None
    error: str | None = None


def _require_db() -> tuple[Database | None, ServiceResult | None]:
    """Retrieve the active MongoDB database or return a 503 ServiceResult."""
    db = get_db()
    if db is None:
        return None, ServiceResult(
            ok=False,
            error="Service Unavailable",
            message="Database connection is unavailable.",
            status_code=503,
        )
    return db, None


def find_user_by_id(user_id: str) -> dict[str, Any] | None:
    """Load a raw user document by string ObjectId, or return None."""
    db = get_db()
    if db is None or not ObjectId.is_valid(user_id):
        return None
    try:
        return db[USERS_COLLECTION].find_one({"_id": ObjectId(user_id)})
    except PyMongoError as exc:
        current_app.logger.error("Failed to fetch user record (%s).", type(exc).__name__)
        return None


def register_user(payload: dict[str, Any]) -> ServiceResult:
    """Validate input, hash password, and create a standard 'user' account."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    full_name, err = validate_full_name(payload.get("full_name"))
    if err:
        return ServiceResult(False, err, 400, error="Bad Request")

    email, err = validate_email_field(payload.get("email"))
    if err:
        return ServiceResult(False, err, 400, error="Bad Request")

    phone, err = validate_phone(payload.get("phone"))
    if err:
        return ServiceResult(False, err, 400, error="Bad Request")

    password, err = validate_password(payload.get("password"))
    if err:
        return ServiceResult(False, err, 400, error="Bad Request")

    users = db[USERS_COLLECTION]
    try:
        if users.find_one({"email": email}) is not None:
            return ServiceResult(
                ok=False,
                error="Conflict",
                message="An account with this email already exists.",
                status_code=409,
            )

        # Any client-supplied role/is_active fields are strictly ignored.
        password_hash = generate_password_hash(password)  # type: ignore[arg-type]
        user_doc = build_user_document(
            full_name=full_name,  # type: ignore[arg-type]
            email=email,  # type: ignore[arg-type]
            phone=phone,  # type: ignore[arg-type]
            password_hash=password_hash,
        )
        insert_result = users.insert_one(user_doc)
        user_doc["_id"] = insert_result.inserted_id
    except DuplicateKeyError:
        return ServiceResult(
            ok=False,
            error="Conflict",
            message="An account with this email already exists.",
            status_code=409,
        )
    except PyMongoError as exc:
        current_app.logger.error("User registration failed (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to register user at this time.",
            status_code=500,
        )

    return ServiceResult(
        ok=True,
        message="User registered successfully.",
        status_code=201,
        data={"user": serialize_user(user_doc)},
    )


def login_user(payload: dict[str, Any]) -> ServiceResult:
    """Authenticate a user and issue a JWT access token."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    email, err = validate_email_field(payload.get("email"))
    if err:
        return ServiceResult(False, err, 400, error="Bad Request")

    password = payload.get("password")
    if not isinstance(password, str) or not password:
        return ServiceResult(False, "Password is required.", 400, error="Bad Request")

    try:
        user_doc = db[USERS_COLLECTION].find_one({"email": email})
    except PyMongoError as exc:
        current_app.logger.error("User lookup failed during login (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to complete login at this time.",
            status_code=500,
        )

    # Generic message prevents leaking whether the email is registered.
    stored_hash = user_doc.get("password_hash") if user_doc else None
    if (
        not user_doc
        or not isinstance(stored_hash, str)
        or not stored_hash
        or not check_password_hash(stored_hash, password)
    ):
        return ServiceResult(
            ok=False,
            error="Unauthorized",
            message="Invalid email or password.",
            status_code=401,
        )

    if not user_doc.get("is_active", True):
        return ServiceResult(
            ok=False,
            error="Forbidden",
            message="Your account is inactive. Please contact support.",
            status_code=403,
        )

    access_token = create_access_token(
        identity=str(user_doc["_id"]),
        additional_claims={
            "role": user_doc.get("role", "user"),
            "tv": int(user_doc.get("token_version", 0)),
        },
    )

    return ServiceResult(
        ok=True,
        message="Login successful",
        status_code=200,
        data={
            "access_token": access_token,
            "user": serialize_user(user_doc),
        },
    )


def revoke_token(
    jti: str,
    token_type: str,
    user_id: str | None,
    exp_timestamp: int | float,
) -> ServiceResult:
    """Persist a JWT JTI in the MongoDB blocklist until its expiration time."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    expires_at = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
    block_doc = build_blocklist_document(
        jti=jti,
        token_type=token_type,
        user_id=user_id,
        expires_at=expires_at,
    )
    try:
        db[TOKEN_BLOCKLIST_COLLECTION].insert_one(block_doc)
    except DuplicateKeyError:
        # Already revoked; treat logout as idempotent.
        pass
    except PyMongoError as exc:
        current_app.logger.error("Token revocation failed (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to revoke authentication token.",
            status_code=500,
        )

    return ServiceResult(
        ok=True,
        message="Logout successful.",
        status_code=200,
    )


def update_user_profile(user_id: str, payload: dict[str, Any]) -> ServiceResult:
    """Update allow-listed profile fields (full_name, phone) for a user."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    if not ObjectId.is_valid(user_id):
        return ServiceResult(False, "User not found.", 404, error="Not Found")

    updates: dict[str, Any] = {}
    provided_allowed = [key for key in payload.keys() if key in UPDATABLE_PROFILE_FIELDS]

    if not provided_allowed:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message="No updatable profile fields provided. Allowed fields: full_name, phone.",
            status_code=400,
        )

    if "full_name" in payload:
        full_name, err = validate_full_name(payload.get("full_name"))
        if err:
            return ServiceResult(False, err, 400, error="Bad Request")
        updates["full_name"] = full_name

    if "phone" in payload:
        phone, err = validate_phone(payload.get("phone"))
        if err:
            return ServiceResult(False, err, 400, error="Bad Request")
        updates["phone"] = phone

    updates["updated_at"] = utc_now()

    try:
        updated_doc = db[USERS_COLLECTION].find_one_and_update(
            {"_id": ObjectId(user_id)},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        current_app.logger.error("Profile update failed (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to update profile at this time.",
            status_code=500,
        )

    if updated_doc is None:
        return ServiceResult(False, "User not found.", 404, error="Not Found")

    return ServiceResult(
        ok=True,
        message="Profile updated successfully.",
        status_code=200,
        data={"user": serialize_user(updated_doc)},
    )


def change_user_password(user_id: str, payload: dict[str, Any]) -> ServiceResult:
    """Change an authenticated user's password after verifying current password."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    current_password = payload.get("current_password")
    if not isinstance(current_password, str) or not current_password:
        return ServiceResult(
            False, "Current password is required.", 400, error="Bad Request"
        )

    new_password, err = validate_password(
        payload.get("new_password"), field_name="New password"
    )
    if err:
        return ServiceResult(False, err, 400, error="Bad Request")

    user_doc = find_user_by_id(user_id)
    if user_doc is None:
        return ServiceResult(False, "User not found.", 404, error="Not Found")

    stored_hash = user_doc.get("password_hash")
    if not isinstance(stored_hash, str) or not stored_hash:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message="Password login is not enabled for this account.",
            status_code=400,
        )

    if not check_password_hash(stored_hash, current_password):
        return ServiceResult(
            ok=False,
            error="Unauthorized",
            message="Current password is incorrect.",
            status_code=401,
        )

    if new_password == current_password:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message="New password must be different from the current password.",
            status_code=400,
        )

    new_hash = generate_password_hash(new_password)  # type: ignore[arg-type]
    now = utc_now()
    try:
        db[USERS_COLLECTION].update_one(
            {"_id": user_doc["_id"]},
            {
                "$set": {
                    "password_hash": new_hash,
                    "password_changed_at": now,
                    "updated_at": now,
                },
                "$inc": {"token_version": 1},
            },
        )
    except PyMongoError as exc:
        current_app.logger.error("Password update failed (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to update password at this time.",
            status_code=500,
        )

    return ServiceResult(
        ok=True,
        message="Password changed successfully.",
        status_code=200,
    )


def request_password_reset(
    payload: dict[str, Any],
    email_service: EmailService | None = None,
) -> ServiceResult:
    """Create a single-use hashed reset token without enumerating users."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    email, err = validate_email_field(payload.get("email"))
    if err:
        return ServiceResult(False, err, 400, error="Bad Request")

    generic_message = (
        "If an account with that email exists, password reset instructions have been processed."
    )

    try:
        user_doc = db[USERS_COLLECTION].find_one({"email": email})
    except PyMongoError as exc:
        current_app.logger.error(
            "User lookup failed during password reset request (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to process password reset request.",
            status_code=500,
        )

    # Always return the same generic response when user does not exist or is inactive.
    if not user_doc or not user_doc.get("is_active", True):
        return ServiceResult(ok=True, message=generic_message, status_code=200)

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_reset_token(raw_token)
    now = utc_now()
    expires_minutes = int(current_app.config.get("PASSWORD_RESET_TOKEN_EXPIRES_MINUTES", 30))
    expires_at = now + timedelta(minutes=expires_minutes)
    user_id = str(user_doc["_id"])

    try:
        reset_tokens = db[PASSWORD_RESET_TOKENS_COLLECTION]
        # Invalidate any previously issued unused tokens for this user.
        reset_tokens.update_many(
            {"user_id": user_id, "used": False},
            {"$set": {"used": True, "used_at": now}},
        )
        reset_tokens.insert_one(
            build_reset_token_document(
                user_id=user_id,
                token_hash=token_hash,
                expires_at=expires_at,
            )
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to store password reset token (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to process password reset request.",
            status_code=500,
        )

    base_reset_url = current_app.config.get(
        "FRONTEND_RESET_PASSWORD_URL", "http://localhost:3000/reset-password"
    )
    separator = "&" if "?" in base_reset_url else "?"
    reset_link = f"{base_reset_url}{separator}{urlencode({'token': raw_token})}"

    mailer = email_service if email_service is not None else get_email_service()
    delivery = mailer.send_password_reset_email(email, reset_link)  # type: ignore[arg-type]
    if delivery.status == "not_configured":
        current_app.logger.warning(
            "Password reset email was not sent because SMTP email settings are not configured."
        )
    elif not delivery.sent:
        current_app.logger.error(
            "Password reset email delivery failed (%s).", delivery.status
        )

    # Never return reset tokens in API responses.
    return ServiceResult(ok=True, message=generic_message, status_code=200)


def reset_password(payload: dict[str, Any]) -> ServiceResult:
    """Consume a valid single-use reset token atomically and update password."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    raw_token = payload.get("token")
    if not isinstance(raw_token, str) or not raw_token.strip():
        return ServiceResult(
            False, "Password reset token is required.", 400, error="Bad Request"
        )

    new_password, err = validate_password(
        payload.get("new_password"), field_name="New password"
    )
    if err:
        return ServiceResult(False, err, 400, error="Bad Request")

    token_hash = hash_reset_token(raw_token.strip())
    now = utc_now()

    try:
        # Atomically mark the token as used so concurrent requests cannot reuse it.
        token_doc = db[PASSWORD_RESET_TOKENS_COLLECTION].find_one_and_update(
            {
                "token_hash": token_hash,
                "used": False,
                "expires_at": {"$gt": now},
            },
            {"$set": {"used": True, "used_at": now}},
            return_document=ReturnDocument.BEFORE,
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Password reset token verification failed (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to reset password at this time.",
            status_code=500,
        )

    if token_doc is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message="Invalid or expired password reset token.",
            status_code=400,
        )

    user_id = token_doc.get("user_id", "")
    if not ObjectId.is_valid(user_id):
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message="Invalid or expired password reset token.",
            status_code=400,
        )

    new_hash = generate_password_hash(new_password)  # type: ignore[arg-type]
    try:
        update_result = db[USERS_COLLECTION].update_one(
            {"_id": ObjectId(user_id), "is_active": True},
            {
                "$set": {
                    "password_hash": new_hash,
                    "password_changed_at": now,
                    "updated_at": now,
                },
                "$inc": {"token_version": 1},
            },
        )
    except PyMongoError as exc:
        current_app.logger.error("Password reset update failed (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to reset password at this time.",
            status_code=500,
        )

    if update_result.matched_count == 0:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message="Unable to reset password for this account.",
            status_code=400,
        )

    return ServiceResult(
        ok=True,
        message="Password has been reset successfully.",
        status_code=200,
    )


def _issue_google_auth_response(user_doc: dict[str, Any]) -> ServiceResult:
    """Issue a JWT response for a verified, active Google user document."""
    if not user_doc.get("is_active", True):
        return ServiceResult(
            ok=False,
            error="Forbidden",
            message="Your account is inactive. Please contact support.",
            status_code=403,
        )

    access_token = create_access_token(
        identity=str(user_doc["_id"]),
        additional_claims={
            "role": user_doc.get("role", "user"),
            "tv": int(user_doc.get("token_version", 0)),
        },
    )
    return ServiceResult(
        ok=True,
        message="Google authentication successful",
        status_code=200,
        data={
            "access_token": access_token,
            "user": serialize_user(user_doc),
        },
    )


def authenticate_google_user(payload: dict[str, Any]) -> ServiceResult:
    """Verify a Google ID token and sign in or create a standard user account.

    - Strictly ignores any frontend-supplied email, name, or role fields.
    - Looks up existing Google accounts solely by verified `google_sub`.
    - Never auto-links an existing email/password account by email alone.
    - Never overwrites existing password hashes or conflicting `google_sub` values.
    """
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    verification = verify_google_id_token(payload.get("id_token"))
    if not verification.ok or verification.identity is None:
        return ServiceResult(
            ok=False,
            error=verification.error or "Unauthorized",
            message=verification.message or "Invalid Google ID token.",
            status_code=verification.status_code,
        )

    identity = verification.identity
    users = db[USERS_COLLECTION]

    try:
        existing_by_sub = users.find_one({"google_sub": identity.google_sub})
        if existing_by_sub is not None:
            return _issue_google_auth_response(existing_by_sub)

        existing_by_email = users.find_one({"email": identity.email})
        if existing_by_email is not None:
            existing_sub = existing_by_email.get("google_sub")
            if existing_sub and existing_sub != identity.google_sub:
                return ServiceResult(
                    ok=False,
                    error="Conflict",
                    message="This email is already linked to a different Google account.",
                    status_code=409,
                )
            # Do not auto-link password-based accounts using email alone.
            return ServiceResult(
                ok=False,
                error="Conflict",
                message=(
                    "An account with this email already exists. "
                    "Please sign in with your email and password."
                ),
                status_code=409,
            )

        user_doc = build_google_user_document(
            full_name=identity.full_name,
            email=identity.email,
            google_sub=identity.google_sub,
        )
        insert_result = users.insert_one(user_doc)
        user_doc["_id"] = insert_result.inserted_id
        return _issue_google_auth_response(user_doc)
    except DuplicateKeyError:
        # Handle concurrent requests for the same Google account or email safely.
        try:
            concurrent_by_sub = users.find_one({"google_sub": identity.google_sub})
            if concurrent_by_sub is not None:
                return _issue_google_auth_response(concurrent_by_sub)
        except PyMongoError:
            pass
        return ServiceResult(
            ok=False,
            error="Conflict",
            message="An account with this email or Google identity already exists.",
            status_code=409,
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Google authentication database error (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to complete Google authentication at this time.",
            status_code=500,
        )
