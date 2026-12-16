"""Streaming reader and TOM municipality/CNAE filter for Receita Federal ESTABELE ZIP files."""

from __future__ import annotations

import csv
import io
import sys
import zipfile
from pathlib import Path
from typing import IO, Callable, Iterator

from progress_bar import download_progress_bar

IDX_CNPJ_BASICO = 0
IDX_CNPJ_ORDEM = 1
IDX_CNPJ_DV = 2
IDX_MATRIZ_FILIAL = 3
IDX_NOME_FANTASIA = 4
IDX_SITUACAO_CADASTRAL = 5
IDX_CNAE_PRINCIPAL = 11
IDX_CNAE_SECUNDARIO = 12
IDX_TIPO_LOGRADOURO = 13
IDX_LOGRADOURO = 14
IDX_NUMERO = 15
IDX_COMPLEMENTO = 16
IDX_BAIRRO = 17
IDX_CEP = 18
IDX_UF = 19
IDX_MUNICIPIO = 20
IDX_CORREIO_ELETRONICO = 27

OUTPUT_HEADERS = [
    "cnpj_basico",
    "cnpj_ordem",
    "cnpj_dv",
    "matriz_filial",
    "nome_fantasia",
    "situacao_cadastral",
    "cnae_principal",
    "cnae_secundario",
    "tipo_logradouro",
    "logradouro",
    "numero",
    "complemento",
    "bairro",
    "cep",
    "uf",
    "municipio_codigo",
    "email",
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


def _get_col(row: list[str], index: int) -> str:
    """Safely return a stripped column value or an empty string when out of bounds."""
    return row[index].strip() if len(row) > index else ""


def _build_output_row(row: list[str], row_uf: str, row_mun: str) -> list[str]:
    """Build a standardized output CSV row including address and email fields."""
    return [
        _get_col(row, IDX_CNPJ_BASICO),
        _get_col(row, IDX_CNPJ_ORDEM),
        _get_col(row, IDX_CNPJ_DV),
        _get_col(row, IDX_MATRIZ_FILIAL),
        _get_col(row, IDX_NOME_FANTASIA),
        _get_col(row, IDX_SITUACAO_CADASTRAL),
        _get_col(row, IDX_CNAE_PRINCIPAL),
        _get_col(row, IDX_CNAE_SECUNDARIO),
        _get_col(row, IDX_TIPO_LOGRADOURO),
        _get_col(row, IDX_LOGRADOURO),
        _get_col(row, IDX_NUMERO),
        _get_col(row, IDX_COMPLEMENTO),
        _get_col(row, IDX_BAIRRO),
        _get_col(row, IDX_CEP),
        row_uf,
        row_mun,
        _get_col(row, IDX_CORREIO_ELETRONICO).lower(),
    ]


def _extract_row_fields(row: list[str], uf: str, municipio_codigo: str) -> list[str] | None:
    """Return formatted output columns if row matches target UF and TOM municipality code."""
    row_uf = _get_col(row, IDX_UF).upper()
    row_mun = _get_col(row, IDX_MUNICIPIO)
    if row_uf != uf or row_mun != municipio_codigo:
        return None
    return _build_output_row(row, row_uf, row_mun)


def _normalize_cnae(raw_cnae: str) -> str:
    """Normalize a CNAE code by trimming whitespace and removing formatting punctuation."""
    return "".join(ch for ch in raw_cnae.strip() if ch.isalnum())


def _matches_cnae(
    cnae_principal: str,
    cnae_secundario: str,
    target_cnae: str,
    include_secondary: bool,
) -> bool:
    """Check whether target CNAE matches primary CNAE (and optionally secondary CNAEs)."""
    if _normalize_cnae(cnae_principal) == target_cnae:
        return True
    if not include_secondary or not cnae_secundario:
        return False
    secondary_codes = {
        _normalize_cnae(code)
        for code in cnae_secundario.split(",")
        if _normalize_cnae(code)
    }
    return target_cnae in secondary_codes


def _extract_row_by_tom_and_cnae(
    row: list[str],
    municipio_codigo: str,
    target_cnae: str,
    include_secondary: bool,
) -> list[str] | None:
    """Return formatted output columns if row matches TOM code and CNAE."""
    row_mun = _get_col(row, IDX_MUNICIPIO)
    if row_mun != municipio_codigo:
        return None

    cnae_principal = _get_col(row, IDX_CNAE_PRINCIPAL)
    cnae_secundario = _get_col(row, IDX_CNAE_SECUNDARIO)
    if not _matches_cnae(cnae_principal, cnae_secundario, target_cnae, include_secondary):
        return None

    row_uf = _get_col(row, IDX_UF).upper()
    return _build_output_row(row, row_uf, row_mun)


def _write_filtered_rows(
    zip_paths: list[Path],
    output_csv: Path,
    matcher: Callable[[list[str]], list[str] | None],
    disable_progress: bool | None = None,
) -> int:
    """Stream rows from ZIP archives, apply matcher predicate, and write matching CSV rows."""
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
                selected = matcher(row)
                if selected is not None:
                    writer.writerow(selected)
                    matched += 1

    return matched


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
    return _write_filtered_rows(
        zip_paths=zip_paths,
        output_csv=output_csv,
        matcher=lambda row: _extract_row_fields(row, normalized_uf, normalized_tom),
        disable_progress=disable_progress,
    )


def filter_by_cnae_and_municipality(
    zip_paths: list[Path],
    cnae: str,
    municipio_codigo: str,
    output_csv: Path,
    include_secondary: bool = True,
    disable_progress: bool | None = None,
) -> int:
    """Filter establishments across ZIP archives by CNAE and TOM municipality code."""
    normalized_cnae = _normalize_cnae(cnae)
    if not normalized_cnae:
        raise ValueError("CNAE code must not be empty.")
    normalized_tom = municipio_codigo.strip()
    if not normalized_tom:
        raise ValueError("TOM municipality code must not be empty.")

    return _write_filtered_rows(
        zip_paths=zip_paths,
        output_csv=output_csv,
        matcher=lambda row: _extract_row_by_tom_and_cnae(
            row=row,
            municipio_codigo=normalized_tom,
            target_cnae=normalized_cnae,
            include_secondary=include_secondary,
        ),
        disable_progress=disable_progress,
    )
