#!/usr/bin/env python3
"""Double-check the frozen M2-02 pilot plan, tests, and completed J1 outputs."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import j1_jobs
from tier_b_pilot import write_pilot_source_plan


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIN_FREE_BYTES = 5_000_000_000
EXPECTED_MANIFEST_SHA256 = "365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f"
PARQUET_NAMES = {"slots", "transactions", "instructions", "swaps", "errors"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return value


def report_reference(path: Path) -> dict[str, Any]:
    return {"path": path.relative_to(PROJECT_ROOT).as_posix(), "sha256": sha256_file(path), "bytes": path.stat().st_size}


def disk_guard(label: str, samples: list[dict[str, Any]]) -> None:
    free = shutil.disk_usage(PROJECT_ROOT).free
    item = {"before": label, "free_bytes": free, "minimum_free_bytes": MIN_FREE_BYTES, "pass": free >= MIN_FREE_BYTES}
    samples.append(item)
    if not item["pass"]:
        raise RuntimeError(f"E: free-space guard stopped before {label}: {free} bytes")


def plan_identity_checks(
    manifest_path: Path,
    source_windows_path: Path,
    pilot_windows_path: Path,
    job_plan_path: Path,
    disk_samples: list[dict[str, Any]],
) -> dict[str, Any]:
    manifest_sha = sha256_file(manifest_path)
    if manifest_sha != EXPECTED_MANIFEST_SHA256:
        raise ValueError(f"Frozen 40-epoch sampling manifest changed: {manifest_sha}")
    manifest = read_json(manifest_path)
    source_windows = read_json(source_windows_path)
    pilot = read_json(pilot_windows_path)
    job_plan = read_json(job_plan_path)
    design = manifest["sampling_design"]
    strata = design["strata"]
    selected_epochs = manifest["selected_epochs"]
    if (
        design["eligible_full_epoch_count"] != 349
        or len(selected_epochs) != 40
        or design["requested_epoch_count"] != 40
        or design["seed"] != 20261113
        or design["cluster_size_slots"] != 64
        or design["selected_clusters_per_epoch"] != 675
        or design["clusters_per_epoch"] != 6750
        or float(design["realized_cluster_sampling_fraction_within_selected_epochs"]) != 0.1
        or abs(float(design["realized_slot_sampling_fraction_across_eligible_epoch_frame"]) - 0.011461318051575931) > 1e-15
        or len(strata) != 4
        or any(item["sampled_epoch_count"] != 10 for item in strata)
    ):
        raise ValueError("Frozen M2-02 sampling frame, seed, strata, or probability changed")

    source_window_rows = source_windows.get("windows") or []
    pilot_rows = pilot.get("windows") or []
    sample_rows = [row for row in pilot_rows if row.get("is_buffer") is False]
    buffer_rows = [row for row in pilot_rows if row.get("is_buffer") is True]
    if (
        len(pilot_rows) != 12
        or len(sample_rows) != 4
        or len(buffer_rows) != 8
        or pilot["pilot_selection"]["sample_slots"] != 256
        or pilot["pilot_selection"]["buffer_slots"] != 512
        or pilot["pilot_selection"]["total_requested_slots"] != 768
    ):
        raise ValueError("Tier-B sample/buffer pilot counts changed")

    range_items = [item for unit in job_plan["units"] for item in unit["ranges"]]
    range_ids = [str(item["range_id"]) for item in range_items]
    if len(range_ids) != 12 or len(set(range_ids)) != 12 or len(job_plan["units"]) != 8:
        raise ValueError("J1 job plan must contain 12 unique ranges in 8 units")
    if sum(int(unit["requested_slots"]) for unit in job_plan["units"]) != 768:
        raise ValueError("J1 pilot plan does not cover exactly 768 slot positions")

    buffer_probabilities_null = all(
        row.get("sampling_probability") is None
        and row.get("epoch_inclusion_probability") is None
        and row.get("cluster_inclusion_probability") is None
        for row in buffer_rows
    )
    sample_probabilities_correct = all(
        abs(
            float(row["sampling_probability"])
            - float(row["epoch_inclusion_probability"]) * float(row["cluster_inclusion_probability"])
        ) <= 1e-12
        for row in sample_rows
    )
    if not buffer_probabilities_null or not sample_probabilities_correct:
        raise ValueError("Sample/buffer inclusion weights do not reconcile")

    # Repeat the deterministic pilot-plan builder without network access. Existing output is only
    # accepted when its exact canonical contents match the frozen inputs.
    plan_runs: list[dict[str, Any]] = []
    for index in (1, 2):
        disk_guard(f"plan rebuild Run {index}", disk_samples)
        result = write_pilot_source_plan(manifest_path, source_windows_path, pilot_windows_path)
        plan_runs.append({"run": index, **result})
    if any(item["status"] != "already_exists" or item["sha256"] != sha256_file(pilot_windows_path) for item in plan_runs):
        raise ValueError("Deterministic pilot plan was not idempotent")

    return {
        "frozen_sampling_manifest": {**report_reference(manifest_path), "expected_sha256": EXPECTED_MANIFEST_SHA256},
        "source_windows_plan": report_reference(source_windows_path),
        "pilot_windows_plan": report_reference(pilot_windows_path),
        "job_plan": report_reference(job_plan_path),
        "sampling_design": {
            "eligible_full_epoch_count": design["eligible_full_epoch_count"],
            "selected_epoch_count": len(selected_epochs),
            "seed": design["seed"],
            "strata": strata,
            "clusters_per_epoch": design["clusters_per_epoch"],
            "selected_clusters_per_epoch": design["selected_clusters_per_epoch"],
            "fraction_within_selected_40_epochs": design["realized_cluster_sampling_fraction_within_selected_epochs"],
            "fraction_across_full_349_epoch_frame": design["realized_slot_sampling_fraction_across_eligible_epoch_frame"],
            "sample_slots_in_selected_epochs": 1_728_000,
            "full_frame_slots": design["eligible_frame_slots"],
            "interpretation": "10% applies within the 40 selected epochs; this realizes 1.1461% across the full 349-epoch frame.",
        },
        "pilot_sample_buffer_check": {
            "window_count": len(pilot_rows),
            "sample_clusters": len(sample_rows),
            "sample_slots": int(pilot["pilot_selection"]["sample_slots"]),
            "buffer_clusters": len(buffer_rows),
            "buffer_slots_excluded_from_sample_denominator": int(pilot["pilot_selection"]["buffer_slots"]),
            "sample_probability_equals_epoch_probability_times_cluster_probability": sample_probabilities_correct,
            "buffer_probabilities_are_null": buffer_probabilities_null,
            "source_window_count_in_full_plan": len(source_window_rows),
            "j1_range_count": len(range_ids),
            "j1_unit_count": len(job_plan["units"]),
            "j1_requested_slots": sum(int(unit["requested_slots"]) for unit in job_plan["units"]),
        },
        "deterministic_plan_rebuild_runs": plan_runs,
    }


def run_unit_tests(disk_samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for index in (1, 2):
        disk_guard(f"unit tests Run {index}", disk_samples)
        started = time.monotonic()
        completed = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", str(PROJECT_ROOT / "pipeline"), "-p", "test_*.py", "-v"],
            cwd=PROJECT_ROOT,
            env={
                **os.environ,
                "PYTHONDONTWRITEBYTECODE": "1",
                "TMPDIR": str(PROJECT_ROOT / "data" / "tmp"),
                "TMP": str(PROJECT_ROOT / "data" / "tmp"),
                "TEMP": str(PROJECT_ROOT / "data" / "tmp"),
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        elapsed = round(time.monotonic() - started, 3)
        output = completed.stdout or ""
        ran_line = next((line.strip() for line in reversed(output.splitlines()) if line.strip().startswith("Ran ") and " tests" in line), None)
        count = int(ran_line.split()[1]) if ran_line else 0
        passed = completed.returncode == 0 and count > 0 and output.rstrip().endswith("OK")
        results.append({
            "run": index,
            "command": "python -m unittest discover -s /work/solana/pipeline -p 'test_*.py' -v",
            "return_code": completed.returncode,
            "tests_run": count,
            "tests_passed": count if passed else None,
            "tests_failed": 0 if passed else None,
            "elapsed_seconds": elapsed,
            "status": "PASS" if passed else "FAIL",
            "output_tail": "\n".join(output.splitlines()[-5:]),
        })
        if not passed:
            raise RuntimeError(f"unit test run {index} failed:\n{output[-4000:]}")
    return results


def run_synthetic_smokes(evidence_dir: Path, data_root: Path, disk_samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    script = PROJECT_ROOT / "pipeline" / "smoke_j1_jobs.py"
    for index in (1, 2):
        disk_guard(f"J1 synthetic checkpoint/resume smoke Run {index}", disk_samples)
        report_path = evidence_dir / f"m2-02-sequential-smoke-r{index}-20261114.json"
        completed = subprocess.run(
            [sys.executable, str(script), "--scratch-root", str(data_root / "tmp"), "--report", str(report_path)],
            cwd=PROJECT_ROOT,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(data_root / "tmp"), "TMP": str(data_root / "tmp"), "TEMP": str(data_root / "tmp")},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        if completed.returncode != 0 or not report_path.is_file():
            raise RuntimeError(f"synthetic J1 smoke run {index} failed:\n{(completed.stdout or '')[-4000:]}")
        report = read_json(report_path)
        checks = report.get("checks") or {}
        if report.get("status") != "passed" or len(checks) != 12 or not all(value is True for value in checks.values()):
            raise ValueError(f"synthetic J1 smoke run {index} did not pass all 12 checks")
        results.append({
            "run": index,
            "status": report["status"],
            "checks_passed": sum(value is True for value in checks.values()),
            "checks_total": len(checks),
            "rpc_calls": report["external_rpc_calls"],
            "slurm_jobs": report["slurm_jobs_submitted"],
            "synthetic_only": report["synthetic_only"],
            "report": report_reference(report_path),
        })
    return results


def range_manifest_fingerprints(job_plan: dict[str, Any], data_root: Path) -> dict[str, str]:
    plan_hash = j1_jobs.validate_plan(job_plan)
    output: dict[str, str] = {}
    for unit in job_plan["units"]:
        for item in unit["ranges"]:
            path = j1_jobs.range_output_dir(data_root, plan_hash, item) / "j1_range_manifest.json"
            if not path.is_file():
                raise FileNotFoundError(f"completed J1 range manifest missing: {path}")
            output[item["range_id"]] = sha256_file(path)
    return output


def run_completed_j1_units(job_plan_path: Path, data_root: Path, disk_samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    job_plan = read_json(job_plan_path)
    plan_hash = j1_jobs.validate_plan(job_plan)
    # Do not resume collection if a unit is not already checkpointed as complete.
    for unit in job_plan["units"]:
        state_path, _ = j1_jobs.state_paths(data_root, plan_hash, unit["unit_id"])
        state = j1_jobs.read_json(state_path) if state_path.is_file() else {}
        if state.get("status") != "done":
            raise RuntimeError(f"collection checkpoint is not done; stopping without fetching: {unit['unit_id']}={state.get('status')}")
        for item in unit["ranges"]:
            if not j1_jobs.range_output_dir(data_root, plan_hash, item).is_dir():
                raise RuntimeError(f"completed range output is missing; stopping without fetching: {item['range_id']}")

    fingerprints_before = range_manifest_fingerprints(job_plan, data_root)
    if len(fingerprints_before) != 12:
        raise ValueError(f"expected 12 completed range manifests, found {len(fingerprints_before)}")

    runs: list[dict[str, Any]] = []
    for run_index in (1, 2):
        disk_guard(f"completed J1 unit idempotency Run {run_index}", disk_samples)
        unit_results: list[dict[str, Any]] = []
        for unit in job_plan["units"]:
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                return_code = j1_jobs.run_unit(job_plan_path, int(unit["index"]), data_root, max_attempts=3)
            payload = json.loads(output.getvalue())
            if return_code != 0 or payload.get("status") != "already_complete":
                raise ValueError(f"unit {unit['unit_id']} was not skipped as an already-complete unit: {payload}")
            expected_ranges = len(unit["ranges"])
            if int(payload.get("verified_ranges", -1)) != expected_ranges:
                raise ValueError(f"unit {unit['unit_id']} verified an unexpected number of ranges")
            unit_results.append({
                "task_id": int(unit["index"]),
                "unit_id": unit["unit_id"],
                "status": payload["status"],
                "verified_ranges": int(payload["verified_ranges"]),
            })
        fingerprints_after = range_manifest_fingerprints(job_plan, data_root)
        if fingerprints_after != fingerprints_before:
            raise ValueError(f"completed J1 range manifests changed during idempotency Run {run_index}")
        runs.append({
            "run": run_index,
            "command": "j1_jobs.run_unit(plan, task_id, data_root, max_attempts=3) for every frozen unit",
            "unit_count": len(unit_results),
            "already_complete_units": sum(item["status"] == "already_complete" for item in unit_results),
            "verified_range_count": sum(item["verified_ranges"] for item in unit_results),
            "range_manifest_fingerprints_unchanged": True,
            "units": unit_results,
            "fingerprint_set_sha256": hashlib.sha256(
                json.dumps(fingerprints_after, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest(),
        })
    return runs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json")
    parser.add_argument("--source-windows", type=Path, default=PROJECT_ROOT / "data/raw/m2-02/tier-b-source-windows.json")
    parser.add_argument("--pilot-windows", type=Path, default=PROJECT_ROOT / "data/raw/m2-02/tier-b-pilot-source-windows-20261114.json")
    parser.add_argument("--job-plan", type=Path, default=PROJECT_ROOT / "data/raw/m2-02/tier-b-pilot-job-plan-20261114.json")
    parser.add_argument("--data-root", type=Path, default=PROJECT_ROOT / "data")
    parser.add_argument("--audit-revalidation", type=Path, default=PROJECT_ROOT / "pipeline/evidence/m2-02/tier-b-pilot-audit-revalidation-20261114.json")
    parser.add_argument("--rpc-crosscheck", type=Path, default=PROJECT_ROOT / "pipeline/evidence/m2-02/tier-b-pilot-rpc-crosscheck-20261114.json")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "pipeline/evidence/m2-02/m2-02-sequential-recheck-20261114.json")
    args = parser.parse_args()

    manifest_path = args.manifest.resolve()
    source_windows_path = args.source_windows.resolve()
    pilot_windows_path = args.pilot_windows.resolve()
    job_plan_path = args.job_plan.resolve()
    data_root = args.data_root.resolve()
    audit_path = args.audit_revalidation.resolve()
    rpc_path = args.rpc_crosscheck.resolve()
    output_path = args.output.resolve()
    evidence_dir = output_path.parent
    disk_samples: list[dict[str, Any]] = []

    plan = plan_identity_checks(manifest_path, source_windows_path, pilot_windows_path, job_plan_path, disk_samples)

    disk_guard("saved audit and RPC evidence check", disk_samples)
    audit = read_json(audit_path)
    rpc = read_json(rpc_path)
    audit_sha = sha256_file(audit_path)
    rpc_sha = sha256_file(rpc_path)
    if audit.get("status") != "PASS" or audit.get("m2_02_status") != "Chờ kiểm chứng":
        raise ValueError("saved M2-02 pilot revalidation is not PASS or changed the full-task status")
    if (
        audit["pilot_coverage"]["planned_slots"] != 768
        or audit["pilot_coverage"]["processed_slots"] != 768
        or audit["pilot_coverage"]["duplicate_signatures_across_ranges"] != 0
        or audit["pilot_coverage"]["errors"] != 0
    ):
        raise ValueError("saved M2-02 revalidation has a coverage, duplicate, or error discrepancy")
    if rpc.get("status") != "complete" or rpc.get("verified_block_count") != 4 or rpc.get("mismatch_count") != 0 or rpc.get("not_verified_count") != 0:
        raise ValueError("saved independent public-RPC cross-check is not a 4/4 pass")

    unit_test_runs = run_unit_tests(disk_samples)
    smoke_runs = run_synthetic_smokes(evidence_dir, data_root, disk_samples)
    j1_runs = run_completed_j1_units(job_plan_path, data_root, disk_samples)

    final_free = shutil.disk_usage(PROJECT_ROOT).free
    report = {
        "schema_version": "solanamev.m2_02.sequential_double_validation.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "project": "TanVi3001/SolanaMEV",
        "commands": [
            "python -m unittest discover -s /work/solana/pipeline -p 'test_*.py' -v (twice)",
            "python /work/solana/pipeline/smoke_j1_jobs.py --scratch-root /work/solana/data/tmp --report /work/solana/pipeline/evidence/m2-02/m2-02-sequential-smoke-r1-20261114.json (repeat as r2)",
            "j1_jobs.run_unit(plan, task_id, data_root, max_attempts=3) for all eight frozen J1 units (twice; existing checkpoints must already be done)",
            "tier_b_pilot.write_pilot_source_plan(...) twice against the unchanged seed and source plan",
        ],
        "frozen_design_and_preprocessing": plan,
        "unit_test_runs": unit_test_runs,
        "synthetic_checkpoint_resume_smoke_runs": smoke_runs,
        "completed_real_j1_output_idempotency_runs": j1_runs,
        "existing_real_pilot_audit_revalidation": {
            "report": report_reference(audit_path),
            "status": audit["status"],
            "pilot_status": audit["m2_02_status"],
            "coverage": audit["pilot_coverage"],
        },
        "independent_raw_chain_crosscheck": {
            "report": report_reference(rpc_path),
            "status": rpc["status"],
            "endpoint_host": rpc.get("endpoint_host"),
            "verified_blocks": rpc["verified_block_count"],
            "mismatch_count": rpc["mismatch_count"],
            "not_verified_count": rpc["not_verified_count"],
            "is_dune_comparison": False,
        },
        "resource_guard": {
            "filesystem": "E: through WSL /mnt/e",
            "minimum_free_bytes_before_each_run": MIN_FREE_BYTES,
            "checks_before_runs": disk_samples,
            "free_bytes_after": final_free,
            "full_epoch_car_downloaded": False,
            "new_rpc_calls": 0,
            "slurm_jobs_submitted": 0,
            "hpc_used": False,
        },
        "acceptance": {
            "frozen_seed_manifest_unchanged": True,
            "sampling_weights_and_buffer_denominator_valid": True,
            "existing_bounded_pilot_parquet_and_coverage_valid": True,
            "repeated_j1_unit_checkpoint_and_output_verification_pass": all(run["already_complete_units"] == 8 and run["verified_range_count"] == 12 and run["range_manifest_fingerprints_unchanged"] for run in j1_runs),
            "synthetic_resume_idempotency_smoke_pass": all(run["checks_passed"] == 12 and run["rpc_calls"] == 0 and run["slurm_jobs"] == 0 for run in smoke_runs),
            "independent_public_rpc_pilot_sample_pass": rpc["status"] == "complete",
            "full_40_epoch_tier_b_dataset_complete": False,
            "overall_m2_02_status": "BLOCKED",
            "notion_status": "Chờ kiểm chứng",
            "blockers": [
                "Only the bounded 12-range / 768-slot engineering pilot exists; Parquet for the frozen 40 selected epochs is absent.",
                "S-01 has not approved final sampling/treatment windows.",
                "S-05 UIT access, quota, Slurm and GPU/MIG remain unverified; no HPC job was submitted.",
                "DEX/leader coverage, cluster design effects, and rare-event sensitivity remain unmeasured on a full Tier-B sample.",
            ],
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary.write_bytes(encoded)
    os.replace(temporary, output_path)
    digest = hashlib.sha256(encoded).hexdigest()
    output_path.with_suffix(output_path.suffix + ".sha256").write_text(f"{digest}  {output_path.name}\n", encoding="ascii")
    print(json.dumps({
        "report": output_path.relative_to(PROJECT_ROOT).as_posix(),
        "sha256": digest,
        "unit_tests": [run["tests_passed"] for run in unit_test_runs],
        "smoke_runs": [run["checks_passed"] for run in smoke_runs],
        "j1_idempotency_runs": [run["verified_range_count"] for run in j1_runs],
        "public_rpc": report["independent_raw_chain_crosscheck"],
        "m2_02_status": report["acceptance"]["overall_m2_02_status"],
        "free_bytes_after": final_free,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
