"""Phase 7 processor-correctness suite.

Every program runs in all 24 configurations (4 predictors x 3 resolution
stages x forwarding on/off). For each run:

* the final architectural state must equal the sequential interpreter's;
* the final state must also equal values computed by hand, so the reference
  interpreter itself is checked rather than trusted;
* the independent lifecycle, predictor and cycle-accounting checkers of
  ``checks.py`` must pass.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

import pytest

from app.simulation.assembler import assemble
from app.simulation.isa.values import to_signed
from app.simulation.pipeline import (
    PipelineConfig,
    PipelineProcessor,
    PipelineResult,
    PipelineStatus,
    run_pipeline,
)
from app.simulation.pipeline.events import MemoryWriteEvent, RegisterWriteEvent
from app.simulation.pipeline.result import compute_stats
from app.simulation.pipeline.snapshot import Fate, StageVisit
from app.simulation.prediction import PredictorKind
from app.simulation.reference import ReferenceConfig, run_program
from app.simulation.stages import Stage
from app.simulation.state.memory import MemoryFaultKind
from app.simulation.verification import compare_with_reference
from tests.verification.checks import ALL_CHECKS


@dataclass(frozen=True)
class Program:
    source: str
    registers: dict[int, int]  # expected signed register values (others must be 0)
    memory: dict[int, int] = field(default_factory=dict)  # expected signed words
    initial_memory: dict[int, int] = field(default_factory=dict)
    fault: MemoryFaultKind | None = None


PROGRAMS: dict[str, Program] = {
    "arithmetic": Program(
        """
        addi x1, x0, 100
        addi x2, x0, -7
        add  x3, x1, x2        # 93
        sub  x4, x2, x1        # -107
        sub  x5, x0, x1        # -100
        addi x6, x0, 2047      # largest immediate
        addi x7, x0, -2048     # smallest immediate
        add  x8, x6, x7        # -1
        slt  x9, x2, x1        # -7 < 100 -> 1
        slt  x10, x1, x2       # 0
        slt  x12, x2, x2       # 0
        addi x0, x0, 5         # write to x0 is discarded
        add  x13, x0, x0       # 0
        """,
        {1: 100, 2: -7, 3: 93, 4: -107, 5: -100, 6: 2047, 7: -2048, 8: -1, 9: 1},
    ),
    "overflow wraps": Program(
        "addi x1, x0, 2047\n" + "add x1, x1, x1\n" * 21 + "addi x2, x1, -1\nslt x3, x1, x0",
        # 2047 * 2**21 = 0xFFE00000 -> -2097152 as a signed 32-bit value
        {1: -2097152, 2: -2097153, 3: 1},
    ),
    "logical": Program(
        """
        addi x1, x0, 1445      # 0x5A5
        addi x2, x0, -256      # 0xFFFFFF00
        and  x3, x1, x2        # 0x500
        or   x4, x1, x2        # 0xFFFFFFA5
        xor  x5, x1, x2        # 0xFFFFFAA5
        and  x6, x1, x0        # 0
        xor  x7, x1, x1        # 0
        or   x8, x0, x2        # -256
        """,
        {1: 1445, 2: -256, 3: 1280, 4: -91, 5: -1371, 8: -256},
    ),
    "dependencies and forwarding paths": Program(
        """
        addi x1, x0, 5
        addi x2, x1, 1         # x1 from EX/MEM
        add  x3, x1, x2        # x1 from MEM/WB, x2 from EX/MEM
        add  x4, x3, x3        # both operands from EX/MEM
        sub  x5, x4, x1        # x1 from the register file
        addi x6, x0, 1
        addi x6, x6, 1         # x6 is produced twice in a row
        add  x7, x6, x6        # EX/MEM (2) must win over MEM/WB (1)
        sw   x7, 0(x0)         # store data forwarded
        """,
        {1: 5, 2: 6, 3: 11, 4: 22, 5: 17, 6: 2, 7: 4},
        memory={0: 4},
    ),
    "load-use hazards": Program(
        """
        lw   x1, 0(x0)         # 7
        add  x2, x1, x1        # load-use, distance 1
        lw   x3, 4(x0)         # 12
        sw   x3, 8(x0)         # load -> store data
        lw   x4, 8(x0)         # 12, load after store to the same word
        lw   x5, 0(x4)         # load -> load address: M[12] = 40
        add  x6, x5, x4        # 52
        lw   x7, 0(x0)
        addi x8, x0, 1
        add  x9, x7, x8        # load-use, distance 2
        """,
        {1: 7, 2: 14, 3: 12, 4: 12, 5: 40, 6: 52, 7: 7, 8: 1, 9: 8},
        memory={0: 7, 4: 12, 8: 12, 12: 40},
        initial_memory={0: 7, 4: 12, 12: 40},
    ),
    "stores": Program(
        """
        addi x1, x0, 64
        addi x2, x0, -1
        sw   x2, 0(x1)         # M[64] = -1
        sw   x1, -4(x1)        # M[60] = 64 (negative offset)
        sw   x2, 4(x1)
        sw   x0, 4(x1)         # overwrite with zero
        lw   x3, -4(x1)
        lw   x4, 0(x1)
        lw   x5, 4(x1)
        """,
        {1: 64, 2: -1, 3: 64, 4: -1},
        memory={64: -1, 60: 64},
    ),
    "taken branches": Program(
        """
              addi x1, x0, 1
              beq  x0, x0, l1
              addi x5, x0, 1     # skipped
        l1:   addi x2, x0, -1
              blt  x2, x0, l2    # signed: -1 < 0
              addi x6, x0, 1     # skipped
        l2:   bge  x0, x2, l3    # 0 >= -1
              addi x7, x0, 1     # skipped
        l3:   bne  x1, x0, l4
              addi x8, x0, 1     # skipped
        l4:   addi x9, x0, 9
        """,
        {1: 1, 2: -1, 9: 9},
    ),
    "not-taken branches": Program(
        """
        addi x1, x0, 3
        addi x2, x0, -3
        beq  x1, x2, end
        addi x3, x0, 1
        bne  x1, x1, end
        addi x4, x0, 1
        blt  x1, x2, end       # 3 < -3 is false (signed)
        addi x5, x0, 1
        bge  x2, x1, end       # -3 >= 3 is false
        addi x6, x0, 1
        end:
        """,
        {1: 3, 2: -3, 3: 1, 4: 1, 5: 1, 6: 1},
    ),
    "nested branch pattern": Program(
        """
                addi x1, x0, 6
                addi x2, x0, 1
        loop:   and  x3, x1, x2
                beq  x3, x0, even
                addi x4, x4, 1     # odd counter
                beq  x0, x0, next
        even:   addi x5, x5, 1     # even counter
        next:   addi x1, x1, -1
                bne  x1, x0, loop
        """,
        {2: 1, 3: 1, 4: 3, 5: 3},
    ),
    "backward branches": Program(
        """
              beq  x0, x0, fwd
        back: addi x2, x0, 2
              beq  x0, x0, end
        fwd:  addi x1, x0, 1
              beq  x0, x0, back   # backward, not a loop
        end:  addi x3, x0, 3
        """,
        {1: 1, 2: 2, 3: 3},
    ),
    "nested loops": Program(
        """
                addi x1, x0, 3
        outer:  addi x2, x0, 4
        inner:  addi x3, x3, 1
                addi x2, x2, -1
                bne  x2, x0, inner
                addi x1, x1, -1
                blt  x0, x1, outer
        """,
        {3: 12},
    ),
    "sum loop": Program(
        """
                addi x1, x0, 10
        loop:   add  x2, x2, x1
                addi x1, x1, -1
                bne  x1, x0, loop
                sw   x2, 0(x0)
        """,
        {2: 55},
        memory={0: 55},
    ),
    "array loop with loads": Program(
        """
                addi x1, x0, 0
                addi x2, x0, 5
        loop:   lw   x4, 0(x1)
                add  x3, x3, x4
                addi x1, x1, 4
                addi x2, x2, -1
                bne  x2, x0, loop
                sw   x3, 100(x0)
        """,
        {1: 20, 3: 15, 4: 5},
        memory={0: 1, 4: 2, 8: 3, 12: 4, 16: 5, 100: 15},
        initial_memory={0: 1, 4: 2, 8: 3, 12: 4, 16: 5},
    ),
    "repeated mispredictions": Program(
        # The direction of the inner branch alternates T, NT, T, ... which a
        # 1-bit predictor gets wrong every time after the first.
        """
                addi x1, x0, 8
                addi x2, x0, 1
        loop:   and  x3, x1, x2
                bne  x3, x0, odd
                addi x4, x4, 1
        odd:    addi x1, x1, -1
                bne  x1, x0, loop
        """,
        {2: 1, 3: 1, 4: 4},
    ),
    "wrong-path memory operations": Program(
        # Whatever the predictor, some path below is fetched speculatively and
        # squashed: its store must not change memory and its misaligned load
        # must not fault.
        """
                addi x1, x0, 1
                beq  x1, x0, wrong    # not taken
                addi x3, x0, 3
                beq  x0, x0, done     # taken
        wrong:  sw   x1, 4(x0)
                lw   x8, 1(x0)        # misaligned: would fault if it executed
                sw   x1, 0(x0)
        done:   addi x4, x0, 4
        """,
        {1: 1, 3: 3, 4: 4},
        memory={0: 77, 4: 88},
        initial_memory={0: 77, 4: 88},
    ),
    "wrong-path register writes": Program(
        """
                addi x1, x0, 1
                bne  x1, x0, skip     # taken
                addi x5, x0, 99       # wrong path under not-taken prediction
                addi x6, x0, 98
        skip:   add  x7, x5, x5       # must read the architectural x5 = 0
                beq  x1, x0, skip2    # not taken
                addi x8, x0, 8
        skip2:  add  x9, x8, x6       # 8 + 0
        """,
        {1: 1, 8: 8, 9: 8},
    ),
    "termination by branch to end": Program(
        "addi x1, x0, 1\nbeq x1, x1, end\naddi x2, x0, 2\nend:",
        {1: 1},
    ),
    "termination after not-taken branch": Program(
        "addi x1, x0, 1\nbeq x1, x0, end\nend:",
        {1: 1},
    ),
    "termination by load fault": Program(
        """
        addi x1, x0, 9
        sw   x1, 0(x0)
        lw   x2, 2(x0)         # misaligned -> fault, nothing younger commits
        addi x3, x0, 1
        sw   x1, 4(x0)
        """,
        {1: 9},
        memory={0: 9},
        fault=MemoryFaultKind.MISALIGNED,
    ),
    "termination by store out of bounds": Program(
        """
        addi x1, x0, 2047
        add  x1, x1, x1        # 4094
        addi x1, x1, 2         # 4096 = first address past data memory
        addi x2, x0, 5
        sw   x2, 0(x1)
        addi x3, x0, 1
        """,
        {1: 4096, 2: 5},
        fault=MemoryFaultKind.OUT_OF_BOUNDS,
    ),
}

CONFIGS = [
    pytest.param(kind, stage, forwarding, id=f"{kind.value}-{stage.value}-fwd{int(forwarding)}")
    for kind in PredictorKind
    for stage in (Stage.ID, Stage.EX, Stage.MEM)
    for forwarding in (True, False)
]


def run(program: Program, kind: PredictorKind, stage: Stage, forwarding: bool) -> PipelineResult:
    config = PipelineConfig(
        forwarding=forwarding,
        predictor=kind,
        branch_resolution_stage=stage,
        initial_memory=dict(program.initial_memory),
    )
    return run_pipeline(assemble(program.source), config)


def assert_expected_state(registers: tuple[int, ...], memory: dict[int, int], p: Program) -> None:
    expected_registers = [p.registers.get(r, 0) for r in range(32)]
    assert [to_signed(v) for v in registers] == expected_registers
    nonzero = {a: to_signed(v) for a, v in memory.items() if v}
    assert nonzero == {a: v for a, v in p.memory.items() if v}


@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_reference_interpreter_matches_hand_computed_state(name: str) -> None:
    program = PROGRAMS[name]
    result = run_program(program.source, ReferenceConfig(initial_memory=program.initial_memory))

    assert_expected_state(result.registers, dict(result.memory), program)
    assert (result.fault.kind if result.fault else None) == program.fault


@pytest.mark.parametrize(("kind", "stage", "forwarding"), CONFIGS)
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_pipeline_is_correct_in_every_configuration(
    name: str, kind: PredictorKind, stage: Stage, forwarding: bool
) -> None:
    program = PROGRAMS[name]
    result = run(program, kind, stage, forwarding)

    expected_status = PipelineStatus.FAULTED if program.fault else PipelineStatus.HALTED
    assert result.status is expected_status
    report = compare_with_reference(result)
    assert report.matches, report.describe()
    assert_expected_state(result.registers, dict(result.memory), program)
    for check in ALL_CHECKS:
        check(result)


@pytest.mark.parametrize(("kind", "stage", "forwarding"), CONFIGS)
def test_live_statistics_survive_rewinds(
    kind: PredictorKind, stage: Stage, forwarding: bool
) -> None:
    # Live (incremental) statistics after stepping and rewinding to arbitrary
    # cycles must equal the specification fold over the kept history.
    config = PipelineConfig(forwarding=forwarding, predictor=kind, branch_resolution_stage=stage)
    for name in ("repeated mispredictions", "wrong-path memory operations", "load-use hazards"):
        program = PROGRAMS[name]
        processor = PipelineProcessor(
            assemble(program.source),
            dataclasses.replace(config, initial_memory=program.initial_memory),
        )
        final = processor.run()
        for target in sorted({final.total_cycles // 2, 3, 1, final.total_cycles - 1, 0}):
            processor.rewind(target)
            history = processor.snapshots
            expected = compute_stats(
                history, processor.result().timeline, target, final.program.end_pc
            )
            assert processor.stats == expected, (name, target)
            processor.run()
            assert processor.stats == final.stats


@pytest.mark.parametrize("stage", [Stage.ID, Stage.EX, Stage.MEM])
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_timeline_window_equals_filtered_full_timeline(name: str, stage: Stage) -> None:
    program = PROGRAMS[name]
    processor = PipelineProcessor(
        assemble(program.source),
        PipelineConfig(
            predictor=PredictorKind.ALWAYS_NOT_TAKEN,
            branch_resolution_stage=stage,
            initial_memory=program.initial_memory,
        ),
    )
    full = processor.run()
    last = full.total_cycles
    for first, final in {(1, last), (1, 3), (last // 2, last // 2 + 4), (last, last), (0, 0)}:

        def inside(visits: tuple[StageVisit, ...], lo: int = first, hi: int = final) -> bool:
            return any(lo <= v.cycle <= hi for v in visits)

        timeline, ghosts, branches = processor.timeline_window(first, final)
        assert timeline == tuple(t for t in full.timeline if inside(t.visits))
        assert ghosts == tuple(g for g in full.ghosts if inside(g.visits))
        assert branches == tuple(b for b in full.branches if first <= b.cycle <= final)


@pytest.mark.parametrize(("kind", "stage", "forwarding"), CONFIGS)
def test_wrong_path_instructions_never_commit(
    kind: PredictorKind, stage: Stage, forwarding: bool
) -> None:
    for name in ("wrong-path memory operations", "wrong-path register writes"):
        result = run(PROGRAMS[name], kind, stage, forwarding)
        squashed = {t.seq for t in result.timeline if t.fate is Fate.SQUASHED}
        writes = [
            e
            for s in result.snapshots
            for e in s.events
            if isinstance(e, RegisterWriteEvent | MemoryWriteEvent)
        ]

        assert squashed, f"{name}: expected wrong-path instructions under {kind}/{stage}"
        assert not [e for e in writes if e.seq in squashed]
        assert result.fault is None
