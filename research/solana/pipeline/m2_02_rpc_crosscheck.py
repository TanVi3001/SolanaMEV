#!/usr/bin/env python3
"""Compare one stored mainnet block from each Tier-B sample stratum to public RPC."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RPC = "https://api.mainnet-beta.solana.com"


def rpc_get_block(endpoint: str, slot: int, timeout: int) -> tuple[int | None, dict[str, Any] | None, str | None]:
    request = urllib.request.Request(
        endpoint,
        data=json.dumps({
            "jsonrpc": "2.0",
            "id": f"m2-02-{slot}",
            "method": "getBlock",
            "params": [slot, {
                "encoding": "json",
                "transactionDetails": "full",
                "rewards": False,
                "maxSupportedTransactionVersion": 0,
            }],
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.status
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, None, f"HTTP {error.code}: {error.reason}"
    except Exception as error:
        return None, None, f"{type(error).__name__}: {error}"
    if payload.get("error"):
        return status, None, json.dumps(payload["error"], ensure_ascii=False)
    if not isinstance(payload.get("result"), dict):
        return status, None, "RPC result was null or not a block object"
    return status, payload["result"], None


def _signatures(block: dict[str, Any]) -> list[str]:
    output: list[str] = []
    for entry in block.get("transactions") or []:
        transaction = entry.get("transaction") or {}
        signatures = transaction.get("signatures") or []
        if not signatures:
            raise ValueError("RPC block transaction is missing its first signature")
        output.append(str(signatures[0]))
    return output


def crosscheck_range_dirs(range_dirs: list[Path], *, endpoint: str, timeout: int = 30) -> dict[str, Any]:
    import pyarrow.parquet as pq

    checked: list[dict[str, Any]] = []
    for directory in range_dirs:
        wrapper = json.loads((directory / "j1_range_manifest.json").read_text(encoding="utf-8"))
        if wrapper.get("cohort_id") != "tier-b-sampled" or wrapper.get("is_buffer") is not False:
            continue
        slots = pq.read_table(directory / "slots.parquet", columns=["slot", "block_status"]).to_pylist()
        present = [int(row["slot"]) for row in slots if row["block_status"] == "present"]
        item: dict[str, Any] = {
            "epoch": int(wrapper["epoch"]),
            "stratum": wrapper["stratum"],
            "cluster_id": wrapper["cluster_id"],
            "cohort_id": wrapper["cohort_id"],
            "is_buffer": False,
            "range_id": wrapper["range_id"],
            "status": "not_verified",
        }
        if not present:
            item["reason"] = "sample cluster had no present block to cross-check"
            checked.append(item)
            continue
        slot = present[0]
        item["slot"] = slot
        tx_rows = pq.read_table(directory / "transactions.parquet").to_pylist()
        expected_rows = sorted((row for row in tx_rows if int(row["slot"]) == slot), key=lambda row: int(row["tx_index"]))
        status, block, error = rpc_get_block(endpoint, slot, timeout)
        item["http_status"] = status
        if error or block is None:
            item["reason"] = error or "no result"
            checked.append(item)
            continue
        try:
            rpc_signatures = _signatures(block)
        except Exception as exception:
            item["reason"] = f"{type(exception).__name__}: {exception}"
            checked.append(item)
            continue
        local_signatures = [str(row["signature"]) for row in expected_rows]
        response_slot = block.get("slot")
        slot_identity_matches = response_slot is None or int(response_slot) == slot
        item["slot_identity"] = {
            "requested_slot": slot,
            "response_slot": response_slot,
            "basis": (
                "getBlock returned a block object for the requested slot; this RPC response schema omits a slot echo"
                if response_slot is None else "response slot field"
            ),
            "matches": slot_identity_matches,
        }
        item["checks"] = {
            "slot_identity": slot_identity_matches,
            "transaction_count": len(rpc_signatures) == len(expected_rows),
            "signature_order": rpc_signatures == local_signatures,
        }
        tx_rows_rpc = block.get("transactions") or []
        if expected_rows and tx_rows_rpc:
            local_first = expected_rows[0]
            rpc_first = tx_rows_rpc[0]
            rpc_meta = rpc_first.get("meta") or {}
            item["checks"]["first_transaction_fee"] = int(rpc_meta.get("fee", -1)) == int(local_first["fee_lamports"])
            item["checks"]["first_transaction_status"] = (
                ("success" if rpc_meta.get("err") is None else "failed") == local_first["transaction_status"]
            )
        item["local_transaction_count"] = len(expected_rows)
        item["rpc_transaction_count"] = len(rpc_signatures)
        item["local_first_signature"] = local_signatures[0] if local_signatures else None
        item["rpc_first_signature"] = rpc_signatures[0] if rpc_signatures else None
        item["status"] = "verified" if item["checks"] and all(value is True for value in item["checks"].values()) else "mismatch"
        checked.append(item)
        time.sleep(0.35)

    verified = sum(row["status"] == "verified" for row in checked)
    mismatch = sum(row["status"] == "mismatch" for row in checked)
    return {
        "schema_version": "m2-02.rpc-crosscheck.v1",
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "endpoint_host": urlsplit(endpoint).hostname,
        "endpoint_type": "public Solana mainnet JSON-RPC; no credential required by default",
        "status": "complete" if checked and mismatch == 0 and verified == len(checked) else "partial_not_verified",
        "sample_cluster_count": len(checked),
        "verified_block_count": verified,
        "mismatch_count": mismatch,
        "not_verified_count": sum(row["status"] == "not_verified" for row in checked),
        "checks": checked,
        "limitations": [
            "A pruned historical block, rate limit, provider error, or null getBlock result is recorded as not_verified.",
            "Solana getBlock response does not always echo the requested slot; the requested slot is retained and the returned block object is treated as belonging to that request.",
            "This is an independent spot-check of one produced block per sampled stratum, not full-window validation.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--range-dir", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()
    endpoint = os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC)
    if not endpoint.startswith("https://"):
        print("ERROR: SOLANA_RPC_URL must use HTTPS", file=sys.stderr)
        return 2
    result = crosscheck_range_dirs([path.resolve() for path in args.range_dir], endpoint=endpoint, timeout=args.timeout)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "checks"} | {"checks": result["checks"]}, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
