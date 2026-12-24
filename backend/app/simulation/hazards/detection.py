"""Hazard detection unit (PIPELINE_DESIGN sections 4.1-4.3).

Evaluated in ID every cycle for the instruction held in IF/ID, using the
instructions currently in EX (ID/EX) and MEM (EX/MEM). Multi-cycle stalls
arise from re-evaluating the same rule each cycle, never from a counter.

A consumer *needs* its operands in EX, except a branch when branches resolve
in ID: it needs them in ID, where only EX/MEM -> ID forwarding is available.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.simulation.assembler.program import Instruction
from app.simulation.errors import ConfigurationError
from app.simulation.hazards.forwarding import ForwardPath
from app.simulation.stages import Stage


@dataclass(frozen=True, slots=True)
class InFlight:
    """An instruction occupying a pipeline stage, identified by its fetch sequence number."""

    seq: int
    instruction: Instruction


class DependencyKind(StrEnum):
    EX_DEPENDENCY = "ex_dependency"  # producer (not a load) is in EX
    LOAD_USE = "load_use"  # producer is a load in EX
    MEM_DEPENDENCY = "mem_dependency"  # producer is in MEM


class Resolution(StrEnum):
    FORWARD = "forward"
    STALL = "stall"


class StallReason(StrEnum):
    LOAD_USE = "load_use"  # forwarding on: loaded data does not exist until the end of MEM
    NO_FORWARDING = "no_forwarding"  # forwarding off: value only via register file after WB
    BRANCH_OPERAND = "branch_operand"  # forwarding on: a branch comparing in ID needs it sooner


@dataclass(frozen=True, slots=True)
class Dependency:
    """A RAW dependency of the instruction in ID on an older in-flight instruction."""

    kind: DependencyKind
    consumer_seq: int
    producer_seq: int
    registers: tuple[int, ...]
    producer_stage: Stage
    producer_is_load: bool
    resolution: Resolution
    forward_path: ForwardPath | None  # path that will deliver the value next cycle


@dataclass(frozen=True, slots=True)
class StallDecision:
    """Why the instruction in ID must stall this cycle.

    ``remaining_cycles`` counts this cycle: how many consecutive stall cycles
    the responsible producer will still cause, derived from where it is now.
    """

    consumer_seq: int
    producer_seq: int
    registers: tuple[int, ...]
    producer_stage: Stage
    producer_is_load: bool
    reason: StallReason
    remaining_cycles: int


@dataclass(frozen=True, slots=True)
class HazardAnalysis:
    dependencies: tuple[Dependency, ...]
    stall: StallDecision | None


RESOLUTION_STAGES = (Stage.ID, Stage.EX, Stage.MEM)


class HazardDetectionUnit:
    def __init__(self, forwarding_enabled: bool, branch_resolution_stage: Stage = Stage.EX) -> None:
        if branch_resolution_stage not in RESOLUTION_STAGES:
            raise ConfigurationError(
                f"Branches can resolve in ID, EX or MEM, not {branch_resolution_stage}."
            )
        self._forwarding = forwarding_enabled
        self._resolution_stage = branch_resolution_stage

    def needs_operands_in_id(self, instruction: Instruction) -> bool:
        return instruction.is_branch and self._resolution_stage is Stage.ID

    def analyze(
        self,
        consumer: InFlight,
        in_ex: InFlight | None,
        in_mem: InFlight | None,
    ) -> HazardAnalysis:
        """Classify every RAW dependency and decide whether ID must stall."""
        reads = consumer.instruction.reads
        in_id = self.needs_operands_in_id(consumer.instruction)
        dependencies: list[Dependency] = []

        ex_registers = self._written_sources(reads, in_ex)
        if in_ex is not None and ex_registers:
            is_load = in_ex.instruction.is_load
            # Needed in EX: an ALU result is forwarded EX/MEM -> EX next cycle.
            # Needed in ID: nothing computed in EX can reach ID in time, so stall.
            forwardable = self._forwarding and not is_load and not in_id
            dependencies.append(
                Dependency(
                    kind=DependencyKind.LOAD_USE if is_load else DependencyKind.EX_DEPENDENCY,
                    consumer_seq=consumer.seq,
                    producer_seq=in_ex.seq,
                    registers=ex_registers,
                    producer_stage=Stage.EX,
                    producer_is_load=is_load,
                    resolution=Resolution.FORWARD if forwardable else Resolution.STALL,
                    forward_path=ForwardPath.EX_MEM_TO_EX if forwardable else None,
                )
            )

        # A register also written by the instruction in EX is shadowed: EX holds the newer value.
        mem_registers = tuple(
            r for r in self._written_sources(reads, in_mem) if r not in ex_registers
        )
        if in_mem is not None and mem_registers:
            mem_is_load = in_mem.instruction.is_load
            if in_id:
                # EX/MEM -> ID works for an ALU result; a load's data appears only at
                # the end of MEM, so the branch must wait one more cycle.
                mem_forwardable = self._forwarding and not mem_is_load
                path = ForwardPath.EX_MEM_TO_ID
            else:
                mem_forwardable = self._forwarding
                path = ForwardPath.MEM_WB_TO_EX
            dependencies.append(
                Dependency(
                    kind=DependencyKind.MEM_DEPENDENCY,
                    consumer_seq=consumer.seq,
                    producer_seq=in_mem.seq,
                    registers=mem_registers,
                    producer_stage=Stage.MEM,
                    producer_is_load=mem_is_load,
                    resolution=Resolution.FORWARD if mem_forwardable else Resolution.STALL,
                    forward_path=path if mem_forwardable else None,
                )
            )

        # Dependencies are ordered youngest producer first, so the first stalling
        # one is the responsible instruction (SIMULATION_RULES R-D3).
        stall = next(
            (self._stall_for(d, in_id) for d in dependencies if d.resolution is Resolution.STALL),
            None,
        )
        return HazardAnalysis(tuple(dependencies), stall)

    @staticmethod
    def _written_sources(reads: frozenset[int], producer: InFlight | None) -> tuple[int, ...]:
        if producer is None:
            return ()
        written = producer.instruction.writes
        return (written,) if written is not None and written in reads else ()

    def _stall_for(self, dependency: Dependency, in_id: bool) -> StallDecision:
        if self._forwarding and in_id:
            # Branch comparing in ID: an ALU result in EX reaches ID via EX/MEM next
            # cycle (1 stall); a load in EX needs MEM first (2); a load in MEM needs 1.
            reason = StallReason.BRANCH_OPERAND
            from_ex = dependency.producer_stage is Stage.EX
            remaining = 2 if from_ex and dependency.producer_is_load else 1
        elif self._forwarding:
            # Only a load in EX stalls: next cycle it is in MEM and its data, latched
            # into MEM/WB at the end of that cycle, can be forwarded MEM/WB -> EX.
            reason = StallReason.LOAD_USE
            remaining = 1
        else:
            # Value reaches the register file in WB; split-cycle access lets ID read it then.
            reason = StallReason.NO_FORWARDING
            remaining = 2 if dependency.producer_stage is Stage.EX else 1
        return StallDecision(
            consumer_seq=dependency.consumer_seq,
            producer_seq=dependency.producer_seq,
            registers=dependency.registers,
            producer_stage=dependency.producer_stage,
            producer_is_load=dependency.producer_is_load,
            reason=reason,
            remaining_cycles=remaining,
        )
