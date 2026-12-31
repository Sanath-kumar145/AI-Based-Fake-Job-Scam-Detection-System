"""Job analysis document builders and serialization for MongoDB."""

from datetime import datetime, timezone
from typing import Any

ANALYSES_COLLECTION = "analyses"

SOURCE_TYPE_TEXT = "text"
SOURCE_TYPE_URL = "url"
VALID_SOURCE_TYPES = (SOURCE_TYPE_TEXT, SOURCE_TYPE_URL)

CLASSIFICATION_GENUINE = "Potentially Genuine"
CLASSIFICATION_SUSPICIOUS = "Suspicious"
CLASSIFICATION_HIGH_RISK = "High Risk"

ANALYSIS_ENGINE_RULES = "rules-only"
ANALYSIS_ENGINE_HYBRID = "hybrid"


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


def build_analysis_document(
    user_id: str,
    validated_input: dict[str, Any],
    analysis_result: dict[str, Any],
) -> dict[str, Any]:
    """Build a persisted MongoDB document for a rules-only job analysis."""
    now = utc_now()
    return {
        "user_id": user_id,
        "source_type": validated_input["source_type"],
        "job_title": validated_input["job_title"],
        "company_name": validated_input["company_name"],
        "website": validated_input["website"],
        "contact_email": validated_input["contact_email"],
        "salary_range": validated_input["salary_range"],
        "required_skills": validated_input.get("required_skills"),
        "experience": validated_input.get("experience"),
        "application_link": validated_input["application_link"],
        "job_url": validated_input["job_url"],
        "job_description": validated_input["job_description"],
        "entities": analysis_result["entities"],
        "classification": analysis_result["classification"],
        "risk_score": analysis_result["risk_score"],
        "confidence": None,
        "ml_probability": analysis_result.get("ml_probability"),
        "analysis_engine": analysis_result.get("analysis_engine", ANALYSIS_ENGINE_RULES),
        "model_version": analysis_result.get("model_version"),
        "summary": analysis_result["summary"],
        "flagged_keywords": analysis_result["flagged_keywords"],
        "warnings": analysis_result["warnings"],
        "verification": analysis_result["verification"],
        "feature_breakdown": analysis_result["feature_breakdown"],
        "reported": False,
        "analyzed_at": now,
        "created_at": now,
        "updated_at": now,
    }


def serialize_analysis(doc: dict[str, Any]) -> dict[str, Any]:
    """Return a clean snake_case API representation of a job analysis."""
    return {
        "id": str(doc["_id"]),
        "source_type": doc.get("source_type", SOURCE_TYPE_TEXT),
        "job_title": doc.get("job_title"),
        "company_name": doc.get("company_name"),
        "website": doc.get("website"),
        "contact_email": doc.get("contact_email"),
        "salary_range": doc.get("salary_range"),
        "required_skills": doc.get("required_skills"),
        "experience": doc.get("experience"),
        "application_link": doc.get("application_link"),
        "job_url": doc.get("job_url"),
        "job_description": doc.get("job_description", ""),
        "entities": doc.get("entities", {}),
        "classification": doc.get("classification", CLASSIFICATION_GENUINE),
        "risk_score": int(doc.get("risk_score", 0)),
        "confidence": doc.get("confidence"),
        "ml_probability": doc.get("ml_probability"),
        "analysis_engine": doc.get("analysis_engine", ANALYSIS_ENGINE_RULES),
        "model_version": doc.get("model_version"),
        "summary": doc.get("summary", ""),
        "flagged_keywords": doc.get("flagged_keywords", []),
        "warnings": doc.get("warnings", []),
        "verification": doc.get("verification", []),
        "feature_breakdown": doc.get("feature_breakdown", []),
        "reported": bool(doc.get("reported", False)),
        "analyzed_at": _format_datetime(doc.get("analyzed_at")),
        "created_at": _format_datetime(doc.get("created_at")),
        "updated_at": _format_datetime(doc.get("updated_at")),
    }
