#!/usr/bin/env python3
"""Compute hourly priority-fee share (`tip_share_pct`) across the 546 Tier-B clusters
and estimate the SIMD-0525 wall-clock dose-response (`e2_tip50_est`, `e2_tip50_ci`).

Provenance note: Because `instructions.parquet` is empty and raw blocks were purged
after Parquet extraction, off-ledger Jito tip transfers are not present. This script
measures the on-ledger priority-fee share of total transaction fees:
    tip_share_pct = 100 * sum(max(0, fee_lamports - 5000)) / sum(fee_lamports)
per `(validator_id, hour_bucket)` across all 546 finalized Tier-B clusters, joins it
to `hourly_panel_546.jsonl`, and calls `estimate_wall_clock_dose_response` with the
exact Step 4 protocol (`n_boot=999, seed=20261207`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

SOLANA_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOLANA_ROOT / "causal"))

from m4_02_to_06_estimators import estimate_wall_clock_dose_response  # noqa: E402

BASE_FEE_LAMPORTS = 5000
RUNNER_VERSION = "step4-tip50-priority-fee-share-v1.0.0"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--j1-root", type=Path, required=True)
    ap.add_argument("--leader-cache", type=Path, required=True)
    ap.add_argument("--hourly-panel", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--run-id", type=str, default="step4-tip50-hpc")
    ap.add_argument("--commit", type=str, default="b556844")
    args = ap.parse_args()

    t0 = time.monotonic()
    leader_cache_raw = json.loads(args.leader_cache.read_text(encoding="utf-8"))
    turn_leader: dict[int, str] = {int(k): str(v) for k, v in leader_cache_raw.items()}

    # Aggregate priority fee and total fee per (validator_id, hour_unix)
    agg_prio: dict[tuple[str, int], int] = defaultdict(int)
    agg_total: dict[tuple[str, int], int] = defaultdict(int)
    agg_txs: dict[tuple[str, int], int] = defaultdict(int)

    tx_files = sorted(args.j1_root.rglob("transactions.parquet"))
    print(f"[TIP50] Scanning {len(tx_files)} transactions.parquet files...", flush=True)
    total_txs = 0
    for idx, tx_p in enumerate(tx_files, 1):
        tbl = pq.read_table(tx_p, columns=["slot", "block_time_unix", "fee_lamports"])
        slots = tbl["slot"].to_pylist()
        btimes = tbl["block_time_unix"].to_pylist()
        fees = tbl["fee_lamports"].to_pylist()
        for sl, bt, fl in zip(slots, btimes, fees):
            if sl is None or bt is None or fl is None:
                continue
            fl_i = int(fl)
            if fl_i <= 0:
                continue
            lid = turn_leader.get(int(sl) // 4)
            if not lid:
                continue
            hb = (int(bt) // 3600) * 3600
            key = (lid, hb)
            agg_total[key] += fl_i
            if fl_i > BASE_FEE_LAMPORTS:
                agg_prio[key] += fl_i - BASE_FEE_LAMPORTS
            agg_txs[key] += 1
            total_txs += 1
        if idx % 100 == 0 or idx == len(tx_files):
            print(f"[TIP50] {idx}/{len(tx_files)} files | txs={total_txs} | buckets={len(agg_total)}", flush=True)

    panel_rows = [json.loads(l) for l in args.hourly_panel.read_text(encoding="utf-8").splitlines() if l.strip()]
    matched = 0
    for row in panel_rows:
        key = (str(row["validator_id"]), int(row["timestamp_unix"]))
        tot = agg_total.get(key, 0)
        if tot > 0:
            row["tip_share_pct"] = (agg_prio.get(key, 0) / float(tot)) * 100.0
            matched += 1
        else:
            row["tip_share_pct"] = None

    print(f"[TIP50] Matched {matched}/{len(panel_rows)} hourly panel rows; running dose-response...", flush=True)
    dose_res = estimate_wall_clock_dose_response(panel_rows, n_boot=999, seed=20261207)
    tip_out = dose_res.get("outcomes", {}).get("tip_share_pct", {})
    est = tip_out.get("estimate_per_50ms")
    ci95 = tip_out.get("ci95")
    ci = tip_out.get("ci95_half_width")
    if ci is None and isinstance(ci95, list) and len(ci95) == 2 and ci95[0] is not None and ci95[1] is not None:
        ci = (float(ci95[1]) - float(ci95[0])) / 2.0
    if est is None or ci is None:
        raise RuntimeError(f"tip_share_pct dose-response did not produce numeric estimate/CI: {tip_out}")

    paper_keys = {
        "e2_tip50_est": f"{float(est):.6f}",
        "e2_tip50_ci": f"{float(ci):.6f}",
    }
    elapsed = round(time.monotonic() - t0, 2)
    report: dict[str, Any] = {
        "runner_version": RUNNER_VERSION,
        "definition": "On-ledger priority-fee share of total transaction fees: 100 * sum(max(0, fee_lamports - 5000)) / sum(fee_lamports)",
        "tx_files_scanned": len(tx_files),
        "total_txs_scanned": total_txs,
        "hourly_panel_rows": len(panel_rows),
        "hourly_panel_matched": matched,
        "elapsed_seconds": elapsed,
        "tip_share_pct_outcome": tip_out,
        "paper_keys": paper_keys,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "step4_tip50_closure.json"
    json_bytes = (json.dumps(report, indent=2) + "\n").encode("utf-8")
    json_path.write_bytes(json_bytes)
    json_sha = _sha256_bytes(json_bytes)
    (args.out_dir / "step4_tip50_closure.json.sha256").write_text(f"{json_sha}  {json_path.name}\n", encoding="ascii", newline="\n")

    machine = platform.node() or "unknown"
    jsonl_path = args.out_dir / "step4_tip50_real.jsonl"
    jsonl_bytes = (
        "\n".join(
            json.dumps({"key": k, "value": v, "run": args.run_id, "commit": args.commit, "machine": machine}, separators=(",", ":"))
            for k, v in paper_keys.items()
        )
        + "\n"
    ).encode("utf-8")
    jsonl_path.write_bytes(jsonl_bytes)
    jsonl_sha = _sha256_bytes(jsonl_bytes)
    (args.out_dir / "step4_tip50_real.jsonl.sha256").write_text(f"{jsonl_sha}  {jsonl_path.name}\n", encoding="ascii", newline="\n")
    print(json.dumps({"status": "PASS", "paper_keys": paper_keys, "matched": matched, "elapsed_seconds": elapsed, "json_sha256": json_sha}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
