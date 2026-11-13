#!/usr/bin/env python3
"""Independently audit a completed Old Faithful CAR-to-Parquet pilot run."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import duckdb
import pyarrow.parquet as pq


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_raw_block(slot: int, entry: dict[str, Any], raw_dir: Path) -> dict[str, Any]:
    path = raw_dir / "blocks" / f"slot-{slot:012d}.json.gz"
    if not path.is_file():
        return {"slot": slot, "exists": False, "gzip_sha256_matches": False,
                "raw_sha256_matches": False}

    compressed_hash = sha256_file(path)
    raw_digest = hashlib.sha256()
    try:
        with gzip.open(path, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                raw_digest.update(chunk)
        raw_hash = raw_digest.hexdigest()
    except (OSError, EOFError) as exc:
        return {"slot": slot, "exists": True, "gzip_sha256_matches": False,
                "raw_sha256_matches": False, "error": f"{type(exc).__name__}: {exc}"}

    return {
        "slot": slot,
        "exists": True,
        "gzip_sha256_matches": compressed_hash == entry.get("gzip_sha256"),
        "raw_sha256_matches": raw_hash == entry.get("raw_response_sha256"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="Completed run directory containing manifest.json")
    parser.add_argument("--raw-dir", type=Path, required=True,
                        help="Raw slot-range directory containing checkpoint.jsonl and blocks/")
    parser.add_argument("--slot-index", type=Path, required=True,
                        help="Official epoch slots.txt used by the run")
    parser.add_argument("--workers", type=int, default=8,
                        help="Parallel readers used for the raw response hash audit")
    args = parser.parse_args()

    run_dir = args.run_dir.resolve()
    raw_dir = args.raw_dir.resolve()
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8-sig"))
    qc = json.loads((run_dir / "qc.json").read_text(encoding="utf-8-sig"))
    rpc_validation = json.loads((run_dir / "rpc_validation.json").read_text(encoding="utf-8-sig"))
    rpc_checks = rpc_validation.get("checks", [])
    rpc_validation_passed = bool(rpc_checks) and all(
        bool(item.get("all_checks_passed")) for item in rpc_checks
    )
    start = int(manifest["slot_range"]["start_inclusive"])
    end = int(manifest["slot_range"]["end_inclusive"])
    requested = set(range(start, end + 1))

    source_index_hash = sha256_file(args.slot_index)
    source_slots = {
        int(line) for line in args.slot_index.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    expected_present = source_slots & requested

    slot_rows = pq.read_table(
        run_dir / manifest["parquet"]["slots"]["path"],
        columns=["slot", "block_status", "fetch_error"],
    ).to_pylist()
    parquet_slots = [int(row["slot"]) for row in slot_rows]
    actual_present = {int(row["slot"]) for row in slot_rows if row["block_status"] == "present"}
    actual_skipped = {int(row["slot"]) for row in slot_rows if row["block_status"] == "skipped"}
    actual_fetch_errors = {
        int(row["slot"]) for row in slot_rows
        if row["block_status"] == "fetch_error" or row["fetch_error"]
    }

    checkpoint_path = raw_dir / "checkpoint.jsonl"
    checkpoint_lines = [
        json.loads(line) for line in checkpoint_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    latest_checkpoint: dict[int, dict[str, Any]] = {}
    for entry in checkpoint_lines:
        latest_checkpoint[int(entry["slot"])] = entry
    checkpoint_slots = set(latest_checkpoint)
    checkpoint_present = {
        slot for slot, entry in latest_checkpoint.items()
        if slot in requested and entry["status"] == "present"
    }
    checkpoint_skipped = {
        slot for slot, entry in latest_checkpoint.items()
        if slot in requested and entry["status"] == "skipped"
    }
    checkpoint_errors = {
        slot for slot, entry in latest_checkpoint.items()
        if slot in requested and entry["status"] == "fetch_error"
    }

    parquet_checks: dict[str, dict[str, Any]] = {}
    for name, descriptor in manifest["parquet"].items():
        path = run_dir / descriptor["path"]
        parquet = pq.ParquetFile(path)
        row_count = parquet.metadata.num_rows
        reread_count = sum(
            batch.num_rows for batch in parquet.iter_batches(batch_size=65_536, columns=[])
        )
        metadata = parquet.schema_arrow.metadata or {}
        parquet_checks[name] = {
            "rows_metadata": row_count,
            "rows_scanned": reread_count,
            "rows_manifest": int(descriptor["rows"]),
            "sha256_matches": sha256_file(path) == descriptor["sha256"],
            "schema_version": metadata.get(b"schema_version", b"").decode("ascii", "replace"),
        }

    raw_slots = sorted(expected_present)
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        raw_checks = list(executor.map(
            lambda slot: check_raw_block(slot, latest_checkpoint.get(slot, {}), raw_dir),
            raw_slots,
        ))

    con = duckdb.connect(":memory:")
    con.execute("SET memory_limit='1GB'")
    tx_path = str(run_dir / manifest["parquet"]["transactions"]["path"])
    swap_path = str(run_dir / manifest["parquet"]["swaps"]["path"])
    tx_count, unique_signatures = con.execute(
        "SELECT count(*), count(DISTINCT signature) FROM read_parquet(?)", [tx_path]
    ).fetchone()
    decode_counts = con.execute(
        "SELECT decode_status, count(*) FROM read_parquet(?) GROUP BY 1 ORDER BY 1",
        [swap_path],
    ).fetchall()
    reason_counts = con.execute(
        """SELECT decode_status, coalesce(decode_reason, '<NULL>'), count(*)
           FROM read_parquet(?) WHERE decode_status IN ('failed', 'unknown')
           GROUP BY 1, 2 ORDER BY 1, 3 DESC""",
        [swap_path],
    ).fetchall()
    failed_tx_status = con.execute(
        """SELECT tx.transaction_status, count(*)
           FROM read_parquet(?) AS swap
           JOIN read_parquet(?) AS tx USING (slot, tx_index, signature)
           WHERE swap.decode_status='failed'
           GROUP BY 1 ORDER BY 1""",
        [swap_path, tx_path],
    ).fetchall()

    sample_columns = [
        "slot", "tx_index", "signature", "pool", "input_mint", "output_mint",
        "input_amount_raw", "minimum_output_amount_raw", "output_amount_raw",
        "input_decimals", "output_decimals", "fee_payer", "transaction_fee_lamports",
    ]
    sample_rows = con.execute(
        """WITH decoded AS (
               SELECT slot, tx_index, signature, pool, input_mint, output_mint,
                      input_amount_raw, minimum_output_amount_raw, output_amount_raw,
                      input_decimals, output_decimals, fee_payer, transaction_fee_lamports,
                      row_number() OVER (ORDER BY slot, tx_index, signature) AS rn,
                      count(*) OVER () AS n
               FROM read_parquet(?) WHERE decode_status='decoded'
           )
           SELECT slot, tx_index, signature, pool, input_mint, output_mint,
                  input_amount_raw, minimum_output_amount_raw, output_amount_raw,
                  input_decimals, output_decimals, fee_payer, transaction_fee_lamports
           FROM decoded
           WHERE rn=1 OR rn=CAST(ceil(n/2.0) AS BIGINT) OR rn=n
           ORDER BY slot, tx_index""",
        [swap_path],
    ).fetchall()
    samples = [dict(zip(sample_columns, row)) for row in sample_rows]
    for sample in samples:
        sample["explorer_url"] = f"https://solscan.io/tx/{sample['signature']}"
    review_path = run_dir / "explorer_review.csv"
    with review_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=sample_columns + ["explorer_url"])
        writer.writeheader()
        writer.writerows(samples)

    raw_report = {
        "expected": len(raw_slots),
        "files_present": sum(bool(item["exists"]) for item in raw_checks),
        "gzip_sha256_matches_checkpoint": sum(bool(item["gzip_sha256_matches"]) for item in raw_checks),
        "decompressed_sha256_matches_checkpoint": sum(bool(item["raw_sha256_matches"]) for item in raw_checks),
        "all_match": all(
            item["exists"] and item["gzip_sha256_matches"] and item["raw_sha256_matches"]
            for item in raw_checks
        ),
    }
    report = {
        "run_id": manifest["run_id"],
        "status": manifest["status"],
        "slots": {
            "requested": len(requested),
            "parquet_rows": len(slot_rows),
            "unique_parquet_slots": len(set(parquet_slots)),
            "present_expected_from_source_index": len(expected_present),
            "present_match_source_index": actual_present == expected_present,
            "skipped_expected": len(requested - expected_present),
            "skipped_match_complement": actual_skipped == requested - expected_present,
            "fetch_error_slots": sorted(actual_fetch_errors),
            "checkpoint_entries": len(checkpoint_lines),
            "unique_checkpoint_slots": len(checkpoint_slots),
            "checkpoint_exact_slot_coverage": checkpoint_slots == requested,
            "checkpoint_present_match": checkpoint_present == expected_present,
            "checkpoint_skip_match": checkpoint_skipped == requested - expected_present,
            "checkpoint_fetch_errors": sorted(checkpoint_errors),
            "checkpoint_sha256_matches_manifest": sha256_file(checkpoint_path) == manifest["checkpoint"]["sha256"],
            "source_slots_sha256_matches_manifest": source_index_hash == manifest["source"]["slots_index_sha256"],
        },
        "raw_blocks": raw_report,
        "parquet": parquet_checks,
        "transactions": {
            "count": tx_count,
            "unique_signatures": unique_signatures,
            "duplicate_signatures": tx_count - unique_signatures,
        },
        "swap_decode_status_counts": {status: count for status, count in decode_counts},
        "failed_or_unknown_reasons": reason_counts,
        "failed_decode_rows_transaction_status": failed_tx_status,
        "explorer_review_samples": samples,
        "public_rpc_validation": {
            "status": "passed" if rpc_validation_passed else "not_passed",
            "sample_count": len(rpc_checks),
            "artifact": "rpc_validation.json",
            "source": rpc_validation.get("source"),
        },
        "limitations": [
            "The full epoch CAR SHA-256 was not recomputed locally; the published digest and CAR header/root CID were checked.",
            "Explorer UI confirmation remains pending; Solscan transaction URLs are exported in explorer_review.csv.",
        ],
    }
    (run_dir / "audit_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    checks_pass = (
        manifest["status"] == "complete"
        and qc["status"] == "complete"
        and len(slot_rows) == len(requested)
        and len(set(parquet_slots)) == len(requested)
        and actual_present == expected_present
        and actual_skipped == requested - expected_present
        and not actual_fetch_errors
        and checkpoint_slots == requested
        and checkpoint_present == expected_present
        and checkpoint_skipped == requested - expected_present
        and not checkpoint_errors
        and report["slots"]["checkpoint_sha256_matches_manifest"]
        and report["slots"]["source_slots_sha256_matches_manifest"]
        and all(
            check["rows_metadata"] == check["rows_manifest"] == check["rows_scanned"]
            and check["sha256_matches"]
            and check["schema_version"] == manifest["schema_version"]
            for check in parquet_checks.values()
        )
        and raw_report["all_match"]
        and tx_count == unique_signatures
    )
    print(json.dumps({"audit_passed": checks_pass, "report": report}, indent=2, ensure_ascii=False))
    return 0 if checks_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
