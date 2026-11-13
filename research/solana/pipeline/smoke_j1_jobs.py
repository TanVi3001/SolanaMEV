#!/usr/bin/env python3
"""Offline synthetic smoke for J1 plans, checkpoints, retries, and atomic outputs."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

import j1_jobs


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def invoke(callable_obj, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return callable_obj(*args, **kwargs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch-root", type=Path, required=True, help="temporary scratch on the intended data filesystem (E locally)")
    parser.add_argument("--report", type=Path, help="optional small JSON smoke report to keep")
    args = parser.parse_args()
    scratch_root = args.scratch_root.expanduser().resolve()
    scratch_root.mkdir(parents=True, exist_ok=True)

    original_subprocess_run = subprocess.run
    started_at = dt.datetime.now(dt.timezone.utc)
    try:
        with tempfile.TemporaryDirectory(prefix="j1-smoke-", dir=scratch_root) as temporary:
            root = Path(temporary)
            data_root = root / "data"
            source_config = root / "source-config.json"
            source_plan = root / "source-windows.json"
            compiled_plan = root / "job-plan.json"
            write_json(source_config, {
                "schema_version": "smoke-source-config.v1",
                "epoch": 77,
                "start_slot": 77_000_000,
                "end_slot_exclusive": 77_025_000,
            })
            write_json(source_plan, {
                "schema_version": "j1.source-windows.v1",
                "plan_id": "offline-j1-smoke",
                "sampling": {"design": "synthetic-control-flow-only", "seed": 7},
                "windows": [{
                    "window_id": "synthetic-25k",
                    "cohort_id": "smoke",
                    "stratum": "synthetic",
                    "epoch": 77,
                    "start_slot": 77_000_000,
                    "end_slot_exclusive": 77_025_000,
                    "source_config": str(source_config),
                    "sampling_probability": 1.0,
                    "sampling_cluster_id": "synthetic-only",
                }],
            })

            create_result = j1_jobs.plan_ranges(source_plan, compiled_plan, 10_000, 128)
            repeat_result = j1_jobs.plan_ranges(source_plan, compiled_plan, 10_000, 128)
            plan = j1_jobs.read_json(compiled_plan)
            if create_result.get("status") != "created" or repeat_result.get("status") != "already_exists":
                raise AssertionError("plan creation is not idempotent")
            if plan["unit_count"] != 3 or [u["requested_slots"] for u in plan["units"]] != [10_000, 10_000, 5_000]:
                raise AssertionError("planner did not bound units at approximately 10,000 slots")

            overlap_plan = root / "overlap-windows.json"
            write_json(overlap_plan, {
                "schema_version": "j1.source-windows.v1",
                "windows": [
                    {"window_id": "overlap-a", "cohort_id": "a", "epoch": 77,
                     "start_slot": 77_000_000, "end_slot_exclusive": 77_001_000,
                     "source_config": str(source_config)},
                    {"window_id": "overlap-b", "cohort_id": "b", "epoch": 77,
                     "start_slot": 77_000_500, "end_slot_exclusive": 77_001_500,
                     "source_config": str(source_config)},
                ],
            })
            try:
                j1_jobs.plan_ranges(overlap_plan, root / "overlap-plan.json", 10_000, 128)
            except ValueError as error:
                overlap_rejected = "overlapping windows" in str(error)
            else:
                overlap_rejected = False
            if not overlap_rejected:
                raise AssertionError("overlapping windows were not rejected")

            observed_source_index_bounds: set[tuple[int, int]] = set()

            def synthetic_worker_run(command, **kwargs):
                config_path = Path(command[command.index("--config") + 1])
                runtime_config = json.loads(config_path.read_text(encoding="utf-8"))
                range_start = int(runtime_config["start_slot"])
                source_index_bounds = (
                    int(runtime_config["source_index_start_slot"]),
                    int(runtime_config["source_index_end_slot_exclusive"]),
                )
                if source_index_bounds != (77_000_000, 77_025_000):
                    raise AssertionError("runtime config did not preserve the source index bounds")
                observed_source_index_bounds.add(source_index_bounds)
                remaining = failures_remaining.get(range_start, 0)
                if remaining:
                    failures_remaining[range_start] = remaining - 1
                    return subprocess.CompletedProcess(command, 7, stdout="synthetic transient worker failure; no RPC was called")
                stage_dir = Path(command[command.index("--output-dir") + 1])
                stage_dir.mkdir(parents=True, exist_ok=False)
                pq.write_table(
                    pa.table({"synthetic_slot": [range_start, range_start + 1]}),
                    stage_dir / "slots.parquet",
                )
                parquet_path = stage_dir / "slots.parquet"
                requested_slots = int(runtime_config["expected_window_slots"])
                parquet_entry = {
                    "path": parquet_path.name,
                    "rows": pq.read_metadata(parquet_path).num_rows,
                    "sha256": j1_jobs.sha256_file(parquet_path),
                }
                write_json(stage_dir / "manifest.json", {
                    "status": "complete",
                    "epoch": 77,
                    "slot_range": {
                        "start_inclusive": range_start,
                        "end_inclusive": range_start + requested_slots - 1,
                        "slot_count": requested_slots,
                    },
                    "parquet": {"slots": parquet_entry},
                    "synthetic_only": True,
                })
                write_json(stage_dir / "qc.json", {
                    "status": "complete",
                    "epoch": 77,
                    "slot_start_inclusive": range_start,
                    "slot_end_inclusive": range_start + requested_slots - 1,
                    "slot_count_requested": requested_slots,
                    "slots_index_getBlocks_match": True,
                    "synthetic_only": True,
                })
                return subprocess.CompletedProcess(command, 0, stdout="synthetic worker success; no RPC was called")

            failures_remaining = {
                int(plan["units"][0]["ranges"][0]["start_slot"]): 1,
                int(plan["units"][1]["ranges"][0]["start_slot"]): 1,
            }
            subprocess.run = synthetic_worker_run
            task0_retry_rc = invoke(j1_jobs.run_unit, compiled_plan, 0, data_root, 3)
            task0_state_path, _ = j1_jobs.state_paths(data_root, plan["plan_sha256"], plan["units"][0]["unit_id"])
            task0_retry_state = j1_jobs.read_json(task0_state_path)
            if task0_retry_rc != 2 or task0_retry_state.get("status") != "retry":
                raise AssertionError("transient failure did not create a retry checkpoint")

            task1_failed_rc = invoke(j1_jobs.run_unit, compiled_plan, 1, data_root, 1)
            task1_state_path, _ = j1_jobs.state_paths(data_root, plan["plan_sha256"], plan["units"][1]["unit_id"])
            task1_failed_state = j1_jobs.read_json(task1_state_path)
            if task1_failed_rc != 2 or task1_failed_state.get("status") != "failed":
                raise AssertionError("max-attempt threshold did not mark a terminal failure")

            task2_rc = invoke(j1_jobs.run_unit, compiled_plan, 2, data_root, 3)
            if task2_rc != 0:
                task2_state_path, _ = j1_jobs.state_paths(data_root, plan["plan_sha256"], plan["units"][2]["unit_id"])
                raise AssertionError(
                    "an independent array unit did not complete after another failed: "
                    f"{j1_jobs.read_json(task2_state_path)}"
                )
            task0_resume_rc = invoke(j1_jobs.run_unit, compiled_plan, 0, data_root, 3)
            task1_resume_rc = invoke(j1_jobs.run_unit, compiled_plan, 1, data_root, 3)
            if task0_resume_rc != 0 or task1_resume_rc != 0:
                raise AssertionError("retry/resume did not complete")
            pending_after_done = j1_jobs.pending_ids(compiled_plan, data_root)
            if pending_after_done:
                raise AssertionError(f"completed units remain pending: {pending_after_done}")

            task0_done_path, _ = j1_jobs.state_paths(data_root, plan["plan_sha256"], plan["units"][0]["unit_id"])
            before_rerun = j1_jobs.read_json(task0_done_path)
            rerun_rc = invoke(j1_jobs.run_unit, compiled_plan, 0, data_root, 3)
            after_rerun = j1_jobs.read_json(task0_done_path)
            if rerun_rc != 0 or after_rerun.get("attempts") != before_rerun.get("attempts"):
                raise AssertionError("verified done unit was not skipped idempotently")

            final_ranges = list((data_root / "derived" / "j1_ranges" / f"plan={plan['plan_sha256']}").glob("stratum=*/epoch=*/range=*"))
            staging_dirs = list((data_root / "derived" / "j1_ranges" / ".staging" / f"plan={plan['plan_sha256']}").glob("*.tmp"))
            if len(final_ranges) != 3 or len(staging_dirs) < 2:
                raise AssertionError("atomic final range publication or failed-attempt staging preservation did not occur")
            if observed_source_index_bounds != {(77_000_000, 77_025_000)}:
                raise AssertionError("smoke did not verify preserved source index bounds")

            report = {
                "schema_version": "m2-05.synthetic-smoke.v1",
                "status": "passed",
                "synthetic_only": True,
                "external_rpc_calls": 0,
                "slurm_jobs_submitted": 0,
                "started_at_utc": started_at.isoformat(),
                "finished_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "runtime": {"python": platform.python_version(), "pyarrow": pa.__version__},
                "checks": {
                    "unit_size_10000": True,
                    "plan_rerun_idempotent": True,
                    "cross_cohort_overlap_rejected": True,
                    "transient_failure_checkpoint_retry": True,
                    "attempt_limit_checkpoint_failed": True,
                    "independent_unit_can_complete": True,
                    "retry_resumes_without_duplicate_final_range": True,
                    "real_range_publisher_atomic_rename_and_parquet_checks": True,
                    "failed_staging_dirs_preserved_for_inspection": True,
                    "completed_unit_rerun_skipped": True,
                    "pending_ids_empty_after_completion": True,
                    "source_index_bounds_preserved": True,
                },
                "attempt_counts": {
                    "unit0_after_retry": after_rerun["attempts"],
                    "unit1_after_failed_then_resume": task1_failed_state["attempts"] + 1,
                },
                "plan_sha256": plan["plan_sha256"],
                "synthetic_source_plan_sha256": hashlib.sha256(source_plan.read_bytes()).hexdigest(),
                "scratch_cleanup": "TemporaryDirectory removed its own synthetic files after checks",
                "interpretation": "Control-flow smoke only; no Solana data, RPC response, HPC resource, or research result was produced.",
            }
            if args.report:
                report_path = args.report.expanduser().resolve()
                write_json(report_path, report)
                print(json.dumps({"status": "passed", "report": str(report_path)}, indent=2))
            else:
                print(json.dumps(report, indent=2))
        return 0
    finally:
        subprocess.run = original_subprocess_run


if __name__ == "__main__":
    raise SystemExit(main())
