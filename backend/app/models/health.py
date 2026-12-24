"""Schema for ``GET /api/health``."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    """Liveness information. Reports only facts about the running process."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ok"]
    service: str
    version: str
    api_version: Literal["v1"]
    environment: Literal["development", "test", "production"]
    active_simulations: int
