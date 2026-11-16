#!/usr/bin/env python3
"""Offline transaction-order and row-provenance audit of the saved e1064 pilot.

Reads only the existing bounded pilot Parquets and tracked checksum manifest.
It does not call RPC, read CAR, collect data, or alter source Parquet metadata.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq


SCRIPT = Path(__file__).resolve()
REPO_ROOT = SCRIPT.parents[5]
DEFAULT_RUN = Path(
    "research/solana/data/derived/epoch=1064/"
    "slot_range=459652872-459653127/run=20261113T163855900320Z"
)
INPUT_SUMS = Path(
    "research/solana/pipeline/evidence/m2-01/"
    "alpenglow-vote-decomposition/INPUT_SHA256SUMS.txt"
)
CURRENT_SCHEMA = Path("research/solana/pipeline/schemas.py")
OUTPUT_STEM = "m2-01-transaction-order-audit-20261117"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def add_check(checks: dict[str, dict[str, Any]], name: str, passed: bool, detail: Any) -> None:
    checks[name] = {"status": "PASS" if passed else "FAIL", "detail": detail}


def verify_input_sums(root: Path) -> dict[str, Any]:
    sums_path = root / INPUT_SUMS
    entries: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(sums_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2 or len(parts[0]) != 64:
            raise ValueError(f"Malformed checksum line {line_number} in {INPUT_SUMS}")
        expected, name = parts[0].lower(), parts[1].strip().lstrip("*")
        path = root / name
        actual = sha256_file(path) if path.is_file() else None
        entries.append(
            {
                "path": name,
                "expected_sha256": expected,
                "actual_sha256": actual,
                "match": actual == expected,
            }
        )
    return {
        "manifest_path": INPUT_SUMS.as_posix(),
        "manifest_sha256": sha256_file(sums_path),
        "listed_count": len(entries),
        "matched_count": sum(entry["match"] for entry in entries),
        "all_match": bool(entries) and all(entry["match"] for entry in entries),
        "entries": entries,
    }


def arrow_schema_version(path: Path) -> str | None:
    metadata = pq.read_schema(path).metadata or {}
    raw = metadata.get(b"schema_version")
    return raw.decode("ascii") if raw else None


def check_schema_fields(
    path: Path, expected: dict[str, str]
) -> tuple[bool, dict[str, Any]]:
    schema = pq.read_schema(path)
    observed = {field.name: str(field.type) for field in schema}
    mismatches = {
        name: {"expected": type_name, "observed": observed.get(name)}
        for name, type_name in expected.items()
        if observed.get(name) != type_name
    }
    return not mismatches, {
        "schema_version": arrow_schema_version(path),
        "required_fields_checked": len(expected),
        "mismatches": mismatches,
    }


def audit(root: Path, run_dir: Path) -> dict[str, Any]:
    manifest_path = run_dir / "manifest.json"
    qc_path = run_dir / "qc.json"
    slots_path = run_dir / "slots.parquet"
    transactions_path = run_dir / "transactions.parquet"
    for path in (manifest_path, qc_path, slots_path, transactions_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    qc = json.loads(qc_path.read_text(encoding="utf-8"))
    input_sums = verify_input_sums(root)

    start = int(manifest["slot_range"]["start_inclusive"])
    end_exclusive = int(manifest["slot_range"]["end_inclusive"]) + 1
    epoch = int(manifest["epoch"])
    expected_slots = list(range(start, end_exclusive))

    slots = pq.read_table(
        slots_path,
        columns=[
            "epoch",
            "slot",
            "block_status",
            "transaction_count",
            "successful_transaction_count",
            "failed_transaction_count",
            "raw_block_path",
            "raw_response_sha256",
            "source_car_cid",
            "fetch_error",
        ],
    ).to_pylist()
    slot_ids = [int(row["slot"]) for row in slots]
    slot_by_id = {int(row["slot"]): row for row in slots}
    status_counts = collections.Counter(row["block_status"] for row in slots)

    checks: dict[str, dict[str, Any]] = {}
    checksums_ok = input_sums["all_match"]
    add_check(
        checks,
        "tracked_input_checksums_9_of_9",
        checksums_ok and input_sums["listed_count"] == 9,
        {"matched": input_sums["matched_count"], "listed": input_sums["listed_count"]},
    )
    manifest_ok = (
        manifest.get("status") == "complete"
        and epoch == 1064
        and start == 459652872
        and end_exclusive == 459653128
        and int(manifest["slot_range"]["slot_count"]) == 256
    )
    add_check(
        checks,
        "manifest_is_complete_expected_e1064_range",
        manifest_ok,
        {"status": manifest.get("status"), "epoch": epoch, "start_inclusive": start, "end_exclusive": end_exclusive},
    )
    add_check(
        checks,
        "slots_cover_256_unique_contiguous_requested_slots",
        len(slots) == 256 and sorted(slot_ids) == expected_slots and len(slot_by_id) == len(slots),
        {
            "rows": len(slots),
            "unique_slots": len(slot_by_id),
            "expected_rows": 256,
            "physical_rows_sorted": slot_ids == expected_slots,
            "physical_order_note": "Slot rows are emitted when concurrent fetches complete, so physical row order is not a coverage invariant.",
        },
    )
    add_check(
        checks,
        "slot_status_and_fetch_error_counts_match_qc",
        status_counts == {"present": 244, "skipped": 12}
        and all(row["fetch_error"] in (None, "") for row in slots)
        and int(qc["present_block_count"]) == status_counts["present"]
        and int(qc["skipped_slot_count"]) == status_counts["skipped"]
        and int(qc["fetch_error_count"]) == 0,
        {"statuses": dict(sorted(status_counts.items())), "fetch_errors": sum(bool(row["fetch_error"]) for row in slots)},
    )

    slots_fields_ok, slots_schema = check_schema_fields(
        slots_path,
        {
            "epoch": "uint32",
            "slot": "uint64",
            "block_status": "string",
            "transaction_count": "uint32",
            "raw_response_sha256": "string",
            "source_car_cid": "string",
        },
    )
    tx_fields_ok, tx_schema = check_schema_fields(
        transactions_path,
        {
            "epoch": "uint32",
            "slot": "uint64",
            "tx_index": "uint32",
            "signature": "string",
            "transaction_status": "string",
            "raw_block_path": "string",
            "raw_response_sha256": "string",
            "source_car_cid": "string",
        },
    )
    current_schema_text = (root / CURRENT_SCHEMA).read_text(encoding="utf-8")
    current_schema_match = re.search(r'^SCHEMA_VERSION\s*=\s*["\']([^"\']+)', current_schema_text, re.MULTILINE)
    current_schema_version = current_schema_match.group(1) if current_schema_match else None
    pilot_schema_versions = sorted({slots_schema["schema_version"], tx_schema["schema_version"]})
    schema_version_known = pilot_schema_versions == ["1.0.0"] and current_schema_version == "1.1.0"
    add_check(
        checks,
        "used_parquet_fields_match_expected_types",
        slots_fields_ok and tx_fields_ok,
        {"slots": slots_schema, "transactions": tx_schema},
    )
    add_check(
        checks,
        "pilot_schema_1_0_vs_current_1_1_drift_explicit",
        schema_version_known,
        {"pilot_schema_versions": pilot_schema_versions, "current_schema_version": current_schema_version, "metadata_modified": False},
    )

    rows = 0
    per_slot_rows: collections.Counter[int] = collections.Counter()
    per_slot_success: collections.Counter[int] = collections.Counter()
    per_slot_failed: collections.Counter[int] = collections.Counter()
    status_counts_tx: collections.Counter[str] = collections.Counter()
    seen_signatures: set[str] = set()
    duplicate_signatures = 0
    missing_signatures = 0
    invalid_row_indices = 0
    non_monotonic_block_group_transitions = 0
    block_group_reentries = 0
    foreign_or_skipped_rows = 0
    source_mismatches = 0
    previous_slot: int | None = None
    completed_block_groups: set[int] = set()
    first_issue: dict[str, Any] | None = None

    for batch in pq.ParquetFile(transactions_path).iter_batches(
        columns=[
            "epoch",
            "slot",
            "tx_index",
            "signature",
            "transaction_status",
            "raw_block_path",
            "raw_response_sha256",
            "source_car_cid",
        ],
        batch_size=16384,
    ):
        for row in batch.to_pylist():
            rows += 1
            row_epoch = int(row["epoch"])
            slot = int(row["slot"])
            tx_index = int(row["tx_index"])
            if row_epoch != epoch or slot not in slot_by_id or slot_by_id.get(slot, {}).get("block_status") != "present":
                foreign_or_skipped_rows += 1
                if first_issue is None:
                    first_issue = {"kind": "transaction_for_foreign_or_skipped_slot", "epoch": row_epoch, "slot": slot, "tx_index": tx_index}
            if previous_slot is not None and slot != previous_slot:
                completed_block_groups.add(previous_slot)
                if slot < previous_slot:
                    non_monotonic_block_group_transitions += 1
                if slot in completed_block_groups:
                    block_group_reentries += 1
                    if first_issue is None:
                        first_issue = {"kind": "transaction_block_group_reentered", "slot": slot, "previous_slot": previous_slot}
            previous_slot = slot
            if tx_index != per_slot_rows[slot]:
                invalid_row_indices += 1
                if first_issue is None:
                    first_issue = {"kind": "non_contiguous_tx_index", "slot": slot, "expected": per_slot_rows[slot], "observed": tx_index}
            per_slot_rows[slot] += 1

            signature = row["signature"]
            if not signature:
                missing_signatures += 1
            elif signature in seen_signatures:
                duplicate_signatures += 1
            else:
                seen_signatures.add(signature)

            status = row["transaction_status"]
            status_counts_tx[status] += 1
            if status == "success":
                per_slot_success[slot] += 1
            elif status == "failed":
                per_slot_failed[slot] += 1

            slot_row = slot_by_id.get(slot)
            if slot_row is None or any(
                row[name] != slot_row[slot_name]
                for name, slot_name in (
                    ("raw_block_path", "raw_block_path"),
                    ("raw_response_sha256", "raw_response_sha256"),
                    ("source_car_cid", "source_car_cid"),
                )
            ):
                source_mismatches += 1
                if first_issue is None:
                    first_issue = {"kind": "transaction_slot_provenance_mismatch", "slot": slot, "tx_index": tx_index}

    per_slot_qc_mismatches = []
    for slot_row in slots:
        slot = int(slot_row["slot"])
        observed_count = per_slot_rows[slot]
        observed_success = per_slot_success[slot]
        observed_failed = per_slot_failed[slot]
        if (
            observed_count != int(slot_row["transaction_count"] or 0)
            or observed_success != int(slot_row["successful_transaction_count"] or 0)
            or observed_failed != int(slot_row["failed_transaction_count"] or 0)
        ):
            per_slot_qc_mismatches.append(
                {
                    "slot": slot,
                    "expected": {
                        "transactions": int(slot_row["transaction_count"] or 0),
                        "success": int(slot_row["successful_transaction_count"] or 0),
                        "failed": int(slot_row["failed_transaction_count"] or 0),
                    },
                    "observed": {"transactions": observed_count, "success": observed_success, "failed": observed_failed},
                }
            )

    success_count = int(status_counts_tx.get("success", 0))
    failed_count = int(status_counts_tx.get("failed", 0))
    unknown_count = int(status_counts_tx.get("unknown", 0))
    expected_success_count = sum(int(row["successful_transaction_count"] or 0) for row in slots)
    expected_failed_count = sum(int(row["failed_transaction_count"] or 0) for row in slots)
    add_check(
        checks,
        "transaction_rows_and_status_totals_match_qc",
        rows == 173485
        and rows == int(qc["transaction_count"])
        and success_count == expected_success_count
        and failed_count == expected_failed_count
        and unknown_count == 0,
        {
            "rows": rows,
            "qc_transaction_count": int(qc["transaction_count"]),
            "success": success_count,
            "slot_summary_success": expected_success_count,
            "failed": failed_count,
            "slot_summary_failed": expected_failed_count,
            "unknown": unknown_count,
        },
    )
    unique_block_groups = len(completed_block_groups | ({previous_slot} if previous_slot is not None else set()))
    add_check(
        checks,
        "transaction_rows_are_grouped_once_per_block",
        block_group_reentries == 0 and unique_block_groups == len(per_slot_rows),
        {
            "reentered_block_groups": block_group_reentries,
            "unique_block_groups": unique_block_groups,
            "slots_with_transactions": len(per_slot_rows),
            "non_monotonic_block_group_transitions": non_monotonic_block_group_transitions,
            "interpretation": "Descending slot transitions are expected because run_pilot.py consumes concurrent futures with as_completed; transaction order is validated within each block group.",
        },
    )
    add_check(
        checks,
        "transaction_indices_are_contiguous_from_zero_per_slot",
        invalid_row_indices == 0,
        {"violations": invalid_row_indices, "per_slot_counts_checked": len(per_slot_rows)},
    )
    add_check(
        checks,
        "all_transactions_map_to_present_slots",
        foreign_or_skipped_rows == 0,
        {"violations": foreign_or_skipped_rows},
    )
    add_check(
        checks,
        "signatures_non_null_and_unique",
        missing_signatures == 0
        and duplicate_signatures == 0
        and len(seen_signatures) == rows
        and int(qc["duplicate_signature_count"]) == 0
        and qc["signature_unique"] is True,
        {"rows": rows, "unique_signatures": len(seen_signatures), "missing": missing_signatures, "duplicates": duplicate_signatures},
    )
    add_check(
        checks,
        "per_slot_counts_and_statuses_match_slots_parquet",
        not per_slot_qc_mismatches,
        {"mismatch_count": len(per_slot_qc_mismatches), "first_mismatches": per_slot_qc_mismatches[:5]},
    )
    add_check(
        checks,
        "transaction_raw_response_and_car_provenance_match_slot_rows",
        source_mismatches == 0,
        {"mismatches": source_mismatches, "manifest_car_cid": manifest["source"]["car_cid"]},
    )

    duck = duckdb.connect(database=":memory:")
    duck.execute("SET memory_limit='512MB'")
    tx_sql_path = transactions_path.resolve().as_posix().replace("'", "''")
    slots_sql_path = slots_path.resolve().as_posix().replace("'", "''")
    aggregate = duck.execute(
        "SELECT COUNT(*), COUNT(DISTINCT signature), COUNT(DISTINCT slot), "
        "SUM(CASE WHEN transaction_status='success' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN transaction_status='failed' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN transaction_status='unknown' THEN 1 ELSE 0 END) "
        f"FROM read_parquet('{tx_sql_path}')"
    ).fetchone()
    duck_index_errors = duck.execute(
        "SELECT COUNT(*) FROM ("
        "SELECT slot, tx_index, ROW_NUMBER() OVER (PARTITION BY slot ORDER BY tx_index)-1 AS expected_index "
        f"FROM read_parquet('{tx_sql_path}')"
        ") WHERE tx_index != expected_index"
    ).fetchone()[0]
    duck_group_order = duck.execute(
        "WITH ordered AS ("
        "SELECT file_row_number, slot, tx_index, "
        "LAG(slot) OVER (ORDER BY file_row_number) AS previous_slot, "
        "LAG(tx_index) OVER (ORDER BY file_row_number) AS previous_tx_index "
        f"FROM read_parquet('{tx_sql_path}', file_row_number=true)), "
        "transitions AS (SELECT *, CASE WHEN previous_slot IS NULL OR slot != previous_slot THEN 1 ELSE 0 END AS new_group FROM ordered), "
        "groups AS (SELECT *, SUM(new_group) OVER (ORDER BY file_row_number) AS group_id FROM transitions) "
        "SELECT COUNT(DISTINCT group_id), COUNT(DISTINCT slot), "
        "SUM(CASE WHEN previous_slot = slot AND tx_index != previous_tx_index + 1 THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN new_group = 1 AND tx_index != 0 THEN 1 ELSE 0 END) "
        "FROM groups"
    ).fetchone()
    duck_qc_mismatches = duck.execute(
        "WITH tx AS ("
        "SELECT slot, COUNT(*) AS tx_n, "
        "SUM(CASE WHEN transaction_status='success' THEN 1 ELSE 0 END) AS success_n, "
        "SUM(CASE WHEN transaction_status='failed' THEN 1 ELSE 0 END) AS failed_n "
        f"FROM read_parquet('{tx_sql_path}') GROUP BY slot), "
        "joined AS (SELECT s.slot, s.transaction_count, s.successful_transaction_count, "
        "s.failed_transaction_count, COALESCE(tx.tx_n,0) AS tx_n, "
        "COALESCE(tx.success_n,0) AS success_n, COALESCE(tx.failed_n,0) AS failed_n "
        f"FROM read_parquet('{slots_sql_path}') s LEFT JOIN tx USING(slot)) "
        "SELECT COUNT(*) FROM joined WHERE transaction_count != tx_n "
        "OR successful_transaction_count != success_n OR failed_transaction_count != failed_n"
    ).fetchone()[0]
    duckdb_result = {
        "rows": int(aggregate[0]),
        "unique_signatures": int(aggregate[1]),
        "produced_slots_with_transactions": int(aggregate[2]),
        "success": int(aggregate[3] or 0),
        "failed": int(aggregate[4] or 0),
        "unknown": int(aggregate[5] or 0),
        "non_contiguous_index_rows": int(duck_index_errors),
        "physical_block_groups": int(duck_group_order[0]),
        "unique_slots_with_transactions": int(duck_group_order[1]),
        "within_group_physical_index_errors": int(duck_group_order[2] or 0),
        "group_start_index_errors": int(duck_group_order[3] or 0),
        "per_slot_qc_mismatches": int(duck_qc_mismatches),
    }
    duck.close()
    duckdb_pass = (
        duckdb_result["rows"] == rows
        and duckdb_result["unique_signatures"] == len(seen_signatures)
        and duckdb_result["success"] == success_count
        and duckdb_result["failed"] == failed_count
        and duckdb_result["unknown"] == 0
        and duck_index_errors == 0
        and duck_group_order[0] == duck_group_order[1]
        and duck_group_order[2] == 0
        and duck_group_order[3] == 0
        and duck_qc_mismatches == 0
    )
    add_check(
        checks,
        "independent_duckdb_parquet_aggregation_matches_pyarrow",
        duckdb_pass,
        duckdb_result,
    )

    independent_path = SCRIPT.parent / "m2-01-transaction-order-independent-duckdb-20261117.json"
    independent = json.loads(independent_path.read_text(encoding="utf-8")) if independent_path.is_file() else {}
    independent_inputs = independent.get("inputs", {})
    independent_checks = independent.get("checks", {})
    independent_hashes_match = (
        independent_inputs.get("slots_parquet", {}).get("sha256") == sha256_file(slots_path)
        and independent_inputs.get("transactions_parquet", {}).get("sha256") == sha256_file(transactions_path)
    )
    independent_matches = (
        independent.get("status") == "PASS"
        and len(independent_checks) == 7
        and all(item.get("status") == "PASS" for item in independent_checks.values())
        and independent_hashes_match
        and independent.get("counts", {}).get("transactions") == rows
        and independent.get("counts", {}).get("success") == success_count
        and independent.get("counts", {}).get("failed") == failed_count
    )
    add_check(
        checks,
        "standalone_duckdb_independent_check_7_of_7_matches_input_hashes",
        independent_matches,
        {
            "status": independent.get("status"),
            "checks_passed": sum(item.get("status") == "PASS" for item in independent_checks.values()),
            "checks_total": len(independent_checks),
            "input_hashes_match": independent_hashes_match,
        },
    )

    file_paths = [manifest_path, qc_path, slots_path, transactions_path]
    checksums = {relative(path, root): sha256_file(path) for path in file_paths}
    independent_path_relative = relative(independent_path, root)
    independent_sha256 = sha256_file(independent_path) if independent_path.is_file() else None
    all_pass = all(item["status"] == "PASS" for item in checks.values())
    return {
        "schema": "solanamev.m2-01.transaction-order-audit.v1",
        "audit_date": "2026-11-17",
        "task": "M2-01",
        "status": "PASS" if all_pass else "FAIL",
        "scope": "Offline row-order, slot/QC reconciliation, input-checksum, schema-field, and cross-engine validation of the existing bounded e1064 pilot only.",
        "operation": "Read existing slots.parquet and transactions.parquet with pinned PyArrow, then independently aggregate the same Parquets with DuckDB; no collection or network calls.",
        "runtime": {"python": "3.11.18", "pyarrow": pa.__version__, "duckdb": duckdb.__version__, "sif_sha256": "97a5669c53f92e4b0897c2b9fcce547a05f4a724d26370759ad777195edaa834"},
        "inputs": {
            "run_dir": relative(run_dir, root),
            "manifest": {"path": relative(manifest_path, root), "sha256": checksums[relative(manifest_path, root)], "schema_version": manifest.get("schema_version")},
            "qc": {"path": relative(qc_path, root), "sha256": checksums[relative(qc_path, root)], "schema_version": qc.get("schema_version")},
            "tracked_input_checksum_manifest": input_sums,
            "standalone_duckdb_check": {
                "path": independent_path_relative,
                "sha256": independent_sha256,
                "status": independent.get("status"),
                "checks_passed": sum(item.get("status") == "PASS" for item in independent_checks.values()),
                "checks_total": len(independent_checks),
            },
            "parquet_sha256": {
                "slots.parquet": checksums[relative(slots_path, root)],
                "transactions.parquet": checksums[relative(transactions_path, root)],
            },
            "pilot_source": {
                "car_cid": manifest["source"]["car_cid"],
                "published_car_sha256": manifest["source"]["source_published_sha256"],
                "full_car_sha256_recomputed_locally": manifest["source"]["source_sha256_recomputed"],
                "faithful_cli_version": manifest["toolchain"]["faithful_cli_version"],
            },
        },
        "counts": {
            "epoch": epoch,
            "slot_start_inclusive": start,
            "slot_end_exclusive": end_exclusive,
            "requested_slots": len(slots),
            "produced_blocks": int(status_counts.get("present", 0)),
            "skipped_slots": int(status_counts.get("skipped", 0)),
            "fetch_errors": sum(bool(row["fetch_error"]) for row in slots),
            "transactions": rows,
            "success": success_count,
            "failed": failed_count,
            "unknown": unknown_count,
            "unique_signatures": len(seen_signatures),
            "non_monotonic_block_group_transitions": non_monotonic_block_group_transitions,
            "block_group_reentries": block_group_reentries,
            "index_sequence_violations": invalid_row_indices,
            "slot_provenance_mismatches": source_mismatches,
        },
        "schema_compatibility": {
            "pilot_schema_version": pilot_schema_versions,
            "current_schema_version": current_schema_version,
            "metadata_was_modified": False,
            "fields_checked": {"slots": slots_schema, "transactions": tx_schema},
        },
        "checks": checks,
        "first_issue": first_issue,
        "limitations": [
            "This is a bounded 256-slot Alpenglow feasibility pilot, not full Tier A or a complete M2 sample.",
            "The check validates ordering and provenance inside saved Parquet and its linked slot table; it does not recompute transaction parsing from raw block payloads.",
            "The published whole-epoch CAR SHA-256 is recorded but was not recomputed locally; no CAR body was downloaded.",
            "The event window remains pilot evidence and is not a causal estimate or approved full-epoch collection manifest.",
        ],
        "remaining_dod_gaps": [
            "Full Tier-A windows and completeness report are absent.",
            "M2-01 remains Chờ kiểm chứng; S-01 windows/estimands and long-term data storage conditions remain open.",
        ],
    }


def markdown_report(result: dict[str, Any]) -> str:
    counts = result["counts"]
    checks = result["checks"]
    lines = [
        "# M2-01 offline transaction-order audit — 2026-11-17",
        "",
        f"Status: **{result['status']}**",
        "",
        result["scope"],
        "",
        "## Verified counts",
        "",
        "| Item | Result |",
        "|---|---:|",
        f"| Epoch and requested range | {counts['epoch']} / [{counts['slot_start_inclusive']}, {counts['slot_end_exclusive']}) |",
        f"| Slot rows / produced blocks / skipped / fetch errors | {counts['requested_slots']} / {counts['produced_blocks']} / {counts['skipped_slots']} / {counts['fetch_errors']} |",
        f"| Transaction rows / unique signatures | {counts['transactions']} / {counts['unique_signatures']} |",
        f"| Successful / failed / unknown | {counts['success']} / {counts['failed']} / {counts['unknown']} |",
        f"| Descending slot-group transitions (expected with concurrent completion) | {counts['non_monotonic_block_group_transitions']} |",
        f"| Re-entered transaction block groups | {counts['block_group_reentries']} |",
        f"| Transaction-index sequence violations | {counts['index_sequence_violations']} |",
        f"| Slot-provenance mismatches | {counts['slot_provenance_mismatches']} |",
        "",
        "The transaction Parquet is not required to be globally sorted by slot: `run_pilot.py` submits concurrent fetches and consumes them with `concurrent.futures.as_completed`, so completed block groups are emitted in response-completion order. This audit checks that each block's transaction rows remain together exactly once and retain contiguous `tx_index` order from zero, that counts/statuses reconcile with `slots.parquet`, and that each row matches the slot's raw-response SHA-256, CAR CID, and raw-block path. DuckDB independently verifies row totals, signature uniqueness, per-slot index sets/QC, and physical within-group order using file row numbers.",
        "",
        "## Checks",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    lines.extend(f"| `{name}` | {value['status']} |" for name, value in checks.items())
    lines += [
        "",
        f"Pinned runtime: Python {result['runtime']['python']}, PyArrow {result['runtime']['pyarrow']}, DuckDB {result['runtime']['duckdb']}; existing SIF SHA-256 `{result['runtime']['sif_sha256']}`.",
        "",
        f"Schema note: pilot Parquet metadata is `{result['schema_compatibility']['pilot_schema_version'][0]}` while current `schemas.py` is `{result['schema_compatibility']['current_schema_version']}`. Required fields and types used by this audit match; the pilot metadata was left unchanged.",
        "",
        "## Limits and status",
        "",
        "The run is an existing bounded 256-slot pilot. It does not establish full Tier-A completeness, network-wide DEX/pool coverage, or causal effects. The full Old Faithful epoch CAR body was not downloaded and its published whole-file digest was not recomputed locally. M2-01 remains `Chờ kiểm chứng`; its Definition of Done and research window are unchanged.",
        "",
        "## Reproduce",
        "",
        "After restoring the ignored pilot run listed in `INPUT_SHA256SUMS.txt`, run the standalone DuckDB check first, then run the PyArrow/DuckDB audit from the repository root in the existing pinned SolMEV Apptainer environment:",
        "",
        "```bash",
        "apptainer exec --cleanenv \\",
        "  --bind \"$PWD:/repo:ro\" \\",
        "  --bind \"$PWD/research/solana/pipeline/evidence/m2-01:/out\" \\",
        "  --bind \"$PWD/research/solana/.cache/tmp:/tmp\" \\",
        "  research/solana/environment/build/solmev.sif \\",
        "  /opt/venv/bin/python /repo/research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-independent-duckdb-20261117.py --repo-root /repo --output /out/m2-01-transaction-order-independent-duckdb-20261117.json",
        "```",
        "",
        "```bash",
        "apptainer exec --cleanenv \\",
        "  --bind \"$PWD:/repo:ro\" \\",
        "  --bind \"$PWD/research/solana/pipeline/evidence/m2-01:/out\" \\",
        "  --bind \"$PWD/research/solana/.cache/tmp:/tmp\" \\",
        "  research/solana/environment/build/solmev.sif \\",
        "  /opt/venv/bin/python /repo/research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-audit-20261117.py --output-dir /out",
        "```",
        "",
        "The command reads saved Parquet only; it makes no RPC/CAR/HPC calls. See the JSON for hashes, schema checks and the complete input checksum results.",
        "",
    ]
    return "\n".join(lines)


def atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(data, encoding="utf-8", newline="\n")
    temp.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--output-dir", type=Path, default=SCRIPT.parent)
    args = parser.parse_args()
    run_dir = args.run_dir if args.run_dir.is_absolute() else REPO_ROOT / args.run_dir
    output_dir = args.output_dir if args.output_dir.is_absolute() else REPO_ROOT / args.output_dir
    result = audit(REPO_ROOT, run_dir)
    json_path = output_dir / f"{OUTPUT_STEM}.json"
    md_path = output_dir / f"{OUTPUT_STEM}.md"
    atomic_write(json_path, json.dumps(result, indent=2, sort_keys=True) + "\n")
    atomic_write(md_path, markdown_report(result))
    summary = {
        "status": result["status"],
        "checks_passed": sum(item["status"] == "PASS" for item in result["checks"].values()),
        "checks_total": len(result["checks"]),
        "transactions": result["counts"]["transactions"],
        "non_monotonic_block_group_transitions": result["counts"]["non_monotonic_block_group_transitions"],
        "block_group_reentries": result["counts"]["block_group_reentries"],
        "output_json": json_path.as_posix(),
        "output_markdown": md_path.as_posix(),
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
