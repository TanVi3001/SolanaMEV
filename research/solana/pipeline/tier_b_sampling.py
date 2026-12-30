#!/usr/bin/env python3
"""Build a seeded Tier-B 64-slot cluster sample and preflight its public sources."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import shutil
import tempfile
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
from typing import Any

from car_reader import MAX_SOURCE_INDEX_BYTES, http_bytes, load_source_slots, verify_remote_car
from epoch_preflight import write_source_config
from j1_jobs import plan_ranges, validate_plan
from measure_tier_a_cars import epoch_for_timestamp, start_slot


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RPC_URL = "https://api.mainnet-beta.solana.com"
DEFAULT_MEASUREMENT = PROJECT_ROOT / "validation" / "m1-05-tier-a-car-sizes-20261113.json"
DEFAULT_STORAGE_SCENARIO = PROJECT_ROOT / "validation" / "m1-05-tier-storage-scenarios.json"
DEFAULT_TEMPLATE_CONFIG = PROJECT_ROOT / "pipeline" / "configs" / "pilot-epoch1064.json"
DEFAULT_REPORT = PROJECT_ROOT / "pipeline" / "evidence" / "m2-02" / "tier-b-sampling-manifest-20261113.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(json_bytes(payload))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def write_or_verify_json(path: Path, payload: Any) -> str:
    encoded = json_bytes(payload)
    if path.exists():
        if path.read_bytes() != encoded:
            raise FileExistsError(f"refusing to replace a different sampling/window plan: {path}")
    else:
        atomic_json(path, payload)
    return hashlib.sha256(encoded).hexdigest()


def source_result_cache_valid(result: dict[str, Any], data_root: Path) -> bool:
    """Accept a prior source preflight only while its pinned local artifacts match."""
    if result.get("status") != "preflight_passed_candidate_only":
        return False
    car = result.get("car") or {}
    if not (car.get("metadata_sidecars_match") is True
            and car.get("car_root_cid_matches") is True
            and car.get("http_range_supported") is True
            and result.get("full_car_body_downloaded") is False):
        return False
    try:
        index_rel = Path(result["slot_index"]["path_relative_to_data_root"])
        if index_rel.is_absolute() or ".." in index_rel.parts:
            return False
        index_path = (data_root / index_rel).resolve()
        index_path.relative_to(data_root.resolve())
        index_bytes = int(result["slot_index"]["bytes"])
        if (not index_path.is_file() or index_path.stat().st_size != index_bytes
                or index_bytes > MAX_SOURCE_INDEX_BYTES
                or sha256_file(index_path) != result["slot_index"]["sha256"]):
            return False

        config_rel = Path(result["source_config"]["path"])
        if config_rel.is_absolute() or ".." in config_rel.parts:
            return False
        config_path = (PROJECT_ROOT / config_rel).resolve()
        config_path.relative_to(PROJECT_ROOT.resolve())
        if (not config_path.is_file()
                or sha256_file(config_path) != result["source_config"]["sha256"]):
            return False
        config = json.loads(config_path.read_text(encoding="utf-8"))
        source_range = result["full_epoch_slot_range"]
        if (int(config.get("epoch", -1)) != int(result["epoch"])
                or int(config.get("start_slot", -1)) != int(source_range["start_inclusive"])
                or int(config.get("end_slot_exclusive", -1)) != int(source_range["end_exclusive"])):
            return False
        return True
    except (KeyError, OSError, ValueError, TypeError):
        return False


def write_source_preflight_checkpoint(data_root: Path, result: dict[str, Any]) -> None:
    payload = {
        "schema_version": "m2-02.source-preflight-checkpoint.v1",
        "cached_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "result_sha256": hashlib.sha256(json_bytes(result)).hexdigest(),
        "result": result,
    }
    atomic_json(data_root / "raw" / "m2-02" / "source-preflight" / f"epoch-{result['epoch']}.json", payload)


def read_source_preflight_checkpoint(data_root: Path, epoch: int) -> dict[str, Any] | None:
    path = data_root / "raw" / "m2-02" / "source-preflight" / f"epoch-{epoch}.json"
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    result = payload.get("result")
    if (payload.get("schema_version") != "m2-02.source-preflight-checkpoint.v1"
            or not isinstance(result, dict)
            or hashlib.sha256(json_bytes(result)).hexdigest() != payload.get("result_sha256")
            or not source_result_cache_valid(result, data_root)):
        raise ValueError(f"source preflight checkpoint failed checksum/artifact validation: {path}")
    return result


def rpc_call(rpc_url: str, method: str, params: list[Any]) -> Any:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
    import urllib.request

    request = urllib.request.Request(
        rpc_url, data=body,
        headers={"Content-Type": "application/json", "User-Agent": "NCKH-BlockChain-SolanaMEV/0.1"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        result = json.loads(response.read())
    if result.get("error"):
        raise RuntimeError(f"RPC {method} returned error: {result['error']}")
    return result.get("result")


def parse_utc(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def sha_rank(seed: int, domain: str, *parts: int) -> str:
    key = ":".join(["SolanaMEV-M2-02-v1", str(seed), domain, *(str(part) for part in parts)])
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def compress_ids(ids: list[int]) -> list[tuple[int, int]]:
    if not ids:
        return []
    ordered = sorted(set(ids))
    ranges: list[tuple[int, int]] = []
    start = previous = ordered[0]
    for value in ordered[1:]:
        if value == previous + 1:
            previous = value
            continue
        ranges.append((start, previous + 1))
        start = previous = value
    ranges.append((start, previous + 1))
    return ranges


def build_sampled_epochs(
    *, epoch_frame: list[int], requested_epochs: int, strata_count: int,
    seed: int, slots_per_epoch: int, cluster_size: int, fraction: Decimal,
    buffer_clusters_per_edge: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if len(epoch_frame) < requested_epochs:
        raise ValueError(f"epoch frame has {len(epoch_frame)} complete epochs; {requested_epochs} requested")
    if requested_epochs < strata_count or strata_count < 1:
        raise ValueError("requested epoch count must be at least the positive stratum count")
    if not Decimal(0) < fraction <= Decimal(1) or cluster_size < 1 or buffer_clusters_per_edge < 0:
        raise ValueError("invalid cluster sampling fraction, cluster size, or buffer width")
    if slots_per_epoch % cluster_size:
        raise ValueError("exact cluster sampling requires slots_per_epoch divisible by cluster_size")

    cluster_count = slots_per_epoch // cluster_size
    clusters_per_epoch = int((fraction * cluster_count).to_integral_value(rounding=ROUND_CEILING))
    allocations = [requested_epochs // strata_count] * strata_count
    for i in range(requested_epochs % strata_count):
        allocations[i] += 1

    selected: list[dict[str, Any]] = []
    stratum_summaries: list[dict[str, Any]] = []
    for stratum_index in range(strata_count):
        frame_start = stratum_index * len(epoch_frame) // strata_count
        frame_end = (stratum_index + 1) * len(epoch_frame) // strata_count
        stratum_epochs = epoch_frame[frame_start:frame_end]
        sample_n = allocations[stratum_index]
        chosen_epochs = sorted(
            stratum_epochs,
            key=lambda epoch: sha_rank(seed, "epoch", epoch),
        )[:sample_n]
        stratum_id = f"tier-b-time-q{stratum_index + 1}"
        p_epoch = sample_n / len(stratum_epochs)
        stratum_summaries.append({
            "stratum_id": stratum_id,
            "frame_epoch_count": len(stratum_epochs),
            "frame_first_epoch": stratum_epochs[0],
            "frame_last_epoch": stratum_epochs[-1],
            "sampled_epoch_count": sample_n,
            "epoch_inclusion_probability": p_epoch,
            "selection": "lowest SHA-256 ranks without replacement within the chronological quartile",
        })

        for epoch in chosen_epochs:
            cluster_ids = sorted(
                range(cluster_count),
                key=lambda cluster: sha_rank(seed, "cluster", epoch, cluster),
            )[:clusters_per_epoch]
            selected_set = set(cluster_ids)
            sample_runs = compress_ids(cluster_ids)
            buffers: set[int] = set()
            for run_start, run_end in sample_runs:
                for offset in range(1, buffer_clusters_per_edge + 1):
                    if run_start - offset >= 0 and run_start - offset not in selected_set:
                        buffers.add(run_start - offset)
                    if run_end - 1 + offset < cluster_count and run_end - 1 + offset not in selected_set:
                        buffers.add(run_end - 1 + offset)
            buffer_runs = compress_ids(list(buffers))
            epoch_start = epoch * slots_per_epoch

            def encode_ranges(runs: list[tuple[int, int]]) -> list[dict[str, int]]:
                return [{
                    "cluster_start_inclusive": start,
                    "cluster_end_exclusive": end,
                    "slot_start_inclusive": epoch_start + start * cluster_size,
                    "slot_end_exclusive": epoch_start + end * cluster_size,
                    "cluster_count": end - start,
                    "slot_count": (end - start) * cluster_size,
                } for start, end in runs]

            selected.append({
                "epoch": epoch,
                "stratum_id": stratum_id,
                "frame_epoch_count_in_stratum": len(stratum_epochs),
                "selected_epoch_count_in_stratum": sample_n,
                "epoch_inclusion_probability": p_epoch,
                "cluster_count_in_epoch": cluster_count,
                "selected_cluster_count": len(cluster_ids),
                "cluster_inclusion_probability_given_epoch": len(cluster_ids) / cluster_count,
                "overall_slot_inclusion_probability": p_epoch * len(cluster_ids) / cluster_count,
                "sampled_slots": len(cluster_ids) * cluster_size,
                "sampled_cluster_runs": encode_ranges(sample_runs),
                "buffer_cluster_count": len(buffers),
                "buffer_slots": len(buffers) * cluster_size,
                "buffer_rule": f"{buffer_clusters_per_edge} non-sampled cluster(s) on each side of each selected contiguous run",
                "buffer_cluster_runs": encode_ranges(buffer_runs),
                "selected_cluster_id_sha256": hashlib.sha256(
                    json_bytes(cluster_ids)
                ).hexdigest(),
            })
    selected.sort(key=lambda row: row["epoch"])
    return selected, stratum_summaries


def car_facts(epoch: int) -> dict[str, Any]:
    base = f"https://files.old-faithful.net/{epoch}"
    cid_raw, cid_status, _ = http_bytes(f"{base}/epoch-{epoch}.cid", timeout=60)
    checksum_raw, checksum_status, _ = http_bytes(f"{base}/epoch-{epoch}.sha256", timeout=60)
    if cid_status != 200 or checksum_status != 200:
        raise ValueError(f"CAR sidecar status mismatch: cid={cid_status}, sha256={checksum_status}")
    cid = cid_raw.decode("ascii").strip()
    checksum = checksum_raw.decode("ascii").strip().split()[0].lower()
    _, head_status, headers = http_bytes(f"{base}/epoch-{epoch}.car", method="HEAD", timeout=60)
    size = int(headers.get("Content-Length", "0"))
    if head_status != 200 or size <= 0 or "bytes" not in headers.get("Accept-Ranges", "").lower():
        raise ValueError(f"CAR HEAD/range capability invalid: status={head_status}, size={size}")
    return {
        "cid": cid,
        "published_sha256": checksum,
        "content_length_bytes": size,
        "car_url": f"{base}/epoch-{epoch}.car",
        "head_etag": headers.get("ETag"),
        "head_last_modified": headers.get("Last-Modified"),
    }


def make_windows(
    selected_epochs: list[dict[str, Any]], config_paths: dict[int, str],
    *, slots_per_epoch: int, cluster_size: int,
) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    for row in selected_epochs:
        epoch = row["epoch"]
        common = {
            "epoch": epoch,
            "source_config": config_paths[epoch],
            "stratum": row["stratum_id"],
        }
        p_total = row["overall_slot_inclusion_probability"]
        p_epoch = row["epoch_inclusion_probability"]
        p_cluster = row["cluster_inclusion_probability_given_epoch"]
        for run in row["sampled_cluster_runs"]:
            for cluster_id in range(run["cluster_start_inclusive"], run["cluster_end_exclusive"]):
                start = epoch * slots_per_epoch + cluster_id * cluster_size
                windows.append({
                    **common,
                    "window_id": f"sample-e{epoch}-c{cluster_id:05d}",
                    "cohort_id": "tier-b-sampled",
                    "start_slot": start,
                    "end_slot_exclusive": start + cluster_size,
                    "sampling_probability": p_total,
                    "epoch_inclusion_probability": p_epoch,
                    "cluster_inclusion_probability": p_cluster,
                    "cluster_id": f"e{epoch}:c{cluster_id}",
                    "is_buffer": False,
                    "sampling_cluster_id": f"tier-b:e{epoch}:c{cluster_id}",
                })
        for run in row["buffer_cluster_runs"]:
            for cluster_id in range(run["cluster_start_inclusive"], run["cluster_end_exclusive"]):
                start = epoch * slots_per_epoch + cluster_id * cluster_size
                windows.append({
                    **common,
                    "window_id": f"buffer-e{epoch}-c{cluster_id:05d}",
                    "cohort_id": "tier-b-boundary-buffer",
                    "start_slot": start,
                    "end_slot_exclusive": start + cluster_size,
                    "sampling_probability": None,
                    "epoch_inclusion_probability": None,
                    "cluster_inclusion_probability": None,
                    "cluster_id": f"e{epoch}:c{cluster_id}",
                    "is_buffer": True,
                    "sampling_cluster_id": f"tier-b-buffer:e{epoch}:c{cluster_id}",
                })
    windows.sort(key=lambda row: (row["epoch"], row["cohort_id"], row["start_slot"]))
    return windows


def run(args: argparse.Namespace) -> dict[str, Any]:
    data_root = args.data_root.expanduser().resolve()
    measurement_path = args.measurement.expanduser().resolve()
    storage_path = args.storage_scenario.expanduser().resolve()
    template_path = args.template_config.expanduser().resolve()
    data_root.mkdir(parents=True, exist_ok=True)
    free_before = shutil.disk_usage(data_root).free
    min_free_bytes = int(args.min_free_gib * 1024**3)
    if free_before < min_free_bytes:
        raise OSError(f"data filesystem has {free_before} free bytes, below configured safety floor")

    measurement = json.loads(measurement_path.read_text(encoding="utf-8"))
    template = json.loads(template_path.read_text(encoding="utf-8"))
    storage = json.loads(storage_path.read_text(encoding="utf-8"))
    previous_report_path = args.report.expanduser().resolve()
    previous_report: dict[str, Any] | None = None
    if not args.refresh_source_preflight and previous_report_path.is_file():
        try:
            candidate_report = json.loads(previous_report_path.read_text(encoding="utf-8"))
            if candidate_report.get("schema_version") == "m2-02.tier-b-sampling.v1":
                previous_report = candidate_report
        except (OSError, ValueError, TypeError):
            previous_report = None

    rpc_url = args.rpc_url
    schedule = rpc_call(rpc_url, "getEpochSchedule", [])
    epoch_info = rpc_call(rpc_url, "getEpochInfo", [{"commitment": "finalized"}])
    current_epoch = int(epoch_info["epoch"])
    start_date = parse_utc(args.date_start)
    requested_end_date = parse_utc(args.date_end_exclusive)
    stored_schedule = measurement.get("epoch_schedule") or {}
    schedule_consistent = (
        int(stored_schedule.get("slots_per_epoch", -1)) == int(schedule["slotsPerEpoch"])
        and int(stored_schedule.get("first_normal_epoch", -1)) == int(schedule["firstNormalEpoch"])
        and int(stored_schedule.get("first_normal_slot", -1)) == int(schedule["firstNormalSlot"])
    )
    if not schedule_consistent:
        raise ValueError("public RPC epoch schedule differs from the pinned M1-05 schedule measurement")

    previous_design = (previous_report or {}).get("sampling_design") or {}
    previous_window = previous_design.get("requested_date_window_utc") or {}
    prior_start_mapping = previous_design.get("start_date_epoch_mapping")
    prior_start_time_matches = False
    prior_mapping_target_matches = False
    try:
        prior_start_time_matches = parse_utc(previous_window.get("start_inclusive", "")) == start_date
        if isinstance(prior_start_mapping, dict):
            prior_mapping_target_matches = parse_utc(prior_start_mapping.get("target_time_utc", "")) == start_date
    except (ValueError, TypeError):
        pass
    reusable_date_mapping = (
        prior_start_time_matches
        and previous_design.get("current_finalized_epoch") == current_epoch
        and isinstance(prior_start_mapping, dict)
        and prior_mapping_target_matches
        and int(schedule["slotsPerEpoch"]) == int(previous_design.get("clusters_per_epoch", -1)) * args.cluster_size
    )
    date_mapping_reused = False
    if reusable_date_mapping:
        start_mapping = prior_start_mapping
        date_mapping_reused = True
    else:
        start_mapping = epoch_for_timestamp(start_date, schedule, current_epoch, rpc_url)

    latest_full_epoch_exclusive = current_epoch
    prior_end_mapping = previous_design.get("end_date_epoch_mapping")
    prior_end_time_matches = False
    try:
        prior_end_time_matches = parse_utc(previous_window.get("end_exclusive", "")) == requested_end_date
    except (ValueError, TypeError):
        pass
    if requested_end_date <= dt.datetime.now(dt.timezone.utc):
        prior_end_mapping_target_matches = False
        try:
            if isinstance(prior_end_mapping, dict):
                prior_end_mapping_target_matches = parse_utc(prior_end_mapping.get("target_time_utc", "")) == requested_end_date
        except (ValueError, TypeError):
            pass
        if (reusable_date_mapping and prior_end_time_matches and isinstance(prior_end_mapping, dict)
                and prior_end_mapping_target_matches):
            end_mapping = prior_end_mapping
            date_mapping_reused = True
        else:
            end_mapping = epoch_for_timestamp(requested_end_date, schedule, current_epoch, rpc_url)
        latest_full_epoch_exclusive = min(latest_full_epoch_exclusive, int(end_mapping["epoch"]))
    else:
        end_mapping = None
    # Exclude both partially covered boundary epochs: the first full epoch starts
    # after the epoch containing the requested start; the current finalized
    # epoch is not yet a complete observation.
    first_full_epoch = int(start_mapping["epoch"]) + 1
    epoch_frame = list(range(first_full_epoch, latest_full_epoch_exclusive))
    if not epoch_frame:
        raise ValueError("requested Tier-B date window contains no complete epochs")
    epoch_frame_cutoff_slot = start_slot(latest_full_epoch_exclusive, schedule)
    # A future requested end date is truncated at the current finalized epoch.
    # Do not probe the current epoch's first block timestamp: some public RPCs
    # return repeated skipped/missing-slot errors there, and the epoch number
    # plus deterministic schedule already defines this frame boundary.
    epoch_frame_cutoff_time = (
        end_mapping["start_boundary_time_utc"] if end_mapping is not None else None
    )

    selected_epochs, strata = build_sampled_epochs(
        epoch_frame=epoch_frame,
        requested_epochs=args.epoch_count,
        strata_count=args.strata_count,
        seed=args.seed,
        slots_per_epoch=int(schedule["slotsPerEpoch"]),
        cluster_size=args.cluster_size,
        fraction=Decimal(args.fraction),
        buffer_clusters_per_edge=args.buffer_clusters_per_edge,
    )

    previous_preflight: dict[int, dict[str, Any]] = {}
    if previous_report is not None:
        previous_rows = previous_report.get("source_preflight", {}).get("results", [])
        same_plan = (
            previous_design.get("seed") == args.seed
            and previous_design.get("eligible_epoch_end_exclusive") == latest_full_epoch_exclusive
            and previous_design.get("first_full_eligible_epoch") == first_full_epoch
            and prior_start_time_matches
            and prior_end_time_matches
            and previous_report.get("selected_epochs") == selected_epochs
        )
        if same_plan:
            for previous_row in previous_rows:
                if source_result_cache_valid(previous_row, data_root):
                    previous_preflight[int(previous_row["epoch"])] = previous_row

    slot_count = int(schedule["slotsPerEpoch"])
    results: list[dict[str, Any]] = []
    config_paths: dict[int, str] = {}
    total_index_bytes = 0
    source_configs: list[dict[str, Any]] = []
    for number, row in enumerate(selected_epochs, 1):
        epoch = row["epoch"]
        cached_result = None
        if not args.refresh_source_preflight:
            try:
                cached_result = read_source_preflight_checkpoint(data_root, epoch)
            except (KeyError, OSError, ValueError, TypeError) as error:
                print(f"Ignoring invalid source-preflight checkpoint for epoch={epoch}: {error}", flush=True)
            if cached_result is None:
                cached_result = previous_preflight.get(epoch)
        if cached_result is not None:
            result = dict(cached_result)
            result["stratum_id"] = row["stratum_id"]
            result["preflight_cache_reused"] = True
            results.append(result)
            config_paths[epoch] = result["source_config"]["path"]
            source_configs.append({"epoch": epoch, **result["source_config"]})
            total_index_bytes += int(result["slot_index"]["bytes"])
            print(f"Tier-B source preflight {number}/{len(selected_epochs)} epoch={epoch} (reused verified cache)", flush=True)
            if not (data_root / "raw" / "m2-02" / "source-preflight" / f"epoch-{epoch}.json").is_file():
                write_source_preflight_checkpoint(data_root, {key: value for key, value in result.items() if key != "preflight_cache_reused"})
            continue

        print(f"Tier-B source preflight {number}/{len(selected_epochs)} epoch={epoch}", flush=True)
        start = start_slot(epoch, schedule)
        end = start + slot_count
        result: dict[str, Any] = {
            "epoch": epoch,
            "stratum_id": row["stratum_id"],
            "full_epoch_slot_range": {"start_inclusive": start, "end_exclusive": end},
            "full_car_body_downloaded": False,
        }
        try:
            facts = car_facts(epoch)
            config = {
                "epoch": epoch,
                "start_slot": start,
                "end_slot_exclusive": end,
                "source_base_url": f"https://files.old-faithful.net/{epoch}",
                "car_cid": facts["cid"],
                "car_sha256": facts["published_sha256"],
                "car_size_bytes": facts["content_length_bytes"],
            }
            remote = verify_remote_car(config)
            index_path = data_root / "raw" / f"epoch={epoch}" / f"epoch-{epoch}.slots.txt"
            config["source_slots_index_path"] = str(index_path)
            raw_dir = data_root / "raw" / f"epoch={epoch}" / f"slot_range={start}-{end - 1}"
            slots, slots_sha, used_index_path = load_source_slots(config, raw_dir)
            index_bytes = used_index_path.stat().st_size
            if index_bytes > MAX_SOURCE_INDEX_BYTES:
                raise ValueError(f"slot index exceeded the {MAX_SOURCE_INDEX_BYTES}-byte safety limit")
            inside = [slot for slot in slots if start <= slot < end]
            outside = [slot for slot in slots if slot < start or slot >= end]
            if len(inside) == 0 or len(inside) > slot_count:
                raise ValueError(f"implausible Old Faithful slot-index count {len(inside)}")
            config_path = PROJECT_ROOT / "pipeline" / "configs" / "m2-02" / f"epoch-{epoch}.json"
            config_sha = write_source_config(
                epoch=epoch,
                car_entry={"cid": facts["cid"], "published_sha256": facts["published_sha256"], "content_length_bytes": facts["content_length_bytes"]},
                template=template,
                start_slot=start,
                end_slot_exclusive=end,
                target=config_path,
            )
            config_relpath = config_path.relative_to(PROJECT_ROOT).as_posix()
            config_paths[epoch] = config_relpath
            source_configs.append({"epoch": epoch, "path": config_relpath, "sha256": config_sha})
            total_index_bytes += index_bytes
            result.update({
                "status": "preflight_passed_candidate_only",
                "car": {
                    "url": facts["car_url"],
                    "content_length_bytes": facts["content_length_bytes"],
                    "cid": facts["cid"],
                    "published_sha256": facts["published_sha256"],
                    "metadata_sidecars_match": True,
                    "etag": facts["head_etag"],
                    "last_modified": facts["head_last_modified"],
                    "car_header_version": remote["car_header_version"],
                    "car_root_cid_matches": remote["car_root_cid_matches"],
                    "http_range_supported": remote["http_range_supported"],
                    "full_sha256_recomputed": False,
                },
                "slot_index": {
                    "path_relative_to_data_root": used_index_path.resolve().relative_to(data_root).as_posix(),
                    "sha256": slots_sha,
                    "bytes": index_bytes,
                    "rows_total": len(slots),
                    "rows_in_epoch": len(inside),
                    "rows_outside_epoch_boundary": outside,
                    "slots_without_archive_index_entry": slot_count - len(inside),
                    "coverage_limit": "Index validates representation/range only; skipped slots and archive omissions are not distinguished.",
                },
                "source_config": {"path": config_relpath, "sha256": config_sha},
            })
        except Exception as error:
            result.update({"status": "preflight_failed", "error": f"{type(error).__name__}: {error}"})
        if result["status"] == "preflight_passed_candidate_only":
            write_source_preflight_checkpoint(data_root, result)
        results.append(result)

    preflight_ok = len(results) == args.epoch_count and all(row["status"] == "preflight_passed_candidate_only" for row in results)
    source_windows_path: Path | None = None
    job_plan_path: Path | None = None
    windows_sha: str | None = None
    job_plan_hash: str | None = None
    unit_count: int | None = None
    total_requested_slots = 0
    sampled_slots = sum(row["sampled_slots"] for row in selected_epochs)
    buffer_slots = sum(row["buffer_slots"] for row in selected_epochs)
    eligible_frame_slots = len(epoch_frame) * slot_count
    selected_epoch_slots = len(selected_epochs) * slot_count
    if preflight_ok:
        windows = make_windows(selected_epochs, config_paths, slots_per_epoch=slot_count, cluster_size=args.cluster_size)
        total_requested_slots = sum(window["end_slot_exclusive"] - window["start_slot"] for window in windows)
        windows_payload = {
            "schema_version": "j1.source-windows.v1",
            "plan_id": f"m2-tier-b-v1-seed-{args.seed}",
            "sampling": {
                "design": "two-stage stratified epoch and 64-slot cluster SHA256-rank sample; boundary buffers excluded from sample denominator",
                "seed": args.seed,
                "seed_namespace": "SolanaMEV-M2-02-v1",
                "cluster_size_slots": args.cluster_size,
                "cluster_fraction_within_selected_epoch": args.fraction,
                "strata": [row["stratum_id"] for row in strata],
            },
            "windows": windows,
        }
        source_windows_path = data_root / "raw" / "m2-02" / "tier-b-source-windows.json"
        windows_sha = write_or_verify_json(source_windows_path, windows_payload)
        job_plan_path = data_root / "raw" / "m2-02" / "tier-b-job-plan.json"
        plan_result = plan_ranges(source_windows_path, job_plan_path, 10_000, 128)
        job_plan = json.loads(job_plan_path.read_text(encoding="utf-8"))
        job_plan_hash = validate_plan(job_plan)
        unit_count = len(job_plan["units"])

    data_per_epoch = int(storage["source_measurement"]["raw_plus_parquet_bytes_per_epoch_linear_estimate"])
    margin = 1.25
    projected_bytes_without_buffer = math.ceil(sampled_slots / slot_count * data_per_epoch * margin)
    projected_bytes_with_buffer = math.ceil((sampled_slots + buffer_slots) / slot_count * data_per_epoch * margin)
    free_after = shutil.disk_usage(data_root).free
    return {
        "schema_version": "m2-02.tier-b-sampling.v1",
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": "sampling_plan_and_source_preflight_passed_not_collected" if preflight_ok else "partial_source_preflight",
        "sampling_design": {
            "requested_date_window_utc": {"start_inclusive": args.date_start, "end_exclusive": args.date_end_exclusive},
            "first_epoch_containing_start_date": start_mapping["epoch"],
            "first_full_eligible_epoch": first_full_epoch,
            "current_finalized_epoch": current_epoch,
            "eligible_epoch_end_exclusive": latest_full_epoch_exclusive,
            "eligible_epoch_cutoff_boundary_time_utc": epoch_frame_cutoff_time,
            "eligible_epoch_frame_end_slot_exclusive": epoch_frame_cutoff_slot,
            "eligible_full_epoch_count": len(epoch_frame),
            "start_date_epoch_mapping": start_mapping,
            "end_date_epoch_mapping": end_mapping,
            "date_mapping_reused_from_previous_manifest": date_mapping_reused,
            "requested_epoch_count": args.epoch_count,
            "eligible_frame_slots": eligible_frame_slots,
            "seed": args.seed,
            "seed_namespace": "SolanaMEV-M2-02-v1",
            "epoch_selection_algorithm": "SHA-256 rank without replacement within four chronological equal-epoch-count strata; 10 epochs per stratum",
            "cluster_size_slots": args.cluster_size,
            "clusters_per_epoch": slot_count // args.cluster_size,
            "selected_clusters_per_epoch": selected_epochs[0]["selected_cluster_count"],
            "cluster_fraction_within_selected_epoch": args.fraction,
            "realized_cluster_sampling_fraction_within_selected_epochs": sampled_slots / selected_epoch_slots,
            "realized_slot_sampling_fraction_across_eligible_epoch_frame": sampled_slots / eligible_frame_slots,
            "cluster_selection_algorithm": "SHA-256 rank without replacement within each selected epoch",
            "buffer_clusters_per_selected_run_edge": args.buffer_clusters_per_edge,
            "buffer_is_in_sample_denominator": False,
            "strata": strata,
        },
        "selected_epochs": selected_epochs,
        "source_preflight": {
            "passed_epoch_count": sum(row["status"] == "preflight_passed_candidate_only" for row in results),
            "candidate_epoch_count": len(results),
            "results": results,
            "source_configs": source_configs,
        },
        "sample_size": {
            "sampled_clusters": sum(row["selected_cluster_count"] for row in selected_epochs),
            "sampled_slots": sampled_slots,
            "sampled_slots_denominator_excludes_boundary_buffers": True,
            "selected_epoch_slots_denominator": selected_epoch_slots,
            "eligible_frame_slots_denominator": eligible_frame_slots,
            "realized_cluster_sampling_fraction_within_selected_epochs": sampled_slots / selected_epoch_slots,
            "realized_slot_sampling_fraction_across_eligible_epoch_frame": sampled_slots / eligible_frame_slots,
            "sampled_epoch_equivalents": sampled_slots / slot_count,
            "buffer_clusters": sum(row["buffer_cluster_count"] for row in selected_epochs),
            "buffer_slots": buffer_slots,
            "total_requested_slots_in_j1_plan": total_requested_slots,
            "j1_window_count": total_requested_slots // args.cluster_size,
            "j1_unit_slots_limit": 10_000,
            "j1_unit_count": unit_count,
        },
        "storage_projection": {
            "method": "linear extrapolation from M1-05 2,000-slot pilot, with the M1-05 provisional 25% margin",
            "raw_plus_parquet_without_boundary_buffer_bytes": projected_bytes_without_buffer,
            "raw_plus_parquet_with_boundary_buffer_bytes": projected_bytes_with_buffer,
            "measured": False,
        },
        "artifacts": {
            "source_windows_path_relative_to_data_root": source_windows_path.relative_to(data_root).as_posix() if source_windows_path else None,
            "source_windows_sha256": windows_sha,
            "j1_job_plan_path_relative_to_data_root": job_plan_path.relative_to(data_root).as_posix() if job_plan_path else None,
            "j1_job_plan_sha256": job_plan_hash,
            "source_configs_directory": "pipeline/configs/m2-02",
        },
        "storage": {
            "free_bytes_before": free_before,
            "free_bytes_after": free_after,
            "free_bytes_used": free_before - free_after,
            "slot_index_bytes_validated_or_reused": total_index_bytes,
            "minimum_free_space_guard_bytes": min_free_bytes,
            "full_epoch_cars_downloaded": 0,
        },
        "collection": {
            "parquet_generated": False,
            "raw_block_responses_collected": False,
            "slurm_jobs_submitted": 0,
            "hpc_capacity_verified": False,
        },
        "limitations": [
            "This is a reproducible sample/control manifest plus public source preflight, not Tier-B Parquet data.",
            "The current finalized epoch is excluded because it is incomplete; date range is truncated at the latest complete epoch.",
            "The requested end date is month-level in Todo; it is represented as 2026-12-01 UTC exclusive, but future epochs are not sampled.",
            "Time strata are chronological quartiles of the eligible full-epoch frame, not protocol treatment strata; S-01 remains open.",
            "The 10% target is realized within selected epochs; because only 40 eligible epochs are sampled, the realized rate across the entire epoch frame is lower and is reported separately.",
            "Epoch and cluster inclusion probabilities differ by quartile; use the recorded overall probability for weighting.",
            "Boundary buffers are selected conditionally around sample runs and must not enter the Tier-B sample denominator.",
            "The storage projection is linear and does not establish UIT quota or actual throughput; S-05 is still open.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True, help="project data root on E locally or approved HPC filesystem")
    parser.add_argument("--measurement", type=Path, default=DEFAULT_MEASUREMENT)
    parser.add_argument("--storage-scenario", type=Path, default=DEFAULT_STORAGE_SCENARIO)
    parser.add_argument("--template-config", type=Path, default=DEFAULT_TEMPLATE_CONFIG)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--date-start", default="2025-02-01T00:00:00+00:00")
    parser.add_argument("--date-end-exclusive", default="2026-12-01T00:00:00+00:00")
    parser.add_argument("--epoch-count", type=int, default=40)
    parser.add_argument("--strata-count", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20261113)
    parser.add_argument("--fraction", default="0.10")
    parser.add_argument("--cluster-size", type=int, default=64)
    parser.add_argument("--buffer-clusters-per-edge", type=int, default=1)
    parser.add_argument("--min-free-gib", type=float, default=1.0)
    parser.add_argument("--rpc-url", default=RPC_URL)
    parser.add_argument("--refresh-source-preflight", action="store_true", help="recheck every source instead of reusing checksum-validated per-epoch checkpoints")
    args = parser.parse_args()
    try:
        report = run(args)
        atomic_json(args.report.expanduser().resolve(), report)
        print(json.dumps({
            "status": report["status"],
            "selected_epochs": report["sampling_design"]["requested_epoch_count"],
            "source_preflight_passed": report["source_preflight"]["passed_epoch_count"],
            "sampled_slots": report["sample_size"]["sampled_slots"],
            "buffer_slots": report["sample_size"]["buffer_slots"],
            "j1_units": report["sample_size"]["j1_unit_count"],
            "report": str(args.report.expanduser().resolve()),
            "parquet_generated": report["collection"]["parquet_generated"],
            "slurm_jobs_submitted": report["collection"]["slurm_jobs_submitted"],
        }, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "sampling_plan_and_source_preflight_passed_not_collected" else 2
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
