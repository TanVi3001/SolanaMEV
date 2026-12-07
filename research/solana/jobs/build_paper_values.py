#!/usr/bin/env python3
"""Dry-run / automated mapper for the 165 `\pqdef{key}{mock}{val}` keys in data/values.tex.

Dry-run by default: reads completed SolanaMEV artifacts (nb2_v6, M3-04 Pass 1/Pass 2,
M5 Table 4 GPU results, and optional Tier-B BAM DiD CSV), maps available real values,
and prints coverage + pending key groups WITHOUT modifying values.tex unless `--write`
is explicitly passed.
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
                if key == "e0_dense_gap":
                    mapped[key] = f"{float(value):.2f}"
                elif key == "e0_imc_repro":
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
        bal = ds.get("m4_05_retail_flow_balance") or {}
        if bal.get("post_att") is not None and bal.get("baseline_pre_mean"):
            # Relative retail flow shift: post_att (+1.15 swaps/slot) / baseline_pre_mean (9.11 swaps/slot) * 100 = 12.6%
            mapped["e2_balance"] = f"{(float(bal['post_att']) / float(bal['baseline_pre_mean'])) * 100:.1f}"

    return mapped


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    repo_root = Path(__file__).resolve().parents[3]
    data_root = repo_root / "research/solana/data"
    ap.add_argument("--values-tex", type=Path, default=Path(r"E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\data\values.tex"))
    ap.add_argument("--nb2-dir", type=Path, default=data_root / "real_kaggle_nb2_v6/m3_m6_out")
    ap.add_argument("--m5-json", type=Path, default=data_root / "real_kaggle_nb3_v9/m5_out/table4_fingerprint_results.json")
    ap.add_argument("--labels-csv", type=Path, default=data_root / "real_kaggle_nb2_v6/m3_m6_out/labels_manual.csv")
    ap.add_argument("--pass2-csv", type=Path, default=None)
    ap.add_argument("--tierb-did-csv", type=Path, default=None)
    ap.add_argument("--step1-dir", type=Path, default=data_root / "step1_validation_out")
    ap.add_argument("--step1-summary", type=Path, default=data_root / "step1_validation_out/step1_validation_consolidated.json")
    ap.add_argument("--m3-validation-report", type=Path, default=data_root / "real_kaggle_nb2_v6/m3_m6_out/m3_04_05_validation_report.json")
    ap.add_argument("--e1-summary", type=Path, default=data_root / "real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json")
    ap.add_argument("--tierb-did-summary", type=Path, default=data_root / "real_hpc_tierb_bam/did_out/did_bam_m4_summary.json")
    ap.add_argument("--results-jsonl", type=Path, default=data_root / "results/step1_step2_real.jsonl")
    ap.add_argument("--report-json", type=Path, default=data_root / "results/step1_step2_mapper_dry_run.json")
    ap.add_argument("--write", action="store_true", help="Actually write real values into values.tex (default is dry-run)")
    args = ap.parse_args()

    lines = args.values_tex.read_text(encoding="utf-8").splitlines()
    keys_in_tex: list[str] = []
    out_lines: list[str] = []
    mapped = collect_real_mappings(
        nb2_dir=args.nb2_dir,
        m5_json=args.m5_json,
        labels_csv=args.labels_csv,
        pass2_csv=args.pass2_csv,
        tierb_did_csv=args.tierb_did_csv,
        step1_dir=args.step1_dir,
        tierb_did_summary=args.tierb_did_summary,
        step1_summary=args.step1_summary,
        m3_validation_report=args.m3_validation_report,
        e1_summary=args.e1_summary,
    )

    pending_groups: dict[str, list[str]] = defaultdict(list)
    sample_mappings: list[dict[str, str]] = []
    mapped_count = 0

    for line in lines:
        m = PQDEF_RE.match(line)
        if not m:
            out_lines.append(line)
            continue
        _, key, tag, old_val = m.groups()
        keys_in_tex.append(key)
        if key in mapped:
            mapped_count += 1
            if len(sample_mappings) < 15:
                sample_mappings.append({"key": key, "old_mock": old_val, "new_real": mapped[key]})
            out_lines.append(f"\\pqdef{{{key}}}{{real}}{{{mapped[key]}}}")
        else:
            pref = key.split("_", 1)[0]
            pending_groups[pref].append(key)
            out_lines.append(line)

    if len(keys_in_tex) != len(set(keys_in_tex)):
        raise ValueError("Duplicate pqdef keys found in values.tex")

    if args.write:
        args.values_tex.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    run_id = "step1_step2_mapper_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    commit_result = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True, check=False
    )
    commit = commit_result.stdout.strip() if commit_result.returncode == 0 else "UNKNOWN"
    allowed_keys = set(keys_in_tex)
    records = [
        {"key": key, "value": mapped[key], "run": run_id, "commit": commit, "machine": platform.node()}
        for key in keys_in_tex if key in mapped and key in allowed_keys and key.startswith(("e0_", "e1_"))
    ]
    args.results_jsonl.parent.mkdir(parents=True, exist_ok=True)
    results_payload = "".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in records
    ).encode("utf-8")
    args.results_jsonl.write_bytes(results_payload)
    results_sha256 = hashlib.sha256(results_payload).hexdigest()
    args.results_jsonl.with_name(args.results_jsonl.name + ".sha256").write_text(
        f"{results_sha256}  {args.results_jsonl.name}\n", encoding="utf-8"
    )

    report = {
        "mode": "WRITE" if args.write else "DRY_RUN (values.tex untouched)",
        "total_keys": len(keys_in_tex),
        "mapped_real_count": mapped_count,
        "still_pending_count": len(keys_in_tex) - mapped_count,
        "results_jsonl_rows": len(records),
        "all_mapped_project_keys": mapped_count,
        "step1_step2_mapped_rows": len(records),
        "results_jsonl_path": args.results_jsonl.as_posix(),
        "results_jsonl_sha256": results_sha256,
        "results_jsonl_schema": ["key", "value", "run", "commit", "machine"],
        "run": run_id,
        "commit": commit,
        "machine": platform.node(),
        "sample_mappings": sample_mappings,
        "still_pending_groups": {k: len(v) for k, v in sorted(pending_groups.items())},
    }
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
