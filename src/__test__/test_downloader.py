"""Unit and async tests for src/downloader.py and file size validation using pytest."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import requests

from config import DownloadRequest, HttpClientConfig
from downloader import (
    _resolve_expected_total_size,
    download_file_async,
    download_file_sync,
)
from file_storage import IncompleteDownloadError, validate_file_size


class DummyResponse:
    """Minimal mock for streaming requests.Response objects."""

    def __init__(
        self,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        chunks: list[bytes] | None = None,
        raise_for_status_exc: Exception | None = None,
    ) -> None:
        self.status_code = status_code
        self.headers = headers or {}
        self._chunks = chunks or []
        self._raise_for_status_exc = raise_for_status_exc

    def __enter__(self) -> DummyResponse:
        """Enter context manager returning the dummy response."""
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        """Exit context manager without suppressing exceptions."""
        return False

    def raise_for_status(self) -> None:
        """Raise configured HTTP error if present."""
        if self._raise_for_status_exc is not None:
            raise self._raise_for_status_exc

    def iter_content(self, chunk_size: int = 8192):
        """Yield configured response payload chunks."""
        _ = chunk_size
        for chunk in self._chunks:
            yield chunk


def _make_request(
    destination: Path,
    attempts: int = 3,
    resume_enabled: bool = True,
) -> DownloadRequest:
    """Create a DownloadRequest instance using string destination for Pydantic validation."""
    return DownloadRequest(
        url="https://example.test/file.zip",
        destination=str(destination),
        chunk_size=4,
        attempts=attempts,
        retry_base_delay=0.0,
        resume_enabled=resume_enabled,
    )


def _make_client_config() -> HttpClientConfig:
    """Create an HttpClientConfig instance with short test timeouts."""
    return HttpClientConfig(connect_timeout=1.0, read_timeout=2.0)


def test_validate_file_size_missing_file_raises(tmp_path: Path) -> None:
    """Raise IncompleteDownloadError when target file does not exist."""
    missing = tmp_path / "Estabelecimentos0.zip"

    with pytest.raises(IncompleteDownloadError, match="Missing output file"):
        validate_file_size(missing, expected_total_size=10)


def test_validate_file_size_smaller_than_expected_raises(tmp_path: Path) -> None:
    """Raise IncompleteDownloadError when actual size is below expected total."""
    file_path = tmp_path / "Estabelecimentos0.zip"
    file_path.write_bytes(b"ABC")

    with pytest.raises(IncompleteDownloadError, match="Incomplete download: 3/10 bytes"):
        validate_file_size(file_path, expected_total_size=10)


def test_validate_file_size_exact_or_unknown_expected_succeeds(tmp_path: Path) -> None:
    """Succeed when file matches expected size or expected size is non-positive."""
    file_path = tmp_path / "Estabelecimentos0.zip"
    file_path.write_bytes(b"ABCDEFGH")

    validate_file_size(file_path, expected_total_size=8)
    validate_file_size(file_path, expected_total_size=0)
    validate_file_size(file_path, expected_total_size=-1)


def test_resolve_expected_total_size_partial_content() -> None:
    """Compute total size when server responds with HTTP 206 Partial Content."""
    response = DummyResponse(status_code=206, headers={"content-length": "6"})
    assert _resolve_expected_total_size(response, existing_bytes=10, is_resuming=True) == 16


def test_resolve_expected_total_size_full_content() -> None:
    """Return content-length directly on HTTP 200 responses."""
    response = DummyResponse(status_code=200, headers={"content-length": "100"})
    assert _resolve_expected_total_size(response, existing_bytes=0, is_resuming=False) == 100


def test_download_file_sync_fresh_download_and_promotion(tmp_path: Path) -> None:
    """Download a complete file from byte 0 and promote .part to destination."""
    destination = tmp_path / "Estabelecimentos0.zip"
    request = _make_request(destination=destination)
    config = _make_client_config()
    session = MagicMock(spec=requests.Session)
    session.get.return_value = DummyResponse(
        status_code=200,
        headers={"content-length": "8"},
        chunks=[b"ABCD", b"EFGH"],
    )

    with patch("downloader.download_progress_bar") as mock_bar:
        progress_mock = MagicMock()
        mock_bar.return_value.__enter__.return_value = progress_mock

        result = download_file_sync(session, request, config)

    assert result == destination
    assert destination.exists()
    assert destination.read_bytes() == b"ABCDEFGH"
    assert not (tmp_path / "Estabelecimentos0.zip.part").exists()
    session.get.assert_called_once_with(
        "https://example.test/file.zip",
        headers={},
        stream=True,
        timeout=(1.0, 2.0),
    )


def test_download_file_sync_resumes_from_existing_part(tmp_path: Path) -> None:
    """Send Range header from existing .part size and append remaining bytes."""
    destination = tmp_path / "Estabelecimentos0.zip"
    part_path = tmp_path / "Estabelecimentos0.zip.part"
    part_path.write_bytes(b"ABCD")

    request = _make_request(destination=destination, resume_enabled=True)
    config = _make_client_config()
    session = MagicMock(spec=requests.Session)
    session.get.return_value = DummyResponse(
        status_code=206,
        headers={"content-length": "4"},
        chunks=[b"EFGH"],
    )

    with patch("downloader.download_progress_bar") as mock_bar:
        progress_mock = MagicMock()
        mock_bar.return_value.__enter__.return_value = progress_mock

        result = download_file_sync(session, request, config)

    assert result == destination
    assert destination.read_bytes() == b"ABCDEFGH"
    session.get.assert_called_once_with(
        "https://example.test/file.zip",
        headers={"Range": "bytes=4-"},
        stream=True,
        timeout=(1.0, 2.0),
    )


def test_download_file_sync_resets_part_on_http_416(tmp_path: Path) -> None:
    """Remove partial file on HTTP 416 and retry from byte 0."""
    destination = tmp_path / "Estabelecimentos0.zip"
    part_path = tmp_path / "Estabelecimentos0.zip.part"
    part_path.write_bytes(b"INVALID_DATA")

    request = _make_request(destination=destination, attempts=2, resume_enabled=True)
    config = _make_client_config()
    session = MagicMock(spec=requests.Session)
    session.get.side_effect = [
        DummyResponse(status_code=416),
        DummyResponse(
            status_code=200,
            headers={"content-length": "4"},
            chunks=[b"DATA"],
        ),
    ]

    with patch("downloader.download_progress_bar") as mock_bar:
        progress_mock = MagicMock()
        mock_bar.return_value.__enter__.return_value = progress_mock

        result = download_file_sync(session, request, config)

    assert result == destination
    assert destination.read_bytes() == b"DATA"
    assert not part_path.exists()
    assert session.get.call_count == 2


def test_download_file_sync_propagates_keyboard_interrupt_immediately(tmp_path: Path) -> None:
    """Propagate KeyboardInterrupt without sleeping or retrying."""
    destination = tmp_path / "Estabelecimentos0.zip"
    request = _make_request(destination=destination, attempts=3)
    config = _make_client_config()
    session = MagicMock(spec=requests.Session)
    session.get.side_effect = KeyboardInterrupt()

    with (
        patch("downloader.time.sleep") as mock_sleep,
        pytest.raises(KeyboardInterrupt),
    ):
        download_file_sync(session, request, config)

    mock_sleep.assert_not_called()
    assert session.get.call_count == 1


def test_download_file_async_delegates_to_sync_downloader(tmp_path: Path) -> None:
    """Execute download_file_sync inside a worker thread and return destination path."""
    destination = tmp_path / "Estabelecimentos0.zip"
    request = _make_request(destination=destination)
    config = _make_client_config()
    session = MagicMock(spec=requests.Session)

    async def _run() -> Path:
        """Run coroutine invoking download_file_async with mocked sync function."""
        with patch("downloader.download_file_sync", return_value=destination) as mock_sync:
            path = await download_file_async(session, request, config)
            mock_sync.assert_called_once_with(session, request, config)
            return path

    assert asyncio.run(_run()) == destination
