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


def test_app_startup_development_and_production_configs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Development and production environments resolve with expected flags."""
    monkeypatch.setenv("SECRET_KEY", "test-prod-secret-key-placeholder")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-prod-jwt-secret-placeholder")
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


# ---------------------------------------------------------------------------
# Phase 3D.4A – Security hardening tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("secret_val", "jwt_val", "expected_missing"),
    [
        ("", "", "SECRET_KEY, JWT_SECRET_KEY"),
        ("", "dummy-jwt-secret", "SECRET_KEY"),
        ("dummy-app-secret", "", "JWT_SECRET_KEY"),
    ],
)
def test_production_fails_closed_when_secrets_missing(
    monkeypatch: pytest.MonkeyPatch,
    secret_val: str,
    jwt_val: str,
    expected_missing: str,
) -> None:
    """Production startup raises RuntimeError without leaking any secret value."""
    monkeypatch.setenv("SECRET_KEY", secret_val)
    monkeypatch.setenv("JWT_SECRET_KEY", jwt_val)

    with pytest.raises(RuntimeError) as exc_info:
        create_app("production")

    msg = str(exc_info.value)
    assert expected_missing in msg
    if secret_val:
        assert secret_val not in msg
    if jwt_val:
        assert jwt_val not in msg


def test_request_body_limit_is_1mb_and_returns_json_413(
    app: Flask, client: FlaskClient
) -> None:
    """Oversized request bodies (> 1 MB) return consistent JSON 413 responses."""
    assert app.config["MAX_CONTENT_LENGTH"] == 1 * 1024 * 1024
    oversized_body = '{"data":"' + ("a" * (1 * 1024 * 1024 + 1024)) + '"}'

    response = client.post(
        "/api/auth/login",
        data=oversized_body,
        content_type="application/json",
    )

    assert response.status_code == 413
    assert response.is_json
    assert response.get_json() == {
        "success": False,
        "error": "Payload Too Large",
        "message": "The request body exceeds the maximum allowed size.",
    }


def test_method_not_allowed_returns_json_405(client: FlaskClient) -> None:
    """Unsupported HTTP methods return a consistent JSON 405 response."""
    response = client.delete("/api/health")

    assert response.status_code == 405
    assert response.is_json
    assert response.get_json() == {
        "success": False,
        "error": "Method Not Allowed",
        "message": "The requested HTTP method is not allowed for this endpoint.",
    }


def test_security_headers_present_and_hsts_scoped_to_production_https(
    monkeypatch: pytest.MonkeyPatch,
    client: FlaskClient,
) -> None:
    """Baseline headers always apply; HSTS applies only in production over HTTPS."""
    test_resp = client.get("/api/health")
    assert test_resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert test_resp.headers.get("X-Frame-Options") == "DENY"
    assert test_resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "Strict-Transport-Security" not in test_resp.headers

    monkeypatch.setenv("SECRET_KEY", "test-prod-secret-key-placeholder")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-prod-jwt-secret-placeholder")
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}

    with patch("app.extensions.MongoClient", return_value=mock_client):
        prod_app = create_app("production")
    prod_client = prod_app.test_client()

    plain_resp = prod_client.get("/api/health", base_url="http://api.example.com")
    assert "Strict-Transport-Security" not in plain_resp.headers

    https_resp = prod_client.get("/api/health", base_url="https://api.example.com")
    assert (
        https_resp.headers.get("Strict-Transport-Security")
        == "max-age=31536000; includeSubDomains"
    )

    proxied_resp = prod_client.get(
        "/api/health",
        headers={"X-Forwarded-Proto": "https"},
    )
    assert (
        proxied_resp.headers.get("Strict-Transport-Security")
        == "max-age=31536000; includeSubDomains"
    )


def test_cors_disables_credentials_and_preserves_origin_restriction(
    client: FlaskClient,
) -> None:
    """CORS allows configured origins without credentials and blocks unknown origins."""
    allowed = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert allowed.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"
    assert "Access-Control-Allow-Credentials" not in allowed.headers

    blocked = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in blocked.headers


def test_internal_server_error_logs_only_exception_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """500 handler logs exception class/method/path without raw exception text."""
    application = create_app("testing")
    application.config["TESTING"] = False
    application.config["PROPAGATE_EXCEPTIONS"] = False

    @application.get("/api/_test-500-log")
    def trigger_secret_error() -> None:
        raise RuntimeError("do-not-log-this-secret-value")

    with caplog.at_level("ERROR"):
        response = application.test_client().get("/api/_test-500-log")

    assert response.status_code == 500
    assert "do-not-log-this-secret-value" not in caplog.text
    assert "RuntimeError" in caplog.text
    assert "/api/_test-500-log" in caplog.text
