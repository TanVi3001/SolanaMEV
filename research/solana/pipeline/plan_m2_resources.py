#!/usr/bin/env python3
"""Project M2 storage and CPU/RAM needs from measured M1-05 pilot evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_VALIDATION = Path(__file__).resolve().parents[1] / "validation"


def load_json(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def rounded(value: float, digits: int = 3) -> float:
    return round(value, digits)


def build_estimate(measurement: dict[str, Any], benchmark: dict[str, Any], tiers: dict[str, Any]) -> dict[str, Any]:
    pilot = measurement["pilot"]
    observed = pilot["gzip_block_responses"]
    pilot_slots = int(measurement["source"]["pilot_slot_count"])
    slots_per_epoch = int(measurement["source"]["epoch_schedule"]["slots_per_epoch"])
    raw_bytes = int(observed["gzip_bytes"])
    parquet_bytes = int(pilot["parquet_bytes"])

    scope = tiers["todo_sampling_plan"]
    epoch_equivalents = int(scope["total_epoch_equivalents"])
    total_slots = epoch_equivalents * slots_per_epoch
    pilot_equivalents = total_slots / pilot_slots

    fetch_seconds = float(pilot["run_duration"]["elapsed_seconds"])
    fetch_workers = int(pilot["configured_fetch_workers"])
    replay = benchmark["run"]["resource_usage"]
    replay_seconds = float(replay["elapsed_seconds"])
    cpu_seconds = float(replay["total_cpu_seconds"])
    peak_rss_gib = float(replay["maximum_resident_set_size_gib"])

    storage = tiers["storage_scenarios"]
    raw_plus = storage["raw_gzip_plus_parquet_single_copy"]
    raw_plus_backup = storage["raw_gzip_plus_parquet_with_backup"]
    parquet_only = storage["parquet_only_after_audited_raw_cleanup"]
    car_mirror = storage["local_tier_a_car_mirror"]

    return {
        "schema_version": "1.0.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "planning_projection_from_one_audited_2000_slot_pilot",
        "scope": {
            "tier_a_full_epochs": int(scope["tier_a_epoch_count"]),
            "tier_b_epochs_sampled": int(scope["tier_b_epoch_count_approx"]),
            "tier_b_fraction_per_epoch": scope["tier_b_sample_fraction"],
            "tier_b_epoch_equivalents": int(scope["tier_b_epoch_equivalents"]),
            "total_epoch_equivalents": epoch_equivalents,
            "slots_per_epoch": slots_per_epoch,
            "projected_slots": total_slots,
            "pilot_equivalents": int(pilot_equivalents),
        },
        "measured_pilot": {
            "epoch": measurement["source"]["epoch"],
            "slot_count": pilot_slots,
            "present_blocks": int(pilot["gzip_block_responses"]["block_count"]),
            "gzip_block_bytes": raw_bytes,
            "parquet_bytes": parquet_bytes,
            "raw_plus_parquet_bytes": raw_bytes + parquet_bytes,
            "fetch_and_decode_elapsed_seconds": rounded(fetch_seconds, 3),
            "fetch_workers": fetch_workers,
            "cached_replay_elapsed_seconds": rounded(replay_seconds, 3),
            "cached_replay_cpu_seconds": rounded(cpu_seconds, 3),
            "cached_replay_peak_rss_bytes": int(replay["maximum_resident_set_size_bytes"]),
            "cached_replay_peak_rss_gib": rounded(peak_rss_gib, 4),
            "host_visible_ram_gib": float(benchmark["environment"]["host_visible_ram_gib"]),
            "gpu_or_mig_measured": False,
        },
        "observed_rates": {
            "fetch_and_decode_slots_per_minute": rounded(pilot_slots / fetch_seconds * 60, 3),
            "cached_replay_slots_per_minute": rounded(pilot_slots / replay_seconds * 60, 3),
            "pilot_raw_gzip_decimal_gb": rounded(raw_bytes / 1e9, 6),
            "pilot_parquet_decimal_gb": rounded(parquet_bytes / 1e9, 6),
        },
        "m2_storage_projections": {
            "raw_plus_parquet_single_copy_with_25pct_margin_bytes": int(raw_plus["total_with_margin"]["bytes"]),
            "raw_plus_parquet_single_copy_with_25pct_margin_decimal_gb": rounded(raw_plus["total_with_margin"]["decimal_GB"], 3),
            "raw_plus_parquet_with_one_backup_and_margin_bytes": int(raw_plus_backup["total_with_margin"]["bytes"]),
            "raw_plus_parquet_with_one_backup_and_margin_decimal_gb": rounded(raw_plus_backup["total_with_margin"]["decimal_GB"], 3),
            "parquet_only_after_audited_raw_cleanup_single_copy_with_margin_bytes": int(parquet_only["primary_only_with_margin"]["bytes"]),
            "parquet_only_after_audited_raw_cleanup_single_copy_with_margin_decimal_gb": rounded(parquet_only["primary_only_with_margin"]["decimal_GB"], 3),
            "parquet_only_after_audited_raw_cleanup_with_backup_and_margin_decimal_gb": rounded(parquet_only["same_with_backup_copies_and_margin"]["decimal_GB"], 3),
            "raw_plus_parquet_with_local_tier_a_car_mirror_and_margin_decimal_gb": rounded(car_mirror["raw_parquet_and_mirror_with_margin"]["decimal_GB"], 3),
            "planning_margin_percent": 25,
            "quota_verified": False,
        },
        "m2_compute_projections": {
            "fetch_and_decode_wall_seconds_one_sequential_lane": rounded(fetch_seconds * pilot_equivalents, 3),
            "fetch_and_decode_wall_hours_one_sequential_lane": rounded(fetch_seconds * pilot_equivalents / 3600, 3),
            "fetch_and_decode_wall_days_one_sequential_lane": rounded(fetch_seconds * pilot_equivalents / 86400, 3),
            "cached_replay_wall_seconds_one_sequential_lane": rounded(replay_seconds * pilot_equivalents, 3),
            "cached_replay_wall_hours_one_sequential_lane": rounded(replay_seconds * pilot_equivalents / 3600, 3),
            "cached_replay_wall_days_one_sequential_lane": rounded(replay_seconds * pilot_equivalents / 86400, 3),
            "aggregate_cpu_hours_for_cached_replay": rounded(cpu_seconds * pilot_equivalents / 3600, 3),
            "measured_peak_rss_gib_per_concurrent_pipeline": rounded(peak_rss_gib, 4),
            "provisional_ram_reserve_gib_per_concurrent_pipeline": rounded(peak_rss_gib * 2, 4),
            "ram_reserve_factor": 2,
            "gpu_mig_hours": None,
            "gpu_mig_status": "Not estimated from the CPU-only data-processing pilot; UIT availability and any MIG-hour claim belong to S-05.",
            "compute_margin": "No additional compute margin applied; serial wall-time scales linearly and is not an HPC performance forecast.",
        },
        "formulas": {
            "pilot_equivalents": "(total_epoch_equivalents * slots_per_epoch) / pilot_slot_count",
            "linear_wall_time": "observed_pilot_wall_seconds * pilot_equivalents",
            "aggregate_cpu_hours": "observed_pilot_cpu_seconds * pilot_equivalents / 3600",
            "provisional_ram_reserve": "observed_peak_rss * 2; factor is a planning assumption, not measured headroom",
        },
        "limitations": [
            "The only processing benchmark is one contiguous 2,000-slot epoch-1064 window.",
            "M2 storage and runtime values are linear projections, not full-epoch or full-M2 measurements.",
            "The 25% storage margin is a planning assumption; it is not an empirical confidence bound.",
            "The cached replay benchmark used already-downloaded, checksum-verified responses and does not include network retrieval.",
            "The fetch-and-decode wall-time projection includes the pilot's network retries and 8-worker settings; throughput may not scale linearly.",
            "The 2x RAM reserve is a planning assumption. GPU/MIG performance, UIT quota, and Slurm limits are not verified here and are tracked in S-05.",
            "Do not delete raw responses under the conditional Parquet-only plan until each shard is audited and the retention policy is approved.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measurement", type=Path, default=DEFAULT_VALIDATION / "m1-05-storage-measurement-20261113.json")
    parser.add_argument("--benchmark", type=Path, default=DEFAULT_VALIDATION / "m1-05-resource-benchmark.json")
    parser.add_argument("--tiers", type=Path, default=DEFAULT_VALIDATION / "m1-05-tier-storage-scenarios.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_VALIDATION / "m1-05-m2-resource-estimate.json")
    args = parser.parse_args()

    measurement, measurement_sha = load_json(args.measurement)
    benchmark, benchmark_sha = load_json(args.benchmark)
    tiers, tiers_sha = load_json(args.tiers)
    if not benchmark["run"]["audit"]["audit_passed"]:
        raise SystemExit("resource benchmark input does not reference an audited run")
    if measurement["pilot"]["gzip_block_responses"]["block_count"] != benchmark["run"]["slot_range"]["present_blocks"]:
        raise SystemExit("storage and resource inputs refer to different block counts")

    estimate = build_estimate(measurement, benchmark, tiers)
    estimate["input_files"] = {
        str(args.measurement): measurement_sha,
        str(args.benchmark): benchmark_sha,
        str(args.tiers): tiers_sha,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(estimate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "status": estimate["status"], "projected_slots": estimate["scope"]["projected_slots"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
