#!/usr/bin/env python3
"""Reproduce offline vote/non-vote feasibility checks for the e1064 pilot.

Reads only an existing run's manifest, QC JSON, and Parquet files. It never
calls RPC/CAR, collects data, or invokes HPC. All paths in emitted evidence are
repository-relative so tracked checksums work after clone.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

BOUNDARY = 459_653_000
START = BOUNDARY - 128
END = BOUNDARY + 128
VOTE_PROGRAM_ID = "Vote111111111111111111111111111111111111111"
# Legacy VoteInstruction enum variants for Tower consensus votes.
LEGACY_TOWER_VOTE_DISCRIMINANTS = {2, 6, 8, 9, 12, 13, 14, 15}
KNOWN_VOTE_DISCRIMINANTS = set(range(20))
ADMIN_OR_NONCONSENSUS_DISCRIMINANTS = KNOWN_VOTE_DISCRIMINANTS - LEGACY_TOWER_VOTE_DISCRIMINANTS
BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
BASE58_DIGIT = {char: i for i, char in enumerate(BASE58_ALPHABET)}
DEFAULT_RUN = Path("research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=20261113T163855900320Z")
PACKAGE_REL = Path("research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition")
PARQUETS = ("slots", "transactions", "instructions", "swaps", "errors")
EXPECTED_QC = {
    "slot_count_requested": 256,
    "slot_count_processed": 256,
    "present_block_count": 244,
    "skipped_slot_count": 12,
    "fetch_error_count": 0,
    "transaction_count": 173_485,
    "instruction_count": 680_831,
    "registered_pool_or_curve_instruction_count": 60_986,
    "decoded_swap_count": 176,
    "parse_or_qc_error_count": 0,
    "duplicate_signature_count": 0,
}
SUMMARY_COLUMNS = [
    "side", "requested_slots", "produced_blocks", "index_absent_slots", "fetch_error_slots",
    "raw_transactions", "legacy_vote_transactions", "non_vote_transactions", "unclassified_transactions",
    "successful_vote", "failed_vote", "successful_non_vote", "failed_non_vote",
    "successful_unclassified", "failed_unclassified", "non_vote_failure_rate_percent",
    "raw_tx_per_produced_block_mean", "raw_tx_per_produced_block_median",
    "vote_tx_per_produced_block_mean", "vote_tx_per_produced_block_median",
    "non_vote_tx_per_produced_block_mean", "non_vote_tx_per_produced_block_median",
    "unclassified_tx_per_produced_block_mean", "non_vote_tx_per_requested_slot",
    "mixed_vote_tx_with_other_top_level_program", "vote_tx_with_multiple_outer_instructions",
    "vote_tx_with_inner_instructions", "admin_only_vote_program_transactions",
]
SLOT_COLUMNS = [
    "side", "slot", "block_status", "transactions", "legacy_vote_transactions",
    "non_vote_transactions", "unclassified_transactions", "successful_vote", "failed_vote",
    "successful_non_vote", "failed_non_vote", "successful_unclassified", "failed_unclassified",
    "mixed_vote_tx_with_other_top_level_program", "failed_non_vote_error_categories_json",
]
ERROR_COLUMNS = ["side", "transaction_group", "error_category", "failed_count", "share_within_group_percent"]


def find_repo_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists() and (candidate / "PROJECT_BRIEF.md").is_file():
            return candidate.resolve()
    raise RuntimeError(f"Cannot find repository root above {start}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative_path(path: Path, repo_root: Path) -> str:
    return path.resolve().relative_to(repo_root.resolve()).as_posix()


def load_rows(path: Path, columns: list[str]):
    parquet = pq.ParquetFile(path)
    missing = set(columns) - set(parquet.schema_arrow.names)
    if missing:
        raise ValueError(f"{path.name}: missing columns {sorted(missing)}")
    for batch in parquet.iter_batches(batch_size=16_384, columns=columns):
        yield from batch.to_pylist()


def side_for(slot: int) -> str:
    if not START <= slot < END:
        raise ValueError(f"Slot outside the supplied 256-slot pilot: {slot}")
    return "pre" if slot < BOUNDARY else "post"


def decode_base58(value: str | None) -> bytes:
    if not value:
        return b""
    number = 0
    for char in value:
        if char not in BASE58_DIGIT:
            raise ValueError(f"Invalid base58 instruction data {value!r}")
        number = number * 58 + BASE58_DIGIT[char]
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    zeros = len(value) - len(value.lstrip("1"))
    return b"\x00" * zeros + body


def error_category(raw: str | None) -> str:
    if not raw or raw.strip() in {"", "null"}:
        return "MISSING_ERROR_VALUE"
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return "UNPARSEABLE_ERROR_JSON"
    if value is None:
        return "MISSING_ERROR_VALUE"
    if isinstance(value, str):
        return value
    if not isinstance(value, dict) or len(value) != 1:
        return "OTHER_ERROR_SHAPE"
    outer, detail = next(iter(value.items()))
    if outer == "InstructionError" and isinstance(detail, list) and len(detail) >= 2:
        inner = detail[1]
        if isinstance(inner, dict) and len(inner) == 1:
            name, code = next(iter(inner.items()))
            if name == "Custom":
                return f"InstructionError/Custom({code})"
            return f"InstructionError/{name}"
        if isinstance(inner, str):
            return f"InstructionError/{inner}"
        return "InstructionError/Other"
    return str(outer)


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def round_value(value: Any, digits: int = 8) -> Any:
    return round(value, digits) if isinstance(value, float) else value


def analyze(repo_root: Path, run_dir: Path, reference_json: Path | None) -> dict[str, Any]:
    manifest_path = run_dir / "manifest.json"
    qc_path = run_dir / "qc.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    qc = json.loads(qc_path.read_text(encoding="utf-8-sig"))
    bounds = manifest.get("slot_range", {})
    if int(manifest.get("epoch", -1)) != 1064 or int(qc.get("epoch", -1)) != 1064:
        raise ValueError("Expected the e1064 pilot")
    if (int(bounds.get("start_inclusive", -1)), int(bounds.get("end_inclusive", -1)), int(bounds.get("slot_count", -1))) != (START, END - 1, 256):
        raise ValueError("Manifest range does not match the supplied pilot")
    if qc.get("status") != "complete" or qc.get("slots_index_getBlocks_match") is not True:
        raise ValueError("Saved source QC is not complete")

    files: dict[str, Path] = {}
    input_files: list[dict[str, Any]] = [
        {"path": relative_path(manifest_path, repo_root), "sha256": sha256(manifest_path)},
        {"path": relative_path(qc_path, repo_root), "sha256": sha256(qc_path)},
    ]
    parquet_evidence: dict[str, Any] = {}
    for name in PARQUETS:
        record = manifest["parquet"][name]
        path = (run_dir / record["path"]).resolve()
        parquet = pq.ParquetFile(path)
        row_count = int(parquet.metadata.num_rows)
        digest = sha256(path)
        if row_count != int(record["rows"]) or digest.lower() != str(record["sha256"]).lower():
            raise ValueError(f"Parquet manifest mismatch for {name}")
        files[name] = path
        metadata = parquet.schema_arrow.metadata or {}
        version = metadata.get(b"schema_version", b"").decode("ascii", "replace")
        parquet_evidence[name] = {
            "path": relative_path(path, repo_root),
            "rows": row_count,
            "sha256": digest,
            "schema_version": version,
            "columns": parquet.schema_arrow.names,
        }
        input_files.append({"path": relative_path(path, repo_root), "sha256": digest})

    pipeline_dir = repo_root / "research/solana/pipeline"
    schema_path = pipeline_dir / "schemas.py"
    run_pilot_path = pipeline_dir / "run_pilot.py"
    schema_source = schema_path.read_text(encoding="utf-8")
    version_match = re.search(r'^SCHEMA_VERSION\s*=\s*["\']([^"\']+)["\']', schema_source, re.M)
    if not version_match:
        raise ValueError("Could not read SCHEMA_VERSION from current schemas.py")
    current_schema_version = version_match.group(1)
    source_hashes = [
        {"path": relative_path(schema_path, repo_root), "sha256": sha256(schema_path)},
        {"path": relative_path(run_pilot_path, repo_root), "sha256": sha256(run_pilot_path)},
    ]
    input_files.extend(source_hashes)

    tx_columns = set(parquet_evidence["transactions"]["columns"])
    instruction_columns = set(parquet_evidence["instructions"]["columns"])
    slots_columns = set(parquet_evidence["slots"]["columns"])
    required_fields = {
        "transactions": {name: name in tx_columns for name in ("transaction_status", "transaction_error_json", "program_ids_json", "outer_instruction_count", "inner_instruction_count")},
        "instructions": {name: name in instruction_columns for name in ("instruction_level", "program_id", "data_base58")},
        "slots": {name: name in slots_columns for name in ("slot", "block_status", "transaction_count", "successful_transaction_count", "failed_transaction_count")},
    }
    if not all(all(table.values()) for table in required_fields.values()):
        raise ValueError(f"Required field compatibility check failed: {required_fields}")
    stored_schema_versions = sorted({item["schema_version"] for item in parquet_evidence.values()})

    slot_rows: dict[int, dict[str, Any]] = {}
    for row in load_rows(files["slots"], ["slot", "block_status", "transaction_count", "successful_transaction_count", "failed_transaction_count", "fetch_error"]):
        slot = int(row["slot"])
        if slot in slot_rows:
            raise ValueError(f"Duplicate slot row {slot}")
        status = row["block_status"]
        if status not in {"present", "skipped", "fetch_error"}:
            raise ValueError(f"Unexpected block status at {slot}: {status}")
        slot_rows[slot] = {
            "side": side_for(slot), "status": status,
            "reported_tx": int(row["transaction_count"] or 0) if status == "present" else None,
            "reported_success": int(row["successful_transaction_count"] or 0) if status == "present" else None,
            "reported_failed": int(row["failed_transaction_count"] or 0) if status == "present" else None,
            "fetch_error": row["fetch_error"],
        }
    if set(slot_rows) != set(range(START, END)):
        raise ValueError("Slot rows do not cover each requested slot exactly once")

    transactions: dict[tuple[int, int], dict[str, Any]] = {}
    seen_signatures: set[str] = set()
    tx_indices: dict[int, set[int]] = defaultdict(set)
    tx_status_by_slot: dict[int, Counter] = defaultdict(Counter)
    for row in load_rows(files["transactions"], ["slot", "tx_index", "signature", "transaction_status", "transaction_error_json", "program_ids_json", "outer_instruction_count", "inner_instruction_count"]):
        slot, index = int(row["slot"]), int(row["tx_index"])
        key = (slot, index)
        if key in transactions:
            raise ValueError(f"Duplicate transaction index {key}")
        signature = row["signature"]
        if not signature or signature in seen_signatures:
            raise ValueError(f"Missing/duplicate transaction signature at {key}")
        seen_signatures.add(signature)
        status = row["transaction_status"]
        if status not in {"success", "failed", "unknown"}:
            raise ValueError(f"Unexpected transaction status {status!r} at {key}")
        error_json = row["transaction_error_json"]
        if status == "success" and error_json not in {None, "", "null"}:
            raise ValueError(f"Successful transaction has non-null error at {key}")
        if status == "failed" and error_json in {None, "", "null"}:
            raise ValueError(f"Failed transaction has no error payload at {key}")
        program_ids = json.loads(row["program_ids_json"] or "[]")
        if not isinstance(program_ids, list):
            raise ValueError(f"Bad program_ids_json at {key}")
        transactions[key] = {
            "side": side_for(slot), "status": status, "error_json": error_json,
            "program_ids": program_ids,
            "outer_count": int(row["outer_instruction_count"] or 0),
            "inner_count": int(row["inner_instruction_count"] or 0),
        }
        tx_indices[slot].add(index)
        tx_status_by_slot[slot][status] += 1

    vote_instructions: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    outer_programs: dict[tuple[int, int], Counter] = defaultdict(Counter)
    instruction_counts: dict[tuple[int, int], Counter] = defaultdict(Counter)
    vote_variant_counts: Counter = Counter()
    instruction_level_counts: Counter = Counter()
    vote_instruction_rows = 0
    instruction_row_count = 0
    for row in load_rows(files["instructions"], ["slot", "tx_index", "instruction_level", "program_id", "data_base58"]):
        instruction_row_count += 1
        slot, index = int(row["slot"]), int(row["tx_index"])
        key = (slot, index)
        if key not in transactions:
            raise ValueError(f"Orphan instruction row at {key}")
        level = row["instruction_level"]
        if level not in {"outer", "inner"}:
            raise ValueError(f"Unexpected instruction level at {key}: {level}")
        instruction_counts[key][level] += 1
        if level == "outer":
            outer_programs[key][row["program_id"]] += 1
        if row["program_id"] != VOTE_PROGRAM_ID:
            continue
        vote_instruction_rows += 1
        raw = decode_base58(row["data_base58"])
        discriminant = int.from_bytes(raw[:4], "little") if len(raw) >= 4 else None
        side = transactions[key]["side"]
        vote_variant_counts[(side, level, discriminant)] += 1
        instruction_level_counts[(side, level)] += 1
        vote_instructions[key].append({"level": level, "discriminant": discriminant})

    if instruction_row_count != parquet_evidence["instructions"]["rows"]:
        raise ValueError("Instruction scan row count disagrees with Parquet metadata")
    for key, tx in transactions.items():
        levels = instruction_counts[key]
        if levels["outer"] != tx["outer_count"] or levels["inner"] != tx["inner_count"]:
            raise ValueError(f"Instruction counts disagree for transaction {key}")
        has_vote_program_id = VOTE_PROGRAM_ID in tx["program_ids"]
        if has_vote_program_id != bool(vote_instructions[key]):
            raise ValueError(f"program_ids_json disagrees with instruction rows for {key}")

    classifications: dict[tuple[int, int], str] = {}
    mixed_vote_tx: set[tuple[int, int]] = set()
    multi_outer_vote_tx: set[tuple[int, int]] = set()
    inner_vote_tx: set[tuple[int, int]] = set()
    admin_only_vote_program_tx: set[tuple[int, int]] = set()
    unknown_vote_tx: set[tuple[int, int]] = set()
    legacy_vote_bearing_tx: set[tuple[int, int]] = set()
    for key, tx in transactions.items():
        instructions = vote_instructions[key]
        outer_legacy = any(ix["level"] == "outer" and ix["discriminant"] in LEGACY_TOWER_VOTE_DISCRIMINANTS for ix in instructions)
        inner_legacy = any(ix["level"] == "inner" and ix["discriminant"] in LEGACY_TOWER_VOTE_DISCRIMINANTS for ix in instructions)
        unknown = any(ix["discriminant"] not in KNOWN_VOTE_DISCRIMINANTS for ix in instructions)
        if outer_legacy:
            legacy_vote_bearing_tx.add(key)
        if unknown:
            unknown_vote_tx.add(key)
        if inner_legacy:
            inner_vote_tx.add(key)
        if outer_legacy and (outer_programs[key] - Counter({VOTE_PROGRAM_ID: outer_programs[key][VOTE_PROGRAM_ID]})):
            mixed_vote_tx.add(key)
        if outer_legacy and tx["outer_count"] > 1:
            multi_outer_vote_tx.add(key)
        other_known = any(ix["discriminant"] in ADMIN_OR_NONCONSENSUS_DISCRIMINANTS for ix in instructions)
        if other_known and not outer_legacy and not inner_legacy:
            admin_only_vote_program_tx.add(key)
        # Unknown discriminants and inner-only legacy vote invocations are held out of the binary split.
        if unknown or (inner_legacy and not outer_legacy):
            classifications[key] = "unclassified"
        elif outer_legacy:
            classifications[key] = "vote"
        else:
            classifications[key] = "non_vote"

    metrics_by_slot: dict[int, Counter] = defaultdict(Counter)
    error_counts: Counter = Counter()
    side_counts: dict[str, Counter] = {"pre": Counter(), "post": Counter()}
    for key, tx in transactions.items():
        slot, _ = key
        group = classifications[key]
        status = tx["status"]
        metrics_by_slot[slot][group] += 1
        metrics_by_slot[slot][f"{status}_{group}"] += 1
        side_counts[tx["side"]][group] += 1
        side_counts[tx["side"]][f"{status}_{group}"] += 1
        if status == "failed":
            category = error_category(tx["error_json"])
            error_counts[(tx["side"], group, category)] += 1
            metrics_by_slot[slot][f"error:{category}"] += 1
    if any(tx["status"] == "unknown" for tx in transactions.values()):
        raise ValueError("Unknown transaction status found")

    produced_slots = [slot for slot, row in slot_rows.items() if row["status"] == "present"]
    for slot, row in slot_rows.items():
        actual_status = tx_status_by_slot[slot]
        actual_tx = sum(actual_status.values())
        if row["status"] != "present" and actual_tx:
            raise ValueError(f"Transactions in non-produced slot {slot}")
        if row["status"] == "present":
            if actual_tx != row["reported_tx"]:
                raise ValueError(f"Transaction count mismatch at slot {slot}")
            if actual_status["success"] != row["reported_success"] or actual_status["failed"] != row["reported_failed"]:
                raise ValueError(f"Success/failure totals mismatch at slot {slot}")
            if tx_indices[slot] != set(range(row["reported_tx"])):
                raise ValueError(f"Transaction indexes not contiguous at slot {slot}")
            partition = metrics_by_slot[slot]
            if sum(partition[group] for group in ("vote", "non_vote", "unclassified")) != actual_tx:
                raise ValueError(f"Vote/non-vote/unclassified partition mismatch at slot {slot}")

    observed_qc = {
        "slot_count_requested": len(slot_rows),
        "slot_count_processed": len(slot_rows),
        "present_block_count": sum(row["status"] == "present" for row in slot_rows.values()),
        "skipped_slot_count": sum(row["status"] == "skipped" for row in slot_rows.values()),
        "fetch_error_count": sum(row["status"] == "fetch_error" for row in slot_rows.values()),
        "transaction_count": len(transactions),
        "instruction_count": instruction_row_count,
        "registered_pool_or_curve_instruction_count": parquet_evidence["swaps"]["rows"],
        "decoded_swap_count": int(qc["decoded_swap_count"]),
        "parse_or_qc_error_count": int(qc["parse_or_qc_error_count"]),
        "duplicate_signature_count": len(transactions) - len(seen_signatures),
    }
    for field, expected in EXPECTED_QC.items():
        if observed_qc[field] != expected or int(qc.get(field, -1)) != expected:
            raise ValueError(f"QC mismatch {field}: observed={observed_qc[field]}, qc.json={qc.get(field)}, expected={expected}")
    if qc.get("signature_unique") is not True or qc.get("parquet_files_re_readable") is not True:
        raise ValueError("Source QC does not certify unique signatures and readable Parquet files")

    summaries: dict[str, dict[str, Any]] = {}
    for side in ("pre", "post"):
        requested = sum(row["side"] == side for row in slot_rows.values())
        side_produced = [slot for slot in produced_slots if slot_rows[slot]["side"] == side]
        absent = sum(row["side"] == side and row["status"] == "skipped" for row in slot_rows.values())
        fetch_errors = sum(row["side"] == side and row["status"] == "fetch_error" for row in slot_rows.values())
        c = side_counts[side]
        total = sum(c[name] for name in ("vote", "non_vote", "unclassified"))
        failure_denominator = c["success_non_vote"] + c["failed_non_vote"]
        metrics = {
            "side": side, "requested_slots": requested, "produced_blocks": len(side_produced),
            "index_absent_slots": absent, "fetch_error_slots": fetch_errors,
            "raw_transactions": total, "legacy_vote_transactions": c["vote"],
            "non_vote_transactions": c["non_vote"], "unclassified_transactions": c["unclassified"],
            "successful_vote": c["success_vote"], "failed_vote": c["failed_vote"],
            "successful_non_vote": c["success_non_vote"], "failed_non_vote": c["failed_non_vote"],
            "successful_unclassified": c["success_unclassified"], "failed_unclassified": c["failed_unclassified"],
            "non_vote_failure_rate_percent": (c["failed_non_vote"] / failure_denominator * 100) if failure_denominator else None,
            "raw_tx_per_produced_block_mean": total / len(side_produced),
            "raw_tx_per_produced_block_median": statistics.median(slot_rows[slot]["reported_tx"] for slot in side_produced),
            "vote_tx_per_produced_block_mean": c["vote"] / len(side_produced),
            "vote_tx_per_produced_block_median": statistics.median(metrics_by_slot[slot]["vote"] for slot in side_produced),
            "non_vote_tx_per_produced_block_mean": c["non_vote"] / len(side_produced),
            "non_vote_tx_per_produced_block_median": statistics.median(metrics_by_slot[slot]["non_vote"] for slot in side_produced),
            "unclassified_tx_per_produced_block_mean": c["unclassified"] / len(side_produced),
            "non_vote_tx_per_requested_slot": c["non_vote"] / requested,
            "mixed_vote_tx_with_other_top_level_program": sum(key in mixed_vote_tx and transactions[key]["side"] == side for key in mixed_vote_tx),
            "vote_tx_with_multiple_outer_instructions": sum(key in multi_outer_vote_tx and transactions[key]["side"] == side for key in multi_outer_vote_tx),
            "vote_tx_with_inner_instructions": sum(key in inner_vote_tx and transactions[key]["side"] == side for key in inner_vote_tx),
            "admin_only_vote_program_transactions": sum(key in admin_only_vote_program_tx and transactions[key]["side"] == side for key in admin_only_vote_program_tx),
        }
        summaries[side] = {key: round_value(val) for key, val in metrics.items()}

    by_slot: list[dict[str, Any]] = []
    for slot in range(START, END):
        row = slot_rows[slot]
        present = row["status"] == "present"
        counts = metrics_by_slot[slot]
        by_slot.append({
            "side": row["side"], "slot": slot, "block_status": row["status"],
            "transactions": row["reported_tx"] if present else "",
            "legacy_vote_transactions": counts["vote"] if present else "",
            "non_vote_transactions": counts["non_vote"] if present else "",
            "unclassified_transactions": counts["unclassified"] if present else "",
            "successful_vote": counts["success_vote"] if present else "",
            "failed_vote": counts["failed_vote"] if present else "",
            "successful_non_vote": counts["success_non_vote"] if present else "",
            "failed_non_vote": counts["failed_non_vote"] if present else "",
            "successful_unclassified": counts["success_unclassified"] if present else "",
            "failed_unclassified": counts["failed_unclassified"] if present else "",
            "mixed_vote_tx_with_other_top_level_program": sum(key[0] == slot and key in mixed_vote_tx for key in mixed_vote_tx) if present else "",
            "failed_non_vote_error_categories_json": json.dumps({key[6:]: val for key, val in counts.items() if key.startswith("error:")}, sort_keys=True, separators=(",", ":")) if present else "",
        })

    error_rows: list[dict[str, Any]] = []
    error_distribution: dict[str, dict[str, dict[str, int]]] = {"pre": {}, "post": {}}
    for side in ("pre", "post"):
        for group in ("vote", "non_vote", "unclassified"):
            group_total = side_counts[side][f"failed_{group}"]
            category_counts = {category: count for (s, g, category), count in error_counts.items() if s == side and g == group}
            error_distribution[side][group] = dict(sorted(category_counts.items()))
            for category, count in sorted(category_counts.items(), key=lambda item: (-item[1], item[0])):
                error_rows.append({
                    "side": side, "transaction_group": group, "error_category": category,
                    "failed_count": count,
                    "share_within_group_percent": round(count / group_total * 100, 6) if group_total else 0.0,
                })
            if sum(category_counts.values()) != group_total:
                raise ValueError(f"Error categories do not reconcile with failed {group} transactions for {side}")

    block_metrics = {
        slot: {
            "slot": slot,
            "raw": row["reported_tx"],
            "vote": metrics_by_slot[slot]["vote"],
            "non_vote": metrics_by_slot[slot]["non_vote"],
            "unclassified": metrics_by_slot[slot]["unclassified"],
            "failed_non_vote": metrics_by_slot[slot]["failed_non_vote"],
            "failed_non_vote_errors": {key[6:]: val for key, val in metrics_by_slot[slot].items() if key.startswith("error:")},
        }
        for slot, row in slot_rows.items() if row["status"] == "present"
    }

    def describe_blocks(side: str) -> dict[str, Any]:
        rows = [block_metrics[slot] for slot in produced_slots if slot_rows[slot]["side"] == side]
        raw_values = [float(row["raw"]) for row in rows]
        vote_values = [float(row["vote"]) for row in rows]
        non_vote_values = [float(row["non_vote"]) for row in rows]
        top_raw = sorted(rows, key=lambda row: (-row["raw"], row["slot"]))[:5]
        top_failed = sorted(rows, key=lambda row: (-row["failed_non_vote"], row["slot"]))[:5]
        k = max(1, math.ceil(len(rows) * 0.05))
        raw_sorted = sorted(raw_values)
        trimmed = raw_sorted[:-k] if len(raw_sorted) > k else raw_sorted
        failed_total = sum(row["failed_non_vote"] for row in rows)
        return {
            "produced_blocks": len(rows),
            "raw_tx_per_block": {"mean": round(statistics.mean(raw_values), 8), "median": round(statistics.median(raw_values), 8), "min": min(raw_values), "p10": round(percentile(raw_values, .10), 8), "p90": round(percentile(raw_values, .90), 8), "max": max(raw_values), "top_5_percent_trimmed_mean": round(statistics.mean(trimmed), 8)},
            "vote_tx_per_block_mean": round(statistics.mean(vote_values), 8),
            "non_vote_tx_per_block_mean": round(statistics.mean(non_vote_values), 8),
            "largest_raw_blocks": [{key: row[key] for key in ("slot", "raw", "vote", "non_vote", "failed_non_vote")} for row in top_raw],
            "largest_non_vote_failure_blocks": [
                {"slot": row["slot"], "failed_non_vote": row["failed_non_vote"], "share_of_side_failed_non_vote_percent": round(row["failed_non_vote"] / failed_total * 100, 5) if failed_total else 0, "error_categories": row["failed_non_vote_errors"]}
                for row in top_failed
            ],
            "top_5_failure_blocks_share_percent": round(sum(row["failed_non_vote"] for row in top_failed) / failed_total * 100, 5) if failed_total else 0,
        }

    influence = {side: describe_blocks(side) for side in ("pre", "post")}

    def raw_mean_excluding_top(side: str, k: int) -> float:
        values = sorted((block_metrics[slot]["raw"] for slot in produced_slots if slot_rows[slot]["side"] == side), reverse=True)
        kept = values[k:]
        return sum(kept) / len(kept)

    sensitivity = {}
    for k in (0, 1, 5):
        pre_mean = summaries["pre"]["raw_tx_per_produced_block_mean"] if k == 0 else raw_mean_excluding_top("pre", k)
        post_mean = summaries["post"]["raw_tx_per_produced_block_mean"] if k == 0 else raw_mean_excluding_top("post", k)
        sensitivity[f"remove_top_{k}_raw_blocks_per_side" if k else "all_blocks"] = {
            "pre_raw_mean": round(pre_mean, 8), "post_raw_mean": round(post_mean, 8),
            "pre_minus_post": round(pre_mean - post_mean, 8), "direction_pre_greater_than_post": pre_mean > post_mean,
        }

    vote_variant_report = {
        f"{side}:{level}:{variant if variant is not None else 'short_data'}": count
        for (side, level, variant), count in sorted(vote_variant_counts.items(), key=lambda item: (item[0][0], item[0][1], str(item[0][2])))
    }
    unknown_instructions = sum(count for (_, _, variant), count in vote_variant_counts.items() if variant not in KNOWN_VOTE_DISCRIMINANTS)
    inner_only_legacy_vote = sum(key in inner_vote_tx and key not in legacy_vote_bearing_tx for key in inner_vote_tx)

    reference_check: dict[str, Any] = {"provided": reference_json is not None, "matched": None}
    if reference_json is not None:
        ref = json.loads(reference_json.read_text(encoding="utf-8-sig"))
        ref_rows = {row["side"]: row for row in ref["metrics"]}
        reference_check["path"] = relative_path(reference_json, repo_root)
        reference_check["sha256"] = sha256(reference_json)
        reference_check["comparisons"] = {}
        for side in ("pre", "post"):
            source_row = ref_rows[side]
            current = summaries[side]
            pairs = {
                "raw_transactions": (current["raw_transactions"], int(source_row["transactions"])),
                "produced_blocks": (current["produced_blocks"], int(source_row["produced_blocks"])),
                "successful_transactions": (current["successful_vote"] + current["successful_non_vote"] + current["successful_unclassified"], int(source_row["successful_transactions"])),
                "failed_transactions": (current["failed_vote"] + current["failed_non_vote"] + current["failed_unclassified"], int(source_row["failed_transactions"])),
                "raw_mean": (current["raw_tx_per_produced_block_mean"], float(source_row["transactions_per_produced_block"])),
                "raw_median": (current["raw_tx_per_produced_block_median"], float(source_row["median_transactions_per_produced_block"])),
            }
            reference_check["comparisons"][side] = {name: {"current": left, "reference": right, "match": abs(left-right) < 1e-7 if isinstance(left, float) else left == right} for name, (left, right) in pairs.items()}
        reference_check["matched"] = all(entry["match"] for side in reference_check["comparisons"].values() for entry in side.values())
        if not reference_check["matched"]:
            raise ValueError("Fresh raw totals do not match the existing independent aggregate report")

    report = {
        "title": "Alpenglow pilot vote/non-vote feasibility audit",
        "scope": {
            "epoch": 1064, "slot_start_inclusive": START, "handoff_boundary_supplied_by_user": BOUNDARY, "slot_end_exclusive": END,
            "denominators": {"produced_block": "for per-produced-block metrics", "requested_slot": "128 slots per side, with skipped slots retained in this denominator"},
            "data_source": "Existing local Parquet only; no RPC/CAR, collection pipeline, or HPC.",
            "boundary_approved_or_independently_verified": False,
        },
        "classification": {
            "vote_program_id": VOTE_PROGRAM_ID,
            "legacy_tower_vote_discriminants_u32_le": sorted(LEGACY_TOWER_VOTE_DISCRIMINANTS),
            "primary_rule": "vote = at least one top-level Vote Program instruction with a legacy Tower-vote discriminant; non_vote = no such instruction and no unclassifiable Vote Program instruction; unclassified = unknown/short Vote Program data or a legacy vote instruction observed only at inner level.",
            "mixed_transaction_rule": "A vote-bearing transaction can contain other top-level programs. Such transactions remain in the vote-bearing bucket for the primary decomposition and are separately counted; use the mixed-transaction sensitivity and slot CSV to interpret them.",
            "other_vote_program_variants": "Known non-consensus/account-management variants are not counted as Tower votes; their instructions and transactions are reported separately.",
            "all_failed_transactions_included": True,
            "vote_instruction_rows_by_side_level_variant": vote_variant_report,
            "vote_instruction_rows_by_level": {f"{side}:{level}": count for (side, level), count in sorted(instruction_level_counts.items())},
            "unknown_vote_instruction_rows": unknown_instructions,
            "unclassified_transactions": {side: summaries[side]["unclassified_transactions"] for side in ("pre", "post")},
            "legacy_vote_instruction_bearing_transactions": {side: sum(key in legacy_vote_bearing_tx and transactions[key]["side"] == side for key in legacy_vote_bearing_tx) for side in ("pre", "post")},
            "mixed_transactions": {side: {"vote_with_non_vote_top_level_program": sum(key in mixed_vote_tx and transactions[key]["side"] == side for key in mixed_vote_tx), "vote_with_multiple_outer_instructions": sum(key in multi_outer_vote_tx and transactions[key]["side"] == side for key in multi_outer_vote_tx), "vote_with_any_inner_instruction": sum(key in inner_vote_tx and transactions[key]["side"] == side for key in inner_vote_tx), "inner_only_legacy_vote_unclassified": sum(key in inner_vote_tx and key not in legacy_vote_bearing_tx and transactions[key]["side"] == side for key in inner_vote_tx)} for side in ("pre", "post")},
            "admin_only_vote_program_transactions": {side: summaries[side]["admin_only_vote_program_transactions"] for side in ("pre", "post")},
            "sources": ["https://solana.com/docs/rpc/json-structures", "https://github.com/anza-xyz/solana-sdk/blob/master/vote-interface/src/instruction.rs"],
        },
        "results": {"pre": summaries["pre"], "post": summaries["post"]},
        "decomposition": {
            "raw_transactions_per_produced_block_pre_minus_post": round(summaries["pre"]["raw_tx_per_produced_block_mean"] - summaries["post"]["raw_tx_per_produced_block_mean"], 8),
            "vote_transactions_per_produced_block_pre_minus_post": round(summaries["pre"]["vote_tx_per_produced_block_mean"] - summaries["post"]["vote_tx_per_produced_block_mean"], 8),
            "non_vote_transactions_per_produced_block_pre_minus_post": round(summaries["pre"]["non_vote_tx_per_produced_block_mean"] - summaries["post"]["non_vote_tx_per_produced_block_mean"], 8),
            "vote_component_share_of_net_raw_drop_percent": round((summaries["pre"]["vote_tx_per_produced_block_mean"] - summaries["post"]["vote_tx_per_produced_block_mean"]) / (summaries["pre"]["raw_tx_per_produced_block_mean"] - summaries["post"]["raw_tx_per_produced_block_mean"]) * 100, 6),
            "non_vote_change_percent": round((summaries["post"]["non_vote_tx_per_produced_block_mean"] / summaries["pre"]["non_vote_tx_per_produced_block_mean"] - 1) * 100, 6),
            "raw_change_percent": round((summaries["post"]["raw_tx_per_produced_block_mean"] / summaries["pre"]["raw_tx_per_produced_block_mean"] - 1) * 100, 6),
            "arithmetic_reconciles": all(abs(summaries[s]["legacy_vote_transactions"] + summaries[s]["non_vote_transactions"] + summaries[s]["unclassified_transactions"] - summaries[s]["raw_transactions"]) == 0 for s in ("pre", "post")),
        },
        "error_categories": {
            "failed_transaction_error_json_is_present": True,
            "counts_by_side_and_group": error_distribution,
            "non_vote_failure_rate_denominator": "failed_non_vote / (successful_non_vote + failed_non_vote)",
            "non_vote_failure_rate_percent": {side: summaries[side]["non_vote_failure_rate_percent"] for side in ("pre", "post")},
            "custom_error_codes": "Numeric Custom codes are preserved as raw codes; they are not mapped to program-specific semantic names.",
        },
        "block_influence": {
            "distribution_by_side": influence,
            "raw_mean_sensitivity": sensitivity,
            "direction_robust_after_removing_one_or_five_largest_raw_blocks_per_side": all(sensitivity[key]["direction_pre_greater_than_post"] for key in ("remove_top_1_raw_blocks_per_side", "remove_top_5_raw_blocks_per_side")),
        },
        "schema_compatibility": {
            "current_schemas_py_version": current_schema_version,
            "stored_parquet_schema_versions": stored_schema_versions,
            "metadata_version_matches_current": stored_schema_versions == [current_schema_version],
            "transaction_parquet_has_is_vote_field": "is_vote" in tx_columns,
            "required_fields_present": required_fields,
            "source_hashes": source_hashes,
            "metadata_mutated": False,
        },
        "qc": {
            "source_qc_status": qc["status"], "expected_and_observed_totals": {key: {"expected": expected, "observed": observed_qc[key], "saved_qc": qc.get(key), "pass": expected == observed_qc[key] == int(qc.get(key, -1))} for key, expected in EXPECTED_QC.items()},
            "checks": {
                "all_five_parquet_rows_and_hashes_match_manifest": True,
                "slots_reconcile_to_transactions_per_block": True,
                "success_and_failure_reconcile_to_slot_rows": True,
                "transaction_indices_contiguous_per_block": True,
                "signatures_unique": len(seen_signatures) == len(transactions),
                "instruction_counts_reconcile_to_transaction_rows": True,
                "program_ids_json_matches_instruction_rows": True,
                "vote_nonvote_unclassified_reconciles_to_raw_per_block": True,
                "error_categories_reconcile_to_failed_transactions": True,
                "source_schema_fields_present": True,
                "schema_metadata_mismatch_recorded_without_editing_source": True,
                "existing_raw_aggregate_report_match": reference_check,
            },
            "input_files": input_files, "parquets": parquet_evidence,
        },
        "limitations": [
            "This is a descriptive 128-requested-slot-per-side pilot, not a causal estimate.",
            "Vote-instruction-bearing transactions may also contain other top-level instructions; these are counted separately and remain in the primary vote-bearing bucket. The result is not an Agave runtime simple-vote classification.",
            "The project stores no is_vote boolean in the transaction schema; instruction parsing is required.",
            "Legacy on-chain Tower vote instructions are measured, not off-chain Alpenglow consensus messages.",
            "The user-supplied handoff boundary is not independently verified or approved here; M2-01 and S-01 remain pending.",
            "Non-vote includes failed transactions and any recognized Vote Program management transactions; it is not a measure of successful economic activity or DEX demand.",
            "Custom transaction error codes are retained as numeric identifiers and are not decoded into program-specific semantic names.",
            f"Stored Parquets report schema {', '.join(stored_schema_versions)} while current schemas.py is {current_schema_version}. Required fields and row-level joins pass, but this is a provenance-version mismatch.",
            "No source metadata or raw block/Parquet file was modified.",
        ],
    }
    return {"summary": list(summaries.values()), "by_slot": by_slot, "errors": error_rows, "report": report, "input_files": input_files}


def make_markdown(report: dict[str, Any], repo_root: Path) -> str:
    pre, post = report["results"]["pre"], report["results"]["post"]
    decomp = report["decomposition"]
    blocks = report["block_influence"]
    pre_blocks = blocks["distribution_by_side"]["pre"]
    post_blocks = blocks["distribution_by_side"]["post"]
    pre_failed_top_slots = ", ".join(str(row["slot"]) for row in pre_blocks["largest_non_vote_failure_blocks"])
    post_failed_top_slots = ", ".join(str(row["slot"]) for row in post_blocks["largest_non_vote_failure_blocks"])
    errors = report["error_categories"]["counts_by_side_and_group"]
    error_lines = []
    for side in ("pre", "post"):
        for group in ("vote", "non_vote", "unclassified"):
            for category, count in sorted(errors[side][group].items(), key=lambda pair: (-pair[1], pair[0])):
                denom = report["results"][side][f"failed_{group}"]
                share = count / denom * 100 if denom else 0
                error_lines.append(f"| {side.upper()} | {group} | `{category}` | {count:,} | {share:.2f}% |")
    if not error_lines:
        error_lines = ["| — | — | No failed transactions | 0 | — |"]
    variant_table = []
    for label, count in report["classification"]["vote_instruction_rows_by_side_level_variant"].items():
        variant_table.append(f"| `{label}` | {count:,} |")
    if not variant_table:
        variant_table = ["| — | 0 |"]
    sensitivity_rows = []
    for key, row in blocks["raw_mean_sensitivity"].items():
        sensitivity_rows.append(f"| {key.replace('_', ' ')} | {row['pre_raw_mean']:.2f} | {row['post_raw_mean']:.2f} | {row['pre_minus_post']:.2f} | {'PASS' if row['direction_pre_greater_than_post'] else 'FAIL'} |")
    command = (
        'apptainer exec --bind "$PWD:/repo" --pwd /repo '
        "--env PYTHONDONTWRITEBYTECODE=1 --env TMPDIR=/repo/research/solana/data/tmp "
        '"$PWD/research/solana/environment/build/solmev.sif" '
        "python /repo/research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/alpenglow_vote_decomposition.py"
    )
    return f"""# Alpenglow vote/non-vote feasibility audit

## Result

Raw transactions per produced block declined from **{pre['raw_tx_per_produced_block_mean']:.2f}** to **{post['raw_tx_per_produced_block_mean']:.2f}** (PRE − POST **{decomp['raw_transactions_per_produced_block_pre_minus_post']:.2f}**, or −{abs(decomp['raw_change_percent']):.2f}%). Legacy vote-bearing transactions declined from **{pre['vote_tx_per_produced_block_mean']:.2f}** to **{post['vote_tx_per_produced_block_mean']:.2f}** per produced block. Non-vote transactions **increased** from **{pre['non_vote_tx_per_produced_block_mean']:.2f}** to **{post['non_vote_tx_per_produced_block_mean']:.2f}** (**+{abs(decomp['non_vote_transactions_per_produced_block_pre_minus_post']):.2f}/block; +{decomp['non_vote_change_percent']:.2f}%).

The arithmetic attributes **{decomp['vote_component_share_of_net_raw_drop_percent']:.2f}%** of the net raw-count decline to the vote-bearing component. This exceeds 100% because non-vote counts rose and offset part of the decrease. The result is descriptive; it does not establish that Alpenglow caused the change.

| Metric | PRE | POST |
|---|---:|---:|
| Requested slots | {pre['requested_slots']} | {post['requested_slots']} |
| Produced blocks | {pre['produced_blocks']} | {post['produced_blocks']} |
| Raw transactions | {pre['raw_transactions']:,} | {post['raw_transactions']:,} |
| Vote-bearing transactions | {pre['legacy_vote_transactions']:,} | {post['legacy_vote_transactions']:,} |
| Non-vote transactions | {pre['non_vote_transactions']:,} | {post['non_vote_transactions']:,} |
| Unclassified transactions | {pre['unclassified_transactions']:,} | {post['unclassified_transactions']:,} |
| Vote / produced block (mean) | {pre['vote_tx_per_produced_block_mean']:.2f} | {post['vote_tx_per_produced_block_mean']:.2f} |
| Non-vote / produced block (mean, median) | {pre['non_vote_tx_per_produced_block_mean']:.2f} ({pre['non_vote_tx_per_produced_block_median']:.1f}) | {post['non_vote_tx_per_produced_block_mean']:.2f} ({post['non_vote_tx_per_produced_block_median']:.1f}) |
| Non-vote / requested slot | {pre['non_vote_tx_per_requested_slot']:.2f} | {post['non_vote_tx_per_requested_slot']:.2f} |
| Non-vote failure rate | {pre['non_vote_failure_rate_percent']:.2f}% | {post['non_vote_failure_rate_percent']:.2f}% |

## Classification audit

`schemas.py` has no `is_vote` field. `run_pilot.py` writes outer/inner instruction rows (`instruction_level`, `program_id`, `data_base58`) and assembles `program_ids_json` from instruction program IDs. This audit decodes the first four bytes of Vote Program instruction data as a little-endian enum discriminant, and uses top-level legacy Tower-vote variants `{', '.join(map(str, LEGACY_TOWER_VOTE_DISCRIMINANTS))}`. The official SDK records these old vote variants as removed after Alpenglow and retains their enum wire indexes; RPC transaction structures expose message instructions and execution metadata ([RPC JSON](https://solana.com/docs/rpc/json-structures), [SDK VoteInstruction](https://github.com/anza-xyz/solana-sdk/blob/master/vote-interface/src/instruction.rs)).

| Vote Program instruction (side:level:discriminant) | Rows |
|---|---:|
{chr(10).join(variant_table)}

- Unknown/short-data Vote Program instruction rows: **{report['classification']['unknown_vote_instruction_rows']}**.
- Other recognized Vote Program variants/administrative-only transactions: {json.dumps(report['classification']['admin_only_vote_program_transactions'], sort_keys=True)}.
- Legacy vote instruction present only as an inner instruction: {report['classification']['mixed_transactions']['pre']['inner_only_legacy_vote_unclassified']} PRE; {report['classification']['mixed_transactions']['post']['inner_only_legacy_vote_unclassified']} POST.
- Transactions with a legacy top-level vote instruction plus another top-level program: {pre['mixed_vote_tx_with_other_top_level_program']} PRE; {post['mixed_vote_tx_with_other_top_level_program']} POST. Multi-outer and inner-instruction vote transaction counts are in the JSON and summary CSV.
- Primary partition is **vote-bearing instruction / non-vote / unclassified**. A mixed transaction remains vote-bearing for this primary split and is separately visible; therefore the metric is not equivalent to Agave's internal “simple vote transaction” flag.

## Failure categories and block influence

Failure categories come from `transaction_error_json`; categories are grouped by outer runtime error, with `InstructionError` refined by its inner error/custom code. Failed transactions remain included in raw totals.

| Side | Group | Error category | Failed count | Share of failed group |
|---|---|---|---:|---:|
{chr(10).join(error_lines)}

Non-vote failure rate is `failed_non_vote / (successful_non_vote + failed_non_vote)`. The by-slot CSV also carries failed non-vote error categories per produced block. The JSON includes the five blocks with the most raw transactions and the five with the most failed non-vote transactions per side.

Custom error numbers are preserved as raw program error codes; this audit does not map them to DEX/program-specific meanings. The five blocks with the largest non-vote failure counts contain **{pre_blocks['top_5_failure_blocks_share_percent']:.2f}%** of PRE non-vote failures (slots {pre_failed_top_slots}) and **{post_blocks['top_5_failure_blocks_share_percent']:.2f}%** of POST non-vote failures (slots {post_failed_top_slots}).

| Raw-mean sensitivity | PRE mean | POST mean | PRE − POST | Direction |
|---|---:|---:|---:|---|
{chr(10).join(sensitivity_rows)}

The raw mean remains higher PRE than POST after excluding the largest one and largest five raw-count blocks per side: **{blocks['direction_robust_after_removing_one_or_five_largest_raw_blocks_per_side']}**. Medians, percentiles, trimmed means and per-block detail are in the JSON/CSV.

## QC and schema compatibility

- Source QC: **{report['qc']['source_qc_status']}**; 256/256 requested slots, 244 produced blocks, 12 index-absent slots, 0 fetch errors; 173,485 transactions and 680,831 instructions.
- Manifest row counts and SHA-256 match all five Parquets. Per-slot transaction/status totals, contiguous indices, unique signatures, per-transaction instruction counts, and `program_ids_json`/instruction-table Vote Program presence all reconcile.
- **Partition check:** vote + non-vote + unclassified equals raw transactions in every produced block and each side.
- Parquet metadata is **{', '.join(report['schema_compatibility']['stored_parquet_schema_versions'])}**; current `schemas.py` is **{report['schema_compatibility']['current_schemas_py_version']}**. The fields used are present. Original metadata was not edited; this version mismatch remains a provenance limitation.
- The fresh raw aggregate matched the existing pilot report: **{report['qc']['checks']['existing_raw_aggregate_report_match']['matched']}**.

## Reproduction and checksums

The raw/derived dataset is intentionally excluded from Git. After clone, place the same saved run at `research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=20261113T163855900320Z`; verify its files with `research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/INPUT_SHA256SUMS.txt`. Then run from the existing E-backed `SolMEVBuilder` WSL distro:

```bash
{command}
```

The tracked evidence package checksums are repository-relative and can be checked immediately after clone, from the repository root: `sha256sum -c research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/SHA256SUMS.txt`. `INPUT_SHA256SUMS.txt` works after the ignored source run is restored. No CAR/block/Parquet data is included in the tracked evidence folder.

## Research status and limitations

This measures legacy on-chain vote instructions, not off-chain Alpenglow consensus messages. The pilot uses the supplied handoff slot and 128-slot widths; it does not independently verify the protocol transition, approve the outcome/estimand/window, establish causality, or establish full Tier A. The non-vote group includes failed transactions and any known Vote Program management instructions. M2-01 and S-01 remain **Chờ kiểm chứng**; both M2-01 DoDs remain unchanged.
"""


def write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_outputs(result: dict[str, Any], repo_root: Path, package_dir: Path) -> None:
    package_dir.mkdir(parents=True, exist_ok=True)
    report = result["report"]
    report_path = package_dir / "alpenglow_vote_nonvote.json"
    markdown_path = package_dir / "alpenglow_vote_nonvote.md"
    summary_path = package_dir / "alpenglow_vote_nonvote_summary.csv"
    slot_path = package_dir / "alpenglow_vote_nonvote_by_slot.csv"
    error_path = package_dir / "alpenglow_vote_nonvote_errors.csv"
    input_sums_path = package_dir / "INPUT_SHA256SUMS.txt"
    sums_path = package_dir / "SHA256SUMS.txt"
    reference_path = package_dir / "prior_raw_aggregate_reference.json"

    report["evidence_package"] = relative_path(package_dir, repo_root)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(make_markdown(report, repo_root), encoding="utf-8")
    write_csv(summary_path, SUMMARY_COLUMNS, result["summary"])
    write_csv(slot_path, SLOT_COLUMNS, result["by_slot"])
    write_csv(error_path, ERROR_COLUMNS, result["errors"])

    input_lines = [f"{item['sha256']}  {item['path']}" for item in report["qc"]["input_files"]]
    input_sums_path.write_text("\n".join(input_lines) + "\n", encoding="utf-8")
    tracked_paths = [
        package_dir / "README.md", Path(__file__).resolve(), reference_path, markdown_path, report_path,
        summary_path, slot_path, error_path, input_sums_path,
    ]
    tracked_lines = [f"{sha256(path)}  {relative_path(path, repo_root)}" for path in tracked_paths]
    sums_path.write_text("\n".join(tracked_lines) + "\n", encoding="utf-8")

    print(json.dumps({
        "status": "PASS",
        "summary": report["results"],
        "decomposition": report["decomposition"],
        "classification": report["classification"],
        "non_vote_failure_rate_percent": report["error_categories"]["non_vote_failure_rate_percent"],
        "error_categories": report["error_categories"]["counts_by_side_and_group"],
        "block_influence": report["block_influence"]["raw_mean_sensitivity"],
        "schema_versions": report["schema_compatibility"],
        "outputs": [relative_path(path, repo_root) for path in (markdown_path, report_path, summary_path, slot_path, error_path, input_sums_path, sums_path)],
    }, indent=2, ensure_ascii=False))


def resolve_path(value: str | None, default: Path, repo_root: Path) -> Path:
    path = Path(value) if value else default
    return (repo_root / path).resolve() if not path.is_absolute() else path.resolve()


def main() -> int:
    repo_root = find_repo_root(Path(__file__).resolve())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", help="Existing Parquet run, relative to the repository root")
    parser.add_argument("--out-dir", help="Evidence package directory, relative to the repository root")
    parser.add_argument("--reference-json", help="Optional earlier raw aggregate JSON for an independent totals check")
    args = parser.parse_args()
    run_dir = resolve_path(args.run_dir, DEFAULT_RUN, repo_root)
    out_dir = resolve_path(args.out_dir, PACKAGE_REL, repo_root)
    default_reference = PACKAGE_REL / "prior_raw_aggregate_reference.json"
    reference_arg = args.reference_json or (default_reference.as_posix() if (repo_root / default_reference).is_file() else None)
    reference = resolve_path(reference_arg, default_reference, repo_root) if reference_arg else None
    if not run_dir.is_dir():
        raise FileNotFoundError(f"Saved input run is absent: {relative_path(run_dir, repo_root)}. Restore the ignored dataset before analysis.")
    if out_dir != repo_root / PACKAGE_REL:
        raise ValueError("Output is restricted to the tracked M2-01 evidence package directory")
    result = analyze(repo_root, run_dir, reference if reference and reference.is_file() else None)
    write_outputs(result, repo_root, out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
