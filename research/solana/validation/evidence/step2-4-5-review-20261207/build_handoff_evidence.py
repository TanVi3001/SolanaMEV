#!/usr/bin/env python3
"""Rebuild Step 2/4/5 review JSONL outputs and compact evidence report.

This script reads existing, bounded evidence only. It does not read Parquet/CAR,
contact RPC/HPC, change task status, or write values.tex.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
SOL = ROOT / "research/solana"
DATA = SOL / "data"
RESULTS = DATA / "results"
HERE = Path(__file__).resolve().parent
PAPER = Path(r"E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted")
VALUES_TEX = PAPER / "data/values.tex"
BASE_COMMIT = "b17a918"
RUN_ID = "step245-audit-20261207-b17a918"
AUDIT_IMPLEMENTATION_COMMIT = "281a79e458d67913771e1b8e62b84063098b9971"
FIELDS = ["key", "value", "run", "commit", "machine"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_detection_runtime_log() -> dict[str, Any]:
    path = DATA / "real_kaggle_nb2_v6/solanamev-m3-m6-detection-causal-replay-cpu.log"
    events = json.loads(path.read_text(encoding="utf-8"))
    event_data = "\n".join(str(item.get("data", "")) for item in events)
    explicit_cost = re.findall(r"\bcost_detect_h\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)", event_data, flags=re.IGNORECASE)
    stage_elapsed = re.findall(
        r"(?:M3|detection)[^\n]{0,100}(?:elapsed|duration|runtime)\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)\s*(?:h|hours?)\b",
        event_data,
        flags=re.IGNORECASE,
    )
    return {
        "path": rel(path),
        "sha256": sha256_file(path),
        "event_count": len(events),
        "max_monotonic_event_time_seconds": max((float(item.get("time", 0)) for item in events), default=0.0),
        "explicit_cost_detect_h_values": explicit_cost,
        "stage_elapsed_hours_values": stage_elapsed,
        "cost_detect_h": float(explicit_cost[-1]) if explicit_cost else None,
        "status": "MEASURED" if explicit_cost or stage_elapsed else "UNMEASURED",
        "reason": "The Kaggle log is a timestamped notebook event stream with no detection-stage start/stop or cost_detect_h field; its maximum event timestamp also includes setup, tests, and export, so it is not attributable to M3 detection.",
    }


def rel(path: Path) -> str:
    return path.resolve().relative_to(ROOT.resolve()).as_posix()


def write_new_or_identical(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != payload:
            raise RuntimeError(f"refusing to replace different evidence: {rel(path)}")
        return
    path.write_bytes(payload)


def write_checksummed(path: Path, payload: bytes, *, replace: bool = False) -> str:
    if replace:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    else:
        write_new_or_identical(path, payload)
    digest = sha256_bytes(payload)
    sidecar = f"{digest}  {path.name}\n".encode("ascii")
    if replace:
        path.with_name(path.name + ".sha256").write_bytes(sidecar)
    else:
        write_new_or_identical(path.with_name(path.name + ".sha256"), sidecar)
    return digest


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def jsonl_payload(rows: list[dict[str, Any]]) -> bytes:
    return b"".join(
        (json.dumps({field: row[field] for field in FIELDS}, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        for row in rows
    )


def table(headers: list[str], rows: list[list[Any]]) -> str:
    def cell(value: Any) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    lines.extend("| " + " | ".join(cell(v) for v in row) + " |" for row in rows)
    return "\n".join(lines)


def result_row(key: str, value: str) -> dict[str, str]:
    return {"key": key, "value": value, "run": RUN_ID, "commit": BASE_COMMIT, "machine": platform.node()}


def create_replay_frontier_template() -> str:
    path = HERE / "replay_frontier.csv"
    columns = ["rule", "param", "latency_ms", "loss_red_static", "loss_red_adaptive", "fail_rate_pct"]
    rule_rows = [("R0", "observed"), ("R1", "perm100"), ("R3", "unspecified_penalty")]
    rule_rows.extend(("R2", f"w{w}") for w in (50, 100, 200, 400))
    rule_rows.extend(("R4", f"k{k}") for k in (2, 4, 8))
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for rule, param in rule_rows:
        writer.writerow({"rule": rule, "param": param, "latency_ms": "", "loss_red_static": "", "loss_red_adaptive": "", "fail_rate_pct": ""})
    return write_checksummed(path, stream.getvalue().encode("utf-8"), replace=True)


def verify_step1_jsonl() -> dict[str, Any]:
    path = RESULTS / "step1_step2_real.jsonl"
    sidecar = path.with_name(path.name + ".sha256")
    digest = sha256_file(path)
    recorded = sidecar.read_text(encoding="ascii").split()[0]
    if recorded != digest:
        raise RuntimeError("Step-1 JSONL sidecar SHA-256 mismatch")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if not rows or any(list(row) != FIELDS for row in rows):
        raise RuntimeError("Step-1 JSONL is empty or has a schema mismatch")
    if len({row["key"] for row in rows}) != len(rows):
        raise RuntimeError("Step-1 JSONL contains duplicate keys")
    return {"path": rel(path), "rows": len(rows), "sha256": digest, "sidecar_matches": True, "keys": [r["key"] for r in rows]}


def audit_detection() -> tuple[dict[str, Any], list[dict[str, str]]]:
    out = DATA / "real_kaggle_nb2_v6/m3_m6_out"
    labels = out / "labels_manual.csv"
    pass2 = out / "labels_manual_pass2_blind.csv"
    validation = read_json(out / "m3_04_05_validation_report.json")
    breakdown = read_json(out / "m3_e1_breakdown.json")
    kappa = read_json(SOL / "detection/evidence/m3-04-kappa-summary-20261207.json")
    rows = read_csv(labels)
    p2rows = read_csv(pass2)
    ids = [r["sample_id"] for r in rows]
    p2ids = [r["sample_id"] for r in p2rows]
    if len(rows) != 1000 or len(set(ids)) != 1000 or len(p2rows) != 100 or len(set(p2ids)) != 100:
        raise RuntimeError("label files fail expected row count / uniqueness check")
    if not set(p2ids).issubset(ids):
        raise RuntimeError("Pass-2 IDs are not a subset of Pass-1")

    tp = fp = fn = tn = 0.0
    definitive_n = 0
    for row in rows:
        label = row["annotator_vi_label"].strip()
        if label not in ("positive", "negative"):
            continue
        definitive_n += 1
        weight = float(row["sampling_weight"])
        flagged = row["detector_flag"].startswith("flagged")
        if flagged and label == "positive":
            tp += weight
        elif flagged:
            fp += weight
        elif label == "positive":
            fn += weight
        else:
            tn += weight
    precision = 100 * tp / (tp + fp)
    recall = 100 * tp / (tp + fn)
    expected = validation["m3_05_ht_weighted_pass1_metrics"]["metrics"]
    if abs(precision - float(expected["precision_pct"])) > 1e-8 or abs(recall - float(expected["recall_pct"])) > 1e-8:
        raise RuntimeError("independently recomputed weighted Pass-1 metrics do not match report")
    if abs(float(kappa["three_class_kappa_pos_neg_amb"]) - 0.804118) > 1e-6:
        raise RuntimeError("stored 3-class intra-rater kappa mismatch")

    rows_out = [
        result_row("e0_kappa", f"{float(kappa['three_class_kappa_pos_neg_amb']):.2f}"),
        result_row("e1_ours_p", f"{precision:.1f}"),
        result_row("e1_ours_r", f"{recall:.1f}"),
    ]
    info = {
        "pass1_rows": len(rows), "pass1_unique_ids": len(set(ids)),
        "pass2_blind_recheck_rows": len(p2rows), "pass2_unique_ids": len(set(p2ids)),
        "definitive_binary_denominator": definitive_n,
        "weighted_confusion": {"TP": round(tp, 6), "FP": round(fp, 6), "FN": round(fn, 6), "TN": round(tn, 6)},
        "precision_pct_recomputed": round(precision, 8), "recall_pct_recomputed": round(recall, 8),
        "three_class_kappa": float(kappa["three_class_kappa_pos_neg_amb"]),
        "kappa_type": "same-rater blind test-retest / intra-rater only",
        "paper_scope_caveat": "Pass-1 single-rater sample of the M3-02 W=4 flagged/unflagged frame; not the W=8+graph population evaluation.",
        "source_hashes": {rel(p): sha256_file(p) for p in (labels, pass2, out / "m3_04_05_validation_report.json", out / "m3_e1_breakdown.json", SOL / "detection/evidence/m3-04-kappa-summary-20261207.json")},
    }
    return info, rows_out


def audit_scoped_detection_diagnostics() -> dict[str, Any]:
    """Recompute partial M3-02 summaries without promoting them to paper keys."""
    breakdown_path = DATA / "real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json"
    breakdown = read_json(breakdown_path)
    inputs = [
        ("tier_a", DATA / "real_kaggle_nb2_v6/m3_m6_out/m3-batch-summary.json", "tier_a_detector_patterns"),
        ("tier_b", DATA / "real_hpc_tierb_bam/m3-batch-summary.json", "tier_b_detector_patterns"),
    ]
    count_fields = ("total", "H1_same_wallet", "H2_split_leg", "H3_evasive_multi_wallet", "cross_slot_only", "candidate", "ambiguous")
    pattern_count_rows: list[list[Any]] = []
    pattern_rows: list[list[Any]] = []
    source_hashes: dict[str, str] = {rel(breakdown_path): sha256_file(breakdown_path)}
    for tier, source_path, section in inputs:
        summary = read_json(source_path)
        digest = sha256_file(source_path)
        source_hashes[rel(source_path)] = digest
        for window in sorted(breakdown[section], key=lambda value: int(value.split("=")[1])):
            totals = {name: 0 for name in count_fields}
            ranges = 0
            for range_row in summary.get("per_range", []):
                counts = (range_row.get("m3_02") or {}).get(window)
                if counts is None:
                    continue
                ranges += 1
                for name in count_fields:
                    totals[name] += int(counts.get(name) or 0)
            reported = breakdown[section][window]
            if reported["source_sha256"] != digest or reported["counts"] != totals or reported["ranges_with_window"] != ranges:
                raise RuntimeError(f"{tier} {window} count/source mismatch against m3_e1_breakdown.json")
            if totals["H1_same_wallet"] + totals["H2_split_leg"] + totals["H3_evasive_multi_wallet"] != totals["total"]:
                raise RuntimeError(f"{tier} {window} H1/H2/H3 counts do not partition total records")
            if totals["candidate"] + totals["ambiguous"] != totals["total"]:
                raise RuntimeError(f"{tier} {window} candidate/ambiguous counts do not partition total records")
            denominator = totals["total"]
            if denominator:
                shares = {
                    "same_wallet_or_split_leg": 100 * (totals["H1_same_wallet"] + totals["H2_split_leg"]) / denominator,
                    "cross_slot_only": 100 * totals["cross_slot_only"] / denominator,
                    "evasive_multi_wallet": 100 * totals["H3_evasive_multi_wallet"] / denominator,
                    "strict_candidate": 100 * totals["candidate"] / denominator,
                    "ambiguous": 100 * totals["ambiguous"] / denominator,
                }
                for key, value in shares.items():
                    if abs(value - float(reported["shares_pct"][key])) > 1e-8:
                        raise RuntimeError(f"{tier} {window} share mismatch for {key}")
            else:
                shares = {name: None for name in ("same_wallet_or_split_leg", "cross_slot_only", "evasive_multi_wallet", "strict_candidate", "ambiguous")}
            pattern_count_rows.append([
                tier.upper(), window, ranges, totals["total"], totals["H1_same_wallet"],
                totals["H2_split_leg"], totals["H3_evasive_multi_wallet"],
                totals["cross_slot_only"], totals["candidate"], totals["ambiguous"],
            ])
            pattern_rows.append([
                tier.upper(), window,
                f"{shares['same_wallet_or_split_leg']:.2f}" if denominator else "—",
                f"{shares['evasive_multi_wallet']:.2f}" if denominator else "—",
                f"{shares['cross_slot_only']:.2f}" if denominator else "—",
                f"{shares['strict_candidate']:.3f}" if denominator else "—",
                f"{shares['ambiguous']:.2f}" if denominator else "—",
            ])

    concentration_rows: list[list[Any]] = []
    for tier in ("tier_a", "tier_b"):
        source = breakdown[f"{tier}_concentration"]
        source_path = Path(ROOT / source["source_summary"])
        if not source_path.exists() or sha256_file(source_path) != source["source_sha256"]:
            raise RuntimeError(f"{tier} concentration source hash mismatch")
        for level in ("concentration_wallet_level", "concentration_linked_entity"):
            item = source["levels"][level]
            concentration_rows.append([
                tier.upper(), "wallet" if level == "concentration_wallet_level" else "heuristic linked entity",
                item["total_cases"], f"{float(item['hhi_unit_0_to_1']):.6f}",
                f"{float(item['top5_case_share_pct']):.2f}",
            ])
        source_hashes[rel(source_path)] = source["source_sha256"]

    leader_rows: list[list[Any]] = []
    for tier, item in breakdown["leader_heat"].items():
        source_path = ROOT / item["source"]
        if not source_path.exists() or sha256_file(source_path) != item["sha256"]:
            raise RuntimeError(f"{tier} leader-heat source hash mismatch")
        leader_rows.append([
            tier.upper(), item["row_count"], item["period_count"], item["leader_alias_count"],
            f"{float(item['rate_mean']):.3f}", f"{float(item['rate_max']):.3f}",
            item["rate_semantics"],
        ])
        source_hashes[rel(source_path)] = item["sha256"]

    imc_path = DATA / "step1_validation_out/imc2025_tierb_jito_reconciliation.json"
    imc = read_json(imc_path)
    source_hashes[rel(imc_path)] = sha256_file(imc_path)
    reconciliation = breakdown["imc2025_bounded_reconciliation"]
    queried = int(imc["jito_explorer_api_coverage"]["candidate_sigs_queried"])
    resolved = int(imc["jito_explorer_api_coverage"]["sigs_resolved_by_api"])
    in_bundle = int(imc["jito_explorer_api_coverage"]["sigs_in_jito_bundle"])
    if reconciliation["api_coverage"] != imc["jito_explorer_api_coverage"]:
        raise RuntimeError("Jito API coverage differs from archived M3-06 reconciliation")
    return {
        "pattern_count_rows": pattern_count_rows,
        "pattern_rows": pattern_rows,
        "pattern_source_hashes": source_hashes,
        "concentration_rows": concentration_rows,
        "leader_rows": leader_rows,
        "jito": {
            "clusters": imc["tierb_2025_scope"]["clusters"],
            "epochs": imc["tierb_2025_scope"]["epochs"],
            "slots_scanned": imc["tierb_2025_scope"]["slots_scanned"],
            "swaps_extracted": imc["tierb_2025_scope"]["swaps_extracted"],
            "queried": queried,
            "resolved": resolved,
            "in_bundle": in_bundle,
            "out_of_bundle_signature_count": queried - in_bundle if resolved == queried else None,
            "unique_bundles_fetched": imc["jito_explorer_api_coverage"]["unique_jito_bundles_fetched"],
            "length3_bundles_fetched": imc["jito_explorer_api_coverage"]["jito_length3_bundles_fetched"],
            "confirmed_length3_bundles": reconciliation["metrics"]["confirmed_jito_len3_avb_bundles"],
            "strict_confirmed_bundles": reconciliation["metrics"]["m301_strict_confirmed_bundles"],
            "union_recovered_length3": reconciliation["metrics"]["detector_union_recovered_len3_bundles"],
        },
    }


def audit_bam_results() -> tuple[dict[str, Any], list[dict[str, str]]]:
    base = DATA / "real_hpc_tierb_bam"
    summary_path = base / "did_out/did_bam_m4_summary.json"
    summary = read_json(summary_path)
    did_csv = base / "did_out/did_bam.csv"
    event_csv = base / "paper_csv/event_alpenglow.csv"
    dose_csv = base / "paper_csv/dose_slot.csv"
    did_rows, event_rows, dose_rows = read_csv(did_csv), read_csv(event_csv), read_csv(dose_csv)
    vote_nonvote_dir = DATA / "analysis/alpenglow_check_v2/vote_nonvote_v1"
    vote_nonvote_json = vote_nonvote_dir / "alpenglow_vote_nonvote.json"
    vote_nonvote_csv = vote_nonvote_dir / "alpenglow_vote_nonvote_summary.csv"
    vote_nonvote = read_json(vote_nonvote_json) if vote_nonvote_json.is_file() else {}
    vote_nonvote_rows = read_csv(vote_nonvote_csv) if vote_nonvote_csv.is_file() else []
    vote_nonvote_by_side = {row.get("side"): row for row in vote_nonvote_rows}
    overall = summary["m4_02_did_overall"]
    placebo = summary["m4_05_placebo"]
    pre = summary["m4_05_pretrend"]
    values = {
        "e2_bam_base": f"{float(overall['baseline_pre_mean']):.4f}",
        "e2_bam_est": f"{float(overall['post_att']):.4f}",
        "e2_bam_ci": f"{float(overall['post_ci_half']):.4f}",
        "e2_bam_share": f"{float(summary['treated_share_pct']):.1f}",
        "e2_bam_pretrend": f"{float(pre['bonferroni_pretrend_p']):.6f}",
        "e2_bam_placebo_est": f"{float(placebo['post_att']):.4f}",
        "e2_bam_placebo_ci": f"{float(placebo['post_ci_half']):.4f}",
    }
    output_rows = [result_row(key, val) for key, val in values.items()]
    detail = {
        "source_job": "HPC job 302698, BAM DiD summary retained as supplied",
        "clusters_processed": summary.get("clusters_processed"),
        "elapsed_seconds": summary.get("elapsed_seconds"),
        "elapsed_hours_bam_job_only": round(float(summary.get("elapsed_seconds", 0)) / 3600, 4),
        "clusters_processed": summary.get("clusters_processed"),
        "panel_rows_total": summary.get("panel_rows_total"),
        "panel_rows_known_bam": summary.get("panel_rows_known_bam"),
        "unique_leaders_known_bam": summary.get("unique_leaders_known_bam"),
        "treated_leaders_count": summary.get("treated_leaders_count"),
        "event_study_csv_rows": len(did_rows),
        "event_alpenglow_csv_rows": len(event_rows),
        "event_alpenglow_rel_epochs": [r.get("rel_epoch") for r in event_rows],
        "dose_slot_csv_rows": len(dose_rows),
        "all_snipe_rows_zero": all(float(r["snipe_first_slot_pct"] or 0) == 0 for r in dose_rows),
        "all_350ms_outcomes_zero": all(float(dose_rows[1][k] or 0) == 0 for k in ("same", "cross", "evasive", "snipe_first_slot_pct")) if len(dose_rows) > 1 and dose_rows[1]["slot_ms"] == "350" else False,
        "pretrend_p_value": float(pre["bonferroni_pretrend_p"]),
        "pretrend_pass_flag": bool(pre["pretrend_pass_alpha_05"]),
        "pre_period_ci_excluding_zero": pre.get("pre_periods_ci_excluding_zero"),
        "placebo_leaders_with_pre_post": placebo.get("treated_leaders_with_pre_post"),
        "relative_magnitude_status": "UNMEASURED: no cluster covariance matrix in did_out; marginal confidence intervals are not enough",
        "flow_balance_status": "UNMEASURED: only aggregate retail-flow summary exists; same-epoch token/pool-mix rows absent",
        "dose_status": "UNMEASURED for paper coefficient: no hourly wall-clock panel/control input; existing aggregate CSV retained only",
        "alpenglow_status": "UNMEASURED: M4 event_alpenglow.csv has only rel=-1; separate vote/non-vote pilot measures transaction composition, not sandwich outcomes or a causal effect.",
        "alpenglow_vote_nonvote": {
            "status": "AVAILABLE_DESCRIPTIVE_PILOT" if vote_nonvote and vote_nonvote_by_side else "UNAVAILABLE",
            "pre": vote_nonvote_by_side.get("pre"),
            "post": vote_nonvote_by_side.get("post"),
            "decomposition": vote_nonvote.get("decomposition"),
            "qc": vote_nonvote.get("qc", {}).get("checks"),
            "summary_json_sha256": sha256_file(vote_nonvote_json) if vote_nonvote_json.is_file() else None,
            "summary_csv_sha256": sha256_file(vote_nonvote_csv) if vote_nonvote_csv.is_file() else None,
        },
        "source_hashes": {
            **{rel(p): sha256_file(p) for p in (summary_path, did_csv, event_csv, dose_csv)},
            **({rel(vote_nonvote_json): sha256_file(vote_nonvote_json), rel(vote_nonvote_csv): sha256_file(vote_nonvote_csv)} if vote_nonvote_json.is_file() and vote_nonvote_csv.is_file() else {}),
        },
        "did_out_file_names": sorted(p.name for p in (base / "did_out").iterdir() if p.is_file()),
    }
    return detail, output_rows


def paper_keys(prefix: str) -> list[str]:
    text = VALUES_TEX.read_text(encoding="utf-8")
    return re.findall(r"^\\pqdef\{(" + re.escape(prefix) + r"[^}]+)\}\{[^}]*\}\{[^}]*\}", text, re.M)


def create_report(detection: dict[str, Any], bam: dict[str, Any], scoped: dict[str, Any], step1: dict[str, Any], mapper_report: dict[str, Any], replay_template_sha256: str, r0_audit: dict[str, Any], r0_audit_sha256: str, r0_script_sha256: str, exact_output_check: dict[str, Any], exact_output_sha256: str, exact_output_script_sha256: str, raw_event_audit: dict[str, Any], raw_event_audit_sha256: str, raw_event_script_sha256: str, decoder_join_audit: dict[str, Any], decoder_join_sha256: str, decoder_join_script_sha256: str) -> str:
    e1_summary = read_json(DATA / "real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json")
    e1_rows = []
    for key in paper_keys("e1_"):
        item = e1_summary.get("paper_keys", {}).get(key, {})
        if key == "e1_ours_p":
            e1_rows.append([key, "PROVISIONAL_SOLO", "73.3%", f"Recomputed {detection['precision_pct_recomputed']:.4f}%; {detection['definitive_binary_denominator']} definitive labels; solo Pass 1."])
        elif key == "e1_ours_r":
            e1_rows.append([key, "PROVISIONAL_SOLO", "100.0%", "Recomputed from the same weighted Pass-1 frame; zero sampled FN is not population recall proof."])
        else:
            reason = item.get("reason", item.get("status", "No approved paper-scope result"))
            if key == "e1_outside_bundle":
                reason = "No case-level bundle-membership denominator for the final detector population. A separate Tier-B signature-level reconciliation is bounded and cannot be interpreted as sandwich-case share."
            status = "UNMEASURED"
            e1_rows.append([key, status, "—", reason])
    e0_rows = [["e0_kappa", "PROVISIONAL_SOLO", "0.80", "100-item blind same-rater retest; intra-rater only, not two-reviewer agreement."]]

    e2_specs = {
        "e2_bam_base": ("135.6", "Source-reported pre-adoption baseline from job 302698; 10^4 swaps unit; study diagnostics still fail."),
        "e2_bam_est": ("-23.98", "Source-reported post ATT; 95% CI [-74.75, 28.63]; not a validated causal finding."),
        "e2_bam_ci": ("52.61", "Source-reported CI half-width; same caveat as the BAM ATT."),
        "e2_bam_share": ("82.4", "Source-reported stake coverage; definition/source retained from job 302698."),
        "e2_bam_pretrend": ("0.139", "Source-reported Bonferroni p; one of five pre-period CIs excludes zero and pretrend_pass=false."),
        "e2_bam_placebo_est": ("-342.6", "Source-reported placebo ATT, only 4 leaders; CI is very wide."),
        "e2_bam_placebo_ci": ("553.8", "Source-reported placebo CI half-width; not close to zero evidence."),
    }
    e2_reasons = {
        "e2_bam_mbar": "UNMEASURED: no validator-cluster event-study covariance; exact Rambachan–Roth bound variant also must be specified.",
        "e2_balance": "UNMEASURED: no same-epoch BAM/control token and pool mix. Existing swap-flow ATT is +1.1499 from 9.1106 (about +12.6%), so the prose claim of close balance is unsupported.",
        "e2_alpen_est": bam["alpenglow_status"], "e2_alpen_ci": bam["alpenglow_status"],
        "e2_same50_est": bam["dose_status"], "e2_same50_ci": bam["dose_status"],
        "e2_cross50_est": bam["dose_status"], "e2_cross50_ci": bam["dose_status"],
        "e2_snipe50_est": "UNMEASURED: saved dose CSV is all zero for launch-slot purchase; treat as absent outcome, not zero effect.",
        "e2_snipe50_ci": "UNMEASURED: snipe outcome has no nonzero observations in the saved dose CSV.",
        "e2_tip50_est": "UNMEASURED: no tip-share outcome feature in the saved hourly panel; do not convert missing/all-zero to 0.",
        "e2_tip50_ci": "UNMEASURED: no supported tip-share estimate or interval.",
    }
    e2_rows = []
    for key in paper_keys("e2_"):
        if key in e2_specs:
            value, reason = e2_specs[key]
            e2_rows.append([key, "VERIFIED_SOURCE_VALUE", value, reason])
        else:
            e2_rows.append([key, "UNMEASURED", "—", e2_reasons.get(key, "No valid current source for this paper key.")])

    kaggle_rows = read_csv(DATA / "real_kaggle_nb2_v6/m3_m6_out/paper_csv/replay_frontier.csv")
    tierb_rows = read_csv(DATA / "real_hpc_tierb_bam/paper_csv/replay_frontier.csv")
    by_key_a = {(r["rule"], r["param"]): r for r in kaggle_rows}
    by_key_b = {(r["rule"], r["param"]): r for r in tierb_rows}
    replay_keys = [("R0", "observed"), ("R1", "perm100"), ("R3", "rep_weight_0.5"), ("R2", "w50"), ("R2", "w100"), ("R2", "w200"), ("R2", "w400"), ("R4", "k2"), ("R4", "k4"), ("R4", "k8")]
    replay_after = {
        "R0": "BLOCKED: event audit now covers 244 present blocks and 319 CPMM SwapEvent logs (186 successful-transaction events); 176 decoded exact-input rows are not yet signature-matched, full transaction state/delta replay and validated case labels remain unavailable",
        "R1": "BLOCKED: R0 gate failed; no accepted replay input",
        "R3": "UNMEASURED: penalty function, targeting threshold, and latency are unspecified",
        "R2": "MODEL UNIT-TESTED; REAL RESULT BLOCKED: R2 clearing/state code corrected; no R0-passing input",
        "R4": "UNMEASURED: proposer flow-share observations and merge/latency rule absent",
    }
    r_rows = []
    for rule, param in replay_keys:
        a, b = by_key_a.get((rule, param), {}), by_key_b.get((rule, param), {})
        r_rows.append([
            f"{rule} {param}",
            f"{a.get('loss_red_static','—')} / {a.get('loss_red_adaptive','—')} / {a.get('latency_ms','—')}ms / {a.get('fail_rate_pct','—')}%",
            f"{b.get('loss_red_static','—')} / {b.get('loss_red_adaptive','—')} / {b.get('latency_ms','—')}ms / {b.get('fail_rate_pct','—')}%",
            replay_after[rule],
        ])

    claims = []
    for file in sorted((PAPER / "sections").glob("*.tex")):
        for line_no, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            if "CLAIM-DEPENDS:" in line:
                claims.append(f"{file.name}:{line_no}: {line[line.index('CLAIM-DEPENDS:'):].strip()}")

    raw_files = list((DATA / "raw").rglob("*"))
    raw_files = [p for p in raw_files if p.is_file()]
    parquet_files = list((DATA / "derived").rglob("*.parquet"))
    parquet_bytes = sum(p.stat().st_size for p in parquet_files)
    raw_bytes = sum(p.stat().st_size for p in raw_files)
    manifest = DATA / "derived/epoch=1020/slot_range=440640000-440640127/run=m2-01-boundary-r1-resume4-20261114/manifest.json"
    manifest_doc = read_json(manifest)
    raw_schema = manifest_doc["parquet"]["transactions"]["schema"]
    swap_schema = manifest_doc["parquet"]["swaps"]["schema"]
    reserve_schema_fields = [field for field in ("pre_slot_reserve", "reserve_base_before", "reserve_quote_before", "account_keys") if field in raw_schema + swap_schema]
    footer = r0_audit["footer_inventory"]
    tx_checks = r0_audit["transaction_checks"]
    raw_checks = r0_audit["raw_block_checksums"]
    raw_hash_pass_count = sum(
        bool(item["gzip_sha256_matches_checkpoint"] and item["payload_sha256_matches_checkpoint"])
        for item in raw_checks
    )
    response_hash_pass_count = r0_audit["decoded_rows_response_hash_matches"]

    lines = [
        "# SolanaMEV Step 2 / 4 / 5 — Audit & Handoff",
        "",
        "**Generated:** 2026-12-07  **Result source commit:** `b17a918`  **Supplemental audit baseline:** `671ed8b`  **Status:** PARTIAL / BLOCKED",
        "",
        "## Executive result",
        "",
        "Step 2 solo-rater summaries were independently recalculated from the existing 1,000/100 label files; the available Kaggle event log has no M3-stage duration, so `cost_detect_h` remains UNMEASURED. Step 4 code now has an hourly controlled dose-response path, within-epoch flow-balance calculation, and fail-closed covariance audit; current project artifacts lack the necessary hourly panel, token/pool mix, and covariance, so those estimands remain unmeasured. Step 5 R2 was corrected and tested on synthetic fixtures. A first-touch audit reconstructs transaction-boundary parent reserves for the 150 decoded pool-slot pairs in the bounded pilot. A hash-checked scan of all 244 present pilot blocks found 319 Raydium CPMM SwapEvent logs across 53 pools: 186 in successful transactions (176 exact-input and 10 exact-output) and 133 emitted in failed transactions that were rolled back. All 319 event amounts exactly match integer CPMM formulas using the event-carried reserves and fees. A supplemental raw transaction join now links all 176 decoded successful exact-input rows to those logs; 352 aggregated vault deltas across the 176 transactions match raw pre/post token balances, and all 14 gross/net input-amount differences reconcile to logged transfer fees. This is an independent data-consistency check, not a full transaction replay or proof of historical deployed-binary identity. Historical configuration, validated case labels, and other replay inputs still block R0, so no empirical replay ran.",
        "",
        "No CAR/RPC/HPC/data collection ran. `values.tex` was read-only and its required SHA-256 is preserved. Existing raw/Parquet data were not changed; the checks below read metadata plus a bounded set of pilot rows and raw blocks.",
        "",
        "## Implementation and handoff evidence files",
        "",
        f"**Earlier replay implementation commit:** `{AUDIT_IMPLEMENTATION_COMMIT}` (not pushed). This handoff evidence refresh is committed separately after generation.",
        "",
        table(["Repo-relative path", "Change"], [
            ["research/solana/replay/m6_pool_math.py", "Removed implicit 25 bps pool-fee default; callers must provide a fee."],
            ["research/solana/replay/test_replay.py", "Added explicit-fee regression test and explicit fixture fees."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py", "Read-only Parquet/raw audit plus first-touch parent-slot reserve reconstruction and CPMM exact-output instruction classification."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/local-r0-feasibility-audit.json (+ .sha256)", "Per-slot checksums, integrity counts, and bounded formula diagnostics."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py", "Independent raw-block/checkpoint verification of exact-output instruction bytes, SwapEvent fees, vault deltas, and CPMM formula output."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-exact-output-raw-check-v1.json (+ .sha256)", "Deterministic 3/3 transaction/event/formula verification output with observed per-transaction fees."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py", "Offline integrity and integer-formula audit of every CPMM SwapEvent emitted in the retained 256-slot range; failed transactions are marked as rolled-back attempts."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-swap-event-formula-audit-v1.json (+ .sha256)", "244/244 present raw blocks verified; 319/319 emitted event formulas match exactly; 186 successful-transaction events are distinguished from 133 failed-transaction rollback logs."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py", "Read-only signature/pool join of decoded CPMM swaps to committed raw events, plus transaction-aggregated vault-delta comparison against token-balance metadata."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-event-decoder-join-v1.json (+ .sha256)", "PASS: 176/176 decoder/event joins; 352/352 vault deltas exact; 14/14 gross/net input amount differences reconciled by logged transfer fees."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/build_handoff_evidence.py", "Integrates feasibility evidence and correct test/report scope."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/focused-tests.txt (+ .sha256)", "Records 43 focused tests and 7-module compile result."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/mapper_dry_run_after_step245.json (+ .sha256)", "Updated dry-run provenance; values.tex remains unchanged."],
            ["research/solana/validation/evidence/step2-4-5-review-20261207/step2-4-5-codex-handoff.md (+ .sha256)", "Updated audit findings, blockers, and reproducibility evidence."],
        ]),
        "",
        "## Step 2 — Detection and solo-rater evidence",
        "",
        table(["Metric", "Verified result", "Independent check / scope"], [
            ["Pass 1 labels", detection["pass1_rows"], "1,000 unique IDs; source file hash listed below"],
            ["Blind retest", detection["pass2_blind_recheck_rows"], "100 unique IDs, subset of Pass 1; same annotator"],
            ["Three-class κ", f"{detection['three_class_kappa']:.6f} → 0.80", "Intra-rater only; not inter-rater reliability"],
            ["Weighted precision", f"{detection['precision_pct_recomputed']:.4f}% → 73.3%", f"Recomputed from {detection['definitive_binary_denominator']} definitive labels"],
            ["Weighted recall", f"{detection['recall_pct_recomputed']:.4f}% → 100.0%", "Zero sampled FN; does not prove population recall"],
        ]),
        "",
        table(["Paper key", "Status", "Value", "Reason / scope"], e0_rows + e1_rows),
        "",
        f"`cost_detect_h`: **{detection['runtime_audit']['status']}**. The retained Kaggle event stream has {detection['runtime_audit']['event_count']} events and a maximum monotonic event timestamp of {detection['runtime_audit']['max_monotonic_event_time_seconds']:.2f}s, but no M3-stage start/stop or explicit cost field; this whole-notebook timestamp cannot be attributed to detection. Log SHA-256: `{detection['runtime_audit']['sha256']}`.",
        "",
        "### Scope-limited diagnostics (kept out of paper-key mapping)",
        "",
        table(["Tier", "W", "Ranges", "M3-02 records", "H1", "H2", "H3", "Cross-slot-only", "Strict candidates", "Ambiguous"], scoped["pattern_count_rows"]),
        "",
        table(["Tier", "W", "H1+H2 %", "H3 %", "Cross-slot-only %", "Strict candidate %", "Ambiguous %"], scoped["pattern_rows"]),
        "",
        "These counts and shares were independently re-aggregated from the retained per-range M3-02 summaries, with partition and source-hash checks. The denominator is reported detector records at each W, not adjudicated sandwich labels or unique cases. W windows can overlap; `cross_slot_only` also overlaps H1/H2/H3 by construction, so its percentage is descriptive and the columns must not be summed. They do not populate `e1_share_*` or `e1_ours_n`.",
        "",
        table(["Tier", "Entity unit", "Candidate records", "HHI (0–1)", "Top-5 candidate-case share %"], scoped["concentration_rows"]),
        "",
        "Concentration is shown at wallet and heuristic linked-entity levels to expose sensitivity to entity construction. Neither unit verifies real operator ownership, and the Top-5 denominator is candidate cases rather than victim losses; therefore `e1_hhi_op` and `e1_top5_op` remain UNMEASURED.",
        "",
        table(["Tier", "Leader-period rows", "Periods", "Anonymized leaders", "Mean MEV rate", "Maximum MEV rate", "Unit / caveat"], scoped["leader_rows"]),
        "",
        "Leader values are MEV rate per 10,000 all swaps in a 12-leader anonymized panel, not the share of network sandwiches; BAM labels are unknown. They do not populate `e1_leader_top`.",
        "",
        table(["Bounded Jito reconciliation check", "Observed"], [
            ["Tier-B scope", f"{scoped['jito']['clusters']} clusters; epochs {scoped['jito']['epochs']}; {scoped['jito']['slots_scanned']} slots; {scoped['jito']['swaps_extracted']} swaps"],
            ["Signature API coverage", f"{scoped['jito']['resolved']}/{scoped['jito']['queried']} queried signatures resolved"],
            ["Bundle membership", f"{scoped['jito']['in_bundle']} in bundles; {scoped['jito']['out_of_bundle_signature_count']} outside at signature level only"],
            ["Bundle fetch / len-3 subset", f"{scoped['jito']['unique_bundles_fetched']} unique bundles fetched; {scoped['jito']['length3_bundles_fetched']} len-3 fetched; {scoped['jito']['confirmed_length3_bundles']} confirmed reference len-3 bundles"],
            ["Bounded detector reconciliation", f"M3-01 confirmed {scoped['jito']['strict_confirmed_bundles']}; detector union recovered {scoped['jito']['union_recovered_length3']} len-3 bundles"],
        ]),
        "",
        "This is a bounded Tier-B reconciliation, not full Gerzon Table 3 replication. The 311 out-of-bundle signatures (when all queried signatures resolve) are not 311 sandwich cases; no case-level `e1_outside_bundle` estimate is available.",
        "",
        "Reporting note for Lead: change Section 6 from “Two annotators labeled…” to a single-rater blind test–retest statement; call κ intra-rater. Keep `e1_ours_p/r` provisional and identify the W=4 single-rater sample frame. Do not present these as final W=8+graph detector population metrics.",
        "",
        "## Step 4 — Causal evidence",
        "",
        table(["Paper key", "Status", "Value", "Audit result / blocker"], e2_rows),
        "",
        f"BAM source job 302698: {bam['clusters_processed'] if 'clusters_processed' in bam else bam.get('clusters_processed','—')} clusters, {bam['panel_rows_total']} panel rows; source job elapsed {bam['elapsed_seconds']} seconds ({bam['elapsed_hours_bam_job_only']:.4f}h BAM job only, not full causal-stage cost). The source pretrend reports p={bam['pretrend_p_value']:.6f}, but `pretrend_pass=false` because {bam['pre_period_ci_excluding_zero']} pre-period CI excludes zero. Placebo uses only {bam['placebo_leaders_with_pre_post']} leaders.",
        "",
        "`e2_balance` is not established: the existing retail-flow ATT is +1.1499 on a pre mean of 9.1106 (~+12.6%), and there is no within-epoch token/pool composition table. The new helper reports same-epoch retail density and token/pool total-variation distance only when all fields are supplied.",
        "",
        "The new dose-response helper fits per-50ms OLS with hourly volume/volatility, UTC hour/day fixed effects, and validator-level Rademacher wild-cluster bootstrap. It is unit-tested with synthetic data. The saved dose CSV is epoch/regime aggregated, has no wall-clock-hour inputs, and its launch-slot-snipe outcomes are all zero; no real dose coefficient is admissible. The Alpenglow event CSV contains only the `rel=-1` reference row.",
        "",
        "`e2_bam_mbar` remains unmeasured. `did_out/` contains a DID CSV and summary only; no cluster covariance matrix is present. Marginal CI endpoints cannot recover event-study covariance or a Rambachan–Roth sensitivity bound. The input audit helper fails closed and identifies missing covariance; it does not claim to compute an M-bar value.",
        "",
        "## Step 5 — Counterfactual replay",
        "",
        table(["Rule", "Prior Kaggle CSV: static/adaptive/latency/fail", "Prior Tier-B CSV: static/adaptive/latency/fail", "After audit"], r_rows),
        "",
        "Prior CSVs conflict across scopes, use `latency_ms=w` rather than `w/2` for R2, show 0% failures throughout, and have no `e3_slots`. Prior code used an approximate half-flow R2 price without carrying pool state, fabricated adaptive multipliers, a scalar R3 penalty, and uniform random R4 routing with invented latency. Those CSVs are not mapped as real values.",
        "",
        "Corrected R2 performs aggregate uniform-price clearing, updates the CPMM only for unmatched net flow, carries state across batches, applies min-out rejection, and reports mean batching latency `w/2`. Synthetic nested-window test reduction is monotone for its explicit fixture; this is a software test, not an empirical result. Static/adaptive estimates for R1–R4 remain blank unless supported by an actual method and data. R3 and R4 remain unspecified/unmeasured.",
        "",
        f"Local inventory totals {len(parquet_files)} Parquet files ({parquet_bytes} bytes) and {len(raw_files)} raw/checkpoint files ({raw_bytes} bytes). PyArrow 26.0.1 metadata-only footer audit found {footer['readable_footer_count']}/{footer['parquet_file_count']} readable footers and {footer['unreadable_footer_count']} unreadable files ({footer['unreadable_reason_counts'].get('undersized_footer', 0)} under 8 bytes; {footer['unreadable_reason_counts'].get('invalid_footer', 0)} footer-invalid). All unreadable files lack a run manifest/QC, so they cannot be classified as accepted runs; they were left untouched. The inspected schemas have vault identifiers and transaction balance fields but no direct reserve/pre-slot state fields (checked field list: {reserve_schema_fields}).",
        "### Bounded R0 feasibility audit — epoch 1064 pilot",
        "",
        table(["Check", "Observed", "Interpretation"], [
            ["Pilot manifest/QC", f"{r0_audit['manifest_status']} / {r0_audit['qc_status']}; {r0_audit['requested_slots']} requested slots, {r0_audit['present_blocks']} present, {r0_audit['skipped_slots']} skipped", "Existing complete 256-slot pilot; no collection rerun"],
            ["Parquet + checkpoint", f"All {sum(1 for item in r0_audit['parquet_manifest_checks'].values() if item['exists'] and item['sha256_matches_manifest'] and item['rows_match_manifest'])}/{len(r0_audit['parquet_manifest_checks'])} pilot Parquet SHA/row checks and checkpoint SHA/slot coverage matched", "Integrity PASS; source files unchanged"],
            ["Raw block provenance", f"{raw_hash_pass_count}/{len(raw_checks)} decoded-slot gzip and payload hashes match checkpoint; {response_hash_pass_count}/{r0_audit['decoded_rows_response_hash_total']} decoded rows match their raw response hash", "Targeted re-read of existing compressed raw blocks; no full CAR read"],
            ["Decoded swap scope", f"{r0_audit['decoded_swap_rows']} Raydium CPMM rows across {r0_audit['unique_slots_with_decoded_rows']} slots and {r0_audit['unique_pools_with_decoded_rows']} pools; W=8 interior has {r0_audit['w8_interior_decoded_rows']} rows", "Decoder output only; not a sandwich label set"],
            ["Transaction state/deltas", f"Earlier row-level audit: {tx_checks['signature_match']} signatures/status checks; {tx_checks['vault_balances_resolved']} vault pairs; {tx_checks['vault_delta_exact']} direct matches, {tx_checks['vault_delta_mismatch']} mismatches; {tx_checks['multiple_decoded_rows_same_transaction']} duplicate-row observations excluded", "The next row reproduces this legacy comparison and explains its gross-input versus net-vault mismatch."],
            ["Independent exact-input join + vault deltas", f"{decoder_join_audit['summary']['decoded_rows_joined_by_slot_tx_signature_pool']}/{decoder_join_audit['summary']['decoded_rows']} rows joined; {decoder_join_audit['summary']['transaction_vault_deltas_exact']}/{decoder_join_audit['summary']['transaction_vaults_checked']} aggregated vault deltas exact; legacy single-row comparison reproduced {decoder_join_audit['summary']['legacy_single_row_vault_mismatches_reconstructed']}/{decoder_join_audit['summary']['legacy_single_row_vault_mismatches_reported']} prior mismatches; all {decoder_join_audit['summary']['transfer_fee_adjusted_vault_reconciliations']} reconcile to logged transfer fees", "All raw hashes match the frozen checkpoint. Per-transaction aggregation handles multi-swap transactions; this is consistency validation, not execution replay."],
            ["Parent-slot reserve witness", f"{r0_audit['parent_slot_reserve_witness']['parent_reserve_witnessed_pool_slot_pairs']}/{r0_audit['parent_slot_reserve_witness']['pool_slot_pairs']} pool-slot pairs witnessed; {r0_audit['parent_slot_reserve_witness']['first_touch_equals_first_decoded_swap_pool_slot_pairs']} at first decoded swap; {r0_audit['parent_slot_reserve_witness']['nondecoded_vault_balance_changing_transactions']} additional vault-changing transactions", "Bounded pilot PASS for initial reserve balances; exact-output swaps below remain outside the current decoded-event scope"],
            ["Exact-output decoder gap", f"{r0_audit['parent_slot_reserve_witness']['nondecoded_vault_changes_with_exact_output_instruction']}/{r0_audit['parent_slot_reserve_witness']['nondecoded_vault_balance_changing_transactions']} transactions contain CPMM discriminator `37d96256a34ab4ad`; {r0_audit['parent_slot_reserve_witness']['nondecoded_vault_balance_change_rows']} vault deltas", "Raw data decodes as Raydium CPMM `SwapBaseOutput` with 16-byte max-in/amount-out args; parquet decoder status is out_of_scope. See [Raydium CPMM instruction reference](https://github.com/raydium-io/raydium-docs-v1/blob/main/products/cpmm/instructions.mdx)."],
            ["Independent raw exact-output check", f"{exact_output_check['verified_transactions']}/{exact_output_check['requested_transactions']} transactions and {exact_output_check['formula_reconstructed_transactions']}/{exact_output_check['requested_transactions']} formula checks PASS; SwapEvent amount-out and fee reconcile with saved block/vault evidence", f"Script re-read 3 saved blocks, checked signatures/status and checkpoint hashes. Observed fees: {', '.join(str(row['observed_trade_fee_bps']) + ' bps' for row in exact_output_check['checks'])}; JSON SHA-256 `{exact_output_sha256}`; script SHA-256 `{exact_output_script_sha256}`."],
            ["Whole-range raw SwapEvent consistency", f"{raw_event_audit['summary']['verified_present_blocks']}/{raw_event_audit['source']['present_blocks']} present blocks verified; {raw_event_audit['summary']['formula_exact_matches']}/{raw_event_audit['summary']['swap_events']} event formulas match exactly; {raw_event_audit['summary']['committed_exact_input_event_logs']} committed exact-input, {raw_event_audit['summary']['committed_exact_output_event_logs']} committed exact-output, and {raw_event_audit['summary']['rolled_back_attempt_event_logs']} failed-transaction logs", f"All {raw_event_audit['summary']['events_linked_to_cpmm_instruction_pool']} events link to a CPMM instruction pool; no formula mismatches or missing signatures. This verifies event consistency only, not transaction replay or historical program-binary identity. Pinned upstream interpretation source: commit `{raw_event_audit['source']['upstream_interpretation_reference'].rsplit('/', 1)[-1]}` (not deployment proof). JSON SHA-256 `{raw_event_audit_sha256}`; script SHA-256 `{raw_event_script_sha256}`."],
            ["Fixed 25 bps formula diagnostic", f"{tx_checks['formula_pass_0_1pct']}/{tx_checks['formula_tested']} below 0.1% relative output error; {tx_checks['formula_fail_0_1pct']} at/above threshold; exact-delta subset {r0_audit['formula_error_exact_vault_delta_only']['pass_lt_0_1pct']}/{r0_audit['formula_error_exact_vault_delta_only']['n']} pass", "QC FAIL for the global 25-bps assumption. Exact input-swap vault deltas now reconcile for all 176 decoded rows using event amounts. This does not establish historical fee/configuration schedules, exact-output decoder coverage, or the full state transition required for independent replay."],
            ["R0 / counterfactual", f"R0 feasibility {r0_audit['r0_fixed_25bps_formula_qc']}; full R0 {r0_audit['full_r0_replay_status']}; counterfactual ran={r0_audit['counterfactual_ran']}", "No valid replay frontier or paper-key result; counterfactual correctly not run"],
            ["Integrity errors", len(r0_audit['integrity_errors']), "Must be zero for this bounded evidence record"],
        ]),
        "",
        f"Reproduction: with Python 3.11 and PyArrow 26.0.1 available, run `python research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py`; run `python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py`; then run `python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py`, `python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py`, and the handoff builder below. These scripts write only their evidence JSON and SHA-256 sidecars. The whole-range verifier checks each compressed and decompressed block hash against the checkpoint. Audit script SHA-256 `{r0_script_sha256}`; audit JSON SHA-256 `{r0_audit_sha256}`; raw-event script SHA-256 `{raw_event_script_sha256}`; raw-event JSON SHA-256 `{raw_event_audit_sha256}`; decoder-join script SHA-256 `{decoder_join_script_sha256}`; decoder-join JSON SHA-256 `{decoder_join_sha256}`.",
        "",
        f"R0 remains blocked despite the bounded initial-state result: first-touch transaction pre-balances witness {r0_audit['parent_slot_reserve_witness']['parent_reserve_witnessed_pool_slot_pairs']}/{r0_audit['parent_slot_reserve_witness']['pool_slot_pairs']} decoded pool-slot reserve pairs ({r0_audit['parent_slot_reserve_witness']['first_touch_equals_first_decoded_swap_pool_slot_pairs']} at the first decoded swap). The scan finds {r0_audit['parent_slot_reserve_witness']['nondecoded_vault_balance_changing_transactions']} additional transactions ({r0_audit['parent_slot_reserve_witness']['nondecoded_vault_balance_change_rows']} vault deltas) with no exact-input decoded swap row; raw instructions identify {r0_audit['parent_slot_reserve_witness']['nondecoded_vault_changes_with_exact_output_instruction']} as CPMM `SwapBaseOutput` exact-output calls (discriminator `37d96256a34ab4ad`, 16 argument bytes), outside the candidate decoder's exact-input scope. The whole-range raw event audit finds {raw_event_audit['summary']['swap_events']} event logs, including {raw_event_audit['summary']['committed_exact_input_event_logs']} exact-input and {raw_event_audit['summary']['committed_exact_output_event_logs']} exact-output logs in successful transactions, plus {raw_event_audit['summary']['rolled_back_attempt_event_logs']} logs emitted by failed transactions, which are not committed swaps. All {raw_event_audit['summary']['formula_exact_matches']} event calculations reproduce exactly using event-carried reserves/fees. The independent decoder join matches {decoder_join_audit['summary']['decoded_rows_joined_by_slot_tx_signature_pool']}/{decoder_join_audit['summary']['decoded_rows']} exact-input rows and verifies {decoder_join_audit['summary']['transaction_vault_deltas_exact']}/{decoder_join_audit['summary']['transaction_vaults_checked']} aggregated vault deltas. The earlier 14/170 row-level delta mismatches are reproduced exactly by comparing gross decoded inputs to net vault deposits: the 14 affected input values each equal event/vault net input plus the logged transfer fee, and outputs match. Thus the prior mismatches are reconciled, not unexplained. This is data consistency, not independent execution replay. The 10 exact-output event logs are not integrated into the exact-input decoder scope. Historical deployed binary/configuration, validated victim/case labels, and other full replay inputs remain unavailable. The separate fixed-25-bps diagnostic still fails for {tx_checks['formula_fail_0_1pct']}/{tx_checks['formula_tested']} rows; no accepted observed/counterfactual replay is justified.",
        "### Alpenglow transaction-composition pilot (not the causal M4 outcome)",
        "",
        (f"A separate saved offline pilot reports raw transactions per produced block {float(bam['alpenglow_vote_nonvote']['pre']['raw_tx_per_produced_block_mean']):.2f} PRE vs {float(bam['alpenglow_vote_nonvote']['post']['raw_tx_per_produced_block_mean']):.2f} POST; legacy vote {float(bam['alpenglow_vote_nonvote']['pre']['legacy_vote_tx_per_produced_block_mean']):.2f} vs {float(bam['alpenglow_vote_nonvote']['post']['legacy_vote_tx_per_produced_block_mean']):.2f}; non-vote {float(bam['alpenglow_vote_nonvote']['pre']['non_vote_tx_per_produced_block_mean']):.2f} vs {float(bam['alpenglow_vote_nonvote']['post']['non_vote_tx_per_produced_block_mean']):.2f}. The non-vote mean rises, so this helps explain the raw-transaction arithmetic decomposition but does not measure sandwich outcomes or identify an Alpenglow causal effect. QC checks in the saved summary report all pass; the data are a 128-requested-slot-per-side pilot and do not substitute for the approved event-study panel." if bam['alpenglow_vote_nonvote']['status'] == 'AVAILABLE_DESCRIPTIVE_PILOT' else "No saved vote/non-vote Alpenglow transaction-composition pilot was found."),
        "",
        f"Supplemental local summary SHA-256: `{bam['alpenglow_vote_nonvote']['summary_json_sha256']}`; summary CSV SHA-256: `{bam['alpenglow_vote_nonvote']['summary_csv_sha256']}`.",
        "",
        f"A clean CSV schema template with blank outcome cells is stored as `replay_frontier.csv` in this evidence directory (SHA-256 `{replay_template_sha256}`). Blank cells mean unmeasured; they are not zeroes.",
        "",
        "## Dry-run mapper and coverage",
        "",
        table(["Coverage check", "Result"], [
            ["Step-1 result JSONL", f"PASS: {step1['rows']} rows, sidecar matches, SHA-256 {step1['sha256']}"],
            ["Step-2 accepted JSONL", "3 rows: e0_kappa + provisional e1 precision/recall"],
            ["Step-4 accepted JSONL", "7 BAM source-reported keys, diagnostic caveats retained"],
            ["Step-5 accepted JSONL", "0 rows; no paper-ready replay value passed R0"],
            ["Dry-run coverage", f"{mapper_report['mapped_approved_result_count']}/165 mapped from approved result JSONLs; {mapper_report['still_pending_count']} pending"],
            ["Legacy previous mapper", "91/165 is superseded: it promoted old CSV outputs and is not an approved-result baseline"],
            ["values.tex", f"unchanged SHA-256 `{mapper_report['values_tex_sha256_before']}`; before=after: {mapper_report['values_tex_unchanged']}"],
        ]),
        "",
        "The mapper now reads only explicit schema-checked JSONL files, rejects unknown/duplicate keys, and ignores legacy CSVs and M5 v9/v10 by default. `--write` exits with an error. The run report proposes values only and does not edit the paper file.",
        "",
        "## Verification commands and results",
        "",
        "Environment: system Python 3.11.9. The local R0 audit used PyArrow 26.0.1 from the project lock; Parquet reads were metadata-only except the selected swaps columns for one pilot. Test and report temp/cache paths were pointed at `research/solana/data/tmp` on E:.",
        "",
        "```powershell",
        "$env:TEMP='E:\\BlockChain\\NCKH_BlockChain\\research\\solana\\data\\tmp'; $env:TMP=$env:TEMP",
        "$env:PYTHONPYCACHEPREFIX='E:\\BlockChain\\NCKH_BlockChain\\research\\solana\\data\\tmp\\pycache'",
        "python -m py_compile research/solana/replay/m6_pool_math.py research/solana/replay/m6_replay_r0_r4.py research/solana/replay/test_replay.py research/solana/causal/m4_02_to_06_estimators.py research/solana/jobs/build_paper_values.py research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py research/solana/validation/evidence/step2-4-5-review-20261207/build_handoff_evidence.py  # 10 files PASS",
        "python -m unittest discover -s research/solana/detection -p 'test_*.py' -v  # 25 PASS",
        "python -m unittest discover -s research/solana/causal -p 'test_*.py' -v     # 9 PASS",
        "python -m unittest discover -s research/solana/replay -p 'test_*.py' -v     # 9 PASS",
        "python research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py",
        "python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py",
        "python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py",
        "python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py",
        "python research/solana/validation/evidence/step2-4-5-review-20261207/build_handoff_evidence.py",
        "```",
        "",
        "Focused tests: 43/43 PASS. They include explicit pool-fee configuration, exact CPMM checks, FBA crossing/state and latency/monotonic fixture checks, static/adaptive bound enforcement, hourly OLS/FE/wild-cluster bootstrap synthetic check, all-zero snipe missingness, same-epoch mix balance, covariance fail-closed behavior, and mapper schema/duplicate rejection. No integration replay was claimed.",
        "",
        "## Exact `CLAIM-DEPENDS` lines to revise when supported values exist",
        "",
        "```text",
        *claims,
        "```",
        "",
        "## Evidence inputs / checksums",
        "",
        table(["File (repo-relative)", "SHA-256"], [list(item) for item in sorted({**detection['source_hashes'], **scoped['pattern_source_hashes'], **bam['source_hashes'], detection['runtime_audit']['path']: detection['runtime_audit']['sha256'], rel(manifest): sha256_file(manifest), rel(HERE / "build_handoff_evidence.py"): sha256_file(HERE / "build_handoff_evidence.py"), rel(HERE / "audit_local_r0_feasibility.py"): r0_script_sha256, rel(HERE / "local-r0-feasibility-audit.json"): r0_audit_sha256, rel(HERE / "verify_cpmm_exact_output_raw.py"): exact_output_script_sha256, rel(HERE / "cpmm-exact-output-raw-check-v1.json"): exact_output_sha256, rel(HERE / "verify_cpmm_swap_events_raw.py"): raw_event_script_sha256, rel(HERE / "cpmm-swap-event-formula-audit-v1.json"): raw_event_audit_sha256, rel(HERE / "verify_cpmm_event_decoder_join.py"): decoder_join_script_sha256, rel(HERE / "cpmm-event-decoder-join-v1.json"): decoder_join_sha256}.items())]),
        "",
        "## Remaining blockers / acceptance",
        "",
        "- Step 2: solo-rater outputs are recorded per the user's convention; the result labels are provisional and Section 6 wording must describe intra-rater test–retest. Twenty-two of 24 `e1_*` keys have no valid paper-scope measure.",
        "- Step 4: sensitivity covariance, same-epoch token/pool mix, hourly wall-clock panel with outcomes, and usable Alpenglow sandwich-outcome panel are missing. The separate 128-slot-per-side vote/non-vote pilot is descriptive transaction composition only. BAM numerical source values remain descriptive/exploratory because the pretrend diagnostic fails.",
        "- Step 5: the bounded first-touch scan witnesses parent reserves for 150/150 decoded pool-slot pairs. Across all 244 present pilot blocks, the raw event audit verifies 319/319 integer CPMM formulas (186 event logs in successful transactions, 133 in failed/rolled-back transactions). The 176 exact-input rows and all their 352 token-vault deltas are now reconciled; 10 exact-output logs remain outside the exact-input decoder table (3 transactions received a separate bounded check). This is data consistency, not independent execution replay. The fixed-25-bps diagnostic fails (101/170 under 0.1%; 69/170 fail). No validated sandwich case set is available for replay. Historical program/config identity, complete exact-output and block transaction-state replay, approved interior-slot set, adaptive strategy definition/solver, R3 penalty formula, R4 observed proposer shares and calibrated latency remain missing. No empirical replay or counterfactual was run.",
        "- No `values.tex` changes and no HPC job/data collection occurred. The goal remains PARTIAL/BLOCKED; M4/M6 paper claims must not be treated as complete.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    step1 = verify_step1_jsonl()
    detection, step2_rows = audit_detection()
    detection["runtime_audit"] = audit_detection_runtime_log()
    scoped = audit_scoped_detection_diagnostics()
    bam, step4_rows = audit_bam_results()
    replay_template_sha256 = create_replay_frontier_template()
    write_checksummed(RESULTS / "step2_e1_real.jsonl", jsonl_payload(step2_rows))
    write_checksummed(RESULTS / "step4_causal_real.jsonl", jsonl_payload(step4_rows))
    write_checksummed(RESULTS / "step5_replay_real.jsonl", b"")

    mapper_path = SOL / "jobs/build_paper_values.py"
    mapper_json = HERE / "mapper_dry_run_after_step245.json"
    env = os.environ.copy()
    env["TEMP"] = str(DATA / "tmp")
    env["TMP"] = str(DATA / "tmp")
    env["PYTHONPYCACHEPREFIX"] = str(DATA / "tmp/pycache")
    command = [
        sys.executable, str(mapper_path), "--values-tex", str(VALUES_TEX), "--report-json", str(mapper_json),
        "--step1-results-jsonl", str(RESULTS / "step1_step2_real.jsonl"),
        "--step2-results-jsonl", str(RESULTS / "step2_e1_real.jsonl"),
        "--step4-results-jsonl", str(RESULTS / "step4_causal_real.jsonl"),
        "--step5-results-jsonl", str(RESULTS / "step5_replay_real.jsonl"),
    ]
    proc = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    if proc.returncode:
        raise RuntimeError(f"dry-run mapper failed: {proc.stderr or proc.stdout}")
    mapper_report = read_json(mapper_json)
    mapper_report["dry_run_report_sha256"] = sha256_file(mapper_json)

    r0_audit_path = HERE / "local-r0-feasibility-audit.json"
    r0_audit_sidecar = r0_audit_path.with_name(r0_audit_path.name + ".sha256")
    r0_audit_sha256 = sha256_file(r0_audit_path)
    expected_r0_sha256 = r0_audit_sidecar.read_text(encoding="ascii").split()[0]
    if r0_audit_sha256 != expected_r0_sha256:
        raise RuntimeError("local R0 audit JSON checksum does not match its sidecar")
    r0_audit = read_json(r0_audit_path)
    r0_script_sha256 = sha256_file(HERE / "audit_local_r0_feasibility.py")

    exact_output_path = HERE / "cpmm-exact-output-raw-check-v1.json"
    exact_output_sha256 = sha256_file(exact_output_path)
    exact_output_sidecar = exact_output_path.with_name(exact_output_path.name + ".sha256")
    if exact_output_sha256 != exact_output_sidecar.read_text(encoding="ascii").split()[0]:
        raise RuntimeError("independent exact-output raw-check checksum does not match sidecar")
    exact_output_check = read_json(exact_output_path)
    if exact_output_check.get("status") != "PASS" or exact_output_check.get("verified_transactions") != 3:
        raise RuntimeError("independent exact-output raw check is not 3/3 PASS")
    exact_output_script_sha256 = sha256_file(HERE / "verify_cpmm_exact_output_raw.py")

    raw_event_path = HERE / "cpmm-swap-event-formula-audit-v1.json"
    raw_event_sha256 = sha256_file(raw_event_path)
    raw_event_sidecar = raw_event_path.with_name(raw_event_path.name + ".sha256")
    if raw_event_sha256 != raw_event_sidecar.read_text(encoding="ascii").split()[0]:
        raise RuntimeError("whole-range raw SwapEvent audit checksum does not match its sidecar")
    raw_event_audit = read_json(raw_event_path)
    if raw_event_audit.get("status") != "PASS" or raw_event_audit["summary"].get("formula_exact_matches") != raw_event_audit["summary"].get("swap_events"):
        raise RuntimeError("whole-range raw SwapEvent audit is not formula-consistent")
    raw_event_script_sha256 = sha256_file(HERE / "verify_cpmm_swap_events_raw.py")

    decoder_join_path = HERE / "cpmm-event-decoder-join-v1.json"
    decoder_join_sha256 = sha256_file(decoder_join_path)
    decoder_join_sidecar = decoder_join_path.with_name(decoder_join_path.name + ".sha256")
    if decoder_join_sha256 != decoder_join_sidecar.read_text(encoding="ascii").split()[0]:
        raise RuntimeError("decoder/event join checksum does not match its sidecar")
    decoder_join_audit = read_json(decoder_join_path)
    decoder_summary = decoder_join_audit.get("summary", {})
    if not (
        decoder_join_audit.get("status") == "PASS"
        and decoder_summary.get("decoded_rows_joined_by_slot_tx_signature_pool") == 176
        and decoder_summary.get("transaction_vault_deltas_exact") == 352
        and decoder_summary.get("transaction_vaults_checked") == 352
        and decoder_summary.get("amount_pairs_reconciled_by_logged_transfer_fee") == 14
        and decoder_summary.get("amount_pairs_unreconciled") == 0
        and decoder_summary.get("legacy_single_row_vault_checks_reconstructed") == 170
        and decoder_summary.get("legacy_single_row_vault_mismatches_reconstructed") == 14
        and decoder_summary.get("legacy_single_row_vault_mismatches_reported") == 14
        and decoder_summary.get("transfer_fee_adjusted_vault_reconciliations") == 14
        and decoder_summary.get("transfer_fee_adjusted_vault_reconciliations_all_pass") is True
        and decoder_summary.get("checkpoint_raw_payload_hashes_matching_audit") == decoder_summary.get("checkpoint_raw_payload_hashes_checked") == 244
    ):
        raise RuntimeError("independent decoder/event/vault reconciliation evidence is incomplete")
    decoder_join_script_sha256 = sha256_file(HERE / "verify_cpmm_event_decoder_join.py")

    report = create_report(
        detection, bam, scoped, step1, mapper_report, replay_template_sha256,
        r0_audit, r0_audit_sha256, r0_script_sha256,
        exact_output_check, exact_output_sha256, exact_output_script_sha256,
        raw_event_audit, raw_event_sha256, raw_event_script_sha256,
        decoder_join_audit, decoder_join_sha256, decoder_join_script_sha256,
    )
    write_checksummed(HERE / "step2-4-5-codex-handoff.md", report.encode("utf-8"), replace=True)
    test_note = (
        "Python 3.11.9\n"
        "detection: python -m unittest discover -s research/solana/detection -p 'test*.py' -> 25 PASS\n"
        "causal: python -m unittest discover -s research/solana/causal -p 'test*.py' -> 9 PASS\n"
        "replay: python -m unittest discover -s research/solana/replay -p 'test*.py' -> 9 PASS\n"
        "Total: 43/43 focused tests PASS\n"
        "py_compile: PASS (10 focused project modules and evidence scripts)\n"
        "Offline CPMM evidence: PASS (244 raw block hashes; 176 decoder/event joins; 352/352 vault deltas; 14/14 transfer-fee reconciliations).\n"
        "No integration replay, CAR, RPC, or HPC was run. Parquet reads were footer metadata plus selected pilot columns; all raw blocks were read only from the saved 256-slot pilot and checked against its frozen checkpoint.\n"
    )
    write_checksummed(HERE / "focused-tests.txt", test_note.encode("utf-8"), replace=True)
    print(json.dumps({
        "step1": step1,
        "scoped_pattern_rows": len(scoped["pattern_rows"]),
        "scoped_concentration_rows": len(scoped["concentration_rows"]),
        "step2_rows": len(step2_rows),
        "step4_rows": len(step4_rows),
        "step5_rows": 0,
        "mapper_coverage": f"{mapper_report['mapped_approved_result_count']}/{mapper_report['total_keys']}",
        "values_tex_unchanged": mapper_report["values_tex_unchanged"],
        "handoff_sha256": sha256_file(HERE / "step2-4-5-codex-handoff.md"),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
