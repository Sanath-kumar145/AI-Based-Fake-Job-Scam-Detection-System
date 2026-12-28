"""Input validation and normalization helpers."""

import re
from typing import Any

from flask import request

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_ALLOWED_REGEX = re.compile(r"^\+?[\d\s\-()]{7,20}$")


def normalize_email(email: str) -> str:
    """Normalize an email address by trimming whitespace and lowercasing."""
    return email.strip().lower()


def is_valid_email(email: str) -> bool:
    """Return True when the normalized email matches a basic valid format."""
    if len(email) > 254:
        return False
    return bool(EMAIL_REGEX.match(email))


def validate_full_name(value: Any) -> tuple[str | None, str | None]:
    """Validate and trim a user's full name."""
    if not isinstance(value, str):
        return None, "Full name is required."
    cleaned = " ".join(value.strip().split())
    if len(cleaned) < 2 or len(cleaned) > 120:
        return None, "Full name must be between 2 and 120 characters."
    return cleaned, None


def validate_email_field(value: Any) -> tuple[str | None, str | None]:
    """Validate and normalize an email input field."""
    if not isinstance(value, str) or not value.strip():
        return None, "Email address is required."
    normalized = normalize_email(value)
    if not is_valid_email(normalized):
        return None, "Please provide a valid email address."
    return normalized, None


def validate_phone(value: Any) -> tuple[str | None, str | None]:
    """Validate and sanitize a phone number string."""
    if not isinstance(value, str) or not value.strip():
        return None, "Phone number is required."
    cleaned = value.strip()
    if not PHONE_ALLOWED_REGEX.match(cleaned):
        return None, "Please provide a valid phone number."
    digits_only = re.sub(r"\D", "", cleaned)
    if len(digits_only) < 7 or len(digits_only) > 15:
        return None, "Phone number must contain between 7 and 15 digits."
    return cleaned, None


def validate_password(value: Any, field_name: str = "Password") -> tuple[str | None, str | None]:
    """Validate password length and basic complexity."""
    if not isinstance(value, str) or not value:
        return None, f"{field_name} is required."
    if len(value) < 8:
        return None, f"{field_name} must be at least 8 characters long."
    if len(value) > 128:
        return None, f"{field_name} must be at most 128 characters long."
    if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
        return None, f"{field_name} must contain at least one letter and one number."
    return value, None


def get_json_object() -> tuple[dict[str, Any] | None, str | None]:
    """Parse and return a JSON object body from the active Flask request."""
    if not request.is_json:
        return None, "Request body must be valid JSON."
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None, "Request body must be a JSON object."
    return payload, None
