#!/usr/bin/env python3
"""Resolve the BAM target date to a Solana epoch and measure Tier A CAR headers."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


FIXED_TIER_A_EPOCHS = [1020, 1024, 1037, 1053, 1064]
USER_AGENT = "NCKH-BlockChain-SolanaMEV/0.1"


def request_bytes(url: str, method: str = "GET", body: bytes | None = None) -> tuple[bytes, dict[str, str], int]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json,text/plain,*/*"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=body, method=method, headers=headers)
    with urlopen(request, timeout=30) as response:
        return response.read(), dict(response.headers.items()), response.status


def rpc(rpc_url: str, method: str, params: list[Any]) -> Any:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    raw, _, _ = request_bytes(rpc_url, method="POST", body=body)
    result = json.loads(raw)
    if result.get("error"):
        raise RuntimeError(f"RPC {method} returned error: {result['error']}")
    return result.get("result")


def start_slot(epoch: int, schedule: dict[str, Any]) -> int:
    return int(schedule["firstNormalSlot"]) + (
        epoch - int(schedule["firstNormalEpoch"])
    ) * int(schedule["slotsPerEpoch"])


def epoch_boundary_time(epoch: int, schedule: dict[str, Any], rpc_url: str) -> tuple[str, int]:
    base = start_slot(epoch, schedule)
    for offset in range(65):
        try:
            block_time = rpc(rpc_url, "getBlockTime", [base + offset])
        except RuntimeError as error:
            # Public Solana RPC may report skipped slots as -32009 instead of
            # returning null. They are not epoch-boundary timestamps; advance
            # to the next slot while preserving all other RPC failures.
            message = str(error).lower()
            if "skipped" not in message and "missing in long-term storage" not in message:
                raise
            continue
        if block_time is not None:
            stamp = dt.datetime.fromtimestamp(int(block_time), dt.timezone.utc).isoformat()
            return stamp, base + offset
    raise RuntimeError(f"No block timestamp found in first 65 slots of epoch {epoch}")


def epoch_for_timestamp(target: dt.datetime, schedule: dict[str, Any], current_epoch: int, rpc_url: str) -> dict[str, Any]:
    low = int(schedule["firstNormalEpoch"])
    high = int(current_epoch)
    if high <= low:
        raise RuntimeError("Current epoch is not beyond the first normal epoch")
    probes: list[dict[str, Any]] = []

    while high - low > 1:
        middle = (low + high) // 2
        boundary, observed_slot = epoch_boundary_time(middle, schedule, rpc_url)
        boundary_dt = dt.datetime.fromisoformat(boundary)
        probes.append({"epoch": middle, "boundary_time_utc": boundary, "observed_slot": observed_slot})
        if boundary_dt <= target:
            low = middle
        else:
            high = middle
        time.sleep(0.1)

    low_time, low_slot = epoch_boundary_time(low, schedule, rpc_url)
    high_time, high_slot = epoch_boundary_time(high, schedule, rpc_url)
    low_dt = dt.datetime.fromisoformat(low_time)
    high_dt = dt.datetime.fromisoformat(high_time)
    if not low_dt <= target < high_dt:
        raise RuntimeError("Binary search did not bracket the requested timestamp")
    return {
        "target_time_utc": target.isoformat(),
        "epoch": low,
        "start_boundary_time_utc": low_time,
        "start_observed_slot": low_slot,
        "next_boundary_time_utc": high_time,
        "next_boundary_observed_slot": high_slot,
        "binary_search_probes": probes,
    }


def get_text(url: str) -> str:
    raw, _, _ = request_bytes(url)
    return raw.decode("ascii", errors="replace").strip()


def measure_car(epoch: int, root_url: str, expected_size: int | None = None) -> dict[str, Any]:
    base = f"{root_url.rstrip('/')}/{epoch}"
    car_url = f"{base}/epoch-{epoch}.car"
    result: dict[str, Any] = {
        "epoch": epoch,
        "car_url": car_url,
        "head_status": None,
        "content_length_bytes": None,
        "content_length_decimal_GB": None,
        "content_length_GiB": None,
        "expected_size_bytes": expected_size,
        "size_matches_expected": None,
        "accept_ranges": None,
        "etag": None,
        "last_modified": None,
        "cid": None,
        "published_sha256": None,
        "full_sha256_recomputed": False,
        "error": None,
    }
    try:
        _, headers, status = request_bytes(car_url, method="HEAD")
        length = int(headers.get("Content-Length", "0"))
        result.update({
            "head_status": status,
            "content_length_bytes": length,
            "content_length_decimal_GB": round(length / 1_000_000_000, 3),
            "content_length_GiB": round(length / (1024**3), 3),
            "size_matches_expected": length == expected_size if expected_size is not None else None,
            "accept_ranges": headers.get("Accept-Ranges"),
            "etag": headers.get("ETag"),
            "last_modified": headers.get("Last-Modified"),
            "cid": get_text(f"{base}/epoch-{epoch}.cid"),
            "published_sha256": get_text(f"{base}/epoch-{epoch}.sha256").split()[0].lower(),
        })
    except (HTTPError, URLError, OSError, ValueError, RuntimeError) as error:
        result["error"] = f"{type(error).__name__}: {error}"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="pilot-epoch1064.json; used for archive host and expected size")
    parser.add_argument("--target-date", default="2025-09-25T00:00:00Z")
    parser.add_argument("--rpc-url", default="https://api.mainnet-beta.solana.com")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    target = dt.datetime.fromisoformat(args.target_date.replace("Z", "+00:00"))
    schedule = rpc(args.rpc_url, "getEpochSchedule", [])
    epoch_info = rpc(args.rpc_url, "getEpochInfo", [{"commitment": "finalized"}])
    date_mapping = epoch_for_timestamp(target, schedule, int(epoch_info["epoch"]), args.rpc_url)

    configured_base = urlparse(config["source_base_url"])
    archive_root = f"{configured_base.scheme}://{configured_base.netloc}"
    epochs = sorted(set(FIXED_TIER_A_EPOCHS + [int(date_mapping["epoch"])]))
    measurements = []
    for epoch in epochs:
        expected = int(config["car_size_bytes"]) if epoch == int(config["epoch"]) else None
        measurements.append(measure_car(epoch, archive_root, expected))
        time.sleep(0.1)

    report = {
        "schema_version": "1.0.0",
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": "completed" if all(item["head_status"] == 200 and item["content_length_bytes"] for item in measurements) else "partial",
        "method": "Solana finalized RPC resolves target date to epoch; Old Faithful CAR size and metadata are read with HTTP HEAD and small sidecar GETs; CAR bodies are not downloaded.",
        "epoch_schedule": {
            "rpc_url": args.rpc_url,
            "slots_per_epoch": int(schedule["slotsPerEpoch"]),
            "first_normal_epoch": int(schedule["firstNormalEpoch"]),
            "first_normal_slot": int(schedule["firstNormalSlot"]),
            "current_finalized_epoch": int(epoch_info["epoch"]),
        },
        "target_date_mapping": date_mapping,
        "tier_a_epoch_list": [int(date_mapping["epoch"])] + FIXED_TIER_A_EPOCHS,
        "car_measurements": measurements,
        "integrity_boundary": {
            "car_sizes_measured_by_content_length": True,
            "published_sha256_sidecars_recorded": True,
            "full_car_bodies_downloaded": False,
            "full_sha256_recomputed": False,
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "target_epoch": date_mapping["epoch"],
        "epochs": [{"epoch": item["epoch"], "http_status": item["head_status"], "decimal_GB": item["content_length_decimal_GB"], "error": item["error"]} for item in measurements],
        "output": str(args.output),
    }, indent=2))


if __name__ == "__main__":
    main()
