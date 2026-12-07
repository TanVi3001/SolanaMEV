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
import json
import re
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
) -> dict[str, str]:
    mapped: dict[str, str] = {}

    # 1. M3 batch summary (swaps, candidates, concentration)
    summary_path = nb2_dir / "m3-batch-summary.json"
    if summary_path.exists():
        m3 = json.loads(summary_path.read_text(encoding="utf-8"))
        swaps = int(m3.get("total_swap_events", 0))
        cands = int(m3.get("total_w4_candidates", 0))
        if swaps > 0:
            mapped["e0_swaps"] = f"{swaps / 1_000_000:.2f}"
        if cands > 0:
            mapped["e1_heim_n"] = f"{cands:,}"
            mapped["e1_ours_n"] = f"{cands:,}"
        conc = m3.get("m3_06_concentration") or {}
        by_op = conc.get("linked_operator_concentration") or conc.get("wallet_concentration") or {}
        if "hhi" in by_op and by_op["hhi"] is not None:
            mapped["e1_hhi_op"] = f"{float(by_op['hhi']):.2f}"
        if "top5_share_pct" in by_op and by_op["top5_share_pct"] is not None:
            mapped["e1_top5_op"] = f"{float(by_op['top5_share_pct']):.1f}"
        bmb = conc.get("bundle_membership_breakdown") or {}
        if bmb.get("outside_bundle_share_among_known") is not None:
            mapped["e1_outside_bundle"] = f"{float(bmb['outside_bundle_share_among_known']) * 100:.1f}"

    # 2. M3-04 / M3-05 manual validation
    m305 = _compute_m3_05_metrics(labels_csv)
    if m305:
        mapped["e1_ours_p"] = f"{m305['precision_pct']:.1f}"
        mapped["e1_ours_r"] = f"{m305['recall_pct']:.1f}"
    if pass2_csv and pass2_csv.exists():
        kappa = _compute_pass2_kappa(labels_csv, pass2_csv)
        if kappa is not None:
            mapped["e0_kappa"] = f"{kappa:.2f}"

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

    # 7. Step 1 validation suite outputs (dense gap, IMC-2025 repro, Tier-A preflight / Dune)
    if step1_dir and step1_dir.exists():
        dense_path = step1_dir / "dense_gap_epoch1064.json"
        if dense_path.exists():
            dense = json.loads(dense_path.read_text(encoding="utf-8"))
            sub = dense.get("paired_2pct_subsampling_inside_10pct") or {}
            if sub.get("e0_dense_gap_mean_abs_rel_pct_w4") is not None:
                mapped["e0_dense_gap"] = f"{float(sub['e0_dense_gap_mean_abs_rel_pct_w4']):.2f}"

        imc_path = step1_dir / "imc2025_tierb_jito_reconciliation.json"
        if imc_path.exists():
            imc = json.loads(imc_path.read_text(encoding="utf-8"))
            met = imc.get("imc2025_reproduction_metrics") or {}
            if met.get("e0_imc_repro_m301_pct") is not None:
                mapped["e0_imc_repro"] = f"{float(met['e0_imc_repro_m301_pct']):.1f}"

        dune_pf_path = step1_dir / "tier_a_dune_preflight.json"
        if dune_pf_path.exists():
            dpf = json.loads(dune_pf_path.read_text(encoding="utf-8"))
            epochs_a = dpf.get("tier_a_epochs_covered") or []
            if epochs_a:
                mapped["e0_epochs_a"] = str(len(epochs_a))
            # Scientific honesty: ONLY map e0_dune if an actual Dune comparison ran;
            # never map Public RPC delta into the Dune-specific key without advisor-approved text edit.
            comp = dpf.get("comparison")
            if isinstance(comp, dict) and comp.get("mean_abs_rel_diff_pct") is not None:
                mapped["e0_dune"] = f"{float(comp['mean_abs_rel_diff_pct']):.2f}"

    # 8. Optional Tier-B BAM DiD summary JSON
    if tierb_did_summary and tierb_did_summary.exists():
        ds = json.loads(tierb_did_summary.read_text(encoding="utf-8"))
        if ds.get("clusters_processed"):
            mapped["e0_epochs_b"] = "40"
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
    ap.add_argument("--values-tex", type=Path, default=Path(r"E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\data\values.tex"))
    ap.add_argument("--nb2-dir", type=Path, default=Path(r"E:\BlockChain\NCKH_BlockChain\research\solana\data\real_kaggle_nb2_v6\m3_m6_out"))
    ap.add_argument("--m5-json", type=Path, default=Path(r"E:\BlockChain\NCKH_BlockChain\research\solana\data\real_kaggle_nb3_v9\m5_out\table4_fingerprint_results.json"))
    ap.add_argument("--labels-csv", type=Path, default=Path(r"E:\BlockChain\NCKH_BlockChain\research\solana\data\real_kaggle_nb2_v6\m3_m6_out\labels_manual.csv"))
    ap.add_argument("--pass2-csv", type=Path, default=None)
    ap.add_argument("--tierb-did-csv", type=Path, default=None)
    ap.add_argument("--step1-dir", type=Path, default=None)
    ap.add_argument("--tierb-did-summary", type=Path, default=None)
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

    if args.write:
        args.values_tex.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    report = {
        "mode": "WRITE" if args.write else "DRY_RUN (values.tex untouched)",
        "total_keys": len(keys_in_tex),
        "mapped_real_count": mapped_count,
        "still_pending_count": len(keys_in_tex) - mapped_count,
        "sample_mappings": sample_mappings,
        "still_pending_groups": {k: len(v) for k, v in sorted(pending_groups.items())},
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
