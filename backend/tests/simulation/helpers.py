"""Shared helpers for engine tests."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from app.simulation.assembler import AssemblyError, Diagnostic, assemble
from app.simulation.reference import ExecutionResult, ReferenceConfig, run_program


def run(
    source: str,
    registers: Mapping[int, int] | None = None,
    memory: Mapping[int, int] | None = None,
    max_steps: int = 10_000,
    data_memory_size: int = 4096,
) -> ExecutionResult:
    config = ReferenceConfig(
        data_memory_size=data_memory_size,
        max_steps=max_steps,
        initial_registers=dict(registers or {}),
        initial_memory=dict(memory or {}),
    )
    return run_program(source, config)


def diagnostics(source: str) -> tuple[Diagnostic, ...]:
    with pytest.raises(AssemblyError) as excinfo:
        assemble(source)
    return excinfo.value.diagnostics


def single_diagnostic(source: str) -> Diagnostic:
    found = diagnostics(source)
    assert len(found) == 1, [str(d) for d in found]
    return found[0]
