"""JWT callback registration and role-based authorization decorators."""

from functools import wraps
from typing import Any, Callable

from flask import current_app, g
from flask_jwt_extended import (
    JWTManager,
    decode_token,
    get_jwt,
    get_jwt_identity,
    verify_jwt_in_request,
)
from flask_jwt_extended.exceptions import JWTExtendedException
from jwt.exceptions import PyJWTError
from pymongo.errors import PyMongoError

from app.extensions import get_db
from app.models.token_model import TOKEN_BLOCKLIST_COLLECTION
from app.models.user_model import serialize_user
from app.services.auth_service import find_user_by_id
from app.services.session_service import validate_and_touch_session
from app.utils.responses import error_response


def _is_jti_revoked(jti: Any) -> bool:
    """Return True when a JWT jti is missing, revoked, or cannot be checked (fail closed)."""
    if not jti or not isinstance(jti, str):
        return True
    db = get_db()
    if db is None:
        return True
    try:
        return db[TOKEN_BLOCKLIST_COLLECTION].find_one({"jti": jti}) is not None
    except PyMongoError as exc:
        current_app.logger.error(
            "Token blocklist check failed (%s).", type(exc).__name__
        )
        return True


def register_jwt_callbacks(jwt_manager: JWTManager) -> None:
    """Attach blocklist and standardized JSON error callbacks to JWTManager."""

    @jwt_manager.token_in_blocklist_loader
    def is_token_revoked(_jwt_header: dict[str, Any], jwt_payload: dict[str, Any]) -> bool:
        return _is_jti_revoked(jwt_payload.get("jti"))

    @jwt_manager.unauthorized_loader
    def handle_missing_token(_reason: str) -> Any:
        return error_response(
            message="Authentication token is required.",
            error="Unauthorized",
            status_code=401,
        )

    @jwt_manager.invalid_token_loader
    def handle_invalid_token(_reason: str) -> Any:
        return error_response(
            message="Invalid authentication token.",
            error="Unauthorized",
            status_code=401,
        )

    @jwt_manager.expired_token_loader
    def handle_expired_token(
        _jwt_header: dict[str, Any], _jwt_payload: dict[str, Any]
    ) -> Any:
        return error_response(
            message="Authentication token has expired.",
            error="Unauthorized",
            status_code=401,
        )

    @jwt_manager.revoked_token_loader
    def handle_revoked_token(
        _jwt_header: dict[str, Any], _jwt_payload: dict[str, Any]
    ) -> Any:
        return error_response(
            message="Authentication token has been revoked.",
            error="Unauthorized",
            status_code=401,
        )

    @jwt_manager.needs_fresh_token_loader
    def handle_needs_fresh_token(
        _jwt_header: dict[str, Any], _jwt_payload: dict[str, Any]
    ) -> Any:
        return error_response(
            message="Fresh authentication token is required.",
            error="Unauthorized",
            status_code=401,
        )


def _validate_claims_and_session(
    user_id: Any,
    jwt_claims: dict[str, Any],
    *,
    touch_activity: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, tuple[str, str, int] | None]:
    """Validate authoritative user record, active flag, token_version, and session."""
    if not user_id:
        return None, None, ("Invalid authentication token.", "Unauthorized", 401)

    user_doc = find_user_by_id(str(user_id))
    if user_doc is None:
        return (
            None,
            None,
            ("Authenticated user account was not found.", "Unauthorized", 401),
        )
    if not user_doc.get("is_active", True):
        return (
            None,
            None,
            ("Your account is inactive. Please contact support.", "Forbidden", 403),
        )

    # Validate monotonic per-user token_version so password changes/resets
    # immediately invalidate all previously issued JWTs without clock-skew races.
    raw_tv = jwt_claims.get("tv", 0)
    if isinstance(raw_tv, bool) or not isinstance(raw_tv, int):
        return (
            None,
            None,
            ("Authentication token is invalid. Please sign in again.", "Unauthorized", 401),
        )
    raw_db_tv = user_doc.get("token_version", 0)
    if isinstance(raw_db_tv, bool) or not isinstance(raw_db_tv, int):
        return (
            None,
            None,
            (
                "Authentication token has been invalidated. Please sign in again.",
                "Unauthorized",
                401,
            ),
        )
    if raw_tv != raw_db_tv:
        return (
            None,
            None,
            (
                "Authentication token has been invalidated. Please sign in again.",
                "Unauthorized",
                401,
            ),
        )

    session_doc, session_err = validate_and_touch_session(
        jwt_claims.get("sid"),
        str(user_id),
        touch_activity=touch_activity,
    )
    if session_err is not None or session_doc is None:
        return (
            None,
            None,
            session_err
            or (
                "Authentication session is invalid. Please sign in again.",
                "Unauthorized",
                401,
            ),
        )

    return user_doc, session_doc, None


def validate_jwt_token_passive(
    raw_token: Any,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    """Verify a raw JWT for Socket.IO handshakes without extending session activity.

    Checks signature, expiry, blocklist (jti), user existence, is_active,
    monotonic token_version (tv), and MongoDB session validity (sid) with
    touch_activity=False so background sockets never defeat idle timeouts.

    Returns:
        (user_doc, session_doc, error_reason)
    """
    if not isinstance(raw_token, str):
        return None, None, "Authentication token is required."
    token = raw_token.strip()
    if not token:
        return None, None, "Authentication token is required."
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token:
        return None, None, "Authentication token is required."

    try:
        claims = decode_token(token)
    except (PyJWTError, JWTExtendedException, ValueError):
        return None, None, "Invalid or expired authentication token."

    if not isinstance(claims, dict):
        return None, None, "Invalid authentication token."

    if _is_jti_revoked(claims.get("jti")):
        return None, None, "Authentication token has been revoked."

    user_doc, session_doc, err_tuple = _validate_claims_and_session(
        claims.get("sub"),
        claims,
        touch_activity=False,
    )
    if err_tuple is not None or user_doc is None or session_doc is None:
        msg = err_tuple[0] if err_tuple else "Authentication failed."
        return None, None, msg

    return user_doc, session_doc, None


def _load_authenticated_user(
    *, touch_activity: bool = True
) -> tuple[dict[str, Any] | None, Any]:
    """Verify JWT, load authoritative user document, check active/tv/session."""
    verify_jwt_in_request()
    user_id = get_jwt_identity()
    jwt_claims = get_jwt()

    user_doc, session_doc, err_tuple = _validate_claims_and_session(
        user_id,
        jwt_claims,
        touch_activity=touch_activity,
    )
    if err_tuple is not None or user_doc is None or session_doc is None:
        msg, err_label, status_code = err_tuple or (
            "Authentication failed.",
            "Unauthorized",
            401,
        )
        return None, error_response(
            message=msg,
            error=err_label,
            status_code=status_code,
        )

    g.current_user_doc = user_doc
    g.current_user = serialize_user(user_doc)
    g.current_session = session_doc
    return user_doc, None


def auth_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Require a valid, non-revoked JWT and active session belonging to an active user."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        _user_doc, err_resp = _load_authenticated_user(touch_activity=True)
        if err_resp is not None:
            return err_resp
        return fn(*args, **kwargs)

    return wrapper


def auth_required_passive(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Like auth_required, but skips extending last_activity_at (for background polls)."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        _user_doc, err_resp = _load_authenticated_user(touch_activity=False)
        if err_resp is not None:
            return err_resp
        return fn(*args, **kwargs)

    return wrapper


def role_required(*allowed_roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Require an authenticated active user whose DB role is in allowed_roles."""

    allowed = set(allowed_roles)

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            user_doc, err_resp = _load_authenticated_user()
            if err_resp is not None or user_doc is None:
                return err_resp
            if user_doc.get("role") not in allowed:
                return error_response(
                    message="You do not have permission to access this resource.",
                    error="Forbidden",
                    status_code=403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator
