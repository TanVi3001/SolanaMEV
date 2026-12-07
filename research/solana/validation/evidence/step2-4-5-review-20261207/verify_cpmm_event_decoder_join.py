#!/usr/bin/env python3
"""Join decoded Raydium CPMM rows to hash-verified raw SwapEvent logs.

Reads only the existing 1064/256-slot Parquet pilot and the already-generated
whole-range raw-event audit. It does not access RPC/CAR/HPC or modify the
research dataset.
"""
from __future__ import annotations

import hashlib
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
RUN = ROOT / "research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114"
RAW = ROOT / "research/solana/data/raw/epoch=1064/slot_range=459652872-459653127"
RAW_AUDIT = HERE / "cpmm-swap-event-formula-audit-v1.json"
LEGACY_R0_AUDIT = HERE / "local-r0-feasibility-audit.json"
CPMM_PROTOCOL = "Raydium"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def key(row: dict[str, Any]) -> tuple[int, int, str, str]:
    pool = row.get("pool") or row.get("pool_id")
    return (int(row["slot"]), int(row["tx_index"]), str(row["signature"]), str(pool))


def amount_key(row: dict[str, Any]) -> tuple[tuple[int, int, str, str], str, str]:
    return (key(row), str(row.get("input_amount_raw") or ""), str(row.get("output_amount_raw") or ""))


def main() -> int:
    manifest_path = RUN / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    if manifest.get("status") != "complete" or manifest.get("slot_range") != {
        "start_inclusive": 459652872,
        "end_inclusive": 459653127,
        "slot_count": 256,
    }:
        raise ValueError("unexpected source manifest status or slot range")

    parquet_path = RUN / "swaps.parquet"
    parquet_sha = sha256_file(parquet_path)
    parquet_rows_expected = int(manifest["parquet"]["swaps"]["rows"])
    if parquet_sha != manifest["parquet"]["swaps"]["sha256"]:
        raise ValueError("swaps.parquet SHA-256 does not match run manifest")

    audit_sha = sha256_file(RAW_AUDIT)
    audit_sidecar = RAW_AUDIT.with_name(RAW_AUDIT.name + ".sha256")
    if audit_sha != audit_sidecar.read_text(encoding="ascii").split()[0]:
        raise ValueError("raw SwapEvent audit SHA-256 does not match sidecar")
    raw_audit = json.loads(RAW_AUDIT.read_text(encoding="utf-8"))
    if raw_audit.get("status") != "PASS":
        raise ValueError("raw SwapEvent audit is not PASS")

    columns = [
        "slot", "tx_index", "signature", "protocol", "product", "pool",
        "decode_status", "input_amount_raw", "output_amount_raw", "raw_response_sha256",
        "input_vault", "output_vault",
    ]
    decoded_rows: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    protocols: Counter[str] = Counter()
    products: Counter[str] = Counter()
    all_row_count = 0
    for batch in pq.ParquetFile(parquet_path).iter_batches(batch_size=2048, columns=columns, use_threads=False):
        for row in batch.to_pylist():
            all_row_count += 1
            status = str(row.get("decode_status") or "")
            status_counts[status] += 1
            if status.lower() != "decoded":
                continue
            decoded_rows.append(row)
            protocols[str(row.get("protocol") or "")] += 1
            products[str(row.get("product") or "")] += 1
    if all_row_count != parquet_rows_expected:
        raise ValueError(f"Parquet row count mismatch: expected {parquet_rows_expected}, read {all_row_count}")

    raw_events = raw_audit["event_rows"]
    success_exact_input = [row for row in raw_events if row["transaction_success"] and row["base_input"]]
    success_exact_output = [row for row in raw_events if row["transaction_success"] and not row["base_input"]]
    raw_input_counts = Counter(key(row) for row in success_exact_input)
    decoded_counts = Counter(key(row) for row in decoded_rows)
    raw_output_counts = Counter(key(row) for row in success_exact_output)

    matched_key_rows = sum(min(count, raw_input_counts.get(row_key, 0)) for row_key, count in decoded_counts.items())
    decoder_only = [
        {"slot": row_key[0], "tx_index": row_key[1], "signature": row_key[2], "pool": row_key[3], "unmatched_rows": count - raw_input_counts.get(row_key, 0)}
        for row_key, count in sorted(decoded_counts.items())
        if count > raw_input_counts.get(row_key, 0)
    ]
    raw_input_only = [
        {"slot": row_key[0], "tx_index": row_key[1], "signature": row_key[2], "pool": row_key[3], "unmatched_events": count - decoded_counts.get(row_key, 0)}
        for row_key, count in sorted(raw_input_counts.items())
        if count > decoded_counts.get(row_key, 0)
    ]

    # Compare amount pairs as multisets because one transaction may emit more
    # than one CPMM event for the same pool.
    raw_amount_counts = Counter(amount_key(row) for row in success_exact_input)
    decoder_amount_counts = Counter(amount_key(row) for row in decoded_rows)
    amount_matches = sum(min(count, raw_amount_counts.get(row_key, 0)) for row_key, count in decoder_amount_counts.items())
    decoder_amount_only = sum(max(0, count - raw_amount_counts.get(row_key, 0)) for row_key, count in decoder_amount_counts.items())
    raw_amount_only = sum(max(0, count - decoder_amount_counts.get(row_key, 0)) for row_key, count in raw_amount_counts.items())

    decoder_by_key: dict[tuple[int, int, str, str], list[dict[str, Any]]] = defaultdict(list)
    raw_by_key: dict[tuple[int, int, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in decoded_rows:
        decoder_by_key[key(row)].append(row)
    for row in success_exact_input:
        raw_by_key[key(row)].append(row)
    amount_mismatches: list[dict[str, Any]] = []
    for row_key in sorted(set(decoder_by_key) | set(raw_by_key)):
        drows = sorted(decoder_by_key.get(row_key, []), key=lambda row: (str(row.get("input_amount_raw")), str(row.get("output_amount_raw"))))
        erows = sorted(raw_by_key.get(row_key, []), key=lambda row: int(row.get("event_ordinal", 0)))
        for decoded, event in zip(drows, erows):
            decoded_input = str(decoded.get("input_amount_raw") or "")
            decoded_output = str(decoded.get("output_amount_raw") or "")
            event_input = int(event["input_amount_raw"])
            event_output = int(event["output_amount_raw"])
            input_transfer_fee = int(event.get("input_transfer_fee_raw") or 0)
            output_transfer_fee = int(event.get("output_transfer_fee_raw") or 0)
            if decoded_input != str(event_input) or decoded_output != str(event_output):
                amount_mismatches.append({
                    "slot": row_key[0],
                    "tx_index": row_key[1],
                    "signature": row_key[2],
                    "pool": row_key[3],
                    "input_vault": decoded.get("input_vault"),
                    "output_vault": decoded.get("output_vault"),
                    "decoder_input_amount_raw": decoded_input,
                    "event_input_amount_raw": event_input,
                    "event_input_transfer_fee_raw": input_transfer_fee,
                    "decoder_input_equals_event_input_plus_transfer_fee": decoded_input == str(event_input + input_transfer_fee),
                    "decoder_output_amount_raw": decoded_output,
                    "event_output_amount_raw": event_output,
                    "event_output_transfer_fee_raw": output_transfer_fee,
                    "decoder_output_equals_event_output_minus_transfer_fee": decoded_output == str(event_output - output_transfer_fee),
                    "event_creator_fee_raw": int(event.get("creator_fee_raw") or 0),
                    "event_sha256": event["event_sha256"],
                })

    hashes_by_slot = {int(row["slot"]): row for row in raw_audit["verified_block_hashes"]}
    row_hash_matches = 0
    row_hash_missing = 0
    for row in decoded_rows:
        raw_hash = hashes_by_slot.get(int(row["slot"]))
        if raw_hash and row.get("raw_response_sha256") == raw_hash["raw_response_sha256"]:
            row_hash_matches += 1
        else:
            row_hash_missing += 1

    checkpoint = {
        int(row["slot"]): row
        for line in (RAW / "checkpoint.jsonl").read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
        for row in [json.loads(line)]
    }
    checkpoint_path = RAW / "checkpoint.jsonl"
    checkpoint_sha = sha256_file(checkpoint_path)
    if checkpoint_sha != raw_audit["source"]["checkpoint_sha256"]:
        raise ValueError("raw checkpoint SHA-256 does not match raw-event audit source")
    block_hash_by_slot = {int(row["slot"]): row for row in raw_audit["verified_block_hashes"]}
    tx_events: dict[tuple[int, int, str], list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for row_key in sorted(set(decoder_by_key) & set(raw_by_key)):
        drows = decoder_by_key[row_key]
        erows = sorted(raw_by_key[row_key], key=lambda row: int(row.get("event_ordinal", 0)))
        for decoded, event in zip(drows, erows):
            tx_events[(row_key[0], row_key[1], row_key[2])].append((decoded, event))

    def token_amounts(balance_rows: list[dict[str, Any]], keys: list[str]) -> dict[str, int]:
        amounts: dict[str, int] = {}
        for balance in balance_rows or []:
            index = balance.get("accountIndex")
            if not isinstance(index, int) or not (0 <= index < len(keys)):
                continue
            token_amount = (balance.get("uiTokenAmount") or {}).get("amount")
            if token_amount is not None:
                amounts[keys[index]] = int(token_amount)
        return amounts

    vault_checks: list[dict[str, Any]] = []
    raw_block_cache: dict[int, dict[str, Any]] = {}
    for (slot, tx_index, signature), matched in sorted(tx_events.items()):
        if slot not in raw_block_cache:
            path = RAW / "blocks" / f"slot-{slot:012d}.json.gz"
            compressed = path.read_bytes()
            raw_payload = gzip.decompress(compressed)
            expected_hash = block_hash_by_slot.get(slot) or {}
            if sha256_bytes(compressed) != expected_hash.get("gzip_sha256") or sha256_bytes(raw_payload) != expected_hash.get("raw_response_sha256"):
                raise ValueError(f"raw block integrity mismatch while checking slot {slot}")
            raw_block_cache[slot] = json.loads(raw_payload).get("result") or {}
        transactions = raw_block_cache[slot].get("transactions") or []
        if not (0 <= tx_index < len(transactions)):
            vault_checks.append({"slot": slot, "tx_index": tx_index, "signature": signature, "status": "TX_INDEX_MISSING"})
            continue
        wrapped = transactions[tx_index]
        tx = wrapped.get("transaction") or {}
        meta = wrapped.get("meta") or {}
        signatures = tx.get("signatures") or []
        if not signatures or signatures[0] != signature or meta.get("err") is not None:
            vault_checks.append({"slot": slot, "tx_index": tx_index, "signature": signature, "status": "SIGNATURE_OR_STATUS_MISMATCH"})
            continue
        message = tx.get("message") or {}
        keys = [entry.get("pubkey") if isinstance(entry, dict) else entry for entry in message.get("accountKeys") or []]
        loaded = meta.get("loadedAddresses") or {}
        keys.extend(loaded.get("writable") or [])
        keys.extend(loaded.get("readonly") or [])
        pre = token_amounts(meta.get("preTokenBalances") or [], keys)
        post = token_amounts(meta.get("postTokenBalances") or [], keys)
        expected_delta: Counter[str] = Counter()
        for decoded, event in matched:
            input_vault = decoded.get("input_vault")
            output_vault = decoded.get("output_vault")
            if input_vault and output_vault:
                expected_delta[str(input_vault)] += int(event["input_amount_raw"])
                expected_delta[str(output_vault)] -= int(event["output_amount_raw"])
        for vault, expected in sorted(expected_delta.items()):
            if vault not in pre and vault not in post:
                vault_checks.append({"slot": slot, "tx_index": tx_index, "signature": signature, "vault": vault, "expected_delta_raw": expected, "status": "BALANCE_MISSING_BOTH_SIDES"})
                continue
            # Solana omits zero token balances on the side where a token
            # account is first created or closed. Treat that absent side as
            # zero only when the other side contains the vault's balance.
            actual = post.get(vault, 0) - pre.get(vault, 0)
            vault_checks.append({
                "slot": slot,
                "tx_index": tx_index,
                "signature": signature,
                "vault": vault,
                "expected_delta_raw": expected,
                "actual_delta_raw": actual,
                "pre_balance_present": vault in pre,
                "post_balance_present": vault in post,
                "delta_exact": actual == expected,
                "status": "PASS" if actual == expected else "DELTA_MISMATCH",
            })
    vault_status_counts = Counter(row["status"] for row in vault_checks)
    delta_exact_count = sum(row.get("delta_exact") is True for row in vault_checks)
    vault_by_tx_account = {
        (row["slot"], row["tx_index"], row["signature"], row.get("vault")): row
        for row in vault_checks
    }
    decoded_by_tx: dict[tuple[int, int, str], list[dict[str, Any]]] = defaultdict(list)
    for row in decoded_rows:
        decoded_by_tx[(int(row["slot"]), int(row["tx_index"]), str(row["signature"]))].append(row)
    legacy_single_row_checks = 0
    legacy_single_row_mismatches = 0
    fee_adjusted_vault_reconciliations: list[dict[str, Any]] = []
    for (slot, tx_index, signature), matched in sorted(tx_events.items()):
        if len(decoded_by_tx[(slot, tx_index, signature)]) != 1 or len(matched) != 1:
            continue
        decoded, event = matched[0]
        input_check = vault_by_tx_account.get((slot, tx_index, signature, decoded.get("input_vault")))
        output_check = vault_by_tx_account.get((slot, tx_index, signature, decoded.get("output_vault")))
        if input_check is None or output_check is None or input_check.get("actual_delta_raw") is None or output_check.get("actual_delta_raw") is None:
            continue
        legacy_single_row_checks += 1
        decoded_input = int(decoded["input_amount_raw"])
        decoded_output = int(decoded["output_amount_raw"])
        input_actual = int(input_check["actual_delta_raw"])
        output_actual = int(output_check["actual_delta_raw"])
        legacy_mismatch = decoded_input != input_actual or -decoded_output != output_actual
        legacy_single_row_mismatches += int(legacy_mismatch)
        fee = int(event.get("input_transfer_fee_raw") or 0)
        if decoded_input != int(event["input_amount_raw"]) or fee:
            fee_adjusted_vault_reconciliations.append({
                "slot": slot,
                "tx_index": tx_index,
                "signature": signature,
                "decoder_gross_input_raw": decoded_input,
                "event_and_vault_net_input_raw": int(event["input_amount_raw"]),
                "logged_input_transfer_fee_raw": fee,
                "gross_minus_net_equals_fee": decoded_input - input_actual == fee,
                "decoder_output_raw": decoded_output,
                "event_and_vault_output_raw": int(event["output_amount_raw"]),
                "output_delta_exact": -decoded_output == output_actual == -int(event["output_amount_raw"]),
                "legacy_row_level_comparison_would_flag_input": decoded_input != input_actual,
                "status": "PASS" if decoded_input - input_actual == fee and -decoded_output == output_actual == -int(event["output_amount_raw"]) else "FAIL",
            })

    legacy_r0_sha256 = sha256_file(LEGACY_R0_AUDIT)
    legacy_r0_sidecar = LEGACY_R0_AUDIT.with_name(LEGACY_R0_AUDIT.name + ".sha256")
    if legacy_r0_sha256 != legacy_r0_sidecar.read_text(encoding="ascii").split()[0]:
        raise ValueError("legacy R0 feasibility audit SHA-256 does not match sidecar")
    legacy_r0_audit = json.loads(LEGACY_R0_AUDIT.read_text(encoding="utf-8"))
    legacy_reported_checks = int(legacy_r0_audit["transaction_checks"]["vault_balances_resolved"])
    legacy_reported_mismatches = int(legacy_r0_audit["transaction_checks"]["vault_delta_mismatch"])
    transfer_fee_reconciled = sum(
        row["decoder_input_equals_event_input_plus_transfer_fee"]
        and row["decoder_output_equals_event_output_minus_transfer_fee"]
        for row in amount_mismatches
    )
    amount_pairs_unreconciled = len(amount_mismatches) - transfer_fee_reconciled
    checkpoint_hash_matches = sum(
        bool(row.get("gzip_matches_checkpoint")) and bool(row.get("raw_response_matches_checkpoint"))
        for row in raw_audit["verified_block_hashes"]
    )

    result_status = "PASS" if (
        len(decoded_rows) == 176
        and len(success_exact_input) == 176
        and matched_key_rows == 176
        and not decoder_only
        and not raw_input_only
        and row_hash_matches == len(decoded_rows)
        and row_hash_missing == 0
        and protocols == Counter({CPMM_PROTOCOL: len(decoded_rows)})
        and products == Counter({"CPMM": len(decoded_rows)})
        and amount_matches + transfer_fee_reconciled == len(decoded_rows)
        and amount_pairs_unreconciled == 0
        and len(fee_adjusted_vault_reconciliations) == 14
        and all(row["status"] == "PASS" for row in fee_adjusted_vault_reconciliations)
        and legacy_single_row_checks == legacy_reported_checks == 170
        and legacy_single_row_mismatches == legacy_reported_mismatches == 14
        and len(vault_checks) > 0
        and delta_exact_count == len(vault_checks)
        and not (vault_status_counts - Counter({"PASS": len(vault_checks)}))
        and checkpoint_hash_matches == len(raw_audit["verified_block_hashes"])
    ) else "PARTIAL"

    result = {
        "check_id": "m2-step245-cpmm-decoder-raw-event-join-v1",
        "status": result_status,
        "interpretation": "PASS means each decoded exact-input Raydium CPMM Parquet row joins to one committed raw SwapEvent by slot, transaction index, signature, and pool; raw payload hashes match the frozen checkpoint; event amounts reconcile directly or through the logged input transfer fee; and aggregated per-transaction vault deltas match raw pre/post token balances. This is an independent data consistency check, not full execution replay, historical binary/config proof, economic labeling, or counterfactual analysis.",
        "sources": {
            "run_manifest": "research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114/manifest.json",
            "run_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "swaps_parquet": "research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114/swaps.parquet",
            "swaps_parquet_sha256": parquet_sha,
            "swaps_parquet_manifest_rows": parquet_rows_expected,
            "raw_event_audit_sha256": audit_sha,
            "raw_event_source_checkpoint_sha256": raw_audit["source"]["checkpoint_sha256"],
            "checkpoint_sha256_verified": checkpoint_sha,
            "legacy_r0_audit_sha256": legacy_r0_sha256,
            "pyarrow_version": __import__("pyarrow").__version__,
        },
        "summary": {
            "parquet_rows_read": all_row_count,
            "decode_status_counts": dict(sorted(status_counts.items())),
            "decoded_rows": len(decoded_rows),
            "decoded_protocol_counts": dict(sorted(protocols.items())),
            "decoded_product_counts": dict(sorted(products.items())),
            "committed_raw_exact_input_event_logs": len(success_exact_input),
            "committed_raw_exact_output_event_logs": len(success_exact_output),
            "committed_exact_input_unique_keys": len(raw_input_counts),
            "decoded_unique_keys": len(decoded_counts),
            "decoded_rows_joined_by_slot_tx_signature_pool": matched_key_rows,
            "decoder_rows_without_raw_exact_input_event": sum(item["unmatched_rows"] for item in decoder_only),
            "raw_exact_input_events_without_decoder_row": sum(item["unmatched_events"] for item in raw_input_only),
            "amount_pair_matches": amount_matches,
            "decoder_amount_pairs_without_raw_event_match": decoder_amount_only,
            "raw_amount_pairs_without_decoder_match": raw_amount_only,
            "decoded_rows_with_raw_payload_hash_match": row_hash_matches,
            "decoded_rows_with_missing_or_mismatched_raw_payload_hash": row_hash_missing,
            "checkpoint_raw_payload_hashes_matching_audit": checkpoint_hash_matches,
            "checkpoint_raw_payload_hashes_checked": len(raw_audit["verified_block_hashes"]),
            "amount_pairs_direct_exact": amount_matches,
            "amount_pairs_reconciled_by_logged_transfer_fee": transfer_fee_reconciled,
            "amount_pairs_unreconciled": amount_pairs_unreconciled,
            "transaction_vaults_checked": len(vault_checks),
            "transaction_vault_deltas_exact": delta_exact_count,
            "transaction_vault_delta_checks_all_exact": bool(vault_checks) and delta_exact_count == len(vault_checks),
            "legacy_single_row_vault_checks_reconstructed": legacy_single_row_checks,
            "legacy_single_row_vault_mismatches_reconstructed": legacy_single_row_mismatches,
            "legacy_single_row_vault_mismatches_reported": legacy_reported_mismatches,
            "transfer_fee_adjusted_vault_reconciliations": len(fee_adjusted_vault_reconciliations),
            "transfer_fee_adjusted_vault_reconciliations_all_pass": bool(fee_adjusted_vault_reconciliations) and all(row["status"] == "PASS" for row in fee_adjusted_vault_reconciliations),
            "transaction_vault_delta_status_counts": dict(sorted(vault_status_counts.items())),
        },
        "decoder_only_keys": decoder_only,
        "raw_exact_input_only_keys": raw_input_only,
        "amount_comparison_mismatches": amount_mismatches,
        "transfer_fee_adjusted_vault_reconciliations": fee_adjusted_vault_reconciliations,
        "transaction_vault_delta_checks": vault_checks,
        "exact_output_keys_not_joined_as_exact_input": [
            {"slot": row_key[0], "tx_index": row_key[1], "signature": row_key[2], "pool": row_key[3], "event_count": count}
            for row_key, count in sorted(raw_output_counts.items())
            if not decoded_counts.get(row_key)
        ],
    }
    output = HERE / "cpmm-event-decoder-join-v1.json"
    encoded = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    output.write_bytes(encoded)
    digest = hashlib.sha256(encoded).hexdigest()
    output.with_name(output.name + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii", newline="\n")
    print(json.dumps({"output": output.resolve().relative_to(ROOT).as_posix(), "sha256": digest, "status": result_status, "summary": result["summary"]}, indent=2, sort_keys=True))
    return 0 if result_status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
