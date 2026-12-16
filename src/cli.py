"""CLI entry point for resumable Receita Federal downloads and TOM/CNAE filtering."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from config import DownloadRequest, HttpClientConfig
from downloader import download_file_sync
from http_session import create_session
from mirandopolis_sp import (
    filter_by_cnae_and_municipality,
    filter_by_municipality_and_uf,
)
from receita_urls import build_estabelecimentos_urls

DEFAULT_SHARE_TOKEN = "YggdBLfdninEJX9"
DEFAULT_REMOTE_DIR = "/2026-12"
DEFAULT_OUTPUT_DIR = "/downloads"
DEFAULT_UF = "SP"
DEFAULT_MIRANDOPOLIS_TOM = "6703"


def _parse_args() -> argparse.Namespace:
    """Parse CLI arguments for batch resumable downloads and municipality/CNAE filtering."""
    parser = argparse.ArgumentParser(
        description="Resumable downloader and municipality/CNAE filter for Receita Federal CNPJ files."
    )
    parser.add_argument(
        "--share-token",
        default=DEFAULT_SHARE_TOKEN,
        help="Public share token from Receita Federal link",
    )
    parser.add_argument(
        "--remote-dir",
        default=DEFAULT_REMOTE_DIR,
        help="Remote directory inside the share (e.g. /2026-12)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(DEFAULT_OUTPUT_DIR),
        help="Local directory to save downloaded files",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=10,
        help="Number of Estabelecimentos files (0..count-1)",
    )
    parser.add_argument(
        "--attempts",
        type=int,
        default=5,
        help="Max retry attempts per file",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Disable byte-range resume and restart downloads",
    )
    parser.add_argument(
        "--uf",
        default=DEFAULT_UF,
        help="State UF code for filtering (default: SP)",
    )
    parser.add_argument(
        "--skip-download",
        "--filter-only",
        dest="skip_download",
        action="store_true",
        help="Skip downloads and go directly to filtering existing local ZIP files by TOM code",
    )
    parser.add_argument(
        "--tom",
        default=None,
        help="4-digit Receita Federal TOM municipality code (e.g. 6703); prompts if omitted",
    )
    parser.add_argument(
        "--cnae",
        default=None,
        help="CNAE code (e.g. 4711302 or 4711-3/02) to combine with --tom municipality filter",
    )
    parser.add_argument(
        "--no-secondary-cnae",
        action="store_true",
        help="Match only primary CNAE instead of including secondary CNAEs",
    )
    return parser.parse_args()


def _normalize_tom_code(raw_code: str) -> str:
    """Validate and normalize a TOM municipality code to a 4-digit string."""
    cleaned = raw_code.strip()
    if not cleaned.isdigit():
        raise ValueError(f"Invalid TOM municipality code: {raw_code!r}")
    return cleaned.zfill(4)


def _normalize_cnae_code(raw_cnae: str) -> str:
    """Validate and normalize a CNAE code to alphanumeric characters."""
    cleaned = "".join(ch for ch in raw_cnae.strip() if ch.isalnum())
    if not cleaned:
        raise ValueError(f"Invalid CNAE code: {raw_cnae!r}")
    return cleaned


def _prompt_yes_no(question: str) -> bool:
    """Prompt the user for a yes/no confirmation via stdin."""
    while True:
        answer = input(f"{question} [s/n]: ").strip().lower()
        if answer in {"s", "sim", "y", "yes"}:
            return True
        if answer in {"n", "nao", "não", "no"}:
            return False
        print("Resposta inválida. Digite 's' para sim ou 'n' para não.")


def _prompt_tom_code() -> str:
    """Prompt the user for a valid 4-digit Receita Federal TOM municipality code."""
    while True:
        code = input(
            f"Informe o Código do Município TOM (ex.: {DEFAULT_MIRANDOPOLIS_TOM} para Mirandópolis/SP): "
        ).strip()
        try:
            return _normalize_tom_code(code)
        except ValueError:
            print("Código TOM inválido. Informe apenas dígitos numéricos.")


def _collect_local_zips(output_dir: Path, expected_filenames: list[str]) -> list[Path]:
    """Collect existing Estabelecimentos ZIP paths from output_dir for filtering."""
    zip_paths = [
        output_dir / filename
        for filename in expected_filenames
        if (output_dir / filename).is_file()
    ]
    if not zip_paths:
        zip_paths = sorted(output_dir.glob("Estabelecimentos*.zip"))
    return zip_paths


def _run_municipality_filter(
    zip_paths: list[Path],
    output_dir: Path,
    uf: str,
    tom_code: str | None,
    cnae_code: str | None = None,
    include_secondary_cnae: bool = True,
) -> None:
    """Filter establishment ZIP archives by TOM code (and optional CNAE) into CSV."""
    if not zip_paths:
        raise FileNotFoundError(
            f"Nenhum arquivo ZIP de Estabelecimentos encontrado em {output_dir} para filtrar."
        )

    resolved_tom = _normalize_tom_code(tom_code) if tom_code is not None else _prompt_tom_code()
    normalized_uf = uf.upper()

    if cnae_code is not None:
        resolved_cnae = _normalize_cnae_code(cnae_code)
        output_csv = (
            output_dir
            / f"estabelecimentos_{normalized_uf.lower()}_{resolved_tom}_{resolved_cnae}.csv"
        )
        total_matches = filter_by_cnae_and_municipality(
            zip_paths=zip_paths,
            cnae=resolved_cnae,
            municipio_codigo=resolved_tom,
            output_csv=output_csv,
            include_secondary=include_secondary_cnae,
        )
    else:
        output_csv = output_dir / f"estabelecimentos_{normalized_uf.lower()}_{resolved_tom}.csv"
        total_matches = filter_by_municipality_and_uf(
            zip_paths=zip_paths,
            municipio_codigo=resolved_tom,
            uf=normalized_uf,
            output_csv=output_csv,
        )

    logging.info(
        "Filtro concluído: %d registros salvos em %s",
        total_matches,
        output_csv,
    )


def main() -> None:
    """Download required Estabelecimentos files and optionally filter by TOM/CNAE."""
    try:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
        args = _parse_args()
        targets = build_estabelecimentos_urls(
            share_token=args.share_token,
            remote_dir=args.remote_dir,
            count=max(0, args.count),
        )
        expected_filenames = [filename for filename, _ in targets]
        include_secondary_cnae = not args.no_secondary_cnae

        if args.skip_download:
            local_zips = _collect_local_zips(
                output_dir=args.output_dir,
                expected_filenames=expected_filenames,
            )
            if args.tom is None and not sys.stdin.isatty():
                raise ValueError(
                    "Informe --tom quando executar com --skip-download em entrada não interativa."
                )
            _run_municipality_filter(
                zip_paths=local_zips,
                output_dir=args.output_dir,
                uf=args.uf,
                tom_code=args.tom,
                cnae_code=args.cnae,
                include_secondary_cnae=include_secondary_cnae,
            )
            return

        client_config = HttpClientConfig()
        session = create_session(client_config)

        downloaded_zips: list[Path] = []
        for filename, url in targets:
            destination = args.output_dir / filename
            request = DownloadRequest(
                url=url,
                destination=str(destination),
                attempts=args.attempts,
                resume_enabled=not args.no_resume,
            )
            completed_path = download_file_sync(
                session=session,
                request=request,
                client_config=client_config,
            )
            downloaded_zips.append(completed_path)

        if not sys.stdin.isatty():
            logging.info("Entrada não interativa detectada; encerrando após os downloads.")
            return

        if args.tom is not None or args.cnae is not None or _prompt_yes_no(
            "Deseja procurar os CNPJs de um município específico?"
        ):
            _run_municipality_filter(
                zip_paths=downloaded_zips,
                output_dir=args.output_dir,
                uf=args.uf,
                tom_code=args.tom,
                cnae_code=args.cnae,
                include_secondary_cnae=include_secondary_cnae,
            )
    except KeyboardInterrupt:
        print("\nDownload interrompido pelo usuário. O progresso parcial foi mantido.")
        sys.exit(130)


if __name__ == "__main__":
    main()
