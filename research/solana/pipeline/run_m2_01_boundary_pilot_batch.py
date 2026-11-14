#!/usr/bin/env python3
"""Run a bounded M2-01 slot-time pilot batch against saved source configs."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from prepare_m2_01_boundary_pilots import sha256_file


SOLANA_ROOT = Path(__file__).resolve().parents[1]
PIPELINE_ROOT = SOLANA_ROOT / "pipeline"
DEFAULT_EVIDENCE_DIR = PIPELINE_ROOT / "evidence" / "m2-01"
MIN_FREE_BYTES = 5 * 1024**3


def read_existing_runs(parent: Path) -> set[str]:
    return {path.name for path in parent.glob("run=*") if path.is_dir()}


def run_window(window: dict[str, Any], *, data_root: Path, cli_path: Path,
               minimum_free_bytes: int) -> dict[str, Any]:
    free_before = shutil.disk_usage(data_root).free
    if free_before < minimum_free_bytes:
        raise OSError(f"E-backed data root below safety floor before {window['window_id']}: {free_before}")
    config_path = SOLANA_ROOT / window["config_path"]
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if sha256_file(config_path) != window["config_sha256"]:
        raise ValueError(f"config digest changed after preflight: {window['window_id']}")
    if config.get("research_window", {}).get("status") != "engineering_pilot_proposal_not_approved_causal_window":
        raise ValueError(f"window is not tagged as exploratory: {window['window_id']}")

    range_root = data_root / "derived" / f"epoch={window['epoch']}" / (
        f"slot_range={window['start_slot_inclusive']}-{window['end_slot_exclusive'] - 1}"
    )
    prior_runs = read_existing_runs(range_root)
    command = [
        sys.executable,
        str(PIPELINE_ROOT / "run_pilot.py"),
        "--config", str(config_path),
        "--data-root", str(data_root),
        "--tool-path", str(cli_path),
    ]
    started = time.monotonic()
    completed = subprocess.run(command, text=True, capture_output=True, check=False)
    duration = time.monotonic() - started
    new_runs = sorted(read_existing_runs(range_root) - prior_runs)
    if len(new_runs) != 1:
        return {
            **window,
            "status": "FAILED",
            "exit_code": completed.returncode,
            "duration_seconds": round(duration, 3),
            "free_bytes_before": free_before,
            "free_bytes_after": shutil.disk_usage(data_root).free,
            "error": f"expected one new output directory, found {len(new_runs)}",
            "stdout_tail": "\n".join(completed.stdout.splitlines()[-12:]),
            "stderr_tail": "\n".join(completed.stderr.splitlines()[-12:]),
        }
    output_dir = range_root / new_runs[0]
    manifest_path = output_dir / "manifest.json"
    qc_path = output_dir / "qc.json"
    result: dict[str, Any] = {
        **window,
        "status": "FAILED" if completed.returncode != 0 or not manifest_path.is_file() else "UNKNOWN",
        "exit_code": completed.returncode,
        "duration_seconds": round(duration, 3),
        "output_path": output_dir.resolve().relative_to(data_root).as_posix(),
        "output_manifest_sha256": sha256_file(manifest_path) if manifest_path.is_file() else None,
        "qc_sha256": sha256_file(qc_path) if qc_path.is_file() else None,
        "run_log_path": (output_dir / "run.log").resolve().relative_to(data_root).as_posix(),
        "free_bytes_before": free_before,
        "free_bytes_after": shutil.disk_usage(data_root).free,
    }
    if manifest_path.is_file() and qc_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        qc = json.loads(qc_path.read_text(encoding="utf-8"))
        result.update({
            "run_id": manifest.get("run_id"),
            "pipeline_status": manifest.get("status"),
            "processed_slots": qc.get("slot_count_processed"),
            "present_blocks": qc.get("present_block_count"),
            "skipped_slots": qc.get("skipped_slot_count"),
            "fetch_errors": qc.get("fetch_error_count"),
            "transactions": qc.get("transaction_count"),
            "instructions": qc.get("instruction_count"),
            "registered_candidates": qc.get("registered_pool_or_curve_instruction_count"),
            "duplicate_signatures": qc.get("duplicate_signature_count"),
            "source_index_getBlocks_match": qc.get("slots_index_getBlocks_match"),
            "checkpoint_sha256": manifest.get("checkpoint", {}).get("sha256"),
            "source_index_sha256": manifest.get("source", {}).get("slots_index_sha256"),
            "parquet": manifest.get("parquet", {}),
            "qc_status": qc.get("status"),
        })
        result["status"] = "PASS" if (
            completed.returncode == 0
            and manifest.get("status") == "complete"
            and qc.get("slot_count_processed") == int(window["slot_count"])
            and qc.get("fetch_error_count") == 0
            and qc.get("duplicate_signature_count") == 0
            and qc.get("slots_index_getBlocks_match") is True
        ) else "FAIL"
    if result["free_bytes_after"] < minimum_free_bytes:
        result["status"] = "FAIL"
        result["error"] = "E-backed data root fell below the configured safety floor"
    if result["status"] in {"FAILED", "FAIL"}:
        result["stdout_tail"] = "\n".join(completed.stdout.splitlines()[-12:])
        result["stderr_tail"] = "\n".join(completed.stderr.splitlines()[-12:])
    return result


def run_batch(preflight_path: Path, data_root: Path, cli_path: Path,
              evidence_dir: Path, run_label: str, min_free_gib: float) -> dict[str, Any]:
    if run_label not in {"r1", "r2"}:
        raise ValueError("run label must be r1 or r2")
    report_path = evidence_dir / f"boundary-pilot-run-{run_label}-20261114.json"
    if report_path.exists():
        raise FileExistsError(f"refusing to overwrite prior run evidence: {report_path}")
    data_root = data_root.resolve()
    evidence_dir.mkdir(parents=True, exist_ok=True)
    min_free = int(min_free_gib * 1024**3)
    free_before = shutil.disk_usage(data_root).free
    if free_before < min_free:
        raise OSError(f"E-backed data root below safety floor: {free_before}")
    preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
    if preflight.get("status") != "SOURCE_PREFLIGHT_PASS_PILOTS_ONLY":
        raise ValueError("source preflight did not pass")
    if preflight.get("run_label") != run_label:
        raise ValueError("preflight run label must match pipeline run label")

    runs = []
    for window in preflight["windows"]:
        print(f"START {run_label} {window['window_id']} E_free={shutil.disk_usage(data_root).free}", flush=True)
        result = run_window(window, data_root=data_root, cli_path=cli_path, minimum_free_bytes=min_free)
        print(f"DONE {run_label} {window['window_id']} status={result['status']} duration_s={result['duration_seconds']}", flush=True)
        runs.append(result)
    passed = sum(row["status"] == "PASS" for row in runs)
    report = {
        "schema_version": "solanamev.m2_01.boundary_pilot_run.v1",
        "run_label": run_label,
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": "PASS_PILOTS_ONLY" if passed == len(runs) else "PARTIAL_OR_FAILED_PILOTS",
        "source_preflight": {
            "path": preflight_path.name,
            "sha256": sha256_file(preflight_path),
            "window_count": len(preflight["windows"]),
        },
        "command_template": "python /work/solana/pipeline/run_m2_01_boundary_pilot_batch.py --source-preflight /work/solana/pipeline/evidence/m2-01/boundary-pilot-source-preflight-<r1|r2>-20261114.json --data-root /work/solana/data --faithful-cli /work/solana/pipeline/build/faithful-cli --run-label <r1|r2>",
        "safety": {
            "full_car_bodies_downloaded": False,
            "full_snapshots_downloaded": False,
            "hpc_or_slurm_jobs": 0,
            "minimum_free_space_guard_bytes": min_free,
            "data_root_free_bytes_before": free_before,
            "data_root_free_bytes_after": shutil.disk_usage(data_root).free,
        },
        "window_count": len(runs),
        "passed_window_count": passed,
        "windows": runs,
    }
    encoded = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    report_path.write_bytes(encoded)
    digest = hashlib.sha256(encoded).hexdigest()
    report_path.with_suffix(report_path.suffix + ".sha256").write_text(
        f"{digest}  {report_path.name}\n", encoding="utf-8"
    )
    report["report_path"] = report_path.relative_to(SOLANA_ROOT).as_posix()
    report["report_sha256"] = digest
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-preflight", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--faithful-cli", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    parser.add_argument("--run-label", choices=("r1", "r2"), required=True)
    parser.add_argument("--min-free-gib", type=float, default=5.0)
    args = parser.parse_args()
    try:
        report = run_batch(
            args.source_preflight.expanduser().resolve(), args.data_root.expanduser().resolve(),
            args.faithful_cli.expanduser().resolve(), args.evidence_dir.expanduser().resolve(),
            args.run_label, args.min_free_gib,
        )
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}")
        return 1
    print(json.dumps({
        "status": report["status"],
        "run_label": report["run_label"],
        "windows": report["window_count"],
        "passed_windows": report["passed_window_count"],
        "free_bytes_after": report["safety"]["data_root_free_bytes_after"],
        "report_path": report["report_path"],
        "report_sha256": report["report_sha256"],
    }, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if report["status"] == "PASS_PILOTS_ONLY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
