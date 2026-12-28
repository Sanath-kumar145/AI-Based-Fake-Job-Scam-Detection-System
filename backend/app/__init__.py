"""Flask application factory and error handler registration."""

from flask import Flask, jsonify
from flask.wrappers import Response
from werkzeug.exceptions import BadRequest, InternalServerError, NotFound

from app.config import get_config
from app.extensions import cors, init_mongo, jwt
from app.middleware.auth_middleware import register_jwt_callbacks
from app.routes import register_routes


def _json_error(message: str, error: str, status_code: int) -> tuple[Response, int]:
    """Build a consistent JSON error response payload."""
    return (
        jsonify(
            {
                "success": False,
                "error": error,
                "message": message,
            }
        ),
        status_code,
    )


def register_error_handlers(app: Flask) -> None:
    """Register consistent JSON handlers for common HTTP error codes."""

    @app.errorhandler(400)
    def handle_bad_request(_error: BadRequest) -> tuple[Response, int]:
        return _json_error(
            message="The request could not be processed due to invalid input.",
            error="Bad Request",
            status_code=400,
        )

    @app.errorhandler(404)
    def handle_not_found(_error: NotFound) -> tuple[Response, int]:
        return _json_error(
            message="The requested endpoint was not found.",
            error="Not Found",
            status_code=404,
        )

    @app.errorhandler(500)
    def handle_internal_server_error(
        error: InternalServerError | Exception,
    ) -> tuple[Response, int]:
        # Log the underlying exception server-side without exposing details to clients.
        app.logger.exception("Unhandled internal server error: %s", error)
        return _json_error(
            message="An unexpected internal server error occurred.",
            error="Internal Server Error",
            status_code=500,
        )


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure a Flask application instance.

    Args:
        config_name: Optional environment key ('development', 'testing', or
            'production'). When omitted, FLASK_ENV is used (defaulting to
            'development').

    Returns:
        Configured Flask application instance.
    """
    app = Flask(__name__)

    config_class = get_config(config_name)
    app.config.from_object(config_class)
    app.json.sort_keys = False

    if (config_name or "").strip().lower() == "production" and not app.config.get("SECRET_KEY"):
        app.logger.warning(
            "SECRET_KEY is not set in production environment. "
            "Configure it via environment variables."
        )

    if not app.config.get("TESTING") and not app.config.get("JWT_SECRET_KEY"):
        app.logger.warning(
            "JWT_SECRET_KEY is not set. Configure JWT_SECRET_KEY or SECRET_KEY in .env."
        )

    # Configure CORS for API endpoints consumed by the React frontend.
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=True,
    )

    # Initialize JWT manager and blocklist/error callbacks.
    jwt.init_app(app)
    register_jwt_callbacks(jwt)

    # Initialize MongoDB Atlas connection (skipped in TestingConfig).
    init_mongo(app)

    register_routes(app)
    register_error_handlers(app)

    return app
