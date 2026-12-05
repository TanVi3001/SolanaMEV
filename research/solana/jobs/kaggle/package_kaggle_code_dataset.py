#!/usr/bin/env python3
"""Package clean SolanaMEV source code & configs into a Private Kaggle Dataset.

Strictly excludes raw/derived ledger data, caches, SIF images, credentials/tokens,
logs, and build binaries so only reproducible code and pinned configs are uploaded.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

SOLANA_ROOT = Path(__file__).resolve().parents[2]

INCLUDE_DIRS = (
    "pipeline",
    "programs",
    "detection",
    "causal",
    "fingerprint",
    "replay",
    "jobs",
    "environment",
)

VALIDATION_INCLUDE_FILES = (
    "validate_m7_paper_artifacts.py",
    "tier-a-window-approval-20261127.json",
    "tier-a-window-approval-20261127.md",
    "protocol-timeline-20261113.json",
    "protocol-timeline-20261113.md",
    "s02-sandwatch-gastrace-verification-20261127.md",
    "s04-zheng-ase2026-datacard-20261127.md",
)

EXCLUDE_DIR_NAMES = frozenset({
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".git",
    ".venv",
    "build",
    "data",
    "raw",
    "derived",
    "tmp",
    "logs",
    "checkpoints",
    ".cache",
})

EXCLUDE_FILE_SUFFIXES = (
    ".sif",
    ".parquet",
    ".tar.gz",
    ".json.gz",
    ".jsonl",
    ".log",
    ".pyc",
)

SECRET_NAME_TOKENS = ("credential", "token", "secret", "kaggle.json", ".env")


def should_skip(rel_path: Path) -> bool:
    for part in rel_path.parts:
        if part in EXCLUDE_DIR_NAMES:
            return True
    name_lower = rel_path.name.lower()
    if any(tok in name_lower for tok in SECRET_NAME_TOKENS):
        return True
    if name_lower.endswith(EXCLUDE_FILE_SUFFIXES):
        return True
    if name_lower == "faithful-cli":
        return True
    return False


def stage_clean_code(dst_root: Path, dataset_id: str, title: str) -> dict[str, object]:
    solana_dst = dst_root / "solana"
    solana_dst.mkdir(parents=True, exist_ok=True)
    copied_files: list[str] = []

    for subdir in INCLUDE_DIRS:
        src_dir = SOLANA_ROOT / subdir
        if not src_dir.is_dir():
            continue
        for root_str, dirnames, filenames in os.walk(src_dir, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIR_NAMES)
            root_path = Path(root_str)
            for fname in sorted(filenames):
                src_file = root_path / fname
                rel = src_file.relative_to(SOLANA_ROOT)
                if should_skip(rel):
                    continue
                target = solana_dst / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, target)
                copied_files.append(rel.as_posix())

    val_src = SOLANA_ROOT / "validation"
    for fname in VALIDATION_INCLUDE_FILES:
        src_file = val_src / fname
        if src_file.is_file():
            rel = src_file.relative_to(SOLANA_ROOT)
            target = solana_dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, target)
            copied_files.append(rel.as_posix())

    meta = {
        "title": title,
        "id": dataset_id,
        "licenses": [{"name": "other"}],
        "isPrivate": True,
    }
    (dst_root / "dataset-metadata.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8"
    )
    total_bytes = sum((solana_dst / p).stat().st_size for p in copied_files)
    return {
        "dataset_id": dataset_id,
        "file_count": len(copied_files),
        "total_bytes": total_bytes,
        "staging_dir": str(dst_root),
    }


def push_to_kaggle(staging_dir: Path, dataset_id: str, message: str) -> None:
    check = subprocess.run(
        ["kaggle", "datasets", "status", dataset_id],
        capture_output=True,
        text=True,
    )
    if check.returncode == 0:
        cmd = [
            "kaggle", "datasets", "version",
            "-p", str(staging_dir),
            "-m", message,
            "-r", "zip",
        ]
    else:
        cmd = [
            "kaggle", "datasets", "create",
            "-p", str(staging_dir),
            "-r", "zip",
        ]
    res = subprocess.run(cmd, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"kaggle dataset push failed with exit {res.returncode}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-id", default="tvi3001/solanamev-code")
    parser.add_argument("--title", default="SolanaMEV Code and Configs")
    parser.add_argument("--message", default="Sync SolanaMEV clean code & configs")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="solmev_kaggle_pkg_") as tmp:
        staging = Path(tmp)
        summary = stage_clean_code(staging, args.dataset_id, args.title)
        print(json.dumps(summary, indent=2))
        if not args.dry_run:
            push_to_kaggle(staging, args.dataset_id, args.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
