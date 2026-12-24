"""Schemas shared by several endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    """Base for response models: immutable, no unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class RequestModel(BaseModel):
    """Base for request bodies: unknown fields are rejected (typos surface as 422)."""

    model_config = ConfigDict(extra="forbid")


class DiagnosticModel(ApiModel):
    line: int
    column: int
    end_column: int
    severity: str
    code: str
    message: str


class ErrorBody(ApiModel):
    code: str
    message: str
    diagnostics: list[DiagnosticModel] | None = None
    details: list[dict[str, Any]] | None = None


class ErrorResponse(ApiModel):
    error: ErrorBody


class MemoryWordModel(ApiModel):
    address: int
    value: int  # unsigned 32-bit pattern
