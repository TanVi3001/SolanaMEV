#!/usr/bin/env python3
"""Score Completed N=80 Same-Pool Blinded Human Audit (Tan Vi & Gia Bao).

Verifies SHA-256 pre-commitment of samepool_blind_80_key.json before unblinding,
then computes:
  1. Inter-annotator agreement (raw %, 3-class Cohen's kappa + 2,000-boot 95% CI,
     binary Cohen's kappa on decided cases + 95% CI) overall, Early, Late, BAM=1, BAM=0.
  2. Early strict-rule human precision (A1: tight span=2, wide span>=3, Horvitz-Thompson
     population-weighted across 1,364 early strict cases) and same-pool control rejection (A2).
  3. Late strict-rule human precision (B1: tight span=2, wide span>=3, HT population-weighted
     across 749 known-BAM confirmatory strict cases) AND stratified by BAM status (D=1 vs D=0)
     with Fisher exact p, Wilson 95% CIs, and human-calibrated false-match ratio b1/b0!
  4. Late same-pool control rejection (B2: overall, BAM=1, BAM=0, by control subtype).
  5. Full disagreement log for adjudication.
"""
from __future__ import annotations

import argparse
import collections as C
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import openpyxl
from scipy.stats import fisher_exact


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n <= 0:
        return None
    p = k / n
    den = 1.0 + z * z / n
    cen = (p + z * z / (2.0 * n)) / den
    rad = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / den
    return [round(max(0.0, cen - rad) * 100.0, 2), round(min(1.0, cen + rad) * 100.0, 2)]


def cohen_kappa(a: list[str], b: list[str], cats: tuple[str, ...]) -> float:
    n = len(a)
    if n == 0:
        return float("nan")
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    if abs(1.0 - pe) < 1e-12:
        return 1.0 if abs(po - 1.0) < 1e-12 else 0.0
    return (po - pe) / (1.0 - pe)


def kappa_with_ci(a: list[str], b: list[str], cats: tuple[str, ...], n_boot: int = 2000, seed: int = 20270101) -> dict:
    n = len(a)
    k0 = cohen_kappa(a, b, cats)
    raw = sum(1 for x, y in zip(a, b) if x == y)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        aa = [a[i] for i in idx]
        bb = [b[i] for i in idx]
        kv = cohen_kappa(aa, bb, cats)
        if math.isfinite(kv):
            boots.append(kv)
    ci = [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)] if boots else None
    return {
        "n": n,
        "raw_agree": f"{raw}/{n} ({100.0 * raw / max(1, n):.1f}%)",
        "kappa": round(k0, 4) if math.isfinite(k0) else None,
        "ci95": ci,
    }


def read_excel_labels(path: Path) -> dict[str, dict]:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["Cham_Mu_80_Ca"]
    out: dict[str, dict] = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        bid = str(row[0] or "").strip()
        if not bid.startswith("SPB_"):
            continue
        raw_lbl = row[8]
        if raw_lbl is None or str(raw_lbl).strip() == "":
            lbl = ""
        elif isinstance(raw_lbl, (int, float)) and int(raw_lbl) in (0, 1):
            lbl = str(int(raw_lbl))
        else:
            lbl = str(raw_lbl).strip()
        reason = str(row[9] or "").strip()
        notes = str(row[10] or "").strip()
        out[bid] = {"label": lbl, "reason": reason, "notes": notes}
    return out


def summarize_subset(ids: list[str], a1: dict, a2: dict, items: dict) -> dict:
    n = len(ids)
    l1 = [a1[i]["label"] for i in ids]
    l2 = [a2[i]["label"] for i in ids]
    unan_1 = sum(1 for x, y in zip(l1, l2) if x == "1" and y == "1")
    unan_0 = sum(1 for x, y in zip(l1, l2) if x == "0" and y == "0")
    any_1 = sum(1 for x, y in zip(l1, l2) if x == "1" or y == "1")
    a1_1 = sum(1 for x in l1 if x == "1")
    a2_1 = sum(1 for y in l2 if y == "1")
    dec_idx = [k for k, (x, y) in enumerate(zip(l1, l2)) if x in ("0", "1") and y in ("0", "1")]
    return {
        "n": n,
        "a1_pos": a1_1,
        "a1_pos_pct": round(100.0 * a1_1 / max(1, n), 2),
        "a1_wilson95_pct": wilson_ci(a1_1, n),
        "a2_pos": a2_1,
        "a2_pos_pct": round(100.0 * a2_1 / max(1, n), 2),
        "a2_wilson95_pct": wilson_ci(a2_1, n),
        "unanimous_pos": unan_1,
        "unanimous_pos_pct": round(100.0 * unan_1 / max(1, n), 2),
        "unanimous_pos_wilson95_pct": wilson_ci(unan_1, n),
        "unanimous_neg": unan_0,
        "unanimous_neg_pct": round(100.0 * unan_0 / max(1, n), 2),
        "any_pos": any_1,
        "kappa_3class": kappa_with_ci(l1, l2, ("1", "0", "?")),
        "kappa_binary_decided": kappa_with_ci([l1[k] for k in dec_idx], [l2[k] for k in dec_idx], ("1", "0")),
    }


def ht_weighted_tp(ids: list[str], a1: dict, a2: dict, items: dict) -> dict:
    """Horvitz-Thompson population-weighted human TP rate across tight/wide strata."""
    w_tot = sum(float(items[i]["ht_weight"]) for i in ids)
    if w_tot <= 0:
        return {}
    w_a1 = sum(float(items[i]["ht_weight"]) for i in ids if a1[i]["label"] == "1")
    w_a2 = sum(float(items[i]["ht_weight"]) for i in ids if a2[i]["label"] == "1")
    w_un = sum(float(items[i]["ht_weight"]) for i in ids if a1[i]["label"] == "1" and a2[i]["label"] == "1")
    return {
        "pop_N_represented": round(w_tot, 1),
        "ht_a1_tp_pct": round(100.0 * w_a1 / w_tot, 2),
        "ht_a2_tp_pct": round(100.0 * w_a2 / w_tot, 2),
        "ht_unanimous_tp_pct": round(100.0 * w_un / w_tot, 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tanvi-xlsx", type=Path, required=True)
    ap.add_argument("--giabao-xlsx", type=Path, required=True)
    ap.add_argument("--key-json", type=Path, required=True)
    ap.add_argument("--key-sha256", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    args = ap.parse_args()

    # Verify SHA-256 pre-commitment
    expected_sha = args.key_sha256.read_text(encoding="utf-8").strip().split()[0]
    actual_sha = hashlib.sha256(args.key_json.read_bytes()).hexdigest()
    assert actual_sha == expected_sha, f"SHA-256 mismatch! expected={expected_sha}, actual={actual_sha}"

    key = json.loads(args.key_json.read_text(encoding="utf-8"))
    items = key["items"]
    a1 = read_excel_labels(args.tanvi_xlsx)
    a2 = read_excel_labels(args.giabao_xlsx)

    all_ids = sorted(items.keys())
    missing_1 = [i for i in all_ids if i not in a1 or a1[i]["label"] not in ("1", "0", "?")]
    missing_2 = [i for i in all_ids if i not in a2 or a2[i]["label"] not in ("1", "0", "?")]
    if missing_1 or missing_2:
        raise ValueError(f"Incomplete labels! TanVi missing={missing_1}, GiaBao missing={missing_2}")

    # Group IDs
    early_all = [i for i in all_ids if items[i]["era"] == "early"]
    late_all = [i for i in all_ids if items[i]["era"] == "late"]
    a1_ids = [i for i in all_ids if items[i]["arm"] == "A1_early_strict"]
    a2_ids = [i for i in all_ids if items[i]["arm"] == "A2_early_samepool_ctrl"]
    b1_ids = [i for i in all_ids if items[i]["arm"] == "B1_late_strict"]
    b2_ids = [i for i in all_ids if items[i]["arm"] == "B2_late_samepool_ctrl"]

    b1_bam1 = [i for i in b1_ids if items[i]["bam_trillium"] == 1]
    b1_bam0 = [i for i in b1_ids if items[i]["bam_trillium"] == 0]
    b2_bam1 = [i for i in b2_ids if items[i]["bam_trillium"] == 1]
    b2_bam0 = [i for i in b2_ids if items[i]["bam_trillium"] == 0]

    # Fisher test: BAM=1 vs BAM=0 unanimous human TP in B1
    u_b1_1 = sum(1 for i in b1_bam1 if a1[i]["label"] == "1" and a2[i]["label"] == "1")
    u_b1_0 = sum(1 for i in b1_bam0 if a1[i]["label"] == "1" and a2[i]["label"] == "1")
    _, p_bam_tp = fisher_exact([[u_b1_1, len(b1_bam1) - u_b1_1], [u_b1_0, len(b1_bam0) - u_b1_0]])

    disagreements = []
    for i in all_ids:
        if a1[i]["label"] != a2[i]["label"]:
            disagreements.append({
                "blind_id": i,
                "tanvi": a1[i]["label"],
                "tanvi_reason": a1[i]["reason"],
                "giabao": a2[i]["label"],
                "giabao_reason": a2[i]["reason"],
                "arm": items[i]["arm"],
                "era": items[i]["era"],
                "bam_trillium": items[i]["bam_trillium"],
                "dex_venue": items[i]["dex_venue"],
                "tx_span": items[i]["tx_span"],
                "control_subtype": items[i]["control_subtype"],
            })

    res = {
        "version": "samepool-blind-80-results-v6-20270101",
        "key_sha256_verified": actual_sha,
        "overall_80": summarize_subset(all_ids, a1, a2, items),
        "early_40": summarize_subset(early_all, a1, a2, items),
        "late_40": summarize_subset(late_all, a1, a2, items),
        "arms": {
            "A1_early_strict_20": summarize_subset(a1_ids, a1, a2, items),
            "A1_early_strict_tight_span2": summarize_subset([i for i in a1_ids if items[i]["tx_span"] == 2], a1, a2, items),
            "A1_early_strict_wide_span3p": summarize_subset([i for i in a1_ids if items[i]["tx_span"] >= 3], a1, a2, items),
            "A1_early_ht_population_weighted": ht_weighted_tp(a1_ids, a1, a2, items),
            "A2_early_samepool_ctrl_20": summarize_subset(a2_ids, a1, a2, items),
            "B1_late_strict_20": summarize_subset(b1_ids, a1, a2, items),
            "B1_late_strict_tight_span2": summarize_subset([i for i in b1_ids if items[i]["tx_span"] == 2], a1, a2, items),
            "B1_late_strict_wide_span3p": summarize_subset([i for i in b1_ids if items[i]["tx_span"] >= 3], a1, a2, items),
            "B1_late_ht_population_weighted": ht_weighted_tp(b1_ids, a1, a2, items),
            "B1_late_BAM1_10": summarize_subset(b1_bam1, a1, a2, items),
            "B1_late_BAM0_10": summarize_subset(b1_bam0, a1, a2, items),
            "B1_late_BAM1_ht_weighted": ht_weighted_tp(b1_bam1, a1, a2, items),
            "B1_late_BAM0_ht_weighted": ht_weighted_tp(b1_bam0, a1, a2, items),
            "B1_BAM1_vs_BAM0_unanimous_fisher_p": round(float(p_bam_tp), 5),
            "B2_late_samepool_ctrl_20": summarize_subset(b2_ids, a1, a2, items),
            "B2_late_BAM1_ctrl_10": summarize_subset(b2_bam1, a1, a2, items),
            "B2_late_BAM0_ctrl_10": summarize_subset(b2_bam0, a1, a2, items),
        },
        "disagreements": disagreements,
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
