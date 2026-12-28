"""Route blueprint registration package."""

from flask import Flask

from app.routes.auth_routes import auth_bp
from app.routes.health_routes import health_bp
from app.routes.user_routes import user_bp


def register_routes(app: Flask) -> None:
    """Register all API blueprints on the given Flask application."""
    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(user_bp, url_prefix="/api/users")
