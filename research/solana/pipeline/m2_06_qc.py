#!/usr/bin/env python3
"""Run reproducible, artifact-backed quality checks on available M2/M1 data.

This bounded offline pass verifies the M1 baseline, one M2-01 boundary pilot,
the M2-02 12-range pilot, M2-03 leader schedules, both M2-04 BAM panels, and
the associated source probes. It distinguishes those bounded results from the
uncollected full Tier-A/Tier-B samples and unavailable Dune comparison.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from compare_bam_panels import compare_panels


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


def verify_report_sidecar(path: Path) -> dict[str, Any]:
    appended_sidecar = path.with_name(path.name + ".sha256")
    replaced_sidecar = path.with_suffix(".sha256")
    sidecar = appended_sidecar if appended_sidecar.is_file() else replaced_sidecar
    expected = sidecar.read_text(encoding="ascii").split()[0]
    actual = sha256_file(path)
    if actual != expected:
        raise ValueError(f"Evidence report checksum mismatch: {path.relative_to(REPO_ROOT)}")
    return {
        "report": record_source(path),
        "sidecar": record_source(sidecar),
        "sha256_matches_sidecar": True,
    }


def inspect_supplementary_source_probes() -> dict[str, Any]:
    historical_snapshot_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-03/snapshot-index-probe-tier-b-manifest-20261113.json"
    historical_snapshot_report = read_json(historical_snapshot_path)
    historical_snapshot_integrity = verify_report_sidecar(historical_snapshot_path)
    current_snapshot_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-03/snapshot-index-probe-predecessor-20261114.json"
    current_snapshot_report = read_json(current_snapshot_path)
    snapshot_script = REPO_ROOT / "research/solana/pipeline/snapshot_index_probe.py"
    snapshot_manifest = REPO_ROOT / "research/solana/pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json"
    current_script_hash = sha256_file(snapshot_script)
    if current_snapshot_report["probe_implementation"]["sha256"] != current_script_hash:
        raise ValueError("Latest M2-03 predecessor probe implementation hash mismatch")
    if historical_snapshot_report["probe_implementation"]["sha256"] != "cd93a316d485d380d586a53a980c924c26b7a9f8d6c9a99c0fb0927d531cd448":
        raise ValueError("Historical M2-03 Tier-B probe implementation hash changed")
    if historical_snapshot_report["input_manifest"]["sha256"] != sha256_file(snapshot_manifest):
        raise ValueError("M2-03 snapshot-index probe input manifest hash mismatch")

    requested_epochs = [int(epoch) for epoch in historical_snapshot_report["requested_epochs"]]
    snapshot_results = historical_snapshot_report["results"]
    result_epochs = [int(row["epoch"]) for row in snapshot_results]
    if len(requested_epochs) != 40 or len(set(requested_epochs)) != 40:
        raise ValueError("M2-03 snapshot-index probe does not contain 40 unique selected epochs")
    if set(result_epochs) != set(requested_epochs) or len(result_epochs) != len(requested_epochs):
        raise ValueError("M2-03 snapshot-index probe result epochs differ from the selected manifest")
    if any(int(row["http_status"]) != 200 for row in snapshot_results):
        raise ValueError("M2-03 snapshot-index probe contains a failed prefix listing")
    scope_note = historical_snapshot_report.get("scope_note", "")
    if "no snapshot" not in scope_note.lower() or "bodies were downloaded" not in scope_note.lower():
        raise ValueError("M2-03 snapshot-index probe does not document metadata-only/no-body scope")

    predecessor_epochs = [int(epoch) for epoch in current_snapshot_report["requested_epochs"]]
    predecessor_results = current_snapshot_report["results"]
    predecessor_scope = current_snapshot_report.get("scope_note", "").lower()
    if (
        predecessor_epochs != [1019, 1023]
        or current_snapshot_report.get("input_manifest") is not None
        or len(predecessor_results) != 2
        or any(int(row["http_status"]) != 200 for row in predecessor_results)
        or any(row["leader_schedule_object_present"] for row in predecessor_results)
        or any(len(row["snapshot_objects"]) != 1 for row in predecessor_results)
        or any(row["snapshot_objects"][0]["storage_class"] != "NEARLINE" for row in predecessor_results)
        or "no snapshot" not in predecessor_scope
        or "bodies were downloaded" not in predecessor_scope
    ):
        raise ValueError("M2-03 predecessor snapshot probe no longer matches its metadata-only report")

    schedule_epochs = {int(row["epoch"]) for row in snapshot_results if row["leader_schedule_object_present"]}
    snapshot_epochs = {int(row["epoch"]) for row in snapshot_results if row["snapshot_objects"]}
    both_count = len(schedule_epochs & snapshot_epochs)
    neither_count = len(set(requested_epochs) - schedule_epochs - snapshot_epochs)
    snapshot_objects = [obj for row in snapshot_results for obj in row["snapshot_objects"]]
    snapshot_catalog_bytes = sum(int(obj["size_bytes"]) for obj in snapshot_objects)
    expected_counts = (len(schedule_epochs), len(snapshot_epochs), both_count, neither_count, len(snapshot_objects))
    if expected_counts != (7, 36, 7, 4, 50):
        raise ValueError(f"M2-03 snapshot-index probe catalog counts changed unexpectedly: {expected_counts}")

    jito_path = REPO_ROOT / "research/solana/validation/jito-bam-api-probe-20261113.json"
    jito_report = read_json(jito_path)
    jito_integrity = verify_report_sidecar(jito_path)
    jito_script = REPO_ROOT / "research/solana/validation/probe_jito_bam_api.py"
    if jito_report["probe_implementation"]["sha256"] != sha256_file(jito_script):
        raise ValueError("S-01 Jito BAM API probe implementation hash mismatch")
    jito_results = jito_report["results"]
    if len(jito_results) != 5 or any(int(row["http_status"]) != 200 for row in jito_results):
        raise ValueError("S-01 Jito BAM API probe does not contain five successful endpoint samples")
    history_rows = [row for row in jito_results if "validator_history" in row["endpoint"]]
    eligibility_rows = [row for row in jito_results if "bam_validators" in row["endpoint"]]
    if len(history_rows) != 2 or any(row["is_bam_connected_field_present"] for row in history_rows):
        raise ValueError("S-01 Jito history probe no longer confirms the sampled field limitation")
    if len(eligibility_rows) != 3 or any("not a census" not in row["interpretation"].lower() for row in eligibility_rows):
        raise ValueError("S-01 Jito eligibility samples are missing their non-census limitation")
    if "not a representative sample" not in jito_report.get("scope_note", "").lower():
        raise ValueError("S-01 Jito probe scope does not disclose its non-representative sample")

    signal_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-04/m2-04-client-bam-signal-20261113.json"
    signal_report = read_json(signal_path)
    signal_integrity = verify_report_sidecar(signal_path)
    signal_script = REPO_ROOT / "research/solana/validation/analyze_m2_04_client_bam_signal.py"
    program_summary_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-04/m2-04-program-panel-summary-20261113.json"
    if signal_report["analysis_implementation"]["sha256"] != sha256_file(signal_script):
        raise ValueError("M2-04 client/BAM signal implementation hash mismatch")
    if signal_report["source_panel_summary"]["sha256"] != sha256_file(program_summary_path):
        raise ValueError("M2-04 client/BAM signal source-summary hash mismatch")
    signal_input_path = REPO_ROOT / signal_report["input"]["path"]
    if signal_report["input"]["sha256"] != sha256_file(signal_input_path):
        raise ValueError("M2-04 client/BAM signal derived-input hash mismatch")
    signal_summary = signal_report["summary"]
    signal_client = signal_summary["client_type_6"]
    cross_tab = signal_client["direct_bam_status_cross_tab"]
    epoch_832 = next(row for row in signal_report["by_epoch"] if int(row["epoch"]) == 832)
    epoch_854 = next(row for row in signal_report["by_epoch"] if int(row["epoch"]) == 854)
    if (
        signal_client["observed_rows"] != 74_740
        or signal_client["unique_vote_accounts"] != 710
        or signal_client["first_observed_epoch_in_panel"] != 832
        or cross_tab != {"connected": 43_548, "not_connected": 820, "unknown": 30_372}
        or epoch_832["bam_client_type_6_rows"] != 1
        or epoch_832["bam_client_unknown_rows"] != 1
        or epoch_854["bam_client_type_6_rows"] != 1
        or epoch_854["bam_client_unknown_rows"] != 1
    ):
        raise ValueError("M2-04 client/BAM aggregate signal no longer matches the reviewed values")
    if re.search(r'"vote_account"\s*:', json.dumps(signal_report)):
        raise ValueError("M2-04 aggregate client/BAM signal unexpectedly contains account identifiers")

    api_crosscheck_path = REPO_ROOT / "research/solana/validation/jito-client-label-e832-crosscheck-20261113.json"
    api_crosscheck = read_json(api_crosscheck_path)
    api_crosscheck_integrity = verify_report_sidecar(api_crosscheck_path)
    api_crosscheck_script = REPO_ROOT / "research/solana/validation/probe_m2_04_earliest_bam_client_label.py"
    if api_crosscheck["analysis_implementation"]["sha256"] != sha256_file(api_crosscheck_script):
        raise ValueError("M2-04 targeted Jito cross-check implementation hash mismatch")
    if api_crosscheck["input"]["sha256"] != sha256_file(signal_input_path):
        raise ValueError("M2-04 targeted Jito cross-check input hash mismatch")
    api_result = api_crosscheck["api_result"]
    if (
        api_crosscheck["input"]["selected_epoch"] != 832
        or api_crosscheck["input"]["local_client_type_id"] != 6
        or api_crosscheck["input"]["local_bam_status"] != "unknown"
        or not api_crosscheck["input"]["vote_account_redacted"]
        or api_result["http_status"] != 200
        or api_result["matching_history_rows"] != 1
        or api_result["api_client_type"] != "BAM"
        or api_result["api_client_type_id"] != 6
        or api_result["api_version"] != "2.3.4"
        or api_result["api_exposes_is_bam_connected"]
        or api_crosscheck["direct_bam_status_available_from_api"]
    ):
        raise ValueError("M2-04 targeted Jito cross-check no longer matches the saved evidence")

    semantics_audit_path = REPO_ROOT / "research/solana/validation/m2_04_bam_status-source-audit-20261113.md"
    semantics_audit_text = semantics_audit_path.read_text(encoding="utf-8").lower()
    required_semantics = (
        "current documented threshold is 0.90",
        "previous epoch's statistics",
        "do not prove the first on-chain write date",
        "no independent public source located",
    )
    if any(marker not in semantics_audit_text for marker in required_semantics):
        raise ValueError("M2-04 BAM-status source audit is missing required measurement limits")

    pipe_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-03/pipe-leader-endpoint-probe-20261113.json"
    pipe_report = read_json(pipe_path)
    pipe_integrity = verify_report_sidecar(pipe_path)
    pipe_script = REPO_ROOT / "research/solana/pipeline/probe_pipe_leader_endpoint.py"
    pipe_probes = pipe_report["probes"]
    pipe_timeout_count = sum(
        "TimeoutError" in str(row.get("error", "")) or row.get("error_type") == "timeout"
        for row in pipe_probes
    )
    if (
        pipe_report.get("authentication") != "none; no API key or authorization header sent"
        or pipe_report.get("request_bounds", {}).get("request_count") != 4
        or len(pipe_probes) != 4
        or pipe_timeout_count != 4
    ):
        raise ValueError("M2-03 Pipe endpoint probe no longer matches its bounded unauthenticated timeout report")

    return {
        "m2_03_snapshot_object_catalog": {
            "status": "metadata_catalog_integrity_verified",
            "integrity": historical_snapshot_integrity,
            "probe_implementation": record_source(snapshot_script),
            "input_manifest": record_source(snapshot_manifest),
            "selected_epoch_count": len(requested_epochs),
            "prefixes_http_200": len(snapshot_results),
            "epochs_with_published_leader_schedule": len(schedule_epochs),
            "epochs_with_snapshot_inputs": len(snapshot_epochs),
            "epochs_with_schedule_and_snapshot": both_count,
            "epochs_with_snapshot_only": len(snapshot_epochs - schedule_epochs),
            "epochs_with_neither": neither_count,
            "snapshot_object_count": len(snapshot_objects),
            "snapshot_catalog_compressed_bytes": snapshot_catalog_bytes,
            "object_bodies_downloaded": 0,
            "predecessor_probe": {
                "report": record_source(current_snapshot_path),
                "requested_epochs": predecessor_epochs,
                "prefixes_http_200": len(predecessor_results),
                "published_schedules": sum(bool(row["leader_schedule_object_present"]) for row in predecessor_results),
                "nearline_snapshots": sum(len(row["snapshot_objects"]) for row in predecessor_results),
                "nearline_snapshot_bytes": sum(int(row["snapshot_objects"][0]["size_bytes"]) for row in predecessor_results),
                "body_downloads": 0,
            },
            "interpretation_limit": "Object metadata identifies possible snapshot inputs, not completed leader-schedule reconstruction or collected transaction data; catalog bytes are not transferred bytes.",
        },
        "s01_jito_bam_api_probe": {
            "status": "api_shape_probe_integrity_verified",
            "integrity": jito_integrity,
            "probe_implementation": record_source(jito_script),
            "endpoint_samples_http_200": len(jito_results),
            "validator_history_samples_without_is_bam_connected": len(history_rows),
            "bam_eligibility_endpoint_samples": len(eligibility_rows),
            "treatment_start_identified": False,
            "interpretation_limit": "The history sample is a documentation example and the eligibility endpoint is not a census; no network-wide BAM treatment start is identified.",
        },
        "m2_04_client_label_vs_direct_bam_status": {
            "status": "aggregate_signal_integrity_verified",
            "integrity": signal_integrity,
            "analysis_implementation": record_source(signal_script),
            "source_panel_summary": record_source(program_summary_path),
            "derived_input": record_source(signal_input_path),
            "client_type_6_rows": signal_client["observed_rows"],
            "accounts_with_client_type_6": signal_client["unique_vote_accounts"],
            "client_type_6_direct_status_cross_tab": cross_tab,
            "epoch_832_and_854_direct_status": {
                str(row["epoch"]): {
                    "client_type_6_rows": row["bam_client_type_6_rows"],
                    "client_type_6_unknown_status_rows": row["bam_client_unknown_rows"],
                }
                for row in (epoch_832, epoch_854)
            },
            "interpretation_limit": "Client type is derived from gossip; is_bam_connected is an epoch-level thresholded BAM-rate flag with configurable threshold and previous-epoch write timing. The first e832 label is one account in this saved panel, not a network-wide adoption date.",
        },
        "m2_04_jito_e832_label_crosscheck": {
            "status": "one_row_client_label_crosscheck_integrity_verified",
            "integrity": api_crosscheck_integrity,
            "probe_implementation": record_source(api_crosscheck_script),
            "selected_epoch": 832,
            "local_direct_bam_status": "unknown",
            "api_http_status": api_result["http_status"],
            "matching_history_rows": api_result["matching_history_rows"],
            "api_client_type": api_result["api_client_type"],
            "api_client_type_id": api_result["api_client_type_id"],
            "api_version": api_result["api_version"],
            "api_exposes_is_bam_connected": api_result["api_exposes_is_bam_connected"],
            "interpretation_limit": "This one-row API check confirms the software label only; its response omits the thresholded BAM-rate flag and is not a representative sample.",
        },
        "m2_04_bam_status_measurement_semantics_audit": {
            "status": "primary_source_semantics_and_alternate_source_audit_recorded",
            "source_audit": record_source(semantics_audit_path),
            "interpretation_limit": "Official sources define a configurable rate threshold and previous-epoch recording; available alternate public archives do not establish an independent e854 validator treatment history.",
        },
        "m2_03_pipe_public_endpoint_probe": {
            "status": "bounded_probe_integrity_verified_endpoint_unavailable",
            "integrity": pipe_integrity,
            "probe_implementation": record_source(pipe_script),
            "request_count": len(pipe_probes),
            "timeout_count": pipe_timeout_count,
            "authentication": pipe_report["authentication"],
            "response_schema_observed": False,
            "interpretation_limit": "Pipe documents a free/no-key performance API, but the probe returned no payload and the documentation does not establish a complete assigned-leader map for slots without blocks.",
        },
    }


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


def verify_m2_04_panel(summary_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    summary = read_json(summary_path)
    expected_summary_hash = summary_path.with_suffix(".sha256").read_text(encoding="ascii").split()[0]
    if sha256_file(summary_path) != expected_summary_hash:
        raise ValueError(f"M2-04 compact summary checksum mismatch: {summary_path}")

    coverage_csv = summary_path.parent / summary["integrity"]["epoch_coverage_csv"]
    if sha256_file(coverage_csv) != summary["integrity"]["epoch_coverage_csv_sha256"]:
        raise ValueError(f"M2-04 epoch coverage CSV checksum mismatch: {coverage_csv}")
    with coverage_csv.open(encoding="utf-8", newline="") as stream:
        coverage_rows = list(csv.DictReader(stream))
    epoch_rows = len(coverage_rows)
    if epoch_rows != 349:
        raise ValueError(f"M2-04 expected 349 epoch rows, found {epoch_rows}: {coverage_csv}")
    expected_cells = summary["panel"]["total_n"] * epoch_rows
    if summary["coverage"]["expected_panel_epoch_rows"] != expected_cells or summary["integrity"]["derived_validator_epoch_rows"] != expected_cells:
        raise ValueError(f"M2-04 panel dimensions do not match the reported epoch-cell denominator: {summary_path}")
    e854 = next((row for row in coverage_rows if int(row["epoch"]) == 854), None)
    if e854 is None:
        raise ValueError(f"M2-04 epoch 854 is absent from coverage CSV: {coverage_csv}")
    first_observed = next((row for row in coverage_rows if int(row["bam_status_observed_n"]) > 0), None)

    solana_root = REPO_ROOT / "research/solana"
    raw_report_rel = Path(summary["integrity"]["raw_report_path_ignored_by_git"])
    raw_report_path = solana_root / raw_report_rel
    if sha256_file(raw_report_path) != summary["integrity"]["raw_report_sha256"]:
        raise ValueError(f"M2-04 raw report checksum mismatch: {raw_report_path}")
    raw_sidecar = raw_report_path.with_suffix(".sha256")
    if raw_sidecar.read_text(encoding="ascii").split()[0] != sha256_file(raw_report_path):
        raise ValueError(f"M2-04 raw report sidecar mismatch: {raw_report_path}")

    raw_report = read_json(raw_report_path)
    checkpoint_results = []
    for checkpoint in raw_report["artifacts"]["raw_account_batch_checkpoints"]:
        checkpoint_path = raw_report_path.parent / checkpoint["path"].replace("\\", "/")
        checkpoint_results.append(sha256_file(checkpoint_path) == checkpoint["sha256"])
    if not checkpoint_results or not all(checkpoint_results):
        raise ValueError(f"M2-04 account-batch checkpoint checksum mismatch: {raw_report_path}")

    run_id = raw_report_path.parent.name
    derived_path = solana_root / "data/derived/m2-04" / run_id / "validator_epoch_bam.csv.gz"
    derived_hash = sha256_file(derived_path)
    if derived_hash != summary["integrity"]["derived_validator_epoch_file_sha256"]:
        raise ValueError(f"M2-04 derived validator-epoch file checksum mismatch: {derived_path}")
    if derived_path.stat().st_size <= 0:
        raise ValueError(f"M2-04 derived validator-epoch file is empty: {derived_path}")

    checks = {
        "summary": record_source(summary_path),
        "epoch_coverage_csv": record_source(coverage_csv),
        "epoch_coverage_rows": epoch_rows,
        "expected_validator_epoch_cells": expected_cells,
        "epoch_854": {key: int(e854[key]) for key in ("panel_n", "bam_status_observed_n", "bam_connected_n", "bam_not_connected_n", "bam_unknown_n")},
        "first_epoch_with_observed_bam_status": int(first_observed["epoch"]) if first_observed else None,
        "raw_report": record_source(raw_report_path),
        "account_batch_checkpoints_n": len(checkpoint_results),
        "account_batch_checksums_all_match": all(checkpoint_results),
        "derived_validator_epoch_file": record_source(derived_path),
        "derived_rows_expected": summary["integrity"]["derived_validator_epoch_rows"],
    }
    return summary, checks


def make_quality_row(
    *, dataset_role: str, epoch: int, start: int, end_exclusive: int, requested: int,
    processed: int, present: int, skipped: int, fetch_errors: int, transactions: int,
    instructions: int, candidates: int, decoded_swaps: int, decode_status_counts: dict[str, int],
    parse_errors: int, duplicate_signatures: int, index_matches: bool | None,
    parquet_files: int, rpc_samples_passed: int, cohort_id: str, cluster_id: str = "",
    is_buffer: bool | None = None, sampling_probability: float | None = None, range_id: str = "",
    manifest_digest_matches: bool | None = True,
) -> dict[str, Any]:
    return {
        "dataset_role": dataset_role, "epoch": epoch,
        "slot_start_inclusive": start, "slot_end_inclusive": end_exclusive - 1,
        "requested_slots": requested, "processed_slots": processed,
        "present_blocks": present, "skipped_slots": skipped, "fetch_errors": fetch_errors,
        "transactions": transactions, "instructions": instructions,
        "registered_pool_or_curve_candidates": candidates, "decoded_swaps": decoded_swaps,
        "unsupported": decode_status_counts.get("unsupported", 0),
        "failed": decode_status_counts.get("failed", 0),
        "unknown": decode_status_counts.get("unknown", 0),
        "out_of_scope": decode_status_counts.get("out_of_scope", 0),
        "parse_or_qc_errors": parse_errors, "duplicate_signatures": duplicate_signatures,
        "slot_index_matches": index_matches, "parquet_files_verified": parquet_files,
        "external_rpc_samples_passed": rpc_samples_passed,
        "dune_comparison": "unavailable_view_only_no_export",
        "cohort_id": cohort_id, "cluster_id": cluster_id, "is_buffer": is_buffer,
        "sampling_probability": sampling_probability, "range_id": range_id,
        "manifest_digest_matches": manifest_digest_matches,
    }


def verify_parquet_set(directory: Path, expected: dict[str, Any], *, append_extension: bool = False) -> list[dict[str, Any]]:
    checks = []
    for name, item in sorted(expected.items()):
        filename = f"{name}.parquet" if append_extension else item.get("path", name)
        path = directory / filename
        check = verify_parquet(path, item["sha256"], int(item["rows"]))
        check["expected_bytes"] = int(item["bytes"])
        check["bytes_match"] = path.stat().st_size == int(item["bytes"])
        if not check["sha256_match"] or not check["row_count_match"] or not check["bytes_match"]:
            raise ValueError(f"M2 pilot Parquet integrity mismatch: {path.relative_to(REPO_ROOT)}")
        checks.append(check)
    return checks


def inspect_m2_01_bounded_pilot() -> dict[str, Any]:
    evidence_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-20261113.json"
    erratum_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-manifest-erratum-20261114.json"
    evidence = read_json(evidence_path)
    evidence_integrity = verify_report_sidecar(evidence_path)
    erratum = read_json(erratum_path)
    erratum_integrity = verify_report_sidecar(erratum_path)
    bounded = evidence["bounded_real_collection"]
    artifact = bounded["artifacts"]
    run_dir = REPO_ROOT / artifact["run_directory"].rstrip("/\\")
    raw_dir = REPO_ROOT / artifact["raw_range_directory"].rstrip("/\\")
    manifest_path, qc_path, audit_path = (run_dir / name for name in ("manifest.json", "qc.json", "audit_report.json"))
    if bounded["parquet"].get("all_row_counts_and_hashes_verified_by_audit") is not True:
        raise ValueError("M2-01 bounded pilot report does not attest its five Parquet checks")
    parquet_checks = verify_parquet_set(
        run_dir,
        {name: {"bytes": value["bytes"], "rows": value["rows"], "sha256": value["sha256"]}
         for name, value in bounded["parquet"].items() if isinstance(value, dict)},
        append_extension=True,
    )
    manifest = read_json(manifest_path)
    qc = read_json(qc_path)
    audit_report = read_json(audit_path)
    actual_manifest_hash = sha256_file(manifest_path)
    manifest_parquet_match = all(
        name in manifest["parquet"]
        and int(manifest["parquet"][name]["rows"]) == int(metadata["rows"])
        and manifest["parquet"][name]["sha256"] == metadata["sha256"]
        for name, metadata in bounded["parquet"].items() if isinstance(metadata, dict)
    )
    audit_parquet_match = all(
        audit_report["parquet"][name]["sha256_matches"] is True
        and audit_report["parquet"][name]["rows_metadata"] == audit_report["parquet"][name]["rows_scanned"] == audit_report["parquet"][name]["rows_manifest"]
        for name in ("slots", "transactions", "instructions", "swaps", "errors")
    )
    if (
        sha256_file(qc_path) != artifact["qc_sha256"]
        or sha256_file(audit_path) != artifact["audit_report_sha256"]
        or manifest.get("quality_control") != qc
        or not manifest_parquet_match
        or not audit_parquet_match
    ):
        raise ValueError("M2-01 bounded pilot QC/audit/manifest contents disagree")
    correction = erratum["manifest_digest_correction"]
    erratum_parquets = correction.get("parquet_checks", [])
    erratum_verified = (
        erratum.get("schema_version") == "solanamev.m2_01.manifest_digest_erratum.v1"
        and erratum.get("source_report", {}).get("path") == evidence_path.relative_to(REPO_ROOT).as_posix()
        and erratum.get("source_report", {}).get("sha256") == evidence_integrity["report"]["sha256"]
        and erratum.get("source_report", {}).get("sidecar_matches") is True
        and correction.get("manifest_path") == manifest_path.relative_to(REPO_ROOT).as_posix()
        and correction.get("original_reported_sha256") == artifact["manifest_sha256"]
        and correction.get("recomputed_manifest_sha256") == actual_manifest_hash
        and correction.get("corrected_sha256") == actual_manifest_hash
        and correction.get("source_report_modified") is False
        and correction.get("qc_checksum_matches_report") is True
        and correction.get("audit_checksum_matches_report") is True
        and correction.get("manifest_quality_control_matches_saved_qc") is True
        and correction.get("parquet_count_verified") == 5
        and len(erratum_parquets) == 5
        and all(
            item.get("matches_source_report") is True
            and item.get("matches_manifest") is True
            and item.get("matches_audit") is True
            for item in erratum_parquets
        )
    )
    if not erratum_verified:
        raise ValueError("M2-01 manifest digest erratum does not reconcile with its source report and saved artifacts")
    quality = bounded["quality_control"]
    if (
        quality["pipeline_status"] != "complete"
        or quality["structural_audit_passed"] is not True
        or quality["requested_slots"] != 256
        or quality["checkpoint_entries"] != 256
        or quality["source_index_blocks_in_window"] != quality["faithful_cli_getBlocks"]
        or quality["getBlocks_matches_source_index"] is not True
        or quality["present_blocks_fetched"] != 244
        or quality["skipped_slots_accounted_for_by_index"] != 12
        or quality["fetch_errors"] != 0
        or quality["duplicate_signatures"] != 0
    ):
        raise ValueError("M2-01 bounded pilot QC fields disagree with the reviewed evidence")
    row = make_quality_row(
        dataset_role="M2-01 Alpenglow bounded pilot (not full-epoch Tier A)",
        epoch=int(bounded["epoch"]), start=int(bounded["window"]["start_inclusive"]),
        end_exclusive=int(bounded["window"]["end_exclusive"]), requested=int(quality["requested_slots"]),
        processed=int(quality["checkpoint_entries"]), present=int(quality["present_blocks_fetched"]),
        skipped=int(quality["skipped_slots_accounted_for_by_index"]), fetch_errors=int(quality["fetch_errors"]),
        transactions=int(quality["transactions"]), instructions=int(quality["instructions"]),
        candidates=int(quality["registered_dex_instruction_candidates"]), decoded_swaps=int(quality["decoded_swaps"]),
        decode_status_counts=quality["decode_status_counts"], parse_errors=int(quality["parse_or_qc_errors"]),
        duplicate_signatures=int(quality["duplicate_signatures"]), index_matches=True,
        parquet_files=len(parquet_checks), rpc_samples_passed=0,
        cohort_id="tier-a-alpenglow-boundary-pilot", range_id="459652872-459653127",
        manifest_digest_matches=actual_manifest_hash == artifact["manifest_sha256"],
    )
    row["effective_manifest_digest_matches"] = actual_manifest_hash == correction["corrected_sha256"]
    row["manifest_digest_erratum_verified"] = erratum_verified
    return {
        "evidence": evidence_integrity,
        "manifest_digest_erratum": erratum,
        "manifest_digest_erratum_integrity": erratum_integrity,
        "run_directory": run_dir.relative_to(REPO_ROOT).as_posix(),
        "raw_range_directory": raw_dir.relative_to(REPO_ROOT).as_posix(),
        "manifest": record_source(manifest_path), "qc": record_source(qc_path),
        "audit_report": record_source(audit_path), "source_scope": bounded["source"],
        "manifest_hash_check": {
            "reported_sha256": artifact["manifest_sha256"],
            "actual_sha256": actual_manifest_hash,
            "matches": actual_manifest_hash == artifact["manifest_sha256"],
            "effective_corrected_digest_matches": actual_manifest_hash == correction["corrected_sha256"],
            "erratum_verified": erratum_verified,
            "manifest_content_matches_parquet_and_qc": manifest_parquet_match and manifest.get("quality_control") == qc,
            "note": "The original M2-01 summary is preserved with its mismatched digest. A separately checksummed erratum verifies the recomputed manifest hash against the saved manifest, QC, audit report, and all five Parquet files.",
        },
        "quality_control": quality, "parquet_checks": parquet_checks,
        "quality_row": row, "full_epoch_tier_a_complete": False,
    }


def inspect_m2_01_boundary_pilot() -> dict[str, Any]:
    evidence_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-01/m2-01-boundary-pilot-verification-e1020-20261114.json"
    evidence = read_json(evidence_path)
    integrity = verify_report_sidecar(evidence_path)
    acceptance = evidence.get("acceptance", {})
    scope = evidence.get("scope", {})
    if (
        evidence.get("schema_version") != "solanamev.m2_01.boundary_pilot_verification.v1"
        or acceptance.get("bounded_window_pilot_pass") is not True
        or acceptance.get("full_tier_a_acceptance") != "BLOCKED"
        or scope.get("epoch") != 1020
        or scope.get("slot_range_inclusive") != [440640000, 440640127]
    ):
        raise ValueError("M2-01 e1020 boundary-pilot verification scope or acceptance is invalid")

    run_checks = []
    for run_name in ("run1", "run2"):
        run = evidence["runs"][run_name]
        if (
            run.get("status") != "complete"
            or run.get("manifest_quality_control_matches_saved_qc") is not True
            or run.get("checkpoint", {}).get("matches_manifest") is not True
            or run.get("qc", {}).get("present_block_count") != 128
            or run.get("qc", {}).get("fetch_error_count") != 0
            or run.get("qc", {}).get("skipped_slot_count") != 0
            or run.get("qc", {}).get("duplicate_signature_count") != 0
        ):
            raise ValueError(f"M2-01 e1020 {run_name} status/QC/checkpoint is incomplete")
        parquet_records = run["parquet"]
        slots_record = parquet_records["slots"]
        run_dir = (REPO_ROOT / slots_record["path"]).resolve().parent
        manifest_path, qc_path = run_dir / "manifest.json", run_dir / "qc.json"
        manifest, qc = read_json(manifest_path), read_json(qc_path)
        if (
            sha256_file(manifest_path) != run.get("manifest_sha256")
            or sha256_file(qc_path) != run.get("qc_sha256")
            or manifest.get("quality_control") != qc
        ):
            raise ValueError(f"M2-01 e1020 {run_name} saved manifest/QC differs from verification report")
        parquet_checks = verify_parquet_set(
            run_dir,
            {name: {"bytes": row["bytes"], "rows": row["rows"], "sha256": row["sha256"]}
             for name, row in parquet_records.items()},
            append_extension=True,
        )
        checkpoint_path = REPO_ROOT / "research/solana" / run["checkpoint"]["path"]
        if sha256_file(checkpoint_path) != run["checkpoint"]["sha256"]:
            raise ValueError(f"M2-01 e1020 {run_name} shared checkpoint checksum mismatch")
        run_checks.append({
            "run": run_name,
            "run_id": run["run_id"],
            "run_directory": run_dir.relative_to(REPO_ROOT).as_posix(),
            "manifest": record_source(manifest_path),
            "qc": record_source(qc_path),
            "checkpoint": run["checkpoint"],
            "parquet_checks": parquet_checks,
            "semantic_parquet_comparison": evidence["parquet_comparison"],
        })

    rpc = evidence["independent_public_rpc_check"]
    rpc_path = REPO_ROOT / rpc["path"]
    rpc_payload = read_json(rpc_path)
    rpc_integrity = verify_report_sidecar(rpc_path)
    if (
        rpc_integrity["report"]["sha256"] != rpc.get("sha256")
        or rpc_payload.get("status") != "complete"
        or rpc_payload.get("scope", {}).get("epoch") != 1020
        or rpc_payload.get("summary", {}).get("verified_blocks") != 3
        or rpc_payload.get("summary", {}).get("mismatched_blocks") != 0
    ):
        raise ValueError("M2-01 e1020 independent public-RPC spot-check is not reconciled")

    qc = evidence["runs"]["run1"]["qc"]
    row = make_quality_row(
        dataset_role="M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window)",
        epoch=1020,
        start=440640000,
        end_exclusive=440640128,
        requested=int(qc["slot_count_requested"]),
        processed=int(qc["slot_count_processed"]),
        present=int(qc["present_block_count"]),
        skipped=int(qc["skipped_slot_count"]),
        fetch_errors=int(qc["fetch_error_count"]),
        transactions=int(qc["transaction_count"]),
        instructions=int(qc["instruction_count"]),
        candidates=int(qc["registered_pool_or_curve_instruction_count"]),
        decoded_swaps=int(qc["decoded_swap_count"]),
        decode_status_counts=qc["decode_status_counts"],
        parse_errors=int(qc["parse_or_qc_error_count"]),
        duplicate_signatures=int(qc["duplicate_signature_count"]),
        index_matches=bool(qc["slots_index_getBlocks_match"]),
        parquet_files=5,
        rpc_samples_passed=int(rpc_payload["summary"]["verified_blocks"]),
        cohort_id="tier-a-simd-0525-e1020-engineering-pilot",
        range_id="440640000-440640127",
        manifest_digest_matches=True,
    )
    row["effective_manifest_digest_matches"] = True
    row["manifest_digest_erratum_verified"] = False
    return {
        "evidence": integrity,
        "independent_public_rpc": {"integrity": rpc_integrity, "summary": rpc_payload["summary"]},
        "runs": run_checks,
        "manifest": run_checks[0]["manifest"],
        "quality_row": row,
        "full_epoch_tier_a_complete": False,
        "range_approval": "S-01 proposal only; not a finalized causal window",
    }


def inspect_m2_02_tier_b_pilot() -> dict[str, Any]:
    solana_root = REPO_ROOT / "research/solana"
    audit_path = solana_root / "pipeline/evidence/m2-02/tier-b-pilot-audit-20261114.json"
    audit = read_json(audit_path)
    provenance_checks = []
    for path_key, hash_key in (
        ("sampling_manifest_path", "sampling_manifest_sha256"),
        ("source_windows_path", "source_windows_sha256"),
        ("pilot_windows_path", "pilot_windows_sha256"),
    ):
        path = solana_root / audit["provenance"][path_key]
        actual_hash = sha256_file(path)
        if actual_hash != audit["provenance"][hash_key]:
            raise ValueError(f"M2-02 pilot input checksum mismatch: {path.relative_to(REPO_ROOT)}")
        provenance_checks.append({"path": path.relative_to(REPO_ROOT).as_posix(), "sha256": actual_hash, "matches": True})

    job_plan_path = solana_root / audit["provenance"]["pilot_job_plan_path"]
    job_plan = read_json(job_plan_path)
    plan_id = audit["provenance"]["pilot_job_plan_sha256"]
    if job_plan.get("plan_sha256") != plan_id:
        raise ValueError("M2-02 pilot job-plan ID differs from the audit report")
    provenance_checks.append({
        "path": job_plan_path.relative_to(REPO_ROOT).as_posix(),
        "file_sha256": sha256_file(job_plan_path),
        "plan_sha256": plan_id,
        "plan_id_matches": True,
    })

    rpc_path = solana_root / "pipeline/evidence/m2-02/tier-b-pilot-rpc-crosscheck-20261114.json"
    rpc_report = read_json(rpc_path)
    rpc_by_range = {row["range_id"]: row for row in rpc_report["checks"]}
    if (
        rpc_report["status"] != "complete" or rpc_report["sample_cluster_count"] != 4
        or rpc_report["verified_block_count"] != 4 or rpc_report["mismatch_count"] != 0
        or rpc_report["not_verified_count"] != 0 or len(rpc_by_range) != 4
        or any(row["status"] != "verified" or not all(row["checks"].values()) for row in rpc_report["checks"])
    ):
        raise ValueError("M2-02 independent RPC spot-check does not match its 4/4 summary")

    plan_hash = audit["provenance"]["pilot_job_plan_sha256"]
    range_results, quality_rows = [], []
    for item in audit["ranges"]:
        relative_dir = Path(
            f"research/solana/data/derived/j1_ranges/plan={plan_hash}/"
            f"stratum={item['stratum']}/epoch={item['epoch']}/range={item['range_id']}"
        )
        range_dir = REPO_ROOT / relative_dir
        j1_manifest_path, manifest_path, qc_path = (
            range_dir / "j1_range_manifest.json", range_dir / "manifest.json", range_dir / "qc.json"
        )
        j1_manifest, qc = read_json(j1_manifest_path), read_json(qc_path)
        source_config = solana_root / j1_manifest["source_config"]
        if (
            sha256_file(j1_manifest_path) != item["j1_range_manifest_sha256"]
            or sha256_file(manifest_path) != j1_manifest["run_pilot_manifest_sha256"]
            or sha256_file(qc_path) != j1_manifest["run_pilot_qc_sha256"]
            or sha256_file(source_config) != j1_manifest["source_config_sha256"]
        ):
            raise ValueError(f"M2-02 manifest, QC, or source-config checksum mismatch: {relative_dir}")
        if (
            j1_manifest["status"] != "done" or int(j1_manifest["epoch"]) != int(item["epoch"])
            or j1_manifest["range_id"] != item["range_id"]
            or j1_manifest["plan_sha256"] != plan_hash
            or int(j1_manifest["start_slot"]) != int(item["start_slot"])
            or int(j1_manifest["end_slot_exclusive"]) != int(item["end_slot_exclusive"])
            or qc["status"] != "complete" or int(qc["slot_count_requested"]) != int(item["requested_slots"])
            or int(qc["slot_count_processed"]) != int(item["requested_slots"])
            or int(qc["transaction_count"]) != int(item["transaction_rows"])
            or int(qc["instruction_count"]) != int(item["instruction_rows"])
            or int(qc["registered_pool_or_curve_instruction_count"]) != int(item["swap_candidate_rows"])
            or int(qc["parse_or_qc_error_count"]) != int(item["error_rows"])
            or qc["slots_index_getBlocks_match"] is not True or qc["car_header_and_root_valid"] is not True
            or qc["parquet_files_re_readable"] is not True or qc["signature_unique"] is not True
        ):
            raise ValueError(f"M2-02 range summary, manifest, and QC disagree: {relative_dir}")
        parquet_checks = verify_parquet_set(range_dir, item["parquet"])
        slot_counts = item["slot_status_counts"]
        actual_slot_counts = {
            "present": int(qc["present_block_count"]), "skipped": int(qc["skipped_slot_count"]),
            "fetch_error": int(qc["fetch_error_count"]),
        }
        if {key: value for key, value in actual_slot_counts.items() if value} != slot_counts:
            raise ValueError(f"M2-02 slot status counts disagree: {relative_dir}")

        rpc_row = rpc_by_range.get(item["range_id"])
        row = make_quality_row(
            dataset_role="M2-02 Tier-B boundary buffer pilot" if item["is_buffer"] else "M2-02 Tier-B sampled pilot",
            epoch=int(item["epoch"]), start=int(item["start_slot"]), end_exclusive=int(item["end_slot_exclusive"]),
            requested=int(item["requested_slots"]), processed=int(qc["slot_count_processed"]),
            present=int(qc["present_block_count"]), skipped=int(qc["skipped_slot_count"]),
            fetch_errors=int(qc["fetch_error_count"]), transactions=int(qc["transaction_count"]),
            instructions=int(qc["instruction_count"]), candidates=int(qc["registered_pool_or_curve_instruction_count"]),
            decoded_swaps=int(qc["decoded_swap_count"]), decode_status_counts=qc["decode_status_counts"],
            parse_errors=int(qc["parse_or_qc_error_count"]), duplicate_signatures=int(qc["duplicate_signature_count"]),
            index_matches=bool(qc["slots_index_getBlocks_match"]), parquet_files=len(parquet_checks),
            rpc_samples_passed=int(rpc_row is not None and rpc_row["status"] == "verified"),
            cohort_id=str(item["cohort_id"]), cluster_id=str(item["cluster_id"]),
            is_buffer=bool(item["is_buffer"]), sampling_probability=item["sampling_probability"], range_id=str(item["range_id"]),
            manifest_digest_matches=True,
        )
        range_results.append({
            "range_id": item["range_id"], "epoch": int(item["epoch"]), "stratum": item["stratum"],
            "cluster_id": item["cluster_id"], "cohort_id": item["cohort_id"], "is_buffer": bool(item["is_buffer"]),
            "slot_range": {"start_inclusive": int(item["start_slot"]), "end_exclusive": int(item["end_slot_exclusive"])},
            "requested_slots": int(item["requested_slots"]), "slot_status_counts": actual_slot_counts,
            "quality": row,
            "source_artifacts": {
                "j1_range_manifest": record_source(j1_manifest_path), "run_manifest": record_source(manifest_path),
                "qc": record_source(qc_path), "source_config": record_source(source_config), "parquet_checks": parquet_checks,
            },
        })
        quality_rows.append(row)

    coverage = audit["pilot_coverage"]
    observed_totals = {
        "range_count": len(range_results), "planned_slots": sum(row["requested_slots"] for row in quality_rows),
        "processed_slots": sum(row["processed_slots"] for row in quality_rows),
        "present_blocks": sum(row["present_blocks"] for row in quality_rows),
        "skipped_slots": sum(row["skipped_slots"] for row in quality_rows),
        "fetch_error_slots": sum(row["fetch_errors"] for row in quality_rows),
        "transactions": sum(row["transactions"] for row in quality_rows),
        "instructions": sum(row["instructions"] for row in quality_rows),
        "swap_candidates": sum(row["registered_pool_or_curve_candidates"] for row in quality_rows),
        "errors": sum(row["parse_or_qc_errors"] for row in quality_rows),
        "sample_clusters": sum(not row["is_buffer"] for row in quality_rows),
        "boundary_buffer_clusters": sum(bool(row["is_buffer"]) for row in quality_rows),
        "parquet_files": sum(row["parquet_files_verified"] for row in quality_rows),
    }
    expected_totals = {
        "range_count": 12, "planned_slots": int(coverage["planned_slots"]), "processed_slots": int(coverage["processed_slots"]),
        "present_blocks": int(coverage["present_blocks"]), "skipped_slots": int(coverage["skipped_slots"]),
        "fetch_error_slots": int(coverage["fetch_error_slots"]), "transactions": int(coverage["transactions"]),
        "instructions": int(coverage["instructions"]), "swap_candidates": int(coverage["swap_candidates"]),
        "errors": int(coverage["errors"]), "sample_clusters": int(coverage["sample_clusters"]),
        "boundary_buffer_clusters": int(coverage["boundary_buffer_clusters"]), "parquet_files": 60,
    }
    if audit["status"] != "PASS" or audit["validation_errors"] or observed_totals != expected_totals:
        raise ValueError(f"M2-02 Tier-B pilot ranges disagree with aggregate report: {observed_totals}")
    return {
        "audit_report": record_source(audit_path),
        "provenance_checks": provenance_checks,
        "rpc_crosscheck": {"report": record_source(rpc_path), "sample_cluster_count": rpc_report["sample_cluster_count"],
                           "verified_block_count": rpc_report["verified_block_count"], "mismatch_count": rpc_report["mismatch_count"],
                           "not_verified_count": rpc_report["not_verified_count"]},
        "coverage": coverage, "observed_totals": observed_totals,
        "unit_count": len(audit["units"]), "units_all_done": all(unit["status"] == "done" for unit in audit["units"]),
        "full_40_epoch_tier_b_sample_complete": False, "ranges": range_results, "quality_rows": quality_rows,
    }


def inspect_m2_04_acceptance_audit() -> dict[str, Any]:
    audit_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-04/m2-04-acceptance-audit-20261114.json"
    audit = read_json(audit_path)
    integrity = verify_report_sidecar(audit_path)
    data_path = REPO_ROOT / audit["inputs"]["validator_epoch_table"]
    source_report_path = REPO_ROOT / audit["inputs"]["source_report"]
    if (
        audit["decision"]["audit_status"] != "PASS"
        or audit["checks"]["row_count_matches_source_report"] is not True
        or audit["checks"]["uniform_accounts_per_epoch"] is not True
        or audit["checks"]["status_counts_match_source_report"] is not True
        or audit["checks"]["status_code_mapping_violations"] != 0
        or audit["checks"]["confidence_mapping_violations"] != 0
        or audit["checks"]["rows_missing_source"] != 0
        or sha256_file(data_path) != audit["inputs"]["validator_epoch_table_sha256"]
        or sha256_file(source_report_path) != audit["inputs"]["source_report_sha256"]
        or audit["decision"]["m4_did_ready"] is not False
    ):
        raise ValueError("M2-04 acceptance report or its local source hashes are invalid")
    return {"audit_report": integrity, "local_identity_table": record_source(data_path),
            "local_source_report": record_source(source_report_path), "decision": audit["decision"],
            "coverage": audit["bam_status"], "frame": audit["frame"]}


def inspect_stage_gates(
    m1_pilot: dict[str, Any], leaders: list[dict[str, Any]],
    m2_04_current: dict[str, Any], m2_04_program: dict[str, Any],
    m2_03_crosscheck: dict[str, Any], m2_01_pilot: dict[str, Any],
    m2_01_boundary_pilot: dict[str, Any], m2_02_pilot: dict[str, Any], m2_04_acceptance: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    m2_01_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-01/source-preflight-20261113.json"
    m2_01_gate_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-01/capacity-recheck-20261114.json"
    m2_01_collection_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-20261113.json"
    m2_02_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json"
    m2_02_audit_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-02/tier-b-pilot-audit-20261114.json"
    m2_02_rpc_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-02/tier-b-pilot-rpc-crosscheck-20261114.json"
    m2_05_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-05/smoke-rerun-20261113.json"
    m2_01, m2_02, m2_05 = (read_json(path) for path in (m2_01_path, m2_02_path, m2_05_path))
    m2_01_gate = read_json(m2_01_gate_path)
    m2_05_integrity = verify_report_sidecar(m2_05_path)
    tier_a_preflight_passed = sum(
        row["car_metadata_and_header_check"]["status"] == "passed"
        and row["slot_index"]["status"] == "format_and_range_validated"
        for row in m2_01["results"]
    )
    measured_min_car = min(int(row["car_metadata_and_header_check"]["car_size_bytes_observed"]) for row in m2_01["results"])
    reported_min_car = int(m2_01_gate["smallest_candidate_car"]["http_content_length_bytes_from_existing_preflight"])
    if (
        m2_01_gate["gates"]["full_epoch_local_ingest"] != "NO_GO"
        or m2_01_gate["gates"]["data_transfer_or_hpc_job_submitted"] is not False
        or reported_min_car != measured_min_car
        or m2_01_pilot["full_epoch_tier_a_complete"] is not False
    ):
        raise ValueError("M2-01 capacity gate, source preflight, and bounded pilot evidence disagree")
    if (
        m2_05.get("status") != "passed" or m2_05.get("synthetic_only") is not True
        or m2_05.get("external_rpc_calls") != 0 or m2_05.get("slurm_jobs_submitted") != 0
        or m2_05.get("checks", {}).get("source_index_bounds_preserved") is not True
        or m2_02_pilot["unit_count"] != 8 or not m2_02_pilot["units_all_done"]
    ):
        raise ValueError("M2-05 smoke or real local worker integration is incomplete")

    tier_b_preflight = m2_02["source_preflight"]
    tier_a_qc = m2_01_pilot["quality_control"]
    tier_a_boundary_qc = m2_01_boundary_pilot["quality_row"]
    tier_b = m2_02_pilot["observed_totals"]
    stage_rows = [
        {
            "stage": "M2-01 Tier A",
            "quality_state": "bounded_pilot_qc_passed_manifest_digest_warning_full_epoch_pending" if not m2_01_pilot["manifest_hash_check"]["matches"] else "bounded_pilot_qc_passed_full_epoch_pending",
            "evidence": f"{tier_a_preflight_passed}/{len(m2_01['results'])} source preflights; a 256-slot Alpenglow pilot ({tier_a_qc['present_blocks_fetched']} blocks) and a 128-slot e1020 engineering pilot ({tier_a_boundary_qc['present_blocks']} blocks); 10 Parquet files verified across both ranges; full-epoch local gate NO_GO",
            "block_data_ranges_collected": 2, "parquet_files": len(m2_01_pilot["parquet_checks"]) + len(m2_01_boundary_pilot["runs"][0]["parquet_checks"]),
            "limitation": "Two bounded engineering/pilot ranges only; e1020 proposal is not an approved causal window; zero full-epoch Tier-A ranges; S-01/S-05 open; the earlier summary manifest SHA discrepancy is reconciled by its separate erratum",
        },
        {
            "stage": "M2-02 Tier B", "quality_state": "bounded_12_range_pilot_qc_passed_full_sample_pending",
            "evidence": f"{tier_b_preflight['passed_epoch_count']}/{tier_b_preflight['candidate_epoch_count']} source preflights; {tier_b['range_count']} pilot ranges / {tier_b['planned_slots']} positions, {tier_b['present_blocks']} present, {tier_b['skipped_slots']} source-index skips, 0 fetch errors; {tier_b['parquet_files']} Parquets verified; independent RPC {m2_02_pilot['rpc_crosscheck']['verified_block_count']}/4",
            "block_data_ranges_collected": tier_b["range_count"], "parquet_files": tier_b["parquet_files"],
            "limitation": "4 sample clusters plus 8 buffers; not the full 40-epoch / 73,185-window Tier-B dataset; S-01/S-05 open",
        },
        {
            "stage": "M2-03 leader schedule", "quality_state": "pilot_parquet_verified",
            "evidence": f"{len(leaders)} epochs; {sum(row['scheduled_slots'] for row in leaders):,} leader-slot rows; external producer sample {m2_03_crosscheck['matched_n']}/{m2_03_crosscheck['sampled_n']} identities; e1064 block-count delta {m2_03_crosscheck['epochs'][-1]['api_minus_old_faithful_in_epoch_block_slots']}",
            "block_data_ranges_collected": 0, "parquet_files": sum(len(row["artifacts"]) for row in leaders),
            "limitation": "Leader assignment/archive presence only; e1020/e1024 unresolved and no transaction/swap coverage",
        },
        {
            "stage": "M2-04 validator history", "quality_state": "source_coverage_audit_passed_did_not_ready",
            "evidence": f"{m2_04_acceptance['frame']['row_count']:,} validator-epoch rows; {m2_04_acceptance['coverage']['observed_n']:,} observed ({m2_04_acceptance['coverage']['observed_rate']:.2%}); acceptance audit PASS",
            "block_data_ranges_collected": 0, "parquet_files": 0,
            "limitation": "RQ2 lacks complete adoption history; no network-wide adoption date or eligible M4 DiD cohort",
        },
        {
            "stage": "M2-05 J1 worker", "quality_state": "synthetic_smoke_and_real_local_integration_verified",
            "evidence": f"synthetic smoke {m2_05['status']}; local worker completed {m2_02_pilot['unit_count']} units / {tier_b['range_count']} pilot ranges / {tier_b['parquet_files']} Parquets; no Slurm job",
            "block_data_ranges_collected": 0, "parquet_files": 0,
            "limitation": "Local bounded integration only; not HPC array execution or full approved Tier-B collection",
        },
        {
            "stage": "M1-03 2,000-slot pilot", "quality_state": "pilot_qc_passed_baseline_only",
            "evidence": f"{m1_pilot['qc']['slot_count_processed']:,} slots; {m1_pilot['qc']['decoded_swap_count']:,} decoded CPMM swaps",
            "block_data_ranges_collected": 1, "parquet_files": len(m1_pilot["parquet_current_integrity_checks"]),
            "limitation": "M1 feasibility pilot, not a sampled Tier-A/Tier-B research epoch",
        },
    ]
    source_files = [record_source(path) for path in (
        m2_01_path, m2_01_gate_path, m2_01_collection_path, m2_02_path, m2_02_audit_path, m2_02_rpc_path, m2_05_path
    )]
    return stage_rows, {
        "m2_01": m2_01,
        "m2_01_capacity_gate": {"report": record_source(m2_01_gate_path), "measurement": m2_01_gate},
        "m2_01_bounded_pilot": m2_01_pilot,
        "m2_02": m2_02,
        "m2_02_tier_b_pilot": m2_02_pilot,
        "m2_05": {"report": m2_05_integrity, "smoke": m2_05},
        "m2_04_acceptance": m2_04_acceptance,
        "evidence_files": source_files,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="research/solana/pipeline/evidence/m2-06")
    parser.add_argument("--run-label", help="Append a lowercase slug to output names instead of replacing an earlier same-day report")
    args = parser.parse_args()
    if args.run_label and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.run_label):
        raise SystemExit("--run-label must be a lowercase alphanumeric slug separated by single hyphens")
    global REPO_ROOT
    REPO_ROOT = Path(__file__).resolve().parents[3]

    m1_pilot, pilot_qc = inspect_m1_pilot()
    leaders, m2_03_source = inspect_m2_03_leaders()
    supplementary_source_probes = inspect_supplementary_source_probes()
    evidence_m2_04 = REPO_ROOT / "research/solana/pipeline/evidence/m2-04"
    m2_04_current_path = evidence_m2_04 / "m2-04-summary-20261113.json"
    m2_04_program_path = evidence_m2_04 / "m2-04-program-panel-summary-20261113.json"
    m2_04_current, m2_04_current_checks = verify_m2_04_panel(m2_04_current_path)
    m2_04_program, m2_04_program_checks = verify_m2_04_panel(m2_04_program_path)
    m2_01_pilot = inspect_m2_01_bounded_pilot()
    m2_02_pilot = inspect_m2_02_tier_b_pilot()
    m2_04_acceptance = inspect_m2_04_acceptance_audit()

    comparison_path = evidence_m2_04 / "m2-04-program-panel-comparison-20261113.json"
    comparison = read_json(comparison_path)
    expected_comparison_hash = comparison_path.with_suffix(".sha256").read_text(encoding="ascii").split()[0]
    if sha256_file(comparison_path) != expected_comparison_hash:
        raise ValueError("M2-04 panel comparison checksum mismatch")
    current_raw_path = REPO_ROOT / "research/solana" / m2_04_current["integrity"]["raw_report_path_ignored_by_git"]
    program_raw_path = REPO_ROOT / "research/solana" / m2_04_program["integrity"]["raw_report_path_ignored_by_git"]
    current_derived_path = REPO_ROOT / "research/solana/data/derived/m2-04" / current_raw_path.parent.name / "validator_epoch_bam.csv.gz"
    program_derived_path = REPO_ROOT / "research/solana/data/derived/m2-04" / program_raw_path.parent.name / "validator_epoch_bam.csv.gz"
    actual_comparison = compare_panels(current_derived_path, program_derived_path)
    if actual_comparison["sources"] != comparison["sources"] or actual_comparison["comparison"] != comparison["comparison"]:
        raise ValueError("M2-04 saved panel comparison differs from the current identity-level CSVs")

    leader_crosscheck_path = REPO_ROOT / "research/solana/pipeline/evidence/m2-03/leader-crosscheck-20261113.json"
    leader_crosscheck_sidecar = leader_crosscheck_path.with_suffix(".sha256")
    leader_crosscheck = read_json(leader_crosscheck_path)
    if sha256_file(leader_crosscheck_path) != leader_crosscheck_sidecar.read_text(encoding="ascii").split()[0]:
        raise ValueError("M2-03 producer cross-check checksum mismatch")
    leader_crosscheck_epochs = []
    for epoch in leader_crosscheck["epochs"]:
        sampled_rows = epoch["comparison_rows"]
        leader_crosscheck_epochs.append({
            "epoch": epoch["epoch"],
            "sampled_producer_rows": len(sampled_rows),
            "matched_identities": sum(bool(row.get("match")) for row in sampled_rows),
            "identity_mismatches": sum(not bool(row.get("match")) for row in sampled_rows),
            "api_total_blocks": epoch["block_count_crosscheck"]["api_total_blocks"],
            "old_faithful_in_epoch_block_slots": epoch["block_count_crosscheck"]["inside_epoch_block_slots"],
            "api_minus_old_faithful_in_epoch_block_slots": epoch["block_count_crosscheck"]["api_minus_old_faithful_in_epoch_block_slots"],
        })
    leader_crosscheck_summary = {
        "source": record_source(leader_crosscheck_path),
        "sampled_n": sum(row["sampled_producer_rows"] for row in leader_crosscheck_epochs),
        "matched_n": sum(row["matched_identities"] for row in leader_crosscheck_epochs),
        "mismatched_n": sum(row["identity_mismatches"] for row in leader_crosscheck_epochs),
        "epochs": leader_crosscheck_epochs,
    }

    m2_01_boundary_pilot = inspect_m2_01_boundary_pilot()
    stage_rows, remaining_sources = inspect_stage_gates(
        m1_pilot, leaders, m2_04_current, m2_04_program, leader_crosscheck_summary,
        m2_01_pilot, m2_01_boundary_pilot, m2_02_pilot, m2_04_acceptance,
    )
    quality_rows = [
        make_quality_row(
            dataset_role="M1-03 pilot baseline (not M2 Tier A/B)", epoch=int(pilot_qc["epoch"]),
            start=int(pilot_qc["slot_start_inclusive"]), end_exclusive=int(pilot_qc["slot_end_inclusive"]) + 1,
            requested=int(pilot_qc["slot_count_requested"]), processed=int(pilot_qc["slot_count_processed"]),
            present=int(pilot_qc["present_block_count"]), skipped=int(pilot_qc["skipped_slot_count"]),
            fetch_errors=int(pilot_qc["fetch_error_count"]), transactions=int(pilot_qc["transaction_count"]),
            instructions=int(pilot_qc["instruction_count"]),
            candidates=int(pilot_qc["registered_pool_or_curve_instruction_count"]),
            decoded_swaps=int(pilot_qc["decoded_swap_count"]), decode_status_counts=pilot_qc["decode_status_counts"],
            parse_errors=int(pilot_qc["parse_or_qc_error_count"]),
            duplicate_signatures=int(pilot_qc["duplicate_signature_count"]),
            index_matches=bool(pilot_qc["slots_index_getBlocks_match"]),
            parquet_files=len(m1_pilot["parquet_current_integrity_checks"]),
            rpc_samples_passed=int(m1_pilot["independent_rpc_sample"]["samples_checked"]),
            cohort_id="m1-03-pipeline-baseline", range_id="459648000-459649999",
        ),
        m2_01_pilot["quality_row"],
        m2_01_boundary_pilot["quality_row"],
        *m2_02_pilot["quality_rows"],
    ]
    for quality_row in quality_rows:
        quality_row.setdefault("effective_manifest_digest_matches", quality_row.get("manifest_digest_matches"))
        quality_row.setdefault("manifest_digest_erratum_verified", False)
    report = {
        "schema_version": "solanamev.m2_06.data_quality_report.v2",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "assessment": "partial_bounded_pilots_qc_with_manifest_digest_erratum_verified_full_tier_a_b_and_dune_pending",
        "scope": "Offline QC of the M1 baseline, one bounded M2-01 range, 12 bounded M2-02 ranges, M2-03 leader outputs, M2-04 validator history, and source probes. Full Tier-A/Tier-B samples and Dune comparison are not complete.",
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
        "quality_by_range_manifest": {
            "row_count": len(quality_rows),
            "rows": quality_rows,
            "interpretation": "Includes one M1 pipeline baseline, one bounded M2-01 pilot, four M2-02 sampled clusters, and eight adjacent M2-02 buffers. The rows are not a full Tier-A/Tier-B dataset or network-coverage estimate.",
        },
        "m2_01_bounded_pilot_qc": m2_01_pilot,
        "m2_01_boundary_pilot_qc": m2_01_boundary_pilot,
        "m2_02_tier_b_pilot_qc": m2_02_pilot,
        "m2_03_leader_schedule_qc": leaders,
        "m2_03_external_producer_crosscheck": leader_crosscheck_summary,
        "m2_04_validator_history_qc": {
            "epochs": m2_04_current["scope"]["epoch_end_exclusive"] - m2_04_current["scope"]["epoch_start_inclusive"],
            "current_vote_accounts_panel": {
                "panel_n": m2_04_current["panel"]["total_n"],
                "bam_status_observed_rate": m2_04_current["coverage"]["status_observed_rate"],
                "client_observed_rate": m2_04_current["coverage"]["client_observed_rate"],
                "fully_observed_validator_n": m2_04_current["treatment_panel_summary"]["fully_observed_across_window_validator_n"],
                "epoch_854": m2_04_current_checks["epoch_854"],
            },
            "validator_history_program_panel": {
                "panel_n": m2_04_program["panel"]["total_n"],
                "bam_status_observed_rate": m2_04_program["coverage"]["status_observed_rate"],
                "client_observed_rate": m2_04_program["coverage"]["client_observed_rate"],
                "fully_observed_validator_n": m2_04_program["treatment_panel_summary"]["fully_observed_across_window_validator_n"],
                "epoch_854": m2_04_program_checks["epoch_854"],
                "first_epoch_with_observed_bam_status": m2_04_program_checks["first_epoch_with_observed_bam_status"],
                "m2_02_selected_epoch_status_observed_rate": m2_04_program["m2_02_selected_epoch_coverage"]["bam_status_observed_rate"],
            },
            "panel_overlap_comparison": comparison["comparison"],
            "eligible_for_m4_did": False,
            "source_coverage_acceptance_audit": m2_04_acceptance,
        },
        "stage_gate_table": stage_rows,
        "m2_block_data_qc": {
            "tier_a_full_epoch_ranges": 0,
            "tier_a_full_epoch_parquet_files": 0,
            "tier_a_bounded_pilot_ranges": 2,
            "tier_a_bounded_pilot_parquet_files": len(m2_01_pilot["parquet_checks"]) + len(m2_01_boundary_pilot["runs"][0]["parquet_checks"]),
            "tier_b_full_sample_ranges": 0,
            "tier_b_full_sample_parquet_files": 0,
            "tier_b_bounded_pilot_ranges": m2_02_pilot["observed_totals"]["range_count"],
            "tier_b_bounded_pilot_parquet_files": m2_02_pilot["observed_totals"]["parquet_files"],
            "bounded_m2_pilot_ranges_qc_checked": 2 + m2_02_pilot["observed_totals"]["range_count"],
            "bounded_m2_pilot_parquet_hash_row_counts_verified": len(m2_01_pilot["parquet_checks"]) + len(m2_01_boundary_pilot["runs"][0]["parquet_checks"]) + m2_02_pilot["observed_totals"]["parquet_files"],
            "m2_01_manifest_digest_mismatches": int(not m2_01_pilot["manifest_hash_check"]["matches"]),
            "m2_01_manifest_digest_errata_verified": int(m2_01_pilot["manifest_hash_check"]["erratum_verified"]),
            "m2_01_unresolved_manifest_digest_mismatches": int(not m2_01_pilot["manifest_hash_check"]["effective_corrected_digest_matches"]),
            "dex_program_pool_coverage": "not_assessed; registered instruction candidates are not a pool/DEX coverage denominator",
            "dune_comparison_available": False,
            "status": "bounded_pilots_checked_m2_01_manifest_erratum_verified_full_sample_and_dune_pending",
        },
        "verification": {
            "m1_pilot": m1_pilot,
            "m2_03_source_report": m2_03_source,
            "supplementary_source_probes": supplementary_source_probes,
            "m2_01_m2_02_m2_05_sources": remaining_sources["evidence_files"],
            "m2_03_external_producer_crosscheck": leader_crosscheck_summary["source"],
            "m2_04_current_panel_checks": m2_04_current_checks,
            "m2_04_program_panel_checks": m2_04_program_checks,
            "m2_04_acceptance_audit": m2_04_acceptance["audit_report"],
            "m2_04_panel_comparison": {
                "report": record_source(comparison_path),
                "recomputed_metrics_match_report": True,
                "metrics": comparison["comparison"],
            },
        },
        "interpretation_limits": [
            "M1's 2,000-slot sample is a pipeline feasibility pilot and is not an M2 Tier-A/Tier-B research sample.",
            "M2-01 has one 256-slot Alpenglow pilot and one 128-slot e1020 engineering pilot; M2-02 has 12 pilot ranges. These are not the full Tier-A/Tier-B research dataset, and the e1020 window is not S-01 approved.",
            "The original M2-01 bounded-pilot summary's manifest SHA-256 mismatch is preserved and reconciled by a separate checksummed erratum; the saved manifest, QC, audit report, and all five Parquet hashes/row counts agree.",
            "M2-03 leader schedule Parquet describes scheduled leaders and archive-slot presence, not transaction completeness or swap coverage.",
            "The bounded M2 pilot decoder records candidate and decode counts, but DEX/pool coverage against a complete program universe is not measured.",
            "M2-04 current and ValidatorHistory program-account panels are not a complete historical validator universe; sparse/unset BAM status cannot establish adoption cohorts.",
            "Dune is view-only and no Dune query result/export exists; no Dune discrepancy is measured here.",
            "S-01 treatment-window/design approval and S-05 HPC capacity remain open; no broad Tier-A/Tier-B ingestion or Slurm job was started.",
        ],
    }

    output_dir = (REPO_ROOT / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    label_suffix = f"-{args.run_label}" if args.run_label else ""
    json_name = f"m2-06-data-quality-{date_tag}{label_suffix}.json"
    csv_name = f"m2-06-quality-by-range-{date_tag}{label_suffix}.csv"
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
        "cohort_id", "cluster_id", "is_buffer", "sampling_probability", "range_id", "manifest_digest_matches",
        "effective_manifest_digest_matches", "manifest_digest_erratum_verified",
    ]
    csv_tmp = output_dir / (csv_name + ".tmp")
    with csv_tmp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(quality_rows)
    os.replace(csv_tmp, output_dir / csv_name)
    csv_hash = sha256_file(output_dir / csv_name)
    (output_dir / f"{csv_name}.sha256").write_text(f"{csv_hash}  {csv_name}\n", encoding="ascii")
    print(json.dumps({
        "assessment": report["assessment"], "json": json_name, "json_sha256": json_hash,
        "csv": csv_name, "csv_sha256": csv_hash, "quality_by_range_rows": len(quality_rows),
        "m1_parquet_verified": len(m1_pilot["parquet_current_integrity_checks"]),
        "m2_01_bounded_pilot_parquet_verified": len(m2_01_pilot["parquet_checks"]),
        "m2_01_boundary_pilot_parquet_verified": len(m2_01_boundary_pilot["runs"][0]["parquet_checks"]),
        "m2_02_tier_b_pilot_parquet_verified": m2_02_pilot["observed_totals"]["parquet_files"],
        "m2_01_manifest_digest_matches": m2_01_pilot["manifest_hash_check"]["matches"],
        "m2_01_manifest_digest_erratum_verified": m2_01_pilot["manifest_hash_check"]["erratum_verified"],
        "m2_full_tier_a_b_parquet": 0,
    }, indent=2))
    return 0


REPO_ROOT = Path(__file__).resolve().parents[3]


if __name__ == "__main__":
    raise SystemExit(main())
