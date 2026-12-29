"""Comprehensive isolated Pytest suite for Phase 3D.4C rate limiting.

Uses isolated in-memory MongoDB (Phase4FakeDatabase) and memory:// limiter
storage with explicit resets — never touching MongoDB Atlas or Redis.
"""

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import TestingConfig
from app.extensions import ensure_mongo_indexes, limiter
from app.services.email_service import EmailDeliveryResult, EmailService
from tests.test_reports import Phase4FakeDatabase

EXPECTED_429_BODY = {
    "success": False,
    "error": "Too Many Requests",
    "message": "Too many requests. Please try again later.",
}


class _SilentEmailService(EmailService):
    def send_password_reset_email(
        self, recipient_email: str, reset_link: str
    ) -> EmailDeliveryResult:
        del recipient_email, reset_link
        return EmailDeliveryResult(sent=True, status="sent", message="ok")


def _make_limited_app(
    fake_db: Phase4FakeDatabase,
    *,
    config_overrides: dict[str, Any] | None = None,
) -> Flask:
    prev_enabled = TestingConfig.RATELIMIT_ENABLED
    prev_overrides: dict[str, Any] = {}
    TestingConfig.RATELIMIT_ENABLED = True
    if config_overrides:
        for key, value in config_overrides.items():
            prev_overrides[key] = getattr(TestingConfig, key, None)
            setattr(TestingConfig, key, value)
    try:
        application = create_app("testing")
    finally:
        TestingConfig.RATELIMIT_ENABLED = prev_enabled
        for key, value in prev_overrides.items():
            setattr(TestingConfig, key, value)

    application.extensions["mongo_db"] = fake_db
    application.extensions["mongo_state"] = "connected"
    application.extensions["email_service"] = _SilentEmailService()
    ensure_mongo_indexes(fake_db, app=application)  # type: ignore[arg-type]

    with application.app_context():
        limiter.reset()
    return application


@pytest.fixture
def fake_db() -> Phase4FakeDatabase:
    return Phase4FakeDatabase()


@pytest.fixture(autouse=True)
def _reset_limiter_state() -> Any:
    prev_enabled = limiter.enabled
    limiter.reset()
    yield
    limiter.reset()
    limiter.enabled = prev_enabled


def _register_and_login_unthrottled(
    client: FlaskClient,
    email: str,
    full_name: str = "Rate Test User",
) -> tuple[str, dict[str, str]]:
    """Create a user and login token while temporarily bypassing limiter counts."""
    prev_enabled = limiter.enabled
    limiter.enabled = False
    try:
        reg = client.post(
            "/api/auth/register",
            json={
                "full_name": full_name,
                "email": email,
                "phone": "9876543210",
                "password": "ExamplePassword123",
            },
        )
        assert reg.status_code == 201
        user_id = reg.get_json()["data"]["user"]["id"]
        login = client.post(
            "/api/auth/login",
            json={"email": email, "password": "ExamplePassword123"},
        )
        assert login.status_code == 200
        token = login.get_json()["data"]["access_token"]
        return user_id, {"Authorization": f"Bearer {token}"}
    finally:
        limiter.enabled = prev_enabled


def test_testing_config_disables_rate_limiting_by_default() -> None:
    app = create_app("testing")
    assert app.config["RATELIMIT_ENABLED"] is False
    assert app.config["TRUSTED_PROXY_COUNT"] == 0
    assert app.config["RATE_LIMIT_AUTH_REGISTER"] == "5 per hour"
    assert app.config["RATE_LIMIT_AUTH_LOGIN"] == "10 per minute"
    assert app.config["RATE_LIMIT_AUTH_FORGOT_PASSWORD"] == "3 per hour"
    assert app.config["RATE_LIMIT_AUTH_RESET_PASSWORD"] == "5 per 15 minutes"
    assert app.config["RATE_LIMIT_AUTH_GOOGLE"] == "10 per minute"
    assert app.config["RATE_LIMIT_ANALYSES_CREATE"] == "20 per minute"
    assert app.config["RATE_LIMIT_CHANGE_PASSWORD"] == "5 per hour"
    assert app.config["RATE_LIMIT_REPORTS_CREATE"] == "10 per hour"


def test_register_limit_ips_forged_xff_and_health_exempt(
    fake_db: Phase4FakeDatabase,
) -> None:
    """Register enforces 5/hr/IP, ignores forged X-Forwarded-For, keeps /health open."""
    app = _make_limited_app(fake_db)
    client = app.test_client()

    for idx in range(5):
        resp = client.post(
            "/api/auth/register",
            json={
                "full_name": f"User {idx}",
                "email": f"u{idx}@example.com",
                "phone": "9876543210",
                "password": "ExamplePassword123",
            },
            # Forged X-Forwarded-For must be ignored when TRUSTED_PROXY_COUNT == 0.
            headers={"X-Forwarded-For": f"10.0.0.{idx + 1}"},
            environ_base={"REMOTE_ADDR": "203.0.113.10"},
        )
        assert resp.status_code == 201

    blocked = client.post(
        "/api/auth/register",
        json={
            "full_name": "User Blocked",
            "email": "blocked@example.com",
            "phone": "9876543210",
            "password": "ExamplePassword123",
        },
        headers={"X-Forwarded-For": "198.51.100.99"},
        environ_base={"REMOTE_ADDR": "203.0.113.10"},
    )
    assert blocked.status_code == 429
    assert blocked.get_json() == EXPECTED_429_BODY
    assert blocked.headers.get("Retry-After") is not None

    # Different real IP has its own bucket.
    other_ip = client.post(
        "/api/auth/register",
        json={
            "full_name": "Other IP User",
            "email": "otherip@example.com",
            "phone": "9876543210",
            "password": "ExamplePassword123",
        },
        environ_base={"REMOTE_ADDR": "203.0.113.20"},
    )
    assert other_ip.status_code == 201

    # Independent endpoint (/login) and health endpoints remain accessible.
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "u0@example.com", "password": "WrongPassword1"},
            environ_base={"REMOTE_ADDR": "203.0.113.10"},
        ).status_code
        == 401
    )
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}
    app.extensions["mongo_client"] = mock_client
    for _ in range(15):
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health/db").status_code == 200


@pytest.mark.parametrize(
    ("endpoint", "payload", "expected_ok_statuses", "limit_count"),
    [
        (
            "/api/auth/login",
            {"email": "nobody@example.com", "password": "WrongPassword1"},
            {401},
            10,
        ),
        (
            "/api/auth/forgot-password",
            {"email": "nobody@example.com"},
            {200},
            3,
        ),
        (
            "/api/auth/reset-password",
            {"token": "invalid-token", "new_password": "NewPassword123"},
            {400},
            5,
        ),
        (
            "/api/auth/google",
            {"id_token": ""},
            {400, 401, 503},
            10,
        ),
    ],
)
def test_auth_endpoints_enforce_default_ip_limits(
    fake_db: Phase4FakeDatabase,
    endpoint: str,
    payload: dict[str, Any],
    expected_ok_statuses: set[int],
    limit_count: int,
) -> None:
    app = _make_limited_app(fake_db)
    client = app.test_client()

    for _ in range(limit_count):
        resp = client.post(
            endpoint,
            json=payload,
            environ_base={"REMOTE_ADDR": "203.0.113.50"},
        )
        assert resp.status_code in expected_ok_statuses

    blocked = client.post(
        endpoint,
        json=payload,
        environ_base={"REMOTE_ADDR": "203.0.113.50"},
    )
    assert blocked.status_code == 429
    assert blocked.get_json() == EXPECTED_429_BODY
    assert blocked.headers.get("Retry-After") is not None


def test_analyses_limit_keyed_by_user_and_unauth_rejected_before_bucket(
    fake_db: Phase4FakeDatabase,
) -> None:
    app = _make_limited_app(
        fake_db,
        config_overrides={"RATE_LIMIT_ANALYSES_CREATE": "2 per minute"},
    )
    client = app.test_client()
    _ua, headers_a = _register_and_login_unthrottled(client, "ana_a@example.com")
    _ub, headers_b = _register_and_login_unthrottled(client, "ana_b@example.com")

    analysis_body = {
        "source_type": "text",
        "job_title": "Backend Engineer",
        "job_description": "Build Python APIs with Flask and automated testing.",
    }

    # Unauthenticated calls return 401 and must NOT consume User A's quota.
    for _ in range(5):
        assert (
            client.post(
                "/api/analyses",
                json=analysis_body,
                environ_base={"REMOTE_ADDR": "203.0.113.70"},
            ).status_code
            == 401
        )

    assert (
        client.post(
            "/api/analyses",
            headers=headers_a,
            json=analysis_body,
            environ_base={"REMOTE_ADDR": "203.0.113.70"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/analyses",
            headers=headers_a,
            json=analysis_body,
            environ_base={"REMOTE_ADDR": "203.0.113.70"},
        ).status_code
        == 201
    )

    blocked_a = client.post(
        "/api/analyses",
        headers=headers_a,
        json=analysis_body,
        environ_base={"REMOTE_ADDR": "203.0.113.70"},
    )
    assert blocked_a.status_code == 429
    assert blocked_a.get_json() == EXPECTED_429_BODY
    assert blocked_a.headers.get("Retry-After") is not None

    # User B on the exact same IP still has a fresh bucket.
    assert (
        client.post(
            "/api/analyses",
            headers=headers_b,
            json=analysis_body,
            environ_base={"REMOTE_ADDR": "203.0.113.70"},
        ).status_code
        == 201
    )


def test_change_password_and_reports_limits_keyed_by_user(
    fake_db: Phase4FakeDatabase,
) -> None:
    app = _make_limited_app(
        fake_db,
        config_overrides={
            "RATE_LIMIT_CHANGE_PASSWORD": "2 per hour",
            "RATE_LIMIT_REPORTS_CREATE": "2 per hour",
        },
    )
    client = app.test_client()
    _ua, headers_a = _register_and_login_unthrottled(client, "pw_a@example.com")
    _ub, headers_b = _register_and_login_unthrottled(client, "pw_b@example.com")

    # Change-password limit keyed by user ID (same IP for both users).
    bad_pw = {"current_password": "WrongPassword1", "new_password": "NewPassword456"}
    for _ in range(2):
        assert (
            client.put(
                "/api/users/change-password",
                headers=headers_a,
                json=bad_pw,
                environ_base={"REMOTE_ADDR": "203.0.113.80"},
            ).status_code
            == 401
        )
    blocked_pw = client.put(
        "/api/users/change-password",
        headers=headers_a,
        json=bad_pw,
        environ_base={"REMOTE_ADDR": "203.0.113.80"},
    )
    assert blocked_pw.status_code == 429
    assert blocked_pw.headers.get("Retry-After") is not None
    assert (
        client.put(
            "/api/users/change-password",
            headers=headers_b,
            json=bad_pw,
            environ_base={"REMOTE_ADDR": "203.0.113.80"},
        ).status_code
        == 401
    )

    # Reports limit keyed by user ID (same IP for both users).
    for idx in range(2):
        assert (
            client.post(
                "/api/reports",
                headers=headers_a,
                json={"job_title": f"Job {idx}", "reason": "Scam fee"},
                environ_base={"REMOTE_ADDR": "203.0.113.80"},
            ).status_code
            == 201
        )
    blocked_rep = client.post(
        "/api/reports",
        headers=headers_a,
        json={"job_title": "Job 3", "reason": "Scam fee"},
        environ_base={"REMOTE_ADDR": "203.0.113.80"},
    )
    assert blocked_rep.status_code == 429
    assert blocked_rep.get_json() == EXPECTED_429_BODY
    assert blocked_rep.headers.get("Retry-After") is not None
    assert (
        client.post(
            "/api/reports",
            headers=headers_b,
            json={"job_title": "User B Job", "reason": "Scam fee"},
            environ_base={"REMOTE_ADDR": "203.0.113.80"},
        ).status_code
        == 201
    )


def test_trusted_proxy_count_enables_proxy_fix_safely(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: Phase4FakeDatabase,
) -> None:
    """When TRUSTED_PROXY_COUNT=1, ProxyFix uses the rightmost proxy-supplied IP."""
    monkeypatch.setenv("SECRET_KEY", "test-proxy-secret-placeholder")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-proxy-jwt-placeholder")
    from app.config import ProductionConfig

    monkeypatch.setattr(ProductionConfig, "TRUSTED_PROXY_COUNT", 1)
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_ENABLED", True)
    monkeypatch.setattr(ProductionConfig, "RATE_LIMIT_AUTH_FORGOT_PASSWORD", "1 per hour")

    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}

    with patch("app.extensions.MongoClient", return_value=mock_client):
        prod_app = create_app("production")
    prod_app.extensions["mongo_db"] = fake_db
    prod_app.extensions["mongo_state"] = "connected"
    prod_app.extensions["email_service"] = _SilentEmailService()
    with prod_app.app_context():
        limiter.reset()

    client = prod_app.test_client()

    # Rightmost proxy-appended IP is 198.51.100.1 (leftmost spoofed value ignored).
    first = client.post(
        "/api/auth/forgot-password",
        json={"email": "nobody@example.com"},
        headers={"X-Forwarded-For": "1.1.1.1, 198.51.100.1"},
        environ_base={"REMOTE_ADDR": "10.0.0.1"},
    )
    assert first.status_code == 200

    # Changing only the spoofed leftmost entry still hits 198.51.100.1's bucket -> 429.
    spoofed = client.post(
        "/api/auth/forgot-password",
        json={"email": "nobody@example.com"},
        headers={"X-Forwarded-For": "9.9.9.9, 198.51.100.1"},
        environ_base={"REMOTE_ADDR": "10.0.0.1"},
    )
    assert spoofed.status_code == 429

    # Different real client IP behind the proxy gets its own bucket -> 200.
    second_client = client.post(
        "/api/auth/forgot-password",
        json={"email": "nobody@example.com"},
        headers={"X-Forwarded-For": "198.51.100.2"},
        environ_base={"REMOTE_ADDR": "10.0.0.1"},
    )
    assert second_client.status_code == 200


def test_production_memory_storage_logs_sanitized_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("SECRET_KEY", "test-mem-secret-placeholder")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-mem-jwt-placeholder")
    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1}

    with caplog.at_level("WARNING"), patch("app.extensions.MongoClient", return_value=mock_client):
        create_app("production")

    assert "in-memory storage in production" in caplog.text.lower()
    assert "test-mem-secret-placeholder" not in caplog.text
    assert "test-mem-jwt-placeholder" not in caplog.text
