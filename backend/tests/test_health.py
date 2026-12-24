"""Tests for the health endpoint and application wiring."""

import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.core.config import Settings


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "riscv-pipeline-simulator-api",
        "version": __version__,
        "api_version": "v1",
        "environment": "test",
        "active_simulations": 0,
    }


def test_health_allows_configured_cors_origin(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "http://localhost:5173"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_health_rejects_unconfigured_cors_origin(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "http://evil.example"})

    assert "access-control-allow-origin" not in response.headers


def test_unknown_route_returns_404(client: TestClient) -> None:
    assert client.get("/api/does-not-exist").status_code == 404


def test_openapi_schema_lists_health(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()

    assert "/api/health" in schema["paths"]


def test_settings_parse_comma_separated_origins() -> None:
    settings = Settings(cors_origins="http://a.test, http://b.test ,")

    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_settings_read_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RISCV_SIM_ENVIRONMENT", "production")
    monkeypatch.setenv("RISCV_SIM_LOG_LEVEL", "WARNING")

    settings = Settings()

    assert settings.environment == "production"
    assert settings.log_level == "WARNING"
