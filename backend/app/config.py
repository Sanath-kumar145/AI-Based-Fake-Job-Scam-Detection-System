"""Application configuration module.

Loads environment variables using python-dotenv and exposes environment-specific
configuration classes for development, testing, and production.

MongoDB, JWT, and email settings are isolated here so route modules never read
credentials or secrets directly.
"""

import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent.parent

# Load variables from a local .env file when present.
# Existing OS environment variables take precedence.
load_dotenv()


def _parse_cors_origins(raw_origins: str | None) -> list[str]:
    """Parse a comma-separated CORS origins string into a clean list."""
    if not raw_origins:
        return [
            "http://localhost:3000",
            "http://localhost:5173",
        ]
    return [origin.strip() for origin in raw_origins.split(",") if origin.strip()]


def _parse_timeout_ms(raw_value: str | None, default: int) -> int:
    """Parse a positive integer timeout value in milliseconds."""
    if not raw_value:
        return default
    try:
        parsed = int(raw_value.strip())
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _parse_positive_int(raw_value: str | None, default: int) -> int:
    """Parse a positive integer setting, falling back to default if invalid."""
    if not raw_value:
        return default
    try:
        parsed = int(raw_value.strip())
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _parse_non_negative_int(raw_value: str | None, default: int) -> int:
    """Parse a non-negative integer setting, falling back to default if invalid."""
    if raw_value is None or not raw_value.strip():
        return default
    try:
        parsed = int(raw_value.strip())
    except ValueError:
        return default
    return parsed if parsed >= 0 else default


def _parse_bool(raw_value: str | None, default: bool) -> bool:
    """Parse a boolean environment variable string."""
    if raw_value is None or not raw_value.strip():
        return default
    normalized = raw_value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_probability(raw_value: str | None, default: float) -> float:
    """Parse a float threshold strictly in (0.0, 1.0), falling back to default."""
    if raw_value is None or not raw_value.strip():
        return default
    try:
        parsed = float(raw_value.strip())
    except ValueError:
        return default
    return parsed if 0.0 < parsed < 1.0 else default


class BaseConfig:
    """Shared base configuration across all environments."""

    # Never hardcode secrets; always supply keys via environment variables.
    SECRET_KEY: str | None = os.getenv("SECRET_KEY")

    # Flask behavior flags
    DEBUG: bool = False
    TESTING: bool = False
    # Enforce 1 MB maximum request body size to mitigate oversized payload DoS.
    MAX_CONTENT_LENGTH: int = _parse_positive_int(
        os.getenv("MAX_CONTENT_LENGTH"), 1 * 1024 * 1024
    )

    # CORS configuration for the React frontend
    CORS_ORIGINS: list[str] = _parse_cors_origins(os.getenv("CORS_ORIGINS"))

    # MongoDB Atlas configuration (kept separate from route handlers)
    MONGO_ENABLED: bool = True
    MONGO_URI: str | None = os.getenv("MONGO_URI")
    MONGO_DB_NAME: str | None = os.getenv("MONGO_DB_NAME", "fake_job_detection")
    MONGO_CONNECT_TIMEOUT_MS: int = _parse_timeout_ms(
        os.getenv("MONGO_CONNECT_TIMEOUT_MS"), 5000
    )
    MONGO_SERVER_SELECTION_TIMEOUT_MS: int = _parse_timeout_ms(
        os.getenv("MONGO_SERVER_SELECTION_TIMEOUT_MS"), 5000
    )
    MONGO_SOCKET_TIMEOUT_MS: int = _parse_timeout_ms(
        os.getenv("MONGO_SOCKET_TIMEOUT_MS"), 10000
    )

    # Session timeout policy (backend-enforced defaults: 30m idle, 8h absolute, 2m warning)
    SESSION_IDLE_TIMEOUT_MINUTES: int = _parse_positive_int(
        os.getenv("SESSION_IDLE_TIMEOUT_MINUTES"), 30
    )
    SESSION_ABSOLUTE_TIMEOUT_MINUTES: int = _parse_positive_int(
        os.getenv("SESSION_ABSOLUTE_TIMEOUT_MINUTES"), 480
    )
    SESSION_WARNING_SECONDS: int = _parse_non_negative_int(
        os.getenv("SESSION_WARNING_SECONDS"), 120
    )
    SESSION_ACTIVITY_THROTTLE_SECONDS: int = _parse_positive_int(
        os.getenv("SESSION_ACTIVITY_THROTTLE_SECONDS"), 60
    )

    # JWT configuration (use a dedicated JWT_SECRET_KEY in production).
    # Defaults to 480 minutes (8 hours) to align with SESSION_ABSOLUTE_TIMEOUT_MINUTES;
    # server-enforced inactivity timeout (30 min) is checked via the sessions collection.
    JWT_SECRET_KEY: str | None = os.getenv("JWT_SECRET_KEY") or os.getenv("SECRET_KEY")
    JWT_ACCESS_TOKEN_EXPIRES: timedelta = timedelta(
        minutes=_parse_positive_int(os.getenv("JWT_ACCESS_TOKEN_EXPIRES_MINUTES"), 480)
    )
    JWT_TOKEN_LOCATION: list[str] = ["headers"]
    JWT_HEADER_NAME: str = "Authorization"
    JWT_HEADER_TYPE: str = "Bearer"

    # Password reset token expiration (minutes)
    PASSWORD_RESET_TOKEN_EXPIRES_MINUTES: int = _parse_positive_int(
        os.getenv("PASSWORD_RESET_TOKEN_EXPIRES_MINUTES"), 30
    )

    # Email service configuration (optional SMTP settings for password resets)
    MAIL_SERVER: str | None = os.getenv("MAIL_SERVER")
    MAIL_PORT: int = _parse_positive_int(os.getenv("MAIL_PORT"), 587)
    MAIL_USE_TLS: bool = _parse_bool(os.getenv("MAIL_USE_TLS"), True)
    MAIL_USERNAME: str | None = os.getenv("MAIL_USERNAME")
    MAIL_PASSWORD: str | None = os.getenv("MAIL_PASSWORD")
    MAIL_FROM: str | None = os.getenv("MAIL_FROM")
    FRONTEND_RESET_PASSWORD_URL: str = os.getenv(
        "FRONTEND_RESET_PASSWORD_URL", "http://localhost:3000/reset-password"
    )


    # Google OAuth configuration (legacy GIS Web Client ID retained during migration)
    GOOGLE_CLIENT_ID: str | None = os.getenv("GOOGLE_CLIENT_ID")

    # Firebase Admin SDK configuration (Google Sign-In/Sign-Up verification ONLY)
    FIREBASE_PROJECT_ID: str | None = os.getenv("FIREBASE_PROJECT_ID")
    FIREBASE_CREDENTIALS_PATH: str | None = os.getenv("FIREBASE_CREDENTIALS_PATH")
    FIREBASE_CREDENTIALS_JSON: str | None = os.getenv("FIREBASE_CREDENTIALS_JSON")

    # Hybrid ML inference configuration (serving-aligned artifact only)
    ML_ENABLED: bool = _parse_bool(os.getenv("ML_ENABLED"), True)
    ML_MODEL_PATH: str = os.getenv(
        "ML_MODEL_PATH",
        str(BACKEND_ROOT / "ml" / "artifacts" / "serving_aligned_pipeline.joblib"),
    )
    ML_METADATA_PATH: str = os.getenv(
        "ML_METADATA_PATH",
        str(BACKEND_ROOT / "ml" / "artifacts" / "metadata.json"),
    )
    # Initial advisory threshold (0.50 favors recall; 0.69 kept as val F1 reference in metadata).
    ML_THRESHOLD: float = _parse_probability(os.getenv("ML_THRESHOLD"), 0.50)

    # Rate limiting & reverse-proxy configuration
    RATELIMIT_ENABLED: bool = _parse_bool(os.getenv("RATELIMIT_ENABLED"), True)
    RATELIMIT_HEADERS_ENABLED: bool = True
    RATELIMIT_STORAGE_URI: str = (
        os.getenv("RATE_LIMIT_STORAGE_URI", "memory://").strip() or "memory://"
    )
    RATE_LIMIT_STORAGE_URI: str = RATELIMIT_STORAGE_URI
    RATE_LIMIT_REQUIRE_REDIS: bool = _parse_bool(
        os.getenv("RATE_LIMIT_REQUIRE_REDIS"), False
    )
    TRUSTED_PROXY_COUNT: int = _parse_non_negative_int(
        os.getenv("TRUSTED_PROXY_COUNT"), 0
    )

    RATE_LIMIT_AUTH_REGISTER: str = os.getenv(
        "RATE_LIMIT_AUTH_REGISTER", "5 per hour"
    ).strip() or "5 per hour"
    RATE_LIMIT_AUTH_LOGIN: str = os.getenv(
        "RATE_LIMIT_AUTH_LOGIN", "10 per minute"
    ).strip() or "10 per minute"
    RATE_LIMIT_AUTH_FORGOT_PASSWORD: str = os.getenv(
        "RATE_LIMIT_AUTH_FORGOT_PASSWORD", "3 per hour"
    ).strip() or "3 per hour"
    RATE_LIMIT_AUTH_RESET_PASSWORD: str = os.getenv(
        "RATE_LIMIT_AUTH_RESET_PASSWORD", "5 per 15 minutes"
    ).strip() or "5 per 15 minutes"
    RATE_LIMIT_AUTH_GOOGLE: str = os.getenv(
        "RATE_LIMIT_AUTH_GOOGLE", "10 per minute"
    ).strip() or "10 per minute"
    RATE_LIMIT_ANALYSES_CREATE: str = os.getenv(
        "RATE_LIMIT_ANALYSES_CREATE", "20 per minute"
    ).strip() or "20 per minute"
    RATE_LIMIT_CHANGE_PASSWORD: str = os.getenv(
        "RATE_LIMIT_CHANGE_PASSWORD", "5 per hour"
    ).strip() or "5 per hour"
    RATE_LIMIT_REPORTS_CREATE: str = os.getenv(
        "RATE_LIMIT_REPORTS_CREATE", "10 per hour"
    ).strip() or "10 per hour"

    # Real-time Socket.IO configuration (threading mode for Python 3.13 compatibility)
    SOCKETIO_ENABLED: bool = _parse_bool(os.getenv("SOCKETIO_ENABLED"), True)
    SOCKETIO_ASYNC_MODE: str = "threading"
    SOCKETIO_MESSAGE_QUEUE: str | None = (
        os.getenv("SOCKETIO_MESSAGE_QUEUE") or ""
    ).strip() or None


class DevelopmentConfig(BaseConfig):
    """Configuration for local development."""

    DEBUG: bool = True


class TestingConfig(BaseConfig):
    """Configuration for automated Pytest runs."""

    TESTING: bool = True
    DEBUG: bool = False
    # Tests run isolated from any live MongoDB Atlas cluster.
    MONGO_ENABLED: bool = False
    MONGO_URI: str | None = None
    # Ephemeral secret generated per process when not supplied via environment.
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY") or secrets.token_hex(32)
    # Tests explicitly configure mock Google/Firebase settings when needed.
    GOOGLE_CLIENT_ID: str | None = None
    FIREBASE_PROJECT_ID: str | None = None
    FIREBASE_CREDENTIALS_PATH: str | None = None
    FIREBASE_CREDENTIALS_JSON: str | None = None
    # Unit tests run without loading disk ML artifacts unless explicitly enabled.
    ML_ENABLED: bool = False
    # Disable global rate limiting by default so isolated tests never collide.
    RATELIMIT_ENABLED: bool = False
    RATELIMIT_STORAGE_URI: str = "memory://"
    RATE_LIMIT_STORAGE_URI: str = "memory://"
    RATE_LIMIT_REQUIRE_REDIS: bool = False
    TRUSTED_PROXY_COUNT: int = 0
    # Keep Socket.IO disabled by default in isolated unit tests; socket tests opt in explicitly.
    SOCKETIO_ENABLED: bool = False
    SOCKETIO_MESSAGE_QUEUE: str | None = None
    # Disable exception propagation in tests that explicitly check 500 handlers
    # on a per-test basis when needed.


class ProductionConfig(BaseConfig):
    """Configuration for production deployments."""

    DEBUG: bool = False
    TESTING: bool = False


config_by_name: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(config_name: str | None = None) -> type[BaseConfig]:
    """Resolve a configuration class by environment name.

    Args:
        config_name: Optional explicit config key ('development', 'testing',
            or 'production'). Falls back to the FLASK_ENV environment variable,
            then to 'development'.

    Returns:
        The matching configuration class.

    Raises:
        ValueError: If an unsupported configuration name is requested.
    """
    env_name = (config_name or os.getenv("FLASK_ENV") or "development").strip().lower()
    if env_name not in config_by_name:
        supported = ", ".join(sorted(config_by_name))
        raise ValueError(
            f"Invalid configuration '{env_name}'. Supported values: {supported}."
        )
    return config_by_name[env_name]
