"""Admin analytics, user management, and model evaluation routes (/api/admin/*)."""

from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity

from app.extensions import limiter, user_or_ip_rate_limit_key
from app.middleware.auth_middleware import role_required
from app.models.user_model import ROLE_ADMIN
from app.services.admin_service import (
    get_admin_analytics_overview,
    get_model_evaluation_metadata,
    list_admin_users,
    update_admin_user_status,
)
from app.services.auth_service import ServiceResult
from app.utils.responses import error_response, success_response
from app.utils.validators import get_json_object

admin_bp = Blueprint("admin", __name__)


def _to_http_response(result: ServiceResult):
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


@admin_bp.get("/analytics/overview")
@role_required(ROLE_ADMIN)
def get_overview_analytics():
    """Return aggregate platform scan, report, user, trend, and keyword stats."""
    return _to_http_response(get_admin_analytics_overview(request.args.to_dict()))


@admin_bp.get("/users")
@role_required(ROLE_ADMIN)
def get_users():
    """List paginated, sanitized user accounts with scan counts (admin only)."""
    return _to_http_response(list_admin_users(request.args.to_dict()))


@admin_bp.patch("/users/<string:user_id>/status")
@role_required(ROLE_ADMIN)
@limiter.limit("30 per hour", key_func=user_or_ip_rate_limit_key)
def patch_user_status(user_id: str):
    """Activate or deactivate a user account (admin only, no self-suspension)."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(
        update_admin_user_status(str(get_jwt_identity()), user_id, payload)
    )


@admin_bp.get("/model-evaluation")
@role_required(ROLE_ADMIN)
def get_model_evaluation():
    """Return actual saved ML evaluation metadata (admin only)."""
    return _to_http_response(get_model_evaluation_metadata())
