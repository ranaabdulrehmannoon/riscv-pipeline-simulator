"""Cycle-exact timing against hand-derived diagrams (PIPELINE_DESIGN sections 4.3 and 9)."""

import pytest

from app.simulation.pipeline.events import StallEvent
from tests.simulation.pipeline_helpers import assert_cycle_accounting, diagram, events, pipe


def test_independent_instructions_overlap_one_per_cycle() -> None:
    result = pipe("addi x1, x0, 1\naddi x2, x0, 2\naddi x3, x0, 3\naddi x4, x0, 4")

    assert diagram(result) == [
        "IF ID EX MEM WB . . .",
        ". IF ID EX MEM WB . .",
        ". . IF ID EX MEM WB .",
        ". . . IF ID EX MEM WB",
    ]
    assert result.total_cycles == 8
    assert_cycle_accounting(result)


def test_design_example_9_1_forwarding() -> None:
    result = pipe("add x1, x2, x3\nsub x4, x1, x5\nor x6, x1, x7\nand x8, x1, x9")

    assert diagram(result) == [
        "IF ID EX MEM WB . . .",
        ". IF ID EX MEM WB . .",
        ". . IF ID EX MEM WB .",
        ". . . IF ID EX MEM WB",
    ]
    assert result.stats.stall_cycles == 0


def test_design_example_9_2_load_use() -> None:
    result = pipe("lw x1, 0(x2)\nadd x3, x1, x4\nsub x5, x6, x7")

    assert diagram(result) == [
        "IF ID EX MEM WB . . .",
        ". IF ID* ID EX MEM WB .",
        ". . IF* IF ID EX MEM WB",
    ]
    assert (result.stats.stall_cycles, result.stats.load_use_stall_cycles) == (1, 1)
    assert_cycle_accounting(result)


def test_design_example_9_3_no_forwarding() -> None:
    result = pipe("add x1, x2, x3\nsub x4, x1, x5", forwarding=False)

    assert diagram(result) == [
        "IF ID EX MEM WB . . .",
        ". IF ID* ID* ID EX MEM WB",
    ]
    assert result.stats.stall_cycles == 2
    assert_cycle_accounting(result)


def test_design_example_9_4_taken_branch_flushes_two_stages() -> None:
    result = pipe("beq x1, x1, L\naddi x5, x0, 1\naddi x6, x0, 1\nL: addi x7, x0, 1")

    assert diagram(result) == [
        "IF ID EX MEM WB . . .",
        ". IF IDx . . . . .",
        ". . IFx . . . . .",
        ". . . IF ID EX MEM WB",
    ]
    assert result.stats.control_stall_cycles == 2
    assert_cycle_accounting(result)


FILLER = "add x20, x21, x22"


@pytest.mark.parametrize(
    ("producer", "distance", "forwarding", "expected_stalls"),
    [
        # PIPELINE_DESIGN 4.3, "forwarding on, need = EX" column
        ("add x1, x2, x3", 1, True, 0),
        ("add x1, x2, x3", 2, True, 0),
        ("lw x1, 0(x2)", 1, True, 1),
        ("lw x1, 0(x2)", 2, True, 0),
        ("lw x1, 0(x2)", 3, True, 0),
        # "forwarding off" column
        ("add x1, x2, x3", 1, False, 2),
        ("add x1, x2, x3", 2, False, 1),
        ("add x1, x2, x3", 3, False, 0),
        ("lw x1, 0(x2)", 1, False, 2),
        ("lw x1, 0(x2)", 2, False, 1),
        ("lw x1, 0(x2)", 3, False, 0),
    ],
)
@pytest.mark.parametrize(
    "consumer",
    # bne x1, x1, 4 is never taken, so control flow stays sequential.
    ["add x5, x1, x6", "addi x5, x1, 1", "sw x1, 0(x6)", "lw x5, 0(x1)", "bne x1, x1, 4"],
)
def test_stall_count_table(
    producer: str, distance: int, forwarding: bool, expected_stalls: int, consumer: str
) -> None:
    lines = [producer, *[FILLER] * (distance - 1), consumer]
    result = pipe("\n".join(lines), forwarding=forwarding)

    assert result.stats.stall_cycles == expected_stalls
    assert_cycle_accounting(result)


def test_announced_remaining_cycles_match_actual_stalls() -> None:
    result = pipe("add x1, x2, x3\nsub x4, x1, x5", forwarding=False)

    stalls = events(result, StallEvent)
    assert [(s.cycle, s.remaining_cycles) for s in stalls if isinstance(s, StallEvent)] == [
        (3, 2),
        (4, 1),
    ]
