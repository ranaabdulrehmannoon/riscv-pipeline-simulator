"""Pipeline registers (PIPELINE_DESIGN section 3).

Each pipeline register holds an instruction's latched fields, a bubble, or
nothing (``None``: empty, e.g. during fill/drain). All values are immutable;
the engine builds a complete new set of latches every cycle from the old set.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.simulation.assembler.program import Instruction


class BubbleReason(StrEnum):
    STALL = "stall"  # inserted into ID/EX by the hazard detection unit
    FLUSH = "flush"  # a squashed wrong-path instruction was replaced


@dataclass(frozen=True, slots=True)
class Bubble:
    """A no-op occupying a pipeline register. ``cause_seq`` identifies the
    stalled consumer (stall) or the redirecting branch (flush)."""

    reason: BubbleReason
    cause_seq: int


@dataclass(frozen=True, slots=True)
class IfIdLatch:
    seq: int
    instruction: Instruction
    pc: int
    predicted_next_pc: int  # where IF continued fetching (PC + 4 unless predicted taken)
    predicted_taken: bool | None = None  # None for non-branches


@dataclass(frozen=True, slots=True)
class IdExLatch:
    seq: int
    instruction: Instruction
    rs1_value: int  # register-file values read in ID (may be superseded by forwarding)
    rs2_value: int
    branch_taken: bool | None = None  # set when the branch already resolved in ID
    branch_operands: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class ExMemLatch:
    seq: int
    instruction: Instruction
    alu_result: int  # ALU result, or the effective address for LW/SW (0 for branches)
    store_value: int  # value SW will write (0 otherwise)
    branch_taken: bool | None
    branch_operands: tuple[int, int] | None = None  # compared values, for MEM-stage resolution


@dataclass(frozen=True, slots=True)
class MemWbLatch:
    seq: int
    instruction: Instruction
    value: int  # result to write back (ALU result or loaded data; 0 if nothing to write)


IfIdSlot = IfIdLatch | Bubble | None
IdExSlot = IdExLatch | Bubble | None
ExMemSlot = ExMemLatch | Bubble | None
MemWbSlot = MemWbLatch | Bubble | None


@dataclass(frozen=True, slots=True)
class PipelineLatches:
    """The four pipeline registers, as latched at the end of a cycle."""

    if_id: IfIdSlot = None
    id_ex: IdExSlot = None
    ex_mem: ExMemSlot = None
    mem_wb: MemWbSlot = None

    def holds_instruction(self) -> bool:
        return any(
            not isinstance(slot, Bubble) and slot is not None
            for slot in (self.if_id, self.id_ex, self.ex_mem, self.mem_wb)
        )
