"""Instruction semantics: the only place where instruction results are computed.

All inputs and outputs are 32-bit patterns (unsigned ints in ``[0, 2**32)``),
except immediates/offsets, which are signed Python ints as written in source.
"""

from __future__ import annotations

from app.simulation.isa.opcodes import Opcode
from app.simulation.isa.values import to_signed, to_u32


def execute_alu(opcode: Opcode, lhs: int, rhs: int) -> int:
    """Compute the ALU result for an R-type instruction or ``ADDI``.

    For ``ADDI`` pass the sign-extended immediate as ``rhs`` (any int is
    accepted; it is reduced to 32 bits).
    """
    a = to_u32(lhs)
    b = to_u32(rhs)
    match opcode:
        case Opcode.ADD | Opcode.ADDI:
            return to_u32(a + b)
        case Opcode.SUB:
            return to_u32(a - b)
        case Opcode.AND:
            return a & b
        case Opcode.OR:
            return a | b
        case Opcode.XOR:
            return a ^ b
        case Opcode.SLT:
            return 1 if to_signed(a) < to_signed(b) else 0
        case _:
            raise ValueError(f"{opcode.value!r} is not an ALU instruction")


def evaluate_branch(opcode: Opcode, lhs: int, rhs: int) -> bool:
    """Return whether a conditional branch with operands ``lhs``/``rhs`` is taken."""
    a = to_u32(lhs)
    b = to_u32(rhs)
    match opcode:
        case Opcode.BEQ:
            return a == b
        case Opcode.BNE:
            return a != b
        case Opcode.BLT:
            return to_signed(a) < to_signed(b)
        case Opcode.BGE:
            return to_signed(a) >= to_signed(b)
        case _:
            raise ValueError(f"{opcode.value!r} is not a branch instruction")


_BRANCH_RELATIONS = {
    Opcode.BEQ: ("==", "!="),
    Opcode.BNE: ("!=", "=="),
    Opcode.BLT: ("<", ">="),
    Opcode.BGE: (">=", "<"),
}


def branch_relation(opcode: Opcode, taken: bool) -> str:
    """Comparison symbol that held for the branch outcome, e.g. ``<`` for a taken BLT."""
    taken_symbol, not_taken_symbol = _BRANCH_RELATIONS[opcode]
    return taken_symbol if taken else not_taken_symbol


def effective_address(base: int, offset: int) -> int:
    """Memory address ``base + sext(offset)`` computed modulo 2**32."""
    return to_u32(base + offset)
