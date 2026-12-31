"""Flask extension instances and MongoDB Atlas client management.

Extensions are instantiated here without binding to an app so they can be
initialized cleanly inside the application factory (app/__init__.py) and
imported elsewhere without circular dependencies.
"""

from flask import Flask, current_app
from flask_cors import CORS
from flask_jwt_extended import JWTManager, get_jwt_identity
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_socketio import SocketIO
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import ConfigurationError, PyMongoError

from app.models.analysis_model import ANALYSES_COLLECTION
from app.models.notification_model import NOTIFICATIONS_COLLECTION
from app.models.report_model import REPORTS_COLLECTION
from app.models.session_model import SESSIONS_COLLECTION
from app.models.token_model import (
    PASSWORD_RESET_TOKENS_COLLECTION,
    TOKEN_BLOCKLIST_COLLECTION,
)
from app.models.user_model import USERS_COLLECTION

# Cross-Origin Resource Sharing for the React frontend
cors = CORS()

# JSON Web Token authentication manager
jwt = JWTManager()

# Shared real-time notification Socket.IO extension (initialized in create_app)
socketio = SocketIO()


def user_or_ip_rate_limit_key() -> str:
    """Rate-limit key scoped to authenticated user ID, falling back to client IP."""
    try:
        identity = get_jwt_identity()
        if identity is not None and str(identity).strip():
            return f"user:{str(identity).strip()}"
    except Exception:
        pass
    return f"ip:{get_remote_address()}"


# Shared request rate limiter (defaults to memory://; override via RATE_LIMIT_STORAGE_URI).
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[],
    swallow_errors=True,
    headers_enabled=True,
)

# App extension keys for MongoDB state
_MONGO_CLIENT_KEY = "mongo_client"
_MONGO_DB_KEY = "mongo_db"
_MONGO_STATE_KEY = "mongo_state"

STATE_CONNECTED = "connected"
STATE_DISCONNECTED = "disconnected"
STATE_DISABLED = "disabled"
STATE_NOT_CONFIGURED = "not_configured"


def _set_mongo_state(
    app: Flask,
    state: str,
    client: MongoClient | None = None,
    db: Database | None = None,
) -> None:
    """Store MongoDB references and state on the Flask application."""
    app.extensions[_MONGO_CLIENT_KEY] = client
    app.extensions[_MONGO_DB_KEY] = db
    app.extensions[_MONGO_STATE_KEY] = state


def _resolve_app(app: Flask | None) -> Flask:
    """Return the explicitly supplied Flask app or the active current_app."""
    return app if app is not None else current_app


def ensure_mongo_indexes(db: Database, app: Flask | None = None) -> None:
    """Create required MongoDB indexes for authentication collections.

    Safe to call repeatedly because MongoDB index creation is idempotent.
    """
    try:
        db[USERS_COLLECTION].create_index(
            [("email", ASCENDING)],
            name="uniq_users_email",
            unique=True,
        )
        db[USERS_COLLECTION].create_index(
            [("google_sub", ASCENDING)],
            name="uniq_users_google_sub",
            unique=True,
            sparse=True,
        )
        db[USERS_COLLECTION].create_index(
            [("firebase_uid", ASCENDING)],
            name="uniq_users_firebase_uid",
            unique=True,
            sparse=True,
        )
        db[TOKEN_BLOCKLIST_COLLECTION].create_index(
            [("jti", ASCENDING)],
            name="uniq_blocklist_jti",
            unique=True,
        )
        db[TOKEN_BLOCKLIST_COLLECTION].create_index(
            [("expires_at", ASCENDING)],
            name="ttl_blocklist_expires_at",
            expireAfterSeconds=0,
        )
        db[SESSIONS_COLLECTION].create_index(
            [("sid", ASCENDING)],
            name="uniq_sessions_sid",
            unique=True,
        )
        db[SESSIONS_COLLECTION].create_index(
            [("user_id", ASCENDING), ("revoked", ASCENDING)],
            name="idx_sessions_user_revoked",
        )
        db[SESSIONS_COLLECTION].create_index(
            [("absolute_expires_at", ASCENDING)],
            name="ttl_sessions_absolute_expires_at",
            expireAfterSeconds=0,
        )
        db[PASSWORD_RESET_TOKENS_COLLECTION].create_index(
            [("token_hash", ASCENDING)],
            name="uniq_reset_token_hash",
            unique=True,
        )
        db[PASSWORD_RESET_TOKENS_COLLECTION].create_index(
            [("user_id", ASCENDING)],
            name="idx_reset_user_id",
        )
        db[PASSWORD_RESET_TOKENS_COLLECTION].create_index(
            [("expires_at", ASCENDING)],
            name="ttl_reset_expires_at",
            expireAfterSeconds=0,
        )
        db[ANALYSES_COLLECTION].create_index(
            [("user_id", ASCENDING), ("analyzed_at", DESCENDING)],
            name="idx_analyses_user_date",
        )
        db[ANALYSES_COLLECTION].create_index(
            [("user_id", ASCENDING), ("risk_score", ASCENDING)],
            name="idx_analyses_user_risk",
        )
        db[REPORTS_COLLECTION].create_index(
            [("user_id", ASCENDING), ("submitted_at", DESCENDING)],
            name="idx_reports_user_date",
        )
        db[REPORTS_COLLECTION].create_index(
            [("status", ASCENDING), ("submitted_at", DESCENDING)],
            name="idx_reports_status_date",
        )
        db[REPORTS_COLLECTION].create_index(
            [
                ("user_id", ASCENDING),
                ("status", ASCENDING),
                ("submitted_at", DESCENDING),
                ("_id", DESCENDING),
            ],
            name="idx_reports_user_status_date",
        )
        db[REPORTS_COLLECTION].create_index(
            [("submitted_at", DESCENDING), ("_id", DESCENDING)],
            name="idx_reports_date_id",
        )
        db[REPORTS_COLLECTION].create_index(
            [("user_id", ASCENDING), ("analysis_id", ASCENDING)],
            name="uniq_reports_user_analysis",
            unique=True,
            partialFilterExpression={"analysis_id": {"$type": "string"}},
        )
        db[NOTIFICATIONS_COLLECTION].create_index(
            [("user_id", ASCENDING), ("created_at", DESCENDING)],
            name="idx_notifications_user_date",
        )
        db[NOTIFICATIONS_COLLECTION].create_index(
            [("user_id", ASCENDING), ("read", ASCENDING), ("created_at", DESCENDING)],
            name="idx_notifications_user_read_date",
        )
    except PyMongoError as exc:
        if app is not None:
            app.logger.warning(
                "Could not verify MongoDB indexes (%s).", type(exc).__name__
            )


def init_mongo(app: Flask) -> None:
    """Safely initialize the PyMongo client and verify connectivity via ping.

    Credentials and raw connection error details are never logged or exposed.
    If MongoDB is disabled (e.g., in TestingConfig), unconfigured, or unreachable,
    the Flask app still starts cleanly and database health checks report 503.
    """
    if not app.config.get("MONGO_ENABLED", True):
        _set_mongo_state(app, STATE_DISABLED)
        app.logger.debug("MongoDB initialization skipped (MONGO_ENABLED is False).")
        return

    mongo_uri = (app.config.get("MONGO_URI") or "").strip()
    db_name = (app.config.get("MONGO_DB_NAME") or "").strip()

    if not mongo_uri or not db_name:
        _set_mongo_state(app, STATE_NOT_CONFIGURED)
        app.logger.warning(
            "MongoDB is not fully configured. Set MONGO_URI and MONGO_DB_NAME in .env."
        )
        return

    client: MongoClient | None = None
    try:
        client = MongoClient(
            mongo_uri,
            connectTimeoutMS=app.config.get("MONGO_CONNECT_TIMEOUT_MS", 5000),
            serverSelectionTimeoutMS=app.config.get(
                "MONGO_SERVER_SELECTION_TIMEOUT_MS", 5000
            ),
            socketTimeoutMS=app.config.get("MONGO_SOCKET_TIMEOUT_MS", 10000),
        )
        client.admin.command("ping")
        database = client[db_name]
        _set_mongo_state(app, STATE_CONNECTED, client=client, db=database)
        ensure_mongo_indexes(database, app=app)
        app.logger.info("MongoDB connection verified successfully.")
    except (PyMongoError, ConfigurationError, ValueError, OSError) as exc:
        if client is not None:
            client.close()
        _set_mongo_state(app, STATE_DISCONNECTED)
        # Log only the exception class name so credentials/URIs can never leak.
        app.logger.error(
            "MongoDB connection failed during startup (%s).", type(exc).__name__
        )


def close_mongo(app: Flask | None = None) -> None:
    """Close the active MongoDB client for the given app if one exists."""
    target_app = _resolve_app(app)
    client: MongoClient | None = target_app.extensions.get(_MONGO_CLIENT_KEY)
    if client is not None:
        client.close()
    _set_mongo_state(target_app, STATE_DISCONNECTED)


def get_mongo_client(app: Flask | None = None) -> MongoClient | None:
    """Return the initialized MongoClient for the app, or None if unavailable."""
    return _resolve_app(app).extensions.get(_MONGO_CLIENT_KEY)


def get_db(app: Flask | None = None) -> Database | None:
    """Return the configured MongoDB Database instance, or None if unavailable."""
    return _resolve_app(app).extensions.get(_MONGO_DB_KEY)


def ping_database(app: Flask | None = None) -> tuple[bool, str]:
    """Verify MongoDB connectivity using the ping command.

    Returns:
        A tuple of (is_healthy, safe_message) containing no credentials or
        internal connection details.
    """
    target_app = _resolve_app(app)
    state = target_app.extensions.get(_MONGO_STATE_KEY, STATE_NOT_CONFIGURED)
    client: MongoClient | None = target_app.extensions.get(_MONGO_CLIENT_KEY)
    db: Database | None = target_app.extensions.get(_MONGO_DB_KEY)

    if state == STATE_DISABLED:
        return False, "Database connection is disabled in this environment."
    if state == STATE_NOT_CONFIGURED:
        return False, "Database configuration is missing."
    if client is None or db is None:
        return False, "Database connection is unavailable."

    try:
        result = client.admin.command("ping")
        if result and result.get("ok") == 1:
            target_app.extensions[_MONGO_STATE_KEY] = STATE_CONNECTED
            return True, "Database connection is healthy"
        target_app.extensions[_MONGO_STATE_KEY] = STATE_DISCONNECTED
        return False, "Database ping did not return an OK status."
    except (PyMongoError, ConfigurationError, OSError) as exc:
        target_app.extensions[_MONGO_STATE_KEY] = STATE_DISCONNECTED
        target_app.logger.error(
            "MongoDB ping failed (%s).", type(exc).__name__
        )
        return False, "Database connection check failed."
