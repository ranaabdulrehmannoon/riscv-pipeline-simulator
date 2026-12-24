"""Liveness endpoint used by the frontend connectivity check."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app import __version__
from app.core.config import Settings, get_settings
from app.models.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service liveness check")
def read_health(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> HealthResponse:
    """Report that the API process is running, its version and how many simulations it holds."""
    return HealthResponse(
        status="ok",
        service="riscv-pipeline-simulator-api",
        version=__version__,
        api_version="v1",
        environment=settings.environment,
        active_simulations=len(request.app.state.sessions),
    )
