"""Authenticated, user-isolated Socket.IO handlers for real-time notifications.

Security guarantees:
- Authenticates strictly via the existing Flask JWT sent in Socket.IO handshake
  auth payload (`auth={"token": "<jwt>"}`); query-string tokens are ignored.
- Reuses passive JWT/blocklist/is_active/token_version/session validation so
  socket connections never extend `sessions.last_activity_at`.
- Joins ONLY `user:<authenticated_user_id>` derived from the verified JWT/DB
  user record; client-supplied user_id or room names are never trusted.
- Event emission failures (including Redis errors) are caught and logged by
  exception class only so REST APIs and MongoDB persistence never break.
"""

from typing import Any

from flask import current_app
from flask_socketio import join_room

from app.extensions import socketio
from app.middleware.auth_middleware import validate_jwt_token_passive

EVENT_NOTIFICATION_NEW = "notification:new"
EVENT_NOTIFICATION_READ = "notification:read"
EVENT_NOTIFICATION_READ_ALL = "notification:read_all"
EVENT_NOTIFICATION_DELETED = "notification:deleted"


def user_room(user_id: str) -> str:
    """Return the private Socket.IO room name for an authenticated user."""
    return f"user:{str(user_id).strip()}"


def _sanitize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Ensure top-level private identifiers or token fields are never emitted."""
    forbidden = {"user_id", "token", "access_token", "jwt", "sid", "jti"}
    cleaned: dict[str, Any] = {}
    for key, value in payload.items():
        if key in forbidden:
            continue
        if isinstance(value, dict):
            cleaned[key] = {k: v for k, v in value.items() if k not in forbidden}
        else:
            cleaned[key] = value
    return cleaned


def emit_notification_event(
    user_id: str,
    event_name: str,
    payload: dict[str, Any],
) -> bool:
    """Safely emit a notification event exclusively to the owning user's room.

    Returns True when emission succeeded, False when disabled or when an error
    occurred (never raises into caller REST/service flows).
    """
    if not user_id or not str(user_id).strip():
        return False

    try:
        if not current_app.config.get("SOCKETIO_ENABLED", False):
            return False

        safe_payload = _sanitize_payload(payload)
        socketio.emit(
            event_name,
            safe_payload,
            to=user_room(str(user_id)),
            namespace="/",
        )
        return True
    except Exception as exc:
        try:
            current_app.logger.warning(
                "Socket.IO emit failed for %s (%s).",
                event_name,
                type(exc).__name__,
            )
        except Exception:
            pass
        return False


def _handle_connect(auth: Any = None) -> bool:
    """Authenticate handshake and join only the authenticated user's room."""
    if not current_app.config.get("SOCKETIO_ENABLED", False):
        return False

    raw_token = auth.get("token") if isinstance(auth, dict) else None
    user_doc, _session_doc, _err = validate_jwt_token_passive(raw_token)
    if user_doc is None:
        return False

    join_room(user_room(str(user_doc["_id"])))
    return True


def _handle_disconnect() -> None:
    """Allow Flask-SocketIO to clean up room membership automatically."""
    return None


def register_socket_handlers() -> None:
    """Bind Socket.IO lifecycle handlers to the active Socket.IO server instance.

    Safe to call on every create_app() invocation: on_event overwrites the
    handler entry for the namespace instead of duplicating callbacks, and ensures
    every freshly initialized Socket.IO server receives auth enforcement.
    """
    socketio.on_event("connect", _handle_connect, namespace="/")
    socketio.on_event("disconnect", _handle_disconnect, namespace="/")
