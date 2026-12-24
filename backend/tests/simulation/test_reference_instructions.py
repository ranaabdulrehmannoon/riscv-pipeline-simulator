"""Reference interpreter: semantics of every instruction, run end to end.

Expected values are worked out by hand; 32-bit patterns are written in hex.
"""

import pytest

from tests.simulation.helpers import run

# ---------------------------------------------------------------- arithmetic / logic


@pytest.mark.parametrize(
    ("source", "x1", "x2", "expected_x3"),
    [
        ("add x3, x1, x2", 7, 5, 12),
        ("add x3, x1, x2", -7, 5, 0xFFFFFFFE),  # -2
        ("add x3, x1, x2", -3, -4, 0xFFFFFFF9),  # -7
        ("sub x3, x1, x2", 5, 7, 0xFFFFFFFE),  # -2
        ("sub x3, x1, x2", -5, -7, 2),
        ("and x3, x1, x2", 0b1100, 0b1010, 0b1000),
        ("and x3, x1, x2", -1, 0x0F0F, 0x0F0F),
        ("or x3, x1, x2", 0b1100, 0b1010, 0b1110),
        ("or x3, x1, x2", 0xF0000000, 0x0F, 0xF000000F),
        ("xor x3, x1, x2", 0b1100, 0b1010, 0b0110),
        ("xor x3, x1, x2", -1, 0x12345678, 0xEDCBA987),
        ("slt x3, x1, x2", -5, 3, 1),
        ("slt x3, x1, x2", 3, -5, 0),
        ("slt x3, x1, x2", 4, 4, 0),
        ("slt x3, x1, x2", 0x80000000, 0x7FFFFFFF, 1),  # signed: INT_MIN < INT_MAX
        ("slt x3, x1, x2", 0xFFFFFFFF, 0, 1),  # signed: -1 < 0 (unsigned would be 0)
    ],
)
def test_register_register_instructions(source: str, x1: int, x2: int, expected_x3: int) -> None:
    result = run(source, registers={1: x1, 2: x2})

    assert result.register(3) == expected_x3
    assert result.register(1) == x1 % 2**32  # sources untouched
    assert result.register(2) == x2 % 2**32


@pytest.mark.parametrize(
    ("immediate", "x1", "expected"),
    [
        ("5", 10, 15),
        ("-15", 10, 0xFFFFFFFB),  # -5
        ("-1", 0, 0xFFFFFFFF),
        ("-2048", 0, 0xFFFFF800),
        ("2047", 1, 2048),
        ("0x10", 0, 16),
    ],
)
def test_addi_with_positive_and_negative_immediates(immediate: str, x1: int, expected: int) -> None:
    assert run(f"addi x2, x1, {immediate}", registers={1: x1}).register(2) == expected


# ---------------------------------------------------------------- 32-bit overflow


@pytest.mark.parametrize(
    ("source", "registers", "expected", "signed"),
    [
        ("add x3, x1, x2", {1: 0x7FFFFFFF, 2: 1}, 0x80000000, -2147483648),
        ("add x3, x1, x2", {1: 0xFFFFFFFF, 2: 0xFFFFFFFF}, 0xFFFFFFFE, -2),
        ("add x3, x1, x2", {1: 0x80000000, 2: 0x80000000}, 0, 0),
        ("sub x3, x1, x2", {1: 0x80000000, 2: 1}, 0x7FFFFFFF, 2147483647),
        ("sub x3, x1, x2", {1: 0, 2: 0x80000000}, 0x80000000, -2147483648),
        ("addi x3, x1, 1", {1: 0x7FFFFFFF}, 0x80000000, -2147483648),
        ("addi x3, x1, -1", {1: 0x80000000}, 0x7FFFFFFF, 2147483647),
    ],
)
def test_32_bit_wraparound(
    source: str, registers: dict[int, int], expected: int, signed: int
) -> None:
    result = run(source, registers=registers)

    assert result.register(3) == expected
    assert result.signed_register(3) == signed


def test_overflow_is_explained_in_trace() -> None:
    result = run("add x3, x1, x2", registers={1: 0x7FFFFFFF, 2: 1})

    assert "signed overflow: 2147483648 wraps around to -2147483648" in result.trace[0].explanation


# ---------------------------------------------------------------- x0 protection


@pytest.mark.parametrize(
    "source",
    ["addi x0, x0, 5", "add x0, x1, x1", "sub x0, x0, x1", "lw x0, 0(x0)", "slt x0, x0, x1"],
)
def test_writes_to_x0_are_discarded(source: str) -> None:
    result = run(source, registers={1: 9}, memory={0: 77})

    assert result.register(0) == 0
    write = result.trace[0].register_write
    assert write is not None
    assert write.discarded
    assert "hard-wired to 0" in result.trace[0].explanation


def test_x0_reads_zero_after_attempted_write() -> None:
    result = run("addi x0, x0, 5\naddi x1, x0, 0\nadd x2, x0, x0")

    assert result.registers[:3] == (0, 0, 0)


# ---------------------------------------------------------------- loads / stores


def test_store_then_load_roundtrip() -> None:
    result = run("sw x1, 8(x0)\nlw x2, 8(x0)", registers={1: -123})

    assert result.memory == {8: 0xFFFFFF85}
    assert result.register(2) == 0xFFFFFF85
    assert result.signed_register(2) == -123


def test_load_uses_base_plus_negative_offset() -> None:
    result = run("lw x2, -4(x1)", registers={1: 16}, memory={12: 4242})

    entry = result.trace[0]
    assert result.register(2) == 4242
    assert entry.memory_read is not None
    assert (entry.memory_read.address, entry.memory_read.value) == (12, 4242)


def test_store_records_old_and_new_value() -> None:
    result = run("sw x2, 4(x1)", registers={1: 8, 2: 5}, memory={12: 9})

    write = result.trace[0].memory_write
    assert write is not None
    assert (write.address, write.old, write.new) == (12, 9, 5)
    assert result.memory == {12: 5}


def test_load_of_uninitialised_memory_reads_zero() -> None:
    assert run("lw x1, 100(x0)", registers={1: 5}).register(1) == 0


def test_last_word_of_memory_is_accessible() -> None:
    result = run("sw x1, 60(x0)\nlw x2, 60(x0)", registers={1: 3}, data_memory_size=64)

    assert result.register(2) == 3


# ---------------------------------------------------------------- branches

BRANCH_PROGRAM = """
    {op} x1, x2, skip
    addi x3, x0, 1      # runs only when the branch is not taken
skip:
    addi x4, x0, 1      # always runs
"""


@pytest.mark.parametrize(
    ("op", "x1", "x2", "taken"),
    [
        ("beq", 5, 5, True),
        ("beq", 5, 6, False),
        ("beq", -1, 0xFFFFFFFF, True),  # same bit pattern
        ("bne", 5, 6, True),
        ("bne", 5, 5, False),
        ("blt", -1, 0, True),  # signed: -1 < 0
        ("blt", 0, -1, False),
        ("blt", 5, 5, False),
        ("blt", 0x80000000, 1, True),  # INT_MIN < 1 (unsigned compare would say no)
        ("bge", 5, 5, True),
        ("bge", 0, -1, True),  # signed: 0 >= -1
        ("bge", -1, 0, False),
        ("bge", 0x7FFFFFFF, 0x80000000, True),  # INT_MAX >= INT_MIN
    ],
)
def test_branch_taken_and_not_taken(op: str, x1: int, x2: int, taken: bool) -> None:
    result = run(BRANCH_PROGRAM.format(op=op), registers={1: x1, 2: x2})

    branch = result.trace[0].branch
    assert branch is not None
    assert branch.taken is taken
    assert branch.target_pc == 8
    assert result.trace[0].next_pc == (8 if taken else 4)
    assert result.register(3) == (0 if taken else 1)
    assert result.register(4) == 1
    assert result.steps == (2 if taken else 3)
    assert ("Branch taken" if taken else "Branch not taken") in result.trace[0].explanation
