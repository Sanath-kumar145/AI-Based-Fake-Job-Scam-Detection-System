"""Socket.IO event handlers and safe emitters for real-time features."""

from app.sockets.notification_socket import (
    EVENT_NOTIFICATION_DELETED,
    EVENT_NOTIFICATION_NEW,
    EVENT_NOTIFICATION_READ,
    EVENT_NOTIFICATION_READ_ALL,
    emit_notification_event,
    register_socket_handlers,
    user_room,
)

__all__ = [
    "EVENT_NOTIFICATION_DELETED",
    "EVENT_NOTIFICATION_NEW",
    "EVENT_NOTIFICATION_READ",
    "EVENT_NOTIFICATION_READ_ALL",
    "emit_notification_event",
    "register_socket_handlers",
    "user_room",
]
