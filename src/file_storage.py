"""Staging file lifecycle, resume offset resolution, and size validation."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DEFAULT_MIN_ESTABLISHMENT_BYTES = 1024 * 1024  # 1 MiB minimum reasonable size


class IncompleteDownloadError(IOError):
    """Raised when downloaded byte count is smaller than expected size."""


def has_estabelecimentos_downloads(
    downloads_dir: Path = Path("/downloads"),
    min_size_bytes: int = DEFAULT_MIN_ESTABLISHMENT_BYTES,
    require_all: bool = False,
) -> bool:
    """Return True if establishment archive files exist with at least a reasonable size.

    Does not inspect archive integrity; only checks that matching files exist,
    are regular files, and meet ``min_size_bytes``.
    """
    if min_size_bytes <= 0 or not downloads_dir.is_dir():
        return False

    matching_files = [
        entry
        for entry in downloads_dir.iterdir()
        if entry.is_file() and entry.name.lower().startswith("estabelecimento")
    ]
    if not matching_files:
        return False

    checks = (file_path.stat().st_size >= min_size_bytes for file_path in matching_files)
    return all(checks) if require_all else any(checks)


def get_resume_offset(destination: Path, part_path: Path) -> tuple[Path, int]:
    """Determine target staging file and byte offset for resuming a download."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if part_path.exists():
        return part_path, part_path.stat().st_size
    if destination.exists():
        return destination, destination.stat().st_size
    return part_path, 0


@contextmanager
def staged_file_writer(destination: Path, resume: bool = True) -> Iterator[tuple[Path, int]]:
    """Provide a staging file path and byte offset, promoting on completion."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging_path = destination.with_name(f"{destination.name}.part")
    offset = 0

    if resume:
        if staging_path.exists():
            offset = staging_path.stat().st_size
        elif destination.exists():
            destination.replace(staging_path)
            offset = staging_path.stat().st_size
    elif staging_path.exists():
        staging_path.unlink(missing_ok=True)

    yield staging_path, offset

    if staging_path.exists():
        staging_path.replace(destination)
    elif not destination.exists():
        raise IncompleteDownloadError(f"Missing output file: {destination}")


def validate_file_size(file_path: Path, expected_total_size: int) -> None:
    """Verify final downloaded file size against expected total byte count."""
    if not file_path.exists():
        raise IncompleteDownloadError(f"Missing output file: {file_path}")
    if expected_total_size <= 0:
        return
    actual_size = file_path.stat().st_size
    if actual_size < expected_total_size:
        raise IncompleteDownloadError(
            f"Incomplete download: {actual_size}/{expected_total_size} bytes"
        )
