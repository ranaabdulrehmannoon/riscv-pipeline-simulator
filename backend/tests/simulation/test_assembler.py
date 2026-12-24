"""Assembler: valid programs, instruction representation, labels and formatting."""

import pytest

from app.simulation.assembler import Instruction, assemble
from app.simulation.isa import InstructionFormat, Opcode


def only(source: str) -> Instruction:
    program = assemble(source)
    assert len(program) == 1
    return program.instructions[0]


@pytest.mark.parametrize(
    ("source", "opcode", "rd", "rs1", "rs2", "imm", "text"),
    [
        ("add x3, x1, x2", Opcode.ADD, 3, 1, 2, None, "add x3, x1, x2"),
        ("sub x4, x5, x6", Opcode.SUB, 4, 5, 6, None, "sub x4, x5, x6"),
        ("and x7, x8, x9", Opcode.AND, 7, 8, 9, None, "and x7, x8, x9"),
        ("or x10, x11, x12", Opcode.OR, 10, 11, 12, None, "or x10, x11, x12"),
        ("xor x13, x14, x15", Opcode.XOR, 13, 14, 15, None, "xor x13, x14, x15"),
        ("slt x16, x17, x18", Opcode.SLT, 16, 17, 18, None, "slt x16, x17, x18"),
        ("addi x5, x6, -2048", Opcode.ADDI, 5, 6, None, -2048, "addi x5, x6, -2048"),
        ("addi x5, x6, 2047", Opcode.ADDI, 5, 6, None, 2047, "addi x5, x6, 2047"),
        ("lw x7, -4(x8)", Opcode.LW, 7, 8, None, -4, "lw x7, -4(x8)"),
        ("sw x9, 12(x10)", Opcode.SW, None, 10, 9, 12, "sw x9, 12(x10)"),
        ("add x31, x0, x31", Opcode.ADD, 31, 0, 31, None, "add x31, x0, x31"),
    ],
)
def test_every_non_branch_instruction_is_parsed(
    source: str,
    opcode: Opcode,
    rd: int | None,
    rs1: int | None,
    rs2: int | None,
    imm: int | None,
    text: str,
) -> None:
    instruction = only(source)

    assert instruction.opcode is opcode
    assert (instruction.rd, instruction.rs1, instruction.rs2, instruction.imm) == (
        rd,
        rs1,
        rs2,
        imm,
    )
    assert instruction.text == text
    assert instruction.target_pc is None
    assert (instruction.id, instruction.pc, instruction.line) == (0, 0, 1)


@pytest.mark.parametrize("mnemonic", ["beq", "bne", "blt", "bge"])
def test_every_branch_instruction_resolves_its_label(mnemonic: str) -> None:
    program = assemble(f"{mnemonic} x1, x2, next\nnext: add x0, x0, x0")
    branch = program.instructions[0]

    assert branch.opcode.value == mnemonic
    assert branch.format is InstructionFormat.B
    assert (branch.rs1, branch.rs2, branch.rd) == (1, 2, None)
    assert branch.target_label == "next"
    assert branch.target_pc == 4
    assert branch.imm == 4
    assert branch.text == f"{mnemonic} x1, x2, next"


def test_labels_forward_backward_and_end_of_program() -> None:
    program = assemble(
        """start:
            addi x1, x0, 1      # pc 0
        loop: addi x1, x1, 1    # pc 4
            blt x1, x2, loop    # pc 8: backward
            beq x0, x0, done    # pc 12: forward to the end of the program
            add x3, x3, x3      # pc 16
        done:
        """
    )

    assert dict(program.labels) == {"start": 0, "loop": 4, "done": 20}
    assert program.end_pc == 20
    backward, forward = program.instructions[2], program.instructions[3]
    assert (backward.target_pc, backward.imm) == (4, -4)
    assert (forward.target_pc, forward.imm) == (20, 8)
    assert [i.pc for i in program.instructions] == [0, 4, 8, 12, 16]
    assert [i.id for i in program.instructions] == [0, 1, 2, 3, 4]
    assert [i.line for i in program.instructions] == [2, 3, 4, 5, 6]
    assert program.labels_at(20) == ("done",)


def test_several_labels_on_one_line_and_on_their_own_lines() -> None:
    program = assemble("a: b: add x1, x2, x3\nc:\nd:\n  sub x1, x1, x1")

    assert dict(program.labels) == {"a": 0, "b": 0, "c": 4, "d": 4}
    assert program.labels_at(0) == ("a", "b")


def test_labels_are_case_sensitive_but_mnemonics_and_registers_are_not() -> None:
    program = assemble("Loop: ADD X1, x2, X3\nloop: AddI x4, X0, 1\nBEQ x0, x0, Loop")

    assert dict(program.labels) == {"Loop": 0, "loop": 4}
    assert program.instructions[0].text == "add x1, x2, x3"
    assert program.instructions[1].text == "addi x4, x0, 1"
    assert program.instructions[2].target_pc == 0


def test_comments_blank_lines_tabs_and_crlf() -> None:
    source = (
        "# full-line comment\r\n"
        "\r\n"
        "\taddi\tx1,\tx0,\t5   # trailing hash comment\r\n"
        "   // full-line slash comment\r\n"
        "add x2, x1, x1 // trailing slash comment\r\n"
        "end: # label with comment\r\n"
    )
    program = assemble(source)

    assert [i.text for i in program.instructions] == ["addi x1, x0, 5", "add x2, x1, x1"]
    assert [i.line for i in program.instructions] == [3, 5]
    assert program.labels["end"] == 8


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ("addi   x1 ,x0,   5", "addi x1, x0, 5"),
        ("lw x1,8( x2 )", "lw x1, 8(x2)"),
        ("lw x1, 8 (x2)", "lw x1, 8(x2)"),
        ("sw x3,-12(x4)", "sw x3, -12(x4)"),
        ("lw x1, (x2)", "lw x1, 0(x2)"),
        ("  add x1,x2,x3  ", "add x1, x2, x3"),
    ],
)
def test_formatting_variations_normalise(source: str, text: str) -> None:
    assert only(source).text == text


def test_original_source_text_is_preserved() -> None:
    instruction = only("lbl:   ADD   x1,x2 , x3   # comment")

    assert instruction.source_text == "ADD   x1,x2 , x3"
    assert instruction.text == "add x1, x2, x3"


@pytest.mark.parametrize(
    ("literal", "value"),
    [
        ("0x7FF", 2047),
        ("-0x800", -2048),
        ("0b101", 5),
        ("+3", 3),
        ("-0", 0),
        ("007", 7),
        ("0XfF", 255),
    ],
)
def test_immediate_formats(literal: str, value: int) -> None:
    assert only(f"addi x1, x0, {literal}").imm == value


def test_numeric_branch_offsets() -> None:
    program = assemble("beq x0, x0, 8\nadd x1, x1, x1\nbne x1, x0, -8")

    assert program.instructions[0].target_pc == 8
    assert program.instructions[0].target_label is None
    assert program.instructions[0].text == "beq x0, x0, 8"
    assert program.instructions[2].target_pc == 0
    assert program.instructions[2].text == "bne x1, x0, -8"


def test_numeric_branch_to_end_of_program_is_allowed() -> None:
    assert only("beq x0, x0, 4").target_pc == 4


def test_reads_and_writes_exclude_x0() -> None:
    add, addi, sw, beq, lw = assemble(
        "add x0, x1, x0\naddi x5, x6, 1\nsw x7, 0(x8)\nbeq x0, x0, 0\nlw x9, 0(x0)"
    ).instructions

    assert add.reads == frozenset({1})
    assert add.writes is None
    assert add.source_registers == (1, 0)
    assert addi.reads == frozenset({6})
    assert addi.writes == 5
    assert sw.reads == frozenset({7, 8})
    assert sw.writes is None
    assert sw.is_store
    assert not sw.is_load
    assert beq.reads == frozenset()
    assert beq.is_branch
    assert lw.reads == frozenset()
    assert lw.writes == 9
    assert lw.is_load


def test_program_and_instructions_are_immutable() -> None:
    program = assemble("loop: add x1, x2, x3")

    with pytest.raises(AttributeError):
        program.instructions[0].rd = 5  # type: ignore[misc]
    with pytest.raises(TypeError):
        program.labels["other"] = 4  # type: ignore[index]


def test_maximum_program_size_is_accepted() -> None:
    program = assemble("add x1, x1, x1\n" * 1024)

    assert len(program) == 1024
    assert program.end_pc == 4096
