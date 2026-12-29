"""Job analysis routes blueprint (/api/analyses/*)."""

from flask import Blueprint, current_app, request
from flask_jwt_extended import get_jwt_identity

from app.extensions import limiter, user_or_ip_rate_limit_key
from app.middleware.auth_middleware import auth_required
from app.services.analysis_service import (
    create_analysis,
    delete_analysis,
    get_analysis,
    list_analyses,
)
from app.services.auth_service import ServiceResult
from app.utils.responses import error_response, success_response
from app.utils.validators import get_json_object

analysis_bp = Blueprint("analyses", __name__)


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


@analysis_bp.post("")
@auth_required
@limiter.limit(
    lambda: current_app.config["RATE_LIMIT_ANALYSES_CREATE"],
    key_func=user_or_ip_rate_limit_key,
)
def post_analysis():
    """Run and store a rules-only job analysis for the authenticated user."""
    payload, err = get_json_object()
    if err or payload is None:
        return error_response(err or "Invalid JSON body.", "Bad Request", 400)
    return _to_http_response(create_analysis(str(get_jwt_identity()), payload))


@analysis_bp.get("")
@auth_required
def get_analyses():
    """List paginated job analyses owned by the authenticated user."""
    return _to_http_response(list_analyses(str(get_jwt_identity()), request.args.to_dict()))


@analysis_bp.get("/<string:analysis_id>")
@auth_required
def get_single_analysis(analysis_id: str):
    """Retrieve a single job analysis owned by the authenticated user."""
    return _to_http_response(get_analysis(str(get_jwt_identity()), analysis_id))


@analysis_bp.delete("/<string:analysis_id>")
@auth_required
def delete_single_analysis(analysis_id: str):
    """Delete a single job analysis owned by the authenticated user."""
    return _to_http_response(delete_analysis(str(get_jwt_identity()), analysis_id))
