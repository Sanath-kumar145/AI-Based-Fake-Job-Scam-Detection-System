"""Shared text cleaning and feature-text builders for JobShield AI ML pipeline.

Used identically during offline training/evaluation and future online inference
so train/serving preprocessing cannot drift.
"""

import hashlib
import html
import re
from typing import Any

# Fields excluded intentionally: `id` (surrogate key) and binary missingness flags
# (telecommuting, has_company_logo, has_questions) that live API input does not supply.
FULL_TEXT_COLUMNS: tuple[str, ...] = (
    "title",
    "company_profile",
    "description",
    "requirements",
    "benefits",
    "salary_range",
)

# Matches the fields collected by POST /api/analyses in production.
SERVING_ALIGNED_COLUMNS: tuple[str, ...] = (
    "title",
    "salary_range",
    "description",
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_EMSCAD_URL_RE = re.compile(r"#url_[a-z0-9]+#", re.IGNORECASE)
_EMSCAD_EMAIL_RE = re.compile(r"#email_[a-z0-9]+#", re.IGNORECASE)
_EMSCAD_PHONE_RE = re.compile(r"#phone_[a-z0-9]+#", re.IGNORECASE)
_RAW_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_RAW_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_WHITESPACE_RE = re.compile(r"\s+")


def safe_str(value: Any) -> str:
    """Convert a cell/field value to a stripped string, handling None/NaN safely."""
    if value is None:
        return ""
    # Handle float NaN without importing numpy/pandas.
    if isinstance(value, float) and value != value:
        return ""
    return str(value).strip()


def clean_text(raw_value: Any) -> str:
    """Normalize raw job text: strip HTML, normalize placeholders, lowercase."""
    text = safe_str(raw_value)
    if not text:
        return ""

    text = html.unescape(text)
    text = _HTML_TAG_RE.sub(" ", text)

    # Normalize EMSCAD placeholders and live equivalents to shared tokens.
    text = _EMSCAD_URL_RE.sub(" __url__ ", text)
    text = _EMSCAD_EMAIL_RE.sub(" __email__ ", text)
    text = _EMSCAD_PHONE_RE.sub(" __phone__ ", text)
    text = _RAW_URL_RE.sub(" __url__ ", text)
    text = _RAW_EMAIL_RE.sub(" __email__ ", text)

    text = text.lower()
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text


def build_combined_text(record: dict[str, Any], columns: tuple[str, ...]) -> str:
    """Join cleaned text fields cleanly with spacing."""
    parts = [clean_text(record.get(col)) for col in columns]
    return " ".join(part for part in parts if part)


def text_group_hash(text: str) -> str:
    """Compute a stable SHA-256 group hash for leakage-free deduplication/splitting."""
    normalized = _WHITESPACE_RE.sub(" ", (text or "").lower()).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
