"""Authentication routes blueprint (/api/auth/*)."""

from flask import Blueprint, current_app, g
from flask_jwt_extended import get_jwt, get_jwt_identity

from app.extensions import limiter
from app.middleware.auth_middleware import auth_required
from app.services.auth_service import (
    ServiceResult,
    authenticate_google_user,
    login_user,
    register_user,
    request_password_reset,
    reset_password,
    revoke_token,
)
from app.utils.responses import error_response, success_response
from app.utils.validators import get_json_object

auth_bp = Blueprint("auth", __name__)


def _to_http_response(result: ServiceResult):
    """Convert a ServiceResult into a standardized JSON HTTP response."""
    if result.ok:
        return success_response(
            message=result.message,
            data=result.data,
            status_code=result.status_code,
        )
    return error_response(
        message=result.message,
        error=result.error or "Bad Request",
        status_code=result.status_code,
    )


@auth_bp.post("/register")
@limiter.limit(lambda: current_app.config["RATE_LIMIT_AUTH_REGISTER"])
def register():
    """Register a new standard user account."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(register_user(payload))


@auth_bp.post("/login")
@limiter.limit(lambda: current_app.config["RATE_LIMIT_AUTH_LOGIN"])
def login():
    """Authenticate credentials and issue a JWT access token."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(login_user(payload))


@auth_bp.post("/google")
@limiter.limit(lambda: current_app.config["RATE_LIMIT_AUTH_GOOGLE"])
def google_auth():
    """Verify a Google ID token and sign in or register a Google user."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(authenticate_google_user(payload))


@auth_bp.post("/logout")
@auth_required
def logout():
    """Revoke the current JWT access token in the MongoDB blocklist."""
    jwt_payload = get_jwt()
    result = revoke_token(
        jti=jwt_payload["jti"],
        token_type=jwt_payload.get("type", "access"),
        user_id=str(get_jwt_identity()),
        exp_timestamp=jwt_payload["exp"],
    )
    return _to_http_response(result)


@auth_bp.get("/me")
@auth_required
def current_user():
    """Return the authenticated user's sanitized account information."""
    return success_response(
        message="Current user retrieved successfully.",
        data={"user": g.current_user},
        status_code=200,
    )


@auth_bp.post("/forgot-password")
@limiter.limit(lambda: current_app.config["RATE_LIMIT_AUTH_FORGOT_PASSWORD"])
def forgot_password():
    """Initiate a single-use password reset flow without user enumeration."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(request_password_reset(payload))


@auth_bp.post("/reset-password")
@limiter.limit(lambda: current_app.config["RATE_LIMIT_AUTH_RESET_PASSWORD"])
def reset_password_route():
    """Consume a valid single-use reset token and set a new password."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(reset_password(payload))
