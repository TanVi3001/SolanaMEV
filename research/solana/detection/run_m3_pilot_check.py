#!/usr/bin/env python3
"""Run M3-01 and M3-02 detectors on the canonical local M2 pilot Parquet ranges.

Produces a reproducible evidence JSON and traceable sample casebook with SHA-256
sidecar. Explicitly labels results as pilot feasibility only (not full Tier-A/B).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

DET_DIR = Path(__file__).resolve().parent
SOLANA_ROOT = DET_DIR.parent
sys.path.insert(0, str(DET_DIR))

from m3_01_in_bundle import M301Config, detect_in_bundle_sandwiches
from m3_02_cross_slot import M302Config, detect_cross_slot_and_evasive
from swap_extractor import EXTRACTOR_VERSION, extract_swaps_from_range_dir

PILOT_RANGES = [
    (
        "tier_b_q1_e741",
        SOLANA_ROOT / "data/derived/j1_ranges/plan=41c36a38d84f3b74ddb63f17093ce235031a750a2b009feb41735ce5b20e39fb/stratum=tier-b-time-q1/epoch=741/range=r-0532870b9e4dc290",
    ),
    (
        "tier_b_q2_e835",
        SOLANA_ROOT / "data/derived/j1_ranges/plan=41c36a38d84f3b74ddb63f17093ce235031a750a2b009feb41735ce5b20e39fb/stratum=tier-b-time-q2/epoch=835/range=r-4449455a751181e9",
    ),
    (
        "tier_b_q3_e911",
        SOLANA_ROOT / "data/derived/j1_ranges/plan=41c36a38d84f3b74ddb63f17093ce235031a750a2b009feb41735ce5b20e39fb/stratum=tier-b-time-q3/epoch=911/range=r-e6efa54ba455af48",
    ),
    (
        "tier_b_q4_e1000",
        SOLANA_ROOT / "data/derived/j1_ranges/plan=41c36a38d84f3b74ddb63f17093ce235031a750a2b009feb41735ce5b20e39fb/stratum=tier-b-time-q4/epoch=1000/range=r-314790c42c186fda",
    ),
    (
        "e1020_post350_128",
        SOLANA_ROOT / "data/derived/epoch=1020/slot_range=440640000-440640127/run=m2-01-boundary-r1-resume4-20261114",
    ),
    (
        "e1064_alpenglow_256",
        SOLANA_ROOT / "data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114",
    ),
]

OUTPUT_PATH = DET_DIR / "evidence" / "m3-01-m3-02-pilot-check-20261127.json"


def main() -> int:
    range_reports: list[dict[str, Any]] = []
    sample_m301_cases: list[dict[str, Any]] = []
    sample_m302_cases: list[dict[str, Any]] = []

    for label, rdir in PILOT_RANGES:
        if not rdir.is_dir():
            range_reports.append({"label": label, "status": "missing_local_dir"})
            continue

        events, ext_stats = extract_swaps_from_range_dir(rdir)
        m301_cases, m301_summary = detect_in_bundle_sandwiches(events, M301Config())
        m302_by_w, m302_summary = detect_cross_slot_and_evasive(events, M302Config(windows=(1, 2, 4)))

        range_reports.append({
            "label": label,
            "range_dir_relative": rdir.relative_to(SOLANA_ROOT).as_posix(),
            "extractor_stats": ext_stats,
            "m3_01_summary": m301_summary,
            "m3_02_summary": m302_summary,
        })

        for c in m301_cases[:5]:
            sample_m301_cases.append({"pilot_label": label, **c.to_dict()})
        for c in m302_by_w[4][:10]:
            sample_m302_cases.append({"pilot_label": label, **c.to_dict()})

    report = {
        "schema_version": "solanamev.m3_01_m3_02.pilot_check.v1",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "scope": "BOUNDED_LOCAL_PILOT_ONLY; not full Tier-A/B measurement and not adjudicated ground truth (M3-04).",
        "extractor_version": EXTRACTOR_VERSION,
        "ranges": range_reports,
        "traceable_casebook_samples": {
            "m3_01_samples": sample_m301_cases,
            "m3_02_w4_samples": sample_m302_cases,
        },
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    OUTPUT_PATH.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    OUTPUT_PATH.with_name(OUTPUT_PATH.name + ".sha256").write_text(
        f"{sha}  {OUTPUT_PATH.name}\n", encoding="utf-8"
    )

    print(f"REPORT WRITTEN: {OUTPUT_PATH} (sha256={sha})")
    for r in range_reports:
        es = r["extractor_stats"]
        m1 = r["m3_01_summary"]
        m2 = r["m3_02_summary"]["by_window"]
        print(
            f"  {r['label']}: tx={es['transactions_total']} swaps={m1['input_swap_events']} "
            f"(decoded={es['swaps_from_decoded']}, delta={es['swaps_from_token_delta']}, unparsed={es['dex_tx_unparseable_or_multi_hop']}) | "
            f"M3-01(cand={m1['candidate_count']}, ambig={m1['ambiguous_count']}) | "
            f"M3-02(W1={m2['W=1']['total']}, W2={m2['W=2']['total']}, W4={m2['W=4']['total']}, cross_slot_W4={m2['W=4']['cross_slot_only']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
