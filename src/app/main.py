"""FastAPI application entry point."""

from __future__ import annotations

from fastapi import FastAPI

from app.router import api_router

app = FastAPI(title="Resumable File Downloader API")
app.include_router(api_router)
