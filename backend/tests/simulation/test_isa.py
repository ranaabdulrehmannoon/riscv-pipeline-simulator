"""ISA table, 32-bit value helpers and instruction semantics.

Expected values are worked out by hand (see the comments), not computed with
the helpers under test.
"""

import pytest

from app.simulation.isa import (
    OPCODE_SPECS,
    InstructionFormat,
    Opcode,
    effective_address,
    evaluate_branch,
    execute_alu,
    format_hex,
    to_signed,
    to_u32,
)
from app.simulation.isa.values import fits_signed, is_valid_word_input


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, 0),
        (5, 5),
        (-1, 0xFFFFFFFF),
        (-2, 0xFFFFFFFE),
        (2**32, 0),
        (2**32 + 7, 7),
        (-(2**31), 0x80000000),
    ],
)
def test_to_u32(value: int, expected: int) -> None:
    assert to_u32(value) == expected


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        (0x00000000, 0),
        (0x7FFFFFFF, 2147483647),
        (0x80000000, -2147483648),
        (0xFFFFFFFF, -1),
        (0xFFFFFFFE, -2),
    ],
)
def test_to_signed(pattern: int, expected: int) -> None:
    assert to_signed(pattern) == expected


def test_value_predicates_and_format() -> None:
    assert fits_signed(2047, 12)
    assert not fits_signed(2048, 12)
    assert fits_signed(-2048, 12)
    assert is_valid_word_input(-(2**31))
    assert is_valid_word_input(2**32 - 1)
    assert not is_valid_word_input(2**32)
    assert not is_valid_word_input(-(2**31) - 1)
    assert format_hex(255) == "0x000000FF"
    assert format_hex(-1) == "0xFFFFFFFF"


@pytest.mark.parametrize(
    ("opcode", "lhs", "rhs", "expected"),
    [
        (Opcode.ADD, 2, 3, 5),
        (Opcode.ADD, 0x7FFFFFFF, 1, 0x80000000),  # signed overflow wraps to INT_MIN
        (Opcode.ADD, 0xFFFFFFFF, 1, 0),  # -1 + 1
        (Opcode.ADD, 0xFFFFFFF9, 5, 0xFFFFFFFE),  # -7 + 5 = -2
        (Opcode.SUB, 5, 7, 0xFFFFFFFE),  # -2
        (Opcode.SUB, 0x80000000, 1, 0x7FFFFFFF),  # INT_MIN - 1 wraps to INT_MAX
        (Opcode.SUB, 0, 0x80000000, 0x80000000),  # -INT_MIN == INT_MIN
        (Opcode.AND, 0b1100, 0b1010, 0b1000),
        (Opcode.OR, 0b1100, 0b1010, 0b1110),
        (Opcode.XOR, 0b1100, 0b1010, 0b0110),
        (Opcode.AND, 0xFFFF0000, 0x0F0F0F0F, 0x0F0F0000),
        (Opcode.OR, 0xF0000000, 0x0000000F, 0xF000000F),
        (Opcode.XOR, 0xFFFFFFFF, 0x12345678, 0xEDCBA987),
        (Opcode.SLT, 0xFFFFFFFF, 1, 1),  # -1 < 1
        (Opcode.SLT, 1, 0xFFFFFFFF, 0),  # 1 < -1 is false
        (Opcode.SLT, 0x80000000, 0x7FFFFFFF, 1),  # INT_MIN < INT_MAX (unsigned would be 0)
        (Opcode.SLT, 5, 5, 0),
        (Opcode.ADDI, 0, -1, 0xFFFFFFFF),  # raw negative immediate accepted
        (Opcode.ADDI, 10, -15, 0xFFFFFFFB),  # -5
    ],
)
def test_execute_alu(opcode: Opcode, lhs: int, rhs: int, expected: int) -> None:
    assert execute_alu(opcode, lhs, rhs) == expected


@pytest.mark.parametrize(
    ("opcode", "lhs", "rhs", "taken"),
    [
        (Opcode.BEQ, 5, 5, True),
        (Opcode.BEQ, 5, 6, False),
        (Opcode.BNE, 5, 6, True),
        (Opcode.BNE, 5, 5, False),
        (Opcode.BLT, 0xFFFFFFFF, 0, True),  # -1 < 0 (signed)
        (Opcode.BLT, 0, 0xFFFFFFFF, False),
        (Opcode.BLT, 3, 3, False),
        (Opcode.BLT, 0x80000000, 1, True),  # INT_MIN < 1
        (Opcode.BGE, 3, 3, True),
        (Opcode.BGE, 0, 0xFFFFFFFF, True),  # 0 >= -1
        (Opcode.BGE, 0x80000000, 0, False),  # INT_MIN >= 0 is false
    ],
)
def test_evaluate_branch(opcode: Opcode, lhs: int, rhs: int, taken: bool) -> None:
    assert evaluate_branch(opcode, lhs, rhs) is taken


def test_semantics_reject_wrong_instruction_class() -> None:
    with pytest.raises(ValueError, match="not an ALU instruction"):
        execute_alu(Opcode.BEQ, 1, 2)
    with pytest.raises(ValueError, match="not a branch instruction"):
        evaluate_branch(Opcode.ADD, 1, 2)


def test_effective_address_wraps_modulo_2_pow_32() -> None:
    assert effective_address(0x10, 8) == 0x18
    assert effective_address(16, -4) == 12
    assert effective_address(0, -4) == 0xFFFFFFFC


def test_opcode_table_is_complete_and_consistent() -> None:
    assert {op.value for op in OPCODE_SPECS} == {
        "add", "sub", "and", "or", "xor", "slt", "addi",
        "lw", "sw", "beq", "bne", "blt", "bge",
    }  # fmt: skip
    for spec in OPCODE_SPECS.values():
        if spec.format is InstructionFormat.R:
            assert (spec.reads_rs1, spec.reads_rs2, spec.writes_rd) == (True, True, True)
        if spec.is_branch:
            assert spec.format is InstructionFormat.B
            assert not spec.writes_rd
    assert OPCODE_SPECS[Opcode.ADDI].reads_rs2 is False
    assert OPCODE_SPECS[Opcode.LW].is_load
    assert OPCODE_SPECS[Opcode.LW].writes_rd
    assert OPCODE_SPECS[Opcode.SW].is_store
    assert not OPCODE_SPECS[Opcode.SW].writes_rd
    assert OPCODE_SPECS[Opcode.SW].template == "sw rs2, offset(rs1)"
