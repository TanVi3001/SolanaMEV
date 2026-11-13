#!/usr/bin/env python3
"""Probe whether public Solana RPCs expose historical slot leaders.

This script is read-only. It requests five leaders for selected historical
epoch-start slots and a current-epoch control range from each configured RPC.
It never downloads blocks or writes chain data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_ENDPOINTS = (
    "https://api.mainnet-beta.solana.com",
    "https://solana-rpc.publicnode.com",
)
DEFAULT_EPOCHS = (1020, 1024, 1037, 1053, 1064)
SLOTS_PER_EPOCH = 432_000
USER_AGENT = "SolanaMEV-M2-getSlotLeaders-probe/1.0"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rpc(endpoint: str, method: str, params: list[Any], request_id: int, timeout: float) -> dict[str, Any]:
    body = json.dumps(
        {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params},
        separators=(",", ":"),
    ).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read())
            return {"http_status": response.status, "response": payload}
    except urllib.error.HTTPError as error:
        return {"http_status": error.code, "error": error.read().decode("utf-8", errors="replace")[:1000]}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        return {"http_status": None, "error": f"{type(error).__name__}: {error}"}


def summarize_result(result: dict[str, Any], method: str) -> dict[str, Any]:
    payload = result.get("response")
    if not isinstance(payload, dict):
        return {**result, "classification": "transport_or_http_error"}
    if payload.get("error"):
        error = payload["error"]
        message = str(error.get("message", "")) if isinstance(error, dict) else str(error)
        classification = "historical_schedule_unavailable" if "leader schedule" in message.lower() and "unavailable" in message.lower() else "rpc_error"
        return {"http_status": result.get("http_status"), "rpc_error": error, "classification": classification}
    value = payload.get("result")
    if method == "getSlotLeaders" and isinstance(value, list):
        return {
            "http_status": result.get("http_status"),
            "classification": "leaders_returned" if value else "empty_result",
            "leader_count": len(value),
            "leaders": value,
        }
    return {"http_status": result.get("http_status"), "classification": "result_returned", "result": value}


def summarize_block_production(result: dict[str, Any]) -> dict[str, Any]:
    payload = result.get("response")
    if not isinstance(payload, dict):
        return {"http_status": result.get("http_status"), "classification": "transport_or_http_error", "error": result.get("error")}
    error = payload.get("error")
    if error:
        message = str(error.get("message", "")) if isinstance(error, dict) else str(error)
        classification = "historical_range_not_retained" if "too small" in message.lower() else "rpc_error"
        return {"http_status": result.get("http_status"), "classification": classification, "rpc_error": error}
    result_obj = payload.get("result")
    value = result_obj.get("value", {}) if isinstance(result_obj, dict) else {}
    by_identity = value.get("byIdentity", {}) if isinstance(value, dict) else {}
    return {
        "http_status": result.get("http_status"),
        "classification": "aggregate_counts_returned" if isinstance(by_identity, dict) else "unexpected_result_shape",
        "context_slot": result_obj.get("context", {}).get("slot") if isinstance(result_obj, dict) else None,
        "range": value.get("range") if isinstance(value, dict) else None,
        "identity_count": len(by_identity) if isinstance(by_identity, dict) else None,
        "scope_note": "Per-identity aggregate counts do not identify the leader for each slot.",
    }


def probe_endpoint(endpoint: str, epochs: tuple[int, ...], timeout: float, delay: float) -> dict[str, Any]:
    endpoint_result: dict[str, Any] = {"endpoint": endpoint}
    info = rpc(endpoint, "getEpochInfo", [{"commitment": "finalized"}], 1, timeout)
    endpoint_result["current_epoch_info"] = summarize_result(info, "getEpochInfo")
    current_control: dict[str, Any] | None = None
    info_payload = info.get("response")
    current_epoch_info = info_payload.get("result") if isinstance(info_payload, dict) else None
    if isinstance(current_epoch_info, dict) and "absoluteSlot" in current_epoch_info and "slotIndex" in current_epoch_info:
        current_epoch = int(current_epoch_info["epoch"])
        epoch_start = int(current_epoch_info["absoluteSlot"]) - int(current_epoch_info["slotIndex"])
        time.sleep(delay)
        current_control = {
            "epoch": current_epoch,
            "epoch_start_slot": epoch_start,
            "requested_start_slot": epoch_start,
            "limit": 5,
            **summarize_result(rpc(endpoint, "getSlotLeaders", [epoch_start, 5], 2, timeout), "getSlotLeaders"),
        }
    endpoint_result["current_epoch_control"] = current_control or {"classification": "not_run_get_epoch_info_failed"}

    historical: list[dict[str, Any]] = []
    for index, epoch in enumerate(epochs, start=3):
        start_slot = epoch * SLOTS_PER_EPOCH
        time.sleep(delay)
        historical.append(
            {
                "epoch": epoch,
                "requested_start_slot": start_slot,
                "limit": 5,
                **summarize_result(rpc(endpoint, "getSlotLeaders", [start_slot, 5], index, timeout), "getSlotLeaders"),
            }
        )
    endpoint_result["historical_slot_leaders"] = historical
    production_epoch = epochs[0]
    production_start = production_epoch * SLOTS_PER_EPOCH
    production_end = production_start + SLOTS_PER_EPOCH - 1
    time.sleep(delay)
    production = rpc(
        endpoint,
        "getBlockProduction",
        [{"commitment": "finalized", "range": {"firstSlot": production_start, "lastSlot": production_end}}],
        100,
        timeout,
    )
    endpoint_result["historical_block_production"] = {
        "epoch": production_epoch,
        "first_slot": production_start,
        "last_slot": production_end,
        **summarize_block_production(production),
    }
    return endpoint_result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", type=int, nargs="+", default=list(DEFAULT_EPOCHS))
    parser.add_argument("--endpoints", nargs="+", default=list(DEFAULT_ENDPOINTS))
    parser.add_argument("--limit", type=int, default=5, help="leaders per request (the default keeps probes small)")
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    parser.add_argument("--delay-seconds", type=float, default=0.25)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.limit != 5:
        parser.error("this compact probe is fixed at limit 5 for reproducible low-volume checks")
    if args.timeout_seconds <= 0 or args.delay_seconds < 0:
        parser.error("timeout must be positive and delay must be non-negative")
    if any(epoch < 0 for epoch in args.epochs):
        parser.error("epochs must be non-negative")

    report = {
        "schema_version": "m2-03.get-slot-leaders-probe.v1",
        "checked_at_utc": utc_now(),
        "read_only": True,
        "slots_per_epoch": SLOTS_PER_EPOCH,
        "historical_epochs": list(args.epochs),
        "requested_limit": 5,
        "rpc_method": "getSlotLeaders",
        "provider_docs": "https://solana.com/docs/rpc/http/getslotleaders",
        "aggregate_method": "getBlockProduction",
        "aggregate_provider_docs": "https://solana.com/docs/rpc/http/getblockproduction",
        "scope_note": "Five leader identities per epoch-start query; not a full schedule, data capture, or exhaustive provider search.",
        "results": [probe_endpoint(endpoint, tuple(args.epochs), args.timeout_seconds, args.delay_seconds) for endpoint in args.endpoints],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.report.with_suffix(args.report.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(args.report)
    digest = sha256_file(args.report)
    args.report.with_suffix(args.report.suffix + ".sha256").write_text(f"{digest}  {args.report.name}\n", encoding="ascii")
    print(json.dumps({"report": str(args.report), "sha256": digest, "endpoints": len(args.endpoints), "epochs": len(args.epochs)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
