"""Download and municipality/CNAE filtering logic for the FastAPI background pipeline."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from cli import (
    DEFAULT_OUTPUT_DIR,
    DEFAULT_REMOTE_DIR,
    DEFAULT_SHARE_TOKEN,
    DEFAULT_UF,
    _collect_local_zips,
    _normalize_cnae_code,
    _normalize_tom_code,
    _run_municipality_filter,
)
from config import DownloadRequest, HttpClientConfig
from downloader import download_file_sync
from http_session import create_session
from receita_urls import build_estabelecimentos_urls

logger = logging.getLogger(__name__)

router = APIRouter(tags=["downloads"])

_active_task: asyncio.Task[None] | None = None
_task_lock = asyncio.Lock()
_last_status: dict[str, Any] = {
    "state": "idle",
    "message": "Nenhuma execução iniciada.",
    "error": None,
}


class PipelineDispatchResponse(BaseModel):
    """Structured response returned after attempting to dispatch the CLI pipeline."""

    status: str = Field(..., description="Execution dispatch state")
    message: str = Field(..., description="Human-readable feedback for the user")
    parameters: dict[str, Any] = Field(..., description="Validated parameters used")


def _execute_cli_pipeline_sync(
    *,
    share_token: str,
    remote_dir: str,
    output_dir: Path,
    count: int,
    attempts: int,
    no_resume: bool,
    uf: str,
    skip_download: bool,
    tom: str | None,
    cnae: str | None,
    no_secondary_cnae: bool,
) -> None:
    """Run the exact synchronous download and filter functions used by src/cli.py."""
    targets = build_estabelecimentos_urls(
        share_token=share_token,
        remote_dir=remote_dir,
        count=max(0, count),
    )
    expected_filenames = [filename for filename, _ in targets]
    include_secondary_cnae = not no_secondary_cnae

    if skip_download:
        local_zips = _collect_local_zips(
            output_dir=output_dir,
            expected_filenames=expected_filenames,
        )
        _run_municipality_filter(
            zip_paths=local_zips,
            output_dir=output_dir,
            uf=uf,
            tom_code=tom,
            cnae_code=cnae,
            include_secondary_cnae=include_secondary_cnae,
        )
        return

    client_config = HttpClientConfig()
    session = create_session(client_config)
    downloaded_zips: list[Path] = []

    try:
        for filename, url in targets:
            destination = output_dir / filename
            request = DownloadRequest(
                url=url,
                destination=str(destination),
                attempts=attempts,
                resume_enabled=not no_resume,
            )
            completed_path = download_file_sync(
                session=session,
                request=request,
                client_config=client_config,
            )
            downloaded_zips.append(completed_path)
    finally:
        session.close()

    if tom is not None or cnae is not None:
        _run_municipality_filter(
            zip_paths=downloaded_zips,
            output_dir=output_dir,
            uf=uf,
            tom_code=tom,
            cnae_code=cnae,
            include_secondary_cnae=include_secondary_cnae,
        )


async def _run_pipeline_background(**kwargs: Any) -> None:
    """Execute the blocking CLI pipeline in a worker thread without blocking the event loop."""
    _last_status.update(
        {
            "state": "running",
            "message": "Pipeline de download/filtro em andamento.",
            "error": None,
        }
    )
    try:
        await asyncio.to_thread(_execute_cli_pipeline_sync, **kwargs)
        _last_status.update(
            {
                "state": "completed",
                "message": "Execução concluída com sucesso.",
                "error": None,
            }
        )
    except Exception as exc:
        logger.exception("Erro ao executar pipeline via API")
        _last_status.update(
            {
                "state": "failed",
                "message": f"Falha na execução: {exc}",
                "error": str(exc),
            }
        )


@router.post(
    "/downloads/start",
    response_model=PipelineDispatchResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_downloads(
    share_token: str = Query(
        default=DEFAULT_SHARE_TOKEN,
        min_length=1,
        description="Public share token from Receita Federal link",
    ),
    remote_dir: str = Query(
        default=DEFAULT_REMOTE_DIR,
        min_length=1,
        description="Remote directory inside the share (e.g. /2026-12)",
    ),
    output_dir: str = Query(
        default=DEFAULT_OUTPUT_DIR,
        min_length=1,
        description="Local directory to save downloaded files",
    ),
    count: int = Query(
        default=10,
        ge=0,
        description="Number of Estabelecimentos files (0..count-1)",
    ),
    attempts: int = Query(
        default=5,
        ge=1,
        description="Max retry attempts per file",
    ),
    no_resume: bool = Query(
        default=False,
        description="Disable byte-range resume and restart downloads",
    ),
    uf: str = Query(
        default=DEFAULT_UF,
        min_length=2,
        max_length=2,
        description="State UF code for filtering (default: SP)",
    ),
    skip_download: bool = Query(
        default=False,
        description="Skip downloads and go directly to filtering existing local ZIP files by TOM code",
    ),
    tom: str | None = Query(
        default=None,
        description="4-digit Receita Federal TOM municipality code (e.g. 6703)",
    ),
    cnae: str | None = Query(
        default=None,
        description="CNAE code (e.g. 4711302 or 4711-3/02) to combine with TOM filter",
    ),
    no_secondary_cnae: bool = Query(
        default=False,
        description="Match only primary CNAE instead of including secondary CNAEs",
    ),
) -> PipelineDispatchResponse:
    """Validate CLI-compatible query params and dispatch the pipeline without blocking FastAPI."""
    global _active_task

    if not uf.isalpha():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Parâmetro 'uf' inválido: informe exatamente 2 letras (ex.: SP).",
        )

    normalized_uf = uf.upper()
    normalized_remote_dir = remote_dir if remote_dir.startswith("/") else f"/{remote_dir}"

    resolved_tom: str | None = None
    if tom is not None:
        try:
            resolved_tom = _normalize_tom_code(tom)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Parâmetro 'tom' inválido: {exc}. Informe apenas dígitos numéricos (ex.: 6703).",
            ) from exc

    resolved_cnae: str | None = None
    if cnae is not None:
        try:
            resolved_cnae = _normalize_cnae_code(cnae)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Parâmetro 'cnae' inválido: {exc}. Informe um código CNAE válido (ex.: 4711302).",
            ) from exc

    if skip_download and resolved_tom is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Informe o parâmetro 'tom' quando 'skip_download=true' em execução não interativa.",
        )

    if resolved_cnae is not None and resolved_tom is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Informe o parâmetro 'tom' ao combinar o filtro com 'cnae'.",
        )

    params = {
        "share_token": share_token.strip(),
        "remote_dir": normalized_remote_dir.strip(),
        "output_dir": Path(output_dir),
        "count": count,
        "attempts": attempts,
        "no_resume": no_resume,
        "uf": normalized_uf,
        "skip_download": skip_download,
        "tom": resolved_tom,
        "cnae": resolved_cnae,
        "no_secondary_cnae": no_secondary_cnae,
    }

    async with _task_lock:
        if _active_task is not None and not _active_task.done():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Já existe uma execução do CLI/download em andamento.",
            )
        _active_task = asyncio.create_task(_run_pipeline_background(**params))

    return PipelineDispatchResponse(
        status="dispatched",
        message="Execução disparada em segundo plano com sucesso.",
        parameters={**params, "output_dir": str(params["output_dir"])},
    )
