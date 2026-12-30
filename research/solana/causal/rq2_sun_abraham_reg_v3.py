#!/usr/bin/env python3
"""[P16] Textbook Sun & Abraham (2021) [29] Interaction-Weighted (IW) Regression Estimator
+ Compositional-Mix Diagnostic on the 10,000-Cluster Confirmatory BAM Panel.

Implements the exact two-step Sun & Abraham (2021, J. Econometrics) IW estimator:
  Step 1: Saturated two-way fixed-effects regression absorbing validator FE (alpha_l)
          and epoch FE (gamma_e) with cohort-by-relative-time-bin interactions
          delta_{g,k} * 1{G_l = g, bin(e - g) = k}, using never-treated validators
          (G_l = inf) as the clean control cohort (no forbidden comparisons).
  Step 2: Aggregate delta_{g,k} at each relative-time bin k using empirical cohort
          sample shares Pr(G_l = g | observed in bin k), then compute overall
          post-adoption IW ATT (equal-bin average and share-weighted average) with
          validator-clustered bootstrap 95% CIs (499 replicates).

Runs BOTH:
  - Unweighted textbook OLS (validator-epoch unit weight = 1; empirical validator share),
  - Swap-weighted WLS (weight = executed swaps; empirical swap share),
under BOTH reference periods ([-24, -1] and canonical [-6, -1]), and outputs a
compositional-mix breakdown across relative-time horizons to show how validator stake
and pre-adoption rates vary across early vs. late event-time bins.
"""

from __future__ import annotations

import argparse
import collections as C
import csv
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
from scipy import sparse, stats
from scipy.sparse.linalg import spsolve

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "research" / "solana" / "causal"))
import rq2_confirm_analysis as rq2  # noqa: E402


def load_validator_epoch_panel(panel_csv: Path, bam_gz: Path):
    """Collapse known-BAM turns to exact (leader, epoch) cells."""
    st, b0, first_bam = rq2.load_bam(str(bam_gz))
    agg = C.defaultdict(lambda: [0, 0, 0])  # [swaps, cases, turns]
    raw_turns = 0
    with open(panel_csv, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            l = r["leader"]
            e = int(r["epoch"])
            sw = int(r["swaps"])
            ca = int(r["cases"])
            if not l or l == "CONFLICT" or sw <= 0:
                continue
            if e < b0:
                d = 0
            elif (l, e) in st:
                d = st[(l, e)]
            else:
                continue
            raw_turns += 1
            x = agg[(l, e)]
            x[0] += sw
            x[1] += ca
            x[2] += 1

    cells = []
    for (l, e), (sw, ca, n_turns) in sorted(agg.items()):
        g = first_bam.get(l)  # None => never-treated
        rate_per_100k = 1e5 * ca / sw
        cells.append((l, e, g, sw, ca, n_turns, rate_per_100k))
    return cells, raw_turns, first_bam


def fit_sun_abraham_once(cells, ref_bins: set[int], weighted: bool):
    """Exact saturated TWFE regression + Sun-Abraham IW aggregation."""
    # Map leaders and epochs to compact indices
    leaders = sorted({c[0] for c in cells})
    epochs = sorted({c[1] for c in cells})
    l_idx = {l: i for i, l in enumerate(leaders)}
    e_idx = {e: i for i, e in enumerate(epochs)}

    # Identify all (g, kb) interaction cells outside ref_bins (only for cohorts with >=1 ref obs)
    coh_has_ref = set()
    for l, e, g, sw, ca, nt, y in cells:
        if g is not None:
            kb = ((e - g) // 6) * 6
            if kb in ref_bins:
                coh_has_ref.add(g)

    # Filter cells: keep all never-treated + treated cohorts that have at least one reference obs
    use_cells = [c for c in cells if c[2] is None or c[2] in coh_has_ref]

    gk_set = sorted({
        (c[2], ((c[1] - c[2]) // 6) * 6)
        for c in use_cells
        if c[2] is not None and (((c[1] - c[2]) // 6) * 6) not in ref_bins
    })
    gk_idx = {gk: i for i, gk in enumerate(gk_set)}

    n_l = len(leaders)
    n_e = len(epochs)
    n_gk = len(gk_set)
    n_obs = len(use_cells)

    # Drop one epoch FE for collinearity (n_l + (n_e - 1) + n_gk columns)
    col_e_offset = n_l
    col_gk_offset = n_l + (n_e - 1)
    n_cols = col_gk_offset + n_gk

    rows_i = []
    cols_j = []
    vals_v = []
    y_vec = np.empty(n_obs, dtype=float)
    w_vec = np.empty(n_obs, dtype=float)

    # Track empirical shares Pr(G=g | kb) among treated observations in each bin kb
    bin_coh_w = C.defaultdict(lambda: C.defaultdict(float))
    bin_tot_w = C.defaultdict(float)

    # Normalize weights to mean 1 for numerical conditioning (exact same WLS solution)
    mean_w = float(np.mean([c[3] for c in use_cells])) if weighted else 1.0
    for i, (l, e, g, sw, ca, nt, y) in enumerate(use_cells):
        w = (float(sw) / mean_w) if weighted else 1.0
        sw_sqrt = math.sqrt(w)
        y_vec[i] = y * sw_sqrt
        w_vec[i] = w

        # Validator FE
        rows_i.append(i)
        cols_j.append(l_idx[l])
        vals_v.append(sw_sqrt)

        # Epoch FE (drop epoch index 0)
        ei = e_idx[e]
        if ei > 0:
            rows_i.append(i)
            cols_j.append(col_e_offset + ei - 1)
            vals_v.append(sw_sqrt)

        if g is not None:
            kb = ((e - g) // 6) * 6
            bin_coh_w[kb][g] += w
            bin_tot_w[kb] += w
            if kb not in ref_bins:
                rows_i.append(i)
                cols_j.append(col_gk_offset + gk_idx[(g, kb)])
                vals_v.append(sw_sqrt)

    X = sparse.csc_matrix((vals_v, (rows_i, cols_j)), shape=(n_obs, n_cols))
    # Direct sparse normal equations (tiny ridge 1e-12 breaks any bootstrap rank deficiency)
    XtX = (X.T @ X).tocsc() + sparse.eye(n_cols, format="csc") * 1e-12
    Xty = X.T @ y_vec
    sol = spsolve(XtX, Xty)
    deltas = sol[col_gk_offset:]

    # Map estimated delta_{g, kb}
    delta_map = {gk: float(deltas[idx]) for gk, idx in gk_idx.items()}

    # Step 2: Sun-Abraham IW aggregation per relative-time bin kb
    iw_bins = {}
    for kb in sorted(bin_tot_w.keys()):
        if kb in ref_bins:
            iw_bins[kb] = 0.0
            continue
        tot = bin_tot_w[kb]
        if tot <= 0:
            continue
        val = 0.0
        w_cov = 0.0
        for g, wg in bin_coh_w[kb].items():
            if (g, kb) in delta_map:
                val += delta_map[(g, kb)] * wg
                w_cov += wg
        if w_cov > 0:
            iw_bins[kb] = val / w_cov

    post_bins = [kb for kb in sorted(iw_bins) if kb >= 0]
    pre_bins = [kb for kb in sorted(iw_bins) if -24 <= kb < 0]

    # Equal-weight across post bins [0, 125] (matches SA event-study mean)
    post_eq = float(np.mean([iw_bins[kb] for kb in post_bins])) if post_bins else float("nan")
    # Share-weighted across post bins [0, 125] (matches overall treated post distribution)
    post_w_sum = sum(bin_tot_w[kb] for kb in post_bins)
    post_sw = float(sum(iw_bins[kb] * bin_tot_w[kb] for kb in post_bins) / post_w_sum) if post_w_sum > 0 else float("nan")
    # Short-horizon [0, 23] equal-weight
    short_bins = [kb for kb in (0, 6, 12, 18) if kb in iw_bins]
    post_short = float(np.mean([iw_bins[kb] for kb in short_bins])) if short_bins else float("nan")

    return {
        "post_eq": post_eq,
        "post_share_weighted": post_sw,
        "post_short_0_23": post_short,
        "n_cohorts_with_ref": len(coh_has_ref),
        "n_interactions": n_gk,
        "iw_bins": iw_bins,
    }


def compute_compositional_mix(cells):
    """Quantify validator & cohort compositional change across event-time horizons."""
    # Pre-compute each validator's total turns (stake proxy) and pre-adoption strict rate
    l_turns = C.Counter()
    l_swaps = C.Counter()
    l_pre_swaps = C.Counter()
    l_pre_cases = C.Counter()
    for l, e, g, sw, ca, nt, y in cells:
        l_turns[l] += nt
        l_swaps[l] += sw
        if g is not None and e < g:
            l_pre_swaps[l] += sw
            l_pre_cases[l] += ca

    bands = [
        ("remote_pre_-144_-25", -144, -25),
        ("near_pre_-24_-1", -24, -1),
        ("early_post_0_23", 0, 23),
        ("mid_post_24_59", 24, 59),
        ("late_post_60_95", 60, 95),
        ("tail_post_96_125", 96, 125),
    ]
    out = {}
    for name, lo, hi in bands:
        cohs = set()
        vals = set()
        obs_swaps = 0
        obs_turns = 0
        for l, e, g, sw, ca, nt, y in cells:
            if g is None:
                continue
            rel = e - g
            if lo <= rel <= hi:
                cohs.add(g)
                vals.add(l)
                obs_swaps += sw
                obs_turns += nt
        mean_val_turns = float(np.mean([l_turns[l] for l in vals])) if vals else 0.0
        med_val_turns = float(np.median([l_turns[l] for l in vals])) if vals else 0.0
        pre_sw = sum(l_pre_swaps[l] for l in vals)
        pre_ca = sum(l_pre_cases[l] for l in vals)
        pre_rate = (1e5 * pre_ca / pre_sw) if pre_sw > 0 else float("nan")
        out[name] = {
            "n_cohorts": len(cohs),
            "n_validators": len(vals),
            "mean_cohort_epoch": round(float(np.mean(list(cohs))), 1) if cohs else None,
            "mean_validator_total_turns": round(mean_val_turns, 1),
            "median_validator_total_turns": round(med_val_turns, 1),
            "swaps_per_turn": round(obs_swaps / max(1, obs_turns), 1),
            "contributing_validators_pre_bam_rate_per_100k": round(pre_rate, 3) if not math.isnan(pre_rate) else None,
        }
    return out


def run_spec(cells, ref_bins: set[int], weighted: bool, n_boot: int, seed: int):
    pt = fit_sun_abraham_once(cells, ref_bins, weighted)
    by_l = C.defaultdict(list)
    for c in cells:
        by_l[c[0]].append(c)
    leaders = sorted(by_l.keys())
    rng = random.Random(seed)

    b_eq, b_sw, b_sh = [], [], []
    for _ in range(n_boot):
        samp = []
        for idx, l in enumerate(rng.choices(leaders, k=len(leaders))):
            tag = f"{l}#{idx}"
            for _, e, g, sw, ca, nt, y in by_l[l]:
                samp.append((tag, e, g, sw, ca, nt, y))
        rb = fit_sun_abraham_once(samp, ref_bins, weighted)
        if not math.isnan(rb["post_eq"]):
            b_eq.append(rb["post_eq"])
        if not math.isnan(rb["post_share_weighted"]):
            b_sw.append(rb["post_share_weighted"])
        if not math.isnan(rb["post_short_0_23"]):
            b_sh.append(rb["post_short_0_23"])

    def summ(val, arr):
        a = sorted(arr)
        se = float(np.std(a, ddof=1))
        pv = float(2 * stats.norm.sf(abs(val / se))) if se > 0 else 1.0
        return {
            "est": round(val, 4),
            "se": round(se, 4),
            "ci95": [round(a[int(0.025 * len(a))], 4), round(a[int(0.975 * len(a)) - 1], 4)],
            "p": round(pv, 4),
        }

    return {
        "n_cohorts_with_ref": pt["n_cohorts_with_ref"],
        "n_interactions": pt["n_interactions"],
        "post_0_125_equal_bin": summ(pt["post_eq"], b_eq),
        "post_0_125_share_weighted": summ(pt["post_share_weighted"], b_sw),
        "post_0_23_short_equal": summ(pt["post_short_0_23"], b_sh),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel-confirm", type=Path, required=True)
    ap.add_argument("--bam-gz", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--n-boot", type=int, default=499)
    args = ap.parse_args()

    t0 = time.time()
    cells, raw_turns, _ = load_validator_epoch_panel(args.panel_confirm, args.bam_gz)
    print(f"[P16 Sun-Abraham Reg] Loaded {raw_turns} turns -> {len(cells)} (leader,epoch) cells", flush=True)

    comp = compute_compositional_mix(cells)
    print(f"[P16 Compositional Mix] early_post={comp['early_post_0_23']} | tail_post={comp['tail_post_96_125']}", flush=True)

    specs = {}
    configs = [
        ("swap_weighted_ref_pre24", {-24, -18, -12, -6}, True, 20261229),
        ("unweighted_textbook_ref_pre24", {-24, -18, -12, -6}, False, 20261230),
        ("swap_weighted_ref_bin_m6", {-6}, True, 20261231),
        ("unweighted_textbook_ref_bin_m6", {-6}, False, 20261232),
    ]
    for name, ref_b, wt, sd in configs:
        t1 = time.time()
        specs[name] = run_spec(cells, ref_b, wt, args.n_boot, sd)
        print(
            f"[{name}] ({time.time()-t1:.1f}s) eq={specs[name]['post_0_125_equal_bin']} | sw={specs[name]['post_0_125_share_weighted']}",
            flush=True,
        )

    out = {
        "version": "rq2-sun-abraham-reg-v3-20261229",
        "known_turns": raw_turns,
        "validator_epoch_cells": len(cells),
        "n_boot": args.n_boot,
        "compositional_mix_by_horizon": comp,
        "sun_abraham_iw_regression": specs,
        "runtime_s": round(time.time() - t0, 1),
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"DONE in {out['runtime_s']}s -> {args.out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
