"""Server-enforced session lifecycle, timeout, and activity tracking service.

Security invariants:
- MongoDB `sessions` collection is authoritative for idle timeout, absolute
  lifetime, and explicit revocation.
- TTL indexes handle cleanup only; every authenticated request explicitly checks
  both `absolute_expires_at` and `last_activity_at` against current UTC time.
- Raw JWTs, Firebase ID tokens, and `sid` values are never logged or returned in
  serialized session metadata.
- Activity updates are throttled and NEVER extend `absolute_expires_at`.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any

from flask import current_app
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import get_db
from app.models.session_model import (
    SESSIONS_COLLECTION,
    build_session_document,
    ensure_utc,
    utc_now,
)


def _get_policy() -> tuple[int, int, int, int]:
    """Return (idle_minutes, absolute_minutes, warning_seconds, throttle_seconds)."""
    idle_minutes = int(current_app.config.get("SESSION_IDLE_TIMEOUT_MINUTES", 30))
    absolute_minutes = int(
        current_app.config.get("SESSION_ABSOLUTE_TIMEOUT_MINUTES", 480)
    )
    warning_seconds = int(current_app.config.get("SESSION_WARNING_SECONDS", 120))
    throttle_seconds = int(
        current_app.config.get("SESSION_ACTIVITY_THROTTLE_SECONDS", 60)
    )
    # Guard against warning exceeding idle timeout.
    warning_seconds = max(0, min(warning_seconds, idle_minutes * 60))
    return idle_minutes, absolute_minutes, warning_seconds, max(1, throttle_seconds)


def serialize_session_metadata(
    session_doc: dict[str, Any], *, now: datetime | None = None
) -> dict[str, Any]:
    """Return non-secret session timestamps and timeout policy for UI sync."""
    idle_minutes, absolute_minutes, warning_seconds, _throttle = _get_policy()
    current_time = ensure_utc(now) or utc_now()
    created_at = ensure_utc(session_doc.get("created_at")) or current_time
    last_activity_at = ensure_utc(session_doc.get("last_activity_at")) or created_at
    absolute_expires_at = ensure_utc(session_doc.get("absolute_expires_at")) or (
        created_at + timedelta(minutes=absolute_minutes)
    )
    idle_candidate = last_activity_at + timedelta(minutes=idle_minutes)
    idle_expires_at = min(idle_candidate, absolute_expires_at)

    return {
        "created_at": created_at.isoformat(),
        "last_activity_at": last_activity_at.isoformat(),
        "idle_expires_at": idle_expires_at.isoformat(),
        "absolute_expires_at": absolute_expires_at.isoformat(),
        "idle_timeout_seconds": idle_minutes * 60,
        "warning_seconds": warning_seconds,
        "absolute_timeout_seconds": absolute_minutes * 60,
        "server_time": current_time.isoformat(),
    }


def create_session(
    db: Database,
    *,
    user_id: str,
    auth_method: str,
    user_agent: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Create and persist a new active session; returns (sid, session_metadata)."""
    _idle_minutes, absolute_minutes, _warning, _throttle = _get_policy()
    sid = secrets.token_urlsafe(32)
    now = utc_now()
    session_doc = build_session_document(
        sid=sid,
        user_id=user_id,
        auth_method=auth_method,
        absolute_timeout_minutes=absolute_minutes,
        user_agent=user_agent,
        now=now,
    )
    db[SESSIONS_COLLECTION].insert_one(session_doc)
    return sid, serialize_session_metadata(session_doc, now=now)


def validate_and_touch_session(
    sid: Any,
    user_id: str,
    *,
    touch_activity: bool = True,
    force_touch: bool = False,
) -> tuple[dict[str, Any] | None, tuple[str, str, int] | None]:
    """Validate session existence, ownership, revocation, and timeouts.

    Returns (session_doc, None) on success or (None, (message, error, status))
    on rejection. Never relies on MongoDB TTL cleanup for authorization.
    """
    if not isinstance(sid, str) or not sid.strip():
        return None, (
            "Authentication session is missing or invalid. Please sign in again.",
            "Unauthorized",
            401,
        )

    db = get_db()
    if db is None:
        return None, (
            "Authentication service is temporarily unavailable.",
            "Service Unavailable",
            503,
        )

    clean_sid = sid.strip()
    try:
        session_doc = db[SESSIONS_COLLECTION].find_one({"sid": clean_sid})
    except PyMongoError as exc:
        current_app.logger.error(
            "Session lookup failed (%s).", type(exc).__name__
        )
        return None, (
            "Authentication service is temporarily unavailable.",
            "Service Unavailable",
            503,
        )

    if session_doc is None:
        return None, (
            "Authentication session was not found. Please sign in again.",
            "Unauthorized",
            401,
        )

    if session_doc.get("user_id") != str(user_id):
        return None, (
            "Authentication session is invalid. Please sign in again.",
            "Unauthorized",
            401,
        )

    if session_doc.get("revoked", False):
        return None, (
            "Authentication session has been revoked. Please sign in again.",
            "Unauthorized",
            401,
        )

    idle_minutes, _absolute_minutes, _warning, throttle_seconds = _get_policy()
    now = utc_now()
    absolute_expires_at = ensure_utc(session_doc.get("absolute_expires_at"))
    last_activity_at = ensure_utc(session_doc.get("last_activity_at"))

    if absolute_expires_at is None or last_activity_at is None:
        return None, (
            "Authentication session is invalid. Please sign in again.",
            "Unauthorized",
            401,
        )

    if now >= absolute_expires_at:
        return None, (
            "Session expired after reaching its maximum lifetime. Please sign in again.",
            "Unauthorized",
            401,
        )

    if (now - last_activity_at) >= timedelta(minutes=idle_minutes):
        return None, (
            "Session expired due to inactivity. Please sign in again.",
            "Unauthorized",
            401,
        )

    should_touch = touch_activity and (
        force_touch or (now - last_activity_at) >= timedelta(seconds=throttle_seconds)
    )
    if should_touch:
        try:
            db[SESSIONS_COLLECTION].update_one(
                {"sid": clean_sid, "revoked": False},
                {"$set": {"last_activity_at": now}},
            )
            session_doc["last_activity_at"] = now
        except PyMongoError as exc:
            current_app.logger.warning(
                "Session activity update failed (%s).", type(exc).__name__
            )

    return session_doc, None


def revoke_session(db: Database | None, sid: Any, reason: str = "logout") -> bool:
    """Revoke a single session by sid; returns True when no fatal error occurred."""
    if db is None or not isinstance(sid, str) or not sid.strip():
        return False
    now = utc_now()
    try:
        db[SESSIONS_COLLECTION].update_one(
            {"sid": sid.strip(), "revoked": False},
            {
                "$set": {
                    "revoked": True,
                    "revoked_at": now,
                    "revoked_reason": reason,
                }
            },
        )
        return True
    except PyMongoError as exc:
        current_app.logger.error(
            "Session revocation failed (%s).", type(exc).__name__
        )
        return False


def revoke_all_user_sessions(
    db: Database | None, user_id: str, reason: str
) -> bool:
    """Revoke every active session owned by user_id (e.g. password change/reset/suspend)."""
    if db is None or not user_id:
        return False
    now = utc_now()
    try:
        db[SESSIONS_COLLECTION].update_many(
            {"user_id": str(user_id), "revoked": False},
            {
                "$set": {
                    "revoked": True,
                    "revoked_at": now,
                    "revoked_reason": reason,
                }
            },
        )
        return True
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to revoke user sessions (%s).", type(exc).__name__
        )
        return False
