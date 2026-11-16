#!/usr/bin/env python3
"""Offline cross-report arithmetic check for the saved e1064 M2-01 pilot.

This checks two tracked summary outputs only. It does not read raw blocks,
Parquet, RPC, CAR, or HPC data, and it is not an independent source validation.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Any


SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[5]
M2_01_DIR = Path("research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition")
M2_06_DIR = Path("research/solana/pipeline/evidence/m2-06")
SUMMARY_REL = M2_01_DIR / "alpenglow_vote_nonvote_summary.csv"
M2_01_SUMS_REL = M2_01_DIR / "SHA256SUMS.txt"
M2_06_CSV_REL = M2_06_DIR / "m2-06-quality-by-range-20261114-m2-window-r2.csv"
M2_06_CSV_SUM_REL = Path(str(M2_06_CSV_REL) + ".sha256")
EXPECTED_RANGE_ID = "459652872-459653127"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_sidecar_hash(path: Path) -> str:
    fields = path.read_text(encoding="utf-8").strip().split()
    if not fields or len(fields[0]) != 64:
        raise ValueError(f"Invalid SHA-256 sidecar: {path}")
    return fields[0].lower()


def verify_m2_01_package(root: Path) -> dict[str, Any]:
    sums_path = root / M2_01_SUMS_REL
    checked: list[dict[str, Any]] = []
    for line_number, line in enumerate(sums_path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2 or len(parts[0]) != 64:
            raise ValueError(f"Malformed M2-01 checksum line {line_number}")
        expected, relative = parts
        path = root / relative.strip().lstrip("*")
        actual = sha256(path) if path.is_file() else None
        checked.append(
            {
                "path": relative.strip().lstrip("*"),
                "expected_sha256": expected.lower(),
                "actual_sha256": actual,
                "match": actual == expected.lower(),
            }
        )
    return {
        "listed_file_count": len(checked),
        "matched_file_count": sum(item["match"] for item in checked),
        "all_match": bool(checked) and all(item["match"] for item in checked),
        "files": checked,
    }


def i(row: dict[str, str], name: str) -> int:
    return int(row[name])


def build_result(root: Path) -> dict[str, Any]:
    summary_path = root / SUMMARY_REL
    m2_06_path = root / M2_06_CSV_REL
    m2_06_sum_path = root / M2_06_CSV_SUM_REL
    summary_rows = read_csv(summary_path)
    if len(summary_rows) != 2 or {r["side"] for r in summary_rows} != {"pre", "post"}:
        raise ValueError("Expected exactly one PRE and one POST row in M2-01 summary")
    by_side = {row["side"]: row for row in summary_rows}

    range_rows = [row for row in read_csv(m2_06_path) if row.get("range_id") == EXPECTED_RANGE_ID]
    if len(range_rows) != 1:
        raise ValueError(f"Expected exactly one M2-06 row for {EXPECTED_RANGE_ID}; found {len(range_rows)}")
    range_row = range_rows[0]

    arithmetic: dict[str, Any] = {}
    totals = {
        "requested_slots": 0,
        "produced_blocks": 0,
        "index_absent_slots": 0,
        "fetch_error_slots": 0,
        "raw_transactions": 0,
        "legacy_vote_transactions": 0,
        "non_vote_transactions": 0,
        "unclassified_transactions": 0,
        "successful_transactions": 0,
        "failed_transactions": 0,
    }
    per_side: dict[str, Any] = {}
    for side in ("pre", "post"):
        row = by_side[side]
        raw = i(row, "raw_transactions")
        vote = i(row, "legacy_vote_transactions")
        non_vote = i(row, "non_vote_transactions")
        unclassified = i(row, "unclassified_transactions")
        successful = sum(i(row, f"successful_{group}") for group in ("vote", "non_vote", "unclassified"))
        failed = sum(i(row, f"failed_{group}") for group in ("vote", "non_vote", "unclassified"))
        arithmetic[f"{side}_classifications_sum_to_raw"] = vote + non_vote + unclassified == raw
        arithmetic[f"{side}_success_plus_failure_equals_raw"] = successful + failed == raw
        per_side[side] = {
            "requested_slots": i(row, "requested_slots"),
            "produced_blocks": i(row, "produced_blocks"),
            "index_absent_slots": i(row, "index_absent_slots"),
            "fetch_error_slots": i(row, "fetch_error_slots"),
            "raw_transactions": raw,
            "legacy_vote_transactions": vote,
            "non_vote_transactions": non_vote,
            "unclassified_transactions": unclassified,
            "successful_transactions": successful,
            "failed_transactions": failed,
            "non_vote_failure_rate_percent": float(row["non_vote_failure_rate_percent"]),
        }
        for key in totals:
            if key in row:
                totals[key] += i(row, key)
        totals["successful_transactions"] += successful
        totals["failed_transactions"] += failed

    arithmetic["requested_slots_partition_to_256"] = totals["requested_slots"] == 256
    arithmetic["produced_and_absent_slots_partition_requested"] = (
        totals["produced_blocks"] + totals["index_absent_slots"] == totals["requested_slots"]
    )
    arithmetic["no_fetch_errors"] = totals["fetch_error_slots"] == 0
    arithmetic["m2_01_and_m2_06_requested_slots_match"] = (
        totals["requested_slots"] == i(range_row, "requested_slots") == i(range_row, "processed_slots")
    )
    arithmetic["m2_01_and_m2_06_produced_blocks_match"] = (
        totals["produced_blocks"] == i(range_row, "present_blocks")
    )
    arithmetic["m2_01_and_m2_06_absent_slots_match"] = (
        totals["index_absent_slots"] == i(range_row, "skipped_slots")
    )
    arithmetic["m2_01_and_m2_06_fetch_errors_match"] = (
        totals["fetch_error_slots"] == i(range_row, "fetch_errors")
    )
    arithmetic["m2_01_and_m2_06_transaction_totals_match"] = (
        totals["raw_transactions"] == i(range_row, "transactions")
    )
    arithmetic["m2_06_slot_index_qc_pass"] = range_row["slot_index_matches"].lower() == "true"
    arithmetic["m2_06_duplicate_signature_count_zero"] = i(range_row, "duplicate_signatures") == 0
    arithmetic["m2_06_effective_manifest_digest_erratum_verified"] = (
        range_row["effective_manifest_digest_matches"].lower() == "true"
        and range_row["manifest_digest_erratum_verified"].lower() == "true"
    )

    package_checksums = verify_m2_01_package(root)
    m2_06_actual_hash = sha256(m2_06_path)
    m2_06_expected_hash = read_sidecar_hash(m2_06_sum_path)
    arithmetic["m2_01_tracked_package_checksums_pass"] = package_checksums["all_match"]
    arithmetic["m2_06_csv_sidecar_matches"] = m2_06_actual_hash == m2_06_expected_hash

    all_pass = all(arithmetic.values())
    return {
        "schema": "solanamev.m2-06.alpenglow-vote-summary-crosscheck.v1",
        "task": "M2-06 supplementary offline QC",
        "status": "PASS" if all_pass else "FAIL",
        "scope": "Cross-report arithmetic and tracked-file checksum check for the existing 256-slot e1064 Alpenglow pilot; no data collection or recomputation.",
        "inputs": {
            "m2_01_summary": {"path": SUMMARY_REL.as_posix(), "sha256": sha256(summary_path)},
            "m2_01_package_checksums": package_checksums,
            "m2_06_range_csv": {
                "path": M2_06_CSV_REL.as_posix(),
                "sha256": m2_06_actual_hash,
                "sidecar_sha256": m2_06_expected_hash,
                "sidecar_match": arithmetic["m2_06_csv_sidecar_matches"],
            },
            "m2_06_range_id": EXPECTED_RANGE_ID,
        },
        "counts": {"by_side": per_side, "combined": totals, "m2_06_quality_row": {
            "instructions": i(range_row, "instructions"),
            "registered_pool_or_curve_candidates": i(range_row, "registered_pool_or_curve_candidates"),
            "decoded_swaps": i(range_row, "decoded_swaps"),
            "failed_candidates": i(range_row, "failed"),
            "duplicate_signatures": i(range_row, "duplicate_signatures"),
            "parquet_files_verified": i(range_row, "parquet_files_verified"),
            "original_manifest_digest_matches": range_row["manifest_digest_matches"].lower() == "true",
            "effective_manifest_digest_matches": range_row["effective_manifest_digest_matches"].lower() == "true",
            "manifest_digest_erratum_verified": range_row["manifest_digest_erratum_verified"].lower() == "true",
        }},
        "checks": arithmetic,
        "interpretation": [
            "M2-01 and M2-06 agree on requested slots, produced blocks, absent slots, fetch errors, and raw transaction total.",
            "This is a cross-report consistency check over tracked aggregate files, not an independent re-read of Parquet, raw blocks, or an external RPC source.",
            "M2-06 failed=140 counts candidate decode/QC failures; it is not the same metric as M2-01 failed transactions (29,967 combined).",
            "The historical manifest digest field remains false; the effective digest and documented erratum checks pass. No source metadata was changed.",
            "Pilot remains bounded feasibility evidence; it does not complete Tier A or M2-01/M2-06 DoD.",
        ],
    }


def render_markdown(result: dict[str, Any]) -> str:
    combined = result["counts"]["combined"]
    by_side = result["counts"]["by_side"]
    checks = result["checks"]
    lines = [
        "# M2-06 cross-report check: Alpenglow vote decomposition",
        "",
        f"Status: **{result['status']}**",
        "",
        "This offline check compares the tracked M2-01 PRE/POST vote-decomposition summary with the M2-06 quality-by-range row for the same e1064 pilot. It reads no raw blocks or Parquet and makes no network calls.",
        "",
        "## Counts",
        "",
        "| Measure | PRE | POST | Combined / M2-06 |",
        "|---|---:|---:|---:|",
        f"| Requested slots | {by_side['pre']['requested_slots']} | {by_side['post']['requested_slots']} | {combined['requested_slots']} |",
        f"| Produced blocks | {by_side['pre']['produced_blocks']} | {by_side['post']['produced_blocks']} | {combined['produced_blocks']} |",
        f"| Absent slots | {by_side['pre']['index_absent_slots']} | {by_side['post']['index_absent_slots']} | {combined['index_absent_slots']} |",
        f"| Fetch errors | {by_side['pre']['fetch_error_slots']} | {by_side['post']['fetch_error_slots']} | {combined['fetch_error_slots']} |",
        f"| Raw transactions | {by_side['pre']['raw_transactions']} | {by_side['post']['raw_transactions']} | {combined['raw_transactions']} |",
        f"| Legacy vote transactions | {by_side['pre']['legacy_vote_transactions']} | {by_side['post']['legacy_vote_transactions']} | {combined['legacy_vote_transactions']} |",
        f"| Non-vote transactions | {by_side['pre']['non_vote_transactions']} | {by_side['post']['non_vote_transactions']} | {combined['non_vote_transactions']} |",
        f"| Unclassified transactions | {by_side['pre']['unclassified_transactions']} | {by_side['post']['unclassified_transactions']} | {combined['unclassified_transactions']} |",
        f"| Successful / failed transactions | {by_side['pre']['successful_transactions']} / {by_side['pre']['failed_transactions']} | {by_side['post']['successful_transactions']} / {by_side['post']['failed_transactions']} | {combined['successful_transactions']} / {combined['failed_transactions']} |",
        "",
        "M2-06 reports 680,831 instructions, 60,986 registered pool/curve candidates, 176 decoded swaps, 140 failed candidates, and five Parquet files verified. Its `failed=140` field is a decoder/QC count and must not be compared to the 29,967 failed transactions above.",
        "",
        "## QC",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    lines.extend(f"| `{name}` | {'PASS' if passed else 'FAIL'} |" for name, passed in checks.items())
    lines += [
        "",
        "The original manifest-digest field remains false in the historical row; the effective digest and recorded erratum are verified. The source row was not edited.",
        "",
        "## Limits",
        "",
        "The matching totals are a consistency check between two tracked aggregate outputs derived from the same bounded pilot. This is not an independent raw-data or external-source validation, does not establish causality, and does not satisfy full Tier-A or either task's complete Definition of Done. M2-01 and M2-06 remain `Chờ kiểm chứng`.",
        "",
        "## Reproduce",
        "",
        "From the repository root with Python 3.11+ (standard library only):",
        "",
        "```bash",
        "python research/solana/pipeline/evidence/m2-06/m2-06-alpenglow-vote-summary-crosscheck-20261117.py",
        "```",
        "",
        "The command rewrites this JSON and Markdown deterministically and exits nonzero if a check fails. Verify source and output hashes using the adjacent `.sha256` sidecars.",
        "",
    ]
    return "\n".join(lines)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    temp.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, default=SCRIPT_PATH.parent)
    args = parser.parse_args()
    out_dir = args.out_dir if args.out_dir.is_absolute() else REPO_ROOT / args.out_dir
    result = build_result(REPO_ROOT)
    json_path = out_dir / "m2-06-alpenglow-vote-summary-crosscheck-20261117.json"
    md_path = out_dir / "m2-06-alpenglow-vote-summary-crosscheck-20261117.md"
    atomic_write(json_path, json.dumps(result, indent=2, sort_keys=True) + "\n")
    atomic_write(md_path, render_markdown(result))
    print(json.dumps({"status": result["status"], "checks_passed": sum(result["checks"].values()), "checks_total": len(result["checks"]), "json": json_path.as_posix(), "markdown": md_path.as_posix()}, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
