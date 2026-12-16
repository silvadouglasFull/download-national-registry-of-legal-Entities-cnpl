import csv
import zipfile
from pathlib import Path
from typing import Iterator

# Índices padrão do layout ESTABELECIMENTOS (0-based, delimitado por ';')
IDX_CNPJ_BASICO = 0
IDX_CNPJ_ORDEM = 1
IDX_CNPJ_DV = 2
IDX_MATRIZ_FILIAL = 3
IDX_NOME_FANTASIA = 4
IDX_SITUACAO_CADASTRAL = 5
IDX_UF = 19
IDX_MUNICIPIO = 20
IDX_CNAE_PRINCIPAL = 11
IDX_CNAE_SECUNDARIO = 12


def iter_estabele_rows_from_zip(zip_path: Path) -> Iterator[list[str]]:
    """Yield CSV rows from an ESTABELE file inside a ZIP without full extraction."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        member_name = next(
            (n for n in zf.namelist() if "ESTABELE" in n.upper()),
            None,
        )
        if not member_name:
            raise FileNotFoundError(f"No ESTABELE entry found in {zip_path}")

        with zf.open(member_name, "r") as raw_file:
            text_stream = (line.decode("latin-1", errors="replace") for line in raw_file)
            reader = csv.reader(text_stream, delimiter=";", quotechar='"')
            for row in reader:
                if row:
                    yield row


def filter_by_municipality_and_uf(
    zip_paths: list[Path],
    municipio_codigo: str,
    uf: str,
    output_csv: Path,
) -> int:
    """Filter establishments across ZIP files into a compact city/UF CSV."""
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    matched = 0

    with output_csv.open("w", newline="", encoding="utf-8") as out_f:
        writer = csv.writer(out_f, delimiter=";")
        writer.writerow([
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
        ])

        for zip_path in zip_paths:
            if not zip_path.exists():
                continue
            for row in iter_estabele_rows_from_zip(zip_path):
                row_uf = row[IDX_UF].strip() if len(row) > IDX_UF else ""
                row_mun = row[IDX_MUNICIPIO].strip() if len(row) > IDX_MUNICIPIO else ""
                if row_uf == uf and row_mun == municipio_codigo:
                    writer.writerow([
                        row[IDX_CNPJ_BASICO],
                        row[IDX_CNPJ_ORDEM],
                        row[IDX_CNPJ_DV],
                        row[IDX_MATRIZ_FILIAL],
                        row[IDX_NOME_FANTASIA] if len(row) > IDX_NOME_FANTASIA else "",
                        row[IDX_SITUACAO_CADASTRAL] if len(row) > IDX_SITUACAO_CADASTRAL else "",
                        row[IDX_CNAE_PRINCIPAL] if len(row) > IDX_CNAE_PRINCIPAL else "",
                        row[IDX_CNAE_SECUNDARIO] if len(row) > IDX_CNAE_SECUNDARIO else "",
                        row_uf,
                        row_mun,
                    ])
                    matched += 1

    return matched