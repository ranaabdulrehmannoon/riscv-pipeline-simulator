"""Simulation configuration schema and its mapping to the engine configuration."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import Field

from app.models.common import RequestModel
from app.simulation.errors import ConfigurationError
from app.simulation.pipeline.config import PipelineConfig
from app.simulation.prediction.predictors import (
    OneBitState,
    PredictorKind,
    PredictorState,
    TwoBitState,
)
from app.simulation.stages import Stage

PredictorName = Literal["always_taken", "always_not_taken", "one_bit", "two_bit"]
PredictorStateName = Literal[
    "not_taken",
    "taken",
    "strongly_not_taken",
    "weakly_not_taken",
    "weakly_taken",
    "strongly_taken",
]
ResolutionStageName = Literal["ID", "EX", "MEM"]

_REGISTER_KEY = re.compile(r"x([0-9]|[12][0-9]|3[01])\Z")


class SimulationConfigModel(RequestModel):
    """Every field is optional; defaults follow SIMULATION_RULES section 1."""

    forwarding: bool = True
    predictor: PredictorName = "two_bit"
    predictor_initial_state: PredictorStateName | None = None
    predictor_index_bits: Annotated[int, Field(ge=1, le=12)] | None = None
    branch_resolution_stage: ResolutionStageName = "EX"
    max_cycles: Annotated[int, Field(ge=1, le=50_000)] = 5_000
    data_memory_size: Annotated[int, Field(ge=64, le=65_536)] = 4_096
    initial_registers: dict[str, int] = Field(
        default_factory=dict, description='Keys "x1".."x31"; values signed or unsigned 32-bit.'
    )
    initial_memory: dict[str, int] = Field(
        default_factory=dict, description='Keys are byte addresses, decimal or "0x" hex.'
    )

    def to_engine(self) -> PipelineConfig:
        """Build the engine configuration. Raises ConfigurationError on bad values."""
        return PipelineConfig(
            forwarding=self.forwarding,
            predictor=PredictorKind(self.predictor),
            predictor_initial_state=self._initial_state(),
            predictor_index_bits=self.predictor_index_bits,
            branch_resolution_stage=Stage(self.branch_resolution_stage),
            max_cycles=self.max_cycles,
            data_memory_size=self.data_memory_size,
            initial_registers=self._registers(),
            initial_memory=self._memory(),
        )

    def _initial_state(self) -> PredictorState | None:
        name = self.predictor_initial_state
        if name is None:
            return None
        if self.predictor == "one_bit":
            if name not in ("not_taken", "taken"):
                raise ConfigurationError(
                    f"'{name}' is not a 1-bit predictor state; use 'not_taken' or 'taken'."
                )
            return OneBitState(name)
        if self.predictor == "two_bit":
            if name in ("not_taken", "taken"):
                raise ConfigurationError(
                    f"'{name}' is not a 2-bit predictor state; use strongly_not_taken, "
                    "weakly_not_taken, weakly_taken or strongly_taken."
                )
            return TwoBitState(name)
        raise ConfigurationError(
            f"The {self.predictor} predictor has no state; omit predictor_initial_state."
        )

    def _registers(self) -> dict[int, int]:
        registers: dict[int, int] = {}
        for key, value in self.initial_registers.items():
            match = _REGISTER_KEY.match(key.strip().lower())
            if match is None:
                raise ConfigurationError(
                    f"Initial register key '{key}' is invalid; use 'x1' to 'x31'."
                )
            registers[int(match.group(1))] = value
        return registers

    def _memory(self) -> dict[int, int]:
        memory: dict[int, int] = {}
        for key, value in self.initial_memory.items():
            try:
                address = int(key.strip(), 0)
            except ValueError as error:
                raise ConfigurationError(
                    f"Initial memory address '{key}' is not a number (use e.g. '16' or '0x10')."
                ) from error
            memory[address] = value
        return memory


def config_model_from_engine(config: PipelineConfig) -> SimulationConfigModel:
    """The fully resolved configuration, as returned in responses."""
    state = config.predictor_initial_state
    return SimulationConfigModel(
        forwarding=config.forwarding,
        predictor=config.predictor.value,
        predictor_initial_state=state.value if state is not None else None,
        predictor_index_bits=config.predictor_index_bits,
        branch_resolution_stage=config.branch_resolution_stage.value,
        max_cycles=config.max_cycles,
        data_memory_size=config.data_memory_size,
        initial_registers={f"x{r}": v for r, v in sorted(config.initial_registers.items())},
        initial_memory={str(a): v for a, v in sorted(config.initial_memory.items())},
    )
