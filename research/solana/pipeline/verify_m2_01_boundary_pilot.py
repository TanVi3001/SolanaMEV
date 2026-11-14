#!/usr/bin/env python3
"""Double-check two bounded M2-01 window runs without treating them as Tier-A completion."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from verify_m2_01_pilot_reruns import PARQUET_NAMES, audit_run, table_comparison


REPO_ROOT = Path(__file__).resolve().parents[3]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object at {path}")
    return value


def verify(run1_dir: Path, run2_dir: Path, rpc_path: Path) -> dict[str, Any]:
    print("audit: run1", file=sys.stderr, flush=True)
    run1, run2 = audit_run(run1_dir), audit_run(run2_dir)
    print("audit: run2 complete", file=sys.stderr, flush=True)
    manifest1, manifest2 = read_json(run1_dir / "manifest.json"), read_json(run2_dir / "manifest.json")
    qc1, qc2 = run1["qc"], run2["qc"]
    rpc_report = read_json(rpc_path)
    rpc_sha = sha256_file(rpc_path)
    comparison: dict[str, Any] = {}
    for name in PARQUET_NAMES:
        print(f"compare: {name}", file=sys.stderr, flush=True)
        left, right = run1["parquet"][name], run2["parquet"][name]
        semantic = table_comparison(run1_dir, run2_dir, name)
        comparison[name] = {
            "rows_run1": left["rows"],
            "rows_run2": right["rows"],
            "run1_sha256": left["sha256"],
            "run2_sha256": right["sha256"],
            "byte_identical": left["sha256"] == right["sha256"],
            **semantic,
        }
        print(f"compare: {name} complete", file=sys.stderr, flush=True)
    same_range = manifest1["epoch"] == manifest2["epoch"] and manifest1["slot_range"] == manifest2["slot_range"]
    same_source = manifest1["source"]["car_cid"] == manifest2["source"]["car_cid"]
    same_config = manifest1["toolchain"]["pipeline_config_sha256"] == manifest2["toolchain"]["pipeline_config_sha256"]
    signatures_unique = qc1["signature_unique"] and qc2["signature_unique"]
    comparison_equal = all(item["common_columns_data_equal"] for item in comparison.values())
    rpc_pass = (
        rpc_report.get("status") == "complete"
        and rpc_report.get("summary", {}).get("verified_blocks") == rpc_report.get("scope", {}).get("sample_count")
        and rpc_report.get("scope", {}).get("epoch") == manifest1["epoch"]
    )
    acceptance = {
        "both_runs_complete": run1["status"] == run2["status"] == "complete",
        "same_epoch_and_slot_range": same_range,
        "same_car_source_and_config": same_source and same_config,
        "all_manifest_qc_checkpoint_and_parquet_checksums_reconciled": all(
            run["manifest_quality_control_matches_saved_qc"]
            and run["checkpoint"]["matches_manifest"]
            and all(row["manifest_sha256_matches"] and row["manifest_rows_match"] for row in run["parquet"].values())
            for run in (run1, run2)
        ),
        "signatures_unique_in_both_runs": signatures_unique,
        "all_five_parquets_semantically_equal": comparison_equal,
        "independent_public_rpc_spotcheck_pass": rpc_pass,
        "bounded_window_pilot_pass": False,
        "full_tier_a_acceptance": "BLOCKED",
    }
    acceptance["bounded_window_pilot_pass"] = all(
        acceptance[key]
        for key in (
            "both_runs_complete",
            "same_epoch_and_slot_range",
            "same_car_source_and_config",
            "all_manifest_qc_checkpoint_and_parquet_checksums_reconciled",
            "signatures_unique_in_both_runs",
            "all_five_parquets_semantically_equal",
            "independent_public_rpc_spotcheck_pass",
        )
    )
    return {
        "schema_version": "solanamev.m2_01.boundary_pilot_verification.v1",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "scope": {
            "purpose": "Double-validation of one 128-slot exploratory range; does not complete the approved Tier-A collection.",
            "epoch": manifest1["epoch"],
            "slot_range_inclusive": [manifest1["slot_range"]["start_inclusive"], manifest1["slot_range"]["end_inclusive"]],
            "range_approval": "S-01 window proposal remains unapproved; no causal treatment claim is made.",
        },
        "runs": {"run1": run1, "run2": run2},
        "parquet_comparison": comparison,
        "independent_public_rpc_check": {
            "path": rpc_path.relative_to(REPO_ROOT).as_posix(),
            "sha256": rpc_sha,
            "status": rpc_report.get("status"),
            "endpoint_host": rpc_report.get("source", {}).get("endpoint_host"),
            "provider_independence": "Different client/read path from Old Faithful; same public Solana network, not a second RPC provider.",
            "sample_count": rpc_report.get("scope", {}).get("sample_count"),
            "seed": rpc_report.get("scope", {}).get("seed"),
            "verified_blocks": rpc_report.get("summary", {}).get("verified_blocks"),
            "mismatched_blocks": rpc_report.get("summary", {}).get("mismatched_blocks"),
            "not_verified_blocks": rpc_report.get("summary", {}).get("not_verified_blocks"),
            "slots": [item.get("slot") for item in rpc_report.get("checks", [])],
        },
        "storage": {
            "filesystem": str(REPO_ROOT.drive or "E:"),
            "free_bytes_at_verification": shutil.disk_usage(REPO_ROOT).free,
            "full_car_downloaded": False,
        },
        "acceptance": acceptance,
        "remaining_dod": [
            "S-01 still needs final evidence-backed approval of treatment start and data windows.",
            "M2-01 requires the full approved Tier-A scope and completeness report; this single 128-slot run is only a pilot.",
            "S-05 HPC access, quota and scheduler/GPU checks remain unverified; no HPC job was run.",
            "Explorer cross-check and full independent-provider validation remain pending.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run1", type=Path, required=True)
    parser.add_argument("--run2", type=Path, required=True)
    parser.add_argument("--rpc-spotcheck", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run1 = args.run1 if args.run1.is_absolute() else REPO_ROOT / args.run1
    run2 = args.run2 if args.run2.is_absolute() else REPO_ROOT / args.run2
    rpc = args.rpc_spotcheck if args.rpc_spotcheck.is_absolute() else REPO_ROOT / args.rpc_spotcheck
    output = args.output if args.output.is_absolute() else REPO_ROOT / args.output
    if not run1.is_dir() or not run2.is_dir() or not rpc.is_file():
        parser.error("Both run directories and the RPC spot-check report must exist")
    report = verify(run1, run2, rpc)
    encoded = (json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_bytes(encoded)
    os.replace(temporary, output)
    digest = hashlib.sha256(encoded).hexdigest()
    output.with_suffix(output.suffix + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(json.dumps({"report": output.relative_to(REPO_ROOT).as_posix(), "sha256": digest, "acceptance": report["acceptance"]}, indent=2))
    return 0 if report["acceptance"]["bounded_window_pilot_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
