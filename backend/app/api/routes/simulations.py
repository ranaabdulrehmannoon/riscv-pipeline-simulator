"""Simulation lifecycle, execution and inspection endpoints."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query, Response, status

from app.api.dependencies import get_simulation_service
from app.models.common import ErrorResponse
from app.models.simulation import (
    CompareRequest,
    CompareResponse,
    CreateSimulationRequest,
    ExecutionResponse,
    HistoryResponse,
    MetricsResponse,
    RewindRequest,
    RunRequest,
    SimulationCreatedResponse,
    SimulationStateResponse,
    SnapshotModel,
    StepRequest,
    TimelineResponse,
)
from app.services.simulation_service import SimulationService

Service = Annotated[SimulationService, Depends(get_simulation_service)]

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Unknown or expired simulation"}
}
_FINISHED: dict[int | str, dict[str, Any]] = {
    409: {"model": ErrorResponse, "description": "Simulation already finished"}
}
_BAD_CYCLE: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Cycle outside the history"}
}
_INVALID: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Invalid configuration"},
    422: {"model": ErrorResponse, "description": "Invalid assembly or request"},
}

router = APIRouter(prefix="/simulations", tags=["simulations"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=SimulationCreatedResponse,
    responses=_INVALID,
    summary="Create a simulation (at cycle 0)",
)
def create_simulation(
    request: CreateSimulationRequest, service: Service
) -> SimulationCreatedResponse:
    return service.create(request.source, request.config)


@router.post(
    "/compare",
    response_model=CompareResponse,
    responses=_INVALID,
    summary="Run one program under several configurations",
)
def compare(request: CompareRequest, service: Service) -> CompareResponse:
    return service.compare(request)


@router.post(
    "/{simulation_id}/step",
    response_model=ExecutionResponse,
    responses={**_NOT_FOUND, **_FINISHED},
    summary="Execute one clock cycle (or a few)",
)
def step(
    simulation_id: str,
    service: Service,
    request: Annotated[StepRequest | None, Body()] = None,
) -> ExecutionResponse:
    return service.step(simulation_id, (request or StepRequest()).cycles)


@router.post(
    "/{simulation_id}/run",
    response_model=ExecutionResponse,
    responses={**_NOT_FOUND, **_FINISHED},
    summary="Run until the simulation ends or a cycle budget is used",
)
def run(
    simulation_id: str,
    service: Service,
    request: Annotated[RunRequest | None, Body()] = None,
) -> ExecutionResponse:
    return service.run(simulation_id, (request or RunRequest()).max_cycles)


@router.post(
    "/{simulation_id}/pause",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**_NOT_FOUND, 409: {"model": ErrorResponse, "description": "No active run"}},
    summary="Pause an asynchronous run (runs are synchronous: always 409)",
)
def pause(simulation_id: str, service: Service) -> Response:
    service.pause(simulation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)  # pragma: no cover


@router.post(
    "/{simulation_id}/reset",
    response_model=SimulationStateResponse,
    responses=_NOT_FOUND,
    summary="Reset to cycle 0",
)
def reset(simulation_id: str, service: Service) -> SimulationStateResponse:
    return service.reset(simulation_id)


@router.post(
    "/{simulation_id}/rewind",
    response_model=SimulationStateResponse,
    responses={**_NOT_FOUND, **_BAD_CYCLE},
    summary="Restore the processor to an earlier cycle",
)
def rewind(simulation_id: str, request: RewindRequest, service: Service) -> SimulationStateResponse:
    return service.rewind(simulation_id, request.cycle, request.steps)


@router.get(
    "/{simulation_id}/state",
    response_model=SimulationStateResponse,
    responses=_NOT_FOUND,
    summary="Current processor state",
)
def get_state(simulation_id: str, service: Service) -> SimulationStateResponse:
    return service.state(simulation_id)


@router.get(
    "/{simulation_id}/history",
    response_model=HistoryResponse,
    responses={**_NOT_FOUND, **_BAD_CYCLE},
    summary="Recorded cycle snapshots (paged, at most 100 per request)",
)
def get_history(
    simulation_id: str,
    service: Service,
    start: Annotated[int, Query(ge=0)] = 0,
    end: Annotated[int | None, Query(ge=0)] = None,
) -> HistoryResponse:
    return service.history(simulation_id, start, end)


@router.get(
    "/{simulation_id}/history/{cycle}",
    response_model=SnapshotModel,
    responses={**_NOT_FOUND, **_BAD_CYCLE},
    summary="One recorded cycle snapshot (does not change the simulation)",
)
def get_history_cycle(simulation_id: str, cycle: int, service: Service) -> SnapshotModel:
    return service.history_cycle(simulation_id, cycle)


@router.get(
    "/{simulation_id}/metrics",
    response_model=MetricsResponse,
    responses=_NOT_FOUND,
    summary="Performance metrics up to the current cycle",
)
def get_metrics(simulation_id: str, service: Service) -> MetricsResponse:
    return service.metrics(simulation_id)


@router.get(
    "/{simulation_id}/timeline",
    response_model=TimelineResponse,
    responses={**_NOT_FOUND, **_BAD_CYCLE},
    summary="Per-instruction pipeline diagram data, ghost instructions and branch history",
)
def get_timeline(
    simulation_id: str,
    service: Service,
    from_cycle: Annotated[int | None, Query(ge=0)] = None,
    to_cycle: Annotated[int | None, Query(ge=0)] = None,
) -> TimelineResponse:
    """Without a window, the whole run. With ``from_cycle``/``to_cycle``, only the
    instructions that occupy a stage in that window and the branches resolved in
    it, so a long run's diagram can be drawn without transferring everything."""
    return service.timeline(simulation_id, from_cycle, to_cycle)


@router.delete(
    "/{simulation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_NOT_FOUND,
    summary="Delete a simulation",
)
def delete_simulation(simulation_id: str, service: Service) -> Response:
    service.delete(simulation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
