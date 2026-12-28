"""Pytest suite for MongoDB Atlas integration and database health endpoint."""

import logging
from unittest.mock import MagicMock, patch

import pytest
from pymongo.errors import ConnectionFailure, PyMongoError

from app import create_app
from app.config import _parse_timeout_ms
from app.extensions import (
    STATE_CONNECTED,
    STATE_DISABLED,
    STATE_DISCONNECTED,
    STATE_NOT_CONFIGURED,
    close_mongo,
    get_db,
    get_mongo_client,
    init_mongo,
)


def _make_mock_mongo_client(ping_result: dict | Exception) -> MagicMock:
    """Create a mock MongoClient whose admin.command('ping') returns or raises."""
    mock_client = MagicMock()
    if isinstance(ping_result, Exception):
        mock_client.admin.command.side_effect = ping_result
    else:
        mock_client.admin.command.return_value = ping_result
    mock_client.__getitem__.return_value = MagicMock(name="fake_job_detection_db")
    return mock_client


def test_testing_config_skips_mongo_connection() -> None:
    """TestingConfig disables MongoDB auto-init so tests need no real cluster."""
    with patch("app.extensions.MongoClient") as mock_ctor:
        app = create_app("testing")

    mock_ctor.assert_not_called()
    assert app.config["MONGO_ENABLED"] is False
    assert app.extensions["mongo_state"] == STATE_DISABLED
    assert get_mongo_client(app) is None
    assert get_db(app) is None

    response = app.test_client().get("/api/health/db")
    assert response.status_code == 503
    assert response.get_json() == {
        "success": False,
        "message": "Database connection is disabled in this environment.",
        "status": "unhealthy",
        "database": "disconnected",
    }


def test_missing_mongo_config_handled_gracefully() -> None:
    """Missing MONGO_URI or MONGO_DB_NAME does not crash startup."""
    app = create_app("testing")
    app.config["MONGO_ENABLED"] = True
    app.config["MONGO_URI"] = None
    app.config["MONGO_DB_NAME"] = "fake_job_detection"

    with patch("app.extensions.MongoClient") as mock_ctor:
        init_mongo(app)

    mock_ctor.assert_not_called()
    assert app.extensions["mongo_state"] == STATE_NOT_CONFIGURED

    response = app.test_client().get("/api/health/db")
    assert response.status_code == 503
    assert response.get_json() == {
        "success": False,
        "message": "Database configuration is missing.",
        "status": "unhealthy",
        "database": "disconnected",
    }


def test_mongo_successful_connection_and_db_health() -> None:
    """Successful ping marks DB connected and GET /api/health/db returns 200."""
    app = create_app("testing")
    app.config.update(
        {
            "MONGO_ENABLED": True,
            "MONGO_URI": "mongodb+srv://user:pass@cluster.example.net",
            "MONGO_DB_NAME": "fake_job_detection",
            "MONGO_CONNECT_TIMEOUT_MS": 3000,
            "MONGO_SERVER_SELECTION_TIMEOUT_MS": 4000,
            "MONGO_SOCKET_TIMEOUT_MS": 8000,
        }
    )
    mock_client = _make_mock_mongo_client({"ok": 1})

    with patch("app.extensions.MongoClient", return_value=mock_client) as mock_ctor:
        init_mongo(app)

    mock_ctor.assert_called_once_with(
        "mongodb+srv://user:pass@cluster.example.net",
        connectTimeoutMS=3000,
        serverSelectionTimeoutMS=4000,
        socketTimeoutMS=8000,
    )
    mock_client.admin.command.assert_called_once_with("ping")
    mock_client.__getitem__.assert_called_once_with("fake_job_detection")
    assert app.extensions["mongo_state"] == STATE_CONNECTED
    assert get_mongo_client(app) is mock_client
    assert get_db(app) is mock_client["fake_job_detection"]

    response = app.test_client().get("/api/health/db")
    assert response.status_code == 200
    assert response.is_json
    assert response.get_json() == {
        "success": True,
        "message": "Database connection is healthy",
        "status": "healthy",
        "database": "connected",
    }


def test_mongo_startup_failure_hides_credentials(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Connection errors during startup never leak credentials in logs or API."""
    secret_uri = "mongodb+srv://secret_user:super_secret_pw@cluster.example.net"
    app = create_app("testing")
    app.config.update(
        {
            "MONGO_ENABLED": True,
            "MONGO_URI": secret_uri,
            "MONGO_DB_NAME": "fake_job_detection",
        }
    )
    mock_client = _make_mock_mongo_client(
        ConnectionFailure(f"Auth failed for {secret_uri}")
    )

    with caplog.at_level(logging.ERROR):
        with patch("app.extensions.MongoClient", return_value=mock_client):
            init_mongo(app)

    mock_client.close.assert_called_once()
    assert app.extensions["mongo_state"] == STATE_DISCONNECTED
    assert get_mongo_client(app) is None
    assert get_db(app) is None

    response = app.test_client().get("/api/health/db")
    body = response.get_data(as_text=True)
    assert response.status_code == 503
    assert response.get_json() == {
        "success": False,
        "message": "Database connection is unavailable.",
        "status": "unhealthy",
        "database": "disconnected",
    }
    assert "super_secret_pw" not in body
    assert "secret_user" not in body
    assert "super_secret_pw" not in caplog.text
    assert "secret_user" not in caplog.text


def test_db_health_ping_failure_after_startup_hides_details(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Runtime ping failure returns 503 without exposing internal errors."""
    app = create_app("testing")
    app.config.update(
        {
            "MONGO_ENABLED": True,
            "MONGO_URI": "mongodb+srv://user:pass@cluster.example.net",
            "MONGO_DB_NAME": "fake_job_detection",
        }
    )
    mock_client = _make_mock_mongo_client({"ok": 1})

    with patch("app.extensions.MongoClient", return_value=mock_client):
        init_mongo(app)

    mock_client.admin.command.side_effect = PyMongoError("sensitive-replica-host")

    with caplog.at_level(logging.ERROR):
        response = app.test_client().get("/api/health/db")

    body = response.get_data(as_text=True)
    assert response.status_code == 503
    assert response.get_json() == {
        "success": False,
        "message": "Database connection check failed.",
        "status": "unhealthy",
        "database": "disconnected",
    }
    assert "sensitive-replica-host" not in body
    assert "sensitive-replica-host" not in caplog.text
    assert app.extensions["mongo_state"] == STATE_DISCONNECTED


def test_db_health_non_ok_ping_returns_503() -> None:
    """A ping response without ok == 1 is reported as unhealthy."""
    app = create_app("testing")
    app.config.update(
        {
            "MONGO_ENABLED": True,
            "MONGO_URI": "mongodb+srv://user:pass@cluster.example.net",
            "MONGO_DB_NAME": "fake_job_detection",
        }
    )
    mock_client = _make_mock_mongo_client({"ok": 1})

    with patch("app.extensions.MongoClient", return_value=mock_client):
        init_mongo(app)

    mock_client.admin.command.return_value = {"ok": 0}
    response = app.test_client().get("/api/health/db")

    assert response.status_code == 503
    assert response.get_json() == {
        "success": False,
        "message": "Database ping did not return an OK status.",
        "status": "unhealthy",
        "database": "disconnected",
    }


def test_close_mongo_clears_client_and_db() -> None:
    """close_mongo closes the client and resets stored extension state."""
    app = create_app("testing")
    app.config.update(
        {
            "MONGO_ENABLED": True,
            "MONGO_URI": "mongodb+srv://user:pass@cluster.example.net",
            "MONGO_DB_NAME": "fake_job_detection",
        }
    )
    mock_client = _make_mock_mongo_client({"ok": 1})

    with patch("app.extensions.MongoClient", return_value=mock_client):
        init_mongo(app)

    close_mongo(app)
    mock_client.close.assert_called_once()
    assert get_mongo_client(app) is None
    assert get_db(app) is None
    assert app.extensions["mongo_state"] == STATE_DISCONNECTED


def test_app_health_remains_ok_when_db_unavailable() -> None:
    """GET /api/health continues returning 200 even when MongoDB is unavailable."""
    app = create_app("testing")
    response = app.test_client().get("/api/health")

    assert response.status_code == 200
    assert response.get_json() == {
        "success": True,
        "message": "Backend is running successfully",
        "status": "healthy",
    }


def test_parse_timeout_ms_fallbacks() -> None:
    """Timeout parser falls back to default for missing, invalid, or non-positive values."""
    assert _parse_timeout_ms("2500", 5000) == 2500
    assert _parse_timeout_ms(None, 5000) == 5000
    assert _parse_timeout_ms("invalid", 5000) == 5000
    assert _parse_timeout_ms("0", 5000) == 5000
    assert _parse_timeout_ms("-100", 5000) == 5000
