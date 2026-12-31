"""Validation helpers for job analysis creation and listing endpoints."""

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse, urlunparse

from app.models.analysis_model import (
    SOURCE_TYPE_TEXT,
    SOURCE_TYPE_URL,
    VALID_SOURCE_TYPES,
)
from app.utils.validators import is_valid_email, normalize_email

MAX_TITLE_LENGTH = 200
MAX_COMPANY_LENGTH = 200
MAX_URL_LENGTH = 2048
MAX_EMAIL_LENGTH = 254
MAX_SALARY_LENGTH = 120
MAX_SKILLS_LENGTH = 500
MAX_EXPERIENCE_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 20_000
MAX_SEARCH_QUERY_LENGTH = 120
MAX_LIST_LIMIT = 50
DEFAULT_LIST_LIMIT = 6
ALLOWED_RISK_FILTERS = frozenset({"all", "genuine", "suspicious", "high"})
ALLOWED_DAYS_FILTERS = frozenset({7, 14, 30})


def _validate_optional_text(
    value: Any, field_label: str, max_length: int
) -> tuple[str | None, str | None]:
    """Validate an optional string field, returning trimmed text or None."""
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, f"{field_label} must be a string."
    cleaned = value.strip()
    if not cleaned:
        return None, None
    if len(cleaned) > max_length:
        return None, f"{field_label} must be at most {max_length} characters long."
    return cleaned, None


_HOSTNAME_LABEL_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")
_TLD_ALPHA_RE = re.compile(r"^[a-zA-Z]{2,}$")


def _is_valid_hostname(hostname: str) -> bool:
    """Validate RFC-style hostname structure without imposing arbitrary TLD length caps."""
    if not hostname or len(hostname) > 253:
        return False
    if hostname == "localhost":
        return True
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        pass
    if hostname.endswith(".") or hostname.startswith(".") or ".." in hostname:
        return False
    labels = hostname.split(".")
    if len(labels) < 2:
        return False
    if not all(_HOSTNAME_LABEL_RE.match(label) for label in labels):
        return False
    tld = labels[-1]
    # Allow punycode TLDs (xn--...) and standard alphabetic TLDs (>= 2 chars).
    if tld.lower().startswith("xn--"):
        return len(tld) >= 6
    return bool(_TLD_ALPHA_RE.match(tld))


def validate_url(
    value: Any, field_label: str, required: bool = False
) -> tuple[str | None, str | None]:
    """Validate an HTTP/HTTPS URL safely without making any network requests.

    - Rejects backslashes, whitespace, and ASCII control characters.
    - Rejects port 0 and ports outside 1-65535.
    - Normalizes raw Unicode IDN hostnames to ASCII punycode (via IDNA) while
      preserving scheme, credentials (for metadata risk analysis), port, path,
      query, and fragment.
    """
    if value is None:
        return (None, f"{field_label} is required.") if required else (None, None)
    if not isinstance(value, str):
        return None, f"{field_label} must be a string."
    cleaned = value.strip()
    if not cleaned:
        return (None, f"{field_label} is required.") if required else (None, None)
    if len(cleaned) > MAX_URL_LENGTH:
        return None, f"{field_label} must be at most {MAX_URL_LENGTH} characters long."
    if "\\" in cleaned:
        return None, f"{field_label} must not contain backslashes."
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None, f"{field_label} must be a valid HTTP or HTTPS URL."

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"}:
        return None, f"{field_label} must start with http:// or https://."

    try:
        port = parsed.port
    except ValueError:
        return None, f"{field_label} contains an invalid port."
    if port is not None and not (1 <= port <= 65535):
        return None, f"{field_label} port must be between 1 and 65535."

    raw_hostname = (parsed.hostname or "").strip()
    if not raw_hostname:
        return None, f"{field_label} must include a valid domain name."

    hostname = raw_hostname.lower()
    if not raw_hostname.isascii():
        # Reject empty labels or leading/trailing dots before IDNA encoding.
        if (
            raw_hostname.startswith(".")
            or raw_hostname.endswith(".")
            or ".." in raw_hostname
        ):
            return None, f"{field_label} must include a valid domain name."
        try:
            ascii_host = raw_hostname.encode("idna").decode("ascii").lower()
        except (UnicodeError, UnicodeEncodeError):
            return None, f"{field_label} must include a valid domain name."
        if not _is_valid_hostname(ascii_host):
            return None, f"{field_label} must include a valid domain name."
        raw_netloc = parsed.netloc
        host_with_port = f"{ascii_host}:{port}" if port is not None else ascii_host
        if "@" in raw_netloc:
            userinfo, _ = raw_netloc.rsplit("@", 1)
            new_netloc = f"{userinfo}@{host_with_port}"
        else:
            new_netloc = host_with_port
        cleaned = urlunparse(parsed._replace(netloc=new_netloc))
        return cleaned, None

    if not _is_valid_hostname(hostname):
        return None, f"{field_label} must include a valid domain name."
    return cleaned, None


def validate_optional_email(value: Any) -> tuple[str | None, str | None]:
    """Validate and normalize an optional contact email address."""
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, "contact_email must be a string."
    cleaned = value.strip()
    if not cleaned:
        return None, None
    if len(cleaned) > MAX_EMAIL_LENGTH:
        return None, f"contact_email must be at most {MAX_EMAIL_LENGTH} characters long."
    normalized = normalize_email(cleaned)
    if not is_valid_email(normalized):
        return None, "Please provide a valid contact_email address."
    return normalized, None


def validate_analysis_payload(
    payload: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and sanitize a POST /api/analyses request payload.

    Strictly ignores client-supplied user_id, risk_score, classification,
    analysis_engine, or model_version fields.
    """
    raw_source = payload.get("source_type", SOURCE_TYPE_TEXT)
    if not isinstance(raw_source, str):
        return None, "source_type must be either 'text' or 'url'."
    source_type = raw_source.strip().lower()
    if source_type not in VALID_SOURCE_TYPES:
        return None, "source_type must be either 'text' or 'url'."

    job_title, err = _validate_optional_text(
        payload.get("job_title"), "job_title", MAX_TITLE_LENGTH
    )
    if err:
        return None, err

    company_name, err = _validate_optional_text(
        payload.get("company_name"), "company_name", MAX_COMPANY_LENGTH
    )
    if err:
        return None, err

    website, err = validate_url(payload.get("website"), "website", required=False)
    if err:
        return None, err

    contact_email, err = validate_optional_email(payload.get("contact_email"))
    if err:
        return None, err

    salary_range, err = _validate_optional_text(
        payload.get("salary_range"), "salary_range", MAX_SALARY_LENGTH
    )
    if err:
        return None, err

    required_skills, err = _validate_optional_text(
        payload.get("required_skills"), "required_skills", MAX_SKILLS_LENGTH
    )
    if err:
        return None, err

    experience, err = _validate_optional_text(
        payload.get("experience"), "experience", MAX_EXPERIENCE_LENGTH
    )
    if err:
        return None, err

    application_link, err = validate_url(
        payload.get("application_link"), "application_link", required=False
    )
    if err:
        return None, err

    job_url, err = validate_url(
        payload.get("job_url"),
        "job_url",
        required=(source_type == SOURCE_TYPE_URL),
    )
    if err:
        return None, err

    job_description, err = _validate_optional_text(
        payload.get("job_description"), "job_description", MAX_DESCRIPTION_LENGTH
    )
    if err:
        return None, err

    if source_type == SOURCE_TYPE_TEXT:
        if not job_title and not job_description:
            return (
                None,
                "Please provide at least job_title or job_description for text analysis.",
            )
    else:
        # In URL metadata mode, never fabricate an extracted description.
        job_description = ""

    return (
        {
            "source_type": source_type,
            "job_title": job_title,
            "company_name": company_name,
            "website": website,
            "contact_email": contact_email,
            "salary_range": salary_range,
            "required_skills": required_skills,
            "experience": experience,
            "application_link": application_link,
            "job_url": job_url,
            "job_description": job_description or "",
        },
        None,
    )


def parse_analysis_list_params(
    args: dict[str, str],
) -> tuple[dict[str, Any] | None, str | None]:
    """Parse and validate query parameters for GET /api/analyses."""
    raw_page = args.get("page", "1")
    try:
        page = int(raw_page)
    except ValueError:
        return None, "page must be a positive integer."
    if page < 1:
        return None, "page must be a positive integer."

    raw_limit = args.get("limit", str(DEFAULT_LIST_LIMIT))
    try:
        limit = int(raw_limit)
    except ValueError:
        return None, f"limit must be an integer between 1 and {MAX_LIST_LIMIT}."
    if limit < 1 or limit > MAX_LIST_LIMIT:
        return None, f"limit must be an integer between 1 and {MAX_LIST_LIMIT}."

    q = (args.get("q") or "").strip()
    if len(q) > MAX_SEARCH_QUERY_LENGTH:
        return None, f"q must be at most {MAX_SEARCH_QUERY_LENGTH} characters long."

    risk = (args.get("risk") or "all").strip().lower()
    if risk not in ALLOWED_RISK_FILTERS:
        return None, "risk must be one of: all, genuine, suspicious, high."

    raw_days = (args.get("days") or "").strip()
    days: int | None = None
    if raw_days and raw_days.lower() != "all":
        try:
            parsed_days = int(raw_days)
        except ValueError:
            return None, "days must be one of: 7, 14, 30."
        if parsed_days not in ALLOWED_DAYS_FILTERS:
            return None, "days must be one of: 7, 14, 30."
        days = parsed_days

    return (
        {
            "page": page,
            "limit": limit,
            "q": q,
            "risk": risk,
            "days": days,
        },
        None,
    )
