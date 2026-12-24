"""Error envelope, configuration validation, sessions, logging headers and OpenAPI."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.sessions import SessionStore
from app.services.simulation_service import SimulationService
from app.simulation.assembler import assemble
from app.simulation.pipeline import PipelineConfig
from tests.api.helpers import LOAD_USE, assert_error, create, sim_url

# ---------------------------------------------------------------- invalid assembly / config


def test_invalid_assembly_returns_diagnostics(client: TestClient) -> None:
    response = client.post("/api/simulations", json={"source": "add x1, x2\nmul x1, x2, x3"})

    error = assert_error(response, 422, "assembly_error")
    assert error["message"] == "The program contains 2 errors."
    assert [(d["line"], d["code"]) for d in error["diagnostics"]] == [
        (1, "operand_count"),
        (2, "unknown_mnemonic"),
    ]


@pytest.mark.parametrize(
    "config",
    [
        {"predictor": "two_bit", "predictor_initial_state": "taken"},
        {"predictor": "one_bit", "predictor_initial_state": "weakly_taken"},
        {"predictor": "always_taken", "predictor_initial_state": "taken"},
        {"predictor": "always_not_taken", "predictor_index_bits": 4},
        {"initial_registers": {"x0": 1}},
        {"initial_registers": {"r5": 1}},
        {"initial_registers": {"x1": 2**32}},
        {"initial_memory": {"abc": 1}},
        {"initial_memory": {"3": 1}},
        {"initial_memory": {"4096": 1}},
        {"data_memory_size": 100 + 2},
    ],
)
def test_invalid_configuration_is_400(client: TestClient, config: dict[str, Any]) -> None:
    response = client.post("/api/simulations", json={"source": LOAD_USE, "config": config})

    assert_error(response, 400, "invalid_config")


@pytest.mark.parametrize(
    "config",
    [
        {"predictor": "gshare"},
        {"branch_resolution_stage": "WB"},
        {"max_cycles": 0},
        {"max_cycles": 50_001},
        {"predictor_index_bits": 13},
        {"forwarding": "maybe"},
        {"unknown_option": True},
    ],
)
def test_schema_violations_are_422(client: TestClient, config: dict[str, Any]) -> None:
    response = client.post("/api/simulations", json={"source": LOAD_USE, "config": config})

    error = assert_error(response, 422, "validation_error")
    assert error["details"]


def test_malformed_json_is_422(client: TestClient) -> None:
    response = client.post(
        "/api/simulations", content=b"{not json", headers={"Content-Type": "application/json"}
    )

    assert_error(response, 422, "validation_error")


def test_unknown_route_and_wrong_method_use_envelope(client: TestClient) -> None:
    assert_error(client.get("/api/nope"), 404, "not_found")
    assert_error(client.get("/api/simulations/compare"), 405, "method_not_allowed")


def test_internal_errors_are_logged_and_wrapped(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(*_: object, **__: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(SimulationService, "state", explode)
    with TestClient(create_app(test_settings), raise_server_exceptions=False) as client:
        sid = create(client)["simulation_id"]
        response = client.get(sim_url(sid, "state"))

    error = assert_error(response, 500, "internal_error")
    assert "boom" not in error["message"]  # no internals leak to the client
    assert any("Unhandled error" in record.message for record in caplog.records)


# ---------------------------------------------------------------- sessions


def test_health_reports_active_simulations(client: TestClient) -> None:
    assert client.get("/api/health").json()["active_simulations"] == 0
    create(client)
    create(client)

    assert client.get("/api/health").json()["active_simulations"] == 2


@pytest.fixture
def small_client() -> Iterator[TestClient]:
    settings = Settings(environment="test", max_sessions=2, session_ttl_seconds=10)
    with TestClient(create_app(settings)) as client:
        yield client


def test_least_recently_used_session_is_evicted(small_client: TestClient) -> None:
    first = create(small_client)["simulation_id"]
    second = create(small_client)["simulation_id"]
    small_client.get(sim_url(first, "state"))  # touch: 'second' becomes least recently used

    third = create(small_client)["simulation_id"]

    assert small_client.get(sim_url(first, "state")).status_code == 200
    assert small_client.get(sim_url(third, "state")).status_code == 200
    assert_error(small_client.get(sim_url(second, "state")), 404, "session_not_found")


def test_idle_sessions_expire() -> None:
    now = [1000.0]
    store = SessionStore(max_sessions=5, ttl_seconds=60, clock=lambda: now[0])
    session = store.create(assemble("addi x1, x0, 1"), PipelineConfig())

    now[0] += 59
    assert store.get(session.id) is session  # access refreshes the idle timer
    now[0] += 59
    assert store.get(session.id) is session
    now[0] += 61
    with pytest.raises(Exception, match="does not exist or has expired"):
        store.get(session.id)
    assert len(store) == 0


# ---------------------------------------------------------------- infrastructure


def test_request_id_header(client: TestClient) -> None:
    generated = client.get("/api/health")
    echoed = client.get("/api/health", headers={"X-Request-ID": "abc123"})

    assert len(generated.headers["X-Request-ID"]) == 12
    assert echoed.headers["X-Request-ID"] == "abc123"


def test_requests_are_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("INFO", logger="app.requests"):
        client.get("/api/health")

    assert any("GET /api/health -> 200" in record.message for record in caplog.records)


def test_cors_preflight_for_simulation_endpoint(client: TestClient) -> None:
    response = client.options(
        "/api/simulations",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_openapi_documents_every_endpoint(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    expected = {
        "/api/health": {"get"},
        "/api/assembly/validate": {"post"},
        "/api/simulations": {"post"},
        "/api/simulations/compare": {"post"},
        "/api/simulations/{simulation_id}": {"delete"},
        "/api/simulations/{simulation_id}/step": {"post"},
        "/api/simulations/{simulation_id}/run": {"post"},
        "/api/simulations/{simulation_id}/pause": {"post"},
        "/api/simulations/{simulation_id}/reset": {"post"},
        "/api/simulations/{simulation_id}/rewind": {"post"},
        "/api/simulations/{simulation_id}/state": {"get"},
        "/api/simulations/{simulation_id}/history": {"get"},
        "/api/simulations/{simulation_id}/history/{cycle}": {"get"},
        "/api/simulations/{simulation_id}/metrics": {"get"},
        "/api/simulations/{simulation_id}/timeline": {"get"},
    }
    assert {path: set(ops) for path, ops in paths.items()} == expected
