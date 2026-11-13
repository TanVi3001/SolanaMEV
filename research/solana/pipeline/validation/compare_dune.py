"""Compare locally decoded Raydium CPMM swap instructions with Dune CSV rows.

The join key is transaction signature plus top-level and inner instruction
indices. Count discrepancy alone is reported alongside key-level mismatches;
it is not interpreted as local recall because Dune's curated rows and the
instruction decoder can have different event/variant coverage.
"""

from __future__ import annotations

import argparse
import csv
import json
from decimal import Decimal, InvalidOperation
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb


PROGRAM_ID = "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C"
EXPECTED_SLOTS = (459648000, 459650000)


def _records(connection: duckdb.DuckDBPyConnection, sql: str, path: Path) -> list[dict[str, Any]]:
    cursor = connection.execute(sql, [str(path)])
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _int_or_none(value: Any) -> int | None:
    if value is None or str(value).strip().lower() in {"", "\\n", "null", "none"}:
        return None
    return int(value)


def _key(signature: Any, outer: Any, inner: Any) -> tuple[str, int | None, int | None]:
    return (str(signature or "").strip(), _int_or_none(outer), _int_or_none(inner))


def _clean(value: Any) -> str | None:
    if value is None or str(value).strip().lower() in {"", "\\n", "null", "none"}:
        return None
    return str(value).strip()


def _raw_amount(value: Any) -> str | None:
    cleaned = _clean(value)
    if cleaned is None:
        return None
    try:
        return str(int(Decimal(cleaned)))
    except (InvalidOperation, ValueError, OverflowError):
        return cleaned


def _content_mismatches(local: dict[str, Any], dune: dict[str, Any]) -> list[str]:
    comparisons = {
        "input_mint_vs_token_sold_mint": (_clean(local.get("input_mint")), _clean(dune.get("token_sold_mint_address"))),
        "output_mint_vs_token_bought_mint": (_clean(local.get("output_mint")), _clean(dune.get("token_bought_mint_address"))),
        "input_vault_vs_token_sold_vault": (_clean(local.get("input_vault")), _clean(dune.get("token_sold_vault"))),
        "output_vault_vs_token_bought_vault": (_clean(local.get("output_vault")), _clean(dune.get("token_bought_vault"))),
        "input_raw_vs_token_sold_raw": (_raw_amount(local.get("input_amount_raw")), _raw_amount(dune.get("token_sold_amount_raw"))),
        "output_raw_vs_token_bought_raw": (_raw_amount(local.get("output_amount_raw")), _raw_amount(dune.get("token_bought_amount_raw"))),
    }
    # Null on either side is unverified evidence, not a claimed mismatch.
    return [name for name, (left, right) in comparisons.items() if left is not None and right is not None and left != right]


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = sorted({key for row in rows for key in row})
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value
                for key, value in row.items()
            })


def _local_rows(connection: duckdb.DuckDBPyConnection, swaps_path: Path) -> list[dict[str, Any]]:
    return _records(
        connection,
        f"""
        SELECT signature, slot, tx_index, outer_instruction_index,
               inner_instruction_index, instruction_level, instruction_name,
               pool, input_vault, output_vault, input_mint, output_mint,
               input_amount_raw, output_amount_raw,
               decode_status, decode_reason
        FROM read_parquet(?)
        WHERE program_id = '{PROGRAM_ID}' AND decode_status = 'decoded'
        ORDER BY slot, tx_index, outer_instruction_index, inner_instruction_index
        """,
        swaps_path,
    )


def _local_preflight(swaps_path: Path, slots_path: Path) -> dict[str, Any]:
    connection = duckdb.connect()
    try:
        swaps_count = connection.execute(
            "SELECT count(*) FROM read_parquet(?)", [str(swaps_path)]
        ).fetchone()[0]
        status_rows = connection.execute(
            "SELECT decode_status, count(*) FROM read_parquet(?) GROUP BY 1 ORDER BY 1",
            [str(swaps_path)],
        ).fetchall()
        program_rows = connection.execute(
            """
            SELECT decode_status, count(*) AS row_count,
                   count(DISTINCT signature) AS tx_count,
                   min(slot) AS min_slot, max(slot) AS max_slot
            FROM read_parquet(?)
            WHERE program_id = ?
            GROUP BY 1 ORDER BY 1
            """,
            [str(swaps_path), PROGRAM_ID],
        ).fetchall()
        decoded_key_counts = connection.execute(
            """
            SELECT count(*) AS instruction_rows,
                   count(DISTINCT signature) AS transactions,
                   count(*) - count(DISTINCT (signature, outer_instruction_index,
                                               inner_instruction_index)) AS duplicate_keys
            FROM read_parquet(?)
            WHERE program_id = ? AND decode_status = 'decoded'
            """,
            [str(swaps_path), PROGRAM_ID],
        ).fetchone()
        slot_bounds = connection.execute(
            """
            SELECT count(*) AS slot_rows, min(slot) AS min_slot, max(slot) AS max_slot,
                   min(block_time_unix) AS first_block_time_unix,
                   max(block_time_unix) AS last_block_time_unix
            FROM read_parquet(?) WHERE block_status = 'present'
            """,
            [str(slots_path)],
        ).fetchone()
        expected_slot_rows = connection.execute(
            "SELECT count(*) FROM read_parquet(?) WHERE slot >= ? AND slot < ?",
            [str(slots_path), *EXPECTED_SLOTS],
        ).fetchone()[0]
    finally:
        connection.close()

    first_time = datetime.fromtimestamp(slot_bounds[3], timezone.utc) if slot_bounds[3] is not None else None
    last_time = datetime.fromtimestamp(slot_bounds[4], timezone.utc) if slot_bounds[4] is not None else None
    months = [dt.strftime("%Y-%m-01") for dt in (first_time, last_time) if dt is not None]
    month_start = min(months) if months else None
    month_end_exclusive = None
    if months:
        last = datetime.strptime(max(months), "%Y-%m-%d").replace(tzinfo=timezone.utc)
        year, month = (last.year + 1, 1) if last.month == 12 else (last.year, last.month + 1)
        month_end_exclusive = datetime(year, month, 1).strftime("%Y-%m-%d")

    return {
        "schema_version": "1.0.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "network": "solana-mainnet",
            "epoch": 1064,
            "slot_start_inclusive": EXPECTED_SLOTS[0],
            "slot_end_exclusive": EXPECTED_SLOTS[1],
            "slot_rows_in_file": expected_slot_rows,
            "program_id": PROGRAM_ID,
            "local_definition": "successful, transfer-reconciled Raydium CPMM swap_base_input instruction; one row per instruction",
            "join_key": ["signature / tx_id", "outer_instruction_index", "inner_instruction_index"],
        },
        "local_source": {
            "swaps_parquet": str(swaps_path),
            "slots_parquet": str(slots_path),
            "candidate_instruction_rows_all_programs": swaps_count,
            "decode_status_counts_all_programs": {str(row[0]): row[1] for row in status_rows},
            "program_status_counts": [
                {"decode_status": row[0], "row_count": row[1], "tx_count": row[2], "min_slot": row[3], "max_slot": row[4]}
                for row in program_rows
            ],
            "decoded_local_rows": decoded_key_counts[0],
            "decoded_local_transactions": decoded_key_counts[1],
            "duplicate_local_join_keys": decoded_key_counts[2],
        },
        "window_utc": {
            "first_present_block_time": first_time.isoformat() if first_time else None,
            "last_present_block_time": last_time.isoformat() if last_time else None,
            "block_month_start": month_start,
            "block_month_end_exclusive": month_end_exclusive,
        },
        "dune": {
            "status": "pending_external_query",
            "table": "dex_solana.trades",
            "rows": None,
            "query_id": None,
            "execution_id": None,
            "reason": "No Dune API key is configured in this environment; no query has been executed.",
        },
        "interpretation_limits": [
            "The Dune curated row has no swap instruction-name field, so rows for the CPMM program may include variants beyond local swap_base_input.",
            "Count discrepancy is not a measured accuracy/recall estimate until row-level keys and protocol scope are reviewed.",
            "Dune is an independent curated comparator, not absolute ground truth.",
        ],
    }


def compare(swaps_path: Path, slots_path: Path, dune_csv: Path, output_dir: Path, args: argparse.Namespace) -> dict[str, Any]:
    connection = duckdb.connect()
    try:
        local_rows = _local_rows(connection, swaps_path)
    finally:
        connection.close()

    with dune_csv.open("r", newline="", encoding="utf-8-sig") as handle:
        dune_rows = list(csv.DictReader(handle))

    local_by_key: dict[tuple[str, int | None, int | None], list[dict[str, Any]]] = defaultdict(list)
    dune_by_key: dict[tuple[str, int | None, int | None], list[dict[str, Any]]] = defaultdict(list)
    local_unkeyable: list[dict[str, Any]] = []
    dune_unkeyable: list[dict[str, Any]] = []
    for row in local_rows:
        key = _key(row.get("signature"), row.get("outer_instruction_index"), row.get("inner_instruction_index"))
        if key[0] and key[1] is not None:
            local_by_key[key].append(row)
        else:
            local_unkeyable.append(row)
    for row in dune_rows:
        key = _key(row.get("tx_id"), row.get("outer_instruction_index"), row.get("inner_instruction_index"))
        if key[0] and key[1] is not None:
            dune_by_key[key].append(row)
        else:
            dune_unkeyable.append(row)

    local_keys, dune_keys = set(local_by_key), set(dune_by_key)
    matched = local_keys & dune_keys
    mismatch_rows: list[dict[str, Any]] = []
    for side, rows in (("local_unkeyable", local_unkeyable), ("dune_unkeyable", dune_unkeyable)):
        for row in rows:
            mismatch_rows.append({"side": side, "row": row, "review_note": "Required signature/tx_id or outer instruction index is missing; row counted but not matchable."})
    for key in sorted(local_keys - dune_keys, key=str):
        mismatch_rows.append({"side": "local_only", "signature": key[0], "outer_instruction_index": key[1], "inner_instruction_index": key[2], "local": local_by_key[key][0], "dune": None, "review_note": "Decoder key absent from Dune result; inspect table/parser coverage and index semantics."})
    for key in sorted(dune_keys - local_keys, key=str):
        mismatch_rows.append({"side": "dune_only", "signature": key[0], "outer_instruction_index": key[1], "inner_instruction_index": key[2], "local": None, "dune": dune_by_key[key][0], "review_note": "Dune key absent from local decoded swap_base_input set; inspect local scope/decoder and Dune event semantics."})
    compared_one_to_one = 0
    content_mismatch_keys = 0
    content_mismatch_fields: Counter[str] = Counter()
    for key in sorted(matched, key=str):
        if len(local_by_key[key]) != 1 or len(dune_by_key[key]) != 1:
            continue
        compared_one_to_one += 1
        fields = _content_mismatches(local_by_key[key][0], dune_by_key[key][0])
        if fields:
            content_mismatch_keys += 1
            content_mismatch_fields.update(fields)
            mismatch_rows.append({
                "side": "matched_key_content_mismatch",
                "signature": key[0],
                "outer_instruction_index": key[1],
                "inner_instruction_index": key[2],
                "mismatched_fields": fields,
                "local": local_by_key[key][0],
                "dune": dune_by_key[key][0],
                "review_note": "The instruction key matched; review the listed mint, vault, and/or raw amount fields.",
            })
    for side, grouped in (("local", local_by_key), ("dune", dune_by_key)):
        for key, rows in grouped.items():
            if len(rows) > 1:
                mismatch_rows.append({"side": f"{side}_duplicate_key", "signature": key[0], "outer_instruction_index": key[1], "inner_instruction_index": key[2], "local": rows if side == "local" else None, "dune": rows if side == "dune" else None, "review_note": "Join key is not unique on this side; review before computing one-to-one agreement."})

    denominator = len(dune_keys)
    row_count_delta = len(local_rows) - len(dune_rows)
    absolute_discrepancy_pct = abs(row_count_delta) / len(dune_rows) * 100 if dune_rows else None
    matched_local_rows = sum(min(len(local_by_key[key]), len(dune_by_key[key])) for key in matched)
    summary = {
        "schema_version": "1.0.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": _local_preflight(swaps_path, slots_path)["scope"],
        "sources": {
            "local_swaps_parquet": str(swaps_path),
            "slots_parquet": str(slots_path),
            "dune_csv": str(dune_csv),
            "dune_query_id": args.dune_query_id,
            "dune_execution_id": args.dune_execution_id,
            "dune_executed_at_utc": args.dune_executed_at_utc,
        },
        "counts": {
            "local_decoded_instruction_rows": len(local_rows),
            "local_unique_join_keys": len(local_keys),
            "dune_export_rows": len(dune_rows),
            "dune_unique_join_keys": len(dune_keys),
            "matched_unique_keys": len(matched),
            "local_only_unique_keys": len(local_keys - dune_keys),
            "dune_only_unique_keys": len(dune_keys - local_keys),
            "local_unkeyable_rows": len(local_unkeyable),
            "dune_unkeyable_rows": len(dune_unkeyable),
            "matched_rows_one_to_one": matched_local_rows,
            "matched_keys_compared_one_to_one_for_content": compared_one_to_one,
            "matched_keys_with_content_mismatch": content_mismatch_keys,
            "content_mismatch_field_counts": dict(sorted(content_mismatch_fields.items())),
            "local_duplicate_keys": sum(len(rows) - 1 for rows in local_by_key.values() if len(rows) > 1),
            "dune_duplicate_keys": sum(len(rows) - 1 for rows in dune_by_key.values() if len(rows) > 1),
        },
        "count_comparison": {
            "signed_row_delta_local_minus_dune": row_count_delta,
            "absolute_row_count_discrepancy_percent_of_dune_rows": absolute_discrepancy_pct,
            "signed_unique_key_delta_local_minus_dune": len(local_keys) - len(dune_keys),
            "unique_key_discrepancy_percent_of_dune_unique_keys": abs(len(local_keys) - len(dune_keys)) / denominator * 100 if denominator else None,
            "target_percent": 1.0,
            "target_met": absolute_discrepancy_pct is not None and absolute_discrepancy_pct < 1.0,
        },
        "interpretation": "This is a row-key coverage plus token-field reconciliation. It is not detector precision/recall or ground-truth accuracy. Dune's curated table does not expose the Raydium instruction variant, so all count and field mismatches require classification.",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "comparison.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _write_csv(output_dir / "mismatches.csv", mismatch_rows)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--swaps", type=Path, required=True, help="Local swaps.parquet")
    parser.add_argument("--slots", type=Path, required=True, help="Local slots.parquet")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--dune-csv", type=Path, help="Optional Dune CSV export; if omitted, write local preflight only")
    parser.add_argument("--dune-query-id")
    parser.add_argument("--dune-execution-id")
    parser.add_argument("--dune-executed-at-utc")
    args = parser.parse_args()

    report = (
        compare(args.swaps, args.slots, args.dune_csv, args.output_dir, args)
        if args.dune_csv
        else _local_preflight(args.swaps, args.slots)
    )
    if not args.dune_csv:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "preflight.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
