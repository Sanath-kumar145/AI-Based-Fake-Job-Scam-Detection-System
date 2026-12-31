"""Admin analytics, user management, and model evaluation service."""

import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from bson import ObjectId
from flask import current_app
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from app.extensions import get_db
from app.models.analysis_model import ANALYSES_COLLECTION
from app.models.report_model import (
    REPORT_STATUS_CONFIRMED_SCAM,
    REPORT_STATUS_DISMISSED,
    REPORT_STATUS_PENDING,
    REPORT_STATUS_REVIEWED,
    REPORTS_COLLECTION,
)
from app.models.user_model import ROLE_USER, USERS_COLLECTION, utc_now
from app.services.auth_service import ServiceResult
from app.services.session_service import revoke_all_user_sessions

DEFAULT_OVERVIEW_DAYS = 14
MAX_OVERVIEW_DAYS = 90
DEFAULT_ADMIN_USERS_LIMIT = 20
MAX_ADMIN_USERS_LIMIT = 100
MAX_SEARCH_QUERY_LENGTH = 120
TOP_KEYWORDS_LIMIT = 10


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


def _format_datetime(value: Any) -> str | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return None


def _serialize_admin_user(user_doc: dict[str, Any], scans_count: int) -> dict[str, Any]:
    """Return strictly allow-listed user fields for admin management tables.

    Never exposes password_hash, token_version, password_changed_at, google_sub,
    or firebase_uid.
    """
    return {
        "id": str(user_doc["_id"]),
        "full_name": user_doc.get("full_name", ""),
        "email": user_doc.get("email", ""),
        "role": user_doc.get("role", ROLE_USER),
        "is_active": bool(user_doc.get("is_active", True)),
        "created_at": _format_datetime(user_doc.get("created_at")),
        "scans_count": int(scans_count),
    }


def _parse_overview_days(args: dict[str, str]) -> tuple[int | None, str | None]:
    raw_days = (args.get("days") or str(DEFAULT_OVERVIEW_DAYS)).strip()
    try:
        days = int(raw_days)
    except ValueError:
        return None, f"days must be an integer between 1 and {MAX_OVERVIEW_DAYS}."
    if days < 1 or days > MAX_OVERVIEW_DAYS:
        return None, f"days must be an integer between 1 and {MAX_OVERVIEW_DAYS}."
    return days, None


def _parse_users_list_params(
    args: dict[str, str],
) -> tuple[dict[str, Any] | None, str | None]:
    raw_page = args.get("page", "1")
    try:
        page = int(raw_page)
    except ValueError:
        return None, "page must be a positive integer."
    if page < 1:
        return None, "page must be a positive integer."

    raw_limit = args.get("limit", str(DEFAULT_ADMIN_USERS_LIMIT))
    try:
        limit = int(raw_limit)
    except ValueError:
        return None, f"limit must be an integer between 1 and {MAX_ADMIN_USERS_LIMIT}."
    if limit < 1 or limit > MAX_ADMIN_USERS_LIMIT:
        return None, f"limit must be an integer between 1 and {MAX_ADMIN_USERS_LIMIT}."

    q = (args.get("q") or "").strip()
    if len(q) > MAX_SEARCH_QUERY_LENGTH:
        return None, f"q must be at most {MAX_SEARCH_QUERY_LENGTH} characters long."

    return {"page": page, "limit": limit, "q": q}, None


def get_admin_analytics_overview(args: dict[str, str]) -> ServiceResult:
    """Compute platform-wide aggregate analytics without exposing user PII or descriptions."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    days, err = _parse_overview_days(args)
    if err or days is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid days parameter.",
            status_code=400,
        )

    now = utc_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    recent_start = today_start - timedelta(days=days - 1)
    prev_start = recent_start - timedelta(days=days)

    analyses_col = db[ANALYSES_COLLECTION]
    reports_col = db[REPORTS_COLLECTION]
    users_col = db[USERS_COLLECTION]

    scans_summary_pipeline = [
        {
            "$group": {
                "_id": None,
                "total": {"$sum": 1},
                "genuine": {"$sum": {"$cond": [{"$lt": ["$risk_score", 40]}, 1, 0]}},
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
                "high_risk": {"$sum": {"$cond": [{"$gte": ["$risk_score", 70]}, 1, 0]}},
                "avg_risk_score": {"$avg": "$risk_score"},
            }
        }
    ]

    trend_pipeline = [
        {"$match": {"analyzed_at": {"$gte": recent_start}}},
        {
            "$group": {
                "_id": {
                    "$dateToString": {"format": "%Y-%m-%d", "date": "$analyzed_at"}
                },
                "genuine": {"$sum": {"$cond": [{"$lt": ["$risk_score", 40]}, 1, 0]}},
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
                "high_risk": {"$sum": {"$cond": [{"$gte": ["$risk_score", 70]}, 1, 0]}},
            }
        },
        {"$sort": {"_id": 1}},
    ]

    keywords_pipeline = [
        {"$unwind": "$flagged_keywords"},
        {
            "$group": {
                "_id": {"$toLower": "$flagged_keywords.phrase"},
                "count": {"$sum": 1},
            }
        },
        {"$sort": {"count": -1, "_id": 1}},
        {"$limit": TOP_KEYWORDS_LIMIT},
    ]

    reports_pipeline = [
        {
            "$group": {
                "_id": "$status",
                "count": {"$sum": 1},
            }
        }
    ]

    users_pipeline = [
        {
            "$group": {
                "_id": None,
                "total": {"$sum": 1},
                "active": {
                    "$sum": {
                        "$cond": [{"$eq": ["$is_active", False]}, 0, 1]
                    }
                },
                "inactive": {
                    "$sum": {
                        "$cond": [{"$eq": ["$is_active", False]}, 1, 0]
                    }
                },
            }
        }
    ]

    try:
        scan_rows = list(analyses_col.aggregate(scans_summary_pipeline))
        recent_total = int(
            analyses_col.count_documents({"analyzed_at": {"$gte": recent_start}})
        )
        previous_total = int(
            analyses_col.count_documents(
                {"analyzed_at": {"$gte": prev_start, "$lt": recent_start}}
            )
        )
        trend_rows = list(analyses_col.aggregate(trend_pipeline))
        keyword_rows = list(analyses_col.aggregate(keywords_pipeline))
        report_rows = list(reports_col.aggregate(reports_pipeline))
        user_rows = list(users_col.aggregate(users_pipeline))
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to compute admin overview analytics (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to load administrative analytics at this time.",
            status_code=500,
        )

    if scan_rows:
        sr = scan_rows[0]
        total_scans = int(sr.get("total", 0))
        genuine = int(sr.get("genuine", 0))
        suspicious = int(sr.get("suspicious", 0))
        high_risk = int(sr.get("high_risk", 0))
        raw_avg = sr.get("avg_risk_score")
        avg_risk_score = (
            round(float(raw_avg)) if (total_scans and raw_avg is not None) else 0
        )
    else:
        total_scans = genuine = suspicious = high_risk = avg_risk_score = 0

    if previous_total > 0:
        change_pct: float | None = round(
            ((recent_total - previous_total) / previous_total) * 100.0, 1
        )
    elif recent_total == 0:
        change_pct = 0.0
    else:
        # Undefined percentage increase from a zero baseline.
        change_pct = None

    trend_by_date: dict[str, dict[str, int]] = {}
    for row in trend_rows:
        key = row.get("_id")
        if isinstance(key, str):
            trend_by_date[key] = {
                "genuine": int(row.get("genuine", 0)),
                "suspicious": int(row.get("suspicious", 0)),
                "high_risk": int(row.get("high_risk", 0)),
            }

    trend: list[dict[str, Any]] = []
    for offset in range(days):
        day_str = (recent_start + timedelta(days=offset)).strftime("%Y-%m-%d")
        bucket = trend_by_date.get(
            day_str, {"genuine": 0, "suspicious": 0, "high_risk": 0}
        )
        trend.append(
            {
                "date": day_str,
                "genuine": bucket["genuine"],
                "suspicious": bucket["suspicious"],
                "high_risk": bucket["high_risk"],
            }
        )

    top_keywords = [
        {"keyword": str(row["_id"]), "count": int(row.get("count", 0))}
        for row in keyword_rows
        if row.get("_id")
    ]

    status_counts = {
        REPORT_STATUS_PENDING: 0,
        REPORT_STATUS_REVIEWED: 0,
        REPORT_STATUS_CONFIRMED_SCAM: 0,
        REPORT_STATUS_DISMISSED: 0,
    }
    total_reports = 0
    for row in report_rows:
        status_name = row.get("_id")
        cnt = int(row.get("count", 0))
        total_reports += cnt
        if status_name in status_counts:
            status_counts[status_name] += cnt

    if user_rows:
        ur = user_rows[0]
        total_users = int(ur.get("total", 0))
        active_users = int(ur.get("active", 0))
        inactive_users = int(ur.get("inactive", 0))
    else:
        total_users = active_users = inactive_users = 0

    return ServiceResult(
        ok=True,
        message="Administrative analytics retrieved successfully.",
        status_code=200,
        data={
            "days": days,
            "scans": {
                "total": total_scans,
                "genuine": genuine,
                "suspicious": suspicious,
                "high_risk": high_risk,
                "avg_risk_score": avg_risk_score,
                "recent_window_total": recent_total,
                "previous_window_total": previous_total,
                "change_pct": change_pct,
            },
            "reports": {
                "total": total_reports,
                "pending": status_counts[REPORT_STATUS_PENDING],
                "reviewed": status_counts[REPORT_STATUS_REVIEWED],
                "confirmed_scam": status_counts[REPORT_STATUS_CONFIRMED_SCAM],
                "dismissed": status_counts[REPORT_STATUS_DISMISSED],
            },
            "users": {
                "total": total_users,
                "active": active_users,
                "inactive": inactive_users,
            },
            "trend": trend,
            "top_keywords": top_keywords,
        },
    )


def list_admin_users(args: dict[str, str]) -> ServiceResult:
    """List paginated, sanitized user accounts with per-user scan counts."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    params, err = _parse_users_list_params(args)
    if err or params is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid query parameters.",
            status_code=400,
        )

    query: dict[str, Any] = {}
    search_query = params["q"]
    if search_query:
        escaped = re.escape(search_query)
        pattern = {"$regex": escaped, "$options": "i"}
        query["$or"] = [
            {"full_name": pattern},
            {"email": pattern},
            {"role": pattern},
        ]

    page = params["page"]
    limit = params["limit"]
    skip = (page - 1) * limit
    users_col = db[USERS_COLLECTION]

    try:
        total = int(users_col.count_documents(query))
        page_docs = list(
            users_col.find(query)
            .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(limit)
        )
        page_user_ids = [str(doc["_id"]) for doc in page_docs]
        counts_by_user: dict[str, int] = {}
        if page_user_ids:
            count_rows = list(
                db[ANALYSES_COLLECTION].aggregate(
                    [
                        {"$match": {"user_id": {"$in": page_user_ids}}},
                        {"$group": {"_id": "$user_id", "count": {"$sum": 1}}},
                    ]
                )
            )
            counts_by_user = {
                str(row["_id"]): int(row.get("count", 0)) for row in count_rows
            }
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to list admin users (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to load user accounts at this time.",
            status_code=500,
        )

    total_pages = math.ceil(total / limit) if total > 0 else 0
    items = [
        _serialize_admin_user(doc, counts_by_user.get(str(doc["_id"]), 0))
        for doc in page_docs
    ]

    return ServiceResult(
        ok=True,
        message="Users retrieved successfully.",
        status_code=200,
        data={
            "items": items,
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": total_pages,
            },
        },
    )


def update_admin_user_status(
    admin_user_id: str, target_user_id: str, payload: dict[str, Any]
) -> ServiceResult:
    """Activate or suspend a user account while preventing admin self-suspension."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    if not ObjectId.is_valid(target_user_id):
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="User not found.",
            status_code=404,
        )

    if "is_active" not in payload or not isinstance(payload.get("is_active"), bool):
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message="is_active must be a boolean (true or false).",
            status_code=400,
        )

    new_status: bool = payload["is_active"]
    if target_user_id == admin_user_id and not new_status:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message="Administrators cannot deactivate their own account.",
            status_code=400,
        )

    oid = ObjectId(target_user_id)
    now = utc_now()
    update_doc: dict[str, Any] = {
        "$set": {
            "is_active": new_status,
            "updated_at": now,
        }
    }
    # Bump token_version on deactivation so existing sessions fail immediately.
    if not new_status:
        update_doc["$inc"] = {"token_version": 1}

    try:
        existing = db[USERS_COLLECTION].find_one({"_id": oid})
        if existing is None:
            return ServiceResult(
                ok=False,
                error="Not Found",
                message="User not found.",
                status_code=404,
            )

        db[USERS_COLLECTION].update_one({"_id": oid}, update_doc)
        if not new_status:
            revoke_all_user_sessions(db, str(oid), reason="account_suspended")
        existing["is_active"] = new_status
        existing["updated_at"] = now
        scans_count = int(
            db[ANALYSES_COLLECTION].count_documents({"user_id": str(oid)})
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to update user status (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to update user status at this time.",
            status_code=500,
        )

    return ServiceResult(
        ok=True,
        message=(
            "User account activated successfully."
            if new_status
            else "User account suspended successfully."
        ),
        status_code=200,
        data={"user": _serialize_admin_user(existing, scans_count)},
    )


def get_model_evaluation_metadata() -> ServiceResult:
    """Return actual saved ML model evaluation metadata without fabricating metrics."""
    metadata_path_raw = str(current_app.config.get("ML_METADATA_PATH") or "").strip()
    if not metadata_path_raw:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Model evaluation metadata is not configured.",
            status_code=404,
        )

    metadata_path = Path(metadata_path_raw)
    if not metadata_path.is_file():
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Model evaluation metadata file was not found.",
            status_code=404,
        )

    try:
        raw_data = json.loads(metadata_path.read_text(encoding="utf-8"))
        if not isinstance(raw_data, dict):
            raise ValueError("Metadata JSON must be an object.")
        serving_model = raw_data.get("serving_aligned_model")
        if serving_model is not None and not isinstance(serving_model, dict):
            raise ValueError("serving_aligned_model must be an object.")
        primary_model = raw_data.get("primary_model")
        if primary_model is not None and not isinstance(primary_model, dict):
            raise ValueError("primary_model must be an object.")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        current_app.logger.error(
            "Failed to read ML evaluation metadata (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Service Unavailable",
            message="Model evaluation metadata is currently unavailable or invalid.",
            status_code=503,
        )

    return ServiceResult(
        ok=True,
        message="Model evaluation metadata retrieved successfully.",
        status_code=200,
        data={
            "task_type": "binary",
            "class_labels": ["genuine", "fraudulent"],
            "model_version": raw_data.get("model_version"),
            "generated_at": raw_data.get("generated_at"),
            "dataset": raw_data.get("dataset"),
            "serving_aligned_model": serving_model,
            "primary_model": primary_model,
            "splits": raw_data.get("splits", []),
            "preprocessing": raw_data.get("preprocessing"),
            "tfidf_config": raw_data.get("tfidf_config"),
            "library_versions": raw_data.get("library_versions"),
        },
    )
