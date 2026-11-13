#!/usr/bin/env python3
"""Run reproducible, artifact-backed quality checks on available M2/M1 data.

This is a bounded QC pass. It verifies the actual M2-03 leader Parquet and the
M1-03 2,000-slot pilot, then records which M2 block-data gates remain unassessed
because Tier-A/Tier-B block Parquet has not been collected.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def verify_parquet(path: Path, expected_hash: str, expected_rows: int) -> dict[str, Any]:
    import pyarrow.parquet as pq

    actual_hash = sha256_file(path)
    parquet = pq.ParquetFile(path)
    actual_rows = parquet.metadata.num_rows
    return {
        "path": path.relative_to(REPO_ROOT).as_posix(),
        "bytes": path.stat().st_size,
        "expected_sha256": expected_hash,
        "actual_sha256": actual_hash,
        "sha256_match": actual_hash == expected_hash,
        "expected_rows": expected_rows,
        "actual_rows": actual_rows,
        "row_count_match": actual_rows == expected_rows,
        "schema_columns": parquet.schema_arrow.names,
    }


def record_source(path: Path) -> dict[str, Any]:
    return {"path": path.relative_to(REPO_ROOT).as_posix(), "sha256": sha256_file(path), "bytes": path.stat().st_size}


def inspect_m1_pilot() -> tuple[dict[str, Any], dict[str, Any]]:
    run_dir = REPO_ROOT / "research/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z"
    manifest = read_json(run_dir / "manifest.json")
    qc = read_json(run_dir / "qc.json")
    audit = read_json(run_dir / "audit_report.json")
    rpc = read_json(run_dir / "rpc_validation.json")

    if manifest.get("quality_control") != qc:
        raise ValueError("M1 pilot manifest quality_control differs from qc.json")
    if manifest.get("status") != "complete" or qc.get("status") != "complete" or audit.get("status") != "complete":
        raise ValueError("M1 pilot run/QC/audit is not marked complete")
    if not audit.get("slots", {}).get("checkpoint_exact_slot_coverage"):
        raise ValueError("M1 audit does not confirm exact checkpoint slot coverage")
    if not audit.get("raw_blocks", {}).get("all_match"):
        raise ValueError("M1 audit does not confirm all raw block checksums")
    if audit.get("transactions", {}).get("duplicate_signatures") != 0:
        raise ValueError("M1 audit reports duplicate transaction signatures")
    if not rpc.get("all_samples_passed") or rpc.get("samples_checked") != 3:
        raise ValueError("M1 independent RPC spot-check evidence is incomplete")

    parquet_results = {}
    for name, metadata in manifest["parquet"].items():
        path = run_dir / metadata["path"]
        result = verify_parquet(path, metadata["sha256"], metadata["rows"])
        if not result["sha256_match"] or not result["row_count_match"]:
            raise ValueError(f"M1 {name}.parquet failed current checksum/metadata verification")
        parquet_results[name] = result

    result = {
        "run_id": manifest["run_id"],
        "scope": {"epoch": qc["epoch"], "slot_start_inclusive": qc["slot_start_inclusive"], "slot_end_inclusive": qc["slot_end_inclusive"]},
        "qc": {key: qc[key] for key in (
            "slot_count_requested", "slot_count_processed", "present_block_count", "skipped_slot_count",
            "fetch_error_count", "transaction_count", "instruction_count", "registered_pool_or_curve_instruction_count",
            "decoded_swap_count", "decode_status_counts", "parse_or_qc_error_count", "duplicate_signature_count",
            "signature_unique", "slots_index_getBlocks_match", "car_header_and_root_valid", "parquet_files_re_readable",
        )},
        "parquet_current_integrity_checks": parquet_results,
        "historical_audit": {
            "raw_block_count": audit["raw_blocks"]["files_present"],
            "raw_block_checksums_all_match": audit["raw_blocks"]["all_match"],
            "audit_parquet_checksums_and_scanned_rows_match": all(
                item["sha256_matches"] and item["rows_scanned"] == item["rows_manifest"]
                for item in audit["parquet"].values()
            ),
            "signature_unique": audit["transactions"]["duplicate_signatures"] == 0,
        },
        "independent_rpc_sample": {"samples_checked": rpc["samples_checked"], "all_samples_passed": rpc["all_samples_passed"], "source": rpc["source"]},
        "evidence_files": [record_source(run_dir / name) for name in ("manifest.json", "qc.json", "audit_report.json", "rpc_validation.json")],
    }
    if not result["historical_audit"]["audit_parquet_checksums_and_scanned_rows_match"]:
        raise ValueError("M1 audit report contains a Parquet row/checksum mismatch")
    return result, qc


def inspect_m2_03_leaders() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    source_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-03/pilot-run-20261113.json"
    source = read_json(source_path)
    outputs = []
    checked_epochs: set[int] = set()
    for epoch_result in source["results"]:
        epoch = int(epoch_result["epoch"])
        if epoch in checked_epochs:
            continue
        checked_epochs.add(epoch)
        generation = epoch_result["artifacts"]["leader_schedule_parquet"]["path"].split("generation=")[-1].split("/")[0]
        epoch_dir = REPO_ROOT / f"research/solana/data/derived/leader_schedule/epoch={epoch}/generation={generation}"
        artifacts = {}
        for key, filename in (("leader_schedule_parquet", "leader_schedule.parquet"), ("leader_epoch_parquet", "leader_epoch.parquet")):
            expected = epoch_result["artifacts"][key]
            checked = verify_parquet(epoch_dir / filename, expected["sha256"], int(expected["rows"]))
            if checked["bytes"] != expected["bytes"] or not checked["sha256_match"] or not checked["row_count_match"]:
                raise ValueError(f"M2-03 epoch {epoch} {filename} failed checksum/size/row QC")
            artifacts[key] = checked
        q = epoch_result["qc"]
        if q["row_count"] != 432_000 or q["unique_assigned_slots"] != 432_000 or q["schedule_gap_count"] != 0:
            raise ValueError(f"M2-03 epoch {epoch} has an invalid schedule slot count")
        outputs.append({
            "epoch": epoch,
            "status": epoch_result["status"],
            "scheduled_slots": q["row_count"],
            "unique_assigned_slots": q["unique_assigned_slots"],
            "schedule_gap_count": q["schedule_gap_count"],
            "scheduled_slots_with_archived_block": q["scheduled_slots_with_archived_block"],
            "scheduled_slots_without_archived_block": q["scheduled_slots_without_archived_block"],
            "archive_slot_index_outside_schedule_count": q["archive_slot_index_outside_schedule_count"],
            "artifacts": artifacts,
        })
    return outputs, record_source(source_path)


def inspect_stage_gates(m1_pilot: dict[str, Any], leaders: list[dict[str, Any]], m2_04: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    m2_01_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-01/source-preflight-20261113.json"
    m2_02_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json"
    m2_05_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-05/smoke-run-20261113.json"
    m2_01, m2_02, m2_05 = (read_json(p) for p in (m2_01_path, m2_02_path, m2_05_path))
    tier_a_preflight_passed = sum(
        row["car_metadata_and_header_check"]["status"] == "passed"
        and row["slot_index"]["status"] == "format_and_range_validated"
        for row in m2_01["results"]
    )
    tier_b_preflight = m2_02["source_preflight"]
    stage_rows = [
        {"stage": "M2-01 Tier A", "quality_state": "source_preflight_only", "evidence": f"{tier_a_preflight_passed}/{len(m2_01['results'])} draft CAR/index checks passed", "block_data_ranges_collected": 0, "parquet_files": 0, "limitation": "S-01 and S-05 open; no full CAR bodies or approved treatment windows"},
        {"stage": "M2-02 Tier B", "quality_state": "sample_and_source_preflight_only", "evidence": f"{tier_b_preflight['passed_epoch_count']}/{tier_b_preflight['candidate_epoch_count']} selected epoch source checks passed", "block_data_ranges_collected": 0, "parquet_files": 0, "limitation": "Sampling manifest only; no Tier-B block responses or Parquet"},
        {"stage": "M2-03 leader schedule", "quality_state": "pilot_parquet_verified", "evidence": f"{len(leaders)} epochs; {sum(row['scheduled_slots'] for row in leaders):,} leader-slot rows", "block_data_ranges_collected": 0, "parquet_files": sum(len(row['artifacts']) for row in leaders), "limitation": "Leader assignment and archive presence only; not block transaction coverage"},
        {"stage": "M2-04 validator history", "quality_state": "aggregate_coverage_verified", "evidence": f"{m2_04['panel']['total_n']} current-survivor accounts × {m2_04['scope']['epoch_end_exclusive'] - m2_04['scope']['epoch_start_inclusive']} epochs; BAM status observed {m2_04['coverage']['status_observed_rate']:.2%}", "block_data_ranges_collected": 0, "parquet_files": 0, "limitation": "Historical panel is incomplete; no DiD cohorts are eligible"},
        {"stage": "M2-05 J1 worker", "quality_state": "synthetic_control_flow_only", "evidence": f"smoke status {m2_05['status']}; external RPC {m2_05['external_rpc_calls']}; Slurm {m2_05['slurm_jobs_submitted']}", "block_data_ranges_collected": 0, "parquet_files": 0, "limitation": "No real archive range or HPC run"},
        {"stage": "M1-03 2,000-slot pilot", "quality_state": "pilot_qc_passed_baseline_only", "evidence": f"{m1_pilot['qc']['slot_count_processed']:,} slots; {m1_pilot['qc']['decoded_swap_count']:,} decoded CPMM swaps", "block_data_ranges_collected": 1, "parquet_files": len(m1_pilot["parquet_current_integrity_checks"]), "limitation": "M1 feasibility pilot, not a sampled Tier-A/Tier-B research epoch"},
    ]
    source_files = [record_source(path) for path in (m2_01_path, m2_02_path, m2_05_path)]
    return stage_rows, {"m2_01": m2_01, "m2_02": m2_02, "m2_05": m2_05, "evidence_files": source_files}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="research/solana/pipeline/evidence/m2-06")
    args = parser.parse_args()
    global REPO_ROOT
    REPO_ROOT = Path(__file__).resolve().parents[3]

    m1_pilot, pilot_qc = inspect_m1_pilot()
    leaders, m2_03_source = inspect_m2_03_leaders()
    m2_04_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-04/m2-04-summary-20261113.json"
    m2_04 = read_json(m2_04_path)
    expected_summary_hash = m2_04_path.with_suffix(".sha256").read_text(encoding="ascii").split()[0]
    if sha256_file(m2_04_path) != expected_summary_hash:
        raise ValueError("M2-04 compact summary checksum mismatch")
    m2_04_csv = m2_04_path.parent / m2_04["integrity"]["epoch_coverage_csv"]
    if sha256_file(m2_04_csv) != m2_04["integrity"]["epoch_coverage_csv_sha256"]:
        raise ValueError("M2-04 epoch coverage CSV checksum mismatch")
    with m2_04_csv.open(encoding="utf-8", newline="") as stream:
        m2_04_epoch_rows = sum(1 for _ in csv.DictReader(stream))
    if m2_04_epoch_rows != 349:
        raise ValueError(f"M2-04 expected 349 epoch rows, found {m2_04_epoch_rows}")

    stage_rows, remaining_sources = inspect_stage_gates(m1_pilot, leaders, m2_04)
    report = {
        "schema_version": "solanamev.m2_06.data_quality_report.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "assessment": "partial_waiting_for_tier_a_and_tier_b_block_parquet",
        "scope": "QC of the available M1 pilot and M2 leader/validator-history outputs; M2 Tier-A/Tier-B block-data QC is not yet possible because no block ranges have been collected.",
        "quality_by_range": {
            "epoch": pilot_qc["epoch"],
            "slot_start_inclusive": pilot_qc["slot_start_inclusive"],
            "slot_end_inclusive": pilot_qc["slot_end_inclusive"],
            "slot_count_requested": pilot_qc["slot_count_requested"],
            "slot_count_processed": pilot_qc["slot_count_processed"],
            "present_block_count": pilot_qc["present_block_count"],
            "skipped_slot_count": pilot_qc["skipped_slot_count"],
            "fetch_error_count": pilot_qc["fetch_error_count"],
            "transaction_count": pilot_qc["transaction_count"],
            "instruction_count": pilot_qc["instruction_count"],
            "registered_pool_or_curve_instruction_count": pilot_qc["registered_pool_or_curve_instruction_count"],
            "decoded_swap_count": pilot_qc["decoded_swap_count"],
            "decode_status_counts": pilot_qc["decode_status_counts"],
            "parse_or_qc_error_count": pilot_qc["parse_or_qc_error_count"],
            "duplicate_signature_count": pilot_qc["duplicate_signature_count"],
            "slots_index_getBlocks_match": pilot_qc["slots_index_getBlocks_match"],
            "data_role": "M1-03 pilot baseline only; not M2 Tier A/B",
        },
        "m2_03_leader_schedule_qc": leaders,
        "m2_04_validator_history_qc": {
            "panel_n": m2_04["panel"]["total_n"],
            "epochs": m2_04["scope"]["epoch_end_exclusive"] - m2_04["scope"]["epoch_start_inclusive"],
            "epoch_coverage_rows": m2_04_epoch_rows,
            "bam_status_observed_rate": m2_04["coverage"]["status_observed_rate"],
            "client_observed_rate": m2_04["coverage"]["client_observed_rate"],
            "fully_observed_validator_n": m2_04["treatment_panel_summary"]["fully_observed_across_window_validator_n"],
            "eligible_for_m4_did": False,
        },
        "stage_gate_table": stage_rows,
        "m2_block_data_qc": {
            "tier_a_collected_ranges": 0,
            "tier_a_parquet_files": 0,
            "tier_b_collected_ranges": 0,
            "tier_b_parquet_files": 0,
            "dune_comparison_available": False,
            "status": "not_assessable_until_Tier_A_or_Tier_B_block_Parquet_is_collected",
        },
        "verification": {
            "m1_pilot": m1_pilot,
            "m2_03_source_report": m2_03_source,
            "m2_01_m2_02_m2_05_sources": remaining_sources["evidence_files"],
            "m2_04_summary": record_source(m2_04_path),
            "m2_04_epoch_coverage_csv": record_source(m2_04_csv),
        },
        "interpretation_limits": [
            "M1's 2,000-slot sample is a pipeline feasibility pilot and is not an M2 Tier-A/Tier-B research sample.",
            "M2-03 leader schedule Parquet describes scheduled leaders and archive-slot presence, not transaction completeness or swap coverage.",
            "M2-04 BAM coverage is a current-survivor validator panel and cannot establish complete historical adoption cohorts.",
            "Dune is view-only and no Dune query result/export exists; no Dune discrepancy is measured here.",
            "S-01 treatment-window approval and S-05 HPC capacity remain open; no broad Tier-A/Tier-B ingestion was started.",
        ],
    }

    output_dir = (REPO_ROOT / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    json_name = f"m2-06-data-quality-{date_tag}.json"
    csv_name = f"m2-06-quality-by-range-{date_tag}.csv"
    json_bytes = (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    json_hash = hashlib.sha256(json_bytes).hexdigest()
    tmp_json = output_dir / (json_name + ".tmp")
    tmp_json.write_bytes(json_bytes)
    os.replace(tmp_json, output_dir / json_name)
    (output_dir / f"{json_name[:-5]}.sha256").write_text(f"{json_hash}  {json_name}\n", encoding="ascii")

    columns = [
        "dataset_role", "epoch", "slot_start_inclusive", "slot_end_inclusive", "requested_slots", "processed_slots",
        "present_blocks", "skipped_slots", "fetch_errors", "transactions", "instructions", "registered_pool_or_curve_candidates",
        "decoded_swaps", "unsupported", "failed", "unknown", "out_of_scope", "parse_or_qc_errors", "duplicate_signatures",
        "slot_index_matches", "parquet_files_verified", "external_rpc_samples_passed", "dune_comparison",
    ]
    row = {
        "dataset_role": report["quality_by_range"]["data_role"],
        "epoch": pilot_qc["epoch"], "slot_start_inclusive": pilot_qc["slot_start_inclusive"], "slot_end_inclusive": pilot_qc["slot_end_inclusive"],
        "requested_slots": pilot_qc["slot_count_requested"], "processed_slots": pilot_qc["slot_count_processed"],
        "present_blocks": pilot_qc["present_block_count"], "skipped_slots": pilot_qc["skipped_slot_count"], "fetch_errors": pilot_qc["fetch_error_count"],
        "transactions": pilot_qc["transaction_count"], "instructions": pilot_qc["instruction_count"],
        "registered_pool_or_curve_candidates": pilot_qc["registered_pool_or_curve_instruction_count"], "decoded_swaps": pilot_qc["decoded_swap_count"],
        "unsupported": pilot_qc["decode_status_counts"].get("unsupported", 0), "failed": pilot_qc["decode_status_counts"].get("failed", 0),
        "unknown": pilot_qc["decode_status_counts"].get("unknown", 0), "out_of_scope": pilot_qc["decode_status_counts"].get("out_of_scope", 0),
        "parse_or_qc_errors": pilot_qc["parse_or_qc_error_count"], "duplicate_signatures": pilot_qc["duplicate_signature_count"],
        "slot_index_matches": pilot_qc["slots_index_getBlocks_match"], "parquet_files_verified": len(m1_pilot["parquet_current_integrity_checks"]),
        "external_rpc_samples_passed": m1_pilot["independent_rpc_sample"]["samples_checked"], "dune_comparison": "not available",
    }
    csv_tmp = output_dir / (csv_name + ".tmp")
    with csv_tmp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    os.replace(csv_tmp, output_dir / csv_name)
    csv_hash = sha256_file(output_dir / csv_name)
    (output_dir / f"{csv_name}.sha256").write_text(f"{csv_hash}  {csv_name}\n", encoding="ascii")
    print(json.dumps({"assessment": report["assessment"], "json": json_name, "json_sha256": json_hash, "csv": csv_name, "csv_sha256": csv_hash, "m2_03_verified_epochs": len(leaders), "m1_parquet_verified": len(m1_pilot["parquet_current_integrity_checks"]), "m2_tier_a_b_parquet": 0}, indent=2))
    return 0


REPO_ROOT = Path(__file__).resolve().parents[3]


if __name__ == "__main__":
    raise SystemExit(main())
