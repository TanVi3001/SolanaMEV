#!/usr/bin/env python3
"""Independently audit frozen M2-02 sample/weight arithmetic.

This standard-library-only check reads the checked-in frozen manifest. It does
not rebuild the sample, fetch sources, inspect Parquet, or collect data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "research/solana/pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json"
EXPECTED_MANIFEST_SHA256 = "365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f"
DEFAULT_REPORT = ROOT / "research/solana/pipeline/evidence/m2-02/m2-02-manifest-weight-arithmetic-20261117.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def near(actual: float, expected: Fraction, tolerance: float = 1e-15) -> bool:
    return math.isclose(actual, float(expected), rel_tol=0.0, abs_tol=tolerance)


def audit(manifest_path: Path) -> dict[str, Any]:
    raw = manifest_path.read_bytes()
    manifest_sha = hashlib.sha256(raw).hexdigest()
    if manifest_sha != EXPECTED_MANIFEST_SHA256:
        raise ValueError(f"Frozen manifest hash changed: {manifest_sha}")
    manifest = json.loads(raw.decode("utf-8-sig"))
    design = manifest["sampling_design"]
    size = manifest["sample_size"]
    selected = manifest["selected_epochs"]
    strata = design["strata"]

    checks: dict[str, bool] = {}
    checks["frozen_manifest_sha256"] = manifest_sha == EXPECTED_MANIFEST_SHA256
    checks["seed_and_cluster_design"] = (
        design["seed"] == 20261113
        and design["cluster_size_slots"] == 64
        and design["clusters_per_epoch"] == 6750
        and design["selected_clusters_per_epoch"] == 675
        and Fraction(str(design["realized_cluster_sampling_fraction_within_selected_epochs"])) == Fraction(1, 10)
    )
    checks["eligible_frame"] = (
        design["eligible_full_epoch_count"] == 349
        and design["eligible_frame_slots"] == 349 * 432_000
        and size["eligible_frame_slots_denominator"] == 349 * 432_000
    )
    checks["four_strata_and_40_selected_epochs"] = (
        len(strata) == 4
        and len(selected) == 40
        and len({row["epoch"] for row in selected}) == 40
        and all(row["sampled_epoch_count"] == 10 for row in strata)
        and all(row["selected_epoch_count_in_stratum"] == 10 for row in selected)
    )

    epoch_rows = []
    weighted_slot_total = Fraction(0, 1)
    inclusion_checks = []
    for row in selected:
        frame_count = int(row["frame_epoch_count_in_stratum"])
        selected_count = int(row["selected_epoch_count_in_stratum"])
        cluster_pi = Fraction(int(row["selected_cluster_count"]), int(row["cluster_count_in_epoch"]))
        epoch_pi = Fraction(selected_count, frame_count)
        slot_pi = epoch_pi * cluster_pi
        observed_slot_pi = float(row["overall_slot_inclusion_probability"])
        observed_epoch_pi = float(row["epoch_inclusion_probability"])
        row_ok = (
            row["selected_cluster_count"] == 675
            and row["sampled_slots"] == 675 * 64
            and Fraction(str(row["cluster_inclusion_probability_given_epoch"])) == cluster_pi
            and near(observed_epoch_pi, epoch_pi)
            and near(observed_slot_pi, slot_pi)
        )
        inclusion_checks.append(row_ok)
        weighted_slot_total += Fraction(int(row["sampled_slots"]), 1) / slot_pi
        epoch_rows.append(
            {
                "epoch": int(row["epoch"]),
                "stratum_id": row["stratum_id"],
                "frame_epochs_in_stratum": frame_count,
                "selected_epochs_in_stratum": selected_count,
                "sampled_clusters": int(row["selected_cluster_count"]),
                "sampled_slots": int(row["sampled_slots"]),
                "slot_inclusion_probability_fraction": f"{slot_pi.numerator}/{slot_pi.denominator}",
                "slot_expansion_weight": int(1 / slot_pi),
                "probability_fields_match": row_ok,
            }
        )

    sample_slots = sum(int(row["sampled_slots"]) for row in selected)
    buffer_slots = sum(int(row["buffer_slots"]) for row in selected)
    buffer_clusters = sum(int(row["buffer_cluster_count"]) for row in selected)
    frame_slots = int(design["eligible_frame_slots"])
    sample_fraction = Fraction(sample_slots, frame_slots)
    checks["each_epoch_inclusion_probability"] = all(inclusion_checks)
    checks["sampled_slots_and_cluster_count"] = (
        sample_slots == size["sampled_slots"] == 40 * 675 * 64
        and size["sampled_clusters"] == 40 * 675
    )
    checks["buffers_excluded_and_reconciled"] = (
        design["buffer_is_in_sample_denominator"] is False
        and size["sampled_slots_denominator_excludes_boundary_buffers"] is True
        and buffer_slots == size["buffer_slots"] == buffer_clusters * 64
        and sample_slots + buffer_slots == size["total_requested_slots_in_j1_plan"]
    )
    checks["realized_frame_fraction"] = near(
        float(design["realized_slot_sampling_fraction_across_eligible_epoch_frame"]),
        sample_fraction,
    )
    checks["weighted_sample_reconstructs_frame_size"] = (
        weighted_slot_total == Fraction(frame_slots, 1)
    )

    all_pass = all(checks.values())
    return {
        "schema_version": "solanamev.m2_02.manifest_weight_arithmetic.v1",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "task": "M2-02",
        "operation": "Independent standard-library arithmetic audit of the frozen Tier-B sampling manifest",
        "input": {
            "path": manifest_path.relative_to(ROOT).as_posix(),
            "sha256": manifest_sha,
        },
        "checks": checks,
        "metrics": {
            "seed": int(design["seed"]),
            "eligible_epoch_count": int(design["eligible_full_epoch_count"]),
            "selected_epoch_count": len(selected),
            "selected_epochs_per_stratum": [int(row["sampled_epoch_count"]) for row in strata],
            "clusters_per_epoch": int(design["clusters_per_epoch"]),
            "selected_clusters_per_epoch": int(design["selected_clusters_per_epoch"]),
            "within_selected_epoch_cluster_fraction": float(design["realized_cluster_sampling_fraction_within_selected_epochs"]),
            "sampled_slots_excluding_buffers": sample_slots,
            "buffer_clusters": buffer_clusters,
            "buffer_slots_excluded_from_sample_denominator": buffer_slots,
            "full_frame_slots": frame_slots,
            "sample_fraction_of_full_epoch_frame": float(sample_fraction),
            "sample_fraction_percent_of_full_epoch_frame": float(sample_fraction * 100),
            "horvitz_thompson_weighted_slot_total": weighted_slot_total.numerator // weighted_slot_total.denominator,
            "stratum_slot_expansion_weights": {
                str(row["stratum_id"]): int(1 / (Fraction(int(row["sampled_epoch_count"]), int(row["frame_epoch_count"])) * Fraction(1, 10)))
                for row in strata
            },
            "planned_j1_units": int(size["j1_unit_count"]),
            "planned_j1_windows": int(size["j1_window_count"]),
            "planned_j1_slots_including_buffers": int(size["total_requested_slots_in_j1_plan"]),
        },
        "per_selected_epoch": epoch_rows,
        "collection_status": manifest["collection"],
        "result": "PASS_DESIGN_ARITHMETIC_ONLY_NOT_DATA_COMPLETENESS" if all_pass else "FAIL",
        "interpretation": (
            "The frozen sampling probabilities, expansion weights, buffer denominator and frame counts reconcile. "
            "This is a design-math check only; it does not verify collected Tier-B data or acceptance of M2-02."
        ),
        "remaining_dod": [
            "Full Tier-B data and Parquet for all 40 frozen epochs are absent.",
            "Full-sample coverage, DEX/leader distribution, and rare-event sensitivity remain unmeasured.",
        ],
    }


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix=path.name + ".", suffix=".tmp", delete=False,
    ) as handle:
        temporary = Path(handle.name)
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    manifest_path = args.manifest if args.manifest.is_absolute() else ROOT / args.manifest
    report_path = args.report if args.report.is_absolute() else ROOT / args.report
    report = audit(manifest_path)
    atomic_json(report_path, report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["result"].startswith("PASS") else 2


if __name__ == "__main__":
    raise SystemExit(main())
