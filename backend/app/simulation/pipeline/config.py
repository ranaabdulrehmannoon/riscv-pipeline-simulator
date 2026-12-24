"""Pipeline configuration (SIMULATION_RULES section 1)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

from app.simulation.errors import ConfigurationError
from app.simulation.hazards.detection import RESOLUTION_STAGES
from app.simulation.prediction.predictors import (
    PredictorKind,
    PredictorState,
    validate_predictor_settings,
)
from app.simulation.stages import Stage
from app.simulation.state.memory import DEFAULT_DATA_MEMORY_SIZE

DEFAULT_MAX_CYCLES: Final = 5_000
MAX_MAX_CYCLES: Final = 50_000


@dataclass(frozen=True, slots=True)
class PipelineConfig:
    """Configuration of one pipelined simulation.

    Attributes:
        forwarding: Enable the forwarding paths (PIPELINE_DESIGN 4.4).
        predictor: Branch direction predictor used in IF.
        predictor_initial_state: State for branches not seen before; ``None``
            selects the default (1-bit: not taken, 2-bit: weakly not taken).
            Must be ``None`` for static predictors.
        predictor_index_bits: ``None`` = one entry per branch PC (no aliasing);
            ``k`` = a ``2**k``-entry table indexed by ``(pc >> 2) mod 2**k``.
        branch_resolution_stage: Stage where branches redirect fetch (ID, EX, MEM).
    """

    forwarding: bool = True
    predictor: PredictorKind = PredictorKind.TWO_BIT
    predictor_initial_state: PredictorState | None = None
    predictor_index_bits: int | None = None
    branch_resolution_stage: Stage = Stage.EX
    max_cycles: int = DEFAULT_MAX_CYCLES
    data_memory_size: int = DEFAULT_DATA_MEMORY_SIZE
    initial_registers: Mapping[int, int] = field(default_factory=lambda: MappingProxyType({}))
    initial_memory: Mapping[int, int] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        if not 1 <= self.max_cycles <= MAX_MAX_CYCLES:
            raise ConfigurationError(
                f"max_cycles must be between 1 and {MAX_MAX_CYCLES}; got {self.max_cycles}."
            )
        if self.branch_resolution_stage not in RESOLUTION_STAGES:
            raise ConfigurationError(
                "branch_resolution_stage must be ID, EX or MEM; "
                f"got {self.branch_resolution_stage}."
            )
        validate_predictor_settings(
            self.predictor, self.predictor_initial_state, self.predictor_index_bits
        )
