"""Assembly validation and program schemas."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from app.models.common import ApiModel, DiagnosticModel, RequestModel

MAX_SOURCE_LENGTH = 200_000

Source = Annotated[str, Field(max_length=MAX_SOURCE_LENGTH, description="RISC-V assembly text")]


class InstructionModel(ApiModel):
    id: int
    pc: int
    opcode: str
    format: Literal["R", "I", "S", "B"]
    rd: int | None
    rs1: int | None
    rs2: int | None
    imm: int | None
    target_label: str | None
    target_pc: int | None
    text: str
    source_text: str
    line: int


class ProgramModel(ApiModel):
    instructions: list[InstructionModel]
    labels: dict[str, int]
    end_pc: int


class ValidateAssemblyRequest(RequestModel):
    source: Source


class ValidateAssemblyResponse(ApiModel):
    """Invalid assembly is a normal result here (``valid = false``), not an error."""

    valid: bool
    program: ProgramModel | None
    diagnostics: list[DiagnosticModel]
