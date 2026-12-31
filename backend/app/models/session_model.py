"""Session document builder for the MongoDB sessions collection."""

from datetime import datetime, timedelta, timezone
from typing import Any

SESSIONS_COLLECTION = "sessions"

MAX_USER_AGENT_LENGTH = 200


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def ensure_utc(value: Any) -> datetime | None:
    """Normalize a datetime value to timezone-aware UTC when valid."""
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def sanitize_user_agent(raw_ua: str | None) -> str | None:
    """Store a bounded, sanitized User-Agent string without control characters."""
    if not raw_ua or not isinstance(raw_ua, str):
        return None
    cleaned = " ".join(
        "".join(ch if 32 <= ord(ch) < 127 else " " for ch in raw_ua).split()
    )
    return cleaned[:MAX_USER_AGENT_LENGTH] or None


def build_session_document(
    *,
    sid: str,
    user_id: str,
    auth_method: str,
    absolute_timeout_minutes: int,
    user_agent: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a new active session document (never stores raw JWTs or tokens)."""
    created_at = ensure_utc(now) or utc_now()
    absolute_expires_at = created_at + timedelta(minutes=absolute_timeout_minutes)
    return {
        "sid": sid,
        "user_id": str(user_id),
        "auth_method": auth_method,
        "created_at": created_at,
        "last_activity_at": created_at,
        "absolute_expires_at": absolute_expires_at,
        "revoked": False,
        "revoked_at": None,
        "revoked_reason": None,
        "user_agent": sanitize_user_agent(user_agent),
    }
