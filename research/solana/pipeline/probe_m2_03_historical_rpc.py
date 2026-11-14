#!/usr/bin/env python3
"""Probe bounded public historical Solana RPC data for M2-03.

The script stores only small summaries and hashes. It never saves the 432,000
slot RPC response, downloads a CAR/snapshot, or writes outside its report path.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = ROOT / "research/solana/pipeline/configs/m2-03-historical-source-audit.json"
EPOCHS = {
    1020: 440_640_000,
    1024: 442_368_000,
    1037: 447_984_000,
    1064: 459_648_000,
}
SLOTS_PER_EPOCH = 432_000
RPC_URL = "https://api.mainnet-beta.solana.com"
VALIDBLOCKS_BASE = "https://dashboard.validblocks.com/api"
RPC_TIMEOUT_SECONDS = 60
VALIDBLOCKS_TIMEOUT_SECONDS = 30


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    content = path.read_bytes()
    if path.suffix in {".json", ".md", ".py"}:
        content = content.replace(b"\r\n", b"\n")
    return sha256_bytes(content)


def canonical_sha256(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return sha256_bytes(encoded)


def request_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None,
                 timeout_seconds: int | None = None) -> dict[str, Any]:
    if timeout_seconds is None:
        timeout_seconds = RPC_TIMEOUT_SECONDS
    data = None if body is None else json.dumps(body, separators=(",", ":")).encode("utf-8")
    headers = {"Accept": "application/json", "User-Agent": "SolanaMEV-M2-03-audit/1.0"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            payload = response.read()
            result = json.loads(payload)
            return {"http_status": response.status, "payload": result}
    except urllib.error.HTTPError as error:
        return {
            "http_status": error.code,
            "http_error": error.reason,
            "body_sha256": sha256_bytes(error.read()),
        }
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        return {"http_status": None, "request_error": f"{type(error).__name__}: {error}"}


def rpc_call(url: str, method: str, params: list[Any]) -> dict[str, Any]:
    response = request_json(
        url,
        method="POST",
        body={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )
    payload = response.get("payload")
    if isinstance(payload, dict) and "error" in payload:
        error = payload["error"]
        return {
            "http_status": response.get("http_status"),
            "status": "RPC_ERROR",
            "code": error.get("code"),
            "message": error.get("message"),
            "error_data_sha256": canonical_sha256(error.get("data")) if "data" in error else None,
        }
    if "request_error" in response or "http_error" in response:
        return {"status": "REQUEST_FAILED", **{k: v for k, v in response.items() if k != "payload"}}
    return {"http_status": response.get("http_status"), "status": "OK", "result": payload.get("result")}


def summarize_leader_schedule(epoch: int, response: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {"epoch": epoch, "method": "getLeaderSchedule", "params": [EPOCHS[epoch], {"commitment": "finalized"}]}
    if response["status"] != "OK":
        return {**row, **{k: v for k, v in response.items() if k != "result"}}
    result = response.get("result")
    if result is None:
        return {**row, "status": "NULL", "identity_count": 0, "assigned_indices": 0}
    if not isinstance(result, dict):
        return {**row, "status": "INVALID_RESULT", "result_type": type(result).__name__}

    flat: list[int] = []
    canonical_map: list[tuple[str, list[int]]] = []
    malformed = 0
    for identity, offsets in sorted(result.items()):
        if not isinstance(offsets, list):
            malformed += 1
            continue
        try:
            values = [int(offset) for offset in offsets]
        except (TypeError, ValueError):
            malformed += 1
            continue
        flat.extend(values)
        canonical_map.append((identity, sorted(values)))
    unique = set(flat)
    out_of_range = sum(slot < 0 or slot >= SLOTS_PER_EPOCH for slot in flat)
    status = "COMPLETE" if len(unique) == SLOTS_PER_EPOCH and not malformed and not out_of_range else "PARTIAL"
    return {
        **row,
        "status": status,
        "identity_count": len(result),
        "assigned_indices": len(flat),
        "unique_indices": len(unique),
        "duplicate_indices": len(flat) - len(unique),
        "out_of_range_indices": out_of_range,
        "malformed_identity_rows": malformed,
        "canonical_identity_to_offsets_sha256": canonical_sha256(canonical_map),
    }


def summarize_slot_leaders(epoch: int, response: dict[str, Any]) -> dict[str, Any]:
    params = [EPOCHS[epoch], 16]
    row: dict[str, Any] = {"epoch": epoch, "method": "getSlotLeaders", "params": params}
    if response["status"] != "OK":
        return {**row, **{k: v for k, v in response.items() if k != "result"}}
    result = response.get("result")
    if result is None:
        return {**row, "status": "NULL", "slot_count": 0}
    if not isinstance(result, list) or any(not isinstance(item, str) for item in result):
        return {**row, "status": "INVALID_RESULT", "result_type": type(result).__name__}
    return {
        **row,
        "status": "OK",
        "slot_count": len(result),
        "unique_leader_count": len(set(result)),
        "slot_to_leader_sha256": canonical_sha256(list(enumerate(result, start=EPOCHS[epoch]))),
        "first_four": result[:4],
        "last_four": result[-4:],
    }


def read_old_faithful_index(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"status": "MISSING", "path": path.as_posix()}
    values = [int(line.strip()) for line in path.read_text(encoding="ascii").splitlines() if line.strip()]
    counts = Counter(values)
    epoch_slots = sorted({slot for slot in values if EPOCHS[1064] <= slot < EPOCHS[1064] + SLOTS_PER_EPOCH})
    boundary = sorted({slot for slot in values if slot < EPOCHS[1064] or slot >= EPOCHS[1064] + SLOTS_PER_EPOCH})
    return {
        "status": "OK",
        "path": path.as_posix(),
        "file_sha256": sha256_bytes(path.read_bytes()),
        "raw_rows": len(values),
        "raw_unique_rows": len(set(values)),
        "in_epoch_slot_count": len(epoch_slots),
        "in_epoch_duplicate_count": sum(count - 1 for slot, count in counts.items() if EPOCHS[1064] <= slot < EPOCHS[1064] + SLOTS_PER_EPOCH),
        "out_of_epoch_rows": len(boundary),
        "out_of_epoch_slots_sample": boundary[:8],
        "in_epoch_slot_set_sha256": canonical_sha256(epoch_slots),
        "in_epoch_min_slot": epoch_slots[0] if epoch_slots else None,
        "in_epoch_max_slot": epoch_slots[-1] if epoch_slots else None,
        "_slots": epoch_slots,
    }


def summarize_get_blocks(response: dict[str, Any], old_slots: list[int]) -> dict[str, Any]:
    params = [EPOCHS[1064], EPOCHS[1064] + SLOTS_PER_EPOCH - 1, {"commitment": "finalized"}]
    row: dict[str, Any] = {"method": "getBlocks", "params": params, "range_semantics": "inclusive"}
    if response["status"] != "OK":
        return {**row, **{k: v for k, v in response.items() if k != "result"}}
    result = response.get("result")
    if not isinstance(result, list):
        return {**row, "status": "INVALID_RESULT", "result_type": type(result).__name__}
    try:
        slots = [int(slot) for slot in result]
    except (TypeError, ValueError):
        return {**row, "status": "INVALID_RESULT", "reason": "non-integer slot value"}
    unique_slots = sorted(set(slots))
    old_set, rpc_set = set(old_slots), set(unique_slots)
    old_only, rpc_only = sorted(old_set - rpc_set), sorted(rpc_set - old_set)
    if any(slot < params[0] or slot > params[1] for slot in unique_slots):
        return {**row, "status": "INVALID_RESULT", "reason": "slot outside requested range"}
    return {
        **row,
        "status": "OK",
        "returned_count": len(slots),
        "unique_count": len(unique_slots),
        "duplicate_count": len(slots) - len(rpc_set),
        "slots_without_confirmed_block_returned": SLOTS_PER_EPOCH - len(rpc_set),
        "min_slot": unique_slots[0] if unique_slots else None,
        "max_slot": unique_slots[-1] if unique_slots else None,
        "sorted_slot_set_sha256": canonical_sha256(unique_slots),
        "old_faithful_in_epoch_count": len(old_set),
        "old_faithful_slot_set_sha256": canonical_sha256(sorted(old_set)),
        "old_faithful_only_count": len(old_only),
        "rpc_only_count": len(rpc_only),
        "old_faithful_only_sample": old_only[:12],
        "rpc_only_sample": rpc_only[:12],
        "slot_sets_equal": old_set == rpc_set,
    }


def query_get_blocks_sampled_windows(
    url: str, old_slots: list[int], *, sample_width: int, delay_seconds: float
) -> dict[str, Any]:
    first = EPOCHS[1064]
    last = first + SLOTS_PER_EPOCH - 1
    offsets = (0, (SLOTS_PER_EPOCH - sample_width) // 2, SLOTS_PER_EPOCH - sample_width)
    samples: list[dict[str, Any]] = []
    old_set = set(old_slots)
    for index, offset in enumerate(offsets):
        start = first + offset
        end = min(start + sample_width - 1, last)
        response = rpc_call(url, "getBlocks", [start, end, {"commitment": "finalized"}])
        if response.get("status") != "OK" or not isinstance(response.get("result"), list):
            samples.append({"sample": index + 1, "start_inclusive": start, "end_inclusive": end, **{k: v for k, v in response.items() if k != "result"}})
            return {
                "method": "getBlocks",
                "status": "PARTIAL",
                "coverage_kind": "three_disjoint_stratified_slot_windows; not full epoch coverage",
                "sample_width_slots": sample_width,
                "samples": samples,
                "all_sample_sets_match_old_faithful": False,
            }
        try:
            returned_slots = [int(slot) for slot in response["result"]]
        except (TypeError, ValueError):
            samples.append({"sample": index + 1, "start_inclusive": start, "end_inclusive": end, "status": "INVALID_RESULT"})
            return {
                "method": "getBlocks",
                "status": "PARTIAL",
                "coverage_kind": "three_disjoint_stratified_slot_windows; not full epoch coverage",
                "sample_width_slots": sample_width,
                "samples": samples,
                "all_sample_sets_match_old_faithful": False,
            }
        unique_slots = sorted(set(returned_slots))
        local_sample = sorted(slot for slot in old_set if start <= slot <= end)
        if any(slot < start or slot > end for slot in unique_slots):
            raise ValueError(f"getBlocks returned an out-of-range slot for sample [{start}, {end}]")
        samples.append({
            "sample": index + 1,
            "start_inclusive": start,
            "end_inclusive": end,
            "requested_slot_count": end - start + 1,
            "returned_confirmed_block_count": len(returned_slots),
            "unique_confirmed_block_count": len(unique_slots),
            "duplicate_count": len(returned_slots) - len(unique_slots),
            "slots_without_confirmed_block_returned": end - start + 1 - len(unique_slots),
            "rpc_slot_set_sha256": canonical_sha256(unique_slots),
            "old_faithful_slot_count": len(local_sample),
            "old_faithful_slot_set_sha256": canonical_sha256(local_sample),
            "slot_sets_equal": unique_slots == local_sample,
            "returned_min_slot": unique_slots[0] if unique_slots else None,
            "returned_max_slot": unique_slots[-1] if unique_slots else None,
        })
        if index < len(offsets) - 1:
            time.sleep(delay_seconds)
    return {
        "method": "getBlocks",
        "status": "SAMPLED_OK",
        "coverage_kind": "three_disjoint_stratified_slot_windows; not full epoch coverage",
        "sample_width_slots": sample_width,
        "sample_count": len(samples),
        "total_requested_slots": sum(row["requested_slot_count"] for row in samples),
        "total_returned_confirmed_block_rows": sum(row["returned_confirmed_block_count"] for row in samples),
        "all_sample_sets_match_old_faithful": all(row["slot_sets_equal"] for row in samples),
        "samples": samples,
    }


def summarize_block_production(response: dict[str, Any]) -> dict[str, Any]:
    first, last = EPOCHS[1064], EPOCHS[1064] + SLOTS_PER_EPOCH - 1
    row = {"method": "getBlockProduction", "params": [{"commitment": "finalized", "range": {"firstSlot": first, "lastSlot": last}}]}
    if response["status"] != "OK":
        return {**row, **{k: v for k, v in response.items() if k != "result"}}
    result = response.get("result")
    value = result.get("value") if isinstance(result, dict) else None
    by_identity = value.get("byIdentity") if isinstance(value, dict) else None
    if not isinstance(by_identity, dict):
        return {**row, "status": "INVALID_RESULT"}
    assigned = sum(int(pair[0]) for pair in by_identity.values())
    produced = sum(int(pair[1]) for pair in by_identity.values())
    return {
        **row,
        "status": "OK",
        "response_range": value.get("range"),
        "identity_count": len(by_identity),
        "assigned_leader_slots": assigned,
        "produced_blocks": produced,
        "unproduced_assigned_slots": assigned - produced,
        "interpretation_source": "RpcBlockProduction.by_identity is (number of leader slots, number of blocks produced)",
    }


def summarize_validblocks() -> dict[str, Any]:
    endpoint = f"{VALIDBLOCKS_BASE}/blocks-live?epoch=1064&page=1&limit=1"
    response = request_json(endpoint, timeout_seconds=VALIDBLOCKS_TIMEOUT_SECONDS)
    payload = response.get("payload")
    if not isinstance(payload, dict):
        return {"endpoint": endpoint, **{k: v for k, v in response.items() if k != "payload"}}
    blocks = payload.get("blocks") if isinstance(payload.get("blocks"), list) else []
    return {
        "endpoint": endpoint,
        "http_status": response.get("http_status"),
        "status": "OK",
        "epoch": payload.get("epoch"),
        "totalBlocks": payload.get("totalBlocks"),
        "totalBlocksAll": payload.get("totalBlocksAll"),
        "page": payload.get("page"),
        "totalPages": payload.get("totalPages"),
        "limit_requested": 1,
        "page_row_count": len(blocks),
        "first_returned_slot": blocks[0].get("slot") if blocks and isinstance(blocks[0], dict) else None,
        "isLive": payload.get("isLive"),
        "summary_sha256": canonical_sha256({
            key: payload.get(key)
            for key in ("epoch", "totalBlocks", "totalBlocksAll", "page", "totalPages", "isLive")
        }),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-label", choices=("r1", "r2"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument(
        "--old-faithful-index",
        type=Path,
        default=ROOT / "research/solana/data/raw/epoch=1064/epoch-1064.slots.txt",
    )
    parser.add_argument("--rpc-url")
    parser.add_argument("--delay-seconds", type=float)
    parser.add_argument("--getblocks-sample-width", type=int)
    args = parser.parse_args()
    config_path = args.config.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    required_config_keys = {
        "rpc_url", "validblocks_base_url", "epochs", "slots_per_epoch",
        "inter_request_delay_seconds", "getblocks_sample_width_slots",
        "rpc_timeout_seconds", "validblocks_timeout_seconds", "commitment",
    }
    missing_config_keys = sorted(required_config_keys - config.keys())
    if missing_config_keys:
        raise ValueError(f"config is missing required keys: {missing_config_keys}")
    if config["commitment"] != "finalized" or int(config["slots_per_epoch"]) != 432_000:
        raise ValueError("config must use finalized commitment and the verified 432,000-slot normal epoch")
    global EPOCHS, SLOTS_PER_EPOCH, RPC_URL, VALIDBLOCKS_BASE, RPC_TIMEOUT_SECONDS, VALIDBLOCKS_TIMEOUT_SECONDS
    EPOCHS = {int(epoch): int(slot) for epoch, slot in config["epochs"].items()}
    SLOTS_PER_EPOCH = int(config["slots_per_epoch"])
    RPC_URL = str(config["rpc_url"])
    VALIDBLOCKS_BASE = str(config["validblocks_base_url"]).rstrip("/")
    RPC_TIMEOUT_SECONDS = int(config["rpc_timeout_seconds"])
    VALIDBLOCKS_TIMEOUT_SECONDS = int(config["validblocks_timeout_seconds"])
    args.rpc_url = args.rpc_url or RPC_URL
    args.delay_seconds = config["inter_request_delay_seconds"] if args.delay_seconds is None else args.delay_seconds
    args.getblocks_sample_width = config["getblocks_sample_width_slots"] if args.getblocks_sample_width is None else args.getblocks_sample_width
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing evidence: {output}")
    if args.delay_seconds < 0:
        raise ValueError("delay-seconds must be nonnegative")
    if not 1 <= args.getblocks_sample_width <= 500_000:
        raise ValueError("getblocks-sample-width must be between 1 and the documented 500,000-slot RPC limit")

    old = read_old_faithful_index(args.old_faithful_index.resolve())
    old_slots = old.pop("_slots", [])
    leader_schedule: list[dict[str, Any]] = []
    slot_leaders: list[dict[str, Any]] = []
    for epoch in EPOCHS:
        params = [EPOCHS[epoch], {"commitment": "finalized"}]
        leader_schedule.append(summarize_leader_schedule(epoch, rpc_call(args.rpc_url, "getLeaderSchedule", params)))
        time.sleep(args.delay_seconds)
        slot_params = [EPOCHS[epoch], 16]
        slot_leaders.append(summarize_slot_leaders(epoch, rpc_call(args.rpc_url, "getSlotLeaders", slot_params)))
        time.sleep(args.delay_seconds)

    get_blocks = query_get_blocks_sampled_windows(
        args.rpc_url,
        old_slots,
        sample_width=args.getblocks_sample_width,
        delay_seconds=args.delay_seconds,
    )
    time.sleep(args.delay_seconds)
    production = summarize_block_production(
        rpc_call(
            args.rpc_url,
            "getBlockProduction",
            [{"commitment": "finalized", "range": {"firstSlot": EPOCHS[1064], "lastSlot": EPOCHS[1064] + SLOTS_PER_EPOCH - 1}}],
        )
    )
    time.sleep(args.delay_seconds)
    validblocks = summarize_validblocks()

    report = {
        "schema_version": "solanamev.m2_03.historical_rpc_probe.v1",
        "run_label": args.run_label,
        "captured_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "scope": "Read-only public RPC/source-scope check; no CAR/snapshot/body downloads; no raw full-epoch response persisted.",
        "rpc_source": {"url": args.rpc_url, "network": "Solana mainnet-beta", "commitment": "finalized"},
        "config": {
            "path": config_path.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(config_path),
            "schema_version": config.get("schema_version"),
            "scope": config.get("scope"),
        },
        "probe_parameters": {
            "inter_request_delay_seconds": args.delay_seconds,
            "request_timeout_seconds": RPC_TIMEOUT_SECONDS,
            "validblocks_timeout_seconds": VALIDBLOCKS_TIMEOUT_SECONDS,
            "getBlocks_epoch_range": {"start_inclusive": EPOCHS[1064], "end_inclusive": EPOCHS[1064] + SLOTS_PER_EPOCH - 1, "slot_count": SLOTS_PER_EPOCH},
            "getBlocks_sample_width_slots": args.getblocks_sample_width,
            "getBlocks_sample_offsets": [0, (SLOTS_PER_EPOCH - args.getblocks_sample_width) // 2, SLOTS_PER_EPOCH - args.getblocks_sample_width],
            "slot_leader_sample_per_epoch": 16,
        },
        "epoch_starts": EPOCHS,
        "getLeaderSchedule": leader_schedule,
        "getSlotLeaders": slot_leaders,
        "getBlocks_e1064": get_blocks,
        "getBlockProduction_e1064": production,
        "old_faithful_slot_index_e1064": old,
        "validblocks_blocks_live_e1064": validblocks,
        "additional_source_check": {
            "source": "Alchemy public docs-demo endpoint",
            "url": "https://solana-mainnet.g.alchemy.com/v2/docs-demo",
            "method": "getLeaderSchedule at slot 440640000",
            "result": "HTTP 403 Forbidden; endpoint inaccessible without authorized provider access",
            "interpretation": "Access failure, not evidence that the leader schedule is absent.",
        },
        "source_semantics": {
            "solana_getBlocks": "Solana RPC docs define this as confirmed block slots in an inclusive range; absence from the result is not an assigned-leader mapping and is not labelled a skipped slot here.",
            "validblocks_blocks_live": "Provider docs describe a per-block list and expose totalBlocks and totalBlocksAll; the endpoint does not itself provide assigned leaders for slots without blocks.",
            "getBlockProduction": "Aggregate counts by validator; not a slot-to-leader mapping.",
        },
        "source_documentation": {
            "getBlocks": "https://solana.com/docs/rpc/http/getblocks",
            "getLeaderSchedule": "https://solana.com/docs/rpc/http/getleaderschedule",
            "getSlotLeaders": "https://solana.com/docs/rpc/http/getslotleaders",
            "getBlockProduction": "https://solana.com/docs/rpc/http/getblockproduction",
            "validblocks_api": "https://dashboard.validblocks.com/api-docs",
        },
        "reproduction": {
            "command_template": f"python research/solana/pipeline/probe_m2_03_historical_rpc.py --run-label {args.run_label} --config {config_path.relative_to(ROOT).as_posix()} --output {output.relative_to(ROOT).as_posix()}",
            "old_faithful_index_path": old.get("path"),
            "old_faithful_index_sha256": old.get("file_sha256"),
        },
        "safety": {
            "full_car_bodies_downloaded": 0,
            "snapshot_bodies_downloaded": 0,
            "full_getBlocks_response_saved": False,
            "hpc_or_slurm_jobs": 0,
            "existing_files_overwritten": 0,
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "run_label": args.run_label,
        "report": output.as_posix(),
        "getBlocks_status": get_blocks.get("status"),
        "getBlocks_count": get_blocks.get("unique_count"),
        "getBlocks_matches_old_faithful": get_blocks.get("slot_sets_equal"),
        "validblocks_totalBlocks": validblocks.get("totalBlocks"),
        "validblocks_totalBlocksAll": validblocks.get("totalBlocksAll"),
        "all_epoch_schedule_statuses": [row.get("status") for row in leader_schedule],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
