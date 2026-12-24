"""Assembly diagnostics (ISA_SPECIFICATION section 5)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.simulation.errors import SimulationError


class DiagnosticCode(StrEnum):
    UNKNOWN_MNEMONIC = "unknown_mnemonic"
    UNSUPPORTED_INSTRUCTION = "unsupported_instruction"
    UNSUPPORTED_DIRECTIVE = "unsupported_directive"
    UNSUPPORTED_PSEUDO_INSTRUCTION = "unsupported_pseudo_instruction"
    OPERAND_COUNT = "operand_count"
    INVALID_REGISTER = "invalid_register"
    INVALID_IMMEDIATE = "invalid_immediate"
    IMMEDIATE_OUT_OF_RANGE = "immediate_out_of_range"
    INVALID_MEMORY_OPERAND = "invalid_memory_operand"
    INVALID_LABEL = "invalid_label"
    DUPLICATE_LABEL = "duplicate_label"
    UNDEFINED_LABEL = "undefined_label"
    INVALID_BRANCH_TARGET = "invalid_branch_target"
    BRANCH_OFFSET_INVALID = "branch_offset_invalid"
    BRANCH_TARGET_OUTSIDE_PROGRAM = "branch_target_outside_program"
    SYNTAX_ERROR = "syntax_error"
    EMPTY_PROGRAM = "empty_program"
    PROGRAM_TOO_LARGE = "program_too_large"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """One assembly error.

    ``line`` and ``column`` are 1-based; ``end_column`` is exclusive, so the
    marked source text is ``line_text[column - 1 : end_column - 1]``.
    """

    line: int
    column: int
    end_column: int
    code: DiagnosticCode
    message: str
    severity: str = "error"

    def __str__(self) -> str:
        return f"line {self.line}, column {self.column}: {self.message} [{self.code.value}]"


class AssemblyError(SimulationError):
    """Raised when a program cannot be assembled. Carries every diagnostic found."""

    def __init__(self, diagnostics: tuple[Diagnostic, ...]) -> None:
        if not diagnostics:
            raise ValueError("AssemblyError requires at least one diagnostic")
        self.diagnostics = diagnostics
        count = len(diagnostics)
        plural = "error" if count == 1 else "errors"
        details = "\n".join(f"  {d}" for d in diagnostics)
        super().__init__(f"Assembly failed with {count} {plural}:\n{details}")
