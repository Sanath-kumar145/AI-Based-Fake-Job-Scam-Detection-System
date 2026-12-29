"""Job analysis persistence and retrieval service (strictly user-scoped)."""

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from flask import current_app
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from app.extensions import get_db
from app.models.analysis_model import (
    ANALYSES_COLLECTION,
    ANALYSIS_ENGINE_HYBRID,
    ANALYSIS_ENGINE_RULES,
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_HIGH_RISK,
    CLASSIFICATION_SUSPICIOUS,
    SOURCE_TYPE_TEXT,
    build_analysis_document,
    serialize_analysis,
)
from app.services.auth_service import ServiceResult
from app.services.ml_service import predict_job_scam
from app.services.rules_engine import analyze_job_posting
from app.utils.analysis_validators import (
    parse_analysis_list_params,
    validate_analysis_payload,
)


def _require_db():
    db = get_db()
    if db is None:
        return None, ServiceResult(
            ok=False,
            error="Service Unavailable",
            message="Database connection is unavailable.",
            status_code=503,
        )
    return db, None


def _to_utc(dt: Any) -> datetime:
    if isinstance(dt, datetime):
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return datetime.min.replace(tzinfo=timezone.utc)


def _matches_search(doc: dict[str, Any], needle: str) -> bool:
    if not needle:
        return True
    haystack = " ".join(
        str(doc.get(field) or "")
        for field in ("job_title", "company_name", "contact_email", "job_url")
    ).lower()
    return needle in haystack or needle in str(doc.get("_id", "")).lower()


def _matches_risk(score: int, risk_filter: str) -> bool:
    if risk_filter == "all":
        return True
    if risk_filter == "genuine":
        return score < 40
    if risk_filter == "suspicious":
        return 40 <= score < 70
    if risk_filter == "high":
        return score >= 70
    return True


# Experimental hybrid weighting constants (NOT scientifically validated).
# Text detectors (ML + keyword rules) share ONE text budget to avoid double-counting.
_HYBRID_WEIGHTS = {
    "text": 0.45,
    "url": 0.25,
    "email": 0.15,
    "salary": 0.07,
    "contact": 0.08,
}
_DEFAULT_FLOOR_THRESHOLD = 0.69
_FLOOR_BASE_SCORE = 40
_FLOOR_SLOPE = 0.60
_CORROBORATION_RULES_THRESHOLD = 40
_CRITICAL_PAYMENT_CATEGORIES = frozenset(
    {"Payment Demand", "Untraceable Payment", "Check Fraud Pattern"}
)
_OFF_PLATFORM_CHANNEL_RISK_THRESHOLD = 80
_FREE_OR_MISMATCH_EMAIL_THRESHOLD = 65


def _classify_score(score: int) -> str:
    if score >= 70:
        return CLASSIFICATION_HIGH_RISK
    if score >= 40:
        return CLASSIFICATION_SUSPICIOUS
    return CLASSIFICATION_GENUINE


def _extract_factor_score(breakdown: list[dict[str, Any]], factor_name: str) -> int:
    for item in breakdown:
        if item.get("factor") == factor_name:
            return int(item.get("score", 0))
    return 0


def _combine_hybrid_result(
    rules_result: dict[str, Any],
    ml_prob: float,
    ml_score: int,
    model_version: str | None,
    advisory_threshold: float,
    top_terms: list[str],
    floor_threshold: float = _DEFAULT_FLOOR_THRESHOLD,
) -> dict[str, Any]:
    """Combine rules_engine output and serving-aligned ML score without double-counting.

    - Uses a max-anchored shared text budget (`max(ml_score, keyword_score)`) so
      overlapping text detectors are not double-counted and zero keyword hits do
      not attenuate a strong ML signal.
    - Uses `advisory_threshold` (0.50) strictly for advisory warnings without
      forcing Suspicious classification.
    - Uses `floor_threshold` (validation F1-optimal 0.69) for a soft Suspicious
      floor while capping ML-only escalation below High Risk (< 70) when
      independent rule-based risk is below 40.
    """
    breakdown = list(rules_result.get("feature_breakdown", []))
    keyword_score = _extract_factor_score(breakdown, "Rule-Based Scam Keywords")
    url_score = _extract_factor_score(breakdown, "URL & Domain Metadata")
    email_score = _extract_factor_score(breakdown, "Email Credibility")
    salary_score = _extract_factor_score(breakdown, "Salary Anomaly Rules")
    contact_score = _extract_factor_score(breakdown, "Contact Channel Risk")

    flagged_keywords = rules_result.get("flagged_keywords", [])
    has_payment_flag = any(
        kw.get("category") in _CRITICAL_PAYMENT_CATEGORIES for kw in flagged_keywords
    )

    # Single max-anchored text budget avoids double-counting and false attenuation.
    text_risk = max(ml_score, keyword_score)

    payment_bonus = (
        12
        if has_payment_flag
        and (
            email_score >= _FREE_OR_MISMATCH_EMAIL_THRESHOLD
            or contact_score >= _OFF_PLATFORM_CHANNEL_RISK_THRESHOLD
        )
        else 0
    )

    raw_score = (
        text_risk * _HYBRID_WEIGHTS["text"]
        + url_score * _HYBRID_WEIGHTS["url"]
        + email_score * _HYBRID_WEIGHTS["email"]
        + salary_score * _HYBRID_WEIGHTS["salary"]
        + contact_score * _HYBRID_WEIGHTS["contact"]
        + payment_bonus
    )

    rules_score = int(rules_result.get("risk_score", 0))
    if ml_prob >= floor_threshold:
        floor_thr_score = round(floor_threshold * 100)
        # Linear map ML [69..100] -> floor [40..58.6]
        ml_floor = _FLOOR_BASE_SCORE + (ml_score - floor_thr_score) * _FLOOR_SLOPE
        raw_score = max(raw_score, ml_floor)
        # Corroboration guard: ML alone cannot escalate low-rule postings to High Risk.
        if rules_score < _CORROBORATION_RULES_THRESHOLD:
            raw_score = min(raw_score, 69)

    risk_score = max(0, min(100, round(raw_score)))
    classification = _classify_score(risk_score)

    warnings = list(rules_result.get("warnings", []))
    if ml_prob >= advisory_threshold:
        adv_thr_score = round(advisory_threshold * 100)
        floor_thr_score = round(floor_threshold * 100)
        terms_text = (
            f" Contributing text cues: {', '.join(top_terms)}."
            if top_terms
            else ""
        )
        if classification == CLASSIFICATION_GENUINE:
            detail_msg = (
                f"The serving-aligned TF-IDF + Logistic Regression model score is "
                f"{ml_score}/100 (advisory threshold: {adv_thr_score}/100; "
                f"F1-optimal classification floor: {floor_thr_score}/100). "
                "This is a statistical model warning only, not a verified real-world "
                f"fraud probability. The overall hybrid classification remains "
                f"{classification} ({risk_score}/100) because independent rule-based "
                f"signals did not corroborate a higher risk.{terms_text}"
            )
            warning_severity = "medium"
        else:
            detail_msg = (
                f"The serving-aligned TF-IDF + Logistic Regression model score is "
                f"{ml_score}/100 (advisory threshold: {adv_thr_score}/100; "
                f"F1-optimal classification floor: {floor_thr_score}/100). "
                "This is an automated text-pattern model score, not a verified "
                f"real-world fraud probability. Final hybrid classification: "
                f"{classification} ({risk_score}/100).{terms_text}"
            )
            warning_severity = (
                "high" if classification == CLASSIFICATION_HIGH_RISK else "medium"
            )
        warnings.append(
            {
                "title": "ML Model Score Advisory",
                "detail": detail_msg,
                "severity": warning_severity,
            }
        )

    updated_breakdown = breakdown + [
        {"factor": "ML Model Score (TF-IDF + LR)", "score": ml_score}
    ]

    summary = (
        f"Hybrid analysis (experimental rules + ML model score {ml_score}/100) "
        f"scored {risk_score}/100 ({classification}). "
        "The ML output is a statistical model score, not a verified real-world fraud probability."
    )

    return {
        **rules_result,
        "risk_score": risk_score,
        "classification": classification,
        "summary": summary,
        "warnings": warnings,
        "feature_breakdown": updated_breakdown,
        "confidence": None,
        "ml_probability": ml_prob,
        "analysis_engine": ANALYSIS_ENGINE_HYBRID,
        "model_version": model_version,
    }


def create_analysis(user_id: str, payload: dict[str, Any]) -> ServiceResult:
    """Validate input, run rules + optional serving-aligned ML scoring, and persist."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    validated, err = validate_analysis_payload(payload)
    if err or validated is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid analysis request.",
            status_code=400,
        )

    rules_result = analyze_job_posting(validated)
    final_result: dict[str, Any] = {
        **rules_result,
        "confidence": None,
        "ml_probability": None,
        "analysis_engine": ANALYSIS_ENGINE_RULES,
        "model_version": None,
    }

    # Only run serving-aligned ML model on text submissions; URL mode stays rules-only.
    if validated["source_type"] == SOURCE_TYPE_TEXT:
        ml_pred = predict_job_scam(
            job_title=validated["job_title"],
            salary_range=validated["salary_range"],
            job_description=validated["job_description"],
        )
        if ml_pred.ok and ml_pred.ml_probability is not None and ml_pred.ml_score is not None:
            final_result = _combine_hybrid_result(
                rules_result=rules_result,
                ml_prob=ml_pred.ml_probability,
                ml_score=ml_pred.ml_score,
                model_version=ml_pred.model_version,
                advisory_threshold=ml_pred.threshold or 0.50,
                top_terms=ml_pred.top_terms,
                floor_threshold=(
                    ml_pred.validation_f1_threshold
                    if ml_pred.validation_f1_threshold is not None
                    else _DEFAULT_FLOOR_THRESHOLD
                ),
            )

    doc = build_analysis_document(
        user_id=user_id,
        validated_input=validated,
        analysis_result=final_result,
    )

    try:
        insert_result = db[ANALYSES_COLLECTION].insert_one(doc)
        doc["_id"] = insert_result.inserted_id
    except PyMongoError as exc:
        current_app.logger.error("Failed to save job analysis (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to save job analysis at this time.",
            status_code=500,
        )

    return ServiceResult(
        ok=True,
        message="Job analysis completed successfully.",
        status_code=201,
        data={"analysis": serialize_analysis(doc)},
    )


def list_analyses(user_id: str, args: dict[str, str]) -> ServiceResult:
    """Return paginated, filtered job analyses and summary for the current user."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    params, err = parse_analysis_list_params(args)
    if err or params is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid query parameters.",
            status_code=400,
        )

    risk_filter = params["risk"]
    days = params["days"]
    search_query = params["q"]
    limit = params["limit"]
    page = params["page"]
    skip = (page - 1) * limit

    filter_query: dict[str, Any] = {"user_id": user_id}
    if risk_filter == "genuine":
        filter_query["risk_score"] = {"$lt": 40}
    elif risk_filter == "suspicious":
        filter_query["risk_score"] = {"$gte": 40, "$lt": 70}
    elif risk_filter == "high":
        filter_query["risk_score"] = {"$gte": 70}

    if days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        filter_query["analyzed_at"] = {"$gte": cutoff}

    if search_query:
        escaped = re.escape(search_query)
        pattern = {"$regex": escaped, "$options": "i"}
        or_clauses: list[dict[str, Any]] = [
            {"job_title": pattern},
            {"company_name": pattern},
            {"contact_email": pattern},
            {"job_url": pattern},
        ]
        if ObjectId.is_valid(search_query):
            or_clauses.append({"_id": ObjectId(search_query)})
        filter_query["$or"] = or_clauses

    summary_pipeline = [
        {"$match": {"user_id": user_id}},
        {
            "$group": {
                "_id": None,
                "total": {"$sum": 1},
                "genuine": {
                    "$sum": {"$cond": [{"$lt": ["$risk_score", 40]}, 1, 0]}
                },
                "suspicious": {
                    "$sum": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$gte": ["$risk_score", 40]},
                                    {"$lt": ["$risk_score", 70]},
                                ]
                            },
                            1,
                            0,
                        ]
                    }
                },
                "high_risk": {
                    "$sum": {"$cond": [{"$gte": ["$risk_score", 70]}, 1, 0]}
                },
                "avg_risk_score": {"$avg": "$risk_score"},
            }
        },
    ]

    collection = db[ANALYSES_COLLECTION]
    try:
        total_filtered = int(collection.count_documents(filter_query))
        page_docs = list(
            collection.find(filter_query)
            .sort([("analyzed_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(limit)
        )
        summary_rows = list(collection.aggregate(summary_pipeline))
    except PyMongoError as exc:
        current_app.logger.error("Failed to list job analyses (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to retrieve job analyses at this time.",
            status_code=500,
        )

    if summary_rows:
        row = summary_rows[0]
        total_all = int(row.get("total", 0))
        genuine_count = int(row.get("genuine", 0))
        suspicious_count = int(row.get("suspicious", 0))
        high_risk_count = int(row.get("high_risk", 0))
        raw_avg = row.get("avg_risk_score")
        avg_score = round(float(raw_avg)) if (total_all and raw_avg is not None) else 0
    else:
        total_all = 0
        genuine_count = 0
        suspicious_count = 0
        high_risk_count = 0
        avg_score = 0

    total_pages = max(1, math.ceil(total_filtered / limit)) if total_filtered else 1

    return ServiceResult(
        ok=True,
        message="Analyses retrieved successfully.",
        status_code=200,
        data={
            "items": [serialize_analysis(d) for d in page_docs],
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total_filtered,
                "total_pages": total_pages,
            },
            "summary": {
                "total": total_all,
                "genuine": genuine_count,
                "suspicious": suspicious_count,
                "high_risk": high_risk_count,
                "avg_risk_score": avg_score,
            },
        },
    )


def get_analysis(user_id: str, analysis_id: str) -> ServiceResult:
    """Return a single analysis strictly owned by user_id, else 404."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    if not ObjectId.is_valid(analysis_id):
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Job analysis not found.",
            status_code=404,
        )

    try:
        doc = db[ANALYSES_COLLECTION].find_one(
            {"_id": ObjectId(analysis_id), "user_id": user_id}
        )
    except PyMongoError as exc:
        current_app.logger.error("Failed to fetch job analysis (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to retrieve job analysis at this time.",
            status_code=500,
        )

    if doc is None:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Job analysis not found.",
            status_code=404,
        )

    return ServiceResult(
        ok=True,
        message="Job analysis retrieved successfully.",
        status_code=200,
        data={"analysis": serialize_analysis(doc)},
    )


def delete_analysis(user_id: str, analysis_id: str) -> ServiceResult:
    """Delete a single analysis strictly owned by user_id, else 404."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    if not ObjectId.is_valid(analysis_id):
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Job analysis not found.",
            status_code=404,
        )

    try:
        result = db[ANALYSES_COLLECTION].delete_one(
            {"_id": ObjectId(analysis_id), "user_id": user_id}
        )
    except PyMongoError as exc:
        current_app.logger.error("Failed to delete job analysis (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to delete job analysis at this time.",
            status_code=500,
        )

    if result.deleted_count == 0:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Job analysis not found.",
            status_code=404,
        )

    return ServiceResult(
        ok=True,
        message="Job analysis deleted successfully.",
        status_code=200,
    )
