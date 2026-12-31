"""Authentication, profile management, and password reset business logic."""

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from bson import ObjectId
from flask import current_app, has_request_context, request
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
    build_firebase_google_user_document,
    build_google_user_document,
    build_user_document,
    serialize_alert_preferences,
    serialize_user,
    utc_now,
)
from app.services.email_service import EmailService, get_email_service
from app.services.firebase_auth_service import (
    VerifiedFirebaseGoogleIdentity,
    is_firebase_configured,
    verify_firebase_google_id_token,
)
from app.services.google_auth_service import verify_google_id_token
from app.services.session_service import (
    create_session,
    revoke_all_user_sessions,
    revoke_session,
)
from app.utils.validators import (
    validate_alert_preferences,
    validate_bio,
    validate_email_field,
    validate_full_name,
    validate_location,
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


def _get_request_user_agent() -> str | None:
    if has_request_context():
        return request.headers.get("User-Agent")
    return None


def _issue_session_token(
    db: Database, user_doc: dict[str, Any], auth_method: str
) -> tuple[str, dict[str, Any]]:
    """Create a MongoDB session and issue a Flask JWT bound to its sid claim."""
    user_id = str(user_doc["_id"])
    sid, session_meta = create_session(
        db,
        user_id=user_id,
        auth_method=auth_method,
        user_agent=_get_request_user_agent(),
    )
    access_token = create_access_token(
        identity=user_id,
        additional_claims={
            "role": user_doc.get("role", "user"),
            "tv": int(user_doc.get("token_version", 0)),
            "sid": sid,
        },
    )
    return access_token, session_meta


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

    try:
        access_token, session_meta = _issue_session_token(
            db, user_doc, auth_method="password"
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Session creation failed during login (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to complete login at this time.",
            status_code=500,
        )

    return ServiceResult(
        ok=True,
        message="Login successful",
        status_code=200,
        data={
            "access_token": access_token,
            "user": serialize_user(user_doc),
            "session": session_meta,
        },
    )


def revoke_token(
    jti: str,
    token_type: str,
    user_id: str | None,
    exp_timestamp: int | float,
    sid: str | None = None,
) -> ServiceResult:
    """Persist a JWT JTI in the MongoDB blocklist and revoke its associated session."""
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

    if sid:
        revoke_session(db, sid, reason="logout")

    return ServiceResult(
        ok=True,
        message="Logout successful.",
        status_code=200,
    )


def update_user_profile(user_id: str, payload: dict[str, Any]) -> ServiceResult:
    """Update allow-listed profile fields (full_name, phone, location, bio) for a user."""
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
            message=(
                "No updatable profile fields provided. "
                "Allowed fields: full_name, phone, location, bio."
            ),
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

    if "location" in payload:
        location, err = validate_location(payload.get("location"))
        if err:
            return ServiceResult(False, err, 400, error="Bad Request")
        updates["location"] = location

    if "bio" in payload:
        bio, err = validate_bio(payload.get("bio"))
        if err:
            return ServiceResult(False, err, 400, error="Bad Request")
        updates["bio"] = bio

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


def update_user_alert_preferences(
    user_id: str, payload: dict[str, Any]
) -> ServiceResult:
    """Update persistent alert preference booleans for the authenticated user."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    if not ObjectId.is_valid(user_id):
        return ServiceResult(False, "User not found.", 404, error="Not Found")

    pref_updates, err = validate_alert_preferences(payload)
    if err or pref_updates is None:
        return ServiceResult(False, err or "Invalid alert preferences.", 400, error="Bad Request")

    try:
        existing_doc = db[USERS_COLLECTION].find_one({"_id": ObjectId(user_id)})
        if existing_doc is None:
            return ServiceResult(False, "User not found.", 404, error="Not Found")

        merged_prefs = serialize_alert_preferences(
            existing_doc.get("alert_preferences")
        )
        merged_prefs.update(pref_updates)

        updated_doc = db[USERS_COLLECTION].find_one_and_update(
            {"_id": ObjectId(user_id)},
            {"$set": {"alert_preferences": merged_prefs, "updated_at": utc_now()}},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Alert preferences update failed (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to update alert preferences at this time.",
            status_code=500,
        )

    if updated_doc is None:
        return ServiceResult(False, "User not found.", 404, error="Not Found")

    serialized_user = serialize_user(updated_doc)
    return ServiceResult(
        ok=True,
        message="Alert preferences updated successfully.",
        status_code=200,
        data={
            "user": serialized_user,
            "alert_preferences": serialized_user["alert_preferences"],
        },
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

    revoke_all_user_sessions(db, str(user_doc["_id"]), reason="password_change")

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

    revoke_all_user_sessions(db, user_id, reason="password_reset")

    return ServiceResult(
        ok=True,
        message="Password has been reset successfully.",
        status_code=200,
    )


def _issue_google_auth_response(
    user_doc: dict[str, Any],
    *,
    db: Database | None = None,
    auth_method: str = "google_gis",
) -> ServiceResult:
    """Issue a session-bound JWT response for a verified, active Google user."""
    if not user_doc.get("is_active", True):
        return ServiceResult(
            ok=False,
            error="Forbidden",
            message="Your account is inactive. Please contact support.",
            status_code=403,
        )

    target_db = db if db is not None else get_db()
    if target_db is None:
        return ServiceResult(
            ok=False,
            error="Service Unavailable",
            message="Database connection is unavailable.",
            status_code=503,
        )

    try:
        access_token, session_meta = _issue_session_token(
            target_db, user_doc, auth_method=auth_method
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Session creation failed during Google auth (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to complete Google authentication at this time.",
            status_code=500,
        )

    return ServiceResult(
        ok=True,
        message="Google authentication successful",
        status_code=200,
        data={
            "access_token": access_token,
            "user": serialize_user(user_doc),
            "session": session_meta,
        },
    )


def _authenticate_verified_firebase_google(
    db: Database, users: Any, identity: VerifiedFirebaseGoogleIdentity
) -> ServiceResult:
    """Resolve or safely create/link a MongoDB user for a verified Firebase Google identity.

    Lookup precedence:
    1. Existing `firebase_uid` match.
    2. Existing `google_sub` match (safely links legacy GIS accounts atomically).
    3. Existing `email` match -> ALWAYS returns 409 Conflict (never auto-links
       password accounts or conflicting identities by email alone).
    4. Create a new standard 'user' account with `firebase_uid` (and `google_sub` if present).
    """
    try:
        existing_by_fb = users.find_one({"firebase_uid": identity.firebase_uid})
        if existing_by_fb is not None:
            return _issue_google_auth_response(
                existing_by_fb, db=db, auth_method="firebase_google"
            )

        if identity.google_sub:
            existing_by_sub = users.find_one({"google_sub": identity.google_sub})
            if existing_by_sub is not None:
                existing_fb_uid = existing_by_sub.get("firebase_uid")
                if existing_fb_uid and existing_fb_uid != identity.firebase_uid:
                    return ServiceResult(
                        ok=False,
                        error="Conflict",
                        message="This Google account is already linked to a different Firebase identity.",
                        status_code=409,
                    )
                if not existing_by_sub.get("is_active", True):
                    return ServiceResult(
                        ok=False,
                        error="Forbidden",
                        message="Your account is inactive. Please contact support.",
                        status_code=403,
                    )
                if existing_fb_uid == identity.firebase_uid:
                    return _issue_google_auth_response(
                        existing_by_sub, db=db, auth_method="firebase_google"
                    )
                # Atomically link legacy GIS account while preserving profile, role,
                # token_version, password_hash (if any), and associated records.
                linked = users.find_one_and_update(
                    {
                        "_id": existing_by_sub["_id"],
                        "$or": [
                            {"firebase_uid": {"$exists": False}},
                            {"firebase_uid": None},
                            {"firebase_uid": identity.firebase_uid},
                        ],
                    },
                    {
                        "$set": {
                            "firebase_uid": identity.firebase_uid,
                            "updated_at": utc_now(),
                        }
                    },
                    return_document=ReturnDocument.AFTER,
                )
                if linked is None:
                    return ServiceResult(
                        ok=False,
                        error="Conflict",
                        message="Unable to link this Google account due to a conflicting update.",
                        status_code=409,
                    )
                return _issue_google_auth_response(
                    linked, db=db, auth_method="firebase_google"
                )

        existing_by_email = users.find_one({"email": identity.email})
        if existing_by_email is not None:
            existing_fb = existing_by_email.get("firebase_uid")
            existing_sub = existing_by_email.get("google_sub")
            if (existing_fb and existing_fb != identity.firebase_uid) or (
                existing_sub and existing_sub != identity.google_sub
            ):
                return ServiceResult(
                    ok=False,
                    error="Conflict",
                    message="This email is already linked to a different Google account.",
                    status_code=409,
                )
            # Never auto-link email/password or ambiguous accounts based only on email.
            return ServiceResult(
                ok=False,
                error="Conflict",
                message=(
                    "An account with this email already exists. "
                    "Please sign in with your email and password."
                ),
                status_code=409,
            )

        user_doc = build_firebase_google_user_document(
            full_name=identity.full_name,
            email=identity.email,
            firebase_uid=identity.firebase_uid,
            google_sub=identity.google_sub,
        )
        insert_result = users.insert_one(user_doc)
        user_doc["_id"] = insert_result.inserted_id
        return _issue_google_auth_response(
            user_doc, db=db, auth_method="firebase_google"
        )
    except DuplicateKeyError:
        try:
            concurrent_by_fb = users.find_one({"firebase_uid": identity.firebase_uid})
            if concurrent_by_fb is not None:
                return _issue_google_auth_response(
                    concurrent_by_fb, db=db, auth_method="firebase_google"
                )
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
            "Firebase Google authentication database error (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to complete Google authentication at this time.",
            status_code=500,
        )


def authenticate_google_user(payload: dict[str, Any]) -> ServiceResult:
    """Verify a Firebase (primary) or legacy GIS Google ID token and issue a Flask JWT.

    - Strictly ignores any frontend-supplied email, name, uid, or role fields.
    - When Firebase Admin credentials are configured, ONLY Firebase verification is
      used (invalid/expired/revoked Firebase tokens never fall back to GIS).
    - Retains legacy GIS verification solely when Firebase is not yet configured so
      existing deployments and Auth-2 transition stay functional.
    - Never auto-links existing email/password accounts by email alone.
    """
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    users = db[USERS_COLLECTION]
    if is_firebase_configured():
        fb_verification = verify_firebase_google_id_token(payload.get("id_token"))
        if not fb_verification.ok or fb_verification.identity is None:
            return ServiceResult(
                ok=False,
                error=fb_verification.error or "Unauthorized",
                message=fb_verification.message or "Invalid Firebase ID token.",
                status_code=fb_verification.status_code,
            )
        return _authenticate_verified_firebase_google(db, users, fb_verification.identity)

    verification = verify_google_id_token(payload.get("id_token"))
    if not verification.ok or verification.identity is None:
        return ServiceResult(
            ok=False,
            error=verification.error or "Unauthorized",
            message=verification.message or "Invalid Google ID token.",
            status_code=verification.status_code,
        )

    identity = verification.identity

    try:
        existing_by_sub = users.find_one({"google_sub": identity.google_sub})
        if existing_by_sub is not None:
            return _issue_google_auth_response(
                existing_by_sub, db=db, auth_method="google_gis"
            )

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
        return _issue_google_auth_response(
            user_doc, db=db, auth_method="google_gis"
        )
    except DuplicateKeyError:
        # Handle concurrent requests for the same Google account or email safely.
        try:
            concurrent_by_sub = users.find_one({"google_sub": identity.google_sub})
            if concurrent_by_sub is not None:
                return _issue_google_auth_response(
                    concurrent_by_sub, db=db, auth_method="google_gis"
                )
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
