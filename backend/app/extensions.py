"""Flask extension instances and MongoDB Atlas client management.

Extensions are instantiated here without binding to an app so they can be
initialized cleanly inside the application factory (app/__init__.py) and
imported elsewhere without circular dependencies.
"""

from flask import Flask, current_app
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from pymongo import ASCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import ConfigurationError, PyMongoError

from app.models.token_model import (
    PASSWORD_RESET_TOKENS_COLLECTION,
    TOKEN_BLOCKLIST_COLLECTION,
)
from app.models.user_model import USERS_COLLECTION

# Cross-Origin Resource Sharing for the React frontend
cors = CORS()

# JSON Web Token authentication manager
jwt = JWTManager()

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
