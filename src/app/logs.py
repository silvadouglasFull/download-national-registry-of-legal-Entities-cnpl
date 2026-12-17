"""Real-time log and progress streaming endpoint using a thread-safe buffer and SSE."""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from collections import deque
from typing import Any, AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

router = APIRouter(tags=["logs"])

_MAX_BUFFER_LINES = 500
_LOG_BUFFER: deque[str] = deque(maxlen=_MAX_BUFFER_LINES)
_BUFFER_LOCK = threading.Lock()


def push_stream_line(line: str) -> None:
    """Append a non-empty cleaned line to the shared log buffer in a thread-safe manner."""
    cleaned = line.strip()
    if not cleaned:
        return
    with _BUFFER_LOCK:
        _LOG_BUFFER.append(cleaned)


class MemoryBufferLogHandler(logging.Handler):
    """Store formatted logging records in a bounded thread-safe buffer."""

    def emit(self, record: logging.LogRecord) -> None:
        """Format and store a single log record."""
        try:
            push_stream_line(self.format(record))
        except Exception:
            self.handleError(record)


class _StreamCarriageReturnTee:
    """Wrap a text stream to forward lines delimited by CR or LF while preserving output."""

    def __init__(self, target_stream: Any) -> None:
        """Initialize the tee wrapper around a target stream."""
        self._target = target_stream
        self._line_buffer: list[str] = []
        self._lock = threading.Lock()

    def write(self, data: str) -> int:
        """Write data to the underlying stream and emit completed segments on CR/LF."""
        if not data:
            return 0
        written = self._target.write(data)
        with self._lock:
            for ch in data:
                if ch in ("\r", "\n"):
                    segment = "".join(self._line_buffer).strip()
                    self._line_buffer.clear()
                    if segment:
                        push_stream_line(segment)
                else:
                    self._line_buffer.append(ch)
        return written

    def flush(self) -> None:
        """Flush the underlying stream and emit any remaining buffered text."""
        self._target.flush()
        with self._lock:
            remainder = "".join(self._line_buffer).strip()
            self._line_buffer.clear()
            if remainder:
                push_stream_line(remainder)

    def isatty(self) -> bool:
        """Delegate TTY detection to the wrapped stream."""
        return bool(getattr(self._target, "isatty", lambda: False)())

    def __getattr__(self, name: str) -> Any:
        """Delegate remaining attributes to the underlying stream."""
        return getattr(self._target, name)


def attach_memory_log_handler(logger_names: list[str] | None = None) -> None:
    """Attach the memory log handler and wrap stderr/stdout for CR-based progress lines."""
    handler = MemoryBufferLogHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    targets = [logging.getLogger()] if not logger_names else [logging.getLogger(n) for n in logger_names]
    for target in targets:
        if not any(isinstance(h, MemoryBufferLogHandler) for h in target.handlers):
            target.addHandler(handler)

    if not isinstance(sys.stderr, _StreamCarriageReturnTee):
        sys.stderr = _StreamCarriageReturnTee(sys.stderr)
    if not isinstance(sys.stdout, _StreamCarriageReturnTee):
        sys.stdout = _StreamCarriageReturnTee(sys.stdout)


async def _log_stream_generator(request: Request, last_index: int = 0) -> AsyncIterator[str]:
    """Yield buffered log and progress lines as Server-Sent Events until client disconnects."""
    cursor = last_index
    try:
        while not await request.is_disconnected():
            with _BUFFER_LOCK:
                snapshot = list(_LOG_BUFFER)
            if cursor > len(snapshot):
                cursor = 0
            while cursor < len(snapshot):
                yield f"data: {snapshot[cursor]}\n\n"
                cursor += 1
            await asyncio.sleep(0.5)
    except asyncio.CancelledError:
        return


@router.get("/downloads/logs/stream")
async def stream_download_logs(request: Request, tail: int = 50) -> StreamingResponse:
    """Stream real-time logs and progress updates over SSE."""
    with _BUFFER_LOCK:
        total = len(_LOG_BUFFER)
    start_idx = max(0, total - max(0, tail))
    return StreamingResponse(
        _log_stream_generator(request=request, last_index=start_idx),
        media_type="text/event-stream",
    )
