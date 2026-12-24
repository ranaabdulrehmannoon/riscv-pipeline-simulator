"""Typed micro-architectural events (SYSTEM_ARCHITECTURE section 4.5).

Every observable action in a cycle is recorded as one immutable event with a
``message`` written from the event's own data. Statistics are folds over these
events, so the visualisation, the numbers and the text cannot disagree.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Final

from app.simulation.hazards.detection import DependencyKind, Resolution, StallReason
from app.simulation.hazards.forwarding import ForwardPath
from app.simulation.prediction.predictors import PredictorKind, PredictorState
from app.simulation.stages import Stage
from app.simulation.state.memory import MemoryFaultKind

HELD_ON_STALL: Final = ("PC", "IF/ID")
BUBBLE_ON_STALL: Final = "ID/EX"


@dataclass(frozen=True, slots=True)
class FetchEvent:
    type: ClassVar[str] = "fetch"
    cycle: int
    seq: int
    pc: int
    instruction_id: int
    message: str


@dataclass(frozen=True, slots=True)
class HazardEvent:
    """A RAW dependency detected in ID and how it will be resolved."""

    type: ClassVar[str] = "hazard"
    cycle: int
    kind: DependencyKind
    consumer_seq: int
    producer_seq: int
    registers: tuple[int, ...]
    producer_stage: Stage
    resolution: Resolution
    forward_path: ForwardPath | None
    message: str


@dataclass(frozen=True, slots=True)
class StallEvent:
    type: ClassVar[str] = "stall"
    cycle: int
    consumer_seq: int
    producer_seq: int
    registers: tuple[int, ...]
    producer_stage: Stage
    producer_is_load: bool
    reason: StallReason
    remaining_cycles: int
    held_seqs: tuple[int, ...]  # instructions frozen in ID and IF
    held_registers: tuple[str, ...]
    bubble_inserted_into: str
    message: str


@dataclass(frozen=True, slots=True)
class ForwardEvent:
    type: ClassVar[str] = "forward"
    cycle: int
    consumer_seq: int
    producer_seq: int
    register: int
    operand: str  # "rs1" or "rs2"
    value: int
    path: ForwardPath
    message: str


@dataclass(frozen=True, slots=True)
class BranchPredictedEvent:
    """IF recognised a branch, computed its target and asked the predictor."""

    type: ClassVar[str] = "branch_predicted"
    cycle: int
    seq: int
    pc: int
    predictor: PredictorKind
    state: PredictorState | None  # predictor entry read for this prediction
    seen: bool  # False: first encounter, the initial state was used
    predicted_taken: bool
    target_pc: int
    predicted_next_pc: int
    message: str


@dataclass(frozen=True, slots=True)
class BranchResolvedEvent:
    """Complete history of one branch: prediction, outcome and recovery."""

    type: ClassVar[str] = "branch_resolved"
    cycle: int
    seq: int
    pc: int
    stage: Stage
    predictor: PredictorKind
    fetch_cycle: int
    state_at_prediction: PredictorState | None
    predicted_taken: bool
    predicted_next_pc: int
    actual_taken: bool
    correct: bool  # direction prediction was right
    target_pc: int
    actual_next_pc: int
    redirected: bool  # predicted_next_pc != actual_next_pc -> flush and refetch
    recovery_pc: int | None
    recovery_cycle: int | None
    flushed_seqs: tuple[int, ...]
    state_before_update: PredictorState | None
    state_after_update: PredictorState | None
    lhs: int
    rhs: int
    message: str


@dataclass(frozen=True, slots=True)
class FlushEvent:
    type: ClassVar[str] = "flush"
    cycle: int
    branch_seq: int
    resolution_stage: Stage
    squashed_seqs: tuple[int, ...]
    flushed_stages: tuple[Stage, ...]
    redirect_pc: int
    recovery_cycle: int
    message: str


@dataclass(frozen=True, slots=True)
class RegisterWriteEvent:
    type: ClassVar[str] = "register_write"
    cycle: int
    seq: int
    register: int
    old: int
    new: int
    discarded: bool
    message: str


@dataclass(frozen=True, slots=True)
class MemoryReadEvent:
    type: ClassVar[str] = "memory_read"
    cycle: int
    seq: int
    address: int
    value: int
    message: str


@dataclass(frozen=True, slots=True)
class MemoryWriteEvent:
    type: ClassVar[str] = "memory_write"
    cycle: int
    seq: int
    address: int
    old: int
    new: int
    message: str


@dataclass(frozen=True, slots=True)
class RetireEvent:
    type: ClassVar[str] = "retire"
    cycle: int
    seq: int
    instruction_id: int
    message: str


@dataclass(frozen=True, slots=True)
class FaultEvent:
    type: ClassVar[str] = "fault"
    cycle: int
    seq: int
    kind: MemoryFaultKind
    address: int
    message: str


@dataclass(frozen=True, slots=True)
class HaltEvent:
    type: ClassVar[str] = "halt"
    cycle: int
    total_cycles: int
    message: str


PipelineEvent = (
    FetchEvent
    | HazardEvent
    | StallEvent
    | ForwardEvent
    | BranchPredictedEvent
    | BranchResolvedEvent
    | FlushEvent
    | RegisterWriteEvent
    | MemoryReadEvent
    | MemoryWriteEvent
    | RetireEvent
    | FaultEvent
    | HaltEvent
)
