"""Unit and integration tests for src/app/main.py using pytest and FastAPI TestClient."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

import app.main as main_module
from app.main import app


def _reset_task_state() -> None:
    """Reset module-level background task state between tests."""
    main_module._active_task = None
    main_module._last_status = {
        "state": "idle",
        "message": "Nenhuma execução iniciada.",
        "error": None,
    }


def test_start_downloads_invalid_uf_returns_422() -> None:
    """Reject non-alphabetic or improperly formatted UF query parameter."""
    _reset_task_state()
    client = TestClient(app)

    response = client.post("/downloads/start", params={"uf": "S1"})

    assert response.status_code == 422
    assert "uf" in response.json()["detail"].lower()


def test_start_downloads_invalid_tom_returns_422() -> None:
    """Reject non-numeric TOM municipality code with readable error message."""
    _reset_task_state()
    client = TestClient(app)

    response = client.post("/downloads/start", params={"tom": "ABCD"})

    assert response.status_code == 422
    assert "tom" in response.json()["detail"].lower()


def test_start_downloads_skip_download_without_tom_returns_422() -> None:
    """Require TOM code when skip_download is true in non-interactive API mode."""
    _reset_task_state()
    client = TestClient(app)

    response = client.post("/downloads/start", params={"skip_download": True})

    assert response.status_code == 422
    assert "tom" in response.json()["detail"].lower()


def test_start_downloads_cnae_without_tom_returns_422() -> None:
    """Require TOM code when CNAE filter is provided."""
    _reset_task_state()
    client = TestClient(app)

    response = client.post("/downloads/start", params={"cnae": "4711302"})

    assert response.status_code == 422
    assert "tom" in response.json()["detail"].lower()


def test_start_downloads_conflict_when_already_running() -> None:
    """Return HTTP 409 when a background CLI task is already active."""
    _reset_task_state()
    dummy_task = MagicMock(spec=asyncio.Task)
    dummy_task.done.return_value = False
    main_module._active_task = dummy_task

    try:
        client = TestClient(app)
        response = client.post("/downloads/start")

        assert response.status_code == 409
        assert "andamento" in response.json()["detail"].lower()
    finally:
        _reset_task_state()


def test_start_downloads_dispatches_and_calls_download_file_sync(tmp_path: Path) -> None:
    """Dispatch background execution, normalize params, and invoke download_file_sync."""
    _reset_task_state()
    output_dir = tmp_path / "downloads"
    output_dir.mkdir(parents=True, exist_ok=True)
    completed_zip = output_dir / "Estabelecimentos0.zip"
    completed_zip.write_bytes(b"ZIPDATA")

    mock_session = MagicMock()
    mock_session.close = MagicMock()

    with (
        patch("app.main.build_estabelecimentos_urls", return_value=[("Estabelecimentos0.zip", "https://example.test/0.zip")]),
        patch("app.main.create_session", return_value=mock_session),
        patch("app.main.download_file_sync", return_value=completed_zip) as mock_download,
        patch("app.main._run_municipality_filter") as mock_filter,
    ):
        with TestClient(app) as client:
            response = client.post(
                "/downloads/start",
                params={
                    "output_dir": str(output_dir),
                    "count": 1,
                    "attempts": 2,
                    "no_resume": True,
                    "uf": "sp",
                    "tom": "6703",
                    "cnae": "4711-3/02",
                },
            )

            assert response.status_code == 202
            payload: dict[str, Any] = response.json()
            assert payload["status"] == "dispatched"
            assert payload["parameters"]["uf"] == "SP"
            assert payload["parameters"]["tom"] == "6703"
            assert payload["parameters"]["cnae"] == "4711302"

        mock_download.assert_called_once()
        mock_filter.assert_called_once()
        mock_session.close.assert_called_once()

    _reset_task_state()
