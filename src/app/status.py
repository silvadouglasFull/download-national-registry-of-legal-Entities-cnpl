"""Status endpoint module for querying background download pipeline state."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.download import _active_task, _last_status

router = APIRouter(tags=["downloads"])


class DownloadStatusResponse(BaseModel):
    """Response model describing the current background download execution state."""

    task_running: bool = Field(..., description="Whether a background pipeline task is currently active")
    state: str = Field(..., description="Execution lifecycle state: idle, running, completed, or failed")
    message: str = Field(..., description="Human-readable status message")
    error: str | None = Field(default=None, description="Error details when execution fails")


@router.get("/downloads/status", response_model=DownloadStatusResponse)
async def get_download_status() -> DownloadStatusResponse:
    """Return current state of the background download and filtering task."""
    snapshot: dict[str, Any] = dict(_last_status)
    task_running = _active_task is not None and not _active_task.done()
    return DownloadStatusResponse(
        task_running=task_running,
        state=str(snapshot.get("state", "idle")),
        message=str(snapshot.get("message", "")),
        error=snapshot.get("error"),
    )
