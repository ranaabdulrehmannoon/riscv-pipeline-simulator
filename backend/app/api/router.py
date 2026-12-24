"""Aggregate router mounted under ``API_PREFIX``."""

from fastapi import APIRouter

from app.api.routes import assembly, health, simulations

API_PREFIX = "/api"

api_router = APIRouter(prefix=API_PREFIX)
api_router.include_router(health.router)
api_router.include_router(assembly.router)
api_router.include_router(simulations.router)
