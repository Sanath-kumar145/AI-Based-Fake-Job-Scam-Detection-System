"""Scam report document builders and serialization for MongoDB."""

from datetime import datetime, timezone
from typing import Any

REPORTS_COLLECTION = "reports"

REPORT_STATUS_PENDING = "Pending"
REPORT_STATUS_REVIEWED = "Reviewed"
REPORT_STATUS_CONFIRMED_SCAM = "Confirmed Scam"
REPORT_STATUS_DISMISSED = "Dismissed"

VALID_REPORT_STATUSES = (
    REPORT_STATUS_PENDING,
    REPORT_STATUS_REVIEWED,
    REPORT_STATUS_CONFIRMED_SCAM,
    REPORT_STATUS_DISMISSED,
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


def build_report_document(
    user_id: str,
    reported_by: str,
    reporter_email: str,
    validated_input: dict[str, Any],
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a persisted MongoDB document for a user-submitted scam report.

    Identity fields (`user_id`, `reported_by`, `reporter_email`) must come
    exclusively from the authenticated database user record, never from client
    request payloads.
    """
    now = utc_now()
    snap = snapshot or {}
    return {
        "user_id": user_id,
        "analysis_id": validated_input.get("analysis_id"),
        "job_title": validated_input.get("job_title") or snap.get("job_title") or "Reported Listing",
        "company_name": validated_input.get("company_name") or snap.get("company_name") or "Unknown Company",
        "job_description": (
            validated_input["job_description"]
            if validated_input.get("job_description") is not None
            else snap.get("job_description")
        ),
        "job_url": (
            validated_input["job_url"]
            if validated_input.get("job_url") is not None
            else snap.get("job_url")
        ),
        "risk_score": snap.get("risk_score"),
        "reported_by": reported_by,
        "reporter_email": reporter_email,
        "reason": validated_input["reason"],
        "details": validated_input.get("details") or "",
        "status": REPORT_STATUS_PENDING,
        "admin_notes": "",
        "reviewed_by": None,
        "reviewed_at": None,
        "submitted_at": now,
        "updated_at": now,
    }


def serialize_report(
    doc: dict[str, Any], include_admin_fields: bool = False
) -> dict[str, Any]:
    """Return a clean snake_case API representation of a scam report."""
    risk_score = doc.get("risk_score")
    payload: dict[str, Any] = {
        "id": str(doc["_id"]),
        "analysis_id": doc.get("analysis_id"),
        "job_title": doc.get("job_title", "Reported Listing"),
        "company_name": doc.get("company_name", "Unknown Company"),
        "job_description": doc.get("job_description"),
        "job_url": doc.get("job_url"),
        "risk_score": int(risk_score) if risk_score is not None else None,
        "reason": doc.get("reason", ""),
        "details": doc.get("details", ""),
        "status": doc.get("status", REPORT_STATUS_PENDING),
        "admin_notes": doc.get("admin_notes", ""),
        "submitted_at": _format_datetime(doc.get("submitted_at")),
        "updated_at": _format_datetime(doc.get("updated_at")),
    }
    if include_admin_fields:
        payload["reported_by"] = doc.get("reported_by", "")
        payload["reporter_email"] = doc.get("reporter_email", "")
        payload["reviewed_by"] = doc.get("reviewed_by")
        payload["reviewed_at"] = _format_datetime(doc.get("reviewed_at"))
    return payload
