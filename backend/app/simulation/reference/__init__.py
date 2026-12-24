"""Sequential reference interpreter: the architectural ground truth."""

from app.simulation.reference.interpreter import (
    DEFAULT_MAX_STEPS,
    MAX_MAX_STEPS,
    ReferenceConfig,
    ReferenceInterpreter,
    run_program,
)
from app.simulation.reference.trace import (
    BranchOutcome,
    ExecutionResult,
    ExecutionStatus,
    Fault,
    MemoryRead,
    MemoryWrite,
    TraceEntry,
    format_trace,
)

__all__ = [
    "DEFAULT_MAX_STEPS",
    "MAX_MAX_STEPS",
    "BranchOutcome",
    "ExecutionResult",
    "ExecutionStatus",
    "Fault",
    "MemoryRead",
    "MemoryWrite",
    "ReferenceConfig",
    "ReferenceInterpreter",
    "TraceEntry",
    "format_trace",
    "run_program",
]
