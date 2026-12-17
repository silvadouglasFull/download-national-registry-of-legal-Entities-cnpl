"""Central router registration for FastAPI application modules."""

from __future__ import annotations

from fastapi import APIRouter

from app.download import router as download_router
from app.logs import attach_memory_log_handler
from app.logs import router as logs_router
from app.status import router as status_router

attach_memory_log_handler()

api_router = APIRouter()
api_router.include_router(download_router)
api_router.include_router(status_router)
api_router.include_router(logs_router)
