"""Forwarding unit (PIPELINE_DESIGN section 4.4)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.simulation.assembler.program import Instruction
from app.simulation.errors import SimulationInvariantError


class ForwardPath(StrEnum):
    EX_MEM_TO_EX = "EX/MEM->EX"
    MEM_WB_TO_EX = "MEM/WB->EX"
    EX_MEM_TO_ID = "EX/MEM->ID"  # branch comparator in ID (ID-resolution mode only)
    REGISTER_FILE = "REG"


@dataclass(frozen=True, slots=True)
class ProducerValue:
    """An older instruction held in a pipeline register.

    ``value`` is ``None`` when the result does not exist yet - a load still
    in EX/MEM has computed only its address, not the data.
    """

    seq: int
    instruction: Instruction
    value: int | None


@dataclass(frozen=True, slots=True)
class OperandSource:
    register: int
    value: int
    path: ForwardPath
    producer_seq: int | None

    @property
    def forwarded(self) -> bool:
        return self.path is not ForwardPath.REGISTER_FILE


class ForwardingUnit:
    """Selects the newest available value of a source register for the EX stage."""

    def __init__(self, enabled: bool) -> None:
        self._enabled = enabled

    @property
    def enabled(self) -> bool:
        return self._enabled

    def select(
        self,
        register: int,
        register_file_value: int,
        ex_mem: ProducerValue | None,
        mem_wb: ProducerValue | None,
    ) -> OperandSource:
        """Choose the operand source for ``register``.

        Args:
            register: Source register number.
            register_file_value: Value read in ID and carried in ID/EX.
            ex_mem: Instruction now in MEM (one ahead of the consumer), if any.
            mem_wb: Instruction now in WB (two ahead), if any.
        """
        if register == 0 or not self._enabled:
            return OperandSource(register, register_file_value, ForwardPath.REGISTER_FILE, None)

        # Priority 1: the youngest older instruction holds the newest value.
        if ex_mem is not None and ex_mem.instruction.writes == register:
            if ex_mem.value is None:
                raise SimulationInvariantError(
                    f"Forwarding requested for x{register} from '{ex_mem.instruction.text}' "
                    f"(#{ex_mem.seq}) in EX/MEM, but its loaded value is not available yet; "
                    "the hazard detection unit should have stalled."
                )
            return OperandSource(register, ex_mem.value, ForwardPath.EX_MEM_TO_EX, ex_mem.seq)

        if mem_wb is not None and mem_wb.instruction.writes == register:
            if mem_wb.value is None:  # pragma: no cover - MEM/WB always holds a result
                raise SimulationInvariantError("MEM/WB producer without a value")
            return OperandSource(register, mem_wb.value, ForwardPath.MEM_WB_TO_EX, mem_wb.seq)

        return OperandSource(register, register_file_value, ForwardPath.REGISTER_FILE, None)

    def select_for_id(
        self, register: int, register_file_value: int, ex_mem: ProducerValue | None
    ) -> OperandSource:
        """Operand for a branch comparing in ID (PIPELINE_DESIGN 4.4).

        Only EX/MEM can forward into ID: a producer in WB is already visible
        through the split-cycle register file read.
        """
        if register == 0 or not self._enabled:
            return OperandSource(register, register_file_value, ForwardPath.REGISTER_FILE, None)
        if ex_mem is not None and ex_mem.instruction.writes == register:
            if ex_mem.value is None:
                raise SimulationInvariantError(
                    f"Forwarding into ID requested for x{register} from load "
                    f"'{ex_mem.instruction.text}' (#{ex_mem.seq}) whose data is not available; "
                    "the hazard detection unit should have stalled the branch."
                )
            return OperandSource(register, ex_mem.value, ForwardPath.EX_MEM_TO_ID, ex_mem.seq)
        return OperandSource(register, register_file_value, ForwardPath.REGISTER_FILE, None)
