from contextlib import contextmanager
from typing import Iterator

from tqdm import tqdm


@contextmanager
def download_progress_bar(
    description: str,
    total_bytes: int | None = None,
    initial_bytes: int = 0,
    disable: bool = False,
) -> Iterator[tqdm]:
    """Create and manage a byte-level tqdm progress bar for file downloads."""
    effective_total = total_bytes if total_bytes and total_bytes > 0 else None
    effective_initial = max(0, initial_bytes)

    bar = tqdm(
        total=effective_total,
        initial=effective_initial,
        unit="B",
        unit_scale=True,
        unit_divisor=1024,
        desc=description,
        disable=disable,
        dynamic_ncols=True,
    )
    try:
        yield bar
    finally:
        bar.close()