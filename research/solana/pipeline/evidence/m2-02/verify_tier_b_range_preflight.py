#!/usr/bin/env python3
"""Read-only verification of the frozen M2-02 sample-e741-c00020 range.

Requires the local, git-ignored Tier-B source-window and job-plan files. This
script makes no network calls, creates no checkpoints, and writes no outputs.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[5]
PIPELINE = ROOT / "research/solana/pipeline"
sys.path.insert(0, str(PIPELINE))
import j1_jobs  # noqa: E402


MANIFEST = ROOT / "research/solana/pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json"
SOURCE_WINDOWS = ROOT / "research/solana/data/raw/m2-02/tier-b-source-windows.json"
JOB_PLAN = ROOT / "research/solana/data/raw/m2-02/tier-b-job-plan.json"
EXPECTED_MANIFEST_SHA256 = "365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f"
WINDOW_ID = "sample-e741-c00020"
EXPECTED_PLAN_SHA256 = "5330cf8f104a94b96ea07ecb5dddaf6b1893cf41310b728b5084a44ef75cec6b"
EXPECTED_SOURCE_SHA256 = "b14de7a0fbab358ef23d091a902609f7a51f7e0c2e0f991c8205b78c8ac39a62"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def semantic_plan_hash(plan: dict[str, Any]) -> str:
    body = dict(plan)
    body.pop("plan_sha256", None)
    body.pop("created_at_utc", None)
    return hashlib.sha256(canonical_bytes(body)).hexdigest()


def main() -> int:
    for path in (MANIFEST, SOURCE_WINDOWS, JOB_PLAN):
        if not path.is_file():
            raise FileNotFoundError(f"required local input is missing: {path.relative_to(ROOT).as_posix()}")

    manifest_sha = file_sha256(MANIFEST)
    source_sha = file_sha256(SOURCE_WINDOWS)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    source = json.loads(SOURCE_WINDOWS.read_text(encoding="utf-8"))
    plan = json.loads(JOB_PLAN.read_text(encoding="utf-8"))

    expected_source = manifest["artifacts"]["source_windows_sha256"]
    expected_plan = manifest["artifacts"]["j1_job_plan_sha256"]
    plan_hash = j1_jobs.validate_plan(plan)
    independent_plan_hash = semantic_plan_hash(plan)
    window_matches = [row for row in source["windows"] if row.get("window_id") == WINDOW_ID]
    if len(window_matches) != 1:
        raise ValueError(f"expected exactly one frozen source window {WINDOW_ID}")
    window = window_matches[0]
    range_matches = [
        item
        for unit in plan["units"]
        for item in unit["ranges"]
        if item.get("epoch") == 741
        and item.get("start_slot") == 320_113_280
        and item.get("end_slot_exclusive") == 320_113_344
        and item.get("cohort_id") == "tier-b-sampled"
    ]
    if len(range_matches) != 1:
        raise ValueError(f"expected exactly one frozen job-plan range, found {len(range_matches)}")
    item = range_matches[0]

    range_seed = {
        key: item[key]
        for key in ("cohort_id", "epoch", "start_slot", "end_slot_exclusive", "source_config_sha256")
    }
    recomputed_range_id = "r-" + hashlib.sha256(canonical_bytes(range_seed)).hexdigest()[:16]
    enriched = j1_jobs.enrich_sampled_tier_b_range(
        item,
        source_window_plan_path=SOURCE_WINDOWS,
        expected_source_window_plan_sha256=plan["source_window_plan_sha256"],
        sampling_manifest=manifest,
        sampling_manifest_path=MANIFEST,
        sampling_manifest_sha256=manifest_sha,
    )
    output_path = j1_jobs.range_output_dir(ROOT / "research/solana/data", plan_hash, item)
    checkpoint_path, lock_path = j1_jobs.state_paths(ROOT / "research/solana/data", plan_hash, item["range_id"])

    sample_epoch = int(window["epoch"])
    cluster_num = 20
    epoch_row = next(
        row for row in manifest["selected_epochs"]
        if int(row["epoch"]) == sample_epoch and row["stratum_id"] == window["stratum"]
    )
    sample_runs = [
        run for run in epoch_row["sampled_cluster_runs"]
        if int(run["cluster_start_inclusive"]) <= cluster_num < int(run["cluster_end_exclusive"])
    ]
    buffer_runs = [
        run for run in epoch_row["buffer_cluster_runs"]
        if int(run["cluster_start_inclusive"]) <= cluster_num < int(run["cluster_end_exclusive"])
    ]
    if len(sample_runs) != 1 or buffer_runs:
        raise ValueError("the target cluster is not uniquely sampled or is listed as a buffer")
    p_epoch = float(epoch_row["selected_epoch_count_in_stratum"]) / float(epoch_row["frame_epoch_count_in_stratum"])
    p_cluster = float(epoch_row["selected_cluster_count"]) / float(epoch_row["cluster_count_in_epoch"])
    p_overall = p_epoch * p_cluster

    checks = {
        "manifest_sha256_matches_frozen_digest": manifest_sha == EXPECTED_MANIFEST_SHA256,
        "source_windows_sha256_matches_manifest_and_frozen_digest": source_sha == expected_source == EXPECTED_SOURCE_SHA256,
        "j1_validator_plan_hash_matches_manifest": plan_hash == expected_plan == EXPECTED_PLAN_SHA256,
        "independent_plan_hash_matches_validator": independent_plan_hash == plan_hash,
        "range_id_matches_independent_recomputation": recomputed_range_id == item["range_id"] == "r-455441b9302193db",
        "range_matches_frozen_source_window": all(
            window.get(key) == item.get(key)
            for key in ("epoch", "start_slot", "end_slot_exclusive", "cohort_id", "stratum", "sampling_cluster_id")
        ),
        "range_is_a_sample_not_a_buffer": enriched["is_buffer"] is False and len(sample_runs) == 1 and not buffer_runs,
        "two_stage_weights_match_frozen_manifest": (
            abs(p_epoch - float(epoch_row["epoch_inclusion_probability"])) < 1e-12
            and abs(p_cluster - float(epoch_row["cluster_inclusion_probability_given_epoch"])) < 1e-12
            and abs(p_overall - float(window["sampling_probability"])) < 1e-12
        ),
        "no_existing_range_output_checkpoint_or_lock": not output_path.exists() and not checkpoint_path.exists() and not lock_path.exists(),
    }
    result = {
        "schema_version": "solanamev.m2_02.tier_b_range_preflight_verification.v1",
        "verification_mode": "offline_read_only",
        "new_rpc_requests": 0,
        "writes_or_checkpoints_created": 0,
        "inputs": {
            "manifest_sha256": manifest_sha,
            "source_windows_sha256": source_sha,
            "job_plan_literal_file_sha256": file_sha256(JOB_PLAN),
            "job_plan_semantic_sha256": plan_hash,
            "job_plan_independent_semantic_sha256": independent_plan_hash,
        },
        "target": {
            "window_id": WINDOW_ID,
            "epoch": sample_epoch,
            "slot_range": [int(item["start_slot"]), int(item["end_slot_exclusive"])],
            "requested_slots": int(item["requested_slots"]),
            "range_id": item["range_id"],
            "is_buffer": enriched["is_buffer"],
            "cluster_id": enriched["cluster_id"],
            "epoch_inclusion_probability": p_epoch,
            "cluster_inclusion_probability_given_epoch": p_cluster,
            "overall_sampling_probability": p_overall,
        },
        "checks": checks,
        "all_checks_pass": all(checks.values()),
        "resource_gate": "not assessed by this offline verifier; use the separate timestamped PowerShell resource snapshot",
    }
    print(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True))
    return 0 if result["all_checks_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
