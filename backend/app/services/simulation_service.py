"""Use cases behind the simulation endpoints.

This layer only orchestrates the engine (``PipelineProcessor``) and maps its
immutable results into API models. It contains no processor logic.
"""

from __future__ import annotations

from typing import Literal

from app.core.errors import ApiError
from app.models.assembly import ValidateAssemblyResponse
from app.models.config import SimulationConfigModel, config_model_from_engine
from app.models.simulation import (
    MAX_HISTORY_PAGE,
    CompareRequest,
    CompareResponse,
    CompareResultModel,
    ExecutionResponse,
    HistoryRangeModel,
    HistoryResponse,
    MetricsResponse,
    SimulationCreatedResponse,
    SimulationStateResponse,
    SnapshotModel,
    TimelineResponse,
)
from app.services import mappers
from app.services.sessions import Session, SessionStore
from app.simulation.assembler.diagnostics import AssemblyError
from app.simulation.assembler.parser import assemble
from app.simulation.history.navigation import SimulationHistory
from app.simulation.pipeline.processor import run_pipeline
from app.simulation.pipeline.result import PipelineResult
from app.simulation.pipeline.snapshot import PipelineStatus
from app.simulation.verification import compare_with_reference

StopReason = Literal["halted", "faulted", "limit_exceeded", "cycle_budget"]

_TERMINAL_REASONS: dict[PipelineStatus, StopReason] = {
    PipelineStatus.HALTED: "halted",
    PipelineStatus.FAULTED: "faulted",
    PipelineStatus.LIMIT_EXCEEDED: "limit_exceeded",
}


def validate_assembly(source: str) -> ValidateAssemblyResponse:
    try:
        program = assemble(source)
    except AssemblyError as error:
        return ValidateAssemblyResponse(
            valid=False,
            program=None,
            diagnostics=[mappers.diagnostic_model(d) for d in error.diagnostics],
        )
    return ValidateAssemblyResponse(
        valid=True, program=mappers.program_model(program), diagnostics=[]
    )


def _reference_match(result: PipelineResult) -> bool | None:
    if not result.status.is_terminal or result.status is PipelineStatus.LIMIT_EXCEEDED:
        return None
    return compare_with_reference(result).matches


class SimulationService:
    def __init__(self, store: SessionStore) -> None:
        self._store = store

    # ------------------------------------------------------------------ lifecycle

    def create(self, source: str, config: SimulationConfigModel) -> SimulationCreatedResponse:
        program = assemble(source)
        engine_config = config.to_engine()
        session = self._store.create(program, engine_config)
        with session.lock:
            return SimulationCreatedResponse(
                simulation_id=session.id,
                program=mappers.program_model(program),
                state=self._state(session),
            )

    def delete(self, simulation_id: str) -> None:
        self._store.delete(simulation_id)

    def step(self, simulation_id: str, cycles: int) -> ExecutionResponse:
        session = self._store.get(simulation_id)
        with session.lock:
            processor = session.processor
            if processor.status.is_terminal:
                raise ApiError(
                    409,
                    "simulation_finished",
                    f"The simulation has already finished ({processor.status.value}); "
                    "reset or rewind it to continue.",
                )
            return self._advance(session, cycles)

    def run(self, simulation_id: str, max_cycles: int | None) -> ExecutionResponse:
        session = self._store.get(simulation_id)
        with session.lock:
            processor = session.processor
            if processor.status.is_terminal:
                raise ApiError(
                    409,
                    "simulation_finished",
                    f"The simulation has already finished ({processor.status.value}); "
                    "reset or rewind it to continue.",
                )
            # The engine's own max_cycles limit always bounds a run.
            budget = max_cycles if max_cycles is not None else session.config.max_cycles
            return self._advance(session, budget)

    def pause(self, simulation_id: str) -> None:
        self._store.get(simulation_id)
        raise ApiError(
            409,
            "no_active_run",
            "Runs execute synchronously within a single request, so there is never an "
            "active asynchronous run to pause. Use 'step' or 'run' with max_cycles for "
            "incremental execution.",
        )

    def reset(self, simulation_id: str) -> SimulationStateResponse:
        session = self._store.get(simulation_id)
        with session.lock:
            session.processor.rewind(0)
            return self._state(session)

    def rewind(
        self, simulation_id: str, cycle: int | None, steps: int | None
    ) -> SimulationStateResponse:
        session = self._store.get(simulation_id)
        with session.lock:
            current = session.processor.cycle
            target = cycle if cycle is not None else current - (steps or 0)
            session.processor.rewind(target)  # InvalidCycleError -> 400 invalid_cycle
            return self._state(session)

    # ------------------------------------------------------------------ queries

    def state(self, simulation_id: str) -> SimulationStateResponse:
        session = self._store.get(simulation_id)
        with session.lock:
            return self._state(session)

    def history(self, simulation_id: str, start: int, end: int | None) -> HistoryResponse:
        session = self._store.get(simulation_id)
        with session.lock:
            processor = session.processor
            last = processor.cycle
            if start > last:
                raise ApiError(
                    400,
                    "invalid_cycle",
                    f"start={start} is after the last recorded cycle ({last}).",
                )
            requested_end = last if end is None else min(end, last)
            if requested_end < start:
                raise ApiError(400, "invalid_cycle", f"end={end} is before start={start}.")
            page_end = min(requested_end, start + MAX_HISTORY_PAGE - 1)
            history = SimulationHistory(processor.snapshots)
            return HistoryResponse(
                simulation_id=session.id,
                first_cycle=0,
                last_cycle=last,
                retire_cycles=list(history.retire_cycles),
                start=start,
                end=page_end,
                next_start=page_end + 1 if page_end < requested_end else None,
                snapshots=[
                    mappers.snapshot_model(processor.snapshot_at(c))
                    for c in range(start, page_end + 1)
                ],
            )

    def history_cycle(self, simulation_id: str, cycle: int) -> SnapshotModel:
        session = self._store.get(simulation_id)
        with session.lock:
            return mappers.snapshot_model(session.processor.snapshot_at(cycle))

    def metrics(self, simulation_id: str) -> MetricsResponse:
        session = self._store.get(simulation_id)
        with session.lock:
            processor = session.processor
            return MetricsResponse(
                simulation_id=session.id,
                cycle=processor.cycle,
                status=processor.status.value,
                metrics=mappers.metrics_model(processor.stats, processor.status),
            )

    def timeline(
        self, simulation_id: str, from_cycle: int | None = None, to_cycle: int | None = None
    ) -> TimelineResponse:
        session = self._store.get(simulation_id)
        with session.lock:
            processor = session.processor
            last = processor.cycle
            if from_cycle is None and to_cycle is None:
                result = processor.result()
                timeline, ghosts, branches = result.timeline, result.ghosts, result.branches
                window: tuple[int, int] | None = None
            else:
                first = from_cycle if from_cycle is not None else 0
                final = min(to_cycle, last) if to_cycle is not None else last
                if first > last or final < first:
                    raise ApiError(
                        400,
                        "invalid_cycle",
                        f"Timeline window {first}..{to_cycle} does not overlap the "
                        f"history 0..{last}.",
                    )
                # Only the window is built, so the cost does not grow with the run.
                timeline, ghosts, branches = processor.timeline_window(first, final)
                window = (first, final)
            return TimelineResponse(
                simulation_id=session.id,
                cycle=last,
                from_cycle=window[0] if window else None,
                to_cycle=window[1] if window else None,
                instructions=[mappers.timeline_entry_model(t) for t in timeline],
                ghosts=[mappers.ghost_model(g) for g in ghosts],
                branches=[mappers.branch_model(b) for b in branches],
            )

    # ------------------------------------------------------------------ comparison

    def compare(self, request: CompareRequest) -> CompareResponse:
        program = assemble(request.source)
        results: list[CompareResultModel] = []
        for index, entry in enumerate(request.configs, start=1):
            engine_config = entry.config.to_engine()
            result = run_pipeline(program, engine_config)
            results.append(
                CompareResultModel(
                    label=entry.label or f"Configuration {index}",
                    config=config_model_from_engine(engine_config),
                    status=result.status.value,
                    total_cycles=result.total_cycles,
                    metrics=mappers.metrics_model(result.stats, result.status),
                    registers=list(result.registers),
                    memory=mappers.memory_words(result.memory),
                    reference_match=_reference_match(result),
                )
            )
        return CompareResponse(program=mappers.program_model(program), results=results)

    # ------------------------------------------------------------------ helpers

    def _advance(self, session: Session, budget: int) -> ExecutionResponse:
        processor = session.processor
        start = processor.cycle
        while processor.cycle - start < budget and not processor.status.is_terminal:
            processor.step()
        reason = _TERMINAL_REASONS.get(processor.status, "cycle_budget")
        return ExecutionResponse(
            cycles_executed=processor.cycle - start,
            stop_reason=reason,
            state=self._state(session),
        )

    def _state(self, session: Session) -> SimulationStateResponse:
        # Called after every step, so it must not walk the history: statistics are
        # maintained incrementally by the engine, and the full result (timeline and
        # reference comparison) is only built once per terminal cycle.
        processor = session.processor
        status = processor.status
        cycle = processor.cycle
        reference_match: bool | None = None
        if status.is_terminal:
            # The engine is deterministic, so a terminal cycle always has the same state;
            # the (comparatively expensive) reference run is done once per terminal cycle.
            if cycle not in session.reference_cache:
                session.reference_cache[cycle] = _reference_match(processor.result())
            reference_match = session.reference_cache[cycle]
        return SimulationStateResponse(
            simulation_id=session.id,
            status=status.value,
            cycle=cycle,
            finished=status.is_terminal,
            config=config_model_from_engine(session.config),
            history=HistoryRangeModel(first_cycle=0, last_cycle=cycle),
            snapshot=mappers.snapshot_model(processor.snapshot_at(cycle)),
            metrics=mappers.metrics_model(processor.stats, status),
            reference_match=reference_match,
        )
