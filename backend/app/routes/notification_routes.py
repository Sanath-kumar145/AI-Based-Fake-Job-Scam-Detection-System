"""Notification routes blueprint (/api/notifications/*)."""

from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity

from app.middleware.auth_middleware import auth_required, auth_required_passive
from app.services.auth_service import ServiceResult
from app.services.notification_service import (
    delete_notification,
    get_unread_count,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)
from app.utils.responses import error_response, success_response

notification_bp = Blueprint("notifications", __name__)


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


@notification_bp.get("")
@auth_required
def get_notifications():
    """List paginated notifications owned by the authenticated user."""
    return _to_http_response(
        list_notifications(str(get_jwt_identity()), request.args.to_dict())
    )


@notification_bp.get("/unread-count")
@auth_required_passive
def get_notifications_unread_count():
    """Return the authenticated user's unread notification count."""
    return _to_http_response(get_unread_count(str(get_jwt_identity())))


@notification_bp.patch("/<string:notification_id>/read")
@auth_required
def patch_notification_read(notification_id: str):
    """Mark a single notification owned by the user as read."""
    return _to_http_response(
        mark_notification_read(str(get_jwt_identity()), notification_id)
    )


@notification_bp.post("/read-all")
@auth_required
def post_notifications_read_all():
    """Mark all unread notifications owned by the user as read."""
    return _to_http_response(mark_all_notifications_read(str(get_jwt_identity())))


@notification_bp.delete("/<string:notification_id>")
@auth_required
def delete_single_notification(notification_id: str):
    """Delete a single notification owned by the authenticated user."""
    return _to_http_response(
        delete_notification(str(get_jwt_identity()), notification_id)
    )
