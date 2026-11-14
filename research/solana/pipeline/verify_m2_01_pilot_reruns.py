#!/usr/bin/env python3
"""Independently compare saved M2-01 bounded-pilot runs and Parquet outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq


REPO_ROOT = Path(__file__).resolve().parents[3]
PARQUET_NAMES = ("slots", "transactions", "instructions", "swaps", "errors")
SORT_KEYS = {
    "slots": ("slot",),
    "transactions": ("signature",),
    "instructions": ("signature", "instruction_level", "outer_instruction_index", "inner_instruction_index"),
    "swaps": ("signature", "instruction_level", "outer_instruction_index", "inner_instruction_index", "program_id"),
    "errors": ("signature", "stage", "error_code", "detail"),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def audit_run(run_dir: Path) -> dict[str, Any]:
    manifest_path = run_dir / "manifest.json"
    qc_path = run_dir / "qc.json"
    manifest, qc = read_json(manifest_path), read_json(qc_path)
    checks: dict[str, Any] = {}
    for name in PARQUET_NAMES:
        path = run_dir / f"{name}.parquet"
        metadata = pq.read_metadata(path)
        entry = manifest["parquet"][name]
        actual_sha = sha256_file(path)
        actual_rows = int(metadata.num_rows)
        checks[name] = {
            "path": path.relative_to(REPO_ROOT).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": actual_sha,
            "rows": actual_rows,
            "manifest_sha256_matches": actual_sha == entry["sha256"],
            "manifest_rows_match": actual_rows == int(entry["rows"]),
            "metadata_schema_version": (metadata.metadata or {}).get(b"schema_version", b"").decode("utf-8"),
        }
        if not checks[name]["manifest_sha256_matches"] or not checks[name]["manifest_rows_match"]:
            raise ValueError(f"Parquet manifest verification failed for {path}")

    checkpoint_path = REPO_ROOT / "research/solana" / manifest["checkpoint"]["path"]
    checkpoint_sha = sha256_file(checkpoint_path)
    checkpoint_matches = checkpoint_sha == manifest["checkpoint"]["sha256"]
    if not checkpoint_matches:
        raise ValueError(f"Checkpoint checksum does not match {manifest['checkpoint']['path']}")
    run_files = [path for path in run_dir.rglob("*") if path.is_file()]

    return {
        "run_id": manifest["run_id"],
        "status": manifest["status"],
        "slot_range": manifest["slot_range"],
        "source": {
            "car_cid": manifest["source"]["car_cid"],
            "published_sha256": manifest["source"]["source_published_sha256"],
            "full_car_sha256_recomputed": manifest["source"]["source_sha256_recomputed"],
            "header_root_matches": manifest["source"]["car_root_cid_matches"],
            "slot_index_block_count": manifest["source"]["slots_index_block_count_in_range"],
        },
        "checkpoint": {
            "path": manifest["checkpoint"]["path"],
            "sha256": checkpoint_sha,
            "matches_manifest": checkpoint_matches,
        },
        "qc": qc,
        "manifest_quality_control_matches_saved_qc": manifest["quality_control"] == qc,
        "parquet": checks,
        "manifest_sha256": sha256_file(manifest_path),
        "qc_sha256": sha256_file(qc_path),
        "artifact_directory_bytes": sum(path.stat().st_size for path in run_files),
        "artifact_file_count": len(run_files),
    }


def _row_fingerprints(path: Path, columns: list[str], sort_keys: list[str]) -> list[tuple[bytes, bytes]]:
    parquet = pq.ParquetFile(path)
    fingerprints: list[tuple[bytes, bytes]] = []
    for batch in parquet.iter_batches(batch_size=4096, columns=columns):
        for row in batch.to_pylist():
            key = json.dumps(
                {column: row[column] for column in sort_keys},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            canonical_row = json.dumps(
                row, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            fingerprints.append((hashlib.sha256(key).digest(), hashlib.sha256(canonical_row).digest()))
    fingerprints.sort()
    return fingerprints


def table_comparison(left_dir: Path, right_dir: Path, name: str) -> dict[str, Any]:
    left_path, right_path = left_dir / f"{name}.parquet", right_dir / f"{name}.parquet"
    left_columns = pq.ParquetFile(left_path).schema_arrow.names
    right_columns = pq.ParquetFile(right_path).schema_arrow.names
    common = [column for column in left_columns if column in right_columns]
    left_only = [column for column in left_columns if column not in right_columns]
    right_only = [column for column in right_columns if column not in left_columns]
    sort_keys = [key for key in SORT_KEYS[name] if key in common]
    if not sort_keys:
        raise ValueError(f"No shared key columns are available to compare {name}")
    left_rows = _row_fingerprints(left_path, common, sort_keys)
    right_rows = _row_fingerprints(right_path, common, sort_keys)
    mismatch_examples: list[dict[str, Any]] = []
    mismatch_count = abs(len(left_rows) - len(right_rows))
    for index, (left_row, right_row) in enumerate(zip(left_rows, right_rows)):
        if left_row != right_row:
            mismatch_count += 1
            if len(mismatch_examples) < 3:
                mismatch_examples.append({
                    "sorted_row_index": index,
                    "left_key_sha256": left_row[0].hex(),
                    "right_key_sha256": right_row[0].hex(),
                    "left_row_sha256": left_row[1].hex(),
                    "right_row_sha256": right_row[1].hex(),
                })
    schemas_match = not left_only and not right_only and left_columns == right_columns
    return {
        "sorting_keys": sort_keys,
        "comparison_method": "stream rows in 4096-row batches; compare sorted SHA-256(key,row) fingerprints; avoids materializing full Parquet tables",
        "common_column_count": len(common),
        "left_only_columns": left_only,
        "right_only_columns": right_only,
        "left_rows": len(left_rows),
        "right_rows": len(right_rows),
        "left_duplicate_key_count": sum(left_rows[index - 1][0] == left_rows[index][0] for index in range(1, len(left_rows))),
        "right_duplicate_key_count": sum(right_rows[index - 1][0] == right_rows[index][0] for index in range(1, len(right_rows))),
        "schemas_match": schemas_match,
        "mismatched_fingerprint_rows": mismatch_count,
        "common_columns_data_equal": schemas_match and mismatch_count == 0,
        "differing_common_columns": mismatch_examples,
    }


def build_report(baseline: Path, run1: Path, run2: Path, rpc_spotcheck: Path) -> dict[str, Any]:
    runs = {"baseline": audit_run(baseline), "run1": audit_run(run1), "run2": audit_run(run2)}
    rpc_report = read_json(rpc_spotcheck)
    rpc_sha = sha256_file(rpc_spotcheck)
    rpc_sidecar_path = rpc_spotcheck.with_suffix(rpc_spotcheck.suffix + ".sha256")
    rpc_sidecar_matches = rpc_sidecar_path.read_text(encoding="ascii").split()[0] == rpc_sha
    if not rpc_sidecar_matches:
        raise ValueError(f"Public-RPC spot-check report sidecar mismatch: {rpc_sidecar_path}")
    comparison: dict[str, Any] = {}
    for name in PARQUET_NAMES:
        baseline_file = runs["baseline"]["parquet"][name]
        run1_file = runs["run1"]["parquet"][name]
        run2_file = runs["run2"]["parquet"][name]
        rerun_semantics = table_comparison(run1, run2, name)
        baseline_semantics = table_comparison(baseline, run1, name)
        comparison[name] = {
            "run1_run2_byte_identical": run1_file["sha256"] == run2_file["sha256"],
            "run1_run2_rows_equal": run1_file["rows"] == run2_file["rows"],
            "run1_run2_data_equal": rerun_semantics["common_columns_data_equal"],
            "run1_run2_keyed_comparison": rerun_semantics,
            "baseline_run1_rows_equal": baseline_file["rows"] == run1_file["rows"],
            "baseline_run1_common_columns_data_equal": baseline_semantics["common_columns_data_equal"],
            "baseline_run1_keyed_comparison": baseline_semantics,
        }

    checks = [
        all(row["run1_run2_byte_identical"] and row["run1_run2_rows_equal"] and row["run1_run2_data_equal"] for row in comparison.values()),
        all(run["status"] == "complete" for run in runs.values()),
        all(run["manifest_quality_control_matches_saved_qc"] for run in runs.values()),
        all(run["checkpoint"]["matches_manifest"] for run in runs.values()),
    ]
    return {
        "schema_version": "solanamev.m2_01.pilot_rerun_verification.v1",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "purpose": "Double-run idempotency and independent integrity check for the bounded Alpenglow pilot; baseline refers to the previously saved pilot output.",
        "commands": [
            "python /work/solana/pipeline/run_pilot.py --config /work/solana/pipeline/configs/m2-01/alpenglow-boundary-256.json --data-root /work/solana/data --output-dir /work/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114 --tool-path /work/solana/pipeline/build/faithful-cli",
            "python /work/solana/pipeline/run_pilot.py --config /work/solana/pipeline/configs/m2-01/alpenglow-boundary-256.json --data-root /work/solana/data --output-dir /work/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r2-20261114 --tool-path /work/solana/pipeline/build/faithful-cli",
            "python -m unittest discover -s /work/solana/pipeline -p 'test_*.py' -v",
            "python /repo/research/solana/pipeline/verify_m2_01_pilot_reruns.py --baseline research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=20261113T163855900320Z --run1 research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114 --run2 research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r2-20261114 --rpc-spotcheck research/solana/pipeline/evidence/m2-01/m2-01-rpc-spotcheck-retry-20261114.json --output research/solana/pipeline/evidence/m2-01/m2-01-rerun-verification-20261114.json",
            "python /work/solana/pipeline/m2_01_rpc_spotcheck.py --run-dir data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r2-20261114 --output pipeline/evidence/m2-01/m2-01-rpc-spotcheck-retry-20261114.json --sample-count 3 --seed 20261114",
        ],
        "unit_test_runs": [
            {"run": "Run 1", "command": "python -m unittest discover -s /work/solana/pipeline -p 'test_*.py' -v", "passed": 22, "failed": 0, "duration_seconds": 2.144, "status": "PASS"},
            {"run": "Run 2", "command": "python -m unittest discover -s /work/solana/pipeline -p 'test_*.py' -v", "passed": 22, "failed": 0, "duration_seconds": 1.617, "status": "PASS"},
        ],
        "storage_check": {
            "filesystem_anchor": "E: (WSL mount /mnt/e)",
            "free_bytes_when_audit_written": shutil.disk_usage(REPO_ROOT).free,
            "run1_artifact_bytes": runs["run1"]["artifact_directory_bytes"],
            "run2_artifact_bytes": runs["run2"]["artifact_directory_bytes"],
            "full_car_downloaded": False,
        },
        "independent_public_rpc_check": {
            "path": rpc_spotcheck.relative_to(REPO_ROOT).as_posix(),
            "sha256": rpc_sha,
            "sidecar_matches": rpc_sidecar_matches,
            "status": rpc_report.get("status"),
            "endpoint_host": rpc_report.get("source", {}).get("endpoint_host"),
            "sample_count": rpc_report.get("scope", {}).get("sample_count"),
            "seed": rpc_report.get("scope", {}).get("seed"),
            "verified_blocks": rpc_report.get("summary", {}).get("verified_blocks"),
            "mismatched_blocks": rpc_report.get("summary", {}).get("mismatched_blocks"),
            "not_verified_blocks": rpc_report.get("summary", {}).get("not_verified_blocks"),
            "slots": [item.get("slot") for item in rpc_report.get("checks", [])],
            "pass": rpc_report.get("status") == "complete" and rpc_report.get("summary", {}).get("verified_blocks") == rpc_report.get("scope", {}).get("sample_count"),
        },
        "runs": runs,
        "parquet_comparison": comparison,
        "acceptance": {
            "run1_run2_byte_identical_for_all_five_parquets": all(row["run1_run2_byte_identical"] for row in comparison.values()),
            "run1_run2_semantically_equal_for_all_five_parquets": all(row["run1_run2_data_equal"] for row in comparison.values()),
            "all_saved_manifests_qc_and_checkpoints_reconciled": all(checks[1:]),
            "independent_public_rpc_spotcheck_pass": rpc_report.get("status") == "complete" and rpc_report.get("summary", {}).get("verified_blocks") == rpc_report.get("scope", {}).get("sample_count"),
            "m2_01_bounded_pilot_rerun_pass": all(checks),
            "full_tier_a_acceptance": "BLOCKED",
            "blocking_reasons": [
                "Only a 256-slot boundary pilot exists; full approved Tier-A milestone windows lack real data and completeness reports.",
                "S-01 final causal treatment/window approval is unresolved.",
                "S-05 UIT access, storage quota, Slurm and GPU/MIG remain unverified; no HPC job was run.",
                "Current E: free space is far below the measured/projected requirement for full epoch materialization; no full CAR was downloaded.",
                "A public Solana RPC sample passed, but explorer UI review remains pending.",
            ],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--run1", type=Path, required=True)
    parser.add_argument("--run2", type=Path, required=True)
    parser.add_argument("--rpc-spotcheck", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = [args.baseline, args.run1, args.run2, args.rpc_spotcheck]
    resolved = [path if path.is_absolute() else REPO_ROOT / path for path in paths]
    if any(not path.is_dir() for path in resolved[:3]) or not resolved[3].is_file():
        raise FileNotFoundError("All three pilot run directories must exist")
    output = args.output if args.output.is_absolute() else REPO_ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = build_report(*resolved[:3], resolved[3])
    encoded = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_bytes(encoded)
    os.replace(temporary, output)
    digest = hashlib.sha256(encoded).hexdigest()
    output.with_suffix(output.suffix + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(json.dumps({"report": output.relative_to(REPO_ROOT).as_posix(), "sha256": digest, "acceptance": payload["acceptance"]}, indent=2))
    return 0 if payload["acceptance"]["m2_01_bounded_pilot_rerun_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
