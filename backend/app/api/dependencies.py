"""FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from app.services.sessions import SessionStore
from app.services.simulation_service import SimulationService


def get_simulation_service(request: Request) -> SimulationService:
    store: SessionStore = request.app.state.sessions
    return SimulationService(store)
