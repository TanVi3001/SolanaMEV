#!/usr/bin/env python3
"""Deterministically spot-check a bounded Tier-A pilot against public Solana RPC."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pyarrow.parquet as pq


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENDPOINT = "https://api.mainnet-beta.solana.com"


def request_block(endpoint: str, slot: int, timeout: int) -> dict[str, Any]:
    body = json.dumps({
        "jsonrpc": "2.0",
        "id": f"m2-01-{slot}",
        "method": "getBlock",
        "params": [slot, {
            "encoding": "json",
            "transactionDetails": "full",
            "rewards": False,
            "commitment": "finalized",
            "maxSupportedTransactionVersion": 1,
        }],
    }, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "SolanaMEV-M2-01-spotcheck/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response_body = response.read()
            status = response.status
    except urllib.error.HTTPError as error:
        response_body = error.read()
        status = error.code
    except Exception as error:
        return {"http_status": None, "error": f"{type(error).__name__}: {error}", "body_sha256": None, "body_bytes": 0}
    try:
        payload = json.loads(response_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        return {
            "http_status": status,
            "error": f"invalid JSON response: {type(error).__name__}: {error}",
            "body_sha256": hashlib.sha256(response_body).hexdigest(),
            "body_bytes": len(response_body),
        }
    result = payload.get("result")
    rpc_error = payload.get("error")
    return {
        "http_status": status,
        "error": rpc_error or (None if isinstance(result, dict) else "RPC returned null/non-object block"),
        "body_sha256": hashlib.sha256(response_body).hexdigest(),
        "body_bytes": len(response_body),
        "block": result if isinstance(result, dict) else None,
    }


def compare_block(
    slot: int,
    local_slot: dict[str, Any],
    local_transactions: list[dict[str, Any]],
    fetched: dict[str, Any],
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "slot": slot,
        "http_status": fetched["http_status"],
        "response_body_sha256": fetched["body_sha256"],
        "response_body_bytes": fetched["body_bytes"],
    }
    if fetched.get("error") or fetched.get("block") is None:
        result.update({"status": "not_verified", "reason": fetched.get("error")})
        return result

    block = fetched["block"]
    rpc_transactions = block.get("transactions") or []
    local_transactions = sorted(local_transactions, key=lambda row: int(row["tx_index"]))
    local_signatures = [str(row["signature"]) for row in local_transactions]
    rpc_signatures: list[str | None] = []
    rpc_fee_status: list[tuple[int | None, str]] = []
    missing_meta = 0
    for entry in rpc_transactions:
        transaction = entry.get("transaction") or {}
        signatures = transaction.get("signatures") or []
        rpc_signatures.append(str(signatures[0]) if signatures else None)
        meta = entry.get("meta")
        if not isinstance(meta, dict):
            missing_meta += 1
            rpc_fee_status.append((None, "unknown"))
        else:
            rpc_fee_status.append((int(meta["fee"]) if meta.get("fee") is not None else None,
                                   "success" if meta.get("err") is None else "failed"))

    signature_order_match = rpc_signatures == local_signatures
    fee_status_mismatch_count = 0
    mismatch_examples: list[dict[str, Any]] = []
    for index, (local, rpc) in enumerate(zip(local_transactions, rpc_fee_status)):
        if int(local["fee_lamports"]) != rpc[0] or str(local["transaction_status"]) != rpc[1]:
            fee_status_mismatch_count += 1
            if len(mismatch_examples) < 5:
                mismatch_examples.append({
                    "tx_index": index,
                    "signature": local["signature"],
                    "local_fee_lamports": int(local["fee_lamports"]),
                    "rpc_fee_lamports": rpc[0],
                    "local_status": local["transaction_status"],
                    "rpc_status": rpc[1],
                })

    metadata_checks: dict[str, bool | None] = {}
    for rpc_key, local_key in (
        ("blockTime", "block_time_unix"),
        ("parentSlot", "parent_slot"),
        ("blockHeight", "block_height"),
    ):
        rpc_value = block.get(rpc_key)
        local_value = local_slot.get(local_key)
        metadata_checks[rpc_key] = None if rpc_value is None or local_value is None else int(rpc_value) == int(local_value)

    checks = {
        "transaction_count": len(rpc_transactions) == len(local_transactions),
        "ordered_signatures": signature_order_match,
        "all_transaction_fee_and_status": fee_status_mismatch_count == 0 and missing_meta == 0,
        **{key: value for key, value in metadata_checks.items() if value is not None},
    }
    result.update({
        "status": "verified" if checks and all(checks.values()) else "mismatch",
        "checks": checks,
        "local_transaction_count": len(local_transactions),
        "rpc_transaction_count": len(rpc_transactions),
        "signature_order_match": signature_order_match,
        "transaction_fee_status_mismatch_count": fee_status_mismatch_count,
        "transactions_missing_meta": missing_meta,
        "metadata_checks": metadata_checks,
        "mismatch_examples": mismatch_examples,
    })
    return result


def run_spotcheck(run_dir: Path, output: Path, endpoint: str, sample_count: int, seed: int, timeout: int) -> dict[str, Any]:
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    epoch = int(manifest["epoch"])
    slots_path = run_dir / "slots.parquet"
    transactions_path = run_dir / "transactions.parquet"
    slot_rows = pq.read_table(slots_path, columns=["epoch", "slot", "block_status", "block_time_unix", "parent_slot", "block_height"]).to_pylist()
    if any(int(row["epoch"]) != epoch for row in slot_rows):
        raise ValueError("slots.parquet epoch values do not match manifest.json")
    present_rows = sorted((row for row in slot_rows if row["block_status"] == "present"), key=lambda row: int(row["slot"]))
    if sample_count < 1 or sample_count > 4:
        raise ValueError("sample_count must be in [1, 4] to keep this an explicitly bounded spot-check")
    if sample_count > len(present_rows):
        raise ValueError("sample_count exceeds the number of present blocks")
    selected = sorted(random.Random(seed).sample(present_rows, sample_count), key=lambda row: int(row["slot"]))

    tx_rows = pq.read_table(transactions_path, columns=["slot", "tx_index", "signature", "transaction_status", "fee_lamports"]).to_pylist()
    tx_by_slot: dict[int, list[dict[str, Any]]] = {}
    for row in tx_rows:
        tx_by_slot.setdefault(int(row["slot"]), []).append(row)

    checks: list[dict[str, Any]] = []
    for index, slot_row in enumerate(selected):
        slot = int(slot_row["slot"])
        checks.append(compare_block(slot, slot_row, tx_by_slot.get(slot, []), request_block(endpoint, slot, timeout)))
        if index + 1 < len(selected):
            time.sleep(0.35)

    verified = sum(item["status"] == "verified" for item in checks)
    mismatches = sum(item["status"] == "mismatch" for item in checks)
    report = {
        "schema_version": "solanamev.m2_01.rpc_spotcheck.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "status": "complete" if verified == sample_count else "partial_not_verified" if mismatches == 0 else "mismatch",
        "source": {
            "name": "Solana Labs public mainnet JSON-RPC",
            "endpoint_host": urlsplit(endpoint).hostname,
            "method": "getBlock",
            "commitment": "finalized",
            "transaction_details": "full",
            "max_supported_transaction_version": 1,
            "independent_of_local_car_reader": True,
            "note": "This is a bounded raw-chain spot-check, not a Dune comparison or a second independent RPC provider.",
        },
        "scope": {
            "run_directory": run_dir.relative_to(PROJECT_ROOT).as_posix(),
            "epoch": epoch,
            "slot_range": [min(int(row["slot"]) for row in slot_rows), max(int(row["slot"]) for row in slot_rows) + 1],
            "sample_count": sample_count,
            "seed": seed,
            "selection": "uniform sample without replacement from the present slots in the local slots.parquet",
        },
        "summary": {
            "verified_blocks": verified,
            "mismatched_blocks": mismatches,
            "not_verified_blocks": sample_count - verified - mismatches,
            "checks_per_block": ["transaction count", "ordered signatures", "all transaction fee/status", "block time", "parent slot", "block height when RPC provides it"],
        },
        "checks": checks,
        "limitations": [
            "Only the deterministic sample is checked; this does not validate every block or the full epoch.",
            "The public shared RPC may prune history, rate-limit, or omit a metadata field; those outcomes are not counted as a pass.",
            "A successful public-RPC spot-check does not establish Dune coverage or complete Tier-A acceptance.",
        ],
        "artifacts": {
            "local_slots_sha256": hashlib.sha256(slots_path.read_bytes()).hexdigest(),
            "local_transactions_sha256": hashlib.sha256(transactions_path.read_bytes()).hexdigest(),
            "output_path": output.relative_to(PROJECT_ROOT).as_posix(),
        },
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--sample-count", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261114)
    parser.add_argument("--timeout-seconds", type=int, default=30)
    args = parser.parse_args()
    if not args.endpoint.startswith("https://"):
        parser.error("--endpoint must use HTTPS")
    run_dir = args.run_dir if args.run_dir.is_absolute() else PROJECT_ROOT / args.run_dir
    output = args.output if args.output.is_absolute() else PROJECT_ROOT / args.output
    if not run_dir.is_dir():
        parser.error(f"run directory does not exist: {run_dir}")
    output.parent.mkdir(parents=True, exist_ok=True)
    report = run_spotcheck(run_dir, output, args.endpoint, args.sample_count, args.seed, args.timeout_seconds)
    encoded = (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_bytes(encoded)
    temporary.replace(output)
    digest = hashlib.sha256(encoded).hexdigest()
    output.with_suffix(output.suffix + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(json.dumps({"report": output.relative_to(PROJECT_ROOT).as_posix(), "sha256": digest, "status": report["status"], "summary": report["summary"], "checks": report["checks"]}, indent=2, ensure_ascii=False))
    return 0 if report["status"] == "complete" else 2 if report["status"] == "mismatch" else 1


if __name__ == "__main__":
    raise SystemExit(main())
