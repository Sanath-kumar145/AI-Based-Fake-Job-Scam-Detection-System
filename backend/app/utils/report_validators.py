"""Validation helpers for scam report and notification endpoints."""

from typing import Any

from bson import ObjectId
from bson.errors import InvalidId

from app.models.report_model import VALID_REPORT_STATUSES
from app.utils.analysis_validators import validate_url

MAX_REPORT_TITLE_LENGTH = 200
MAX_REPORT_COMPANY_LENGTH = 200
MAX_REPORT_DESCRIPTION_LENGTH = 20_000
MAX_REPORT_REASON_LENGTH = 250
MAX_REPORT_DETAILS_LENGTH = 2_000
MAX_ADMIN_NOTES_LENGTH = 2_000
MAX_SEARCH_QUERY_LENGTH = 120

DEFAULT_REPORT_LIMIT = 10
DEFAULT_ADMIN_REPORT_LIMIT = 20
DEFAULT_NOTIFICATION_LIMIT = 20
MAX_LIST_LIMIT = 100

ALLOWED_NOTIFICATION_FILTERS = frozenset({"all", "unread"})


def parse_object_id(raw_id: str | None) -> ObjectId | None:
    """Safely convert a string to a MongoDB ObjectId, returning None if invalid."""
    if not raw_id or not isinstance(raw_id, str):
        return None
    try:
        return ObjectId(raw_id.strip())
    except (InvalidId, TypeError, ValueError):
        return None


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


def _parse_pagination(
    args: dict[str, str], default_limit: int
) -> tuple[int | None, int | None, str | None]:
    """Validate page and limit query parameters."""
    raw_page = args.get("page", "1")
    try:
        page = int(raw_page)
    except ValueError:
        return None, None, "page must be a positive integer."
    if page < 1:
        return None, None, "page must be a positive integer."

    raw_limit = args.get("limit", str(default_limit))
    try:
        limit = int(raw_limit)
    except ValueError:
        return None, None, f"limit must be an integer between 1 and {MAX_LIST_LIMIT}."
    if limit < 1 or limit > MAX_LIST_LIMIT:
        return None, None, f"limit must be an integer between 1 and {MAX_LIST_LIMIT}."

    return page, limit, None


def validate_create_report_payload(
    payload: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and sanitize a POST /api/reports request body.

    Strictly ignores client-supplied identity, status, and admin fields
    (user_id, role, reported_by, reporter_email, risk_score, status, admin_notes,
    reviewed_by, reviewed_at).
    """
    raw_analysis_id = payload.get("analysis_id")
    analysis_id: str | None = None
    if raw_analysis_id is not None:
        if not isinstance(raw_analysis_id, str):
            return None, "analysis_id must be a string."
        cleaned_id = raw_analysis_id.strip()
        if cleaned_id:
            if parse_object_id(cleaned_id) is None:
                return None, "analysis_id must be a valid identifier."
            analysis_id = cleaned_id

    reason, err = _validate_optional_text(
        payload.get("reason"), "reason", MAX_REPORT_REASON_LENGTH
    )
    if err:
        return None, err
    if not reason:
        return None, "reason is required."

    details, err = _validate_optional_text(
        payload.get("details"), "details", MAX_REPORT_DETAILS_LENGTH
    )
    if err:
        return None, err

    job_title, err = _validate_optional_text(
        payload.get("job_title"), "job_title", MAX_REPORT_TITLE_LENGTH
    )
    if err:
        return None, err
    if analysis_id is None and not job_title:
        return None, "job_title is required when analysis_id is not provided."

    company_name, err = _validate_optional_text(
        payload.get("company_name"), "company_name", MAX_REPORT_COMPANY_LENGTH
    )
    if err:
        return None, err

    job_description, err = _validate_optional_text(
        payload.get("job_description"), "job_description", MAX_REPORT_DESCRIPTION_LENGTH
    )
    if err:
        return None, err

    job_url, err = validate_url(payload.get("job_url"), "job_url", required=False)
    if err:
        return None, err

    return (
        {
            "analysis_id": analysis_id,
            "job_title": job_title,
            "company_name": company_name,
            "job_description": job_description,
            "job_url": job_url,
            "reason": reason,
            "details": details or "",
        },
        None,
    )


def validate_admin_update_report_payload(
    payload: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and sanitize a PATCH /api/admin/reports/<report_id> payload."""
    updates: dict[str, Any] = {}

    if "status" in payload:
        raw_status = payload.get("status")
        if not isinstance(raw_status, str):
            return None, "status must be a valid report status string."
        status = raw_status.strip()
        if status not in VALID_REPORT_STATUSES:
            allowed = ", ".join(VALID_REPORT_STATUSES)
            return None, f"status must be one of: {allowed}."
        updates["status"] = status

    if "admin_notes" in payload:
        raw_notes = payload.get("admin_notes")
        if raw_notes is None:
            updates["admin_notes"] = ""
        elif not isinstance(raw_notes, str):
            return None, "admin_notes must be a string."
        else:
            cleaned_notes = raw_notes.strip()
            if len(cleaned_notes) > MAX_ADMIN_NOTES_LENGTH:
                return (
                    None,
                    f"admin_notes must be at most {MAX_ADMIN_NOTES_LENGTH} characters long.",
                )
            updates["admin_notes"] = cleaned_notes

    if not updates:
        return None, "Provide at least one field to update: status or admin_notes."

    return updates, None


def parse_report_list_params(
    args: dict[str, str],
    default_limit: int = DEFAULT_REPORT_LIMIT,
    allow_search: bool = False,
) -> tuple[dict[str, Any] | None, str | None]:
    """Parse and validate query parameters for user/admin report listings."""
    page, limit, err = _parse_pagination(args, default_limit)
    if err or page is None or limit is None:
        return None, err

    raw_status = (args.get("status") or "").strip()
    status: str | None = None
    if raw_status and raw_status.lower() != "all":
        if raw_status not in VALID_REPORT_STATUSES:
            allowed = ", ".join(VALID_REPORT_STATUSES)
            return None, f"status must be one of: {allowed}."
        status = raw_status

    params: dict[str, Any] = {
        "page": page,
        "limit": limit,
        "status": status,
    }

    if allow_search:
        q = (args.get("q") or "").strip()
        if len(q) > MAX_SEARCH_QUERY_LENGTH:
            return None, f"q must be at most {MAX_SEARCH_QUERY_LENGTH} characters long."
        params["q"] = q

    return params, None


def parse_notification_list_params(
    args: dict[str, str],
) -> tuple[dict[str, Any] | None, str | None]:
    """Parse and validate query parameters for GET /api/notifications."""
    page, limit, err = _parse_pagination(args, DEFAULT_NOTIFICATION_LIMIT)
    if err or page is None or limit is None:
        return None, err

    notif_filter = (args.get("filter") or "all").strip().lower()
    if notif_filter not in ALLOWED_NOTIFICATION_FILTERS:
        return None, "filter must be one of: all, unread."

    return (
        {
            "page": page,
            "limit": limit,
            "filter": notif_filter,
        },
        None,
    )
