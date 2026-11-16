#!/usr/bin/env python3
"""Independent DuckDB-only check of the saved e1064 pilot Parquet files."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb


DEFAULT_RUN = Path(
    "research/solana/data/derived/epoch=1064/"
    "slot_range=459652872-459653127/run=20261113T163855900320Z"
)
OUTPUT_NAME = "m2-01-transaction-order-independent-duckdb-20261117.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[5])
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / OUTPUT_NAME)
    args = parser.parse_args()
    root = args.repo_root.resolve()
    run_dir = args.run_dir if args.run_dir.is_absolute() else root / args.run_dir
    slots_path = run_dir / "slots.parquet"
    tx_path = run_dir / "transactions.parquet"
    for path in (slots_path, tx_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    conn = duckdb.connect(":memory:")
    conn.execute("SET memory_limit='512MB'")
    tx_sql = tx_path.resolve().as_posix().replace("'", "''")
    slots_sql = slots_path.resolve().as_posix().replace("'", "''")

    slots = conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT slot), MIN(slot), MAX(slot), "
        "SUM(CASE WHEN block_status='present' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN block_status='skipped' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN block_status='fetch_error' THEN 1 ELSE 0 END) "
        f"FROM read_parquet('{slots_sql}')"
    ).fetchone()
    tx = conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT signature), COUNT(DISTINCT slot), "
        "SUM(CASE WHEN transaction_status='success' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN transaction_status='failed' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN transaction_status='unknown' THEN 1 ELSE 0 END), "
        "COUNT(*) FILTER (WHERE signature IS NULL OR signature='') "
        f"FROM read_parquet('{tx_sql}')"
    ).fetchone()
    index_errors = conn.execute(
        "SELECT COUNT(*) FROM (SELECT slot, tx_index, "
        "ROW_NUMBER() OVER (PARTITION BY slot ORDER BY tx_index)-1 AS expected_index "
        f"FROM read_parquet('{tx_sql}')) WHERE tx_index != expected_index"
    ).fetchone()[0]
    qc_mismatches = conn.execute(
        "WITH tx AS (SELECT slot, COUNT(*) AS n, "
        "SUM(CASE WHEN transaction_status='success' THEN 1 ELSE 0 END) AS ok_n, "
        "SUM(CASE WHEN transaction_status='failed' THEN 1 ELSE 0 END) AS fail_n "
        f"FROM read_parquet('{tx_sql}') GROUP BY slot) "
        "SELECT COUNT(*) FROM read_parquet('" + slots_sql + "') s "
        "LEFT JOIN tx USING(slot) WHERE s.transaction_count != COALESCE(tx.n,0) "
        "OR s.successful_transaction_count != COALESCE(tx.ok_n,0) "
        "OR s.failed_transaction_count != COALESCE(tx.fail_n,0)"
    ).fetchone()[0]
    provenance_mismatches = conn.execute(
        "SELECT COUNT(*) FROM read_parquet('" + tx_sql + "') t "
        "LEFT JOIN read_parquet('" + slots_sql + "') s USING(slot) "
        "WHERE s.slot IS NULL OR s.block_status != 'present' "
        "OR t.raw_block_path IS DISTINCT FROM s.raw_block_path "
        "OR t.raw_response_sha256 IS DISTINCT FROM s.raw_response_sha256 "
        "OR t.source_car_cid IS DISTINCT FROM s.source_car_cid"
    ).fetchone()[0]
    physical = conn.execute(
        "WITH r AS (SELECT file_row_number, slot, tx_index, "
        "LAG(slot) OVER (ORDER BY file_row_number) AS previous_slot, "
        "LAG(tx_index) OVER (ORDER BY file_row_number) AS previous_index "
        f"FROM read_parquet('{tx_sql}', file_row_number=true)), "
        "g AS (SELECT *, CASE WHEN previous_slot IS NULL OR slot != previous_slot THEN 1 ELSE 0 END AS is_new_group "
        "FROM r), x AS (SELECT *, SUM(is_new_group) OVER (ORDER BY file_row_number) AS group_id FROM g) "
        "SELECT COUNT(DISTINCT slot), COUNT(DISTINCT group_id), "
        "SUM(CASE WHEN previous_slot=slot AND tx_index != previous_index+1 THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN is_new_group=1 AND tx_index != 0 THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN previous_slot IS NOT NULL AND slot < previous_slot THEN 1 ELSE 0 END) FROM x"
    ).fetchone()
    conn.close()

    check_rows: list[tuple[str, bool, dict[str, Any]]] = [
        ("slot_rows_unique_and_cover_pilot_range", slots[0] == 256 and slots[1] == 256 and slots[2] == 459652872 and slots[3] == 459653127,
         {"rows": slots[0], "unique_slots": slots[1], "min_slot": slots[2], "max_slot": slots[3]}),
        ("slot_status_counts", slots[4] == 244 and slots[5] == 12 and slots[6] == 0,
         {"present": slots[4], "skipped": slots[5], "fetch_errors": slots[6]}),
        ("transaction_totals_and_statuses", tx[0] == 173485 and tx[1] == tx[0] and tx[3] == 143518 and tx[4] == 29967 and tx[5] == 0 and tx[6] == 0,
         {"rows": tx[0], "unique_signatures": tx[1], "success": tx[3], "failed": tx[4], "unknown": tx[5], "empty_signatures": tx[6]}),
        ("transaction_indices_contiguous_per_slot", index_errors == 0, {"violations": int(index_errors)}),
        ("transaction_counts_and_statuses_match_slots", qc_mismatches == 0, {"mismatching_slot_rows": int(qc_mismatches)}),
        ("transaction_to_slot_provenance_matches", provenance_mismatches == 0, {"mismatching_rows": int(provenance_mismatches)}),
        ("physical_block_groups_preserve_transaction_order", physical[0] == physical[1] and physical[2] == 0 and physical[3] == 0,
         {"unique_slots": physical[0], "physical_groups": physical[1], "within_group_order_errors": physical[2] or 0, "group_start_index_errors": physical[3] or 0}),
    ]
    result = {
        "schema": "solanamev.m2-01.duckdb-independent-check.v1",
        "status": "PASS" if all(row[1] for row in check_rows) else "FAIL",
        "method": "Standalone DuckDB SQL; does not import the PyArrow audit implementation.",
        "runtime": {"duckdb": duckdb.__version__, "memory_limit": "512MB"},
        "inputs": {
            "slots_parquet": {"path": slots_path.relative_to(root).as_posix(), "sha256": sha256_file(slots_path)},
            "transactions_parquet": {"path": tx_path.relative_to(root).as_posix(), "sha256": sha256_file(tx_path)},
        },
        "counts": {
            "slots_rows": slots[0], "unique_slots": slots[1], "produced_blocks": slots[4], "skipped_slots": slots[5],
            "transactions": tx[0], "success": tx[3], "failed": tx[4], "unknown": tx[5],
            "physical_block_groups": physical[1], "descending_slot_group_transitions": physical[4] or 0,
        },
        "checks": {name: {"status": "PASS" if passed else "FAIL", "detail": detail} for name, passed, detail in check_rows},
    }
    output = args.output if args.output.is_absolute() else root / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")
    temp.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    temp.replace(output)
    print(json.dumps({"status": result["status"], "checks_passed": sum(x["status"] == "PASS" for x in result["checks"].values()), "checks_total": len(result["checks"]), "output": output.as_posix()}, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
