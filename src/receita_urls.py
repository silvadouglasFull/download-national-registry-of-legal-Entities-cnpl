from urllib.parse import quote


def build_share_file_url(
    share_token: str,
    remote_dir: str,
    filename: str,
    base_url: str = "https://arquivos.receitafederal.gov.br",
) -> str:
    """Build a direct WebDAV public share URL for a file."""
    clean_dir = remote_dir.strip("/")
    clean_file = filename.lstrip("/")
    encoded_path = "/".join(
        quote(part, safe="") for part in (*clean_dir.split("/"), clean_file) if part
    )
    return f"{base_url.rstrip('/')}/public.php/dav/files/{share_token}/{encoded_path}"


def build_estabelecimentos_urls(
    share_token: str,
    remote_dir: str,
    count: int = 10,
    base_url: str = "https://arquivos.receitafederal.gov.br",
) -> list[tuple[str, str]]:
    """Build (filename, direct_download_url) pairs for Estabelecimentos0..N.zip."""
    return [
        (
            f"Estabelecimentos{i}.zip",
            build_share_file_url(
                share_token=share_token,
                remote_dir=remote_dir,
                filename=f"Estabelecimentos{i}.zip",
                base_url=base_url,
            ),
        )
        for i in range(count)
    ]