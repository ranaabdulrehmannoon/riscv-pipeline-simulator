"""Independent checkers for Phase 7 verification.

These checkers re-derive the rules from PIPELINE_DESIGN and SIMULATION_RULES
instead of reusing engine code: the predictor state machines are written out
as explicit tables, and pipeline behaviour is checked from the recorded
snapshots, timelines and events alone. A defect in the engine therefore cannot
also hide in the checker.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable

from app.simulation.pipeline import PipelineResult, PipelineStatus, SlotKind, SlotStatus
from app.simulation.pipeline.events import (
    BranchPredictedEvent,
    FaultEvent,
    FetchEvent,
    FlushEvent,
    HaltEvent,
    MemoryWriteEvent,
    RegisterWriteEvent,
    RetireEvent,
    StallEvent,
)
from app.simulation.pipeline.result import compute_stats
from app.simulation.pipeline.snapshot import Fate
from app.simulation.prediction import OneBitState, PredictorKind, TwoBitState
from app.simulation.reference import ExecutionStatus
from app.simulation.stages import Stage
from app.simulation.verification import run_reference_for

# ------------------------------------------------------------------ predictor model

SNT, WNT, WT, ST = (
    TwoBitState.STRONGLY_NOT_TAKEN,
    TwoBitState.WEAKLY_NOT_TAKEN,
    TwoBitState.WEAKLY_TAKEN,
    TwoBitState.STRONGLY_TAKEN,
)
NT1, T1 = OneBitState.NOT_TAKEN, OneBitState.TAKEN

# (state, actual_taken) -> next state, written out by hand from the textbook machines.
TWO_BIT_NEXT = {
    (SNT, True): WNT,
    (WNT, True): WT,
    (WT, True): ST,
    (ST, True): ST,
    (SNT, False): SNT,
    (WNT, False): SNT,
    (WT, False): WNT,
    (ST, False): WT,
}
ONE_BIT_NEXT = {(NT1, True): T1, (T1, True): T1, (NT1, False): NT1, (T1, False): NT1}
PREDICTS_TAKEN = {SNT: False, WNT: False, WT: True, ST: True, NT1: False, T1: True}
DEFAULT_INITIAL = {PredictorKind.ONE_BIT: NT1, PredictorKind.TWO_BIT: WNT}
FLUSHED_STAGES = {Stage.ID: (Stage.IF,), Stage.EX: (Stage.IF, Stage.ID)}
FLUSHED_STAGES[Stage.MEM] = (Stage.IF, Stage.ID, Stage.EX)


def check_predictor(result: PipelineResult) -> None:
    """Replay every branch through a hand-written predictor model."""
    config = result.config
    kind = config.predictor
    branches = result.branches
    retired = {t.seq for t in result.timeline if t.fate is Fate.RETIRED}

    # Resolutions happen at most once per cycle and in program order.
    assert [b.cycle for b in branches] == sorted({b.cycle for b in branches})
    assert [b.seq for b in branches] == sorted(b.seq for b in branches)

    for b in branches:
        instruction = result.timeline[b.seq].instruction
        assert b.seq in retired, f"branch #{b.seq} resolved but did not retire"
        assert b.stage is config.branch_resolution_stage
        assert b.target_pc == instruction.target_pc
        assert b.actual_next_pc == (b.target_pc if b.actual_taken else b.pc + 4)
        assert b.predicted_next_pc == (b.target_pc if b.predicted_taken else b.pc + 4)
        assert b.correct == (b.predicted_taken == b.actual_taken)
        assert b.redirected == (b.predicted_next_pc != b.actual_next_pc)
        if b.redirected:
            assert b.recovery_pc == b.actual_next_pc
            assert b.recovery_cycle == b.cycle + 1
        else:
            assert b.recovery_pc is None
            assert b.flushed_seqs == ()

    if kind is PredictorKind.ALWAYS_TAKEN or kind is PredictorKind.ALWAYS_NOT_TAKEN:
        expected = kind is PredictorKind.ALWAYS_TAKEN
        for b in branches:
            assert b.predicted_taken is expected
            assert b.state_at_prediction is None
            assert b.state_before_update is None
            assert b.state_after_update is None
        assert result.predictor.entries == ()
    else:
        table_next = ONE_BIT_NEXT if kind is PredictorKind.ONE_BIT else TWO_BIT_NEXT
        initial = config.predictor_initial_state or DEFAULT_INITIAL[kind]
        bits = config.predictor_index_bits

        def index(pc: int) -> int:
            return pc // 4 if bits is None else (pc // 4) % (1 << bits)

        def table_before(cycle: int) -> dict[int, object]:
            """Model table as seen by a fetch in ``cycle``: updates land at the end
            of the resolution cycle (PIPELINE_DESIGN 5.4 rule 5)."""
            table: dict[int, object] = {}
            for older in branches:
                if older.cycle >= cycle:
                    break
                state = table.get(index(older.pc), initial)
                table[index(older.pc)] = table_next[(state, older.actual_taken)]  # type: ignore[index]
            return table

        for b in branches:
            at_fetch = table_before(b.fetch_cycle).get(index(b.pc), initial)
            assert b.state_at_prediction == at_fetch, (b.seq, b.state_at_prediction, at_fetch)
            assert b.predicted_taken == PREDICTS_TAKEN[at_fetch]  # type: ignore[index]
            before = table_before(b.cycle).get(index(b.pc), initial)
            assert b.state_before_update == before
            assert b.state_after_update == table_next[(before, b.actual_taken)]  # type: ignore[index]

        final = table_before(result.total_cycles + 1)
        assert {e.index: e.state for e in result.predictor.entries} == final

    # Every prediction made in IF (including wrong-path ones) used the model state.
    for snapshot in result.snapshots:
        for event in snapshot.events:
            if isinstance(event, BranchPredictedEvent) and kind.is_dynamic:
                assert event.predicted_taken == PREDICTS_TAKEN[event.state]  # type: ignore[index]

    # Counts and accuracy.
    stats = result.stats
    assert stats.branches == len(branches)
    assert stats.correct_predictions == sum(b.correct for b in branches)
    assert stats.incorrect_predictions == len(branches) - stats.correct_predictions
    assert stats.taken_branches == sum(b.actual_taken for b in branches)
    if branches:
        assert stats.prediction_accuracy == stats.correct_predictions / len(branches)
    else:
        assert stats.prediction_accuracy is None

    # Directions agree with the sequential interpreter.
    reference = run_reference_for(result)
    reference_outcomes = [e.branch.taken for e in reference.trace if e.branch is not None]
    assert [b.actual_taken for b in branches] == reference_outcomes[: len(branches)]


# ------------------------------------------------------------------ pipeline lifecycle


def check_lifecycle(result: PipelineResult) -> None:
    """Structural invariants of an in-order five-stage pipeline."""
    snapshots = result.snapshots
    timeline = result.timeline
    terminal_cycle = result.total_cycles
    by_seq = {t.seq: t for t in timeline}
    events = [(s.cycle, e) for s in snapshots for e in s.events]

    # Snapshot 0 is the reset state; cycles are numbered consecutively.
    assert [s.cycle for s in snapshots] == list(range(terminal_cycle + 1))
    assert all(v.kind is SlotKind.EMPTY for v in snapshots[0].stages)

    # One instruction per stage per cycle, and an instruction is in one stage at a time.
    for snapshot in snapshots[1:]:
        seqs = [v.seq for v in snapshot.stages if v.kind is SlotKind.INSTRUCTION]
        assert len(seqs) == len(set(seqs)), snapshot.cycle
        # Older instructions are always further down the pipeline.
        occupied = [(v.stage.position, v.seq) for v in snapshot.stages if v.seq is not None]
        for (pa, sa), (pb, sb) in itertools.pairwise(occupied):
            assert pa < pb, (snapshot.cycle, occupied)
            assert sa > sb, (snapshot.cycle, occupied)

    # Fetch: at most one instruction enters per cycle, in sequence order.
    fetches = [(c, e.seq) for c, e in events if isinstance(e, FetchEvent)]
    assert [s for _, s in fetches] == list(range(len(timeline)))
    assert [c for c, _ in fetches] == sorted({c for c, _ in fetches})
    for cycle, seq in fetches:
        assert by_seq[seq].fetch_cycle == cycle

    for t in timeline:
        stages = [v.stage for v in t.visits]
        cycles = [v.cycle for v in t.visits]
        positions = [s.position for s in stages]
        # One stage per cycle without gaps, starting in IF on the fetch cycle.
        assert cycles == list(range(t.fetch_cycle, t.fetch_cycle + len(cycles))), t.seq
        assert stages[0] is Stage.IF
        # Moves forward by at most one stage per cycle; only IF and ID can hold.
        assert all(b - a in (0, 1) for a, b in itertools.pairwise(positions)), t.seq
        for stage in (Stage.EX, Stage.MEM, Stage.WB):
            assert stages.count(stage) <= 1, (t.seq, stages)
        for v, nxt in itertools.pairwise(t.visits):
            if nxt.stage is v.stage:
                assert v.status is SlotStatus.STALLED, (t.seq, v)

        if t.fate is Fate.RETIRED:
            assert stages[-3:] == [Stage.EX, Stage.MEM, Stage.WB], (t.seq, stages)
            assert t.end_cycle == cycles[-1]
            assert t.squashed_by is None
        elif t.fate is Fate.SQUASHED:
            assert Stage.MEM not in stages, (t.seq, stages)
            assert Stage.WB not in stages, (t.seq, stages)
            assert t.visits[-1].status is SlotStatus.SQUASHED
            assert t.squashed_by is not None
            assert t.squashed_by < t.seq
            assert by_seq[t.squashed_by].fate is Fate.RETIRED
        else:
            # Only a fault (or the cycle limit) can leave instructions in flight.
            assert result.status in (PipelineStatus.FAULTED, PipelineStatus.LIMIT_EXCEEDED)

    # Retirement: in order, exactly once, at most one per cycle, never a squashed one.
    retires = [(c, e.seq) for c, e in events if isinstance(e, RetireEvent)]
    retired_seqs = [s for _, s in retires]
    assert retired_seqs == sorted(set(retired_seqs))
    assert [c for c, _ in retires] == sorted({c for c, _ in retires})
    assert set(retired_seqs) == {t.seq for t in timeline if t.fate is Fate.RETIRED}
    retire_cycle = dict((s, c) for c, s in retires)
    assert result.stats.retired == len(retires)

    # Commits: registers in WB of a retiring instruction, memory in MEM of one that retires.
    for cycle, event in events:
        if isinstance(event, RegisterWriteEvent):
            assert retire_cycle.get(event.seq) == cycle, event
        if isinstance(event, MemoryWriteEvent):
            visit = next(v for v in by_seq[event.seq].visits if v.stage is Stage.MEM)
            assert visit.cycle == cycle
            assert event.seq in retire_cycle, f"squashed store #{event.seq} wrote memory"
        if isinstance(event, FaultEvent):
            assert event.seq not in retire_cycle

    # The retired instruction stream is exactly the sequential program order.
    reference = run_reference_for(result)
    reference_pcs = [e.pc for e in reference.trace if e.fault is None]
    assert [by_seq[s].instruction.pc for s in retired_seqs] == reference_pcs[: len(retires)]

    # Stalls hold PC and IF/ID and put a bubble into ID/EX.
    for cycle, event in events:
        if not isinstance(event, StallEvent) or by_seq[event.consumer_seq].fate is Fate.SQUASHED:
            continue
        here = snapshots[cycle]
        assert here.stage(Stage.ID).seq == event.consumer_seq
        assert here.stage(Stage.ID).status is SlotStatus.STALLED
        if cycle < terminal_cycle:
            after = snapshots[cycle + 1]
            assert after.stage(Stage.EX).kind is SlotKind.BUBBLE
            assert after.stage(Stage.ID).seq == event.consumer_seq
    assert result.stats.stall_cycles + result.stats.wrong_path_stall_cycles == sum(
        isinstance(e, StallEvent) for _, e in events
    )

    # Flushes squash exactly the stages younger than the resolution stage.
    for cycle, event in events:
        if isinstance(event, FlushEvent):
            assert event.flushed_stages == FLUSHED_STAGES[event.resolution_stage]
            assert event.recovery_cycle == cycle + 1
            assert snapshots[cycle].next_pc == event.redirect_pc
            for seq in event.squashed_seqs:
                assert by_seq[seq].fate is Fate.SQUASHED
                assert by_seq[seq].end_cycle == cycle
            if cycle < terminal_cycle:
                assert snapshots[cycle + 1].fetch_pc == event.redirect_pc

    # Drain and termination.
    assert all(not s.status.is_terminal for s in snapshots[:-1])
    if result.status is PipelineStatus.HALTED:
        assert reference.status is ExecutionStatus.HALTED
        last = snapshots[-1]
        assert any(isinstance(e, HaltEvent) for e in last.events)
        assert retires[-1][0] == terminal_cycle if retires else terminal_cycle >= 1
        assert all(
            v.kind is not SlotKind.INSTRUCTION or v.stage is Stage.WB for v in last.stages
        ), "instructions left in flight at halt"


def check_cycle_accounting(result: PipelineResult) -> None:
    """Invariant I1 and the metric formulas of SIMULATION_RULES section 9."""
    stats = result.stats
    # The engine's incremental statistics equal the specification fold over the history.
    assert stats == compute_stats(
        result.snapshots, result.timeline, result.total_cycles, result.program.end_pc
    )
    if result.status is not PipelineStatus.HALTED:
        return
    n, c = stats.retired, stats.total_cycles
    assert c == n + 4 + stats.stall_cycles + stats.control_stall_cycles, stats
    if n:
        assert stats.cpi == c / n
        assert stats.ipc == n / c
        assert stats.steady_state_cpi == (c - 4) / n
    assert stats.bubble_count == stats.stall_cycles + stats.flushed_stage_slots
    flushes = [e for s in result.snapshots for e in s.events if isinstance(e, FlushEvent)]
    assert stats.flushes == len(flushes) == sum(b.redirected for b in result.branches)
    penalty = result.config.branch_resolution_stage.position
    assert stats.flushed_stage_slots == penalty * len(flushes)
    assert stats.squashed_instructions == sum(len(f.squashed_seqs) for f in flushes)


ALL_CHECKS: tuple[Callable[[PipelineResult], None], ...] = (
    check_lifecycle,
    check_predictor,
    check_cycle_accounting,
)
