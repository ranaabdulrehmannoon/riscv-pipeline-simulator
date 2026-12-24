"""Branch prediction integrated in the pipeline: fetching, recovery, ghosts, history.

Diagrams and counts are derived by hand from PIPELINE_DESIGN section 5.
"""

import pytest

from app.simulation.assembler import assemble
from app.simulation.comparison import compare_predictors
from app.simulation.errors import ConfigurationError
from app.simulation.hazards import ForwardPath, StallReason
from app.simulation.pipeline import Fate, PipelineConfig, SlotStatus
from app.simulation.pipeline.events import (
    BranchPredictedEvent,
    FlushEvent,
    ForwardEvent,
    MemoryWriteEvent,
    RegisterWriteEvent,
    StallEvent,
)
from app.simulation.prediction import OneBitState, PredictorKind, TwoBitState
from app.simulation.stages import Stage
from app.simulation.verification import compare_with_reference
from tests.simulation.pipeline_helpers import assert_cycle_accounting, diagram, events, pipe

AT = PredictorKind.ALWAYS_TAKEN
ANT = PredictorKind.ALWAYS_NOT_TAKEN
ONE = PredictorKind.ONE_BIT
TWO = PredictorKind.TWO_BIT

# A taken forward branch over three instructions.
TAKEN_FORWARD = "beq x0, x0, L\naddi x5, x0, 1\naddi x6, x0, 1\naddi x7, x0, 1\nL: addi x8, x0, 1"
# The same shape, never taken.
NOT_TAKEN_FORWARD = TAKEN_FORWARD.replace("beq", "bne")


# ---------------------------------------------------------------- static predictors


def test_always_taken_correct_costs_nothing() -> None:
    result = pipe(TAKEN_FORWARD, predictor=AT)

    assert diagram(result) == ["IF ID EX MEM WB .", ". IF ID EX MEM WB"]
    assert result.stats.flushes == 0
    assert result.stats.correct_predictions == 1
    assert result.register(5) == 0
    assert_cycle_accounting(result)


def test_always_taken_wrong_fetches_target_then_recovers() -> None:
    result = pipe(NOT_TAKEN_FORWARD, predictor=AT)

    assert diagram(result) == [
        "IF ID EX MEM WB . . . . . .",
        ". IF IDx . . . . . . . .",  # target fetched on the predicted (wrong) path
        ". . . IF ID EX MEM WB . . .",  # recovery cycle 4 fetches PC + 4
        ". . . . IF ID EX MEM WB . .",
        ". . . . . IF ID EX MEM WB .",
        ". . . . . . IF ID EX MEM WB",
    ]
    (branch,) = result.branches
    assert (branch.predicted_taken, branch.actual_taken, branch.correct) == (True, False, False)
    assert (branch.predicted_next_pc, branch.recovery_pc, branch.recovery_cycle) == (16, 4, 4)
    assert result.snapshot(4).fetch_pc == 4  # fetch really restarted at the recovery PC
    assert result.registers[5:9] == (1, 1, 1, 1)
    assert_cycle_accounting(result)


def test_always_not_taken_on_not_taken_branch_costs_nothing() -> None:
    result = pipe(NOT_TAKEN_FORWARD, predictor=ANT)

    assert result.total_cycles == 5 + 4
    assert result.stats.flushes == 0
    assert result.branches[0].correct


@pytest.mark.parametrize(
    ("stage", "rows", "cycles"),
    [
        (
            Stage.ID,
            ["IF ID EX MEM WB . .", ". IFx . . . . .", ". . IF ID EX MEM WB"],
            7,
        ),
        (
            Stage.EX,
            [
                "IF ID EX MEM WB . . .",
                ". IF IDx . . . . .",
                ". . IFx . . . . .",
                ". . . IF ID EX MEM WB",
            ],
            8,
        ),
        (
            Stage.MEM,
            [
                "IF ID EX MEM WB . . . .",
                ". IF ID EXx . . . . .",
                ". . IF IDx . . . . .",
                ". . . IFx . . . . .",
                ". . . . IF ID EX MEM WB",
            ],
            9,
        ),
    ],
)
def test_misprediction_penalty_depends_on_resolution_stage(
    stage: Stage, rows: list[str], cycles: int
) -> None:
    result = pipe(TAKEN_FORWARD, predictor=ANT, resolution=stage)

    assert diagram(result) == rows
    assert result.total_cycles == cycles
    (flush,) = [e for e in events(result, FlushEvent) if isinstance(e, FlushEvent)]
    assert flush.resolution_stage is stage
    assert len(flush.flushed_stages) == stage.position  # 1, 2 or 3: emerges from the flush
    assert flush.redirect_pc == 16
    assert flush.recovery_cycle == stage.position + 2
    assert result.register(8) == 1
    assert result.registers[5:8] == (0, 0, 0)
    assert_cycle_accounting(result)


# ---------------------------------------------------------------- wrong path


def test_squashed_store_in_ex_never_writes_memory() -> None:
    # MEM resolution: the wrong-path store reaches EX before it is squashed.
    result = pipe(
        "beq x0, x0, done\nsw x9, 0(x0)\naddi x5, x0, 1\naddi x6, x0, 1\ndone: addi x7, x0, 1",
        predictor=ANT,
        resolution=Stage.MEM,
        registers={9: 99},
    )

    assert result.memory == {}
    assert [e for e in events(result, MemoryWriteEvent)] == []
    ghost_stages = {g.text: g.squashed_in_stage for g in result.ghosts}
    assert ghost_stages == {
        "sw x9, 0(x0)": Stage.EX,
        "addi x5, x0, 1": Stage.ID,
        "addi x6, x0, 1": Stage.IF,
    }
    writers = {
        e.seq for e in events(result, RegisterWriteEvent) if isinstance(e, RegisterWriteEvent)
    }
    assert writers.isdisjoint(g.seq for g in result.ghosts)
    assert compare_with_reference(result).matches


def test_ghost_instruction_details() -> None:
    result = pipe(NOT_TAKEN_FORWARD, predictor=AT)

    (ghost,) = result.ghosts
    assert (ghost.seq, ghost.instruction_id, ghost.text, ghost.pc) == (1, 4, "addi x8, x0, 1", 16)
    assert (ghost.squashed_by_seq, ghost.squashed_by_pc) == (0, 0)
    assert ghost.squashed_by_text == "bne x0, x0, L"
    assert (ghost.fetch_cycle, ghost.squash_cycle, ghost.status) == (2, 3, "squashed")
    assert [(v.cycle, v.stage, v.status) for v in ghost.visits] == [
        (2, Stage.IF, SlotStatus.NORMAL),
        (3, Stage.ID, SlotStatus.SQUASHED),
    ]
    entry = result.timeline_for(1)
    assert (entry.fate, entry.squashed_by) == (Fate.SQUASHED, 0)


def test_wrong_path_instructions_are_marked_speculative() -> None:
    result = pipe(TAKEN_FORWARD, predictor=ANT)

    cycle2 = result.snapshot(2)
    assert cycle2.stage(Stage.ID).speculative is False  # the branch itself
    assert cycle2.stage(Stage.IF).speculative is True
    assert result.snapshot(3).stage(Stage.ID).status is SlotStatus.SQUASHED


def test_speculation_clears_after_correct_resolution() -> None:
    result = pipe(NOT_TAKEN_FORWARD, predictor=ANT)

    # addi x5 is fetched in cycle 2 behind the unresolved branch, which resolves in cycle 3.
    assert result.snapshot(2).stage(Stage.IF).speculative is True
    assert result.snapshot(4).stage(Stage.EX).speculative is False


def test_wrong_path_stall_is_absorbed_by_the_flush() -> None:
    # Forwarding off, MEM resolution: the wrong-path 'add' stalls in cycle 4 on 'addi x1'
    # (in MEM), then is squashed in cycle 5 together with the bubble its stall created.
    result = pipe(
        "addi x1, x0, 1\nbne x0, x0, L\naddi x2, x0, 2\nL: add x3, x1, x1",
        forwarding=False,
        predictor=AT,
        resolution=Stage.MEM,
    )
    stalls = [e for e in events(result, StallEvent) if isinstance(e, StallEvent)]

    assert [(s.cycle, s.consumer_seq) for s in stalls] == [(4, 2)]
    assert result.timeline_for(2).fate is Fate.SQUASHED
    assert result.stats.wrong_path_stall_cycles == 1
    assert result.stats.stall_cycles == 0  # it cost no cycle: the flush covers that slot
    assert result.stats.control_stall_cycles == 3
    assert result.total_cycles == 11
    assert result.registers[1:4] == (1, 2, 2)
    assert_cycle_accounting(result)


# ---------------------------------------------------------------- dynamic predictors in loops

LOOP = "addi x1, x0, 4\nloop: addi x1, x1, -1\nbne x1, x0, loop"  # bne: T, T, T, N


@pytest.mark.parametrize(
    ("predictor", "predictions", "mispredictions"),
    [
        (AT, [True, True, True, True], 1),  # only the exit is wrong
        (ANT, [False, False, False, False], 3),  # every taken back edge is wrong
        (ONE, [False, True, True, True], 2),  # first iteration and exit
        (TWO, [False, True, True, True], 2),  # WNT -> WT after the first, exit wrong
    ],
)
def test_loop_back_edge_predictions(
    predictor: PredictorKind, predictions: list[bool], mispredictions: int
) -> None:
    result = pipe(LOOP, predictor=predictor)

    assert [b.predicted_taken for b in result.branches] == predictions
    assert [b.actual_taken for b in result.branches] == [True, True, True, False]
    assert result.stats.incorrect_predictions == mispredictions
    assert result.stats.flushes == mispredictions
    assert result.register(1) == 0
    assert compare_with_reference(result).matches
    assert_cycle_accounting(result)


def test_repeated_loop_two_bit_keeps_prediction_across_exit() -> None:
    # Outer loop runs the inner loop twice. After the first inner exit the 2-bit counter
    # only drops to Weakly Taken, so the second run's first back edge is predicted taken.
    source = (
        "addi x2, x0, 2\n"
        "outer: addi x1, x0, 3\n"
        "inner: addi x1, x1, -1\n"
        "bne x1, x0, inner\n"
        "addi x2, x2, -1\n"
        "bne x2, x0, outer"
    )
    two = pipe(source, predictor=TWO)
    one = pipe(source, predictor=ONE)

    inner_two = [b for b in two.branches if b.pc == 12]
    inner_one = [b for b in one.branches if b.pc == 12]
    assert [b.actual_taken for b in inner_two] == [True, True, False, True, True, False]
    assert inner_two[3].predicted_taken is True  # 2-bit remembered the loop
    assert inner_one[3].predicted_taken is False  # 1-bit flipped at the previous exit
    assert two.stats.incorrect_predictions < one.stats.incorrect_predictions
    assert compare_with_reference(two).matches
    assert compare_with_reference(one).matches


def test_multiple_branches_have_independent_entries() -> None:
    source = (
        "addi x1, x0, 3\n"
        "loop: beq x0, x1, never\n"  # never taken
        "addi x1, x1, -1\n"
        "bne x1, x0, loop\n"  # taken twice, then not
        "never:"
    )
    result = pipe(source, predictor=TWO)

    final = result.predictor
    # beq (pc 4): N, N, N from WNT -> SNT -> SNT -> SNT.
    assert final.state_for_pc(4) is TwoBitState.STRONGLY_NOT_TAKEN
    # bne (pc 12): T, T, N from WNT -> WT -> ST -> WT.
    assert final.state_for_pc(12) is TwoBitState.WEAKLY_TAKEN
    assert len(final.entries) == 2
    assert compare_with_reference(result).matches


def test_predictor_update_timing_uses_state_before_same_cycle_update() -> None:
    # bne #3 is fetched in the same cycle bne #1 resolves, so it still reads the old
    # (initial) state; the third instance sees #1's update but not #3's.
    result = pipe(
        "L: addi x1, x1, -1\nbne x1, x0, L",
        predictor=TWO,
        initial_state=TwoBitState.WEAKLY_TAKEN,
        registers={1: 3},
    )

    wt, st = TwoBitState.WEAKLY_TAKEN, TwoBitState.STRONGLY_TAKEN
    history = [
        (
            b.seq,
            b.fetch_cycle,
            b.cycle,
            b.state_at_prediction,
            b.state_before_update,
            b.state_after_update,
        )
        for b in result.branches
    ]
    assert history == [
        (1, 2, 4, wt, wt, st),
        (3, 4, 6, wt, st, st),  # predicted with the stale state
        (5, 6, 8, st, st, wt),
    ]
    assert result.branches[2].correct is False
    assert result.branches[2].recovery_pc == 8  # the end of the program
    assert [g.seq for g in result.ghosts] == [6, 7]
    assert result.stats.control_stall_cycles == 0  # redirect to the end costs nothing
    assert result.total_cycles == 10
    assert_cycle_accounting(result)


def test_first_prediction_reports_unseen_branch() -> None:
    result = pipe(LOOP, predictor=TWO)
    predicted = [
        e for e in events(result, BranchPredictedEvent) if isinstance(e, BranchPredictedEvent)
    ]

    assert predicted[0].seen is False
    assert predicted[0].state is TwoBitState.WEAKLY_NOT_TAKEN
    assert "this branch is new" in predicted[0].message
    assert result.snapshot(1).predictor.entries == ()


def test_one_bit_initial_state_taken() -> None:
    result = pipe(LOOP, predictor=ONE, initial_state=OneBitState.TAKEN)

    assert [b.predicted_taken for b in result.branches] == [True, True, True, True]


# ---------------------------------------------------------------- branch history record


def test_branch_event_history_fields() -> None:
    result = pipe(TAKEN_FORWARD, predictor=TWO)
    (branch,) = result.branches

    assert branch.pc == 0
    assert result.timeline_for(branch.seq).instruction.text == "beq x0, x0, L"
    assert branch.predictor is TWO
    assert branch.state_at_prediction is TwoBitState.WEAKLY_NOT_TAKEN
    assert (branch.predicted_taken, branch.actual_taken, branch.correct) == (False, True, False)
    assert (branch.target_pc, branch.predicted_next_pc, branch.actual_next_pc) == (16, 4, 16)
    assert (branch.redirected, branch.recovery_pc, branch.recovery_cycle) == (True, 16, 4)
    assert branch.flushed_seqs == (1, 2)
    assert (branch.state_before_update, branch.state_after_update) == (
        TwoBitState.WEAKLY_NOT_TAKEN,
        TwoBitState.WEAKLY_TAKEN,
    )
    assert (branch.stage, branch.fetch_cycle, branch.cycle) == (Stage.EX, 1, 3)
    assert "WRONG" in branch.message


def test_target_equal_to_fall_through_needs_no_flush() -> None:
    result = pipe("beq x0, x0, next\nnext: addi x1, x0, 1", predictor=ANT)
    (branch,) = result.branches

    assert branch.correct is False  # direction was wrong...
    assert branch.redirected is False  # ...but the next PC was right
    assert result.stats.flushes == 0
    assert "no flush is needed" in branch.message


# ---------------------------------------------------------------- ID resolution operands


@pytest.mark.parametrize(
    ("producer", "fillers", "forwarding", "stalls"),
    [
        ("addi x1, x0, 1", 0, True, 1),  # ALU in EX: forward EX/MEM->ID next cycle
        ("addi x1, x0, 1", 1, True, 0),  # ALU in MEM: forwarded immediately
        ("lw x1, 0(x0)", 0, True, 2),  # load in EX: wait for MEM to finish
        ("lw x1, 0(x0)", 1, True, 1),
        ("lw x1, 0(x0)", 2, True, 0),
        ("addi x1, x0, 1", 0, False, 2),
        ("addi x1, x0, 1", 1, False, 1),
    ],
)
def test_branch_operand_stalls_in_id_resolution(
    producer: str, fillers: int, forwarding: bool, stalls: int
) -> None:
    source = "\n".join([producer, *["add x20, x21, x22"] * fillers, "beq x1, x0, end", "end:"])
    result = pipe(source, predictor=ANT, resolution=Stage.ID, forwarding=forwarding)

    assert result.stats.stall_cycles == stalls
    stall_events = [e for e in events(result, StallEvent) if isinstance(e, StallEvent)]
    expected_reason = StallReason.BRANCH_OPERAND if forwarding else StallReason.NO_FORWARDING
    assert all(e.reason is expected_reason for e in stall_events)
    assert compare_with_reference(result).matches
    assert_cycle_accounting(result)


def test_ex_mem_to_id_forwarding_event() -> None:
    result = pipe(
        "addi x1, x0, 5\nadd x20, x21, x22\nbeq x1, x0, end\nend:",
        predictor=ANT,
        resolution=Stage.ID,
    )
    forwards = [e for e in events(result, ForwardEvent) if isinstance(e, ForwardEvent)]

    assert [(f.consumer_seq, f.register, f.path, f.value) for f in forwards] == [
        (2, 1, ForwardPath.EX_MEM_TO_ID, 5)
    ]


# ---------------------------------------------------------------- comparison and config


def test_compare_all_predictors_on_one_program() -> None:
    config = PipelineConfig(initial_registers={9: 7}, branch_resolution_stage=Stage.EX)
    results = compare_predictors(assemble(LOOP), config)

    assert list(results) == [AT, ANT, ONE, TWO]
    assert {r.registers for r in results.values()} == {results[AT].registers}
    assert {r.stats.retired for r in results.values()} == {9}
    assert all(r.config.initial_registers == {9: 7} for r in results.values())
    assert {k: r.stats.incorrect_predictions for k, r in results.items()} == {
        AT: 1,
        ANT: 3,
        ONE: 2,
        TWO: 2,
    }
    assert results[AT].total_cycles < results[ANT].total_cycles


@pytest.mark.parametrize(
    "kwargs",
    [
        {"branch_resolution_stage": Stage.WB},
        {"predictor": AT, "predictor_initial_state": TwoBitState.STRONGLY_TAKEN},
        {"predictor": TWO, "predictor_initial_state": OneBitState.TAKEN},
        {"predictor": TWO, "predictor_index_bits": 0},
    ],
)
def test_invalid_prediction_config(kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        PipelineConfig(**kwargs)  # type: ignore[arg-type]


def test_pipeline_completes_after_recovery_in_every_mode() -> None:
    for stage in (Stage.ID, Stage.EX, Stage.MEM):
        for predictor in PredictorKind:
            result = pipe(LOOP, predictor=predictor, resolution=stage)
            assert result.status.value == "halted"
            assert compare_with_reference(result).matches
            assert_cycle_accounting(result)
