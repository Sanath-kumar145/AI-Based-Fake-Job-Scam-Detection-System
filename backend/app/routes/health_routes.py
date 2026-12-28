"""Health check route blueprint."""

from flask import Blueprint, jsonify
from flask.wrappers import Response

from app.extensions import ping_database

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health_check() -> tuple[Response, int]:
    """Return service health status for monitoring and frontend checks."""
    return (
        jsonify(
            {
                "success": True,
                "message": "Backend is running successfully",
                "status": "healthy",
            }
        ),
        200,
    )


@health_bp.get("/health/db")
def database_health_check() -> tuple[Response, int]:
    """Verify MongoDB connectivity via ping without exposing credentials."""
    is_healthy, message = ping_database()
    if is_healthy:
        return (
            jsonify(
                {
                    "success": True,
                    "message": message,
                    "status": "healthy",
                    "database": "connected",
                }
            ),
            200,
        )

    return (
        jsonify(
            {
                "success": False,
                "message": message,
                "status": "unhealthy",
                "database": "disconnected",
            }
        ),
        503,
    )
