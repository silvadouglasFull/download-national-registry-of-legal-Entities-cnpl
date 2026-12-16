"""Unit tests for src/mirandopolis_sp.py covering ZIP streaming, progress, and TOM/UF filtering."""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import pytest

from mirandopolis_sp import (
    _ProgressBinaryReader,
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
    third_read = reader.readinto(buf)
    eof_read = reader.readinto(buf)

    assert first_read == 6
    assert second_read == 6
    assert third_read == 4
    assert eof_read == 0
    assert sum(progress.updates) == len(payload)
    assert progress.updates == [6, 6, 4]


def test_iter_estabele_rows_from_zip_reads_matching_member(tmp_path: Path) -> None:
    """Stream rows from the ESTABELE entry inside a ZIP archive with progress disabled."""
    zip_path = tmp_path / "Estabelecimentos0.zip"
    expected_row = _build_estabele_row(cnpj_basico="11223344", nome_fantasia="COMERCIO CENTRAL")
    _write_zip_with_member(zip_path, "K3241.K03200Y0.D61212.ESTABELE", [expected_row])

    rows = list(iter_estabele_rows_from_zip(zip_path, disable_progress=True))

    assert len(rows) == 1
    assert rows[0][0] == "11223344"
    assert rows[0][4] == "COMERCIO CENTRAL"
    assert rows[0][19] == "SP"
    assert rows[0][20] == "6703"


def test_iter_estabele_rows_from_zip_raises_when_member_missing(tmp_path: Path) -> None:
    """Raise FileNotFoundError when no ESTABELE member exists inside the ZIP."""
    zip_path = tmp_path / "Estabelecimentos0.zip"
    _write_zip_with_member(zip_path, "OUTRO_ARQUIVO.CSV", [_build_estabele_row()])

    with pytest.raises(FileNotFoundError, match="ESTABELE"):
        list(iter_estabele_rows_from_zip(zip_path, disable_progress=True))


def test_filter_by_municipality_and_uf_writes_matching_rows_across_zips(tmp_path: Path) -> None:
    """Filter matching UF and TOM code across multiple ZIPs and write expected CSV."""
    zip_one = tmp_path / "Estabelecimentos1.zip"
    zip_two = tmp_path / "Estabelecimentos2.zip"
    output_csv = tmp_path / "estabelecimentos_sp_6703.csv"

    _write_zip_with_member(
        zip_one,
        "ESTABELE01.CSV",
        [
            _build_estabele_row(
                cnpj_basico="10000001",
                nome_fantasia="MERCADO MIRANDOPOLIS",
                uf="SP",
                municipio="6703",
            ),
            _build_estabele_row(
                cnpj_basico="10000002",
                nome_fantasia="OUTRA CIDADE SP",
                uf="SP",
                municipio="7107",
            ),
            _build_estabele_row(
                cnpj_basico="10000003",
                nome_fantasia="MESMO CODIGO OUTRA UF",
                uf="MG",
                municipio="6703",
            ),
        ],
    )
    _write_zip_with_member(
        zip_two,
        "ESTABELE02.CSV",
        [
            _build_estabele_row(
                cnpj_basico="20000001",
                nome_fantasia="OFICINA CENTRO",
                uf="SP",
                municipio="6703",
            ),
        ],
    )

    matched = filter_by_municipality_and_uf(
        zip_paths=[zip_one, zip_two],
        municipio_codigo="6703",
        uf="SP",
        output_csv=output_csv,
        disable_progress=True,
    )

    assert matched == 2
    assert output_csv.is_file()

    with output_csv.open("r", newline="", encoding="utf-8") as csv_file:
        parsed_rows = list(csv.reader(csv_file, delimiter=";"))

    assert parsed_rows[0] == [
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
    assert [row[0] for row in parsed_rows[1:]] == ["10000001", "20000001"]
    assert parsed_rows[1][4] == "MERCADO MIRANDOPOLIS"
    assert parsed_rows[2][4] == "OFICINA CENTRO"


def test_filter_by_municipality_and_uf_skips_missing_zip_and_handles_short_rows(
    tmp_path: Path,
) -> None:
    """Ignore missing ZIP files and skip malformed rows shorter than required columns."""
    missing_zip = tmp_path / "Estabelecimentos9.zip"
    valid_zip = tmp_path / "Estabelecimentos1.zip"
    output_csv = tmp_path / "out" / "estabelecimentos_sp_6703.csv"

    _write_zip_with_member(
        valid_zip,
        "ESTABELE.CSV",
        [
            ["00000000", "0001", "00"],
            _build_estabele_row(cnpj_basico="55555555", uf="SP", municipio="6703"),
        ],
    )

    matched = filter_by_municipality_and_uf(
        zip_paths=[missing_zip, valid_zip],
        municipio_codigo="6703",
        uf="SP",
        output_csv=output_csv,
        disable_progress=True,
    )

    assert matched == 1
    with output_csv.open("r", newline="", encoding="utf-8") as csv_file:
        parsed_rows = list(csv.reader(csv_file, delimiter=";"))

    assert len(parsed_rows) == 2
    assert parsed_rows[1][0] == "55555555"


def test_filter_by_municipality_and_uf_handles_latin1_accents_without_crashing(
    tmp_path: Path,
) -> None:
    """Decode Latin-1 characters in ESTABELE rows and serialize output cleanly as UTF-8."""
    zip_path = tmp_path / "Estabelecimentos1.zip"
    output_csv = tmp_path / "estabelecimentos_sp_6703.csv"

    _write_zip_with_member(
        zip_path,
        "ESTABELE.CSV",
        [
            _build_estabele_row(
                cnpj_basico="99887766",
                nome_fantasia="CAFÉ MIRANDÓPOLIS & CIA",
                uf="SP",
                municipio="6703",
            )
        ],
        encoding="latin-1",
    )

    matched = filter_by_municipality_and_uf(
        zip_paths=[zip_path],
        municipio_codigo="6703",
        uf="SP",
        output_csv=output_csv,
        disable_progress=True,
    )

    assert matched == 1
    content = output_csv.read_text(encoding="utf-8")
    assert "99887766" in content
    assert "CAFÉ MIRANDÓPOLIS & CIA" in content
