"""Opcode table for the supported RISC-V subset (ISA_SPECIFICATION sections 1 and 3)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, StrEnum
from types import MappingProxyType
from typing import Final

NUM_REGISTERS: Final = 32
INSTRUCTION_BYTES: Final = 4
MAX_PROGRAM_INSTRUCTIONS: Final = 1024

IMM12_MIN: Final = -2048
IMM12_MAX: Final = 2047
BRANCH_OFFSET_MIN: Final = -4096
BRANCH_OFFSET_MAX: Final = 4092  # largest multiple of 4 in the 13-bit B-type range


class InstructionFormat(StrEnum):
    R = "R"
    I = "I"  # noqa: E741 - the RISC-V format name
    S = "S"
    B = "B"


class OperandSyntax(Enum):
    """Shape of the operand list, which drives parsing and text normalisation."""

    REG_REG_REG = "rd, rs1, rs2"
    REG_REG_IMM = "rd, rs1, imm"
    LOAD = "rd, offset(rs1)"
    STORE = "rs2, offset(rs1)"
    BRANCH = "rs1, rs2, target"

    @property
    def operand_count(self) -> int:
        return 2 if self in (OperandSyntax.LOAD, OperandSyntax.STORE) else 3


class Opcode(StrEnum):
    ADD = "add"
    SUB = "sub"
    AND = "and"
    OR = "or"
    XOR = "xor"
    SLT = "slt"
    ADDI = "addi"
    LW = "lw"
    SW = "sw"
    BEQ = "beq"
    BNE = "bne"
    BLT = "blt"
    BGE = "bge"


@dataclass(frozen=True, slots=True)
class OpcodeSpec:
    """Static facts about one opcode."""

    opcode: Opcode
    format: InstructionFormat
    syntax: OperandSyntax
    semantics: str
    reads_rs1: bool
    reads_rs2: bool
    writes_rd: bool
    is_load: bool = False
    is_store: bool = False
    is_branch: bool = False

    @property
    def template(self) -> str:
        """Syntax template, e.g. ``add rd, rs1, rs2``."""
        return f"{self.opcode.value} {self.syntax.value}"


def _r(opcode: Opcode, semantics: str) -> OpcodeSpec:
    return OpcodeSpec(
        opcode, InstructionFormat.R, OperandSyntax.REG_REG_REG, semantics, True, True, True
    )


def _b(opcode: Opcode, semantics: str) -> OpcodeSpec:
    return OpcodeSpec(
        opcode,
        InstructionFormat.B,
        OperandSyntax.BRANCH,
        semantics,
        reads_rs1=True,
        reads_rs2=True,
        writes_rd=False,
        is_branch=True,
    )


OPCODE_SPECS: Final = MappingProxyType(
    {
        spec.opcode: spec
        for spec in (
            _r(Opcode.ADD, "rd = rs1 + rs2"),
            _r(Opcode.SUB, "rd = rs1 - rs2"),
            _r(Opcode.AND, "rd = rs1 & rs2"),
            _r(Opcode.OR, "rd = rs1 | rs2"),
            _r(Opcode.XOR, "rd = rs1 ^ rs2"),
            _r(Opcode.SLT, "rd = (signed(rs1) < signed(rs2)) ? 1 : 0"),
            OpcodeSpec(
                Opcode.ADDI,
                InstructionFormat.I,
                OperandSyntax.REG_REG_IMM,
                "rd = rs1 + sext(imm)",
                reads_rs1=True,
                reads_rs2=False,
                writes_rd=True,
            ),
            OpcodeSpec(
                Opcode.LW,
                InstructionFormat.I,
                OperandSyntax.LOAD,
                "rd = M[rs1 + sext(offset)]",
                reads_rs1=True,
                reads_rs2=False,
                writes_rd=True,
                is_load=True,
            ),
            OpcodeSpec(
                Opcode.SW,
                InstructionFormat.S,
                OperandSyntax.STORE,
                "M[rs1 + sext(offset)] = rs2",
                reads_rs1=True,
                reads_rs2=True,
                writes_rd=False,
                is_store=True,
            ),
            _b(Opcode.BEQ, "if rs1 == rs2: PC = target"),
            _b(Opcode.BNE, "if rs1 != rs2: PC = target"),
            _b(Opcode.BLT, "if signed(rs1) < signed(rs2): PC = target"),
            _b(Opcode.BGE, "if signed(rs1) >= signed(rs2): PC = target"),
        )
    }
)
