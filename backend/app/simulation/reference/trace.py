"""Execution trace and result types for the reference interpreter."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from app.simulation.assembler.program import Instruction, Program
from app.simulation.isa.values import format_hex, to_signed
from app.simulation.state.memory import MemoryFaultKind
from app.simulation.state.registers import RegisterWrite


class ExecutionStatus(StrEnum):
    READY = "ready"
    RUNNING = "running"
    HALTED = "halted"
    FAULTED = "faulted"
    LIMIT_EXCEEDED = "limit_exceeded"

    @property
    def is_terminal(self) -> bool:
        return self in (
            ExecutionStatus.HALTED,
            ExecutionStatus.FAULTED,
            ExecutionStatus.LIMIT_EXCEEDED,
        )


@dataclass(frozen=True, slots=True)
class MemoryRead:
    address: int
    value: int


@dataclass(frozen=True, slots=True)
class MemoryWrite:
    address: int
    old: int
    new: int


@dataclass(frozen=True, slots=True)
class BranchOutcome:
    taken: bool
    target_pc: int
    lhs: int
    rhs: int


@dataclass(frozen=True, slots=True)
class Fault:
    kind: MemoryFaultKind
    address: int
    pc: int
    instruction_id: int
    message: str


@dataclass(frozen=True, slots=True)
class TraceEntry:
    """One executed (or faulting) instruction.

    ``step`` is 1-based. For a faulting instruction, ``fault`` is set, no
    state changed, and ``next_pc == pc``.
    """

    step: int
    pc: int
    instruction: Instruction
    next_pc: int
    register_write: RegisterWrite | None
    memory_read: MemoryRead | None
    memory_write: MemoryWrite | None
    branch: BranchOutcome | None
    fault: Fault | None
    explanation: str


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """Final architectural state and complete trace of a reference run.

    ``steps`` counts instructions that completed; a faulting instruction is
    recorded in ``trace`` but not counted.
    """

    program: Program
    status: ExecutionStatus
    steps: int
    final_pc: int
    registers: tuple[int, ...]
    memory: Mapping[int, int]
    fault: Fault | None
    trace: tuple[TraceEntry, ...]
    max_steps: int

    def register(self, number: int) -> int:
        """Unsigned 32-bit value of register ``number``."""
        return self.registers[number]

    def signed_register(self, number: int) -> int:
        return to_signed(self.registers[number])


def format_trace(result: ExecutionResult) -> str:
    """Render a run as readable text: one line per instruction plus a summary."""
    lines: list[str] = []
    width = max((len(e.instruction.text) for e in result.trace), default=0)
    for entry in result.trace:
        lines.append(
            f"[{entry.step:>5}] {format_hex(entry.pc)}  "
            f"{entry.instruction.text:<{width}}  {entry.explanation}"
        )
    lines.append(_summary(result))
    return "\n".join(lines)


def _summary(result: ExecutionResult) -> str:
    plural = "instruction" if result.steps == 1 else "instructions"
    match result.status:
        case ExecutionStatus.HALTED:
            return (
                f"Halted normally after {result.steps} {plural}: "
                f"PC reached the end of the program ({format_hex(result.final_pc)})."
            )
        case ExecutionStatus.FAULTED:
            fault = result.fault
            detail = fault.message if fault is not None else "unknown fault"
            return f"Faulted after {result.steps} completed {plural}: {detail}"
        case ExecutionStatus.LIMIT_EXCEEDED:
            return (
                f"Stopped: the step limit of {result.max_steps} instructions was reached "
                f"at PC {format_hex(result.final_pc)} (possible infinite loop)."
            )
        case _:
            return f"Not finished: {result.steps} {plural} executed so far."
