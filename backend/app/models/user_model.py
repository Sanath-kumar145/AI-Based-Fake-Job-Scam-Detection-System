"""User document helpers and serialization for the MongoDB users collection."""

from datetime import datetime, timezone
from typing import Any

USERS_COLLECTION = "users"

ROLE_USER = "user"
ROLE_ADMIN = "admin"
VALID_ROLES = (ROLE_USER, ROLE_ADMIN)

UPDATABLE_PROFILE_FIELDS = frozenset({"full_name", "phone"})


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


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
        "google_sub": google_sub,
        "role": ROLE_USER,
        "is_active": True,
        "token_version": 0,
        "created_at": now,
        "updated_at": now,
    }


def _format_datetime(value: Any) -> str | None:
    """Format a datetime value as an ISO 8601 UTC string when present."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return None


def serialize_user(user_doc: dict[str, Any]) -> dict[str, Any]:
    """Return a sanitized user payload excluding password hashes and internals."""
    return {
        "id": str(user_doc["_id"]),
        "full_name": user_doc.get("full_name", ""),
        "email": user_doc.get("email", ""),
        "phone": user_doc.get("phone", ""),
        "role": user_doc.get("role", ROLE_USER),
        "is_active": bool(user_doc.get("is_active", True)),
        "created_at": _format_datetime(user_doc.get("created_at")),
        "updated_at": _format_datetime(user_doc.get("updated_at")),
    }
