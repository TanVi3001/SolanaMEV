#!/usr/bin/env python3
"""Preflight & Dune CSV comparator across all 10 Tier-A epochs (1019..1064).

Computes exact scaled swap totals per epoch from `nb2_v6` `m3-batch-summary.json`
and compares against Dune Analytics CSV output when supplied via `--dune-csv`
(or executes `dune_tier_a_10epochs.sql` via `DUNE_API_KEY` if `--execute-api` is set).
Never fabricates Dune discrepancy numbers without an actual Dune export.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SLOTS_PER_EPOCH = 432_000
TIER_A_EPOCHS = (1019, 1020, 1023, 1024, 1036, 1037, 1052, 1053, 1063, 1064)


def aggregate_nb2_tier_a_swaps(nb2_summary: Path) -> dict[int, dict[str, Any]]:
    data = json.loads(nb2_summary.read_text(encoding="utf-8"))
    by_ep: dict[int, dict[str, Any]] = defaultdict(
        lambda: {"clusters": 0, "slots_scanned": 0, "swaps_decoded": 0, "swaps_delta": 0, "swaps_total": 0}
    )
    for row in data.get("per_range", []):
        m = re.search(r"epoch=(\d+)", row.get("range_dir", ""))
        if not m:
            continue
        ep = int(m.group(1))
        es = row["extractor_stats"]
        by_ep[ep]["clusters"] += 1
        by_ep[ep]["slots_scanned"] += int(row["m3_01"]["slots_scanned"])
        by_ep[ep]["swaps_decoded"] += int(es["swaps_from_decoded"])
        by_ep[ep]["swaps_delta"] += int(es["swaps_from_token_delta"])
        by_ep[ep]["swaps_total"] += int(es["swaps_from_decoded"]) + int(es["swaps_from_token_delta"])

    out: dict[int, dict[str, Any]] = {}
    for ep in TIER_A_EPOCHS:
        rec = by_ep.get(ep)
        if not rec or rec["slots_scanned"] <= 0:
            continue
        frac = rec["slots_scanned"] / float(SLOTS_PER_EPOCH)
        out[ep] = {
            **rec,
            "sampling_fraction": round(frac, 6),
            "scaled_full_epoch_swaps": round(rec["swaps_total"] / frac),
        }
    return out


def compare_with_dune_csv(local_by_ep: dict[int, dict[str, Any]], dune_csv: Path) -> dict[str, Any]:
    dune_by_ep: dict[int, int] = defaultdict(int)
    with dune_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            ep = int(r["epoch"])
            cnt = int(float(r.get("dune_swap_rows") or r.get("swaps") or 0))
            dune_by_ep[ep] += cnt

    rows: list[dict[str, Any]] = []
    rel_diffs: list[float] = []
    for ep in sorted(local_by_ep):
        d_cnt = dune_by_ep.get(ep)
        scaled = local_by_ep[ep]["scaled_full_epoch_swaps"]
        diff_pct = abs(scaled - d_cnt) / float(d_cnt) * 100.0 if (d_cnt and d_cnt > 0) else None
        if diff_pct is not None:
            rel_diffs.append(diff_pct)
        rows.append({
            "epoch": ep,
            "local_sampled_swaps": local_by_ep[ep]["swaps_total"],
            "sampling_fraction": local_by_ep[ep]["sampling_fraction"],
            "local_scaled_epoch_swaps": scaled,
            "dune_epoch_swaps": d_cnt,
            "abs_rel_diff_pct": round(diff_pct, 4) if diff_pct is not None else None,
        })
    return {
        "e0_dune_mean_rel_diff_pct": round(statistics.mean(rel_diffs), 2) if rel_diffs else None,
        "epochs_compared": len(rel_diffs),
        "per_epoch": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--nb2-summary", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--dune-csv", type=Path, default=None)
    ap.add_argument("--execute-api", action="store_true")
    args = ap.parse_args()

    local_by_ep = aggregate_nb2_tier_a_swaps(args.nb2_summary)
    dune_csv = args.dune_csv
    if args.execute_api and dune_csv is None:
        if not os.environ.get("DUNE_API_KEY"):
            raise SystemExit("ERROR: --execute-api requires DUNE_API_KEY in environment.")
        sql_path = Path(__file__).with_name("dune_tier_a_10epochs.sql")
        runner = Path(__file__).with_name("run_dune_query.py")
        subprocess.run(
            [sys.executable, str(runner), "--sql", str(sql_path), "--output-dir", str(args.out_json.parent)],
            check=True,
        )
        dune_csv = args.out_json.parent / "dune_trades.csv"

    report: dict[str, Any] = {
        "schema_version": "solanamev.step1.tier_a_dune.v1",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "dune_key_present": bool(os.environ.get("DUNE_API_KEY")),
        "tier_a_epochs_covered": sorted(local_by_ep),
        "local_scaled_swaps_by_epoch": local_by_ep,
    }
    if dune_csv and dune_csv.is_file():
        report["status"] = "measured_against_dune_csv"
        report["comparison"] = compare_with_dune_csv(local_by_ep, dune_csv)
    else:
        report["status"] = "pending_dune_api_key_or_ui_csv"
        report["sql_ready_path"] = str(Path(__file__).with_name("dune_tier_a_10epochs.sql"))
        report["comparison"] = None

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    args.out_json.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    args.out_json.with_name(args.out_json.name + ".sha256").write_text(f"{sha}  {args.out_json.name}\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "epochs": len(local_by_ep), "out": str(args.out_json)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
