"""Streaming reader and TOM municipality filter for Receita Federal ESTABELE ZIP files."""

from __future__ import annotations

import csv
import io
import sys
import zipfile
from pathlib import Path
from typing import IO, Iterator

from progress_bar import download_progress_bar

IDX_CNPJ_BASICO = 0
IDX_CNPJ_ORDEM = 1
IDX_CNPJ_DV = 2
IDX_MATRIZ_FILIAL = 3
IDX_NOME_FANTASIA = 4
IDX_SITUACAO_CADASTRAL = 5
IDX_CNAE_PRINCIPAL = 11
IDX_CNAE_SECUNDARIO = 12
IDX_UF = 19
IDX_MUNICIPIO = 20

OUTPUT_HEADERS = [
    "cnpj_basico",
    "cnpj_ordem",
    "cnpj_dv",
    "matriz_filial",
    "nome_fantasia",
    "situacao_cadastral",
    "cnae_principal",
    "cnae_secundario",
    "uf",
    "municipio_codigo",
]


class _ProgressBinaryReader(io.RawIOBase):
    """Wrap a binary stream and advance a tqdm progress bar by bytes read."""

    def __init__(self, raw_stream: IO[bytes], progress_bar: object) -> None:
        super().__init__()
        self._raw_stream = raw_stream
        self._progress_bar = progress_bar

    def readable(self) -> bool:
        """Return True because this wrapper only supports reading."""
        return True

    def readinto(self, buffer: bytearray | memoryview) -> int:
        """Read bytes into buffer and update progress bar with byte count."""
        view = memoryview(buffer)
        data = self._raw_stream.read(len(view))
        if not data:
            return 0
        count = len(data)
        view[:count] = data
        update_fn = getattr(self._progress_bar, "update", None)
        if callable(update_fn):
            update_fn(count)
        return count


def iter_estabele_rows_from_zip(
    zip_path: Path,
    disable_progress: bool | None = None,
) -> Iterator[list[str]]:
    """Yield CSV rows from an ESTABELE member inside a ZIP archive via streaming."""
    should_disable = (not sys.stderr.isatty()) if disable_progress is None else disable_progress

    with zipfile.ZipFile(zip_path, "r") as zf:
        info = next(
            (item for item in zf.infolist() if "ESTABELE" in item.filename.upper()),
            None,
        )
        if info is None:
            raise FileNotFoundError(f"No ESTABELE entry found in {zip_path}")

        with (
            zf.open(info, "r") as raw_file,
            download_progress_bar(
                description=f"{zip_path.name}:{info.filename}",
                total_bytes=info.file_size,
                initial_bytes=0,
                disable=should_disable,
            ) as progress,
        ):
            counted_stream = _ProgressBinaryReader(raw_file, progress)
            text_stream = io.TextIOWrapper(
                counted_stream,
                encoding="latin-1",
                errors="replace",
                newline="",
            )
            reader = csv.reader(text_stream, delimiter=";", quotechar='"')
            for row in reader:
                if row:
                    yield row


def _extract_row_fields(row: list[str], uf: str, municipio_codigo: str) -> list[str] | None:
    """Return formatted output columns if row matches target UF and TOM municipality code."""
    row_uf = row[IDX_UF].strip().upper() if len(row) > IDX_UF else ""
    row_mun = row[IDX_MUNICIPIO].strip() if len(row) > IDX_MUNICIPIO else ""
    if row_uf != uf or row_mun != municipio_codigo:
        return None

    return [
        row[IDX_CNPJ_BASICO].strip() if len(row) > IDX_CNPJ_BASICO else "",
        row[IDX_CNPJ_ORDEM].strip() if len(row) > IDX_CNPJ_ORDEM else "",
        row[IDX_CNPJ_DV].strip() if len(row) > IDX_CNPJ_DV else "",
        row[IDX_MATRIZ_FILIAL].strip() if len(row) > IDX_MATRIZ_FILIAL else "",
        row[IDX_NOME_FANTASIA].strip() if len(row) > IDX_NOME_FANTASIA else "",
        row[IDX_SITUACAO_CADASTRAL].strip() if len(row) > IDX_SITUACAO_CADASTRAL else "",
        row[IDX_CNAE_PRINCIPAL].strip() if len(row) > IDX_CNAE_PRINCIPAL else "",
        row[IDX_CNAE_SECUNDARIO].strip() if len(row) > IDX_CNAE_SECUNDARIO else "",
        row_uf,
        row_mun,
    ]


def filter_by_municipality_and_uf(
    zip_paths: list[Path],
    municipio_codigo: str,
    uf: str,
    output_csv: Path,
    disable_progress: bool | None = None,
) -> int:
    """Filter establishments across ZIP archives into a filtered CSV file."""
    normalized_uf = uf.strip().upper()
    normalized_tom = municipio_codigo.strip()
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    matched = 0

    with output_csv.open("w", newline="", encoding="utf-8") as out_f:
        writer = csv.writer(out_f, delimiter=";")
        writer.writerow(OUTPUT_HEADERS)

        for zip_path in zip_paths:
            if not zip_path.is_file():
                continue
            for row in iter_estabele_rows_from_zip(
                zip_path,
                disable_progress=disable_progress,
            ):
                selected = _extract_row_fields(row, normalized_uf, normalized_tom)
                if selected is not None:
                    writer.writerow(selected)
                    matched += 1

    return matched
