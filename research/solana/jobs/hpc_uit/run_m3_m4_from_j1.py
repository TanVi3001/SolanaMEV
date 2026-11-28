#!/usr/bin/env python3
"""End-to-end HPC orchestrator: J1 Parquet ranges -> M3-01/02/06 -> M4 summary.

Scans completed J1 range directories under `<data-root>/derived/j1_ranges/`,
runs DEX-agnostic swap extraction, M3-01 (IMC 2025) & M3-02 (Heimbach W=1,2,4),
M3-06 concentration stats, and writes deterministic JSON + SHA-256 outputs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

SOLANA_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOLANA_ROOT / "detection"))
sys.path.insert(0, str(SOLANA_ROOT / "causal"))

from m3_01_in_bundle import M301Config, detect_in_bundle_sandwiches
from m3_02_cross_slot import M302Config, detect_cross_slot_and_evasive
from m3_06_concentration import compute_outside_bundle_and_concentration
from swap_extractor import extract_swaps_from_range_dir

RUNNER_VERSION = "m2-m3-m4-hpc-runner-v1.0.0"


def discover_j1_range_dirs(derived_root: Path) -> list[Path]:
    """Find finalized J1 range directories (excluding .staging/*.tmp)."""
    found: list[Path] = []
    for tx_file in sorted(derived_root.rglob("transactions.parquet")):
        rdir = tx_file.parent
        if ".staging" in rdir.parts or rdir.name.endswith(".tmp"):
            continue
        if tx_file.stat().st_size < 1024:
            continue
        found.append(rdir)
    return found


def run_pipeline(derived_root: Path, out_dir: Path, max_ranges: int | None = None) -> dict[str, Any]:
    range_dirs = discover_j1_range_dirs(derived_root)
    if max_ranges is not None:
        range_dirs = range_dirs[:max_ranges]

    per_range: list[dict[str, Any]] = []
    all_w4_records: list[dict[str, Any]] = []

    for rdir in range_dirs:
        events, ext_stats = extract_swaps_from_range_dir(rdir)
        m301_cases, m301_sum = detect_in_bundle_sandwiches(events, M301Config())
        m302_by_w, m302_sum = detect_cross_slot_and_evasive(events, M302Config(windows=(1, 2, 4)))

        for c in m302_by_w[4]:
            all_w4_records.append(c.to_dict())

        per_range.append({
            "range_dir": rdir.relative_to(derived_root).as_posix(),
            "extractor_stats": ext_stats,
            "m3_01": m301_sum,
            "m3_02": m302_sum["by_window"],
        })

    m306 = compute_outside_bundle_and_concentration(all_w4_records)
    report = {
        "schema_version": "solanamev.m3_m4.hpc_batch_summary.v1",
        "runner_version": RUNNER_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "ranges_processed": len(per_range),
        "total_w4_candidates": len(all_w4_records),
        "m3_06_concentration": m306,
        "per_range": per_range,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "m3-batch-summary.json"
    raw = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    out_file.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    out_file.with_name(out_file.name + ".sha256").write_text(f"{sha}  {out_file.name}\n", encoding="utf-8")
    return {"output": str(out_file), "sha256": sha, "ranges_processed": len(per_range), "total_w4_candidates": len(all_w4_records)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--derived-root", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--max-ranges", type=int, default=None)
    args = parser.parse_args()
    summary = run_pipeline(args.derived_root, args.out_dir, args.max_ranges)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
