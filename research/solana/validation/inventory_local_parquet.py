"""Read-only size inventory of SolanaMEV local Parquet artifacts.

This inventories file metadata only. It does not open Parquet contents, alter
data, infer study completeness, or include remote Kaggle/HPC datasets.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _dimension(relative_path: str, pattern: str) -> str | None:
    match = re.search(pattern, relative_path.replace("\\", "/"))
    return match.group(1) if match else None


def _walk_parquet(root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    errors: list[str] = []

    def onerror(error: OSError) -> None:
        errors.append(f"{type(error).__name__}: {error.filename or error}")

    for current, _dirs, files in os.walk(root, onerror=onerror, followlinks=False):
        current_path = Path(current)
        for name in files:
            if Path(name).suffix.lower() != ".parquet":
                continue
            path = current_path / name
            try:
                size = path.stat().st_size
            except OSError as error:
                errors.append(f"{type(error).__name__}: {path}")
                continue
            relative = path.relative_to(root).as_posix()
            rows.append(
                {
                    "path": relative,
                    "bytes": size,
                    "epoch": _dimension(relative, r"(?:^|/)epoch=([^/]+)"),
                    "slot_range": _dimension(relative, r"(?:^|/)slot_range=([^/]+)"),
                    "run": _dimension(relative, r"(?:^|/)run=([^/]+)"),
                }
            )
    rows.sort(key=lambda row: row["path"])
    return rows, errors


def inventory(data_root: Path) -> dict[str, Any]:
    targets = {
        "derived": data_root / "derived",
        "real_kaggle_nb2_v6": data_root / "real_kaggle_nb2_v6",
        "real_hpc_tierb_bam": data_root / "real_hpc_tierb_bam",
    }
    records: list[dict[str, Any]] = []
    missing: list[str] = []
    errors: dict[str, list[str]] = {}
    for label, root in targets.items():
        if not root.is_dir():
            missing.append(label)
            continue
        rows, walk_errors = _walk_parquet(root)
        records.extend({"source": label, **row} for row in rows)
        if walk_errors:
            errors[label] = walk_errors

    by_source: dict[str, dict[str, int]] = {}
    by_epoch: dict[str, dict[str, int]] = {}
    by_run: dict[str, dict[str, int]] = {}
    runs_by_range: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in records:
        source = row["source"]
        epoch = row["epoch"] or "unknown"
        run = row["run"] or "no_run_partition"
        source_stat = by_source.setdefault(source, {"files": 0, "bytes": 0})
        epoch_stat = by_epoch.setdefault(epoch, {"files": 0, "bytes": 0})
        run_key = f"{source}/{epoch}/{row['slot_range'] or 'no_slot_range'}/{run}"
        run_stat = by_run.setdefault(run_key, {"files": 0, "bytes": 0})
        for stat in (source_stat, epoch_stat, run_stat):
            stat["files"] += 1
            stat["bytes"] += row["bytes"]
        if row["slot_range"] and row["run"]:
            runs_by_range[(epoch, row["slot_range"])].add(row["run"])

    repeated_ranges = [
        {"epoch": epoch, "slot_range": slot_range, "run_count": len(runs)}
        for (epoch, slot_range), runs in sorted(runs_by_range.items())
        if len(runs) > 1
    ]
    total_bytes = sum(row["bytes"] for row in records)
    return {
        "schema_version": "solanamev.local_parquet_inventory.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "READ_ONLY_FILE_METADATA_ONLY",
        "data_root": data_root.as_posix(),
        "included_roots": {name: path.relative_to(data_root).as_posix() for name, path in targets.items()},
        "missing_roots": missing,
        "parquet_files": len(records),
        "parquet_bytes": total_bytes,
        "parquet_gib": round(total_bytes / (1024**3), 6),
        "by_source": by_source,
        "by_epoch": by_epoch,
        "by_run": by_run,
        "repeated_slot_range_partitions": repeated_ranges,
        "walk_errors": errors,
        "study_total_claimed": False,
        "interpretation": (
            "Inventory is limited to currently local artifacts. Multiple run partitions exist for the same slot range, "
            "and the remote Kaggle/HPC M3 summaries have no local Parquet under their own directories. "
            "Therefore this byte total is not the aggregate Step-1/2 study dataset size and is not eligible for e0_gb."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    data_root = args.data_root.resolve()
    output = args.output or (
        Path(__file__).resolve().parent
        / "evidence/step1-step2-review-20261207/local-parquet-inventory-20261207.json"
    )
    report = inventory(data_root)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    output.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    output.with_name(output.name + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "PARTIAL_LOCAL_INVENTORY" if report["parquet_files"] else "NO_LOCAL_PARQUET",
                "parquet_files": report["parquet_files"],
                "parquet_bytes": report["parquet_bytes"],
                "parquet_gib": report["parquet_gib"],
                "repeated_slot_range_partitions": len(report["repeated_slot_range_partitions"]),
                "walk_error_count": sum(len(items) for items in report["walk_errors"].values()),
                "output": output.as_posix(),
                "sha256": digest,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
