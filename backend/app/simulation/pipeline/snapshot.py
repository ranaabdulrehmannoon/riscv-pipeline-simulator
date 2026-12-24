"""Immutable per-cycle snapshots and per-instruction timelines (SYSTEM_ARCHITECTURE section 5)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from app.simulation.assembler.program import Instruction
from app.simulation.pipeline.events import PipelineEvent
from app.simulation.pipeline.latches import BubbleReason, IfIdLatch, PipelineLatches
from app.simulation.prediction.predictors import PredictorSnapshot
from app.simulation.stages import STAGES, Stage


class PipelineStatus(StrEnum):
    READY = "ready"
    RUNNING = "running"
    DRAINING = "draining"  # nothing left to fetch on the current path; in-flight work completing
    HALTED = "halted"
    FAULTED = "faulted"
    LIMIT_EXCEEDED = "limit_exceeded"

    @property
    def is_terminal(self) -> bool:
        return self in (
            PipelineStatus.HALTED,
            PipelineStatus.FAULTED,
            PipelineStatus.LIMIT_EXCEEDED,
        )


class SlotKind(StrEnum):
    INSTRUCTION = "instruction"
    BUBBLE = "bubble"
    EMPTY = "empty"


class SlotStatus(StrEnum):
    NORMAL = "normal"
    STALLED = "stalled"  # held in place by the hazard detection unit this cycle
    SQUASHED = "squashed"  # occupies the stage this cycle and is flushed at its end


@dataclass(frozen=True, slots=True)
class StageView:
    """What one stage is working on during a cycle."""

    stage: Stage
    kind: SlotKind
    seq: int | None = None
    instruction: Instruction | None = None
    status: SlotStatus | None = None
    bubble_reason: BubbleReason | None = None
    speculative: bool = False  # fetched past a branch that has not resolved yet

    @property
    def text(self) -> str | None:
        return self.instruction.text if self.instruction is not None else None


@dataclass(frozen=True, slots=True)
class CycleSnapshot:
    """Complete, immutable state of one cycle (PIPELINE_DESIGN section 2).

    ``stages`` describe occupancy *during* the cycle; ``latches``, ``registers``
    and ``memory`` are the values *at the end* of the cycle. Snapshot 0 is the
    reset state.
    """

    cycle: int
    fetch_pc: int  # PC used by IF during this cycle
    next_pc: int  # PC latched at the end of the cycle
    stages: tuple[StageView, ...]
    latches: PipelineLatches
    registers: tuple[int, ...]
    memory: Mapping[int, int]
    events: tuple[PipelineEvent, ...]
    status: PipelineStatus
    predictor: PredictorSnapshot  # predictor table at the end of the cycle
    held_fetch: IfIdLatch | None = None  # instruction kept in IF by a stall this cycle

    def stage(self, stage: Stage) -> StageView:
        return self.stages[stage.position]

    def events_of(self, event_type: type[PipelineEvent]) -> tuple[PipelineEvent, ...]:
        return tuple(e for e in self.events if isinstance(e, event_type))


def empty_stages() -> tuple[StageView, ...]:
    return tuple(StageView(stage, SlotKind.EMPTY) for stage in STAGES)


class Fate(StrEnum):
    IN_FLIGHT = "in_flight"
    RETIRED = "retired"
    SQUASHED = "squashed"


@dataclass(frozen=True, slots=True)
class StageVisit:
    cycle: int
    stage: Stage
    status: SlotStatus


@dataclass(frozen=True, slots=True)
class InstructionTimeline:
    """Life of one dynamic instruction, for the pipeline diagram."""

    seq: int
    instruction: Instruction
    fetch_cycle: int
    fate: Fate
    end_cycle: int | None  # retire or squash cycle
    visits: tuple[StageVisit, ...]
    squashed_by: int | None = None  # seq of the mispredicted branch that squashed it
