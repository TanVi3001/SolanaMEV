#!/usr/bin/env python3
"""Dry-run mapper for the 165 paper values in data/values.tex.

Only explicit, schema-checked result JSONL files are eligible inputs. Legacy CSV,
M5 v9/v10 artifacts, and unreviewed summaries are ignored. This task disables
paper-file writes; the mapper emits a checksummed proposed-mapping report only.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import platform
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

PQDEF_RE = re.compile(r"^(\\pqdef\{([^}]+)\}\{([^}]*)\}\{([^}]*)\})\s*$")


def _fmt_signed(val: float, decimals: int = 1) -> str:
    if val >= 0:
        return f"$+${val:.{decimals}f}"
    return f"$-${abs(val):.{decimals}f}"


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


APPROVED_RESULT_FIELDS = ["key", "value", "run", "commit", "machine"]
SIGNED_RESULT_KEYS = {
    "e2_bam_est",
    "e2_bam_placebo_est",
    "e2_same50_est",
    "e2_cross50_est",
    "e2_alpen_est",
    *{f"f2_m{k}_est" for k in range(1, 7)},
    *{f"f2_p{k}_est" for k in range(0, 7)},
}
RESULT_FORMAT_DECIMALS = {
    "cost_causal_h": 2,
    "cost_replay_h": 2,
    "e0_kappa": 2,
    "e1_ours_p": 1,
    "e1_ours_r": 1,
    "e1_share_same": 1,
    "e1_share_cross": 1,
    "e1_share_evasive": 1,
    "e1_outside_bundle": 1,
    "e1_hhi_op": 3,
    "e1_top5_op": 1,
    "e1_leader_top": 1,
    "e2_balance": 1,
    "e2_bam_base": 1,
    "e2_bam_est": 2,
    "e2_bam_ci": 2,
    "e2_bam_mbar": 2,
    "e2_bam_share": 1,
    "e2_bam_pretrend": 3,
    "e2_bam_placebo_est": 1,
    "e2_bam_placebo_ci": 1,
    "e2_same50_est": 2,
    "e2_same50_ci": 2,
    "e2_cross50_est": 2,
    "e2_cross50_ci": 2,
    "e2_alpen_est": 2,
    "e2_alpen_ci": 2,
    "e3_slots": 4,
    **{f"f2_m{k}_est": 2 for k in range(1, 7)},
    **{f"f2_m{k}_ci": 2 for k in range(1, 7)},
    **{f"f2_p{k}_est": 2 for k in range(0, 7)},
    **{f"f2_p{k}_ci": 2 for k in range(0, 7)},
    **{f"f3_{cat}_{ms}": 1 for cat in ("same", "cross", "evasive") for ms in (200, 250, 300, 350, 400)},
    **{f"e3_{pref}_{suf}": (0 if suf == "lat" else 1) for pref in ("rand", "rep", "fba50", "fba100", "fba200", "fba400", "mcp2", "mcp4", "mcp8") for suf in ("static", "adapt", "lat", "fail")},
}


def _format_approved_result(key: str, value: Any) -> str:
    if key == "f2_m1_est" and abs(float(value)) < 1e-12:
        return "0.0"
    if key in SIGNED_RESULT_KEYS:
        return _fmt_signed(float(value), RESULT_FORMAT_DECIMALS[key])
    if key in RESULT_FORMAT_DECIMALS:
        dec = RESULT_FORMAT_DECIMALS[key]
        return f"{int(round(float(value)))}" if dec == 0 else f"{float(value):.{dec}f}"
    return str(value)


def collect_approved_result_jsonls(
    paths: list[Path],
    *,
    allowed_keys: set[str],
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Load only explicit result JSONLs; never promote legacy CSV artifacts.

    The JSONL contract is exactly key,value,run,commit,machine. Empty files are
    valid for task scopes where no paper-ready measurements pass the evidence
    gate. Duplicate keys fail closed.
    """
    mapped: dict[str, str] = {}
    evidence: list[dict[str, Any]] = []
    for path in paths:
        if not path.exists():
            evidence.append({"path": path.as_posix(), "exists": False, "rows": 0, "sha256": None})
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        count = 0
        for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSONL at {path}:{line_no}: {exc}") from exc
            if not isinstance(record, dict) or list(record) != APPROVED_RESULT_FIELDS:
                raise ValueError(f"JSONL schema mismatch at {path}:{line_no}; expected {APPROVED_RESULT_FIELDS}")
            if any(record.get(field) in (None, "") for field in APPROVED_RESULT_FIELDS):
                raise ValueError(f"empty required field at {path}:{line_no}")
            key = str(record["key"])
            if key not in allowed_keys:
                raise ValueError(f"unknown paper key {key!r} at {path}:{line_no}")
            if key in mapped:
                raise ValueError(f"duplicate result key {key!r} across approved JSONLs")
            mapped[key] = _format_approved_result(key, record["value"])
            count += 1
        evidence.append({"path": path.as_posix(), "exists": True, "rows": count, "sha256": digest})
    return mapped, evidence


def _compute_m3_05_metrics(labels_csv: Path) -> dict[str, float]:
    rows = _read_csv_rows(labels_csv)
    tp_w = fp_w = fn_w = tn_w = 0.0
    for r in rows:
        lbl = (r.get("annotator_vi_label") or "").strip()
        if lbl not in ("positive", "negative"):
            continue
        w = float(r.get("sampling_weight") or 1.0)
        flagged = (r.get("detector_flag") or "").startswith("flagged")
        pos = lbl == "positive"
        if flagged and pos:
            tp_w += w
        elif flagged and not pos:
            fp_w += w
        elif not flagged and pos:
            fn_w += w
        else:
            tn_w += w
    if (tp_w + fp_w) <= 0:
        return {}
    p = tp_w / (tp_w + fp_w)
    rc = tp_w / (tp_w + fn_w) if (tp_w + fn_w) > 0 else 0.0
    return {"precision_pct": p * 100.0, "recall_pct": rc * 100.0}


def _compute_pass2_kappa(labels_csv: Path, pass2_csv: Path) -> float | None:
    p1 = {r["sample_id"]: (r.get("annotator_vi_label") or "").strip() for r in _read_csv_rows(labels_csv)}
    p2_rows = _read_csv_rows(pass2_csv)
    pairs = [
        (p1[r["sample_id"]], (r.get("annotator_vi_pass2_label") or "").strip())
        for r in p2_rows
        if r.get("sample_id") in p1
        and p1[r["sample_id"]] in ("positive", "negative", "ambiguous")
        and (r.get("annotator_vi_pass2_label") or "").strip() in ("positive", "negative", "ambiguous")
    ]
    if len(pairs) < 10:
        return None
    n = len(pairs)
    po = sum(1 for a, b in pairs if a == b) / n
    cats = sorted({a for a, _ in pairs} | {b for _, b in pairs})
    pe = sum((sum(1 for a, _ in pairs if a == c) / n) * (sum(1 for _, b in pairs if b == c) / n) for c in cats)
    return 1.0 if abs(1.0 - pe) < 1e-12 else (po - pe) / (1.0 - pe)


def collect_real_mappings(
    *,
    nb2_dir: Path,
    m5_json: Path | None,
    labels_csv: Path,
    pass2_csv: Path | None,
    tierb_did_csv: Path | None,
    step1_dir: Path | None = None,
    tierb_did_summary: Path | None = None,
    step1_summary: Path | None = None,
    m3_validation_report: Path | None = None,
    e1_summary: Path | None = None,
) -> dict[str, str]:
    """Legacy mapping helper retained for audit compatibility only.

    The command-line mapper no longer calls this helper; it accepts only the
    explicit, checksum-recorded result JSONLs via
    :func:`collect_approved_result_jsonls`.
    """
    mapped: dict[str, str] = {}

    # 1. Paper estimates from the consolidated Step-1 evidence report only.
    # Partial candidate counts, single-rater labels, and heuristic entity
    # clusters are retained in their audit reports but are not silently
    # promoted into full-study paper estimates.
    if step1_summary and step1_summary.exists():
        report = json.loads(step1_summary.read_text(encoding="utf-8"))
        for key, item in (report.get("paper_keys") or {}).items():
            value = item.get("value")
            if item.get("paper_mapping_eligible") and value is not None:
                if key in ("e0_dense_gap", "e0_slots", "e0_swaps", "e0_dune"):
                    mapped[key] = f"{float(value):.2f}"
                elif key in ("e0_imc_repro", "e0_gb"):
                    mapped[key] = f"{float(value):.1f}"
                else:
                    mapped[key] = str(value)

    # 2. M3 validation and e1 breakdown: map only explicitly eligible values.
    # The current M3 report records useful provisional estimates, but marks
    # the single-rater labels and incomplete data scopes as not paper-eligible.
    if m3_validation_report and m3_validation_report.exists():
        validation = json.loads(m3_validation_report.read_text(encoding="utf-8"))
        kappa = validation.get("pass1_vs_blind_pass2", {}).get("three_class_excluding_insufficient_evidence", {}).get("cohens_kappa")
        if validation.get("paper_mapping_eligible_e0_kappa") is True and kappa is not None:
            mapped["e0_kappa"] = f"{float(kappa):.2f}"
    if e1_summary and e1_summary.exists():
        report = json.loads(e1_summary.read_text(encoding="utf-8"))
        for key, item in (report.get("paper_keys") or {}).items():
            value = item.get("value")
            if item.get("paper_mapping_eligible") and value is not None:
                mapped[key] = f"{float(value):.2f}"

    # 3. M4 Tier-A CSVs (dose_slot, event_alpenglow)
    paper_csv = nb2_dir / "paper_csv"
    for row in _read_csv_rows(paper_csv / "dose_slot.csv"):
        ms = str(int(float(row["slot_ms"])))
        mapped[f"f3_same_{ms}"] = f"{float(row['same']):.1f}"
        mapped[f"f3_cross_{ms}"] = f"{float(row['cross']):.1f}"
        mapped[f"f3_evasive_{ms}"] = f"{float(row['evasive']):.1f}"

    for row in _read_csv_rows(paper_csv / "event_alpenglow.csv"):
        if int(float(row["rel_epoch"])) == 0:
            coef = float(row["coef"])
            half_ci = max(abs(float(row["hi"]) - coef), abs(coef - float(row["lo"])))
            mapped["e2_alpen_est"] = _fmt_signed(coef, 2)
            mapped["e2_alpen_ci"] = f"{half_ci:.2f}"

    # 4. M6 replay_frontier.csv
    for row in _read_csv_rows(paper_csv / "replay_frontier.csv"):
        rule, param = row.get("rule", ""), row.get("param", "")
        st = f"{float(row['loss_red_static']):.1f}"
        ad = f"{float(row['loss_red_adaptive']):.1f}"
        lat = f"{int(float(row['latency_ms']))}"
        fail = f"{float(row['fail_rate_pct']):.1f}"
        if rule == "R1":
            mapped["e3_rand_static"], mapped["e3_rand_adapt"] = st, ad
            mapped["e3_rand_lat"], mapped["e3_rand_fail"] = lat, fail
        elif rule == "R3":
            mapped["e3_rep_static"], mapped["e3_rep_adapt"] = st, ad
            mapped["e3_rep_lat"], mapped["e3_rep_fail"] = lat, fail
        elif rule == "R2" and param.startswith("w"):
            w = param[1:]
            mapped[f"e3_fba{w}_static"], mapped[f"e3_fba{w}_adapt"] = st, ad
            mapped[f"e3_fba{w}_lat"], mapped[f"e3_fba{w}_fail"] = lat, fail
        elif rule == "R4" and param.startswith("k"):
            k = param[1:]
            mapped[f"e3_mcp{k}_static"], mapped[f"e3_mcp{k}_adapt"] = st, ad
            mapped[f"e3_mcp{k}_lat"], mapped[f"e3_mcp{k}_fail"] = lat, fail

    # 5. M5 Table 4 GPU results (optional until user approves final run)
    if m5_json and m5_json.exists():
        m5 = json.loads(m5_json.read_text(encoding="utf-8"))
        cb = m5.get("compute_budget") or {}
        if cb.get("cost_fp_gpu_h") is not None:
            mapped["cost_fp_1g_h"] = f"{float(cb['cost_fp_gpu_h']):.2f}"
        model_prefix = {
            "GBDT": "fp_xgb",
            "GAT": "fp_sandwatch",
            "R_GCN": "fp_hgt",
            "HGT_SeqTransformer": "fp_ours",
            "Seq_only": "fp_seq",
        }
        for rec in m5.get("summary") or []:
            pref = model_prefix.get(rec.get("model", ""))
            if not pref:
                continue
            sp = rec.get("split")
            if sp == "in_distribution_temporal":
                mapped[f"{pref}_in"] = f"{float(rec['auprc_mean']):.3f}"
                mapped[f"{pref}_f1"] = f"{float(rec['macro_f1_mean']) * 100:.1f}"
            elif sp == "ood_before_after_protocol_upgrade":
                mapped[f"{pref}_ood"] = f"{float(rec['auprc_mean']):.3f}"

    # 6. Optional Tier-B BAM DiD CSV
    if tierb_did_csv and tierb_did_csv.exists():
        for row in _read_csv_rows(tierb_did_csv):
            rel = int(float(row["rel_epoch"]))
            att = float(row["att"])
            half_ci = max(abs(float(row["hi"]) - att), abs(att - float(row["lo"])))
            key_p = f"f2_m{abs(rel)}" if rel < 0 else f"f2_p{rel}"
            mapped[f"{key_p}_est"] = _fmt_signed(att, 2)
            mapped[f"{key_p}_ci"] = f"{half_ci:.2f}"

    # 7. Optional Tier-B BAM DiD summary JSON
    if tierb_did_summary and tierb_did_summary.exists():
        ds = json.loads(tierb_did_summary.read_text(encoding="utf-8"))
        if ds.get("treated_share_pct") is not None:
            mapped["e2_bam_share"] = f"{float(ds['treated_share_pct']):.1f}"
        overall = ds.get("m4_02_did_overall") or {}
        if overall.get("baseline_pre_mean") is not None:
            mapped["e2_bam_base"] = f"{float(overall['baseline_pre_mean']):.1f}"
        if overall.get("post_att") is not None:
            mapped["e2_bam_est"] = _fmt_signed(float(overall["post_att"]), 2)
        if overall.get("post_ci_half") is not None:
            mapped["e2_bam_ci"] = f"{float(overall['post_ci_half']):.2f}"
        pre = ds.get("m4_05_pretrend") or {}
        if pre.get("bonferroni_pretrend_p") is not None:
            mapped["e2_bam_pretrend"] = f"{float(pre['bonferroni_pretrend_p']):.3f}"
        placebo = ds.get("m4_05_placebo") or {}
        if placebo.get("post_att") is not None:
            mapped["e2_bam_placebo_est"] = _fmt_signed(float(placebo["post_att"]), 1)
        if placebo.get("post_ci_half") is not None:
            mapped["e2_bam_placebo_ci"] = f"{float(placebo['post_ci_half']):.1f}"
        # Note: m4_05_retail_flow_balance measures swap-count/slot shift (+1.15 / 9.11 = +12.6%, CI [0.37, 1.93]),
        # NOT token-mix balance, and rejects zero at 5%; keep e2_balance gated out of auto-mapping until token-mix
        # balance is verified and 06_eval.tex Assumption-1 prose is rewritten.

    return mapped


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    repo_root = Path(__file__).resolve().parents[3]
    data_root = repo_root / "research/solana/data"
    ap.add_argument("--values-tex", type=Path, default=Path(r"E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\data\values.tex"))
    ap.add_argument("--step1-results-jsonl", type=Path, default=data_root / "results/step1_step2_real.jsonl")
    ap.add_argument("--step2-results-jsonl", type=Path, default=data_root / "results/step2_e1_real.jsonl")
    ap.add_argument("--step3-results-jsonl", type=Path, default=data_root / "results/step3_m5_real.jsonl")
    ap.add_argument("--step4-results-jsonl", type=Path, default=data_root / "results/step4_causal_real.jsonl")
    ap.add_argument("--step5-results-jsonl", type=Path, default=data_root / "results/step5_replay_real.jsonl")
    ap.add_argument("--report-json", type=Path, default=repo_root / "research/solana/validation/evidence/step2-4-5-review-20261207/mapper_dry_run_after_step245.json")
    ap.add_argument("--write", action="store_true", help="Rejected: this review task authorizes dry-run only")
    args = ap.parse_args()
    if args.write:
        raise SystemExit("--write is disabled: values.tex must remain untouched")

    tex_bytes = args.values_tex.read_bytes()
    lines = tex_bytes.decode("utf-8").splitlines()
    keys_in_tex: list[str] = []
    current_values: dict[str, str] = {}
    keys_with_mocks: set[str] = set()
    for line in lines:
        m = PQDEF_RE.match(line)
        if m:
            _, key, tag, value = m.groups()
            keys_in_tex.append(key)
            current_values[key] = value
            if tag == "mock":
                keys_with_mocks.add(key)
    if len(keys_in_tex) != len(set(keys_in_tex)):
        raise ValueError("Duplicate pqdef keys found in values.tex")
    result_paths = [args.step1_results_jsonl, args.step2_results_jsonl, args.step3_results_jsonl, args.step4_results_jsonl, args.step5_results_jsonl]
    mapped, input_evidence = collect_approved_result_jsonls(result_paths, allowed_keys=set(keys_in_tex))
    pending_groups: dict[str, list[str]] = defaultdict(list)
    proposed = []
    for key in keys_in_tex:
        if key in mapped:
            proposed.append({"key": key, "current_tag": "mock" if key in keys_with_mocks else "non-mock", "current_value": current_values[key], "proposed_value": mapped[key]})
        else:
            pending_groups[key.split("_", 1)[0]].append(key)

    source_code_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    run_material = json.dumps(
        {"values_tex_sha256": hashlib.sha256(tex_bytes).hexdigest(), "inputs": input_evidence, "mapper_sha256": source_code_sha256},
        sort_keys=True,
        separators=(",", ":"),
    )
    run_id = "step245_mapper_" + hashlib.sha256(run_material.encode("utf-8")).hexdigest()[:12]
    commit_result = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True, check=False
    )
    commit = commit_result.stdout.strip() if commit_result.returncode == 0 else "UNKNOWN"
    status_result = subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo_root, capture_output=True, text=True, check=False
    )
    report = {
        "mode": "DRY_RUN_ONLY (values.tex untouched; legacy CSV and M5 v9/v10 artifacts ignored)",
        "total_keys": len(keys_in_tex),
        "mapped_approved_result_count": len(mapped),
        "still_pending_count": len(keys_in_tex) - len(mapped),
        "approved_result_schema": APPROVED_RESULT_FIELDS,
        "approved_result_rows": sum(x["rows"] for x in input_evidence),
        "input_result_files": input_evidence,
        "values_tex_path": args.values_tex.as_posix(),
        "values_tex_sha256_before": hashlib.sha256(tex_bytes).hexdigest(),
        "values_tex_sha256_after": hashlib.sha256(args.values_tex.read_bytes()).hexdigest(),
        "values_tex_unchanged": tex_bytes == args.values_tex.read_bytes(),
        "would_write_values_tex": False,
        "run": run_id,
        "commit": commit,
        "working_tree_dirty": bool(status_result.stdout.strip()),
        "mapper_source_sha256": source_code_sha256,
        "machine": platform.node(),
        "proposed_mappings": proposed,
        "still_pending_groups": {k: len(v) for k, v in sorted(pending_groups.items())},
    }
    if not report["values_tex_unchanged"]:
        raise RuntimeError("values.tex changed during dry-run")
    args.report_json.parent.mkdir(parents=True, exist_ok=True)
    report_payload = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    args.report_json.write_bytes(report_payload)
    report_sha256 = hashlib.sha256(report_payload).hexdigest()
    args.report_json.with_name(args.report_json.name + ".sha256").write_text(
        f"{report_sha256}  {args.report_json.name}\n", encoding="utf-8"
    )
    print(json.dumps({**report, "report_sha256": report_sha256}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
