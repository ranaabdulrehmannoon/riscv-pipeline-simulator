"""Plain-language explanations of executed instructions, built from actual values."""

from __future__ import annotations

from typing import Final

from app.simulation.assembler.program import Instruction, Program
from app.simulation.isa.opcodes import Opcode
from app.simulation.isa.semantics import branch_relation
from app.simulation.isa.values import format_hex, to_signed
from app.simulation.reference.trace import BranchOutcome, MemoryWrite
from app.simulation.state.registers import RegisterWrite

_ARITHMETIC_SYMBOL: Final = {
    Opcode.ADD: "+",
    Opcode.ADDI: "+",
    Opcode.SUB: "-",
    Opcode.AND: "&",
    Opcode.OR: "|",
    Opcode.XOR: "^",
}

_X0_NOTE: Final = "; the result is discarded because x0 is hard-wired to 0"


def _operand(value: int) -> str:
    """Signed decimal, parenthesised when negative so expressions stay readable."""
    return f"({value})" if value < 0 else str(value)


def _destination(write: RegisterWrite) -> str:
    return _X0_NOTE if write.discarded else ""


def explain_alu(instruction: Instruction, lhs: int, rhs: int, write: RegisterWrite) -> str:
    """``lhs``/``rhs`` are 32-bit patterns (``rhs`` is the immediate pattern for ADDI)."""
    opcode = instruction.opcode
    rd, rs1 = instruction.rd, instruction.rs1
    result = write.attempted
    s_lhs, s_rhs, s_result = to_signed(lhs), to_signed(rhs), to_signed(result)

    if opcode is Opcode.SLT:
        relation = "<" if result else ">="
        text = (
            f"x{rd} = (x{rs1} < x{instruction.rs2}) ? 1 : 0; signed comparison "
            f"{s_lhs} {relation} {s_rhs}, so x{rd} = {result}"
        )
        return text + _destination(write)

    symbol = _ARITHMETIC_SYMBOL[opcode]
    rhs_name = _operand(instruction.imm or 0) if opcode is Opcode.ADDI else f"x{instruction.rs2}"

    if opcode in (Opcode.AND, Opcode.OR, Opcode.XOR):
        text = (
            f"x{rd} = x{rs1} {symbol} {rhs_name} = {format_hex(lhs)} {symbol} "
            f"{format_hex(rhs)} = {format_hex(result)} ({s_result})"
        )
        return text + _destination(write)

    exact = s_lhs - s_rhs if opcode is Opcode.SUB else s_lhs + s_rhs
    text = (
        f"x{rd} = x{rs1} {symbol} {rhs_name} = {_operand(s_lhs)} {symbol} "
        f"{_operand(s_rhs)} = {s_result}"
    )
    if exact != s_result:
        text += f" (signed overflow: {exact} wraps around to {s_result} in 32 bits)"
    return text + _destination(write)


def explain_load(instruction: Instruction, base: int, address: int, write: RegisterWrite) -> str:
    text = (
        f"x{instruction.rd} = M[x{instruction.rs1} + {instruction.imm}] = "
        f"M[{_operand(to_signed(base))} + {_operand(instruction.imm or 0)}] = "
        f"M[{format_hex(address)}] = {to_signed(write.attempted)}"
    )
    return text + _destination(write)


def explain_store(instruction: Instruction, base: int, write: MemoryWrite) -> str:
    return (
        f"M[x{instruction.rs1} + {instruction.imm}] = "
        f"M[{_operand(to_signed(base))} + {_operand(instruction.imm or 0)}] = "
        f"M[{format_hex(write.address)}] <- x{instruction.rs2} = {to_signed(write.new)} "
        f"(previously {to_signed(write.old)})"
    )


def explain_branch(
    instruction: Instruction, outcome: BranchOutcome, next_pc: int, program: Program
) -> str:
    signedness = " (signed)" if instruction.opcode in (Opcode.BLT, Opcode.BGE) else ""
    lhs, rhs = to_signed(outcome.lhs), to_signed(outcome.rhs)
    names = f"x{instruction.rs1} = {lhs}, x{instruction.rs2} = {rhs}"
    relation = branch_relation(instruction.opcode, outcome.taken)
    if outcome.taken:
        labels = program.labels_at(outcome.target_pc)
        label = f" ({labels[0]})" if labels else ""
        end_note = " - the end of the program" if outcome.target_pc == program.end_pc else ""
        return (
            f"Branch taken: {names} and {lhs} {relation} {rhs}{signedness}, "
            f"so PC <- {format_hex(outcome.target_pc)}{label}{end_note}"
        )
    return (
        f"Branch not taken: {names} and {lhs} {relation} {rhs}{signedness}, "
        f"so PC <- PC + 4 = {format_hex(next_pc)}"
    )


def explain_fault(message: str) -> str:
    return f"Memory fault: {message} The instruction had no effect and execution stopped."
