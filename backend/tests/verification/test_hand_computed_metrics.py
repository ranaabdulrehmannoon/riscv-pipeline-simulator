"""Phase 7: metrics compared with values derived by hand from the timing rules.

Counting conventions (SIMULATION_RULES section 9):

* Cycle 1 is the first fetch; the run ends in the cycle the last instruction
  completes WB. C = N + 4 + S_D + S_C for a halted run.
* N counts retired instructions only; squashed wrong-path instructions never count.
* S_D counts cycles in which ID was held by the hazard unit (one bubble each).
* S_C counts flushed stage slots whose redirect target is inside the program.
  A wrong prediction resolved in ID/EX/MEM flushes 1/2/3 slots.
* CPI = C / N, IPC = N / C, steady-state CPI = (C - 4) / N.
* Accuracy = correct predictions / resolved branches.

Each expected value below is derived in its comment, not taken from the engine.
"""

from __future__ import annotations

import pytest

from app.simulation.prediction import PredictorKind, TwoBitState
from app.simulation.stages import Stage
from tests.simulation.pipeline_helpers import pipe

INDEPENDENT = "\n".join(f"addi x{r}, x0, {r}" for r in range(1, 6))
LOOP = "addi x1, x0, 3\nloop: addi x1, x1, -1\nbne x1, x0, loop"  # N = 1 + 3 * 2 = 7


def test_hazard_free_program_fills_and_drains() -> None:
    # 5 instructions, no hazards: the first completes in cycle 5 and one
    # completes every cycle after that -> C = 5 + 4 = 9.
    result = pipe(INDEPENDENT)

    s = result.stats
    assert (s.total_cycles, s.retired, s.stall_cycles, s.control_stall_cycles) == (9, 5, 0, 0)
    assert s.cpi == pytest.approx(9 / 5)
    assert s.ipc == pytest.approx(5 / 9)
    assert s.steady_state_cpi == pytest.approx(1.0)
    # Instruction k enters IF in cycle k + 1 and completes WB in cycle k + 5.
    for t in result.timeline:
        assert t.fetch_cycle == t.seq + 1
        assert t.end_cycle == t.seq + 5
    # Cycle 5: five instructions in flight at once, youngest in IF.
    assert [v.seq for v in result.snapshot(5).stages] == [4, 3, 2, 1, 0]


@pytest.mark.parametrize(
    ("source", "forwarding", "stalls"),
    [
        # Load-use at distance 1: forwarding needs the loaded value at the end of MEM -> 1 stall.
        ("lw x1, 0(x0)\nadd x2, x1, x1", True, 1),
        # Without forwarding the consumer reads in ID during the producer's WB -> 2 stalls.
        ("lw x1, 0(x0)\nadd x2, x1, x1", False, 2),
        # ALU result at distance 1 with forwarding: EX/MEM -> EX, no stall.
        ("addi x1, x0, 1\nadd x2, x1, x1", True, 0),
        ("addi x1, x0, 1\nadd x2, x1, x1", False, 2),
        # Distance 2 without forwarding: 1 stall; distance 3: none (split-cycle register file).
        ("addi x1, x0, 1\naddi x3, x0, 0\nadd x2, x1, x1", False, 1),
        ("addi x1, x0, 1\naddi x3, x0, 0\naddi x4, x0, 0\nadd x2, x1, x1", False, 0),
        # Load-use at distance 2 with forwarding: MEM/WB -> EX, no stall.
        ("lw x1, 0(x0)\naddi x3, x0, 0\nadd x2, x1, x1", True, 0),
    ],
)
def test_data_hazard_stall_counts(source: str, forwarding: bool, stalls: int) -> None:
    result = pipe(source, forwarding=forwarding, memory={0: 5})

    n = len(source.splitlines())
    assert result.stats.stall_cycles == stalls
    assert result.stats.total_cycles == n + 4 + stalls


@pytest.mark.parametrize(
    ("predictor", "stage", "forwarding", "expected"),
    [
        # Branch outcomes: T, T, NT.
        # Always Not Taken, EX: 2 mispredictions x 2 flushed slots; operands forwarded
        # EX/MEM -> EX, so no stall. C = 7 + 4 + 0 + 4 = 15.
        (PredictorKind.ALWAYS_NOT_TAKEN, Stage.EX, True, (15, 0, 4, 1, 2)),
        # Always Taken: only the final NT is wrong, and it redirects to the end of
        # the program, which costs nothing (S_C excludes it). C = 7 + 4 = 11.
        (PredictorKind.ALWAYS_TAKEN, Stage.EX, True, (11, 0, 0, 2, 1)),
        # 2-bit from Weakly Not Taken: NT (wrong, -> WT), T (right, -> ST), and the third
        # fetch happens in the cycle the second resolves, so it still reads WT -> T (wrong,
        # to the end: free). C = 7 + 4 + 2 = 13.
        (PredictorKind.TWO_BIT, Stage.EX, True, (13, 0, 2, 1, 2)),
        # 1-bit from Not Taken: NT (wrong), T (right), T (wrong, free). C = 13.
        (PredictorKind.ONE_BIT, Stage.EX, True, (13, 0, 2, 1, 2)),
        # Resolution in MEM: penalty 3 per in-program redirect. C = 7 + 4 + 6 = 17.
        (PredictorKind.ALWAYS_NOT_TAKEN, Stage.MEM, True, (17, 0, 6, 1, 2)),
        # Resolution in ID: the branch needs x1 from the addi right before it, which
        # is in EX -> 1 stall per branch (then EX/MEM -> ID). Penalty 1 per redirect.
        # C = 7 + 4 + 3 + 2 = 16.
        (PredictorKind.ALWAYS_NOT_TAKEN, Stage.ID, True, (16, 3, 2, 1, 2)),
        # No forwarding, EX: each addi x1 -> consumer at distance 1 costs 2 stalls
        # (addi x1, x1, -1 after addi x1, x0, 3, and bne after each addi). The first
        # loop addi depends on the initial addi; later loop addis are refetched after a
        # redirect and depend on nothing in flight. S_D = 2 + 3 * 2 = 8. C = 7 + 4 + 8 + 4 = 23.
        (PredictorKind.ALWAYS_NOT_TAKEN, Stage.EX, False, (23, 8, 4, 1, 2)),
    ],
)
def test_loop_metrics(
    predictor: PredictorKind,
    stage: Stage,
    forwarding: bool,
    expected: tuple[int, int, int, int, int],
) -> None:
    cycles, data_stalls, control_stalls, correct, incorrect = expected
    result = pipe(LOOP, predictor=predictor, resolution=stage, forwarding=forwarding)

    s = result.stats
    assert s.retired == 7
    assert s.branches == 3
    assert (s.total_cycles, s.stall_cycles, s.control_stall_cycles) == (
        cycles,
        data_stalls,
        control_stalls,
    )
    assert (s.correct_predictions, s.incorrect_predictions) == (correct, incorrect)
    assert s.prediction_accuracy == pytest.approx(correct / 3)
    assert s.cpi == pytest.approx(cycles / 7)
    assert s.ipc == pytest.approx(7 / cycles)


def test_two_bit_loop_final_state() -> None:
    # WNT -T-> WT -T-> ST -NT-> WT
    result = pipe(LOOP, predictor=PredictorKind.TWO_BIT)

    assert [b.state_after_update for b in result.branches] == [
        TwoBitState.WEAKLY_TAKEN,
        TwoBitState.STRONGLY_TAKEN,
        TwoBitState.WEAKLY_TAKEN,
    ]
    # The third branch was fetched in the cycle the second resolved: stale read.
    assert result.branches[2].fetch_cycle == result.branches[1].cycle
    assert result.branches[2].state_at_prediction is TwoBitState.WEAKLY_TAKEN


def test_forwards_into_squashed_instructions_are_not_counted() -> None:
    # MEM resolution: the wrong-path "add x2, x1, x5" is in EX when the beq redirects,
    # and it still forwards x5 from MEM/WB. Like its stalls (R-D8), that forward is shown
    # as an event but does not count: no correct-path instruction forwards anything here.
    source = (
        "addi x1, x0, 1\naddi x5, x0, 2\nbeq x0, x0, t\n"
        "add x2, x1, x5\nadd x3, x2, x2\nt: addi x4, x0, 4"
    )
    result = pipe(source, resolution=Stage.MEM)

    squashed = {t.seq for t in result.timeline if t.fate.value == "squashed"}
    forward_events = [e for s in result.snapshots for e in s.events if e.type == "forward"]
    assert forward_events
    assert all(e.consumer_seq in squashed for e in forward_events)  # type: ignore[union-attr]
    s = result.stats
    assert (s.forwards_ex_mem, s.forwards_mem_wb, s.forwards_ex_mem_to_id) == (0, 0, 0)


@pytest.mark.parametrize(("stage", "penalty"), [(Stage.ID, 1), (Stage.EX, 2), (Stage.MEM, 3)])
def test_misprediction_penalty_emerges_from_the_flush(stage: Stage, penalty: int) -> None:
    # One taken branch. Predicted taken: the target is computed in IF, so the
    # correct path costs nothing. Predicted not taken: the slots fetched since
    # the branch are flushed when it resolves.
    source = (
        "addi x1, x0, 1\naddi x5, x0, 5\nbeq x1, x1, skip\n"
        "addi x2, x0, 2\naddi x3, x0, 3\naddi x6, x0, 6\nskip: addi x4, x0, 4"
    )
    right = pipe(source, predictor=PredictorKind.ALWAYS_TAKEN, resolution=stage)
    wrong = pipe(source, predictor=PredictorKind.ALWAYS_NOT_TAKEN, resolution=stage)

    assert right.stats.total_cycles == 4 + 4  # N = 4, no stalls (x1 is two instructions back)
    assert wrong.stats.total_cycles - right.stats.total_cycles == penalty
    assert wrong.stats.flushed_stage_slots == penalty
    assert wrong.stats.squashed_instructions == penalty
    assert wrong.registers == right.registers
