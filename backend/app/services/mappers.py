"""Convert immutable engine results into API models.

Only copies of engine data leave this module; no mutable engine object is
ever exposed through the API.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from enum import Enum
from typing import Any

from pydantic import TypeAdapter

from app.models.assembly import InstructionModel, ProgramModel
from app.models.common import DiagnosticModel, MemoryWordModel
from app.models.events import BranchResolvedEventModel, EventModel
from app.models.simulation import (
    GhostInstructionModel,
    MetricsModel,
    PipelineRegisterModel,
    PipelineRegistersModel,
    PredictorEntryModel,
    PredictorModel,
    SnapshotModel,
    StageViewModel,
    StageVisitModel,
    TimelineEntryModel,
)
from app.simulation.assembler.diagnostics import Diagnostic
from app.simulation.assembler.program import Instruction, Program
from app.simulation.pipeline.events import BranchResolvedEvent, PipelineEvent
from app.simulation.pipeline.latches import (
    Bubble,
    ExMemLatch,
    IdExLatch,
    IfIdLatch,
    MemWbLatch,
)
from app.simulation.pipeline.result import GhostInstruction, PipelineStats
from app.simulation.pipeline.snapshot import (
    CycleSnapshot,
    InstructionTimeline,
    PipelineStatus,
    StageView,
    StageVisit,
)
from app.simulation.prediction.predictors import PredictorSnapshot

_EVENT_ADAPTER: TypeAdapter[EventModel] = TypeAdapter(EventModel)


def _plain(value: Any) -> Any:
    """Enums -> their values, tuples -> lists, recursively (JSON-ready)."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple | list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def instruction_model(instruction: Instruction) -> InstructionModel:
    return InstructionModel(
        id=instruction.id,
        pc=instruction.pc,
        opcode=instruction.opcode.value,
        format=instruction.format.value,
        rd=instruction.rd,
        rs1=instruction.rs1,
        rs2=instruction.rs2,
        imm=instruction.imm,
        target_label=instruction.target_label,
        target_pc=instruction.target_pc,
        text=instruction.text,
        source_text=instruction.source_text,
        line=instruction.line,
    )


def program_model(program: Program) -> ProgramModel:
    return ProgramModel(
        instructions=[instruction_model(i) for i in program.instructions],
        labels=dict(program.labels),
        end_pc=program.end_pc,
    )


def diagnostic_model(diagnostic: Diagnostic) -> DiagnosticModel:
    return DiagnosticModel(
        line=diagnostic.line,
        column=diagnostic.column,
        end_column=diagnostic.end_column,
        severity=diagnostic.severity,
        code=diagnostic.code.value,
        message=diagnostic.message,
    )


def memory_words(memory: Mapping[int, int]) -> list[MemoryWordModel]:
    return [MemoryWordModel(address=a, value=v) for a, v in sorted(memory.items())]


def event_model(event: PipelineEvent) -> EventModel:
    data = {field.name: _plain(getattr(event, field.name)) for field in dataclasses.fields(event)}
    data["explanation"] = data.pop("message")
    data["type"] = event.type
    return _EVENT_ADAPTER.validate_python(data)


def branch_model(event: BranchResolvedEvent) -> BranchResolvedEventModel:
    model = event_model(event)
    if not isinstance(model, BranchResolvedEventModel):  # pragma: no cover - by construction
        raise TypeError("expected a branch_resolved event")
    return model


def _stage_view(view: StageView) -> StageViewModel:
    instruction = view.instruction
    return StageViewModel(
        stage=view.stage.value,
        kind=view.kind.value,
        seq=view.seq,
        instruction_id=instruction.id if instruction is not None else None,
        pc=instruction.pc if instruction is not None else None,
        text=view.text,
        status=view.status.value if view.status is not None else None,
        bubble_reason=view.bubble_reason.value if view.bubble_reason is not None else None,
        speculative=view.speculative,
    )


def _register(
    slot: IfIdLatch | IdExLatch | ExMemLatch | MemWbLatch | Bubble | None,
) -> PipelineRegisterModel:
    if slot is None:
        return PipelineRegisterModel(kind="empty")
    if isinstance(slot, Bubble):
        return PipelineRegisterModel(
            kind="bubble", bubble_reason=slot.reason.value, cause_seq=slot.cause_seq
        )
    fields: dict[str, int | bool | None]
    if isinstance(slot, IfIdLatch):
        fields = {
            "pc": slot.pc,
            "predicted_next_pc": slot.predicted_next_pc,
            "predicted_taken": slot.predicted_taken,
        }
    elif isinstance(slot, IdExLatch):
        fields = {
            "rs1_value": slot.rs1_value,
            "rs2_value": slot.rs2_value,
            "branch_taken": slot.branch_taken,
        }
    elif isinstance(slot, ExMemLatch):
        fields = {
            "alu_result": slot.alu_result,
            "store_value": slot.store_value,
            "branch_taken": slot.branch_taken,
        }
    else:
        fields = {"value": slot.value}
    return PipelineRegisterModel(
        kind="instruction",
        seq=slot.seq,
        instruction_id=slot.instruction.id,
        text=slot.instruction.text,
        fields=fields,
    )


def predictor_model(snapshot: PredictorSnapshot) -> PredictorModel:
    initial = snapshot.initial_state
    return PredictorModel(
        kind=snapshot.kind.value,
        initial_state=initial.value if initial is not None else None,
        index_bits=snapshot.index_bits,
        entries=[
            PredictorEntryModel(index=e.index, state=e.state.value, pcs=list(e.pcs))
            for e in snapshot.entries
        ],
    )


def snapshot_model(snapshot: CycleSnapshot) -> SnapshotModel:
    latches = snapshot.latches
    return SnapshotModel(
        cycle=snapshot.cycle,
        status=snapshot.status.value,
        fetch_pc=snapshot.fetch_pc,
        next_pc=snapshot.next_pc,
        stages=[_stage_view(v) for v in snapshot.stages],
        pipeline_registers=PipelineRegistersModel(
            if_id=_register(latches.if_id),
            id_ex=_register(latches.id_ex),
            ex_mem=_register(latches.ex_mem),
            mem_wb=_register(latches.mem_wb),
        ),
        held_fetch_seq=snapshot.held_fetch.seq if snapshot.held_fetch is not None else None,
        registers=list(snapshot.registers),
        memory=memory_words(snapshot.memory),
        predictor=predictor_model(snapshot.predictor),
        events=[event_model(e) for e in snapshot.events],
    )


def metrics_model(stats: PipelineStats, status: PipelineStatus) -> MetricsModel:
    return MetricsModel(
        total_cycles=stats.total_cycles,
        retired_instructions=stats.retired,
        cpi=stats.cpi,
        ipc=stats.ipc,
        steady_state_cpi=stats.steady_state_cpi,
        data_hazard_stalls=stats.stall_cycles,
        load_use_stalls=stats.load_use_stall_cycles,
        wrong_path_stalls=stats.wrong_path_stall_cycles,
        control_hazard_stalls=stats.control_stall_cycles,
        branch_recovery_cycles=stats.branch_recovery_cycles,
        bubble_count=stats.bubble_count,
        branch_count=stats.branches,
        taken_branches=stats.taken_branches,
        correct_predictions=stats.correct_predictions,
        incorrect_predictions=stats.incorrect_predictions,
        prediction_accuracy=stats.prediction_accuracy,
        redirects=stats.flushes,
        wrong_path_instructions_squashed=stats.squashed_instructions,
        forwards_ex_mem_to_ex=stats.forwards_ex_mem,
        forwards_mem_wb_to_ex=stats.forwards_mem_wb,
        forwards_ex_mem_to_id=stats.forwards_ex_mem_to_id,
        partial=status is not PipelineStatus.HALTED,
    )


def _visit(visit: StageVisit) -> StageVisitModel:
    return StageVisitModel(cycle=visit.cycle, stage=visit.stage.value, status=visit.status.value)


def timeline_entry_model(entry: InstructionTimeline) -> TimelineEntryModel:
    return TimelineEntryModel(
        seq=entry.seq,
        instruction_id=entry.instruction.id,
        pc=entry.instruction.pc,
        text=entry.instruction.text,
        fate=entry.fate.value,
        fetch_cycle=entry.fetch_cycle,
        end_cycle=entry.end_cycle,
        squashed_by=entry.squashed_by,
        visits=[_visit(v) for v in entry.visits],
    )


def ghost_model(ghost: GhostInstruction) -> GhostInstructionModel:
    return GhostInstructionModel(
        seq=ghost.seq,
        instruction_id=ghost.instruction_id,
        text=ghost.text,
        pc=ghost.pc,
        squashed_by_seq=ghost.squashed_by_seq,
        squashed_by_pc=ghost.squashed_by_pc,
        squashed_by_text=ghost.squashed_by_text,
        fetch_cycle=ghost.fetch_cycle,
        squash_cycle=ghost.squash_cycle,
        squashed_in_stage=ghost.squashed_in_stage.value,
        status="squashed",
        visits=[_visit(v) for v in ghost.visits],
    )
