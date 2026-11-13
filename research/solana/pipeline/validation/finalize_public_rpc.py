#!/usr/bin/env python3
"""Create the M1-04 count table and SHA-256 manifest from a completed RPC run."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def response_body_hash(path: Path, stored_format: str) -> str:
    digest = hashlib.sha256()
    opener = gzip.open if stored_format == "gzip_wrapped_identity_body" else open
    with opener(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    temp = path.with_name(path.name + ".part")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--local-slots", type=Path, required=True)
    parser.add_argument("--local-swaps", type=Path, required=True)
    parser.add_argument("--comparator", type=Path, required=True)
    args = parser.parse_args()

    report_path = args.output_dir / "comparison.json"
    checkpoint_path = args.output_dir / "checkpoint.jsonl"
    inventory_path = args.output_dir / "block_inventory.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    scope_hash = hashlib.sha256(json.dumps({
        "rpc_urls": report["source"]["endpoints"],
        "commitment": report["source"]["commitment"],
        "encoding": report["source"]["encoding"],
        "transaction_details": report["source"]["transaction_details"],
        "rewards": False,
        "max_supported_transaction_version": 1,
        "start_slot": report["scope"]["start_slot_inclusive"],
        "end_slot_exclusive": report["scope"]["end_slot_exclusive"],
        "program_id": report["scope"]["program_id"],
        "batch_size": report["source"]["batch_size"],
        "swap_discriminators": report["scope"]["recognized_variants"],
    }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    records: dict[int, dict[str, Any]] = {}
    with checkpoint_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("scope_sha256") == scope_hash and isinstance(record.get("slot"), int):
                records[record["slot"]] = record

    response_files: dict[str, dict[str, Any]] = {}
    checksum_errors: list[dict[str, str]] = []
    for record in records.values():
        if record.get("status") != "ok" or not record.get("response_file"):
            continue
        path = Path(record["response_file"])
        key = str(path)
        if key in response_files:
            continue
        if not path.is_file():
            checksum_errors.append({"path": key, "error": "response file missing"})
            continue
        observed = response_body_hash(path, record["stored_format"])
        expected = record["response_body_sha256"]
        response_files[key] = {
            "sha256": observed,
            "expected_response_body_sha256": expected,
            "stored_format": record["stored_format"],
            "bytes_on_disk": path.stat().st_size,
            "slots": record.get("batch_slots", [record["slot"]]),
            "verified": observed == expected,
        }
        if observed != expected:
            checksum_errors.append({"path": key, "error": f"SHA-256 mismatch: expected {expected}, observed {observed}"})

    counts = report["counts"]
    local_rpc = counts["local_vs_public_rpc_swap_base_input"]
    local_count = int(local_rpc["local_decoded_swap_base_input_rows"])
    rpc_input_count = int(local_rpc["public_rpc_successful_swap_base_input_rows"])
    absolute_difference = abs(local_count - rpc_input_count)
    discrepancy_pct = (100 * absolute_difference / rpc_input_count) if rpc_input_count else None
    summary = {
        "schema_version": "1.0.0",
        "generated_at_utc": report["run_completed_at_utc"],
        "raw_rpc_status": report["status"],
        "dune_status": "not_run_view_only",
        "dune_discrepancy_pct": None,
        "m1_04_dune_target_lt_1pct": "not_measurable_without_dune_result",
        "scope": report["scope"],
        "slot_coverage": report["slot_coverage"],
        "counts": counts,
        "like_for_like_swap_base_input_comparison": {
            "local_decoded_rows": local_count,
            "public_rpc_successful_instruction_rows": rpc_input_count,
            "absolute_row_count_difference": absolute_difference,
            "relative_difference_pct_denominator_public_rpc": round(discrepancy_pct, 6) if discrepancy_pct is not None else None,
            "exact_key_overlap": local_rpc["exact_key_overlap"],
            "local_only_keys": local_rpc["local_only_keys"],
            "public_rpc_only_keys": local_rpc["public_rpc_only_keys"],
            "matched_rows_with_field_mismatch": local_rpc["rows_with_field_mismatch"],
        },
        "variant_scope_note": "The RPC total also reports swap_base_output. The local M1-03 decoded count is swap_base_input only; the all-variant RPC total is not a like-for-like local count.",
        "integrity": {
            "current_scope_checkpoint_slots": len(records),
            "unique_response_files": len(response_files),
            "all_response_checksums_verified": not checksum_errors and all(row["verified"] for row in response_files.values()),
            "checksum_errors": checksum_errors,
        },
        "interpretation": "This is a raw-chain comparison against Solana public RPC. It is not a Dune query result; Dune's curated-table discrepancy and USD fields remain unverified.",
    }

    table_rows = [
        {
            "source": "Old Faithful local decoder",
            "swap_count": local_count,
            "counting_scope": "successful decoded swap_base_input instructions with reconciled input/output transfers",
            "scope": "Solana mainnet; slots [459648000, 459650000); Raydium CPMM program",
            "absolute_difference_vs_public_rpc_input": absolute_difference,
            "relative_difference_pct_vs_public_rpc_input": round(discrepancy_pct, 6) if discrepancy_pct is not None else None,
            "status": "measured",
            "notes": "1,210 transactions; local-only/unknown rows are classified in the comparator output.",
        },
        {
            "source": "Solana Labs public mainnet RPC",
            "swap_count": rpc_input_count,
            "counting_scope": "successful swap_base_input instructions, one row per top-level/CPI instruction",
            "scope": "Solana mainnet; slots [459648000, 459650000); Raydium CPMM program",
            "absolute_difference_vs_public_rpc_input": 0,
            "relative_difference_pct_vs_public_rpc_input": 0.0,
            "status": "measured",
            "notes": f"All recognized successful variants total {counts['public_rpc_successful_recognized_swap_instructions']}; swap_base_output count is {counts['public_rpc_successful_swap_base_output']} and is not included in this like-for-like row.",
        },
        {
            "source": "Dune dex_solana.trades",
            "swap_count": None,
            "counting_scope": "curated trade rows filtered by the locked CPMM program and 2,000-slot window",
            "scope": "Solana mainnet; slots [459648000, 459650000); Raydium CPMM program",
            "absolute_difference_vs_public_rpc_input": None,
            "relative_difference_pct_vs_public_rpc_input": None,
            "status": "not_run_view_only",
            "notes": "No SQL execution/export; Dune-specific discrepancy and <1% target are unmeasured.",
        },
    ]
    table_path = args.output_dir / "source_comparison.csv"
    with table_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(table_rows[0]))
        writer.writeheader()
        writer.writerows(table_rows)
    summary_path = args.output_dir / "comparison_summary.json"
    write_json(summary_path, summary)

    manifest_files = [
        report_path, inventory_path, checkpoint_path,
        args.output_dir / "rpc_swap_instructions.csv",
        args.output_dir / "slot_comparison.csv",
        args.output_dir / "mismatches.csv",
        table_path, summary_path, args.comparator,
        args.local_slots, args.local_swaps,
    ]
    manifest = {
        "schema_version": "1.0.0",
        "generated_at_utc": report["run_completed_at_utc"],
        "run_status": report["status"],
        "scope_sha256": scope_hash,
        "integrity_status": "verified" if not checksum_errors and all(row["verified"] for row in response_files.values()) else "checksum_error",
        "files": [
            {"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size}
            for path in manifest_files if path.is_file()
        ],
        "rpc_response_bodies": response_files,
        "checksum_errors": checksum_errors,
    }
    manifest_path = args.output_dir / "sha256_manifest.json"
    write_json(manifest_path, manifest)
    print(json.dumps({
        "raw_rpc_status": report["status"],
        "local_swap_base_input": local_count,
        "public_rpc_swap_base_input": rpc_input_count,
        "absolute_difference": absolute_difference,
        "relative_difference_pct": summary["like_for_like_swap_base_input_comparison"]["relative_difference_pct_denominator_public_rpc"],
        "public_rpc_all_variants": counts["public_rpc_successful_recognized_swap_instructions"],
        "output_variant_count": counts["public_rpc_successful_swap_base_output"],
        "dune_status": summary["dune_status"],
        "integrity_status": manifest["integrity_status"],
        "summary": str(summary_path),
        "table": str(table_path),
        "manifest": str(manifest_path),
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "complete" and manifest["integrity_status"] == "verified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
