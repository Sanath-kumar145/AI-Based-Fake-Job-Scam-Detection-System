"""User document helpers and serialization for the MongoDB users collection."""

from datetime import datetime, timezone
from typing import Any

USERS_COLLECTION = "users"

ROLE_USER = "user"
ROLE_ADMIN = "admin"
VALID_ROLES = (ROLE_USER, ROLE_ADMIN)

UPDATABLE_PROFILE_FIELDS = frozenset({"full_name", "phone", "location", "bio"})

DEFAULT_ALERT_PREFERENCES: dict[str, bool] = {
    "email_alerts": True,
    "high_risk_push": True,
    "weekly_digest": False,
}
ALERT_PREFERENCE_KEYS = frozenset(DEFAULT_ALERT_PREFERENCES.keys())


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def serialize_alert_preferences(raw: Any) -> dict[str, bool]:
    """Return alert preference booleans merged safely with defaults."""
    prefs = dict(DEFAULT_ALERT_PREFERENCES)
    if isinstance(raw, dict):
        for key in ALERT_PREFERENCE_KEYS:
            value = raw.get(key)
            if isinstance(value, bool):
                prefs[key] = value
    return prefs


def build_user_document(
    full_name: str,
    email: str,
    phone: str,
    password_hash: str,
) -> dict[str, Any]:
    """Build a new user document with role strictly assigned to 'user'.

    Omits google_sub so MongoDB's sparse unique index only covers Google-linked
    documents.
    """
    now = utc_now()
    return {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "location": "",
        "bio": "",
        "alert_preferences": dict(DEFAULT_ALERT_PREFERENCES),
        "password_hash": password_hash,
        "role": ROLE_USER,
        "is_active": True,
        "token_version": 0,
        "created_at": now,
        "updated_at": now,
    }


def build_google_user_document(
    full_name: str,
    email: str,
    google_sub: str,
) -> dict[str, Any]:
    """Build a new verified Google user document with role forced to 'user'.

    Omits password_hash because password login is not enabled for Google-only
    accounts.
    """
    now = utc_now()
    return {
        "full_name": full_name,
        "email": email,
        "phone": None,
        "location": "",
        "bio": "",
        "alert_preferences": dict(DEFAULT_ALERT_PREFERENCES),
        "google_sub": google_sub,
        "role": ROLE_USER,
        "is_active": True,
        "token_version": 0,
        "created_at": now,
        "updated_at": now,
    }


def build_firebase_google_user_document(
    full_name: str,
    email: str,
    firebase_uid: str,
    google_sub: str | None = None,
) -> dict[str, Any]:
    """Build a new verified Firebase Google user document with role forced to 'user'.

    Omits password_hash so password login is never enabled for Google-only
    accounts, and omits google_sub when absent so the sparse unique index only
    covers documents that actually carry a Google subject ID.
    """
    now = utc_now()
    doc: dict[str, Any] = {
        "full_name": full_name,
        "email": email,
        "phone": None,
        "location": "",
        "bio": "",
        "alert_preferences": dict(DEFAULT_ALERT_PREFERENCES),
        "firebase_uid": firebase_uid,
        "role": ROLE_USER,
        "is_active": True,
        "token_version": 0,
        "created_at": now,
        "updated_at": now,
    }
    if google_sub:
        doc["google_sub"] = google_sub
    return doc


def _format_datetime(value: Any) -> str | None:
    """Format a datetime value as an ISO 8601 UTC string when present."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return None


def serialize_user(user_doc: dict[str, Any]) -> dict[str, Any]:
    """Return a sanitized user payload excluding password hashes and internals."""
    stored_hash = user_doc.get("password_hash")
    has_password = bool(isinstance(stored_hash, str) and stored_hash)
    return {
        "id": str(user_doc["_id"]),
        "full_name": user_doc.get("full_name", ""),
        "email": user_doc.get("email", ""),
        "phone": user_doc.get("phone", ""),
        "location": user_doc.get("location") or "",
        "bio": user_doc.get("bio") or "",
        "alert_preferences": serialize_alert_preferences(
            user_doc.get("alert_preferences")
        ),
        "has_password": has_password,
        "role": user_doc.get("role", ROLE_USER),
        "is_active": bool(user_doc.get("is_active", True)),
        "created_at": _format_datetime(user_doc.get("created_at")),
        "updated_at": _format_datetime(user_doc.get("updated_at")),
    }
