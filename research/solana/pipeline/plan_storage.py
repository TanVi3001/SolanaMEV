#!/usr/bin/env python3
"""Project pilot-derived storage scenarios for the SolanaMEV M2 sampling plan."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
from typing import Any


DEFAULT_TIER_A = [
    {"epoch": 854, "label": "BAM epoch containing 2025-09-25"},
    {"epoch": 1020, "label": "epoch 1020"},
    {"epoch": 1024, "label": "epoch 1024"},
    {"epoch": 1037, "label": "epoch 1037"},
    {"epoch": 1053, "label": "epoch 1053"},
    {"epoch": 1064, "label": "epoch 1064"},
]


def ceil_decimal(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def as_sizes(byte_count: int) -> dict[str, int | float]:
    return {
        "bytes": byte_count,
        "decimal_GB": round(byte_count / 1_000_000_000, 3),
        "GiB": round(byte_count / (1024**3), 3),
    }


def plan(measurement: dict[str, Any], digest: str, args: argparse.Namespace) -> dict[str, Any]:
    fraction = Decimal(args.tier_b_fraction)
    if not Decimal(0) < fraction <= Decimal(1):
        raise ValueError("--tier-b-fraction must be in (0, 1].")
    if args.tier_a_epochs < 1 or args.tier_b_epochs < 0 or args.backup_copies < 0 or args.cluster_size < 1:
        raise ValueError("Invalid epoch, backup-copy, or cluster-size argument.")
    if args.tier_a_epochs > len(DEFAULT_TIER_A):
        raise ValueError(f"--tier-a-epochs must be at most {len(DEFAULT_TIER_A)} (the todo plan's listed Tier A set).")

    projection = measurement["linear_planning_scenarios"]
    source = measurement["source"]
    raw_per_epoch = int(projection["raw_gzip_block_responses"]["linear_estimate_per_epoch_bytes"])
    parquet_per_epoch = int(projection["parquet_outputs"]["linear_estimate_per_epoch_bytes"])
    car_bytes = int(source["car"]["content_length_bytes"])
    slots_per_epoch = int(source["epoch_schedule"]["slots_per_epoch"])
    margin_percent = Decimal(str(projection["planning_margin_percent"]))
    data_per_epoch = raw_per_epoch + parquet_per_epoch

    clusters_per_epoch = math.ceil(Decimal(slots_per_epoch) * fraction / args.cluster_size)
    sample_slots_per_epoch = min(slots_per_epoch, clusters_per_epoch * args.cluster_size)
    tier_b_epoch_equivalents = (
        Decimal(args.tier_b_epochs) * Decimal(sample_slots_per_epoch) / Decimal(slots_per_epoch)
    )
    tier_a_bytes = data_per_epoch * args.tier_a_epochs
    tier_b_bytes = ceil_decimal(Decimal(data_per_epoch) * tier_b_epoch_equivalents)
    retained_bytes = tier_a_bytes + tier_b_bytes
    margin_factor = Decimal(1) + margin_percent / Decimal(100)
    with_margin = ceil_decimal(Decimal(retained_bytes) * margin_factor)
    physical_copies = 1 + args.backup_copies
    copies_with_margin = ceil_decimal(Decimal(retained_bytes * physical_copies) * margin_factor)

    # Low-quota fallback: keep the derived Parquet dataset after each shard has
    # passed the independent audit, while raw block responses remain
    # re-fetchable from the pinned public CAR source. This is steady-state
    # storage only; the active scratch peak is still needed during processing.
    parquet_tier_a_bytes = parquet_per_epoch * args.tier_a_epochs
    parquet_tier_b_bytes = ceil_decimal(
        Decimal(parquet_per_epoch) * tier_b_epoch_equivalents
    )
    parquet_retained_bytes = parquet_tier_a_bytes + parquet_tier_b_bytes
    parquet_with_margin = ceil_decimal(Decimal(parquet_retained_bytes) * margin_factor)
    parquet_copies_with_margin = ceil_decimal(
        Decimal(parquet_retained_bytes * physical_copies) * margin_factor
    )

    tier_a = DEFAULT_TIER_A[: args.tier_a_epochs]
    car_measurement_file = None
    car_epoch_sizes = []
    if args.car_measurements:
        car_measurement_file = str(args.car_measurements)
        car_report = json.loads(args.car_measurements.read_text(encoding="utf-8"))
        measured = {int(item["epoch"]): item for item in car_report["car_measurements"]}
        for entry in tier_a:
            item = measured.get(entry["epoch"])
            if not item or item.get("head_status") != 200 or not item.get("content_length_bytes"):
                raise ValueError(f"Missing successful CAR HEAD measurement for Tier A epoch {entry['epoch']}.")
            car_epoch_sizes.append({
                "epoch": entry["epoch"],
                "label": entry["label"],
                "bytes": int(item["content_length_bytes"]),
            })
        car_mirror_bytes = sum(item["bytes"] for item in car_epoch_sizes)
        car_mirror_basis = "sum of successful HTTP HEAD Content-Length measurements for each listed Tier A epoch"
        car_mirror_warning = "CAR bodies were not downloaded; published SHA-256 sidecars were recorded but full CAR hashes were not recomputed locally."
    else:
        # Fallback proxy: use epoch 1064 CAR size for each Tier A epoch.
        car_epoch_sizes = [{
            "epoch": entry["epoch"],
            "label": entry["label"],
            "bytes": car_bytes,
            "basis": "proxy from epoch 1064",
        } for entry in tier_a]
        car_mirror_bytes = car_bytes * args.tier_a_epochs
        car_mirror_basis = "epoch 1064 size applied as a proxy to every Tier A epoch"
        car_mirror_warning = "Actual per-epoch CAR sizes are needed before quota approval."
    raw_parquet_plus_mirror = retained_bytes + car_mirror_bytes
    mirror_with_margin = ceil_decimal(Decimal(raw_parquet_plus_mirror) * margin_factor)
    mirror_copies_with_margin = ceil_decimal(
        Decimal(raw_parquet_plus_mirror * physical_copies) * margin_factor
    )

    return {
        "schema_version": "1.1.0",
        "status": "planning_scenario_not_quota_confirmation",
        "source_measurement": {
            "path": str(args.measurement),
            "sha256": digest,
            "measured_at_utc": measurement["measured_at_utc"],
            "epoch": source["epoch"],
            "pilot_slots": source["pilot_slot_count"],
            "slots_per_epoch": slots_per_epoch,
            "measured_epoch_1064_car_bytes": car_bytes,
            "raw_gzip_bytes_per_epoch_linear_estimate": raw_per_epoch,
            "parquet_bytes_per_epoch_linear_estimate": parquet_per_epoch,
            "raw_plus_parquet_bytes_per_epoch_linear_estimate": data_per_epoch,
        },
        "todo_sampling_plan": {
            "tier_a_epochs": tier_a,
            "tier_a_epoch_count": args.tier_a_epochs,
            "tier_b_epoch_count_approx": args.tier_b_epochs,
            "tier_b_sample_fraction": str(fraction),
            "tier_b_cluster_slots": args.cluster_size,
            "tier_b_clusters_per_epoch_ceil": clusters_per_epoch,
            "tier_b_sampled_slots_per_epoch": sample_slots_per_epoch,
            "tier_b_total_sampled_slots": sample_slots_per_epoch * args.tier_b_epochs,
            "tier_b_epoch_equivalents": float(tier_b_epoch_equivalents),
            "total_epoch_equivalents": float(Decimal(args.tier_a_epochs) + tier_b_epoch_equivalents),
        },
        "storage_scenarios": {
            "raw_gzip_plus_parquet_single_copy": {
                "tier_a": as_sizes(tier_a_bytes),
                "tier_b": as_sizes(tier_b_bytes),
                "total_before_margin": as_sizes(retained_bytes),
                "planning_margin_percent": float(margin_percent),
                "total_with_margin": as_sizes(with_margin),
            },
            "raw_gzip_plus_parquet_with_backup": {
                "backup_copies": args.backup_copies,
                "physical_copies_including_primary": physical_copies,
                "total_with_margin": as_sizes(copies_with_margin),
            },
            "parquet_only_after_audited_raw_cleanup": {
                "tier_a": as_sizes(parquet_tier_a_bytes),
                "tier_b": as_sizes(parquet_tier_b_bytes),
                "total_before_margin": as_sizes(parquet_retained_bytes),
                "planning_margin_percent": float(margin_percent),
                "primary_only_with_margin": as_sizes(parquet_with_margin),
                "same_with_backup_copies_and_margin": as_sizes(parquet_copies_with_margin),
                "raw_bytes_removed_from_steady_state": as_sizes(retained_bytes - parquet_retained_bytes),
                "retention_rule": (
                    "Do not remove raw responses until the shard passes independent audit, "
                    "its manifest and checksums are archived, and the pinned CAR source is confirmed retrievable."
                ),
                "warning": (
                    "This is a conditional steady-state fallback, not peak scratch capacity. "
                    "It is valid only if raw responses can be fetched again and the research protocol permits this retention policy."
                ),
            },
            "local_tier_a_car_mirror": {
                "measurement_file": car_measurement_file,
                "measurement_basis": car_mirror_basis,
                "tier_a_car_epoch_sizes": car_epoch_sizes,
                "tier_a_car_mirror_estimate": as_sizes(car_mirror_bytes),
                "raw_parquet_and_mirror_with_margin": as_sizes(mirror_with_margin),
                "same_with_backup_copies_and_margin": as_sizes(mirror_copies_with_margin),
                "warning": car_mirror_warning,
            },
        },
        "limitations": [
            "Raw and Parquet full-epoch sizes are linear extrapolations from one contiguous 2,000-slot pilot.",
            "The 25% margin is a planning assumption, not an empirical uncertainty interval.",
            "Tier B cluster activity may differ from the pilot window.",
            "Temporary files and filesystem overhead are excluded; the backup scenario counts explicit copies only.",
            "UIT HPC quota, scheduler allocation, GPU/MIG runtime, and non-1064 CAR sizes remain unverified.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measurement", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tier-a-epochs", type=int, default=6)
    parser.add_argument("--tier-b-epochs", type=int, default=40)
    parser.add_argument("--tier-b-fraction", default="0.10")
    parser.add_argument("--cluster-size", type=int, default=64)
    parser.add_argument("--backup-copies", type=int, default=1)
    parser.add_argument("--car-measurements", type=Path, help="Optional JSON of per-epoch HTTP HEAD measurements for Tier A CAR files")
    args = parser.parse_args()

    measurement_bytes = args.measurement.read_bytes()
    measurement = json.loads(measurement_bytes)
    digest = hashlib.sha256(measurement_bytes).hexdigest()
    result = plan(measurement, digest, args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "tier_a_epochs": result["todo_sampling_plan"]["tier_a_epoch_count"],
        "tier_b_epoch_equivalents": result["todo_sampling_plan"]["tier_b_epoch_equivalents"],
        "one_copy_with_margin_GB": result["storage_scenarios"]["raw_gzip_plus_parquet_single_copy"]["total_with_margin"]["decimal_GB"],
        "with_backup_and_margin_GB": result["storage_scenarios"]["raw_gzip_plus_parquet_with_backup"]["total_with_margin"]["decimal_GB"],
    }, indent=2))


if __name__ == "__main__":
    main()
