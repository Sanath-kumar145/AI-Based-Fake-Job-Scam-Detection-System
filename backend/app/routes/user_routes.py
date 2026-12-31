"""User profile and role-protected routes blueprint (/api/users/*)."""

from flask import Blueprint, current_app, g
from flask_jwt_extended import get_jwt_identity

from app.extensions import limiter, user_or_ip_rate_limit_key
from app.middleware.auth_middleware import auth_required, role_required
from app.models.user_model import ROLE_ADMIN
from app.services.auth_service import (
    change_user_password,
    update_user_alert_preferences,
    update_user_profile,
)
from app.utils.responses import error_response, success_response
from app.utils.validators import get_json_object

user_bp = Blueprint("users", __name__)


@user_bp.get("/profile")
@auth_required
def get_profile():
    """Retrieve the authenticated user's profile."""
    return success_response(
        message="Profile retrieved successfully.",
        data={"user": g.current_user},
        status_code=200,
    )


@user_bp.put("/profile")
@auth_required
def put_profile():
    """Update allowed profile fields (full_name, phone, location, bio) for the current user."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    result = update_user_profile(str(get_jwt_identity()), payload)
    if result.ok:
        return success_response(result.message, data=result.data, status_code=result.status_code)
    return error_response(result.message, result.error or "Bad Request", result.status_code)


@user_bp.get("/preferences")
@auth_required
def get_preferences():
    """Retrieve the authenticated user's persisted alert preferences."""
    return success_response(
        message="Alert preferences retrieved successfully.",
        data={"alert_preferences": g.current_user["alert_preferences"]},
        status_code=200,
    )


@user_bp.put("/preferences")
@auth_required
def put_preferences():
    """Update persistent alert preference booleans for the current user."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    result = update_user_alert_preferences(str(get_jwt_identity()), payload)
    if result.ok:
        return success_response(result.message, data=result.data, status_code=result.status_code)
    return error_response(result.message, result.error or "Bad Request", result.status_code)


@user_bp.put("/change-password")
@auth_required
@limiter.limit(
    lambda: current_app.config["RATE_LIMIT_CHANGE_PASSWORD"],
    key_func=user_or_ip_rate_limit_key,
)
def put_change_password():
    """Change the authenticated user's password after verifying current password."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    result = change_user_password(str(get_jwt_identity()), payload)
    if result.ok:
        return success_response(result.message, data=result.data, status_code=result.status_code)
    return error_response(result.message, result.error or "Bad Request", result.status_code)


@user_bp.get("/admin-check")
@role_required(ROLE_ADMIN)
def admin_check():
    """Admin-only endpoint used to enforce and verify role-based authorization."""
    return success_response(
        message="Admin access verified.",
        data={"role": g.current_user["role"]},
        status_code=200,
    )
