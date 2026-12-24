"""Static description of the supported RISC-V subset.

This package is the single definition of instruction behaviour: the assembler,
the reference interpreter and (later) the pipeline all use these tables and
semantics functions, so there is no duplicated processor logic.
"""

from app.simulation.isa.opcodes import (
    BRANCH_OFFSET_MAX,
    BRANCH_OFFSET_MIN,
    IMM12_MAX,
    IMM12_MIN,
    INSTRUCTION_BYTES,
    MAX_PROGRAM_INSTRUCTIONS,
    NUM_REGISTERS,
    OPCODE_SPECS,
    InstructionFormat,
    Opcode,
    OpcodeSpec,
    OperandSyntax,
)
from app.simulation.isa.semantics import effective_address, evaluate_branch, execute_alu
from app.simulation.isa.values import WORD_MASK, format_hex, to_signed, to_u32

__all__ = [
    "BRANCH_OFFSET_MAX",
    "BRANCH_OFFSET_MIN",
    "IMM12_MAX",
    "IMM12_MIN",
    "INSTRUCTION_BYTES",
    "MAX_PROGRAM_INSTRUCTIONS",
    "NUM_REGISTERS",
    "OPCODE_SPECS",
    "WORD_MASK",
    "InstructionFormat",
    "Opcode",
    "OpcodeSpec",
    "OperandSyntax",
    "effective_address",
    "evaluate_branch",
    "execute_alu",
    "format_hex",
    "to_signed",
    "to_u32",
]
