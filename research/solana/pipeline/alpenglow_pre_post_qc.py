#!/usr/bin/env python3
"""Offline, read-only Alpenglow handoff pilot comparison.

Requires pyarrow (already present in the project's pinned Apptainer SIF).
Inputs: one saved M2-01 e1064 256-slot run containing manifest.json, qc.json,
        slots.parquet, transactions.parquet, instructions.parquet,
        swaps.parquet, errors.parquet.
No RPC, CAR fetch, or reprocessing. Output only two small reports.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq

BOUNDARY = 459653000
START = BOUNDARY - 128
END = BOUNDARY + 128
EXPECTED = {
    "slots": 256,
    "present": 244,
    "skipped": 12,
    "fetch_error": 0,
    "transactions": 173485,
    "instructions": 680831,
    "swaps": 60986,  # registered instruction candidates, NOT swaps
    "decoded": 176,   # decoded Raydium CPMM instructions, NOT MEV labels
    "errors": 0,
}
TABLE_FIELDS = (
    "side", "requested_slots", "produced_blocks", "index_absent_slots",
    "fetch_error_slots", "transactions", "successful_transactions",
    "failed_transactions", "unknown_status_transactions",
    "registered_dex_candidates", "decoded_cpmm_instructions",
    "unsupported_candidates", "failed_decode_candidates",
    "out_of_scope_candidates", "unknown_decode_candidates",
    "produced_blocks_per_requested_slot", "transactions_per_requested_slot", "transactions_per_produced_block",
    "median_transactions_per_produced_block", "decoded_cpmm_per_requested_slot", "decoded_cpmm_per_produced_block",
    "decoded_cpmm_per_registered_candidate",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def rows(path: Path, columns: list[str]):
    pf = pq.ParquetFile(path)
    absent = set(columns) - set(pf.schema_arrow.names)
    if absent:
        raise ValueError(f"{path}: missing columns {sorted(absent)}")
    for batch in pf.iter_batches(batch_size=16384, columns=columns):
        for row in batch.to_pylist():
            yield row


def side(slot: int) -> str:
    if not START <= slot < END:
        raise ValueError(f"Slot outside the approved engineering pilot: {slot}")
    return "pre" if slot < BOUNDARY else "post"


def ratio(a: int, b: int) -> float | None:
    return round(a / b, 8) if b else None


def diff_percent(after: float | None, before: float | None) -> float | None:
    return round((after / before - 1) * 100, 6) if after is not None and before else None


def compare(run_dir: Path) -> tuple[list[dict], dict]:
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    qc = json.loads((run_dir / "qc.json").read_text(encoding="utf-8-sig"))
    if int(manifest.get("epoch", -1)) != 1064 or int(qc.get("epoch", -1)) != 1064:
        raise ValueError("Expected epoch=1064")
    bounds = manifest["slot_range"]
    if (int(bounds["start_inclusive"]), int(bounds["end_inclusive"]), int(bounds["slot_count"])) != (START, END - 1, 256):
        raise ValueError("Unexpected pilot window. This program is restricted to the saved 256-slot handoff pilot")
    if qc.get("status") != "complete" or qc.get("slots_index_getBlocks_match") is not True:
        raise ValueError("QC status/source-index cross-check is not complete")
    files = {}
    for name in ("slots", "transactions", "instructions", "swaps", "errors"):
        record = manifest["parquet"][name]
        path = run_dir / record["path"]
        if path.name != name + ".parquet":
            raise ValueError(f"Unexpected {name} Parquet path: {path}")
        if pq.ParquetFile(path).metadata.num_rows != int(record["rows"]):
            raise ValueError(f"Manifest row count mismatch: {name}")
        if sha256_file(path).lower() != record["sha256"].lower():
            raise ValueError(f"Manifest SHA-256 mismatch: {name}")
        files[name] = path

    counters: dict[str, Counter] = {"pre": Counter(), "post": Counter()}
    slot_rows = {}
    present_tx_per_block = {"pre": [], "post": []}
    for row in rows(files["slots"], ["slot", "block_status", "transaction_count", "fetch_error"]):
        slot = int(row["slot"])
        label = side(slot)
        if slot in slot_rows:
            raise ValueError(f"Duplicate slot row: {slot}")
        slot_rows[slot] = row
        status = row["block_status"]
        if status not in {"present", "skipped", "fetch_error"}:
            raise ValueError(f"Unexpected block_status: {status}")
        counters[label]["requested_slots"] += 1
        if status == "present":
            counters[label]["produced_blocks"] += 1
            present_tx_per_block[label].append(int(row["transaction_count"]))
        elif status == "skipped":
            counters[label]["index_absent_slots"] += 1
        else:
            counters[label]["fetch_error_slots"] += 1
    if set(slot_rows) != set(range(START, END)):
        raise ValueError("Slot Parquet does not cover every requested slot exactly once")

    tx_per_slot = Counter()
    signatures = set()
    for row in rows(files["transactions"], ["slot", "signature", "transaction_status"]):
        slot = int(row["slot"])
        label = side(slot)
        signature = row["signature"]
        if not signature or signature in signatures:
            raise ValueError(f"Missing or duplicated transaction signature at slot {slot}: {signature}")
        signatures.add(signature)
        tx_per_slot[slot] += 1
        counters[label]["transactions"] += 1
        status = row["transaction_status"]
        if status == "success":
            counters[label]["successful_transactions"] += 1
        elif status == "failed":
            counters[label]["failed_transactions"] += 1
        elif status == "unknown":
            counters[label]["unknown_status_transactions"] += 1
        else:
            raise ValueError(f"Unexpected transaction_status: {status}")
    for slot, row in slot_rows.items():
        status = row["block_status"]
        expected_tx = int(row["transaction_count"] or 0)
        if status != "present" and tx_per_slot[slot]:
            raise ValueError(f"Transactions in a non-present slot: {slot}")
        if expected_tx != tx_per_slot[slot]:
            raise ValueError(f"Mismatch between slots/transactions Parquets at {slot}: {expected_tx} != {tx_per_slot[slot]}")

    decoded_protocols = Counter()
    for row in rows(files["swaps"], ["slot", "protocol", "product", "decode_status"]):
        slot = int(row["slot"])
        label = side(slot)
        if slot_rows[slot]["block_status"] != "present":
            raise ValueError(f"DEX candidate attached to non-present slot: {slot}")
        c = counters[label]
        c["registered_dex_candidates"] += 1
        status = row["decode_status"]
        if status == "decoded":
            key = (row["protocol"], row["product"])
            decoded_protocols[key] += 1
            # Keep distinct from other protocols if decoder support expands.
            if key == ("Raydium", "CPMM"):
                c["decoded_cpmm_instructions"] += 1
        elif status == "unsupported":
            c["unsupported_candidates"] += 1
        elif status == "failed":
            c["failed_decode_candidates"] += 1
        elif status == "unknown":
            c["unknown_decode_candidates"] += 1
        elif status == "out_of_scope":
            c["out_of_scope_candidates"] += 1
        else:
            raise ValueError(f"Unexpected decode_status: {status}")

    # This established pilot only supports Raydium CPMM decoded rows.
    if any(key != ("Raydium", "CPMM") for key in decoded_protocols):
        raise ValueError(f"New decoded products found; review the definition of the outcome: {decoded_protocols}")
    for label, c in counters.items():
        if c["requested_slots"] != 128:
            raise ValueError(f"The {label} side does not contain 128 requested slots")
        if (c["produced_blocks"] + c["index_absent_slots"] + c["fetch_error_slots"]) != 128:
            raise ValueError(f"Slot categories do not reconcile on {label}")
        statuses = ("decoded_cpmm_instructions", "unsupported_candidates", "failed_decode_candidates", "out_of_scope_candidates", "unknown_decode_candidates")
        if sum(c[item] for item in statuses) != c["registered_dex_candidates"]:
            raise ValueError(f"DEX candidate statuses do not reconcile on {label}")
        tx_statuses = ("successful_transactions", "failed_transactions", "unknown_status_transactions")
        if sum(c[item] for item in tx_statuses) != c["transactions"]:
            raise ValueError(f"Transaction statuses do not reconcile on {label}")
    combined = counters["pre"] + counters["post"]
    for key, exp in EXPECTED.items():
        if key == "slots": actual = combined["requested_slots"]
        elif key == "present": actual = combined["produced_blocks"]
        elif key == "skipped": actual = combined["index_absent_slots"]
        elif key == "fetch_error": actual = combined["fetch_error_slots"]
        elif key == "transactions": actual = combined["transactions"]
        elif key == "instructions": actual = pq.ParquetFile(files["instructions"]).metadata.num_rows
        elif key == "swaps": actual = combined["registered_dex_candidates"]
        elif key == "decoded": actual = combined["decoded_cpmm_instructions"]
        elif key == "errors": actual = pq.ParquetFile(files["errors"]).metadata.num_rows
        else: raise AssertionError(key)
        if actual != exp:
            raise ValueError(f"Pilot total mismatched for {key}: {actual} != {exp}")
    qc_checks = {
        "slot_count_requested": EXPECTED["slots"],
        "slot_count_processed": EXPECTED["slots"],
        "present_block_count": EXPECTED["present"],
        "skipped_slot_count": EXPECTED["skipped"],
        "fetch_error_count": EXPECTED["fetch_error"],
        "transaction_count": EXPECTED["transactions"],
        "instruction_count": EXPECTED["instructions"],
        "registered_pool_or_curve_instruction_count": EXPECTED["swaps"],
        "decoded_swap_count": EXPECTED["decoded"],
        "parse_or_qc_error_count": EXPECTED["errors"],
        "duplicate_signature_count": 0,
    }
    for field, expected_value in qc_checks.items():
        if int(qc.get(field, -1)) != expected_value:
            raise ValueError(f"qc.json {field}: {qc.get(field)} != {expected_value}")

    table = []
    for label in ("pre", "post"):
        c = counters[label]
        d = {name: c[name] for name in TABLE_FIELDS if name not in {"side", "produced_blocks_per_requested_slot", "transactions_per_requested_slot", "transactions_per_produced_block", "median_transactions_per_produced_block", "decoded_cpmm_per_requested_slot", "decoded_cpmm_per_produced_block", "decoded_cpmm_per_registered_candidate"}}
        d.update({
            "side": label,
            "produced_blocks_per_requested_slot": ratio(c["produced_blocks"], c["requested_slots"]),
            "transactions_per_requested_slot": ratio(c["transactions"], c["requested_slots"]),
            "transactions_per_produced_block": ratio(c["transactions"], c["produced_blocks"]),
            "median_transactions_per_produced_block": round(statistics.median(present_tx_per_block[label]), 6) if present_tx_per_block[label] else None,
            "decoded_cpmm_per_requested_slot": ratio(c["decoded_cpmm_instructions"], c["requested_slots"]),
            "decoded_cpmm_per_produced_block": ratio(c["decoded_cpmm_instructions"], c["produced_blocks"]),
            "decoded_cpmm_per_registered_candidate": ratio(c["decoded_cpmm_instructions"], c["registered_dex_candidates"]),
        })
        table.append(d)
    before, after = table
    comparisons = {}
    for name in ("produced_blocks_per_requested_slot", "transactions_per_requested_slot", "transactions_per_produced_block", "median_transactions_per_produced_block", "decoded_cpmm_per_requested_slot", "decoded_cpmm_per_produced_block", "decoded_cpmm_per_registered_candidate"):
        pre_val, post_val = before[name], after[name]
        comparisons[name] = {
            "post_minus_pre": round(post_val - pre_val, 8) if pre_val is not None and post_val is not None else None,
            "relative_change_percent": diff_percent(post_val, pre_val),
        }
    report = {
        "scope": "M2-01 engineering feasibility pilot ONLY; not full Tier-A; not a MEV/causal-effect claim",
        "window": {"epoch": 1064, "start_inclusive": START, "handoff": BOUNDARY, "end_exclusive": END},
        "units": {"primary": "produced block", "block_presence_denominator": "128 requested slots per side", "swap_definition": "instruction candidate with decode_status=decoded and protocol=Raydium and product=CPMM"},
        "metrics": table,
        "descriptive_differences": comparisons,
        "integrity": {"all_sha256_and_metadata_rows_match_manifest": True, "qc_totals_match": True, "slot_coverage_exact": True, "transaction_counts_reconcile_per_slot": True, "unique_signatures": len(signatures), "data_source": "saved local Parquet only; no RPC/CAR calls", "manifest_sha256": sha256_file(manifest_path)},
        "limitations": ["Only 128 requested slots per side: descriptive engineering result; no causal estimate", "Decoded CPMM instruction candidates are not all network DEX swaps and not sandwich labels", "Index-absent slots should not be interpreted as proven network downtime without independent evidence", "All recorded transactions are counted, including vote and failed transactions; a separate filtered outcome requires a new definition"],
    }
    return table, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True, help="Saved existing M2-01 e1064 256-slot run directory")
    parser.add_argument("--out-dir", type=Path, required=True, help="Directory for small CSV and JSON reports")
    args = parser.parse_args()
    table, report = compare(args.run_dir)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.out_dir / "alpenglow_pre_post.csv"
    json_path = args.out_dir / "alpenglow_pre_post.json"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(TABLE_FIELDS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print("Validated saved 256-slot pilot: 256 slots / 244 present / 12 index-absent / 173485 tx / 60986 candidate instructions / 176 decoded CPMM instructions")
    for row in table:
        print(f"{row['side']}: produced_blocks={row['produced_blocks']}, tx={row['transactions']}, decoded_cpmm={row['decoded_cpmm_instructions']}, tx_per_block={row['transactions_per_produced_block']}")
    print(f"CSV : {csv_path}\nJSON: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
