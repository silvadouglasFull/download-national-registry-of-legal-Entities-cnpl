"""Resumable HTTP file downloader with integrity checks and async execution."""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from pathlib import Path

import requests

from config import DownloadRequest, HttpClientConfig
from file_storage import (
    IncompleteDownloadError,
    staged_file_writer,
    validate_file_size,
)
from progress_bar import download_progress_bar

logger = logging.getLogger(__name__)


def _resolve_expected_total_size(
    response: requests.Response,
    existing_bytes: int,
    is_resuming: bool,
) -> int:
    """Compute total expected file size from HTTP response headers."""
    raw_content_length = response.headers.get("content-length", "0")
    try:
        content_length = max(0, int(raw_content_length))
    except ValueError:
        content_length = 0

    if response.status_code == 206:
        return existing_bytes + content_length if content_length > 0 else existing_bytes
    if is_resuming and response.status_code == 200:
        return content_length
    return content_length


def _write_response_stream(
    response: requests.Response,
    part_path: Path,
    target_name: str,
    mode: str,
    start_offset: int,
    expected_total: int,
    chunk_size: int,
    disable_bar: bool,
) -> None:
    """Stream response chunks into staging file while updating progress."""
    with (
        part_path.open(mode) as file_obj,
        download_progress_bar(
            description=target_name,
            total_bytes=expected_total,
            initial_bytes=start_offset,
            disable=disable_bar,
        ) as progress,
    ):
        for chunk in response.iter_content(chunk_size=chunk_size):
            if chunk:
                written = file_obj.write(chunk)
                progress.update(written)


def download_file_sync(
    session: requests.Session,
    request: DownloadRequest,
    client_config: HttpClientConfig,
) -> Path:
    """Download or resume a remote file in chunks with integrity checks."""
    target_path = Path(request.destination)
    timeout = (client_config.connect_timeout, client_config.read_timeout)
    disable_bar = not sys.stderr.isatty()

    for attempt in range(1, request.attempts + 1):
        try:
            with staged_file_writer(
                target_path,
                resume=request.resume_enabled,
            ) as (part_path, existing_bytes):
                headers: dict[str, str] = {}
                is_resuming = existing_bytes > 0
                if is_resuming:
                    headers["Range"] = f"bytes={existing_bytes}-"

                with session.get(
                    str(request.url),
                    headers=headers,
                    stream=True,
                    timeout=timeout,
                ) as response:
                    if response.status_code == 416:
                        if target_path.exists() and existing_bytes > 0:
                            return target_path
                        if part_path != target_path:
                            part_path.unlink(missing_ok=True)
                        raise IncompleteDownloadError(
                            "HTTP 416 Range Not Satisfiable; reset partial file"
                        )

                    response.raise_for_status()
                    expected_total = _resolve_expected_total_size(
                        response,
                        existing_bytes,
                        is_resuming,
                    )

                    if is_resuming and response.status_code == 206:
                        mode = "ab"
                        start_offset = existing_bytes
                        logger.info(
                            "Resuming %s from byte %d",
                            target_path.name,
                            existing_bytes,
                        )
                    else:
                        mode = "wb"
                        start_offset = 0
                        if is_resuming:
                            logger.warning(
                                "Server ignored Range for %s (status %d); restarting",
                                target_path.name,
                                response.status_code,
                            )

                    _write_response_stream(
                        response=response,
                        part_path=part_path,
                        target_name=target_path.name,
                        mode=mode,
                        start_offset=start_offset,
                        expected_total=expected_total,
                        chunk_size=request.chunk_size,
                        disable_bar=disable_bar,
                    )

            validate_file_size(target_path, expected_total)
            return target_path
        except KeyboardInterrupt:
            logger.info("Download interrupted by user for %s", target_path.name)
            raise
        except Exception as exc:
            logger.warning(
                "Download failed on attempt %d/%d for %s: %s",
                attempt,
                request.attempts,
                request.url,
                exc,
            )
            if attempt == request.attempts:
                raise
            time.sleep(request.retry_base_delay * attempt)

    return target_path


async def download_file_async(
    session: requests.Session,
    request: DownloadRequest,
    client_config: HttpClientConfig,
) -> Path:
    """Run blocking resumable download off the FastAPI event loop."""
    return await asyncio.to_thread(
        download_file_sync,
        session,
        request,
        client_config,
    )
