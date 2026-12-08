"""Small fail-closed helpers for research outputs."""

from __future__ import annotations

from pathlib import Path


def ensure_empty_output_directory(path: Path) -> Path:
    """Create an output directory only when it does not contain prior data."""
    if path.is_symlink():
        raise ValueError(f"refusing to use a symlink as output directory: {path}")
    if path.exists():
        if not path.is_dir():
            raise FileExistsError(f"output path exists and is not a directory: {path}")
        if any(path.iterdir()):
            raise FileExistsError(f"output directory is not empty; refusing to overwrite: {path}")
    path.mkdir(parents=True, exist_ok=True)
    return path
