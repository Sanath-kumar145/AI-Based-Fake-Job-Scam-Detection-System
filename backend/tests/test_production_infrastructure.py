"""Unit and startup tests for Phase 6J-18 production infrastructure."""

from unittest.mock import MagicMock, patch

import pytest

from app import create_app
from app.config import ProductionConfig


def _mock_healthy_mongo() -> MagicMock:
    client = MagicMock()
    client.admin.command.return_value = {"ok": 1}
    return client


def test_production_requires_secrets_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)

    with pytest.raises(RuntimeError, match="Missing required production secret"):
        create_app("production")


def test_production_require_redis_rejects_memory_uri(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "test-infra-secret-placeholder")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-infra-jwt-placeholder")
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_ENABLED", True)
    monkeypatch.setattr(ProductionConfig, "RATE_LIMIT_REQUIRE_REDIS", True)
    monkeypatch.setattr(ProductionConfig, "RATE_LIMIT_STORAGE_URI", "memory://")
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_STORAGE_URI", "memory://")

    with (
        patch("app.extensions.MongoClient", return_value=_mock_healthy_mongo()),
        pytest.raises(RuntimeError, match="does not use redis:// or rediss://"),
    ):
        create_app("production")


def test_production_require_redis_fails_closed_without_leaking_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_redis_url = "redis://default:SuperSecretRedisPass123@redis.internal:6379/0"
    monkeypatch.setenv("SECRET_KEY", "test-infra-secret-placeholder")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-infra-jwt-placeholder")
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_ENABLED", True)
    monkeypatch.setattr(ProductionConfig, "RATE_LIMIT_REQUIRE_REDIS", True)
    monkeypatch.setattr(ProductionConfig, "RATE_LIMIT_STORAGE_URI", secret_redis_url)
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_STORAGE_URI", secret_redis_url)

    failing_redis = MagicMock()
    failing_redis.ping.side_effect = ConnectionError(f"Failed connecting to {secret_redis_url}")

    with (
        patch("app.extensions.MongoClient", return_value=_mock_healthy_mongo()),
        patch("redis.Redis.from_url", return_value=failing_redis),
        pytest.raises(RuntimeError) as exc_info,
    ):
        create_app("production")

    message = str(exc_info.value)
    assert "unavailable (ConnectionError)" in message
    assert "SuperSecretRedisPass123" not in message
    assert "redis.internal" not in message


def test_production_require_redis_initializes_when_reachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_url = "redis://127.0.0.1:6379/0"
    monkeypatch.setenv("SECRET_KEY", "test-infra-secret-placeholder")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-infra-jwt-placeholder")
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_ENABLED", True)
    monkeypatch.setattr(ProductionConfig, "RATE_LIMIT_REQUIRE_REDIS", True)
    monkeypatch.setattr(ProductionConfig, "RATE_LIMIT_STORAGE_URI", redis_url)
    monkeypatch.setattr(ProductionConfig, "RATELIMIT_STORAGE_URI", redis_url)
    monkeypatch.setattr(ProductionConfig, "CORS_ORIGINS", ["https://app.example.test"])

    healthy_redis = MagicMock()
    healthy_redis.ping.return_value = True

    with (
        patch("app.extensions.MongoClient", return_value=_mock_healthy_mongo()),
        patch("redis.Redis.from_url", return_value=healthy_redis) as from_url_mock,
    ):
        app = create_app("production")

    from_url_mock.assert_any_call(redis_url, socket_connect_timeout=3, socket_timeout=3)
    healthy_redis.ping.assert_called_once()
    assert app.config["DEBUG"] is False
    assert app.config["TESTING"] is False
    assert app.config["RATELIMIT_STORAGE_URI"] == redis_url

    client = app.test_client()
    health = client.get("/api/health", headers={"Origin": "https://app.example.test"})
    assert health.status_code == 200
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("Access-Control-Allow-Origin") == "https://app.example.test"

    db_health = client.get("/api/health/db")
    assert db_health.status_code == 200
