"""Application configuration module.

Loads environment variables using python-dotenv and exposes environment-specific
configuration classes for development, testing, and production.

MongoDB, JWT, and email settings are isolated here so route modules never read
credentials or secrets directly.
"""

import os
import secrets
from datetime import timedelta

from dotenv import load_dotenv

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


class BaseConfig:
    """Shared base configuration across all environments."""

    # Never hardcode secrets; always supply keys via environment variables.
    SECRET_KEY: str | None = os.getenv("SECRET_KEY")

    # Flask behavior flags
    DEBUG: bool = False
    TESTING: bool = False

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

    # JWT configuration (use a dedicated JWT_SECRET_KEY in production)
    JWT_SECRET_KEY: str | None = os.getenv("JWT_SECRET_KEY") or os.getenv("SECRET_KEY")
    JWT_ACCESS_TOKEN_EXPIRES: timedelta = timedelta(
        minutes=_parse_positive_int(os.getenv("JWT_ACCESS_TOKEN_EXPIRES_MINUTES"), 60)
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
