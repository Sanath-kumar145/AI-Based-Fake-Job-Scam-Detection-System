"""Route blueprint registration package."""

from flask import Flask

from app.routes.admin_routes import admin_bp
from app.routes.analysis_routes import analysis_bp
from app.routes.auth_routes import auth_bp
from app.routes.health_routes import health_bp
from app.routes.notification_routes import notification_bp
from app.routes.report_routes import admin_report_bp, report_bp
from app.routes.user_routes import user_bp


def register_routes(app: Flask) -> None:
    """Register all API blueprints on the given Flask application."""
    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(user_bp, url_prefix="/api/users")
    app.register_blueprint(analysis_bp, url_prefix="/api/analyses")
    app.register_blueprint(report_bp, url_prefix="/api/reports")
    app.register_blueprint(admin_report_bp, url_prefix="/api/admin/reports")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")
    app.register_blueprint(notification_bp, url_prefix="/api/notifications")
