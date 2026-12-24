"""Helpers for pipeline tests."""

from __future__ import annotations

from collections.abc import Mapping

from app.simulation.assembler import assemble
from app.simulation.pipeline import (
    PipelineConfig,
    PipelineResult,
    PipelineStatus,
    pipeline_diagram,
    run_pipeline,
)
from app.simulation.pipeline.events import PipelineEvent
from app.simulation.prediction import PredictorKind, PredictorState
from app.simulation.stages import Stage


def pipe(
    source: str,
    *,
    forwarding: bool = True,
    predictor: PredictorKind = PredictorKind.ALWAYS_NOT_TAKEN,
    initial_state: PredictorState | None = None,
    index_bits: int | None = None,
    resolution: Stage = Stage.EX,
    registers: Mapping[int, int] | None = None,
    memory: Mapping[int, int] | None = None,
    max_cycles: int = 5_000,
) -> PipelineResult:
    """Run ``source`` on the pipeline.

    The default predictor is Always Not Taken with EX resolution - the fixed
    Phase 2 policy - so the data-hazard tests keep their documented timing.
    Prediction tests pass ``predictor``/``resolution`` explicitly.
    """
    config = PipelineConfig(
        forwarding=forwarding,
        predictor=predictor,
        predictor_initial_state=initial_state,
        predictor_index_bits=index_bits,
        branch_resolution_stage=resolution,
        max_cycles=max_cycles,
        initial_registers=dict(registers or {}),
        initial_memory=dict(memory or {}),
    )
    return run_pipeline(assemble(source), config)


def diagram(result: PipelineResult) -> list[str]:
    """Compact pipeline diagram, one string per dynamic instruction."""
    return [row.compact() for row in pipeline_diagram(result)]


def events(result: PipelineResult, event_type: type[PipelineEvent]) -> list[PipelineEvent]:
    return [
        event
        for snapshot in result.snapshots
        for event in snapshot.events
        if isinstance(event, event_type)
    ]


def assert_cycle_accounting(result: PipelineResult) -> None:
    """SIMULATION_RULES invariant I1: C = N + 4 + data stalls + control stalls."""
    assert result.status is PipelineStatus.HALTED
    stats = result.stats
    assert stats.total_cycles == (
        stats.retired + 4 + stats.stall_cycles + stats.control_stall_cycles
    ), stats
