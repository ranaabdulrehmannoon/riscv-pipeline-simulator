"""FastAPI application factory and ASGI entry point.

Run in development with::

    python -m uvicorn app.main:app --reload
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import REQUEST_ID_HEADER, configure_logging, install_request_logging
from app.services.sessions import SessionStore


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a configured FastAPI application with its own session store."""
    resolved = settings if settings is not None else get_settings()
    configure_logging(resolved.log_level)

    application = FastAPI(
        title="RISC-V Pipeline Simulator API",
        version=__version__,
        description=(
            "Backend for the RISC-V Pipeline Hazard and Branch Prediction "
            "Simulator. All processor behaviour is computed by the pure-Python "
            "engine in app.simulation; this API only drives it and returns copies "
            "of its immutable state."
        ),
    )
    application.state.sessions = SessionStore(
        max_sessions=resolved.max_sessions, ttl_seconds=resolved.session_ttl_seconds
    )
    register_exception_handlers(application)
    install_request_logging(application)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    application.include_router(api_router)
    # Ensure dependency lookups inside this app use the same settings object.
    application.dependency_overrides[get_settings] = lambda: resolved
    return application


app = create_app()
