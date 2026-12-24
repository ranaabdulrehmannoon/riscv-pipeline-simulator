"""Architectural equivalence between the pipeline and the reference interpreter.

SIMULATION_RULES invariant I2: for the same program and initial state, the
pipeline must finish with exactly the reference interpreter's registers,
memory and fault (if any), and must retire the same number of instructions.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.simulation.pipeline.result import PipelineResult
from app.simulation.pipeline.snapshot import PipelineStatus
from app.simulation.reference.interpreter import (
    MAX_MAX_STEPS,
    ReferenceConfig,
    ReferenceInterpreter,
)
from app.simulation.reference.trace import ExecutionResult, ExecutionStatus

_STATUS_MAP = {
    PipelineStatus.HALTED: ExecutionStatus.HALTED,
    PipelineStatus.FAULTED: ExecutionStatus.FAULTED,
}


@dataclass(frozen=True, slots=True)
class EquivalenceReport:
    comparable: bool  # False when the pipeline stopped at its cycle limit
    matches: bool
    pipeline_status: PipelineStatus
    reference_status: ExecutionStatus
    retired: int
    reference_steps: int
    register_mismatches: tuple[tuple[int, int, int], ...]  # (register, reference, pipeline)
    memory_mismatches: tuple[tuple[int, int, int], ...]  # (address, reference, pipeline)
    fault_mismatch: str | None

    def describe(self) -> str:
        if not self.comparable:
            return "Not comparable: the pipeline reached its cycle limit."
        if self.matches:
            return "Pipeline architectural state matches the reference interpreter."
        parts = []
        if self.pipeline_status.value != self.reference_status.value:
            parts.append(f"status {self.pipeline_status.value} vs {self.reference_status.value}")
        if self.retired != self.reference_steps:
            parts.append(f"retired {self.retired} vs {self.reference_steps}")
        parts += [f"x{r}: ref {a} pipe {b}" for r, a, b in self.register_mismatches]
        parts += [f"M[{a:#x}]: ref {x} pipe {y}" for a, x, y in self.memory_mismatches]
        if self.fault_mismatch:
            parts.append(self.fault_mismatch)
        return "Mismatch: " + "; ".join(parts)


def run_reference_for(result: PipelineResult) -> ExecutionResult:
    config = result.config
    return ReferenceInterpreter(
        result.program,
        ReferenceConfig(
            data_memory_size=config.data_memory_size,
            max_steps=MAX_MAX_STEPS,
            initial_registers=config.initial_registers,
            initial_memory=config.initial_memory,
        ),
    ).run()


def compare_with_reference(result: PipelineResult) -> EquivalenceReport:
    reference = run_reference_for(result)
    comparable = result.status in _STATUS_MAP and reference.status in _STATUS_MAP.values()

    register_mismatches = tuple(
        (r, a, b)
        for r, (a, b) in enumerate(zip(reference.registers, result.registers, strict=True))
        if a != b
    )
    addresses = sorted(set(reference.memory) | set(result.memory))
    memory_mismatches = tuple(
        (a, reference.memory.get(a, 0), result.memory.get(a, 0))
        for a in addresses
        if reference.memory.get(a, 0) != result.memory.get(a, 0)
    )

    fault_mismatch: str | None = None
    ref_fault, pipe_fault = reference.fault, result.fault
    if (ref_fault is None) != (pipe_fault is None):
        fault_mismatch = "only one side faulted"
    elif ref_fault is not None and pipe_fault is not None:
        faulting_pc = result.timeline[pipe_fault.seq].instruction.pc
        if (ref_fault.kind, ref_fault.address, ref_fault.pc) != (
            pipe_fault.kind,
            pipe_fault.address,
            faulting_pc,
        ):
            fault_mismatch = "faults differ"

    matches = (
        comparable
        and _STATUS_MAP.get(result.status) is reference.status
        and result.stats.retired == reference.steps
        and not register_mismatches
        and not memory_mismatches
        and fault_mismatch is None
    )
    return EquivalenceReport(
        comparable=comparable,
        matches=matches,
        pipeline_status=result.status,
        reference_status=reference.status,
        retired=result.stats.retired,
        reference_steps=reference.steps,
        register_mismatches=register_mismatches,
        memory_mismatches=memory_mismatches,
        fault_mismatch=fault_mismatch,
    )
