"""Notification persistence and retrieval service (strictly user-scoped)."""

import math
from datetime import datetime, timezone
from typing import Any

from flask import current_app
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from app.extensions import get_db
from app.models.notification_model import (
    NOTIFICATIONS_COLLECTION,
    build_notification_document,
    serialize_notification,
    utc_now,
)
from app.services.auth_service import ServiceResult
from app.sockets import (
    EVENT_NOTIFICATION_DELETED,
    EVENT_NOTIFICATION_NEW,
    EVENT_NOTIFICATION_READ,
    EVENT_NOTIFICATION_READ_ALL,
    emit_notification_event,
)
from app.utils.report_validators import (
    parse_notification_list_params,
    parse_object_id,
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


def _safe_unread_count(db: Any, user_id: str) -> int | None:
    """Return unread count for socket payloads without failing the caller."""
    try:
        return int(
            db[NOTIFICATIONS_COLLECTION].count_documents(
                {"user_id": user_id, "read": False}
            )
        )
    except PyMongoError:
        return None


def create_notification(
    user_id: str,
    notification_type: str,
    title: str,
    message: str,
    link: str | None = None,
) -> dict[str, Any] | None:
    """Persist a notification for a user without interrupting caller flows on failure."""
    db = get_db()
    if db is None:
        return None

    doc = build_notification_document(
        user_id=user_id,
        notification_type=notification_type,
        title=title,
        message=message,
        link=link,
    )
    try:
        result = db[NOTIFICATIONS_COLLECTION].insert_one(doc)
        doc["_id"] = result.inserted_id
        serialized = serialize_notification(doc)
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to create notification (%s).", type(exc).__name__
        )
        return None

    unread_count = _safe_unread_count(db, user_id)
    payload: dict[str, Any] = {"notification": serialized}
    if unread_count is not None:
        payload["unread_count"] = unread_count
    emit_notification_event(user_id, EVENT_NOTIFICATION_NEW, payload)
    return serialized


def list_notifications(user_id: str, args: dict[str, str]) -> ServiceResult:
    """List paginated notifications owned by the authenticated user."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    params, err = parse_notification_list_params(args)
    if err or params is None:
        return ServiceResult(
            ok=False,
            error="Bad Request",
            message=err or "Invalid query parameters.",
            status_code=400,
        )

    query: dict[str, Any] = {"user_id": user_id}
    if params["filter"] == "unread":
        query["read"] = False

    limit = params["limit"]
    page = params["page"]
    skip = (page - 1) * limit
    collection = db[NOTIFICATIONS_COLLECTION]

    try:
        unread_count = int(
            collection.count_documents({"user_id": user_id, "read": False})
        )
        total = (
            unread_count
            if params["filter"] == "unread"
            else int(collection.count_documents(query))
        )
        page_docs = list(
            collection.find(query)
            .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(limit)
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to fetch notifications (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to load notifications at this time.",
            status_code=500,
        )

    total_pages = math.ceil(total / limit) if total > 0 else 0

    return ServiceResult(
        ok=True,
        message="Notifications retrieved successfully.",
        data={
            "items": [serialize_notification(doc) for doc in page_docs],
            "unread_count": unread_count,
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": total_pages,
            },
        },
        status_code=200,
    )


def get_unread_count(user_id: str) -> ServiceResult:
    """Return the authenticated user's unread notification count."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    try:
        unread_count = db[NOTIFICATIONS_COLLECTION].count_documents(
            {"user_id": user_id, "read": False}
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to count unread notifications (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to retrieve unread notification count at this time.",
            status_code=500,
        )

    return ServiceResult(
        ok=True,
        message="Unread notification count retrieved successfully.",
        data={"unread_count": int(unread_count)},
        status_code=200,
    )


def mark_notification_read(user_id: str, notification_id: str) -> ServiceResult:
    """Mark a single notification owned by the user as read (idempotent)."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    oid = parse_object_id(notification_id)
    if oid is None:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Notification not found.",
            status_code=404,
        )

    try:
        doc = db[NOTIFICATIONS_COLLECTION].find_one(
            {"_id": oid, "user_id": user_id}
        )
        if doc is None:
            return ServiceResult(
                ok=False,
                error="Not Found",
                message="Notification not found.",
                status_code=404,
            )

        was_modified = False
        if not doc.get("read", False):
            now = utc_now()
            result = db[NOTIFICATIONS_COLLECTION].update_one(
                {"_id": oid, "user_id": user_id, "read": False},
                {"$set": {"read": True, "read_at": now}},
            )
            if result.modified_count > 0:
                doc["read"] = True
                doc["read_at"] = now
                was_modified = True
            else:
                refreshed = db[NOTIFICATIONS_COLLECTION].find_one(
                    {"_id": oid, "user_id": user_id}
                )
                if refreshed is not None:
                    doc = refreshed
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to mark notification read (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to update notification at this time.",
            status_code=500,
        )

    serialized = serialize_notification(doc)
    if was_modified:
        unread_count = _safe_unread_count(db, user_id)
        payload: dict[str, Any] = {"notification": serialized}
        if unread_count is not None:
            payload["unread_count"] = unread_count
        emit_notification_event(user_id, EVENT_NOTIFICATION_READ, payload)

    return ServiceResult(
        ok=True,
        message="Notification marked as read.",
        data={"notification": serialized},
        status_code=200,
    )


def mark_all_notifications_read(user_id: str) -> ServiceResult:
    """Mark all unread notifications owned by the user as read."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    now = utc_now()
    try:
        result = db[NOTIFICATIONS_COLLECTION].update_many(
            {"user_id": user_id, "read": False},
            {"$set": {"read": True, "read_at": now}},
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to mark all notifications read (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to update notifications at this time.",
            status_code=500,
        )

    modified_count = int(result.modified_count)
    if modified_count > 0:
        emit_notification_event(
            user_id,
            EVENT_NOTIFICATION_READ_ALL,
            {"modified_count": modified_count, "unread_count": 0},
        )

    return ServiceResult(
        ok=True,
        message="All notifications marked as read.",
        data={
            "modified_count": modified_count,
            "unread_count": 0,
        },
        status_code=200,
    )


def delete_notification(user_id: str, notification_id: str) -> ServiceResult:
    """Delete a single notification owned by the authenticated user."""
    db, db_err = _require_db()
    if db_err is not None or db is None:
        return db_err  # type: ignore[return-value]

    oid = parse_object_id(notification_id)
    if oid is None:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Notification not found.",
            status_code=404,
        )

    try:
        result = db[NOTIFICATIONS_COLLECTION].delete_one(
            {"_id": oid, "user_id": user_id}
        )
    except PyMongoError as exc:
        current_app.logger.error(
            "Failed to delete notification (%s).", type(exc).__name__
        )
        return ServiceResult(
            ok=False,
            error="Internal Server Error",
            message="Unable to delete notification at this time.",
            status_code=500,
        )

    if result.deleted_count == 0:
        return ServiceResult(
            ok=False,
            error="Not Found",
            message="Notification not found.",
            status_code=404,
        )

    unread_count = _safe_unread_count(db, user_id)
    payload: dict[str, Any] = {"id": notification_id}
    if unread_count is not None:
        payload["unread_count"] = unread_count
    emit_notification_event(user_id, EVENT_NOTIFICATION_DELETED, payload)

    return ServiceResult(
        ok=True,
        message="Notification deleted successfully.",
        data={"id": notification_id},
        status_code=200,
    )
