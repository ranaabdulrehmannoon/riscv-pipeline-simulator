"""Simulation request and response schemas."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.models.assembly import ProgramModel, Source
from app.models.common import ApiModel, MemoryWordModel, RequestModel
from app.models.config import SimulationConfigModel
from app.models.events import BranchResolvedEventModel, EventModel, StageName

MAX_STEP_CYCLES = 1_000
MAX_HISTORY_PAGE = 100
MAX_COMPARE_CONFIGS = 12

SimulationStatusName = Literal[
    "ready", "running", "draining", "halted", "faulted", "limit_exceeded"
]


# ---------------------------------------------------------------- requests


class CreateSimulationRequest(RequestModel):
    source: Source
    config: SimulationConfigModel = Field(default_factory=SimulationConfigModel)


class StepRequest(RequestModel):
    cycles: Annotated[int, Field(ge=1, le=MAX_STEP_CYCLES)] = 1


class RunRequest(RequestModel):
    max_cycles: Annotated[int, Field(ge=1, le=50_000)] | None = Field(
        default=None,
        description="Run at most this many more cycles; omit to run until the simulation ends "
        "(halt, fault or the configured cycle limit).",
    )


class RewindRequest(RequestModel):
    """Give exactly one of ``cycle`` (absolute) or ``steps`` (cycles back from now)."""

    cycle: Annotated[int, Field(ge=0)] | None = None
    steps: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.cycle is None) == (self.steps is None):
            raise ValueError("Provide exactly one of 'cycle' or 'steps'.")
        return self


class LabeledConfig(RequestModel):
    label: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    config: SimulationConfigModel = Field(default_factory=SimulationConfigModel)


class CompareRequest(RequestModel):
    source: Source
    configs: Annotated[list[LabeledConfig], Field(min_length=1, max_length=MAX_COMPARE_CONFIGS)]


# ---------------------------------------------------------------- snapshot


class StageViewModel(ApiModel):
    stage: StageName
    kind: Literal["instruction", "bubble", "empty"]
    seq: int | None
    instruction_id: int | None
    pc: int | None
    text: str | None
    status: Literal["normal", "stalled", "squashed"] | None
    bubble_reason: Literal["stall", "flush"] | None
    speculative: bool


class PipelineRegisterModel(ApiModel):
    kind: Literal["instruction", "bubble", "empty"]
    seq: int | None = None
    instruction_id: int | None = None
    text: str | None = None
    bubble_reason: Literal["stall", "flush"] | None = None
    cause_seq: int | None = None
    fields: dict[str, int | bool | None] = Field(default_factory=dict)


class PipelineRegistersModel(ApiModel):
    if_id: PipelineRegisterModel
    id_ex: PipelineRegisterModel
    ex_mem: PipelineRegisterModel
    mem_wb: PipelineRegisterModel


class PredictorEntryModel(ApiModel):
    index: int
    state: str
    pcs: list[int]


class PredictorModel(ApiModel):
    kind: str
    initial_state: str | None
    index_bits: int | None
    entries: list[PredictorEntryModel]


class SnapshotModel(ApiModel):
    """State during cycle ``cycle`` (stages, events) and at its end (everything else)."""

    cycle: int
    status: SimulationStatusName
    fetch_pc: int
    next_pc: int
    stages: list[StageViewModel]
    pipeline_registers: PipelineRegistersModel
    held_fetch_seq: int | None
    registers: list[int]
    memory: list[MemoryWordModel]
    predictor: PredictorModel
    events: list[EventModel]


# ---------------------------------------------------------------- metrics


class MetricsModel(ApiModel):
    """SIMULATION_RULES section 9, folded from the recorded events."""

    total_cycles: int
    retired_instructions: int
    cpi: float | None
    ipc: float | None
    steady_state_cpi: float | None
    data_hazard_stalls: int
    load_use_stalls: int
    wrong_path_stalls: int
    control_hazard_stalls: int
    branch_recovery_cycles: int
    bubble_count: int
    branch_count: int
    taken_branches: int
    correct_predictions: int
    incorrect_predictions: int
    prediction_accuracy: float | None
    redirects: int
    wrong_path_instructions_squashed: int
    forwards_ex_mem_to_ex: int
    forwards_mem_wb_to_ex: int
    forwards_ex_mem_to_id: int
    partial: bool


# ---------------------------------------------------------------- responses


class HistoryRangeModel(ApiModel):
    first_cycle: int
    last_cycle: int


class SimulationStateResponse(ApiModel):
    simulation_id: str
    status: SimulationStatusName
    cycle: int
    finished: bool
    config: SimulationConfigModel
    history: HistoryRangeModel
    snapshot: SnapshotModel
    metrics: MetricsModel
    reference_match: bool | None = Field(
        description="Final architectural state equals the reference interpreter's; null until "
        "the simulation halts or faults."
    )


class SimulationCreatedResponse(ApiModel):
    simulation_id: str
    program: ProgramModel
    state: SimulationStateResponse


class ExecutionResponse(ApiModel):
    """Result of step/run: the new state and how far execution went."""

    cycles_executed: int
    stop_reason: Literal["halted", "faulted", "limit_exceeded", "cycle_budget"]
    state: SimulationStateResponse


class HistoryResponse(ApiModel):
    simulation_id: str
    first_cycle: int
    last_cycle: int
    retire_cycles: list[int]
    start: int
    end: int
    next_start: int | None
    snapshots: list[SnapshotModel]


class MetricsResponse(ApiModel):
    simulation_id: str
    cycle: int
    status: SimulationStatusName
    metrics: MetricsModel


class StageVisitModel(ApiModel):
    cycle: int
    stage: StageName
    status: Literal["normal", "stalled", "squashed"]


class TimelineEntryModel(ApiModel):
    seq: int
    instruction_id: int
    pc: int
    text: str
    fate: Literal["in_flight", "retired", "squashed"]
    fetch_cycle: int
    end_cycle: int | None
    squashed_by: int | None
    visits: list[StageVisitModel]


class GhostInstructionModel(ApiModel):
    seq: int
    instruction_id: int
    text: str
    pc: int
    squashed_by_seq: int
    squashed_by_pc: int
    squashed_by_text: str
    fetch_cycle: int
    squash_cycle: int
    squashed_in_stage: StageName
    status: Literal["squashed"]
    visits: list[StageVisitModel]


class TimelineResponse(ApiModel):
    simulation_id: str
    cycle: int
    # The requested window (clamped to the history), or null for the whole run.
    from_cycle: int | None = None
    to_cycle: int | None = None
    instructions: list[TimelineEntryModel]
    ghosts: list[GhostInstructionModel]
    branches: list[BranchResolvedEventModel]


class CompareResultModel(ApiModel):
    label: str
    config: SimulationConfigModel
    status: SimulationStatusName
    total_cycles: int
    metrics: MetricsModel
    registers: list[int]
    memory: list[MemoryWordModel]
    reference_match: bool | None


class CompareResponse(ApiModel):
    program: ProgramModel
    results: list[CompareResultModel]
