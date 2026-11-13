#!/usr/bin/env python3
"""Independently audit the bounded M2-02 Tier-B local pilot outputs."""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def project_relative_path(path: Path) -> str:
    """Return a stable project-relative path for portable evidence reports."""
    try:
        return path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError as error:
        raise ValueError(f"audit input must be inside the project root: {path.name}") from error


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_gzip_payload(path: Path) -> str:
    digest = hashlib.sha256()
    with gzip.open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def audit_pilot(
    *, manifest_path: Path, source_windows_path: Path, pilot_windows_path: Path,
    job_plan_path: Path, data_root: Path,
) -> dict[str, Any]:
    import pyarrow.parquet as pq

    sys.path.insert(0, str(PROJECT_ROOT / "pipeline"))
    from j1_jobs import (  # noqa: PLC0415
        range_output_dir,
        read_json,
        state_paths,
        tier_b_metadata_from_item,
        validate_plan,
        verify_range_output,
    )
    from tier_b_pilot import build_pilot_source_plan  # noqa: PLC0415

    errors: list[str] = []
    sampling_manifest = _read_json(manifest_path)
    source_plan = _read_json(source_windows_path)
    pilot_plan = _read_json(pilot_windows_path)
    job_plan = read_json(job_plan_path)
    manifest_sha = sha256_file(manifest_path)
    source_sha = sha256_file(source_windows_path)
    pilot_sha = sha256_file(pilot_windows_path)
    expected_source_sha = (sampling_manifest.get("artifacts") or {}).get("source_windows_sha256")
    if source_sha != expected_source_sha:
        errors.append("source-window SHA-256 differs from the 40-epoch sampling manifest")
    if validate_plan(job_plan) != job_plan.get("plan_sha256"):
        errors.append("J1 pilot job plan internal hash is invalid")
    if job_plan.get("source_window_plan_sha256") != pilot_sha:
        errors.append("J1 pilot plan does not pin the pilot source-window plan")
    if job_plan.get("total_requested_slots") != pilot_plan.get("pilot_selection", {}).get("total_requested_slots"):
        errors.append("pilot plan slot totals differ between source and J1 plans")
    if job_plan.get("window_count") != len(pilot_plan.get("windows") or []):
        errors.append("J1 window count differs from the pilot source-window list")

    reproduced = build_pilot_source_plan(
        sampling_manifest, source_plan,
        manifest_sha256=manifest_sha, source_plan_sha256=source_sha,
    )
    if reproduced != pilot_plan:
        errors.append("pilot source-window plan does not reproduce from frozen manifest/source windows")

    plan_hash = validate_plan(job_plan)
    data_root = data_root.resolve()
    all_slots: set[int] = set()
    all_signatures: set[str] = set()
    duplicate_signatures: list[str] = []
    totals: collections.Counter[str] = collections.Counter()
    range_results: list[dict[str, Any]] = []
    unit_results: list[dict[str, Any]] = []
    seen_ranges: set[str] = set()

    for unit in job_plan.get("units") or []:
        state_path, _ = state_paths(data_root, plan_hash, unit["unit_id"])
        if not state_path.is_file():
            errors.append(f"unit checkpoint missing: {unit['unit_id']}")
            continue
        state = _read_json(state_path)
        if state.get("status") != "done" or state.get("plan_sha256") != plan_hash:
            errors.append(f"unit is not checkpointed done: {unit['unit_id']}")
        unit_results.append({
            "unit_id": unit["unit_id"],
            "status": state.get("status"),
            "attempts": state.get("attempts"),
            "requested_slots": int(unit["requested_slots"]),
        })
        for item in unit.get("ranges") or []:
            if item["range_id"] in seen_ranges:
                errors.append(f"duplicate range in J1 pilot plan: {item['range_id']}")
                continue
            seen_ranges.add(item["range_id"])
            output_dir = range_output_dir(data_root, plan_hash, item)
            expected_meta = tier_b_metadata_from_item(item)
            try:
                wrapper = verify_range_output(
                    output_dir, plan_hash, item["range_id"], item["requested_slots"], expected_meta,
                )
            except Exception as error:
                errors.append(f"range verification failed for {item['range_id']}: {type(error).__name__}: {error}")
                continue

            qc = _read_json(output_dir / "qc.json")
            child_manifest = _read_json(output_dir / "manifest.json")
            slots_path = output_dir / "slots.parquet"
            tx_path = output_dir / "transactions.parquet"
            instruction_path = output_dir / "instructions.parquet"
            swaps_path = output_dir / "swaps.parquet"
            errors_path = output_dir / "errors.parquet"
            slot_rows = pq.read_table(slots_path, columns=[
                "slot", "block_status", "transaction_count", "source_car_cid",
            ]).to_pylist()
            expected_slot_values = list(range(int(item["start_slot"]), int(item["end_slot_exclusive"])))
            output_slot_values = [int(row["slot"]) for row in slot_rows]
            if sorted(output_slot_values) != expected_slot_values or len(set(output_slot_values)) != len(output_slot_values):
                errors.append(f"slot table coverage/uniqueness mismatch for {item['range_id']}")
            overlap = all_slots.intersection(output_slot_values)
            if overlap:
                errors.append(f"pilot windows overlap at slot {min(overlap)}")
            all_slots.update(output_slot_values)
            status_counts = collections.Counter(str(row["block_status"]) for row in slot_rows)
            for status, count in status_counts.items():
                totals[f"{status}_slots"] += count
            if sum(status_counts.values()) != int(item["requested_slots"]):
                errors.append(f"slot statuses do not sum to the request for {item['range_id']}")
            if int(qc.get("slot_count_processed", -1)) != int(item["requested_slots"]):
                errors.append(f"QC processed-slot count mismatch for {item['range_id']}")
            if qc.get("slots_index_getBlocks_match") is not True:
                errors.append(f"slot-index/getBlocks comparison did not pass for {item['range_id']}")

            tx_table = pq.read_table(tx_path, columns=["slot", "tx_index", "signature", "fee_lamports", "transaction_status"])
            tx_rows = tx_table.to_pylist()
            per_slot_tx: dict[int, list[int]] = collections.defaultdict(list)
            local_signatures: set[str] = set()
            for row in tx_rows:
                slot = int(row["slot"])
                per_slot_tx[slot].append(int(row["tx_index"]))
                if not row["signature"]:
                    errors.append(f"transaction is missing a signature at slot {slot}")
                    continue
                signature = str(row["signature"])
                if signature in local_signatures or signature in all_signatures:
                    duplicate_signatures.append(signature)
                local_signatures.add(signature)
                all_signatures.add(signature)
            for row in slot_rows:
                slot = int(row["slot"])
                indices = sorted(per_slot_tx.get(slot, []))
                expected_count = int(row["transaction_count"] or 0)
                if len(indices) != expected_count or indices != list(range(expected_count)):
                    errors.append(f"transaction count/index sequence mismatch at slot {slot}")
            if len(tx_rows) != int(qc.get("transaction_count", -1)):
                errors.append(f"transaction row count differs from QC for {item['range_id']}")
            if len(pq.read_table(instruction_path, columns=["slot"]).column(0)) != int(qc.get("instruction_count", -1)):
                errors.append(f"instruction row count differs from QC for {item['range_id']}")
            if len(pq.read_table(swaps_path, columns=["slot"]).column(0)) != int(qc.get("registered_pool_or_curve_instruction_count", -1)):
                errors.append(f"swap-candidate row count differs from QC for {item['range_id']}")
            if len(pq.read_table(errors_path, columns=["stage"]).column(0)) != int(qc.get("parse_or_qc_error_count", -1)):
                errors.append(f"error row count differs from QC for {item['range_id']}")
            if qc.get("signature_unique") is not True or int(qc.get("duplicate_signature_count", -1)) != 0:
                errors.append(f"duplicate signature QC did not pass for {item['range_id']}")
            if qc.get("fetch_error_count") != 0:
                errors.append(f"fetch errors present in {item['range_id']}")

            raw_range = data_root / "raw" / f"epoch={item['epoch']}" / f"slot_range={item['start_slot']}-{int(item['end_slot_exclusive']) - 1}"
            checkpoint_path = raw_range / "checkpoint.jsonl"
            checkpoint_ref = child_manifest.get("checkpoint") or {}
            if (not checkpoint_path.is_file()
                    or sha256_file(checkpoint_path) != checkpoint_ref.get("sha256")):
                errors.append(f"raw checkpoint missing or SHA-256 mismatch for {item['range_id']}")
                checkpoint_rows: list[dict[str, Any]] = []
            else:
                checkpoint_rows = [json.loads(line) for line in checkpoint_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            latest: dict[int, dict[str, Any]] = {}
            for row in checkpoint_rows:
                latest[int(row["slot"])] = row
            if set(latest) != set(expected_slot_values):
                errors.append(f"raw checkpoint slot coverage mismatch for {item['range_id']}")
            for row in slot_rows:
                slot = int(row["slot"])
                cached = latest.get(slot)
                if not cached or cached.get("status") != row["block_status"]:
                    errors.append(f"checkpoint/output status mismatch at slot {slot}")
                    continue
                if row["block_status"] == "present":
                    raw_file = raw_range / "blocks" / f"slot-{slot:012d}.json.gz"
                    if not raw_file.is_file():
                        errors.append(f"raw block missing for present slot {slot}")
                        continue
                    if sha256_file(raw_file) != cached.get("gzip_sha256"):
                        errors.append(f"raw gzip checksum mismatch at slot {slot}")
                    if sha256_gzip_payload(raw_file) != cached.get("raw_response_sha256"):
                        errors.append(f"raw response checksum mismatch at slot {slot}")

            source = child_manifest.get("source") or {}
            if not source.get("car_cid") or source.get("car_root_cid_matches") is not True:
                errors.append(f"source CID/root provenance missing for {item['range_id']}")
            range_results.append({
                "range_id": item["range_id"],
                "epoch": int(item["epoch"]),
                "stratum": item["stratum"],
                "cluster_id": item["cluster_id"],
                "cohort_id": item["cohort_id"],
                "is_buffer": item["is_buffer"],
                "sampling_probability": item["sampling_probability"],
                "epoch_inclusion_probability": item["epoch_inclusion_probability"],
                "cluster_inclusion_probability": item["cluster_inclusion_probability"],
                "start_slot": int(item["start_slot"]),
                "end_slot_exclusive": int(item["end_slot_exclusive"]),
                "requested_slots": int(item["requested_slots"]),
                "slot_status_counts": dict(status_counts),
                "transaction_rows": len(tx_rows),
                "instruction_rows": int(qc.get("instruction_count", -1)),
                "swap_candidate_rows": int(qc.get("registered_pool_or_curve_instruction_count", -1)),
                "error_rows": int(qc.get("parse_or_qc_error_count", -1)),
                "source_car_cid": source.get("car_cid"),
                "source_car_size_bytes": source.get("car_size_bytes"),
                "source_access_mode": source.get("access_mode"),
                "schema_version": child_manifest.get("schema_version"),
                "parser_version": child_manifest.get("parser_version"),
                "checkpoint_sha256": checkpoint_ref.get("sha256"),
                "j1_range_manifest_sha256": sha256_file(output_dir / "j1_range_manifest.json"),
                "parquet": wrapper.get("parquet"),
            })

    sampled = [row for row in range_results if row["cohort_id"] == "tier-b-sampled"]
    buffers = [row for row in range_results if row["cohort_id"] == "tier-b-boundary-buffer"]
    if len(sampled) != 4 or len(buffers) != 8 or len(range_results) != 12:
        errors.append("completed pilot must include 4 sample clusters and 8 adjacent buffers")
    if len(all_slots) != 768 or len(all_slots) != int(job_plan.get("total_requested_slots", -1)):
        errors.append("actual pilot slot coverage does not equal the 768-slot plan")
    if duplicate_signatures:
        errors.append(f"duplicate signature across ranges: {duplicate_signatures[0]}")
    p_weights = [
        {
            "stratum": row["stratum"],
            "epoch": row["epoch"],
            "cluster_id": row["cluster_id"],
            "sampling_probability": row["sampling_probability"],
            "inverse_probability_weight": 1 / float(row["sampling_probability"]),
        }
        for row in sampled
    ]
    result = {
        "schema_version": "m2-02.local-pilot-audit.v1",
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": "PASS" if not errors else "FAIL",
        "m2_02_status": "Chờ kiểm chứng",
        "design": {
            "seed": 20261113,
            "cluster_size_slots": 64,
            "full_selected_epochs": 40,
            "full_sample_clusters": 27000,
            "full_sample_slots": 1728000,
            "full_buffer_clusters": 46185,
            "full_buffer_slots": 2955840,
            "full_window_count": 73185,
            "pilot_rule": pilot_plan.get("pilot_selection", {}).get("selection"),
            "pilot_is_inference_sample": False,
        },
        "provenance": {
            "sampling_manifest_path": project_relative_path(manifest_path),
            "sampling_manifest_sha256": manifest_sha,
            "source_windows_path": project_relative_path(source_windows_path),
            "source_windows_sha256": source_sha,
            "pilot_windows_path": project_relative_path(pilot_windows_path),
            "pilot_windows_sha256": pilot_sha,
            "pilot_job_plan_path": project_relative_path(job_plan_path),
            "pilot_job_plan_sha256": plan_hash,
            "source_preflight_epochs_passed": 40,
            "source_preflight_rerun": False,
        },
        "pilot_coverage": {
            "planned_slots": int(job_plan["total_requested_slots"]),
            "processed_slots": len(all_slots),
            "coverage_fraction": len(all_slots) / int(job_plan["total_requested_slots"]),
            "sample_clusters": len(sampled),
            "sample_slots": sum(row["requested_slots"] for row in sampled),
            "boundary_buffer_clusters": len(buffers),
            "buffer_slots_excluded_from_sample_denominator": sum(row["requested_slots"] for row in buffers),
            "present_blocks": int(totals["present_slots"]),
            "skipped_slots": int(totals["skipped_slots"]),
            "fetch_error_slots": int(totals["fetch_error_slots"]),
            "transactions": sum(row["transaction_rows"] for row in range_results),
            "unique_signatures": len(all_signatures),
            "duplicate_signatures_across_ranges": len(duplicate_signatures),
            "instructions": sum(row["instruction_rows"] for row in range_results),
            "swap_candidates": sum(row["swap_candidate_rows"] for row in range_results),
            "errors": sum(row["error_rows"] for row in range_results),
        },
        "sampling_weights": {
            "probability_components_and_weights": p_weights,
            "buffer_probability": None,
            "buffer_counted_in_sample_denominator": False,
            "limitations": [
                "The pilot purposively selects one frozen sample cluster per time stratum; it is a pipeline check, not an independent inferential sample.",
                "The intended sample inclusion probability is epoch inclusion times within-epoch cluster inclusion; sample slot weight is its inverse.",
                "Cluster correlation affects variance; variance estimation must retain the cluster as the primary sampling unit.",
                "Rare MEV and cross-cluster/cross-slot events may be missed; boundary buffers are not sample observations.",
                "Ten percent applies only inside the 40 selected epochs; full-frame slot coverage remains 1.1461 percent.",
            ],
        },
        "units": unit_results,
        "ranges": range_results,
        "validation_errors": errors,
        "unresolved_gates": [
            "Complete Parquet for all 40 selected epochs / 73,185 windows is not present.",
            "S-01 treatment-window approval and acceptance of the sampling design are not evidenced here.",
            "UIT HPC quota, Slurm, SSH/VPN, and GPU/MIG capacity remain unverified; no HPC job was submitted.",
            "Independent public RPC spot-check is recorded separately and may be not_verified for pruned history/rate limits.",
        ],
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json")
    parser.add_argument("--source-windows", type=Path, default=PROJECT_ROOT / "data/raw/m2-02/tier-b-source-windows.json")
    parser.add_argument("--pilot-windows", type=Path, default=PROJECT_ROOT / "data/raw/m2-02/tier-b-pilot-source-windows-20261114.json")
    parser.add_argument("--job-plan", type=Path, default=PROJECT_ROOT / "data/raw/m2-02/tier-b-pilot-job-plan-20261114.json")
    parser.add_argument("--data-root", type=Path, default=PROJECT_ROOT / "data")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit_pilot(
        manifest_path=args.manifest.resolve(),
        source_windows_path=args.source_windows.resolve(),
        pilot_windows_path=args.pilot_windows.resolve(),
        job_plan_path=args.job_plan.resolve(),
        data_root=args.data_root.resolve(),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "m2_02_status": report["m2_02_status"],
        "pilot_coverage": report["pilot_coverage"],
        "range_count": len(report["ranges"]),
        "validation_errors": report["validation_errors"],
        "output": str(args.output),
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
