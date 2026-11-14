#!/usr/bin/env python3
"""Compare a local Old Faithful slot index to finalized getBlocks in small chunks.

Only chunk counts, hashes, and a small mismatch sample are persisted. Raw RPC
slot lists, blocks, CARs, snapshots, and transaction data are never written.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = ROOT / "research/solana/pipeline/configs/m2-03-historical-source-audit.json"
DEFAULT_INDEX = ROOT / "research/solana/data/raw/epoch=1064/epoch-1064.slots.txt"
USER_AGENT = "SolanaMEV-M2-03-e1064-block-presence-audit/1.0"


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def canonical_sha256(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def plan_chunks(start_inclusive: int, end_exclusive: int, chunk_size: int) -> list[tuple[int, int]]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if end_exclusive <= start_inclusive:
        raise ValueError("end_exclusive must be greater than start_inclusive")
    return [
        (start, min(start + chunk_size - 1, end_exclusive - 1))
        for start in range(start_inclusive, end_exclusive, chunk_size)
    ]


def summarize_slots(slots: list[int], start: int, end: int) -> dict[str, Any]:
    if any(not isinstance(slot, int) or isinstance(slot, bool) for slot in slots):
        raise ValueError("RPC returned a non-integer slot")
    unique = sorted(set(slots))
    outside = [slot for slot in unique if slot < start or slot > end]
    if outside:
        raise ValueError("RPC returned slots outside the requested inclusive range")
    if len(unique) != len(slots):
        raise ValueError("RPC returned duplicate slots")
    return {"count": len(unique), "sha256": canonical_sha256(unique)}


def read_index(path: Path, epoch_start: int, epoch_end_exclusive: int) -> tuple[set[int], dict[str, Any]]:
    raw = path.read_bytes()
    values = [int(line) for line in raw.decode("ascii").splitlines() if line.strip()]
    epoch_values = [slot for slot in values if epoch_start <= slot < epoch_end_exclusive]
    slots = set(epoch_values)
    return slots, {
        "path": path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path),
        "sha256": sha256_bytes(raw),
        "raw_row_count": len(values),
        "in_epoch_row_count": len(epoch_values),
        "in_epoch_unique_count": len(slots),
        "in_epoch_duplicate_count": len(epoch_values) - len(slots),
        "in_epoch_set_sha256": canonical_sha256(sorted(slots)),
    }


def fetch_get_blocks(url: str, start: int, end: int, timeout_seconds: int) -> list[int]:
    body = canonical_json_bytes({
        "jsonrpc": "2.0",
        "id": f"{start}-{end}",
        "method": "getBlocks",
        "params": [start, end, {"commitment": "finalized"}],
    })
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Accept": "application/json", "Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        payload = json.loads(response.read())
    if not isinstance(payload, dict) or payload.get("error"):
        error = payload.get("error") if isinstance(payload, dict) else "invalid JSON-RPC envelope"
        raise RuntimeError(f"getBlocks RPC error for [{start},{end}]: {error}")
    slots = payload.get("result")
    if not isinstance(slots, list):
        raise RuntimeError(f"getBlocks returned a non-list result for [{start},{end}]")
    return slots


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--run-label", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--chunk-size", type=int, default=10_000)
    parser.add_argument("--delay-seconds", type=float, default=0.5)
    parser.add_argument("--timeout-seconds", type=int, default=90)
    parser.add_argument("--max-retries", type=int, default=3)
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    epoch_start = int(config["epochs"]["1064"])
    epoch_end = epoch_start + int(config["slots_per_epoch"])
    chunks = plan_chunks(epoch_start, epoch_end, args.chunk_size)
    old_slots, index_info = read_index(args.index, epoch_start, epoch_end)
    output_path = args.output.resolve()
    checkpoint_path = (args.checkpoint or output_path.with_suffix(".checkpoint.json")).resolve()
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite evidence: {output_path}")

    config_digest = sha256_bytes(args.config.read_bytes())
    run: dict[str, Any] = {
        "schema_version": "solanamev.m2_03.e1064_block_presence_run.v1",
        "run_label": args.run_label,
        "endpoint": config["rpc_url"],
        "method": "getBlocks",
        "commitment": "finalized",
        "range_start_inclusive": epoch_start,
        "range_end_inclusive": epoch_end - 1,
        "requested_slot_count": epoch_end - epoch_start,
        "chunk_size_slots": args.chunk_size,
        "chunk_count": len(chunks),
        "local_index": index_info,
        "chunks": [],
        "complete": False,
    }
    checkpoint_identity = {
        "schema_version": "solanamev.m2_03.e1064_block_presence_checkpoint.v1",
        "run_label": args.run_label,
        "config_sha256": config_digest,
        "index_sha256": index_info["sha256"],
        "chunk_size_slots": args.chunk_size,
        "range_start_inclusive": epoch_start,
        "range_end_inclusive": epoch_end - 1,
    }

    if args.resume:
        if not checkpoint_path.is_file():
            raise FileNotFoundError(f"Cannot resume; checkpoint missing: {checkpoint_path}")
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if any(checkpoint.get(key) != value for key, value in checkpoint_identity.items()):
            raise ValueError("Checkpoint identity does not match this run/config/input")
        run["chunks"] = checkpoint.get("chunks", [])
    elif checkpoint_path.exists():
        raise FileExistsError(f"Checkpoint already exists; use --resume or a new path: {checkpoint_path}")

    completed_ranges = {(int(row["start"]), int(row["end"])) for row in run["chunks"]}
    known_chunks = set(chunks)
    if not completed_ranges.issubset(known_chunks):
        raise ValueError("Checkpoint contains a range not present in the configured chunk plan")

    if not args.resume:
        atomic_write_json(checkpoint_path, {
            **checkpoint_identity,
            "updated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "chunks": run["chunks"],
            "in_flight_range": None,
            "last_error": None,
            "raw_rpc_slots_persisted": False,
        })

    started = dt.datetime.now(dt.timezone.utc)
    for start, end in chunks:
        if (start, end) in completed_ranges:
            continue
        if run["chunks"]:
            time.sleep(max(args.delay_seconds, 0))
        atomic_write_json(checkpoint_path, {
            **checkpoint_identity,
            "updated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "chunks": run["chunks"],
            "in_flight_range": [start, end],
            "last_error": None,
            "raw_rpc_slots_persisted": False,
        })
        last_error: str | None = None
        for attempt in range(args.max_retries + 1):
            try:
                rpc_slots = fetch_get_blocks(config["rpc_url"], start, end, args.timeout_seconds)
                rpc_summary = summarize_slots(rpc_slots, start, end)
                local_slots = {slot for slot in old_slots if start <= slot <= end}
                rpc_set = set(rpc_slots)
                old_only = sorted(local_slots - rpc_set)
                rpc_only = sorted(rpc_set - local_slots)
                local_summary = summarize_slots(sorted(local_slots), start, end)
                run["chunks"].append({
                    "start": start,
                    "end": end,
                    "rpc_count": rpc_summary["count"],
                    "rpc_slots_sha256": rpc_summary["sha256"],
                    "old_faithful_count": local_summary["count"],
                    "old_faithful_slots_sha256": local_summary["sha256"],
                    "sets_equal": rpc_summary == local_summary,
                    "old_faithful_only_count": len(old_only),
                    "rpc_only_count": len(rpc_only),
                    "old_faithful_only_sample": old_only[:8],
                    "rpc_only_sample": rpc_only[:8],
                    "attempts": attempt + 1,
                })
                last_error = None
                break
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, RuntimeError, json.JSONDecodeError) as error:
                last_error = f"{type(error).__name__}: {error}"
                if attempt < args.max_retries:
                    time.sleep(min(2 ** attempt, 8))
        checkpoint = {
            **checkpoint_identity,
            "updated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "chunks": run["chunks"],
            "in_flight_range": None if last_error is None else [start, end],
            "last_error": last_error,
            "raw_rpc_slots_persisted": False,
        }
        atomic_write_json(checkpoint_path, checkpoint)
        print(json.dumps({"run": args.run_label, "range": [start, end], "done": len(run["chunks"]), "total": len(chunks), "error": last_error}, separators=(",", ":")), flush=True)
        if last_error:
            return 2

    run["chunks"].sort(key=lambda item: (item["start"], item["end"]))
    mismatches = [row for row in run["chunks"] if not row["sets_equal"]]
    old_only_count = sum(int(row["old_faithful_only_count"]) for row in mismatches)
    rpc_only_count = sum(int(row["rpc_only_count"]) for row in mismatches)
    run.update({
        "complete": len(run["chunks"]) == len(chunks),
        "started_at_utc": started.isoformat(),
        "finished_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "rpc_confirmed_block_slot_count": sum(int(row["rpc_count"]) for row in run["chunks"]),
        "old_faithful_block_slot_count": sum(int(row["old_faithful_count"]) for row in run["chunks"]),
        "rpc_vs_old_faithful_mismatch_chunk_count": len(mismatches),
        "old_faithful_only_count": old_only_count,
        "rpc_only_count": rpc_only_count,
        "chunks_semantic_sha256": canonical_sha256([
            {key: row[key] for key in ("start", "end", "rpc_count", "rpc_slots_sha256", "old_faithful_count", "old_faithful_slots_sha256", "sets_equal", "old_faithful_only_count", "rpc_only_count")}
            for row in run["chunks"]
        ]),
        "slots_without_confirmed_block_returned": (epoch_end - epoch_start) - sum(int(row["rpc_count"]) for row in run["chunks"]),
        "absence_interpretation": "No confirmed block slot returned by this RPC query; not classified as a skipped slot without leader/consensus evidence.",
        "raw_rpc_slots_persisted": False,
    })
    atomic_write_json(output_path, run)
    print(json.dumps({key: run[key] for key in ("run_label", "complete", "rpc_confirmed_block_slot_count", "old_faithful_block_slot_count", "rpc_vs_old_faithful_mismatch_chunk_count", "old_faithful_only_count", "rpc_only_count", "chunks_semantic_sha256")}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
