"""Token document helpers for JWT blocklist and password reset collections."""

import hashlib
from datetime import datetime, timezone
from typing import Any

TOKEN_BLOCKLIST_COLLECTION = "token_blocklist"
PASSWORD_RESET_TOKENS_COLLECTION = "password_reset_tokens"


def hash_reset_token(raw_token: str) -> str:
    """Hash a high-entropy password reset token with SHA-256 for storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def build_blocklist_document(
    jti: str,
    token_type: str,
    user_id: str | None,
    expires_at: datetime,
) -> dict[str, Any]:
    """Build a document representing a revoked JWT token."""
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return {
        "jti": jti,
        "token_type": token_type,
        "user_id": user_id,
        "revoked_at": datetime.now(timezone.utc),
        "expires_at": expires_at,
    }


def build_reset_token_document(
    user_id: str,
    token_hash: str,
    expires_at: datetime,
) -> dict[str, Any]:
    """Build a single-use hashed password reset token document."""
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return {
        "user_id": user_id,
        "token_hash": token_hash,
        "used": False,
        "used_at": None,
        "created_at": datetime.now(timezone.utc),
        "expires_at": expires_at,
    }
