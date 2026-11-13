#!/usr/bin/env python3
"""Measure Old Faithful CAR and retained pilot storage without downloading the CAR."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import datetime as dt
import json
import math
import re
import urllib.request
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "pipeline" / "configs" / "pilot-epoch1064.json"
DEFAULT_RAW = PROJECT_ROOT / "data" / "raw" / "epoch=1064" / "slot_range=459648000-459649999"
DEFAULT_RUN = PROJECT_ROOT / "data" / "derived" / "epoch=1064" / "slot_range=459648000-459649999" / "run=20261112T190207668271Z"
DEFAULT_OUTPUT = PROJECT_ROOT / "validation" / "m1-05-storage-measurement.json"
USER_AGENT = "NCKH-BlockChain-SolanaMEV/0.1"


def http_read(url: str, method: str = "GET", body: bytes | None = None) -> tuple[bytes, dict[str, str], int]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json,text/plain,*/*"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(), dict(response.headers.items()), response.status


def get_epoch_schedule(rpc_url: str, epoch: int) -> dict[str, Any]:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getEpochSchedule", "params": []}).encode()
    response, _, _ = http_read(rpc_url, method="POST", body=body)
    payload = json.loads(response)
    schedule = payload.get("result")
    if not isinstance(schedule, dict):
        raise RuntimeError(f"getEpochSchedule returned no result: {payload.get('error')}")
    slots_per_epoch = int(schedule["slotsPerEpoch"])
    first_normal_epoch = int(schedule["firstNormalEpoch"])
    first_normal_slot = int(schedule["firstNormalSlot"])
    if epoch < first_normal_epoch:
        raise ValueError("Warmup epochs need the non-linear epoch schedule calculation")
    start = first_normal_slot + (epoch - first_normal_epoch) * slots_per_epoch
    return {
        "rpc_url": rpc_url,
        "slots_per_epoch": slots_per_epoch,
        "first_normal_epoch": first_normal_epoch,
        "first_normal_slot": first_normal_slot,
        "epoch_start_slot": start,
        "epoch_end_slot_exclusive": start + slots_per_epoch,
        "warmup": bool(schedule["warmup"]),
    }


def read_run_duration(log_path: Path) -> dict[str, Any] | None:
    if not log_path.is_file():
        return None
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    start = end = None
    for line in lines:
        match = re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+Z)", line)
        if not match:
            continue
        stamp = dt.datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S,%fZ").replace(tzinfo=dt.timezone.utc)
        if start is None:
            start = stamp
        if "run status=complete" in line:
            end = stamp
    if start is None or end is None:
        return None
    elapsed = (end - start).total_seconds()
    return {
        "started_at_log_wall_time": start.isoformat(),
        "completed_at_log_wall_time": end.isoformat(),
        "elapsed_seconds": elapsed,
        "elapsed_minutes": round(elapsed / 60, 3),
        "basis": "logger wall-clock timestamps; the Z suffix is not trusted without a UTC anchor",
    }


def anchored_run_duration(run_id: str | None, manifest_created_at_utc: str | None, log_path: Path) -> dict[str, Any] | None:
    if not run_id or not manifest_created_at_utc:
        return read_run_duration(log_path)
    try:
        started = dt.datetime.strptime(run_id, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=dt.timezone.utc)
        completed = dt.datetime.fromisoformat(manifest_created_at_utc.replace("Z", "+00:00"))
    except ValueError:
        return read_run_duration(log_path)
    elapsed = (completed - started).total_seconds()
    if elapsed < 0:
        return read_run_duration(log_path)
    return {
        "started_at_utc": started.isoformat(),
        "completed_at_utc": completed.isoformat(),
        "elapsed_seconds": elapsed,
        "elapsed_minutes": round(elapsed / 60, 3),
        "basis": "UTC run_id start and manifest creation time; avoids the local-time Z suffix in run.log",
    }


def sum_files(root: Path) -> dict[str, Any]:
    files = [path for path in root.rglob("*") if path.is_file()]
    return {"path": str(root), "file_count": len(files), "bytes": sum(path.stat().st_size for path in files)}


def measure_gzip_blocks(raw_dir: Path) -> dict[str, Any]:
    block_paths = sorted((raw_dir / "blocks").glob("slot-*.json.gz"))
    compressed_bytes = 0
    uncompressed_bytes = 0
    for path in block_paths:
        compressed_bytes += path.stat().st_size
        with gzip.open(path, "rb") as stream:
            while chunk := stream.read(1024 * 1024):
                uncompressed_bytes += len(chunk)
    return {
        "block_count": len(block_paths),
        "gzip_bytes": compressed_bytes,
        "decompressed_json_bytes": uncompressed_bytes,
    }


def car_metadata(config: dict[str, Any]) -> dict[str, Any]:
    base = config["source_base_url"].rstrip("/")
    epoch = int(config["epoch"])
    car_url = f"{base}/epoch-{epoch}.car"
    _, headers, status = http_read(car_url, method="HEAD")
    actual_size = int(headers.get("Content-Length", "0"))
    cid_bytes, _, _ = http_read(f"{base}/epoch-{epoch}.cid")
    sha_bytes, _, _ = http_read(f"{base}/epoch-{epoch}.sha256")
    remote_sha = sha_bytes.decode("ascii").strip().split()[0].lower()
    remote_cid = cid_bytes.decode("ascii").strip()
    expected_size = int(config["car_size_bytes"])
    return {
        "url": car_url,
        "http_status": status,
        "content_length_bytes": actual_size,
        "content_length_decimal_GB": round(actual_size / 1_000_000_000, 3),
        "content_length_GiB": round(actual_size / (1024**3), 3),
        "config_size_bytes": expected_size,
        "size_matches_config": actual_size == expected_size,
        "accept_ranges": headers.get("Accept-Ranges"),
        "etag": headers.get("ETag"),
        "last_modified": headers.get("Last-Modified"),
        "cid": remote_cid,
        "cid_matches_config": remote_cid == config["car_cid"],
        "published_sha256": remote_sha,
        "published_sha256_matches_config": remote_sha == config["car_sha256"].lower(),
        "sha256_recomputed_locally": False,
    }


def project_bytes(observed_bytes: int, pilot_slots: int, epoch_slots: int) -> dict[str, Any]:
    estimate = math.ceil(observed_bytes * epoch_slots / pilot_slots)
    return {
        "observed_pilot_bytes": observed_bytes,
        "linear_estimate_per_epoch_bytes": estimate,
        "linear_estimate_per_epoch_decimal_GB": round(estimate / 1_000_000_000, 3),
        "linear_estimate_per_epoch_GiB": round(estimate / (1024**3), 3),
        "with_25_percent_planning_margin_bytes": math.ceil(estimate * 1.25),
        "with_25_percent_planning_margin_decimal_GB": round(estimate * 1.25 / 1_000_000_000, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--rpc-url", default="https://api.mainnet-beta.solana.com")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    manifest = json.loads((args.run_dir / "manifest.json").read_text(encoding="utf-8"))
    start = int(config["start_slot"])
    end = int(config["end_slot_exclusive"])
    pilot_slots = end - start
    epoch = int(config["epoch"])
    schedule = get_epoch_schedule(args.rpc_url, epoch)
    if schedule["epoch_start_slot"] != start:
        raise RuntimeError(f"Pilot start {start} does not match epoch {epoch} start {schedule['epoch_start_slot']}")

    raw_inventory = sum_files(args.raw_dir)
    run_inventory = sum_files(args.run_dir)
    blocks = measure_gzip_blocks(args.raw_dir)
    parquet_paths = sorted(args.run_dir.glob("*.parquet"))
    parquet_bytes = sum(path.stat().st_size for path in parquet_paths)
    car = car_metadata(config)
    if car["http_status"] != 200 or not car["size_matches_config"] or not car["cid_matches_config"] or not car["published_sha256_matches_config"]:
        raise RuntimeError("Remote Old Faithful metadata did not match the pinned config")

    raw_projection = project_bytes(blocks["gzip_bytes"], pilot_slots, schedule["slots_per_epoch"])
    parquet_projection = project_bytes(parquet_bytes, pilot_slots, schedule["slots_per_epoch"])
    raw_plus_parquet = blocks["gzip_bytes"] + parquet_bytes
    combined_projection = project_bytes(raw_plus_parquet, pilot_slots, schedule["slots_per_epoch"])
    source_mirror_total = combined_projection["linear_estimate_per_epoch_bytes"] + car["content_length_bytes"]
    source_mirror_projection = {
        "projected_raw_plus_parquet_bytes": combined_projection["linear_estimate_per_epoch_bytes"],
        "local_car_copy_bytes": car["content_length_bytes"],
        "total_per_epoch_bytes": source_mirror_total,
        "total_per_epoch_decimal_GB": round(source_mirror_total / 1_000_000_000, 3),
        "with_25_percent_planning_margin_bytes": math.ceil(source_mirror_total * 1.25),
        "with_25_percent_planning_margin_decimal_GB": round(source_mirror_total * 1.25 / 1_000_000_000, 3),
    }
    report = {
        "schema_version": "1.0.0",
        "measured_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": "measured_pilot_with_extrapolation",
        "source": {
            "config_path": str(args.config),
            "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
            "epoch": epoch,
            "slot_start_inclusive": start,
            "slot_end_exclusive": end,
            "pilot_slot_count": pilot_slots,
            "epoch_schedule": schedule,
            "car": car,
        },
        "pilot": {
            "run_id": manifest.get("run_id"),
            "manifest_created_at_utc": manifest.get("created_at_utc"),
            "raw_directory": raw_inventory,
            "derived_run_directory": run_inventory,
            "gzip_block_responses": blocks,
            "parquet_file_count": len(parquet_paths),
            "parquet_bytes": parquet_bytes,
            "run_duration": anchored_run_duration(
                manifest.get("run_id"), manifest.get("created_at_utc"), args.run_dir / "run.log"
            ),
            "configured_fetch_workers": int(config.get("fetch_workers", 1)),
            "peak_rss_bytes": None,
            "cpu_time_seconds": None,
            "resource_note": "The original pilot log did not record peak RSS or CPU time; these remain unmeasured.",
        },
        "linear_planning_scenarios": {
            "raw_gzip_block_responses": raw_projection,
            "parquet_outputs": parquet_projection,
            "raw_plus_parquet_retained_without_local_CAR_copy": combined_projection,
            "raw_plus_parquet_and_local_CAR_copy": source_mirror_projection,
            "planning_margin_percent": 25,
            "warning": "These scale a 2,000-slot window to a full epoch. Slot activity and serialized block size vary; this is a planning scenario, not a measured full-epoch output or quota request.",
        },
        "integrity_boundary": {
            "published_car_sha256_recorded": True,
            "full_car_sha256_recomputed": False,
            "car_size_measured_via_http_content_length": True,
            "decompressed_json_is_pilot_getblock_response_size_not_full_car_expansion": True,
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
