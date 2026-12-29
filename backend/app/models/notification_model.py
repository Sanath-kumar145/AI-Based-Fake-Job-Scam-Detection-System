"""Notification document builders and serialization for MongoDB."""

from datetime import datetime, timezone
from typing import Any

NOTIFICATIONS_COLLECTION = "notifications"

NOTIFICATION_TYPE_DANGER = "danger"
NOTIFICATION_TYPE_WARNING = "warning"
NOTIFICATION_TYPE_SUCCESS = "success"
NOTIFICATION_TYPE_INFO = "info"

VALID_NOTIFICATION_TYPES = (
    NOTIFICATION_TYPE_DANGER,
    NOTIFICATION_TYPE_WARNING,
    NOTIFICATION_TYPE_SUCCESS,
    NOTIFICATION_TYPE_INFO,
)


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _format_datetime(value: Any) -> str | None:
    """Format a datetime value as an ISO 8601 UTC string when present."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return None


def build_notification_document(
    user_id: str,
    notification_type: str,
    title: str,
    message: str,
    link: str | None = None,
) -> dict[str, Any]:
    """Build a persisted MongoDB document for a user-scoped notification."""
    safe_type = (
        notification_type
        if notification_type in VALID_NOTIFICATION_TYPES
        else NOTIFICATION_TYPE_INFO
    )
    return {
        "user_id": user_id,
        "type": safe_type,
        "title": title,
        "message": message,
        "link": link,
        "read": False,
        "read_at": None,
        "created_at": utc_now(),
    }


def serialize_notification(doc: dict[str, Any]) -> dict[str, Any]:
    """Return a clean snake_case API representation of a notification."""
    return {
        "id": str(doc["_id"]),
        "type": doc.get("type", NOTIFICATION_TYPE_INFO),
        "title": doc.get("title", ""),
        "message": doc.get("message", ""),
        "link": doc.get("link"),
        "read": bool(doc.get("read", False)),
        "read_at": _format_datetime(doc.get("read_at")),
        "created_at": _format_datetime(doc.get("created_at")),
    }
