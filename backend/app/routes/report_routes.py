"""Scam report routes blueprints (/api/reports/* and /api/admin/reports/*)."""

from flask import Blueprint, current_app, g, request
from flask_jwt_extended import get_jwt_identity

from app.extensions import limiter, user_or_ip_rate_limit_key
from app.middleware.auth_middleware import auth_required, role_required
from app.models.user_model import ROLE_ADMIN
from app.services.auth_service import ServiceResult
from app.services.report_service import (
    create_report,
    get_user_report,
    list_admin_reports,
    list_user_reports,
    update_admin_report,
)
from app.utils.responses import error_response, success_response
from app.utils.validators import get_json_object

report_bp = Blueprint("reports", __name__)
admin_report_bp = Blueprint("admin_reports", __name__)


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


@report_bp.post("")
@auth_required
@limiter.limit(
    lambda: current_app.config["RATE_LIMIT_REPORTS_CREATE"],
    key_func=user_or_ip_rate_limit_key,
)
def post_report():
    """Submit a new scam report for the authenticated user."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(create_report(g.current_user_doc, payload))


@report_bp.get("")
@auth_required
def get_reports():
    """List paginated scam reports submitted by the authenticated user."""
    return _to_http_response(
        list_user_reports(str(get_jwt_identity()), request.args.to_dict())
    )


@report_bp.get("/<string:report_id>")
@auth_required
def get_single_report(report_id: str):
    """Retrieve a single scam report owned by the authenticated user."""
    return _to_http_response(get_user_report(str(get_jwt_identity()), report_id))


@admin_report_bp.get("")
@role_required(ROLE_ADMIN)
def get_all_reports_admin():
    """List all users' scam reports for authorized administrators."""
    return _to_http_response(list_admin_reports(request.args.to_dict()))


@admin_report_bp.patch("/<string:report_id>")
@role_required(ROLE_ADMIN)
def patch_report_admin(report_id: str):
    """Update a report's triage status and/or investigation notes (admin only)."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(
        update_admin_report(str(get_jwt_identity()), report_id, payload)
    )
