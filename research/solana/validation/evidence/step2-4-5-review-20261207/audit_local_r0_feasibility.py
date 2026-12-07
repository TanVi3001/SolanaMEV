#!/usr/bin/env python3
"""Read-only audit of local Parquet footers and one complete R0 feasibility pilot.

The script reads Parquet metadata for all local derived files, then reads only
the decoded swap rows and raw blocks for the selected 256-slot pilot. It does
not contact RPC/CAR/HPC, write research data, or run counterfactual rules.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
from typing import Any

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[5]
SOL = ROOT / "research/solana"
DATA = SOL / "data"
HERE = Path(__file__).resolve().parent
RUN = DATA / "derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114"
RAW_RANGE = DATA / "raw/epoch=1064/slot_range=459652872-459653127"
FEE_BPS_DIAGNOSTIC = 25.0
R0_REL_ERROR_THRESHOLD = 0.001
PINNED_PYARROW_WHEEL_SHA256 = "5f681458e4fb81aefef50d3a8a432fe92f8480a87693616f9d95e95ceac8844c"

sys.path.insert(0, str(SOL / "replay"))
from m6_pool_math import CPMMPool  # noqa: E402


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_gzip_payload(path: Path) -> str:
    digest = hashlib.sha256()
    with gzip.open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def audit_parquet_footers() -> dict[str, Any]:
    files = sorted((DATA / "derived").rglob("*.parquet"))
    bad: list[dict[str, Any]] = []
    schemas: dict[tuple[str, ...], dict[str, Any]] = {}
    readable_rows = 0
    readable_bytes = 0
    all_fields: set[str] = set()
    for path in files:
        try:
            parquet = pq.ParquetFile(path)
        except Exception as error:  # record incomplete/invalid local attempts; never repair them here
            manifest_path = path.parent / "manifest.json"
            qc_path = path.parent / "qc.json"
            manifest = read_json(manifest_path) if manifest_path.is_file() else {}
            qc = read_json(qc_path) if qc_path.is_file() else {}
            bad.append({
                "path": path.resolve().relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "error_type": type(error).__name__,
                "error": str(error).splitlines()[0],
                "manifest_status": manifest.get("status", "missing"),
                "qc_status": (manifest.get("quality_control") or {}).get("status", qc.get("status", "missing")),
            })
            continue
        names = tuple(parquet.schema_arrow.names)
        all_fields.update(names)
        entry = schemas.setdefault(names, {"files": 0, "sample": path.resolve().relative_to(ROOT).as_posix()})
        entry["files"] += 1
        readable_rows += parquet.metadata.num_rows
        readable_bytes += path.stat().st_size
    reason_counts = Counter("undersized_footer" if item["bytes"] < 8 else "invalid_footer" for item in bad)
    status_counts = Counter(f"{item['manifest_status']}/{item['qc_status']}" for item in bad)
    return {
        "parquet_file_count": len(files),
        "readable_footer_count": len(files) - len(bad),
        "unreadable_footer_count": len(bad),
        "readable_footer_rows_sum_across_files": readable_rows,
        "readable_bytes_sum": readable_bytes,
        "unreadable_reason_counts": dict(reason_counts),
        "unreadable_run_status_counts": dict(status_counts),
        "unreadable_files": bad,
        "schema_groups": [
            {"file_count": item["files"], "sample": item["sample"], "columns": list(names)}
            for names, item in sorted(schemas.items(), key=lambda pair: (-pair[1]["files"], pair[0]))
        ],
        "direct_reserve_state_columns": sorted(
            name for name in all_fields
            if "reserve" in name.lower() or "pool_state" in name.lower() or "pre_slot" in name.lower()
        ),
        "transaction_balance_fields_present": {
            name: name in all_fields for name in ("pre_token_balances_json", "post_token_balances_json")
        },
        "vault_identifier_fields_present": {
            name: name in all_fields for name in ("input_vault", "output_vault")
        },
        "metadata_only": True,
    }


def balance_map(meta: dict[str, Any], which: str, keys: list[str]) -> dict[str, dict[str, Any]]:
    balances: dict[str, dict[str, Any]] = {}
    for item in meta.get(which) or []:
        index = item.get("accountIndex")
        if not isinstance(index, int) or index < 0 or index >= len(keys):
            continue
        amount = item.get("uiTokenAmount") or {}
        balances[keys[index]] = {
            "mint": item.get("mint"),
            "amount": int(amount.get("amount", "0")),
            "decimals": int(amount.get("decimals", 0)),
        }
    return balances


def audit_r0_pilot() -> dict[str, Any]:
    manifest_path = RUN / "manifest.json"
    qc_path = RUN / "qc.json"
    checkpoint_path = RAW_RANGE / "checkpoint.jsonl"
    manifest = read_json(manifest_path)
    qc = read_json(qc_path)
    checkpoint_ref = manifest.get("checkpoint") or {}
    checkpoint_sha = sha256_file(checkpoint_path) if checkpoint_path.is_file() else None
    checkpoint_rows = [
        json.loads(line) for line in checkpoint_path.read_text(encoding="utf-8").splitlines() if line.strip()
    ] if checkpoint_path.is_file() else []
    checkpoint_by_slot = {int(item["slot"]): item for item in checkpoint_rows}
    checkpoint_slot_counts = Counter(int(item["slot"]) for item in checkpoint_rows)
    checkpoint_duplicate_slots = sorted(slot for slot, count in checkpoint_slot_counts.items() if count > 1)
    checkpoint_status_counts = Counter(str(item.get("status")) for item in checkpoint_rows)

    integrity_errors: list[str] = []
    if manifest.get("status") != "complete" or qc.get("status") != "complete":
        integrity_errors.append("selected pilot manifest/QC is not complete")
    if checkpoint_sha != checkpoint_ref.get("sha256"):
        integrity_errors.append("checkpoint SHA-256 does not match manifest")
    expected_slots = set(range(int(manifest["slot_range"]["start_inclusive"]), int(manifest["slot_range"]["end_inclusive"]) + 1))
    checkpoint_slots = set(checkpoint_slot_counts)
    if checkpoint_duplicate_slots:
        integrity_errors.append("checkpoint contains duplicate slot rows")
    if checkpoint_slots != expected_slots:
        integrity_errors.append("checkpoint slot coverage differs from requested range")
    if checkpoint_status_counts.get("present", 0) != int(qc.get("present_block_count", -1)):
        integrity_errors.append("checkpoint present count differs from QC")
    if checkpoint_status_counts.get("skipped", 0) != int(qc.get("skipped_slot_count", -1)):
        integrity_errors.append("checkpoint skipped count differs from QC")
    parquet_checks: dict[str, Any] = {}
    for name, reference in (manifest.get("parquet") or {}).items():
        path = RUN / reference["path"]
        actual_sha = sha256_file(path) if path.is_file() else None
        actual_rows = pq.ParquetFile(path).metadata.num_rows if path.is_file() else None
        parquet_checks[name] = {
            "exists": path.is_file(),
            "sha256_matches_manifest": actual_sha == reference.get("sha256"),
            "rows_match_manifest": actual_rows == reference.get("rows"),
            "rows": actual_rows,
        }
        if actual_sha != reference.get("sha256") or actual_rows != reference.get("rows"):
            integrity_errors.append(f"{name}.parquet SHA or row count differs from manifest")

    swap_file = RUN / "swaps.parquet"
    all_status: Counter[str] = Counter()
    events: list[dict[str, Any]] = []
    columns = [
        "slot", "tx_index", "signature", "protocol", "product", "pool", "decode_status",
        "input_vault", "output_vault", "input_mint", "output_mint", "input_amount_raw",
        "output_amount_raw", "input_decimals", "output_decimals", "minimum_output_amount_raw",
        "raw_response_sha256",
    ]
    for batch in pq.ParquetFile(swap_file).iter_batches(batch_size=2048, columns=columns, use_threads=False):
        for row in batch.to_pylist():
            all_status[str(row.get("decode_status"))] += 1
            if str(row.get("decode_status", "")).lower() == "decoded":
                events.append(row)

    start = int(manifest["slot_range"]["start_inclusive"])
    end = int(manifest["slot_range"]["end_inclusive"]) + 1
    interior_start, interior_end = start + 8, end - 8
    by_slot: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        by_slot[int(event["slot"])].append(event)

    counts: Counter[str] = Counter()
    errors: list[float] = []
    exact_delta_errors: list[float] = []
    interior_errors: list[float] = []
    interior_exact_delta_errors: list[float] = []
    fee_failed = 0
    pools: set[str] = set()
    raw_bytes_used = 0
    used_raw_integrity_matches = 0
    used_raw_integrity_total = 0
    raw_response_hash_matches = 0
    raw_response_hash_total = 0
    raw_block_checksums: list[dict[str, Any]] = []

    for slot, slot_events in sorted(by_slot.items()):
        raw_path = RAW_RANGE / "blocks" / f"slot-{slot:012d}.json.gz"
        cached = checkpoint_by_slot.get(slot)
        if not raw_path.is_file() or cached is None or cached.get("status") != "present":
            counts["raw_or_checkpoint_missing"] += len(slot_events)
            integrity_errors.append(f"decoded slot {slot} has no present raw block/checkpoint row")
            continue
        raw_bytes_used += raw_path.stat().st_size
        used_raw_integrity_total += 1
        compressed_sha = sha256_file(raw_path)
        compressed_matches = compressed_sha == cached.get("gzip_sha256")
        payload_sha = sha256_gzip_payload(raw_path)
        payload_matches = payload_sha == cached.get("raw_response_sha256")
        raw_block_checksums.append({
            "slot": slot,
            "path": raw_path.resolve().relative_to(ROOT).as_posix(),
            "compressed_bytes": raw_path.stat().st_size,
            "gzip_sha256": compressed_sha,
            "checkpoint_gzip_sha256": cached.get("gzip_sha256"),
            "gzip_sha256_matches_checkpoint": compressed_matches,
            "payload_sha256": payload_sha,
            "checkpoint_payload_sha256": cached.get("raw_response_sha256"),
            "payload_sha256_matches_checkpoint": payload_matches,
        })
        if compressed_matches and payload_matches:
            used_raw_integrity_matches += 1
        else:
            integrity_errors.append(f"raw block checksum mismatch at decoded slot {slot}")
        with gzip.open(raw_path, "rt", encoding="utf-8") as stream:
            block = json.load(stream).get("result", {})
        transactions = block.get("transactions", [])
        for event in slot_events:
            if event.get("raw_response_sha256") == payload_sha:
                raw_response_hash_matches += 1
            raw_response_hash_total += 1
            index = int(event["tx_index"])
            if index >= len(transactions):
                counts["tx_index_out_of_range"] += 1
                continue
            wrapped = transactions[index]
            tx = wrapped.get("transaction", {})
            meta = wrapped.get("meta", {})
            signatures = tx.get("signatures", [])
            if not signatures or signatures[0] != event.get("signature"):
                counts["signature_mismatch"] += 1
                continue
            counts["signature_match"] += 1
            if meta.get("err") is not None:
                counts["onchain_failed"] += 1
                continue
            counts["onchain_success"] += 1
            if sum(item.get("signature") == event.get("signature") for item in slot_events) != 1:
                counts["multiple_decoded_rows_same_transaction"] += 1
                continue

            message_keys = tx.get("message", {}).get("accountKeys", [])
            keys = [item.get("pubkey") if isinstance(item, dict) else item for item in message_keys]
            loaded = meta.get("loadedAddresses") or {}
            keys.extend(loaded.get("writable", []))
            keys.extend(loaded.get("readonly", []))
            pre = balance_map(meta, "preTokenBalances", keys)
            post = balance_map(meta, "postTokenBalances", keys)
            iv, ov = event.get("input_vault"), event.get("output_vault")
            if not iv or not ov or any(vault not in pre or vault not in post for vault in (iv, ov)):
                counts["vault_pre_or_post_balance_missing"] += 1
                continue
            counts["vault_balances_resolved"] += 1
            decimals_in, decimals_out = int(event["input_decimals"]), int(event["output_decimals"])
            if (pre[iv]["mint"] != event.get("input_mint") or pre[ov]["mint"] != event.get("output_mint")
                    or pre[iv]["decimals"] != decimals_in or pre[ov]["decimals"] != decimals_out):
                counts["vault_mint_or_decimals_mismatch"] += 1
                continue
            counts["vault_mint_and_decimals_match"] += 1
            amount_in_raw, amount_out_raw = int(event["input_amount_raw"]), int(event["output_amount_raw"])
            exact_delta = (
                post[iv]["amount"] - pre[iv]["amount"] == amount_in_raw
                and pre[ov]["amount"] - post[ov]["amount"] == amount_out_raw
            )
            counts["vault_delta_exact"] += int(exact_delta)
            counts["vault_delta_mismatch"] += int(not exact_delta)
            pools.add(str(event.get("pool")))
            reserve_in = pre[iv]["amount"] / (10 ** decimals_in)
            reserve_out = pre[ov]["amount"] / (10 ** decimals_out)
            amount_in = amount_in_raw / (10 ** decimals_in)
            observed_out = amount_out_raw / (10 ** decimals_out)
            min_out = int(event.get("minimum_output_amount_raw") or 0) / (10 ** decimals_out)
            model = CPMMPool(reserve_in, reserve_out, fee_bps=FEE_BPS_DIAGNOSTIC)
            accepted, predicted_out, _ = model.swap("base_to_quote", amount_in, min_out)
            relative_error = abs(predicted_out - observed_out) / observed_out if accepted and observed_out > 0 else math.inf
            counts["formula_tested"] += 1
            counts["formula_pass_0_1pct"] += int(relative_error < R0_REL_ERROR_THRESHOLD)
            counts["formula_fail_0_1pct"] += int(relative_error >= R0_REL_ERROR_THRESHOLD)
            if math.isfinite(relative_error):
                errors.append(relative_error)
                if exact_delta:
                    exact_delta_errors.append(relative_error)
                if interior_start <= slot < interior_end:
                    interior_errors.append(relative_error)
                    if exact_delta:
                        interior_exact_delta_errors.append(relative_error)
            else:
                fee_failed += 1

    def error_summary(values: list[float]) -> dict[str, Any]:
        if not values:
            return {"n": 0, "pass_lt_0_1pct": 0, "fail_ge_0_1pct": 0}
        ordered = sorted(values)
        return {
            "n": len(ordered),
            "pass_lt_0_1pct": sum(value < R0_REL_ERROR_THRESHOLD for value in ordered),
            "fail_ge_0_1pct": sum(value >= R0_REL_ERROR_THRESHOLD for value in ordered),
            "mean_relative_error": statistics.mean(ordered),
            "median_relative_error": statistics.median(ordered),
            "p95_relative_error": ordered[int(0.95 * (len(ordered) - 1))],
            "max_relative_error": max(ordered),
        }

    blocks_on_disk = list((RAW_RANGE / "blocks").glob("slot-*.json.gz"))
    if len(blocks_on_disk) != int(qc.get("present_block_count", -1)):
        integrity_errors.append("raw block file count differs from QC present count")
    r0_formula_status = (
        "PASS"
        if counts["formula_tested"] > 0
        and counts["formula_fail_0_1pct"] == 0
        and fee_failed == 0
        else "FAIL"
    )
    # Transaction pre-balances are not a validated parent-slot state witness, so
    # the full R0 replay gate remains blocked even if the diagnostic passes.
    full_r0_status = "BLOCKED"
    return {
        "run_id": manifest.get("run_id"),
        "manifest_path": manifest_path.resolve().relative_to(ROOT).as_posix(),
        "manifest_sha256": sha256_file(manifest_path),
        "manifest_status": manifest.get("status"),
        "qc_status": qc.get("status"),
        "source": manifest.get("source", {}).get("access_mode"),
        "requested_slot_range_half_open": [start, end],
        "requested_slots": int(qc["slot_count_requested"]),
        "present_blocks": int(qc["present_block_count"]),
        "skipped_slots": int(qc["skipped_slot_count"]),
        "decode_status_counts": dict(all_status),
        "decoded_protocol_product": "Raydium CPMM",
        "decoded_swap_rows": len(events),
        "unique_pools_with_decoded_rows": len({str(event.get("pool")) for event in events}),
        "unique_slots_with_decoded_rows": len(by_slot),
        "w8_interior_half_open": [interior_start, interior_end],
        "w8_interior_decoded_rows": sum(1 for event in events if interior_start <= int(event["slot"]) < interior_end),
        "raw_block_files_present": len(blocks_on_disk),
        "decoded_raw_blocks_read": len(by_slot),
        "decoded_raw_bytes_read_compressed": raw_bytes_used,
        "decoded_raw_gzip_and_payload_hashes_match_checkpoint": used_raw_integrity_matches == used_raw_integrity_total,
        "decoded_raw_hash_matches": used_raw_integrity_matches,
        "decoded_raw_hash_total": used_raw_integrity_total,
        "decoded_rows_response_hash_matches": raw_response_hash_matches,
        "decoded_rows_response_hash_total": raw_response_hash_total,
        "parquet_manifest_checks": parquet_checks,
        "checkpoint_sha256_matches_manifest": checkpoint_sha == checkpoint_ref.get("sha256"),
        "checkpoint_rows": len(checkpoint_rows),
        "checkpoint_unique_slots": len(checkpoint_slots),
        "checkpoint_duplicate_slots": checkpoint_duplicate_slots,
        "checkpoint_status_counts": dict(checkpoint_status_counts),
        "checkpoint_slot_coverage_matches_requested_range": checkpoint_slots == expected_slots,
        "raw_block_checksums": raw_block_checksums,
        "transaction_checks": dict(counts),
        "unique_pools_with_resolved_pre_state": len(pools),
        "fee_bps_used_for_formula_diagnostic_only": FEE_BPS_DIAGNOSTIC,
        "r0_formula_threshold": R0_REL_ERROR_THRESHOLD,
        "formula_error_all_state_resolved": error_summary(errors),
        "formula_error_exact_vault_delta_only": error_summary(exact_delta_errors),
        "formula_error_w8_interior": error_summary(interior_errors),
        "formula_error_w8_interior_exact_vault_delta_only": error_summary(interior_exact_delta_errors),
        "r0_fixed_25bps_formula_qc": r0_formula_status,
        "r0_formula_nonfinite_or_rejected_count": fee_failed,
        "full_r0_replay_status": full_r0_status,
        "full_r0_replay_blockers": [
            "no verified parent-slot reserve state witness",
            "pool fee tier/config is unavailable in the selected dataset",
            "fixed 25 bps diagnostic failed the 0.1% output-error threshold",
        ],
        "full_replay_ran": False,
        "counterfactual_ran": False,
        "integrity_errors": integrity_errors,
        "scope_limitations": [
            "pre_token_balances are transaction pre-state, not a direct parent-slot pool-state snapshot",
            "the fee tier/config is not present in the decoded Parquet schema; 25 bps is only a diagnostic assumption",
            "unsupported/failed DEX instructions are not covered by the decoded-swap price check",
            "multiple decoded swap rows in one transaction are excluded from per-swap formula validation",
            "this check does not assign attacker/victim roles or measure sandwich loss",
        ],
        "pyarrow_version": __import__("pyarrow").__version__,
        "pinned_pyarrow_wheel_sha256": PINNED_PYARROW_WHEEL_SHA256,
        "footer_inventory": audit_parquet_footers(),
    }


def main() -> int:
    result = audit_r0_pilot()
    output = HERE / "local-r0-feasibility-audit.json"
    payload = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    output.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    (output.with_name(output.name + ".sha256")).write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(json.dumps({
        "output": output.resolve().relative_to(ROOT).as_posix(),
        "sha256": digest,
        "parquet_files": result["footer_inventory"]["parquet_file_count"],
        "readable_footers": result["footer_inventory"]["readable_footer_count"],
        "unreadable_footers": result["footer_inventory"]["unreadable_footer_count"],
        "decoded_swaps": result["decoded_swap_rows"],
        "transaction_prestate_formula": result["formula_error_all_state_resolved"],
        "exact_vault_delta_formula": result["formula_error_exact_vault_delta_only"],
        "interior_formula": result["formula_error_w8_interior"],
        "r0_fixed_25bps_formula_qc": result["r0_fixed_25bps_formula_qc"],
        "full_r0_replay_status": result["full_r0_replay_status"],
        "integrity_errors": result["integrity_errors"],
    }, indent=2))
    return 0 if not result["integrity_errors"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
