#!/usr/bin/env python3
"""[P14] Full-Horizon Rambachan & Roth (2023) [31] Relative-Magnitude FLCI Audit.

Extends `jobs/hpc_v3/hpc_v3_rq2.py` (which evaluated Rambachan-Roth relative-magnitude
bounds on the first four post-adoption 6-epoch bins [0, 23], post_est = +0.150) by
computing joint-covariance FLCIs and joint-bootstrap percentile bands directly on the
FULL post-adoption horizon [0, 125] using the exact CS-DiD swap-volume weights that
reproduce Table VII's CS-DiD post-adoption ATT (-0.22 per 10^5 swaps), alongside:
  1. Short-horizon equal weights [0, 23] (reproducing hpc_v3_rq2.py),
  2. Full-horizon CS-DiD swap weights [0, 125] (exact Table VII match),
  3. Full-horizon equal weights [0, 125], and
  4. Canonical g-1 baseline check on the same full-horizon CS-DiD weights.

Uses unmodified frozen `causal/rq2_confirm_analysis.py` loader and 999 validator-clustered
bootstrap replicates (seed 20261228).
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
from scipy import optimize, stats

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "research" / "solana" / "causal"))
import rq2_confirm_analysis as rq2  # noqa: E402


def load_known(panel_csv: Path, bam_gz: Path):
    rows = []
    with open(panel_csv, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append((
                r["leader"], int(r["epoch"]), int(r["slots"]),
                int(r["swaps"]), int(r["cases"]),
            ))
    st, b0, first_bam = rq2.load_bam(str(bam_gz))
    known = []
    for l, e, sl, sw, ca in rows:
        if not l or l == "CONFLICT" or sw <= 0:
            continue
        if e < b0:
            d = 0
        elif (l, e) in st:
            d = st[(l, e)]
        else:
            continue
        known.append((l, e, d, sw, ca, sl))
    return known, first_bam


def eval_cs_bins(rlist, first_bam: dict, mode: str = "pre24_mean"):
    """Compute CS-DiD 6-epoch event-time bin ATTs and bin swap weights."""
    per = 1e5
    ctrl_num = C.defaultdict(float)
    ctrl_den = C.defaultdict(float)
    coh_num = C.defaultdict(float)
    coh_den = C.defaultdict(float)
    for l, e, d, sw, ca, sl in rlist:
        g = first_bam.get(l)
        if g is None:
            ctrl_num[e] += ca
            ctrl_den[e] += sw
        else:
            coh_num[(g, e)] += ca
            coh_den[(g, e)] += sw

    ctrl_rate = {e: ctrl_num[e] / ctrl_den[e] for e in ctrl_den if ctrl_den[e] > 0}
    cohorts = sorted({g for g, _ in coh_den})

    bin_num = C.defaultdict(float)
    bin_den = C.defaultdict(float)
    post_tot_num = 0.0
    post_tot_den = 0.0

    for g in cohorts:
        es = sorted(e for g2, e in coh_den if g2 == g and e in ctrl_rate)
        pre_es = [e for e in es if e < g]
        if not pre_es:
            continue
        if mode == "canonical_g_minus_1":
            b_es = [pre_es[-1]]
        else:
            b_es = [e for e in pre_es if g - 24 <= e < g] or [pre_es[-1]]
        base_g = sum(coh_num[(g, e)] for e in b_es) / sum(coh_den[(g, e)] for e in b_es)
        base_c = sum(ctrl_num[e] for e in b_es) / sum(ctrl_den[e] for e in b_es)
        base_diff = base_g - base_c

        for e in es:
            w = coh_den[(g, e)]
            att_ge = (coh_num[(g, e)] / w - ctrl_rate[e]) - base_diff
            kb = ((e - g) // 6) * 6
            bin_num[kb] += att_ge * w
            bin_den[kb] += w
            if e >= g:
                post_tot_num += att_ge * w
                post_tot_den += w

    cs_bin = {kb: (bin_num[kb] / bin_den[kb]) * per for kb in sorted(bin_den) if bin_den[kb] > 0}
    cs_w = {kb: bin_den[kb] for kb in sorted(bin_den) if bin_den[kb] > 0}
    cs_post_att = (post_tot_num / post_tot_den) * per if post_tot_den > 0 else float("nan")
    return cs_bin, cs_w, cs_post_att


def max_bias_rm(delta_pre: np.ndarray, l_post: np.ndarray, post_steps: np.ndarray, mbar: float) -> float:
    """Exact worst-case bias of l_post^T delta_post under Delta^RM(Mbar).

    Pre-period bins are consecutive 6-epoch bins ending at [-6..-1] adjacent to normalized 0.
    Under |delta_{t+1} - delta_t| <= Mbar * max_{s in pre} |delta_{s+1} - delta_s|,
    with post bin t at step k_t >= 1 after reference 0, worst-case bias for non-negative
    weights l_post is Mbar * max_pre_diff * sum_t (l_post[t] * k_t).
    """
    diffs = [abs(delta_pre[i] - delta_pre[i - 1]) for i in range(1, len(delta_pre))]
    diffs.append(abs(delta_pre[-1]))
    bound = mbar * max(diffs) if diffs else 0.0
    return float(np.sum(l_post * post_steps) * bound)


def compute_rr_for_weights(
    beta_hat: np.ndarray,
    Bmat: np.ndarray,
    n_pre: int,
    l_post: np.ndarray,
    post_steps: np.ndarray,
    mbars=(0.5, 1.0, 1.5, 2.0),
):
    Sigma = np.cov(Bmat, rowvar=False)
    w_full = np.concatenate([np.zeros(n_pre), l_post])
    se_post = float(math.sqrt(max(0.0, float(w_full @ Sigma @ w_full))))
    est_post = float(w_full @ beta_hat)
    eff_horizon = float(np.sum(l_post * post_steps))

    out_bounds = {}
    for mbar in mbars:
        bias_hat = max_bias_rm(beta_hat[:n_pre], l_post, post_steps, mbar)
        ratio = bias_hat / se_post if se_post > 0 else 0.0
        cv = optimize.brentq(
            lambda c: stats.norm.sf(c - ratio) + stats.norm.cdf(-c - ratio) - 0.05,
            1.95,
            ratio + 6.0,
        )
        flci = [round(est_post - cv * se_post, 4), round(est_post + cv * se_post, 4)]

        lo_draws = []
        hi_draws = []
        for row in Bmat:
            th = float(l_post @ row[n_pre:])
            b_rm = max_bias_rm(row[:n_pre], l_post, post_steps, mbar)
            lo_draws.append(th - b_rm)
            hi_draws.append(th + b_rm)
        lo_draws.sort()
        hi_draws.sort()
        jci = [
            round(lo_draws[int(0.025 * len(lo_draws))], 4),
            round(hi_draws[int(0.975 * len(hi_draws)) - 1], 4),
        ]
        out_bounds[f"Mbar_{mbar}"] = {
            "post_est": round(est_post, 4),
            "post_se_joint": round(se_post, 4),
            "effective_post_step_horizon": round(eff_horizon, 4),
            "plugin_max_bias_rm": round(bias_hat, 4),
            "flci_95": flci,
            "joint_boot_ci95": jci,
            "includes_zero_flci": bool(flci[0] <= 0.0 <= flci[1]),
            "includes_zero_jboot": bool(jci[0] <= 0.0 <= jci[1]),
        }
    return out_bounds


def run_mode(known, first_bam: dict, mode: str, n_boot: int):
    cs_bin, cs_w, cs_post_att = eval_cs_bins(known, first_bam, mode)
    pre_bins = [kb for kb in (-24, -18, -12, -6) if kb in cs_bin]
    full_post_bins = sorted(kb for kb in cs_bin if kb >= 0)
    short_post_bins = [kb for kb in (0, 6, 12, 18) if kb in cs_bin]
    all_rr_bins = pre_bins + full_post_bins

    # Exact CS-DiD swap weights across full post-horizon [0, 125]
    tot_post_w = sum(cs_w[kb] for kb in full_post_bins)
    l_cs_full = np.array([cs_w[kb] / tot_post_w for kb in full_post_bins], dtype=float)
    l_eq_full = np.ones(len(full_post_bins), dtype=float) / len(full_post_bins)
    l_eq_short = np.ones(len(short_post_bins), dtype=float) / len(short_post_bins)

    steps_full = np.array([kb // 6 + 1 for kb in full_post_bins], dtype=float)
    steps_short = np.array([kb // 6 + 1 for kb in short_post_bins], dtype=float)

    # Verify exact algebraic identity with Table VII CS-DiD post ATT
    reconstructed_cs_att = float(l_cs_full @ np.array([cs_bin[kb] for kb in full_post_bins]))

    # 999 validator-clustered bootstrap replicates (exact same seed 20261228 as hpc_v3_rq2.py)
    by_l = C.defaultdict(list)
    for r in known:
        by_l[r[0]].append(r)
    leaders = sorted(by_l.keys())
    rng = random.Random(20261228)

    boot_full = []
    boot_short = []
    boot_cs_att_direct = []
    for _ in range(n_boot):
        samp = []
        for l in rng.choices(leaders, k=len(leaders)):
            samp.extend(by_l[l])
        b_bin, _, b_att = eval_cs_bins(samp, first_bam, mode)
        if not math.isnan(b_att):
            boot_cs_att_direct.append(b_att)
        if all(kb in b_bin for kb in pre_bins + short_post_bins):
            boot_short.append([b_bin[kb] for kb in pre_bins + short_post_bins])
        if all(kb in b_bin for kb in all_rr_bins):
            boot_full.append([b_bin[kb] for kb in all_rr_bins])

    beta_short = np.array([cs_bin[kb] for kb in pre_bins + short_post_bins], dtype=float)
    beta_full = np.array([cs_bin[kb] for kb in all_rr_bins], dtype=float)
    B_short = np.array(boot_short, dtype=float)
    B_full = np.array(boot_full, dtype=float)

    rr_short = compute_rr_for_weights(beta_short, B_short, len(pre_bins), l_eq_short, steps_short)
    rr_full_cs = compute_rr_for_weights(beta_full, B_full, len(pre_bins), l_cs_full, steps_full)
    rr_full_eq = compute_rr_for_weights(beta_full, B_full, len(pre_bins), l_eq_full, steps_full)

    boot_cs_att_direct.sort()
    return {
        "mode": mode,
        "cs_post_att_exact": round(cs_post_att, 4),
        "cs_post_att_from_bin_weights": round(reconstructed_cs_att, 4),
        "cs_post_att_boot_se": round(float(np.std(boot_cs_att_direct, ddof=1)), 4),
        "cs_post_att_boot_ci95": [
            round(boot_cs_att_direct[int(0.025 * len(boot_cs_att_direct))], 4),
            round(boot_cs_att_direct[int(0.975 * len(boot_cs_att_direct)) - 1], 4),
        ],
        "pre_bins": pre_bins,
        "full_post_bins": full_post_bins,
        "n_boot_valid_short": len(boot_short),
        "n_boot_valid_full": len(boot_full),
        "cs_full_horizon_swap_weights": {f"{kb}..{kb+5}": round(float(w), 5) for kb, w in zip(full_post_bins, l_cs_full)},
        "rr_short_0_23_equal": rr_short,
        "rr_full_0_125_cs_swap_weighted": rr_full_cs,
        "rr_full_0_125_equal": rr_full_eq,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel-confirm", type=Path, required=True)
    ap.add_argument("--bam-gz", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--n-boot", type=int, default=999)
    args = ap.parse_args()

    t0 = time.time()
    known, first_bam = load_known(args.panel_confirm, args.bam_gz)
    print(f"[P14 RR Full Horizon] Loaded known turns={len(known)}, leaders={len({r[0] for r in known})}", flush=True)

    res_p24 = run_mode(known, first_bam, "pre24_mean", args.n_boot)
    print(f"[pre24_mean] CS ATT={res_p24['cs_post_att_exact']} (reconstructed={res_p24['cs_post_att_from_bin_weights']})", flush=True)
    print(f"  short [0,23] Mbar=1.0: {res_p24['rr_short_0_23_equal']['Mbar_1.0']}", flush=True)
    print(f"  full [0,125] CS-wt Mbar=1.0: {res_p24['rr_full_0_125_cs_swap_weighted']['Mbar_1.0']}", flush=True)
    print(f"  full [0,125] Eq-wt Mbar=1.0: {res_p24['rr_full_0_125_equal']['Mbar_1.0']}", flush=True)

    res_gm1 = run_mode(known, first_bam, "canonical_g_minus_1", args.n_boot)
    print(f"[canonical_g_minus_1] CS ATT={res_gm1['cs_post_att_exact']} (reconstructed={res_gm1['cs_post_att_from_bin_weights']})", flush=True)
    print(f"  full [0,125] CS-wt Mbar=1.0: {res_gm1['rr_full_0_125_cs_swap_weighted']['Mbar_1.0']}", flush=True)

    out = {
        "version": "rq2-rr-full-horizon-v3-20261229",
        "n_boot": args.n_boot,
        "known_turns": len(known),
        "known_leaders": len({r[0] for r in known}),
        "pre24_mean": res_p24,
        "canonical_g_minus_1": res_gm1,
        "runtime_s": round(time.time() - t0, 1),
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"DONE in {out['runtime_s']}s -> {args.out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
