"""Pytest suite for application startup, health endpoint, and error handling."""

from unittest.mock import MagicMock, patch

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.exceptions import BadRequest

from app import create_app


@pytest.fixture
def app() -> Flask:
    """Create a Flask app configured for testing."""
    application = create_app("testing")
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    """Provide a Flask test client for HTTP assertions."""
    return app.test_client()


def test_app_startup_testing_config(app: Flask) -> None:
    """Application factory creates a configured Flask app instance."""
    assert isinstance(app, Flask)
    assert app.config["TESTING"] is True
    assert app.config["DEBUG"] is False


def test_app_startup_development_and_production_configs() -> None:
    """Development and production environments resolve with expected flags."""
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}

    with patch("app.extensions.MongoClient", return_value=mock_client):
        dev_app = create_app("development")
        prod_app = create_app("production")

    assert dev_app.config["DEBUG"] is True
    assert dev_app.config["TESTING"] is False
    assert prod_app.config["DEBUG"] is False
    assert prod_app.config["TESTING"] is False


def test_app_startup_invalid_config_raises() -> None:
    """Requesting an unknown configuration name raises ValueError."""
    with pytest.raises(ValueError, match="Invalid configuration"):
        create_app("unknown_env")


def test_health_endpoint_success(client: FlaskClient) -> None:
    """GET /api/health returns 200 with the expected JSON payload."""
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.is_json
    assert response.get_json() == {
        "success": True,
        "message": "Backend is running successfully",
        "status": "healthy",
    }


def test_health_endpoint_cors_header(client: FlaskClient) -> None:
    """Health endpoint exposes CORS header for configured React origins."""
    response = client.get(
        "/api/health",
        headers={"Origin": "http://localhost:3000"},
    )

    assert response.status_code == 200
    assert response.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"


def test_invalid_endpoint_returns_json_404(client: FlaskClient) -> None:
    """Unknown routes return a consistent JSON 404 response."""
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.is_json
    payload = response.get_json()
    assert payload == {
        "success": False,
        "error": "Not Found",
        "message": "The requested endpoint was not found.",
    }


def test_bad_request_returns_json_400() -> None:
    """400 errors return a consistent JSON error structure."""
    application = create_app("testing")

    @application.get("/api/_test-400")
    def trigger_bad_request() -> None:
        raise BadRequest("Internal validation detail")

    response = application.test_client().get("/api/_test-400")

    assert response.status_code == 400
    assert response.is_json
    payload = response.get_json()
    assert payload == {
        "success": False,
        "error": "Bad Request",
        "message": "The request could not be processed due to invalid input.",
    }
    assert "Internal validation detail" not in response.get_data(as_text=True)


def test_internal_server_error_returns_json_500_without_leaking_details() -> None:
    """500 errors return generic JSON without exposing exception internals."""
    application = create_app("testing")
    application.config["TESTING"] = False
    application.config["PROPAGATE_EXCEPTIONS"] = False

    @application.get("/api/_test-500")
    def trigger_server_error() -> None:
        raise RuntimeError("sensitive internal secret")

    response = application.test_client().get("/api/_test-500")

    assert response.status_code == 500
    assert response.is_json
    payload = response.get_json()
    assert payload == {
        "success": False,
        "error": "Internal Server Error",
        "message": "An unexpected internal server error occurred.",
    }
    assert "sensitive internal secret" not in response.get_data(as_text=True)
