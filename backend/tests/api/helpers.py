"""Helpers for API tests."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

LOAD_USE = "lw x1, 0(x0)\nadd x3, x1, x4\nsub x5, x6, x7"
LOOP = "addi x1, x0, 4\nloop: addi x1, x1, -1\nbne x1, x0, loop"
MISPREDICT = "beq x0, x0, L\naddi x5, x0, 1\naddi x6, x0, 1\naddi x7, x0, 1\nL: addi x8, x0, 1"


def create(client: TestClient, source: str = LOAD_USE, **config: Any) -> dict[str, Any]:
    response = client.post("/api/simulations", json={"source": source, "config": config})
    assert response.status_code == 201, response.json()
    body: dict[str, Any] = response.json()
    return body


def sim_url(simulation_id: str, action: str = "") -> str:
    return f"/api/simulations/{simulation_id}" + (f"/{action}" if action else "")


def assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.json()
    error: dict[str, Any] = response.json()["error"]
    assert error["code"] == code
    assert isinstance(error["message"], str)
    assert error["message"]
    return error
