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
from mirandopolis_sp import filter_by_municipality_and_uf
from receita_urls import build_estabelecimentos_urls

DEFAULT_SHARE_TOKEN = "YggdBLfdninEJX9"
DEFAULT_REMOTE_DIR = "/2026-12"
DEFAULT_OUTPUT_DIR = "/downloads"
DEFAULT_UF = "SP"
DEFAULT_MIRANDOPOLIS_TOM = "6703"


def _parse_args() -> argparse.Namespace:
    """Parse CLI arguments for batch resumable downloads and municipality filtering."""
    parser = argparse.ArgumentParser(
        description="Resumable downloader and municipality filter for Receita Federal CNPJ files."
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
    return parser.parse_args()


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
        if code.isdigit():
            return code.zfill(4)
        print("Código TOM inválido. Informe apenas dígitos numéricos.")


def main() -> None:
    try:
        """Download required Estabelecimentos files and optionally filter by TOM code."""
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
        args = _parse_args()

        client_config = HttpClientConfig()
        session = create_session(client_config)
        targets = build_estabelecimentos_urls(
            share_token=args.share_token,
            remote_dir=args.remote_dir,
            count=max(0, args.count),
        )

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

        if _prompt_yes_no("Deseja procurar os CNPJs de um município específico?"):
            tom_code = _prompt_tom_code()
            output_csv = args.output_dir / f"estabelecimentos_{args.uf.lower()}_{tom_code}.csv"
            total_matches = filter_by_municipality_and_uf(
                zip_paths=downloaded_zips,
                municipio_codigo=tom_code,
                uf=args.uf.upper(),
                output_csv=output_csv,
            )
            logging.info(
                "Filtro concluído: %d registros salvos em %s",
                total_matches,
                output_csv,
            )
    except KeyboardInterrupt:
        print("\nDownload interrompido pelo usuário. O progresso parcial foi mantido.")
        sys.exit(130)

if __name__ == "__main__":
    main()