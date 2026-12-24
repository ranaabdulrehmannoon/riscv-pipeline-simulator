"""Static instruction and program representation (SYSTEM_ARCHITECTURE section 4.1)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.simulation.isa.opcodes import (
    INSTRUCTION_BYTES,
    OPCODE_SPECS,
    InstructionFormat,
    Opcode,
    OpcodeSpec,
)


@dataclass(frozen=True, slots=True)
class Instruction:
    """One assembled instruction. Immutable.

    Attributes:
        id: Index in program order (0-based); ``pc == 4 * id``.
        pc: Byte address in instruction memory.
        opcode: The operation.
        rd: Destination register, or ``None`` (``SW`` and branches).
        rs1: First source register, or ``None``.
        rs2: Second source register, or ``None``.
        imm: Sign-extended immediate (ADDI), memory offset (LW/SW) or
            branch byte offset relative to ``pc`` (branches).
        target_label: Label named in the source for a branch, if any.
        target_pc: Resolved branch target (``pc + imm``) for branches.
        text: Normalised assembly, e.g. ``lw x1, 8(x2)``.
        source_text: The instruction exactly as written (comment and labels removed).
        line: 1-based source line number.
    """

    id: int
    pc: int
    opcode: Opcode
    rd: int | None
    rs1: int | None
    rs2: int | None
    imm: int | None
    target_label: str | None
    target_pc: int | None
    text: str
    source_text: str
    line: int

    @property
    def spec(self) -> OpcodeSpec:
        return OPCODE_SPECS[self.opcode]

    @property
    def format(self) -> InstructionFormat:
        return self.spec.format

    @property
    def is_branch(self) -> bool:
        return self.spec.is_branch

    @property
    def is_load(self) -> bool:
        return self.spec.is_load

    @property
    def is_store(self) -> bool:
        return self.spec.is_store

    @property
    def source_registers(self) -> tuple[int, ...]:
        """Source register operands as written (may include x0)."""
        return tuple(r for r in (self.rs1, self.rs2) if r is not None)

    @property
    def reads(self) -> frozenset[int]:
        """Registers whose values the instruction depends on (x0 excluded).

        This is the set used for data-hazard detection (PIPELINE_DESIGN 4.1).
        """
        return frozenset(r for r in self.source_registers if r != 0)

    @property
    def writes(self) -> int | None:
        """Register the instruction updates, or ``None`` (no write, or rd = x0)."""
        return self.rd if self.rd is not None and self.rd != 0 else None


@dataclass(frozen=True, slots=True)
class Program:
    """An assembled program: instruction memory contents plus symbol table."""

    instructions: tuple[Instruction, ...]
    labels: Mapping[str, int]
    source: str

    @property
    def end_pc(self) -> int:
        """Address just past the last instruction; reaching it ends the program."""
        return len(self.instructions) * INSTRUCTION_BYTES

    def __len__(self) -> int:
        return len(self.instructions)

    def labels_at(self, pc: int) -> tuple[str, ...]:
        """All labels naming address ``pc``, in definition order."""
        return tuple(name for name, address in self.labels.items() if address == pc)
