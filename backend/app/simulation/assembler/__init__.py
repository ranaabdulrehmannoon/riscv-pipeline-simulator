"""Assembler: RISC-V assembly text -> :class:`Program` (or :class:`AssemblyError`)."""

from app.simulation.assembler.diagnostics import AssemblyError, Diagnostic, DiagnosticCode
from app.simulation.assembler.parser import assemble
from app.simulation.assembler.program import Instruction, Program

__all__ = ["AssemblyError", "Diagnostic", "DiagnosticCode", "Instruction", "Program", "assemble"]
