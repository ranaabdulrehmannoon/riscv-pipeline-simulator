"""Pipeline behaviour: stages, forwarding, stalls, bubbles, flushes, draining, termination."""

import dataclasses
import itertools

import pytest

from app.simulation.assembler import assemble
from app.simulation.errors import ConfigurationError, InterpreterStateError
from app.simulation.hazards import DependencyKind, ForwardPath, Resolution, StallReason
from app.simulation.pipeline import (
    Bubble,
    BubbleReason,
    Fate,
    IfIdLatch,
    PipelineConfig,
    PipelineProcessor,
    PipelineStatus,
    SlotKind,
    SlotStatus,
    format_cycle,
    format_pipeline_diagram,
)
from app.simulation.pipeline.events import (
    FlushEvent,
    ForwardEvent,
    HaltEvent,
    HazardEvent,
    RegisterWriteEvent,
    StallEvent,
)
from app.simulation.stages import STAGES, Stage
from app.simulation.state import MemoryFaultKind
from app.simulation.verification import compare_with_reference
from tests.simulation.pipeline_helpers import diagram, events, pipe

# ---------------------------------------------------------------- structure


def test_reset_snapshot_is_an_empty_pipeline() -> None:
    result = pipe("addi x1, x0, 1", registers={5: 9})
    reset = result.snapshot(0)

    assert reset.status is PipelineStatus.READY
    assert [v.kind for v in reset.stages] == [SlotKind.EMPTY] * 5
    assert not reset.latches.holds_instruction()
    assert reset.registers[5] == 9
    assert reset.events == ()


def test_five_instructions_occupy_five_stages_simultaneously() -> None:
    result = pipe("\n".join(f"addi x{i}, x0, {i}" for i in range(1, 6)))
    cycle5 = result.snapshot(5)

    assert [(v.stage, v.seq) for v in cycle5.stages] == [
        (Stage.IF, 4),
        (Stage.ID, 3),
        (Stage.EX, 2),
        (Stage.MEM, 1),
        (Stage.WB, 0),
    ]
    assert all(v.status is SlotStatus.NORMAL for v in cycle5.stages)


def test_single_instruction_takes_five_cycles() -> None:
    result = pipe("addi x1, x0, 7")

    assert result.total_cycles == 5
    assert result.register(1) == 7
    assert [result.snapshot(c).stage(s).seq for c, s in zip(range(1, 6), STAGES, strict=True)] == [
        0
    ] * 5


def test_instructions_never_skip_stages() -> None:
    result = pipe(
        "lw x1, 0(x0)\nadd x2, x1, x1\nbeq x2, x0, end\naddi x3, x0, 1\nsw x3, 4(x0)\nend:",
        forwarding=False,
    )

    for entry in result.timeline:
        cycles = [v.cycle for v in entry.visits]
        assert cycles == list(range(cycles[0], cycles[0] + len(cycles)))
        positions = [v.stage.position for v in entry.visits]
        assert all(b - a in (0, 1) for a, b in itertools.pairwise(positions))
        for previous, current in zip(entry.visits, entry.visits[1:], strict=False):
            if current.stage is previous.stage:
                assert previous.status is SlotStatus.STALLED


def test_stable_sequence_ids_follow_fetch_order() -> None:
    result = pipe("addi x1, x0, 1\naddi x2, x1, 1\naddi x3, x2, 1")

    assert [t.seq for t in result.timeline] == [0, 1, 2]
    assert [t.instruction.id for t in result.timeline] == [0, 1, 2]
    seen = {
        (view.seq, view.instruction.id)
        for snapshot in result.snapshots
        for view in snapshot.stages
        if view.seq is not None and view.instruction is not None
    }
    assert seen == {(0, 0), (1, 1), (2, 2)}


def test_x0_stays_zero_and_creates_no_hazards() -> None:
    result = pipe("addi x0, x0, 5\nadd x1, x0, x0\nlw x0, 0(x0)\nadd x2, x0, x0", memory={0: 3})

    assert result.registers[:3] == (0, 0, 0)
    assert events(result, HazardEvent) == []
    assert events(result, StallEvent) == []
    writes = [e for e in events(result, RegisterWriteEvent) if isinstance(e, RegisterWriteEvent)]
    assert [w.discarded for w in writes] == [True, False, True, False]
    assert all(s.registers[0] == 0 for s in result.snapshots)


# ---------------------------------------------------------------- forwarding


def test_ex_to_ex_and_mem_to_ex_forwarding_events() -> None:
    result = pipe(
        "add x1, x2, x3\nsub x4, x1, x5\nor x6, x1, x7\nand x8, x1, x9",
        registers={2: 10, 3: 5, 5: 1, 7: 2, 9: 0xFF},
    )
    forwards = [e for e in events(result, ForwardEvent) if isinstance(e, ForwardEvent)]

    observed = [
        (f.cycle, f.consumer_seq, f.producer_seq, f.register, f.path, f.value) for f in forwards
    ]
    assert observed == [
        (4, 1, 0, 1, ForwardPath.EX_MEM_TO_EX, 15),
        (5, 2, 0, 1, ForwardPath.MEM_WB_TO_EX, 15),
    ]
    # 'and' reads x1 in ID during cycle 5, when WB writes it (split-cycle register file).
    assert result.registers[4] == 14
    assert result.registers[6] == 15
    assert result.registers[8] == 15 & 0xFF
    hazards = [e for e in events(result, HazardEvent) if isinstance(e, HazardEvent)]
    assert [(h.cycle, h.kind, h.resolution) for h in hazards] == [
        (3, DependencyKind.EX_DEPENDENCY, Resolution.FORWARD),
        (4, DependencyKind.MEM_DEPENDENCY, Resolution.FORWARD),
    ]


def test_forwarding_priority_uses_the_most_recent_write() -> None:
    source = "addi x1, x0, 1\naddi x1, x0, 2\nadd x2, x1, x1"
    on = pipe(source)
    off = pipe(source, forwarding=False)

    forwards = [e for e in events(on, ForwardEvent) if isinstance(e, ForwardEvent)]
    assert {(f.producer_seq, f.path, f.value) for f in forwards} == {
        (1, ForwardPath.EX_MEM_TO_EX, 2)
    }
    assert on.register(2) == 4
    assert off.register(2) == 4
    assert off.stats.stall_cycles == 2


def test_consecutive_writes_to_same_register() -> None:
    source = "addi x1, x0, 1\naddi x1, x1, 1\naddi x1, x1, 1\naddi x1, x1, 1"

    on = pipe(source)
    off = pipe(source, forwarding=False)

    assert on.register(1) == off.register(1) == 4
    assert on.stats.stall_cycles == 0
    assert on.stats.forwards_ex_mem == 3
    assert off.stats.stall_cycles == 6  # 2 per dependent instruction


def test_instruction_with_two_producers() -> None:
    result = pipe("addi x1, x0, 3\naddi x2, x0, 4\nadd x3, x1, x2")
    forwards = [e for e in events(result, ForwardEvent) if isinstance(e, ForwardEvent)]

    assert {(f.operand, f.register, f.path) for f in forwards} == {
        ("rs1", 1, ForwardPath.MEM_WB_TO_EX),
        ("rs2", 2, ForwardPath.EX_MEM_TO_EX),
    }
    assert result.register(3) == 7


def test_store_data_and_address_are_forwarded() -> None:
    result = pipe("addi x5, x0, 8\naddi x1, x0, 7\nsw x1, 0(x5)")
    forwards = [e for e in events(result, ForwardEvent) if isinstance(e, ForwardEvent)]

    assert {(f.operand, f.path) for f in forwards} == {
        ("rs1", ForwardPath.MEM_WB_TO_EX),
        ("rs2", ForwardPath.EX_MEM_TO_EX),
    }
    assert result.memory == {8: 7}
    assert result.stats.stall_cycles == 0


def test_store_of_freshly_loaded_value_stalls_once() -> None:
    result = pipe("lw x1, 0(x0)\nsw x1, 4(x0)", memory={0: 42})

    assert result.stats.load_use_stall_cycles == 1
    assert result.memory == {0: 42, 4: 42}


def test_disabled_forwarding_never_forwards() -> None:
    result = pipe("add x1, x2, x3\nsub x4, x1, x5\nor x6, x1, x7", forwarding=False)

    assert events(result, ForwardEvent) == []
    stalls = [e for e in events(result, StallEvent) if isinstance(e, StallEvent)]
    assert {s.reason for s in stalls} == {StallReason.NO_FORWARDING}


# ---------------------------------------------------------------- stalls and bubbles


def test_load_use_stall_details() -> None:
    result = pipe("lw x1, 0(x2)\nadd x3, x1, x4\nsub x5, x6, x7", memory={0: 6}, registers={4: 1})
    (stall,) = [e for e in events(result, StallEvent) if isinstance(e, StallEvent)]

    # Which instruction, caused by which, through which register, for how long.
    assert (stall.cycle, stall.consumer_seq, stall.producer_seq) == (3, 1, 0)
    assert stall.registers == (1,)
    assert stall.producer_stage is Stage.EX
    assert stall.reason is StallReason.LOAD_USE
    assert stall.remaining_cycles == 1
    # Which pipeline registers are held and where the bubble goes.
    assert stall.held_registers == ("PC", "IF/ID")
    assert stall.held_seqs == (1, 2)
    assert stall.bubble_inserted_into == "ID/EX"
    assert "x1" in stall.message
    assert "lw x1, 0(x2)" in stall.message

    cycle3, cycle4 = result.snapshot(3), result.snapshot(4)
    assert cycle3.stage(Stage.ID).status is SlotStatus.STALLED
    assert cycle3.stage(Stage.IF).status is SlotStatus.STALLED
    assert cycle3.latches.id_ex == Bubble(BubbleReason.STALL, 1)
    assert cycle3.latches.if_id == result.snapshot(2).latches.if_id  # IF/ID held
    assert cycle3.next_pc == cycle3.fetch_pc  # PC held
    assert cycle4.stage(Stage.EX).kind is SlotKind.BUBBLE
    assert cycle4.stage(Stage.EX).bubble_reason is BubbleReason.STALL
    assert result.snapshot(5).stage(Stage.MEM).kind is SlotKind.BUBBLE  # bubble moves on
    assert result.register(3) == 7


def test_held_instruction_keeps_its_sequence_number() -> None:
    result = pipe("lw x1, 0(x0)\nadd x3, x1, x1\nsub x5, x6, x7")
    if_seqs = [result.snapshot(c).stage(Stage.IF).seq for c in (3, 4)]

    assert if_seqs == [2, 2]
    assert len(result.timeline) == 3


def test_stall_events_explain_no_forwarding_wait() -> None:
    result = pipe("add x1, x2, x3\nsub x4, x1, x5", forwarding=False)
    stalls = [e for e in events(result, StallEvent) if isinstance(e, StallEvent)]

    assert [(s.producer_stage, s.remaining_cycles) for s in stalls] == [
        (Stage.EX, 2),
        (Stage.MEM, 1),
    ]
    assert "Forwarding is off" in stalls[0].message


# ---------------------------------------------------------------- control flow


def test_taken_branch_squashes_wrong_path_without_side_effects() -> None:
    result = pipe("beq x0, x0, skip\naddi x5, x0, 1\nsw x5, 0(x0)\nskip: addi x6, x0, 2")
    (flush,) = [e for e in events(result, FlushEvent) if isinstance(e, FlushEvent)]

    assert flush.squashed_seqs == (1, 2)
    assert flush.flushed_stages == (Stage.IF, Stage.ID)
    assert flush.redirect_pc == 12
    assert [t.fate for t in result.timeline] == [
        Fate.RETIRED,
        Fate.SQUASHED,
        Fate.SQUASHED,
        Fate.RETIRED,
    ]
    assert result.register(5) == 0
    assert result.memory == {}
    assert result.register(6) == 2
    assert result.stats.squashed_instructions == 2
    writers = {
        e.seq for e in events(result, RegisterWriteEvent) if isinstance(e, RegisterWriteEvent)
    }
    assert writers == {3}  # beq writes nothing; squashed instructions never write


def test_flush_cancels_a_stall_in_the_same_cycle() -> None:
    # 'add' (wrong path) would stall on the load, but the taken branch squashes it first.
    result = pipe("lw x1, 0(x0)\nbeq x0, x0, end\nadd x2, x1, x1\nend:")

    assert result.stats.stall_cycles == 0
    assert result.register(2) == 0
    assert compare_with_reference(result).matches


def test_not_taken_branch_costs_nothing() -> None:
    result = pipe("bne x0, x0, end\naddi x1, x0, 1\nend:")

    assert events(result, FlushEvent) == []
    assert result.total_cycles == 2 + 4


def test_loop_matches_reference() -> None:
    result = pipe(
        "addi x1, x0, 5\naddi x2, x0, 0\nloop: add x2, x2, x1\naddi x1, x1, -1\nbne x1, x0, loop"
    )

    assert result.register(2) == 15
    assert result.stats.branches == 5
    assert result.stats.taken_branches == 4
    assert result.stats.flushes == 4
    assert compare_with_reference(result).matches


# ---------------------------------------------------------------- draining and termination


def test_pipeline_drains_before_halting() -> None:
    result = pipe("addi x1, x0, 1\naddi x2, x0, 2")

    assert [s.status for s in result.snapshots] == [
        PipelineStatus.READY,
        PipelineStatus.RUNNING,
        PipelineStatus.DRAINING,
        PipelineStatus.DRAINING,
        PipelineStatus.DRAINING,
        PipelineStatus.DRAINING,
        PipelineStatus.HALTED,
    ]
    last = result.snapshot(6)
    assert not last.latches.holds_instruction()
    assert next(e for e in last.events if isinstance(e, HaltEvent)).total_cycles == 6
    assert last.stage(Stage.WB).seq == 1  # the final cycle retires the last instruction


def test_infinite_loop_stops_at_cycle_limit() -> None:
    result = pipe("loop: beq x0, x0, loop", max_cycles=40)

    assert result.status is PipelineStatus.LIMIT_EXCEEDED
    assert result.total_cycles == 40
    assert not compare_with_reference(result).comparable


def test_no_step_after_completion() -> None:
    processor = PipelineProcessor(assemble("addi x1, x0, 1"))
    processor.run()

    with pytest.raises(InterpreterStateError, match="already finished"):
        processor.step()


def test_step_by_step_matches_run() -> None:
    program = assemble("lw x1, 0(x0)\nadd x2, x1, x1")
    stepper = PipelineProcessor(program)
    while not stepper.status.is_terminal:
        stepper.step()

    assert stepper.result() == PipelineProcessor(program).run()


def test_precise_memory_fault() -> None:
    result = pipe("addi x1, x0, 7\nsw x1, 0(x0)\naddi x2, x0, 3\nsw x1, 0(x2)\naddi x3, x0, 9")

    assert result.status is PipelineStatus.FAULTED
    assert result.fault is not None
    assert result.fault.kind is MemoryFaultKind.MISALIGNED
    assert result.fault.address == 3
    assert result.registers[1:4] == (7, 3, 0)
    assert result.memory == {0: 7}
    assert compare_with_reference(result).matches


def test_invalid_configuration() -> None:
    with pytest.raises(ConfigurationError, match="max_cycles"):
        PipelineConfig(max_cycles=0)


# ---------------------------------------------------------------- snapshots


def test_snapshots_are_immutable_and_memory_is_copy_on_write() -> None:
    result = pipe("addi x1, x0, 1\nsw x1, 0(x0)\naddi x1, x0, 2\nsw x1, 0(x0)")
    first_store_cycle = 2 + 3  # sw #1 is in MEM in cycle 5

    assert result.snapshot(first_store_cycle).memory == {0: 1}
    assert result.snapshot(result.total_cycles).memory == {0: 2}
    snapshot = result.snapshot(3)
    with pytest.raises(dataclasses.FrozenInstanceError):
        snapshot.cycle = 99  # type: ignore[misc]
    with pytest.raises(TypeError):
        snapshot.memory[0] = 5  # type: ignore[index]


def test_latched_if_id_holds_fetched_instruction() -> None:
    result = pipe("addi x1, x0, 1\naddi x2, x0, 2")

    latch = result.snapshot(1).latches.if_id
    assert isinstance(latch, IfIdLatch)
    assert (latch.seq, latch.pc) == (0, 0)


def test_text_renderings() -> None:
    result = pipe("lw x1, 0(x0)\nadd x2, x1, x1")

    text = format_pipeline_diagram(result)
    assert "ID*" in text
    assert text.splitlines()[0].split() == [str(c) for c in range(1, result.total_cycles + 1)]
    cycle = format_cycle(result.snapshot(3))
    assert "MEM: -" in cycle
    assert "Stall:" in cycle
    assert diagram(result)[1].startswith(". IF ID* ID EX")
