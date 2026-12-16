"""Unit tests for src/mirandopolis_sp.py covering ZIP streaming, progress, and TOM/UF/CNAE filtering."""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import pytest

from mirandopolis_sp import (
    _ProgressBinaryReader,
    filter_by_cnae_and_municipality,
    filter_by_municipality_and_uf,
    iter_estabele_rows_from_zip,
)


class _DummyProgressBar:
    """Minimal progress bar double recording byte increments."""

    def __init__(self) -> None:
        self.updates: list[int] = []

    def update(self, n: int) -> None:
        """Record byte count advance."""
        self.updates.append(n)


def _build_estabele_row(
    *,
    cnpj_basico: str = "12345678",
    cnpj_ordem: str = "0001",
    cnpj_dv: str = "99",
    matriz_filial: str = "1",
    nome_fantasia: str = "LOJA MODELO",
    situacao_cadastral: str = "02",
    cnae_principal: str = "4711302",
    cnae_secundario: str = "4721102,4729699",
    uf: str = "SP",
    municipio: str = "6703",
    total_columns: int = 25,
) -> list[str]:
    """Build a semicolon-delimited ESTABELE row matching Receita Federal column offsets."""
    row = [""] * total_columns
    row[0] = cnpj_basico
    row[1] = cnpj_ordem
    row[2] = cnpj_dv
    row[3] = matriz_filial
    row[4] = nome_fantasia
    row[5] = situacao_cadastral
    row[11] = cnae_principal
    row[12] = cnae_secundario
    row[19] = uf
    row[20] = municipio
    return row


def _write_zip_with_member(
    zip_path: Path,
    member_name: str,
    rows: list[list[str]],
    encoding: str = "latin-1",
) -> None:
    """Create a ZIP archive containing a single delimited CSV member."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";", quotechar='"', lineterminator="\n")
    for row in rows:
        writer.writerow(row)

    encoded_payload = buffer.getvalue().encode(encoding, errors="replace")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(member_name, encoded_payload)


def test_progress_binary_reader_reads_bytes_and_updates_progress() -> None:
    """Advance progress bar with exact byte counts read from underlying stream."""
    payload = b"0123456789abcdef"
    progress = _DummyProgressBar()
    reader = _ProgressBinaryReader(io.BytesIO(payload), progress)

    assert reader.readable() is True

    buf = bytearray(6)
    first_read = reader.readinto(buf)
    second_read = reader.readinto(buf)
    third_read = reader
