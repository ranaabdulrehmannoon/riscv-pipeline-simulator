"""Assembler diagnostics: invalid instructions, registers, operands and labels."""

import pytest

from app.simulation.assembler import AssemblyError, DiagnosticCode, assemble
from tests.simulation.helpers import diagnostics, single_diagnostic


@pytest.mark.parametrize(
    ("source", "code", "column", "fragment"),
    [
        ("mul x1, x2, x3", DiagnosticCode.UNKNOWN_MNEMONIC, 1, "Unknown instruction 'mul'"),
        ("addd x1, x2, x3", DiagnosticCode.UNKNOWN_MNEMONIC, 1, "Did you mean 'add'?"),
        ("jal x1, 8", DiagnosticCode.UNSUPPORTED_INSTRUCTION, 1, "outside the supported subset"),
        ("slli x1, x1, 2", DiagnosticCode.UNSUPPORTED_INSTRUCTION, 1, "'slli'"),
        (".data", DiagnosticCode.UNSUPPORTED_DIRECTIVE, 1, "directive '.data'"),
        ("li x1, 5", DiagnosticCode.UNSUPPORTED_PSEUDO_INSTRUCTION, 1, "addi x1, x0, 5"),
        ("nop", DiagnosticCode.UNSUPPORTED_PSEUDO_INSTRUCTION, 1, "'nop'"),
        ("add x1, x2", DiagnosticCode.OPERAND_COUNT, 5, "expects 3 operands"),
        ("add x1, x2, x3, x4", DiagnosticCode.OPERAND_COUNT, 5, "but 4 were given"),
        ("lw x1", DiagnosticCode.OPERAND_COUNT, 4, "but 1 was given"),
        ("sub", DiagnosticCode.OPERAND_COUNT, 1, "but 0 were given"),
        ("add x1 x2 x3", DiagnosticCode.SYNTAX_ERROR, 5, "Missing comma"),
        ("add x1,, x3", DiagnosticCode.SYNTAX_ERROR, 7, "Empty operand"),
        ("add x1, x2, x3,", DiagnosticCode.SYNTAX_ERROR, 15, "Empty operand"),
        ("add x1, x2, x3 loop:", DiagnosticCode.SYNTAX_ERROR, 20, "Unexpected ':'"),
        ("add x1, x2, x32", DiagnosticCode.INVALID_REGISTER, 13, "registers are x0 to x31"),
        ("add x1, x2, a0", DiagnosticCode.INVALID_REGISTER, 13, "write x10 instead"),
        ("add sp, x2, x3", DiagnosticCode.INVALID_REGISTER, 5, "write x2 instead"),
        ("add x1, x2, x01", DiagnosticCode.INVALID_REGISTER, 13, "leading zeros"),
        ("add x1, x2, 5", DiagnosticCode.INVALID_REGISTER, 13, "found the number '5'"),
        ("add x1, x2, r3", DiagnosticCode.INVALID_REGISTER, 13, "'r3' is not a valid register"),
        ("addi x1, x0, x2", DiagnosticCode.INVALID_IMMEDIATE, 14, "found register 'x2'"),
        ("addi x1, x0, 12abc", DiagnosticCode.INVALID_IMMEDIATE, 14, "not a valid immediate"),
        ("addi x1, x0, 2048", DiagnosticCode.IMMEDIATE_OUT_OF_RANGE, 14, "-2048 and 2047"),
        ("addi x1, x0, -2049", DiagnosticCode.IMMEDIATE_OUT_OF_RANGE, 14, "-2049"),
        ("addi x1, x0, 0xFFF", DiagnosticCode.IMMEDIATE_OUT_OF_RANGE, 14, "4095"),
        ("lw x1, x2", DiagnosticCode.INVALID_MEMORY_OPERAND, 8, "offset(rs1)"),
        ("lw x1, 4[x2]", DiagnosticCode.INVALID_MEMORY_OPERAND, 8, "offset(rs1)"),
        ("lw x1, 4()", DiagnosticCode.INVALID_MEMORY_OPERAND, 8, "Missing base register"),
        ("lw x1, 4096(x2)", DiagnosticCode.IMMEDIATE_OUT_OF_RANGE, 8, "Offset 4096"),
        ("sw x1, 0(x40)", DiagnosticCode.INVALID_REGISTER, 10, "'x40'"),
        ("1loop: add x1, x2, x3", DiagnosticCode.INVALID_LABEL, 1, "not a valid label"),
        ("add: add x1, x2, x3", DiagnosticCode.INVALID_LABEL, 1, "instruction or register"),
        ("x5: add x1, x2, x3", DiagnosticCode.INVALID_LABEL, 1, "instruction or register"),
        ("beq x1, x2, nowhere", DiagnosticCode.UNDEFINED_LABEL, 13, "'nowhere' is not defined"),
        ("beq x1, x2, 6", DiagnosticCode.BRANCH_OFFSET_INVALID, 13, "not a multiple of 4"),
        ("beq x1, x2, 4096", DiagnosticCode.BRANCH_OFFSET_INVALID, 13, "out of range"),
        ("beq x1, x2, 400", DiagnosticCode.BRANCH_TARGET_OUTSIDE_PROGRAM, 13, "outside"),
        ("beq x1, x2, -4", DiagnosticCode.BRANCH_TARGET_OUTSIDE_PROGRAM, 13, "outside"),
        ("beq x1, x2, @@", DiagnosticCode.INVALID_BRANCH_TARGET, 13, "not a valid branch"),
    ],
)
def test_invalid_line_is_reported(
    source: str, code: DiagnosticCode, column: int, fragment: str
) -> None:
    diagnostic = single_diagnostic(source)

    assert diagnostic.code is code
    assert diagnostic.line == 1
    assert diagnostic.column == column
    assert fragment in diagnostic.message


def test_diagnostic_span_covers_the_offending_token() -> None:
    line = "add x1, x2, x32"
    diagnostic = single_diagnostic(line)

    assert line[diagnostic.column - 1 : diagnostic.end_column - 1] == "x32"


def test_duplicate_label_names_first_definition() -> None:
    diagnostic = single_diagnostic("a: add x1, x2, x3\nadd x1, x1, x1\na: sub x1, x1, x1")

    assert diagnostic.code is DiagnosticCode.DUPLICATE_LABEL
    assert diagnostic.line == 3
    assert "already defined on line 1" in diagnostic.message


def test_undefined_label_suggests_close_match() -> None:
    diagnostic = single_diagnostic("loop: add x1, x1, x1\nbne x1, x0, lop")

    assert diagnostic.code is DiagnosticCode.UNDEFINED_LABEL
    assert "Did you mean 'loop'?" in diagnostic.message


@pytest.mark.parametrize("source", ["", "   \n\n", "# only a comment\n// another", "label:"])
def test_empty_program_is_rejected(source: str) -> None:
    assert single_diagnostic(source).code is DiagnosticCode.EMPTY_PROGRAM


def test_program_too_large_is_reported_once() -> None:
    diagnostic = single_diagnostic("add x1, x1, x1\n" * 1026)

    assert diagnostic.code is DiagnosticCode.PROGRAM_TOO_LARGE
    assert diagnostic.line == 1025


def test_all_errors_are_collected_and_sorted() -> None:
    found = diagnostics(
        "add x1, x2, x99      # line 1\n"
        "addi x1, x0, 5000    # line 2\n"
        "ok: add x1, x1, x1   # line 3 (valid)\n"
        "beq x1, x2, missing  # line 4\n"
        "frob x1              # line 5\n"
    )

    assert [(d.line, d.code) for d in found] == [
        (1, DiagnosticCode.INVALID_REGISTER),
        (2, DiagnosticCode.IMMEDIATE_OUT_OF_RANGE),
        (4, DiagnosticCode.UNDEFINED_LABEL),
        (5, DiagnosticCode.UNKNOWN_MNEMONIC),
    ]


def test_several_errors_on_one_line_are_all_reported() -> None:
    found = diagnostics("add x40, x41, x2")

    assert [(d.column, d.code) for d in found] == [
        (5, DiagnosticCode.INVALID_REGISTER),
        (10, DiagnosticCode.INVALID_REGISTER),
    ]


def test_invalid_lines_keep_label_addresses_stable() -> None:
    # The bad mnemonic still occupies pc 0, so 'end' is 8 and the branch is valid.
    found = diagnostics("mul x1, x2, x3\nbeq x0, x0, end\nend:")

    assert [d.code for d in found] == [DiagnosticCode.UNKNOWN_MNEMONIC]


def test_assembly_error_message_lists_every_diagnostic() -> None:
    with pytest.raises(AssemblyError) as excinfo:
        assemble("add x1, x2\nmul x1, x2, x3")

    message = str(excinfo.value)
    assert message.startswith("Assembly failed with 2 errors:")
    assert "line 1, column 5" in message
    assert "line 2, column 1" in message
    assert "[unknown_mnemonic]" in message


def test_assembly_error_requires_diagnostics() -> None:
    with pytest.raises(ValueError, match="at least one diagnostic"):
        AssemblyError(())
