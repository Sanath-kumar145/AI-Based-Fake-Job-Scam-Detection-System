"""Scam report persistence, user tracking, and admin review service."""

import math
import re
from datetime import datetime, timezone
from typing import Any

from flask import current_app
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import get_db
from app.models.analysis_model import ANALYSES_COLLECTION
from app.models.notification_model import (
    NOTIFICATION_TYPE_DANGER,
    NOTIFICATION_TYPE_INFO,
    NOTIFICATION_TYPE_SUCCESS,
    NOTIFICATION_TYPE_WARNING,
)
from app.models.user_model import ROLE_ADMIN, USERS_COLLECTION
from app.models.report_model import (
    REPORT_STATUS_CONFIRMED_SCAM,
    REPORT_STATUS_DISMISSED,
    REPORT_STATUS_PENDING,
    REPORT_STATUS_REVIEWED,
    REPORTS_COLLECTION,
    build_report_document,
    serialize_report,
    utc_now,
)
from app.services.auth_service import ServiceResult
from app.services.notification_service import create_notification
from app.utils.report_validators import (
    DEFAULT_ADMIN_REPORT_LIMIT,
    DEFAULT_REPORT_LIMIT,
    parse_object_id,
    parse_report_list_params,
    validate_admin_update_report_payload,
    validate_create_report_payload,
)

_STATUS_NOTIFICATION_META: dict[str, tuple[str, str, str]] = {
    REPORT_STATUS_CONFIRMED_SCAM: (
        NOTIFICATION_TYPE_DANGER,
        "Report Confirmed as Scam",
        'Your report for "{title}" ({company}) has been confirmed as a scam by our review team.',
    ),
    REPORT_STATUS_REVIEWED: (
        NOTIFICATION_TYPE_INFO,
        "Report Reviewed",
        'Your report for "{title}" ({company}) has been reviewed by an administrator.',
    ),
    REPORT_STATUS_DISMISSED: (
        NOTIFICATION_TYPE_SUCCESS,
        "Report Dismissed",
        'Your report for "{title}" ({company}) was reviewed and dismissed.',
    ),
    REPORT_STATUS_PENDING: (
        NOTIFICATION_TYPE_INFO,
        "Report Status Updated",
        'Your report for "{title}" ({company}) has been moved back to Pending review.',
    ),
}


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


def _notify_admins_new_report(db: Any, submitter_id: str) -> None:
    """Create and emit a warning notification for each active admin account."""
    try:
        admin_docs = list(
            db[USERS_COLLECTION].find(
                {"role": ROLE_ADMIN, "is_active": True},
                {"_id": 1},
            )
        )
    except Exception as exc:
        current_app.logger.warning(
            "Could not look up active admins for report notification (%s).",
            type(exc).__name__,
        )
        return

    seen_admin_ids: set[str] = set()
    for admin_doc in admin_docs:
        raw_id = admin_doc.get("_id")
        if raw_id is None:
            continue
        admin_id = str(raw_id)
        if admin_id == submitter_id or admin_id in seen_admin_ids:
            continue
        seen_admin_ids.add(admin_id)
        create_notification(
            user_id=admin_id,
            notification_type=NOTIFICATION_TYPE_WARNING,
            title="New Suspicious Job Report",
            message=(
                "A new suspicious job report has been submitted "
                "and is waiting for review."
            ),
            link="/admin",
        )


def create_report(user_doc: dict[str, Any], payload: dict[str, Any]) -> ServiceResult:
    """Validate and submit a scam report for the authenticated user."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    validated, err = validate_create_report_payload(payload)
    if err or validated is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid report payload.",
            status_code=400,
        )

    user_id = str(user_doc["_id"])
    reported_by = (user_doc.get("full_name") or "").strip() or "JobShield User"
    reporter_email = (user_doc.get("email") or "").strip()

    analysis_id = validated.get("analysis_id")
    analysis_oid = None
    snapshot: dict[str, Any] | None = None

    if analysis_id is not None:
        analysis_oid = parse_object_id(analysis_id)
        if analysis_oid is None:
            return ServiceResult(
                ok=False,
                error="Bad Request",
                message="analysis_id must be a valid identifier.",
                status_code=400,
            )

        try:
            analysis_doc = db[ANALYSES_COLLECTION].find_one(
                {"_id": analysis_oid, "user_id": user_id}
            )
        except PyMongoError as exc:
            current_app.logger.error(
                "Failed to verify referenced analysis (%s).", type(exc).__name__
            )
            return ServiceResult(
                ok=False,
                error="Internal Server Error",
                message="Unable to submit report at this time.",
                status_code=500,
            )

        if analysis_doc is None:
            return ServiceResult(
                ok=False,
                error="Not Found",
                message="Referenced analysis was not found.",
                status_code=404,
            )

        try:
            existing_report = db[REPORTS_COLLECTION].find_one(
                {"user_id": user_id, "analysis_id": analysis_id}
            )
        except PyMongoError as exc:
            current_app.logger.error(
                "Failed to check duplicate report (%s).", type(exc).__name__
            )
            return ServiceResult(
                ok=False,
                error="Internal Server Error",
                message="Unable to submit report at this time.",
                status_code=500,
            )

        if existing_report is not None:
            return ServiceResult(
                ok=False,
                error="Conflict",
                message="You have already reported this analysis.",
                status_code=409,
            )

        snapshot = {
            "job_title": analysis_doc.get("job_title"),
            "company_name": analysis_doc.get("company_name"),
            "job_description": analysis_doc.get("job_description") or None,
            "job_url": analysis_doc.get("job_url"),
            "risk_score": analysis_doc.get("risk_score"),
        }

    doc = build_report_document(
        user_id=user_id,
        reported_by=reported_by,
        reporter_email=reporter_email,
        validated_input=validated,
        snapshot=snapshot,
    )

    try:
        insert_result = db[REPORTS_COLLECTION].insert_one(doc)
        doc["_id"] = insert_result.inserted_id
    except DuplicateKeyError:
        return ServiceResult(
            ok=False,
            error="Conflict",
            message="You have already reported this analysis.",
            status_code=409,
        )
    except PyMongoError as exc:
        current_app.logger.error("Failed to save report (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to submit report at this time.",
            status_code=500,
        )

    if analysis_oid is not None:
        try:
            db[ANALYSES_COLLECTION].update_one(
                {"_id": analysis_oid, "user_id": user_id},
                {"$set": {"reported": True, "updated_at": utc_now()}},
            )
        except PyMongoError as exc:
            current_app.logger.warning(
                "Could not flag analysis as reported (%s).", type(exc).__name__
            )

    create_notification(
        user_id=user_id,
        notification_type=NOTIFICATION_TYPE_INFO,
        title="Report Submitted Successfully",
        message=(
            f'Your report for "{doc["job_title"]}" ({doc["company_name"]}) '
            "is queued for admin review."
        ),
        link=f"/results/{analysis_id}" if analysis_id else None,
    )
    _notify_admins_new_report(db, user_id)

    return ServiceResult(
        ok=True,
        message="Report submitted successfully.",
        data={"report": serialize_report(doc, include_admin_fields=False)},
        status_code=201,
    )


def list_user_reports(user_id: str, args: dict[str, str]) -> ServiceResult:
    """List paginated scam reports submitted by the authenticated user."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    params, err = parse_report_list_params(
        args, default_limit=DEFAULT_REPORT_LIMIT, allow_search=False
    )
    if err or params is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid query parameters.",
            status_code=400,
        )

    query: dict[str, Any] = {"user_id": user_id}
    if params["status"] is not None:
        query["status"] = params["status"]

    limit = params["limit"]
    page = params["page"]
    skip = (page - 1) * limit
    collection = db[REPORTS_COLLECTION]

    try:
        total = int(collection.count_documents(query))
        page_docs = list(
            collection.find(query)
            .sort([("submitted_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(limit)
        )
    except PyMongoError as exc:
        current_app.logger.error("Failed to fetch reports (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to load reports at this time.",
            status_code=500,
        )

    total_pages = math.ceil(total / limit) if total > 0 else 0

    return ServiceResult(
        ok=True,
        message="Reports retrieved successfully.",
        data={
            "items": [
                serialize_report(doc, include_admin_fields=False) for doc in page_docs
            ],
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": total_pages,
            },
        },
        status_code=200,
    )


def get_user_report(user_id: str, report_id: str) -> ServiceResult:
    """Retrieve a single scam report owned by the authenticated user."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    oid = parse_object_id(report_id)
    if oid is None:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Report not found.",
            status_code=404,
        )

    try:
        doc = db[REPORTS_COLLECTION].find_one({"_id": oid, "user_id": user_id})
    except PyMongoError as exc:
        current_app.logger.error("Failed to fetch report (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to load report at this time.",
            status_code=500,
        )

    if doc is None:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Report not found.",
            status_code=404,
        )

    return ServiceResult(
        ok=True,
        message="Report retrieved successfully.",
        data={"report": serialize_report(doc, include_admin_fields=False)},
        status_code=200,
    )


def list_admin_reports(args: dict[str, str]) -> ServiceResult:
    """List all users' scam reports for authorized administrators."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    params, err = parse_report_list_params(
        args, default_limit=DEFAULT_ADMIN_REPORT_LIMIT, allow_search=True
    )
    if err or params is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid query parameters.",
            status_code=400,
        )

    query: dict[str, Any] = {}
    if params["status"] is not None:
        query["status"] = params["status"]

    search_query = params.get("q") or ""
    if search_query:
        escaped = re.escape(search_query)
        pattern = {"$regex": escaped, "$options": "i"}
        query["$or"] = [
            {"job_title": pattern},
            {"company_name": pattern},
            {"reason": pattern},
            {"reported_by": pattern},
            {"reporter_email": pattern},
        ]

    limit = params["limit"]
    page = params["page"]
    skip = (page - 1) * limit
    collection = db[REPORTS_COLLECTION]

    try:
        total = int(collection.count_documents(query))
        page_docs = list(
            collection.find(query)
            .sort([("submitted_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(limit)
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to fetch admin reports (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to load reports at this time.",
            status_code=500,
        )

    total_pages = math.ceil(total / limit) if total > 0 else 0

    return ServiceResult(
        ok=True,
        message="Reports retrieved successfully.",
        data={
            "items": [
                serialize_report(doc, include_admin_fields=True) for doc in page_docs
            ],
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": total_pages,
            },
        },
        status_code=200,
    )


def update_admin_report(
    admin_user_id: str, report_id: str, payload: dict[str, Any]
) -> ServiceResult:
    """Update a report's triage status and/or investigation notes (admin only)."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    oid = parse_object_id(report_id)
    if oid is None:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Report not found.",
            status_code=404,
        )

    updates, err = validate_admin_update_report_payload(payload)
    if err or updates is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid report update payload.",
            status_code=400,
        )

    try:
        existing = db[REPORTS_COLLECTION].find_one({"_id": oid})
    except PyMongoError as exc:
        current_app.logger.error("Failed to fetch report (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to update report at this time.",
            status_code=500,
        )

    if existing is None:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Report not found.",
            status_code=404,
        )

    now = utc_now()
    set_fields: dict[str, Any] = {**updates, "updated_at": now}
    new_status = updates.get("status")
    status_changed = (
        new_status is not None and new_status != existing.get("status")
    )

    if status_changed:
        set_fields["reviewed_by"] = admin_user_id
        set_fields["reviewed_at"] = now

    try:
        db[REPORTS_COLLECTION].update_one({"_id": oid}, {"$set": set_fields})
        updated_doc = {**existing, **set_fields}
    except PyMongoError as exc:
        current_app.logger.error("Failed to update report (%s).", type(exc).__name__)
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to update report at this time.",
            status_code=500,
        )

    if status_changed and new_status in _STATUS_NOTIFICATION_META:
        notif_type, title, msg_template = _STATUS_NOTIFICATION_META[new_status]
        analysis_id = existing.get("analysis_id")
        create_notification(
            user_id=str(existing["user_id"]),
            notification_type=notif_type,
            title=title,
            message=msg_template.format(
                title=existing.get("job_title", "Reported Listing"),
                company=existing.get("company_name", "Unknown Company"),
            ),
            link=f"/results/{analysis_id}" if analysis_id else None,
        )

    return ServiceResult(
        ok=True,
        message="Report updated successfully.",
        data={"report": serialize_report(updated_doc, include_admin_fields=True)},
        status_code=200,
    )
