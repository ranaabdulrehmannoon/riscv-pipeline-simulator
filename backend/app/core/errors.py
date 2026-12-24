"""Structured error responses (API_SPECIFICATION section 3).

Every failure, expected or not, is returned in one envelope::

    {"error": {"code": "...", "message": "...", "diagnostics": [...] | null,
               "details": [...] | null}}

Engine exceptions are mapped here, so routers never translate errors themselves.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.simulation.assembler.diagnostics import AssemblyError
from app.simulation.errors import ConfigurationError, InterpreterStateError, InvalidCycleError

logger = logging.getLogger("app.errors")


class ApiError(Exception):
    """An error with an explicit HTTP status and stable error code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    diagnostics: list[dict[str, Any]] | None = None,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "diagnostics": diagnostics,
                "details": details,
            }
        },
    )


def _diagnostics(error: AssemblyError) -> list[dict[str, Any]]:
    return [
        {
            "line": d.line,
            "column": d.column,
            "end_column": d.end_column,
            "severity": d.severity,
            "code": d.code.value,
            "message": d.message,
        }
        for d in error.diagnostics
    ]


def _validation_details(error: RequestValidationError) -> list[dict[str, Any]]:
    return [
        {
            "location": [str(part) for part in item.get("loc", ())],
            "message": str(item.get("msg", "")),
            "type": str(item.get("type", "")),
        }
        for item in error.errors()
    ]


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, error: ApiError) -> JSONResponse:
        return error_response(error.status_code, error.code, error.message, details=error.details)

    @app.exception_handler(AssemblyError)
    async def _assembly_error(_: Request, error: AssemblyError) -> JSONResponse:
        count = len(error.diagnostics)
        return error_response(
            422,
            "assembly_error",
            f"The program contains {count} error{'s' if count != 1 else ''}.",
            diagnostics=_diagnostics(error),
        )

    @app.exception_handler(ConfigurationError)
    async def _configuration_error(_: Request, error: ConfigurationError) -> JSONResponse:
        return error_response(400, "invalid_config", str(error))

    @app.exception_handler(InvalidCycleError)
    async def _invalid_cycle(_: Request, error: InvalidCycleError) -> JSONResponse:
        return error_response(400, "invalid_cycle", str(error))

    @app.exception_handler(InterpreterStateError)
    async def _finished(_: Request, error: InterpreterStateError) -> JSONResponse:
        return error_response(409, "simulation_finished", str(error))

    @app.exception_handler(RequestValidationError)
    async def _request_validation(_: Request, error: RequestValidationError) -> JSONResponse:
        return error_response(
            422,
            "validation_error",
            "The request is not valid.",
            details=_validation_details(error),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, error: StarletteHTTPException) -> JSONResponse:
        codes = {404: "not_found", 405: "method_not_allowed"}
        return error_response(
            error.status_code, codes.get(error.status_code, "http_error"), str(error.detail)
        )

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, error: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return error_response(
            500, "internal_error", "An unexpected error occurred; it has been logged."
        )
