#!/usr/bin/env python3
"""Build compact, fail-closed audits for the remaining M5 and compute keys."""

from __future__ import annotations

import hashlib
import json
import struct
import csv
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[5]
EVIDENCE = Path(__file__).resolve().parent
M5_RESULT = ROOT / "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json"
M5_AUDIT = ROOT / "research/solana/validation/evidence/overnight-closure-20261208/m5_v310_ingestion_audit.json"
M5_BUNDLE = ROOT / "research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m5_graph_bundle.json.gz"
M3_BATCH_SUMMARY = ROOT / "research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3-batch-summary.json"
M5_INGEST = ROOT / "research/solana/jobs/ingest_m5_v310_results.py"
M5_TRAINER = ROOT / "research/solana/jobs/kaggle/m5_gpu_trainer.py"
STEP2_RUNNER = ROOT / "research/solana/jobs/run_step2_full_hpc.py"
STEP2_SBATCH = ROOT / "research/solana/jobs/run_step2_full_hpc.sbatch"
OUTPUT_SAFETY = ROOT / "research/solana/jobs/output_safety.py"
PAPER_EVAL = Path("E:/BlockChain/Slot_by_Slot__Solana_MEV_extracted/sections/06_eval.tex")
RESULTS = ROOT / "research/solana/data/results"
LAUNCHPAD_DIR = ROOT / "research/solana/data/real_hpc_step2_full/launchpad_out"
LAUNCH_REPORT = LAUNCHPAD_DIR / "launch-first-slot-report.json"
LAUNCH_PANEL_SOURCE = ROOT / "research/solana/data/real_hpc_step2_full/hourly_panel_546.jsonl"
LAUNCH_MERGED_PANEL = LAUNCHPAD_DIR / "hourly-panel-with-first-slot.jsonl"
LAUNCH_HOURLY_CSV = LAUNCHPAD_DIR / "launch-first-slot-hourly.csv"
LAUNCH_COVERAGE = ROOT / "research/solana/data/real_hpc_step2_full/launch_coverage_manifest.json"
STEP4_RESULTS = RESULTS / "step4_causal_real.jsonl"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_record(path: Path, *, repo_relative: bool = True) -> dict[str, Any]:
    if not path.is_file():
        return {"path": path.as_posix(), "exists": False, "sha256": None}
    try:
        display = path.resolve().relative_to(ROOT).as_posix() if repo_relative else path.as_posix()
    except ValueError:
        display = path.as_posix()
    return {"path": display, "exists": True, "bytes": path.stat().st_size, "sha256": sha256(path)}


def write_json(path: Path, payload: dict[str, Any]) -> str:
    raw = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return digest


def verified_sidecar(path: Path) -> str:
    digest = sha256(path)
    sidecar = path.with_name(path.name + ".sha256")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if not parts or parts[0] != digest:
        raise ValueError(f"sidecar mismatch for {path}")
    return digest


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8-sig") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"expected JSON object at {path}:{line_no}")
                rows.append(row)
    return rows


def build_launchpad_snipe_audit() -> dict[str, Any]:
    report_sha = verified_sidecar(LAUNCH_REPORT)
    panel_input_sha = verified_sidecar(LAUNCH_PANEL_SOURCE)
    merged_sha = verified_sidecar(LAUNCH_MERGED_PANEL)
    hourly_sha = verified_sidecar(LAUNCH_HOURLY_CSV)
    coverage_sha = verified_sidecar(LAUNCH_COVERAGE)
    report = json.loads(LAUNCH_REPORT.read_text(encoding="utf-8"))
    coverage = json.loads(LAUNCH_COVERAGE.read_text(encoding="utf-8"))
    if report.get("hourly_panel_sha256") != panel_input_sha or report.get("merged_panel_sha256") != merged_sha:
        raise ValueError("launchpad report panel hash does not match local verified JSONL")
    if not coverage.get("coverage_complete") or not coverage.get("hourly_panel_coverage_complete"):
        raise ValueError("launchpad or hourly panel coverage is not explicitly complete")
    if report.get("inputs", {}).get("coverage_manifest_sha256") != coverage_sha:
        raise ValueError("launchpad report coverage manifest SHA mismatch")

    source_rows = read_jsonl(LAUNCH_PANEL_SOURCE)
    merged_rows = read_jsonl(LAUNCH_MERGED_PANEL)
    if len(source_rows) != 2426 or len(merged_rows) != 2426:
        raise ValueError("expected 2,426 source and merged hourly-panel rows")
    snipe_values = [row.get("snipe_first_slot_pct") for row in merged_rows if row.get("snipe_first_slot_pct") not in (None, "")]
    snipe_validators = {str(row.get("validator_id")) for row in merged_rows if row.get("snipe_first_slot_pct") not in (None, "")}
    if len(snipe_values) != 872 or len(snipe_validators) != 316 or not any(float(v) != 0 for v in snipe_values):
        raise ValueError("merged-panel snipe outcome counts do not match the reported estimator input gate")

    with LAUNCH_HOURLY_CSV.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    csv_nonzero = sum(float(row["snipe_first_slot_pct"]) != 0 for row in rows if row.get("snipe_first_slot_pct") not in (None, ""))
    if len(rows) != 872 or csv_nonzero != 11 or len({row["validator_id"] for row in rows}) != 316:
        raise ValueError("derived hourly CSV disagrees with 872 nonmissing rows / 316 clusters / 11 nonzero outcomes")

    estimator = report["snipe50_estimator"]
    outcome = estimator["estimator"]["outcomes"]["snipe_first_slot_pct"]
    ci = outcome["ci95"]
    half_width = (float(ci[1]) - float(ci[0])) / 2
    if estimator.get("status") != "ESTIMATED" or outcome.get("status") != "ESTIMATED" or abs(half_width - 0.78383) > 1e-12:
        raise ValueError("launchpad snipe estimator status or CI half-width failed validation")
    result_rows = {}
    for row in read_jsonl(STEP4_RESULTS):
        if row.get("key") in ("e2_snipe50_est", "e2_snipe50_ci"):
            result_rows[row["key"]] = row
    if set(result_rows) != {"e2_snipe50_est", "e2_snipe50_ci"}:
        raise ValueError("Step 4 result JSONL does not contain both snipe keys")
    if result_rows["e2_snipe50_est"]["value"] != "$+$0.73" or result_rows["e2_snipe50_ci"]["value"] != "0.78":
        raise ValueError("Step 4 result formatting does not match the checked estimator report")
    return {
        "schema_version": "solanamev.launchpad_snipe_result_audit.v1",
        "audit_tool": file_record(Path(__file__)),
        "status": "SOURCE_AND_DERIVED_COUNTS_VERIFIED_ESTIMATOR_NOT_RERUN",
        "source_panel": {**file_record(LAUNCH_PANEL_SOURCE), "sha256_sidecar_verified": True, "rows": len(source_rows)},
        "merged_panel": {**file_record(LAUNCH_MERGED_PANEL), "sha256_sidecar_verified": True, "rows": len(merged_rows)},
        "hourly_csv": {**file_record(LAUNCH_HOURLY_CSV), "sha256_sidecar_verified": True, "rows": len(rows), "nonzero_snipe_rows": csv_nonzero, "unique_validators": len({row["validator_id"] for row in rows})},
        "coverage_manifest": {**file_record(LAUNCH_COVERAGE), "sha256_sidecar_verified": True, "coverage_complete": True, "hourly_panel_coverage_complete": True},
        "report": {**file_record(LAUNCH_REPORT), "sha256_sidecar_verified": True, "report_sha256": report_sha},
        "estimator": {"status": estimator["status"], "n_rows": outcome["n_rows"], "validator_clusters": outcome["validator_clusters"], "estimate_per_50ms": outcome["estimate_per_50ms"], "ci95": ci, "recomputed_half_width": round(half_width, 6), "reported_half_width": estimator["paper_keys"]["e2_snipe50_ci"]},
        "result_rows": result_rows,
        "limitations": ["Full estimator was not rerun because this task prioritizes the specified Step 2, M5-baseline and cost closure; saved source and derived files, counts, source hashes, report hash and formatted result rows were independently checked."],
    }


def jsonl_key_records() -> dict[str, dict[str, str]]:
    keys: dict[str, dict[str, str]] = {}
    for path in sorted(RESULTS.glob("*.jsonl")):
        with path.open("r", encoding="utf-8-sig") as stream:
            for line_no, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                key = str(row.get("key", ""))
                if key.startswith("cost_"):
                    if key in keys:
                        raise ValueError(f"duplicate cost key {key} across result files")
                    keys[key] = {**row, "_file": path.resolve().relative_to(ROOT).as_posix(), "_line": str(line_no)}
    return keys


def build_fp_audit() -> dict[str, Any]:
    result_bytes = M5_RESULT.read_bytes()
    result = json.loads(result_bytes)
    audit = json.loads(M5_AUDIT.read_text(encoding="utf-8"))
    if hashlib.sha256(result_bytes).hexdigest() != audit.get("source_sha256"):
        raise ValueError("M5 result hash does not match its prior ingestion audit")
    if result.get("trainer_version") != "m5-j4-gpu-trainer-v3.1.0" or int(result.get("n_wallets", -1)) != 195560:
        raise ValueError("M5 source version or wallet count does not match audited run")
    summary = result.get("summary", [])
    if len(summary) != 28:
        raise ValueError(f"expected 28 model/split summaries, found {len(summary)}")
    models = sorted({str(row.get("model")) for row in summary})
    splits = sorted({str(row.get("split")) for row in summary})
    if len(models) != 7 or len(splits) != 4 or len({(row.get("model"), row.get("split")) for row in summary}) != 28:
        raise ValueError("M5 metrics do not form a unique 7x4 model/split matrix")
    m3_summary = json.loads(M3_BATCH_SUMMARY.read_text(encoding="utf-8"))
    m3_summary_sha = sha256(M3_BATCH_SUMMARY)
    sidecar_parts = M3_BATCH_SUMMARY.with_name(M3_BATCH_SUMMARY.name + ".sha256").read_text(encoding="ascii").split()
    if not sidecar_parts or sidecar_parts[0] != m3_summary_sha:
        raise ValueError("M3 batch-summary sidecar does not match its contents")
    exported = m3_summary.get("m5_graph_export", {})
    graph_count = int(exported.get("total_wallets", -1))
    if graph_count != int(result["n_wallets"]):
        raise ValueError("M3 graph summary wallet count does not match the trainer result")
    if int(exported.get("compressed_bytes", -1)) != M5_BUNDLE.stat().st_size:
        raise ValueError("M3 graph summary bundle byte count does not match local bundle")

    keys = [f"fp_{model}_{suffix}" for model in ("heur", "sandwatch") for suffix in ("in", "ood", "f1", "unseen")]
    reason_heur = (
        "BLOCKED: the paper states only a generic 'Heuristics' row and does not specify a deterministic feature rule, threshold, or calibration protocol; the committed trainer contains no heuristic classifier. Choosing one now would invent a baseline."
    )
    reason_sandwatch = (
        "BLOCKED: no SandWatch implementation, compatible model weights, or faithful reproduction protocol is present in the repository artifacts; GAT/R-GCN/other local models are not SandWatch and cannot be substituted."
    )
    bundle_hash = sha256(M5_BUNDLE)
    with M5_BUNDLE.open("rb") as stream:
        stream.seek(-4, 2)
        gzip_isize = struct.unpack("<I", stream.read(4))[0]
    metric_keys = sorted(row["key"] for row in (json.loads(line) for p in RESULTS.glob("step3_m5_real.jsonl") for line in p.read_text(encoding="utf-8-sig").splitlines() if line.strip()) if row["key"].startswith("fp_"))
    return {
        "schema_version": "solanamev.fp_baseline_audit.v1",
        "audit_tool": file_record(Path(__file__)),
        "scope": "remaining eight Step 3 baseline keys only; no training or bundle decompression performed",
        "status": "BLOCKED_BASELINE_SPECIFICATION_AND_IMPLEMENTATION_MISSING",
        "requested_keys": [{"key": key, "status": "UNMEASURED_BLOCKED", "reason": reason_heur if "heur" in key else reason_sandwatch} for key in keys],
        "verified_m5_run": {
            "trainer_version": result["trainer_version"], "reported_job_id": audit.get("reported_job_id"),
            "source_commit": audit.get("source_commit"), "device": result.get("cuda_name"),
            "n_wallets": result["n_wallets"], "model_count": len(models), "split_count": len(splits), "summary_rows": len(summary),
            "elapsed_seconds": result["compute_budget"]["elapsed_seconds"], "cost_fp_2g_h": result["compute_budget"]["cost_fp_gpu_h"],
            "peak_vram_mb": result["compute_budget"]["peak_vram_mb"], "host_ram_observed": False,
            "models": models, "splits": splits,
        },
        "already_mapped_fp_keys": metric_keys,
        "bundle": {**file_record(M5_BUNDLE), "gzip_isize_mod_2_32": gzip_isize,
                   "wallet_count_in_m3_graph_summary": graph_count,
                   "declared_wallet_count_matches_trainer": True,
                   "exact_input_binding_to_job_307834": "BLOCKED: result JSON and prior ingestion audit do not record the bundle SHA-256; matching wallet count does not prove byte-identical input."},
        "evidence_files": [file_record(path) for path in (M5_RESULT, M5_AUDIT, M5_INGEST, M5_TRAINER, M3_BATCH_SUMMARY, PAPER_EVAL)],
        "m3_batch_summary_sidecar_verified": True,
        "paper_reference": {"path": PAPER_EVAL.as_posix(), "table": "Table 4", "rows": ["Heuristics", "SandWatch-style GNN"], "limitations": "Paper row names alone do not specify a reproducible heuristic threshold or SandWatch model configuration."},
        "interpretation": "Do not create fp_heur_* or fp_sandwatch_* results. No proxy is relabeled as either baseline.",
    }


def build_cost_audit() -> dict[str, Any]:
    records = jsonl_key_records()
    expected_pending = {
        "cost_detect_h": "The 503.92-second Step 2 summary is an integrated run (sampling/filtering, extraction, Jito, loss valuation and launchpad analysis); no stage-specific decode/detect timer is recorded.",
        "cost_fetch_h": "No full Tier-A/B fetch wall-time measurement is isolated; the integrated Step 2 elapsed time is not a fetch-only runtime.",
        "cost_fp_1g_h": "No measured trainer run on H200 MIG 1g.18gb is present.",
        "cost_fp_cpu_h": "No measured CPU-only run of the same fingerprint training protocol is present; GPU runtime is not extrapolated.",
        "cost_graph_h": "No isolated temporal-graph construction runtime is recorded.",
        "cost_peak_ram": "No host-process peak RSS / RAM measurement is available; the 6,193.52 MB datum is GPU VRAM and is not host RAM.",
        "cost_total_days": "Full-study CPU wall-time is not measured, and multiple stage-specific costs are missing.",
        "cost_total_days_gpu": "Full-study mixed CPU/GPU wall-time is not measured, and multiple stage-specific costs are missing.",
    }
    sources = [
        ROOT / "research/solana/data/real_hpc_step2_full/step2_full_hpc_summary.json",
        ROOT / "research/solana/data/step245_real_out/step2_e1_closure.json",
        ROOT / "research/solana/data/step245_real_out/step4_causal_closure.json",
        ROOT / "research/solana/data/step245_real_out/step5_replay_closure.json",
        ROOT / "research/solana/data/real_hpc_tierb_bam/tierb_bam_timing.csv",
        STEP2_RUNNER,
        STEP2_SBATCH,
        OUTPUT_SAFETY,
        M5_RESULT,
        M5_AUDIT,
        RESULTS / "step3_m5_real.jsonl",
        ROOT / "research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m5_graph_bundle.json.gz",
        RESULTS / "step4_causal_real.jsonl",
        RESULTS / "step5_replay_real.jsonl",
    ]
    out: dict[str, Any] = {
        "schema_version": "solanamev.cost_ledger_audit.v1",
        "audit_tool": file_record(Path(__file__)),
        "scope": "all Table 4 compute keys; only eight pending keys are candidates for new ingestion",
        "status": "PARTIAL_MEASUREMENTS_WITH_UNRESOLVED_COST_CONFLICTS",
        "sources": [file_record(p) for p in sources],
        "keys": [],
    }
    for key, reason in expected_pending.items():
        out["keys"].append({"key": key, "status": "UNMEASURED_BLOCKED", "value": None, "reason": reason})
    out["keys"].extend([
        {"key": "cost_fp_2g_h", "status": "MEASURED_EXISTING", "value_hours": 7.94, "source_exact_hours": 7.9435, "reason": "M5 v3.1.0 result records elapsed 28,596.46 seconds on H200 MIG 2g.35gb; existing result row is formatted to 2 decimals."},
        {"key": "cost_causal_h", "status": "CONFLICT_UNRESOLVED", "existing_result_value_hours": 1.13, "closure_elapsed_seconds": 871.07, "closure_elapsed_hours": round(871.07 / 3600, 8), "reason": "The existing result and closure runtime do not agree; the closure may cover a different scope. Preserve both and do not ingest a replacement."},
        {"key": "cost_replay_h", "status": "CONFLICT_UNRESOLVED", "existing_result_value_hours": 0.2422, "closure_elapsed_seconds": 0.38, "closure_elapsed_hours": round(0.38 / 3600, 8), "reason": "The existing result and recorded replay closure runtime differ by orders of magnitude; run scope/provenance is not reconciled. Preserve both and do not overwrite."},
    ])
    summary = json.loads(sources[0].read_text(encoding="utf-8"))
    out["integrated_step2_timing"] = {
        "elapsed_seconds": summary.get("elapsed_seconds"), "clusters_processed": summary.get("clusters_processed"),
        "scope": "integrated closure; runner emits multiple subcommands; no per-stage timing fields",
    }
    out["measurement_rules"] = ["No extrapolation from cost_fp_2g_h to CPU or MIG 1g.", "GPU VRAM is not host RAM.", "Unmeasured totals remain null.", "Conflicting existing values are not overwritten."]
    return out


def main() -> int:
    fp_path = EVIDENCE / "fp_baseline_audit.json"
    cost_path = EVIDENCE / "cost_ledger_audit.json"
    launchpad_path = EVIDENCE / "launchpad_snipe_result_audit.json"
    fp_sha = write_json(fp_path, build_fp_audit())
    cost_sha = write_json(cost_path, build_cost_audit())
    launchpad_sha = write_json(launchpad_path, build_launchpad_snipe_audit())
    print(json.dumps({"fp_baseline_audit": {"path": fp_path.as_posix(), "sha256": fp_sha}, "cost_ledger_audit": {"path": cost_path.as_posix(), "sha256": cost_sha}, "launchpad_snipe_audit": {"path": launchpad_path.as_posix(), "sha256": launchpad_sha}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
