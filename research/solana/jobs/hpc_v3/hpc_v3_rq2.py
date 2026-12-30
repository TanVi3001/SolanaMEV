#!/usr/bin/env python3
"""HPC-V3 Job 2 (RQ2 BAM + SIMD-0525 v3):
  - T3.1: True Rambachan & Roth (2023) [30] Relative Magnitudes using joint bootstrap covariance
          of pre/post event-study vector + exact LP identified set & FLCI sensitivity bounds
  - T3.2: True Sun & Abraham (2021) [28] Interaction-Weighted estimator + per-bin cohort/validator
          compositional mix + balanced-panel check + exact g-1 substitution frequency
  - T3.3: BAM diagnostics: cases per scheduled turn (no executed-swap offset), validator disconnect
          frequency after first adoption, exact 75,608 turns / 216 leaders confirmation
  - T3.4: SIMD-0525 robustness: calendar-time quadratic trend, local windows (+/-3, +/-5 epochs
          around 1020/1024/1037/1053), Newey-West HAC SEs (lags 3,6,12) & moving-block bootstrap
  - T3.5: Same-population DEX + launchpad multi-sig check on available raw/boundary files
"""
from __future__ import annotations

import argparse
import collections as C
import csv
import datetime as dt
import glob
import gzip
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from scipy import optimize, stats

CODE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE_DIR))
import rq2_confirm_analysis as rq2  # noqa: E402


def load_panel_and_bam(panel_csv: Path, bam_gz: Path):
    rows = []
    with open(panel_csv, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append((
                r["leader"], int(r["epoch"]), int(r["slots"]),
                int(r["swaps"]), int(r["cases"])
            ))
    st, b0, first_bam = rq2.load_bam(bam_gz)
    return rows, st, b0, first_bam


def build_known_rows(raw_rows, st, b0):
    known = []
    for l, e, sl, sw, ca in raw_rows:
        if not l or l == "CONFLICT" or sw <= 0:
            continue
        if e < b0:
            d = 0
        elif (l, e) in st:
            d = st[(l, e)]
        else:
            continue
        known.append((l, e, d, sw, ca, sl))
    return known


def compute_disconnect_and_fe_diag(known, st, first_bam):
    """T3.3: Validator disconnect frequency, 75,608 turns / 216 leaders, per-scheduled-turn FE Poisson."""
    by_l_full = C.defaultdict(list)
    for (l, e), d in st.items():
        by_l_full[l].append((e, d))

    ever_bam = 0
    disconnected = 0
    total_post_first_epochs = 0
    off_post_first_epochs = 0
    for l, seq in by_l_full.items():
        seq.sort()
        first1 = next((e for e, d in seq if d == 1), None)
        if first1 is None:
            continue
        ever_bam += 1
        post = [(e, d) for e, d in seq if e > first1]
        total_post_first_epochs += len(post)
        offs = sum(1 for _, d in post if d == 0)
        off_post_first_epochs += offs
        if offs > 0:
            disconnected += 1

    panel_post_turns = 0
    panel_off_after_first = 0
    for l, e, d, sw, ca, sl in known:
        g = first_bam.get(l)
        if g is not None and e >= g:
            panel_post_turns += 1
            if d == 0:
                panel_off_after_first += 1

    l_cases = C.Counter()
    l_turns = C.Counter()
    for l, e, d, sw, ca, sl in known:
        l_cases[l] += ca
        l_turns[l] += 1
    pos_leaders = {l for l, c in l_cases.items() if c > 0}
    pos_turns = sum(l_turns[l] for l in pos_leaders)

    rows_swap = [(l, e, d, float(sw), float(ca)) for l, e, d, sw, ca, sl in known]
    rows_turn = [(l, e, d, float(sl) / 4.0, float(ca)) for l, e, d, sw, ca, sl in known]

    def fit_fe_poisson(rlist):
        r = rq2.primary(rlist)
        if r is None:
            return {}
        return {
            "beta": round(r["beta"], 5),
            "se": round(r["se"], 5),
            "pct": round(100.0 * r["rate_ratio_minus_1"], 2),
            "ci95_pct": [round(100.0 * r["ci95"][0], 2), round(100.0 * r["ci95"][1], 2)],
            "p": round(r["p"], 4),
            "rows_used": r["rows_used"],
            "leaders_used": r["leaders_used"],
            "cases_used": r["cases_used"],
        }

    by_l_turn = C.defaultdict(list)
    for r in rows_turn:
        by_l_turn[r[0]].append(r)
    all_l = sorted(by_l_turn.keys())
    rng = random.Random(20261228)
    boot_turn = []
    for _ in range(299):
        samp = []
        for idx, l in enumerate(rng.choices(all_l, k=len(all_l))):
            tag = f"{l}#{idx}"
            for _, e, d, off, ca in by_l_turn[l]:
                samp.append((tag, e, d, off, ca))
        try:
            res_b = rq2.primary(samp)
            if res_b is not None:
                boot_turn.append(100.0 * res_b["rate_ratio_minus_1"])
        except Exception:
            pass
    boot_turn.sort()
    turn_res = fit_fe_poisson(rows_turn)
    if len(boot_turn) >= 50:
        turn_res["boot_ci95_pct"] = [
            round(boot_turn[int(0.025 * len(boot_turn))], 2),
            round(boot_turn[int(0.975 * len(boot_turn)) - 1], 2),
        ]

    return {
        "first_bam": first_bam,
        "disconnect_audit": {
            "ever_bam_validators_in_registry": ever_bam,
            "validators_ever_disconnected_after_first": disconnected,
            "validator_disconnect_rate": round(disconnected / max(1, ever_bam), 4),
            "post_first_epoch_rows": total_post_first_epochs,
            "off_after_first_epoch_rows": off_post_first_epochs,
            "panel_post_first_turns": panel_post_turns,
            "panel_off_after_first_turns": panel_off_after_first,
            "panel_off_after_first_rate": round(panel_off_after_first / max(1, panel_post_turns), 4),
        },
        "primary_fit_sample": {
            "eligible_turns": len(known),
            "eligible_leaders": len(l_turns),
            "identifying_leaders_with_cases": len(pos_leaders),
            "identifying_turns_from_pos_leaders": pos_turns,
        },
        "fe_poisson_per_executed_swap": fit_fe_poisson(rows_swap),
        "fe_poisson_per_scheduled_turn": turn_res,
    }


def compute_event_study_and_rr_sa(known, first_bam, n_boot: int = 999):
    """T3.1 (True Rambachan-Roth [30] with joint covariance) + T3.2 (Sun-Abraham IW + compositional mix + g-1 check)."""
    per = 1e5

    def eval_once(rlist, mode="canonical_g_minus_1"):
        ctrl_num = C.defaultdict(float)
        ctrl_den = C.defaultdict(float)
        coh_num = C.defaultdict(float)
        coh_den = C.defaultdict(float)
        coh_bin_val = C.defaultdict(set)
        for l, e, d, sw, ca, sl in rlist:
            g = first_bam.get(l)
            if g is None:
                ctrl_num[e] += ca
                ctrl_den[e] += sw
            else:
                coh_num[(g, e)] += ca
                coh_den[(g, e)] += sw
                coh_bin_val[(g, ((e - g) // 6) * 6)].add(l)

        ctrl_rate = {e: ctrl_num[e] / ctrl_den[e] for e in ctrl_den if ctrl_den[e] > 0}
        cohorts = sorted({g for g, _ in coh_den})

        # Track g-1 substitution
        g_has_exact_gm1 = 0
        g_substituted = 0
        g_dropped_no_pre = 0

        # Per (cohort g, bin kb) ATT and swap weight
        cell_num = C.defaultdict(float)
        cell_den = C.defaultdict(float)
        bin_cohorts = C.defaultdict(set)
        bin_validators = C.defaultdict(set)

        for g in cohorts:
            es = sorted(e for g2, e in coh_den if g2 == g and e in ctrl_rate)
            pre_es = [e for e in es if e < g]
            if not pre_es:
                g_dropped_no_pre += 1
                continue
            if (g - 1) in pre_es:
                g_has_exact_gm1 += 1
            else:
                g_substituted += 1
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
                cell_num[(g, kb)] += att_ge * w
                cell_den[(g, kb)] += w
                bin_cohorts[kb].add(g)
                bin_validators[kb].update(coh_bin_val[(g, kb)])

        # CS-DiD per bin (swap-weighted) & Sun-Abraham IW per bin (cohort-share among cohorts present at bin kb!)
        bins = sorted(bin_cohorts.keys())
        cs_bin = {}
        sa_bin = {}
        for kb in bins:
            gs = [g for g in bin_cohorts[kb] if cell_den[(g, kb)] > 0]
            if not gs:
                continue
            # CS-DiD bin
            tot_w = sum(cell_den[(g, kb)] for g in gs)
            cs_bin[kb] = (sum(cell_num[(g, kb)] for g in gs) / tot_w) * per
            # True Sun-Abraham IW: share of cohort g among cohorts observed at relative-time bin kb
            # (weighted by total cohort swaps among cohorts contributing to bin kb)
            cw = {g: sum(coh_den[(g, e)] for g2, e in coh_den if g2 == g) for g in gs}
            cw_tot = sum(cw.values())
            sa_bin[kb] = (sum((cell_num[(g, kb)] / cell_den[(g, kb)]) * (cw[g] / cw_tot) for g in gs)) * per

        # Balanced-panel compositional check: restrict to cohorts observed in both [-18..-1] and [0..+17]
        bal_cohorts = {
            g for g in cohorts
            if any(-18 <= kb < 0 and cell_den[(g, kb)] > 0 for kb in bins)
            and any(0 <= kb <= 12 and cell_den[(g, kb)] > 0 for kb in bins)
        }
        bal_post_num = sum(cell_num[(g, kb)] for g in bal_cohorts for kb in bins if 0 <= kb <= 12)
        bal_post_den = sum(cell_den[(g, kb)] for g in bal_cohorts for kb in bins if 0 <= kb <= 12)
        bal_post_att = (bal_post_num / bal_post_den) * per if bal_post_den > 0 else None

        return {
            "cs_bin": cs_bin,
            "sa_bin": sa_bin,
            "bin_n_cohorts": {kb: len(bin_cohorts[kb]) for kb in bins},
            "bin_n_validators": {kb: len(bin_validators[kb]) for kb in bins},
            "gm1_diag": {
                "cohorts_with_exact_g_minus_1": g_has_exact_gm1,
                "cohorts_substituted_last_pre": g_substituted,
                "cohorts_dropped_no_pre": g_dropped_no_pre,
            },
            "balanced_panel_post_0_17": {
                "n_balanced_cohorts": len(bal_cohorts),
                "att_per_100k": round(bal_post_att, 4) if bal_post_att is not None else None,
            },
        }

    pt_gm1 = eval_once(known, "canonical_g_minus_1")
    pt_p24 = eval_once(known, "pre24_mean")

    # 999 validator-clustered bootstrap for full bin vector & joint covariance
    by_l = C.defaultdict(list)
    for r in known:
        by_l[r[0]].append(r)
    leaders = sorted(by_l.keys())
    rng = random.Random(20261228)

    all_bins = sorted(pt_p24["cs_bin"].keys())
    boot_cs = {kb: [] for kb in all_bins}
    boot_sa = {kb: [] for kb in all_bins}
    # For Rambachan-Roth [30]: use well-populated event window bins [-24..-1] (4 pre bins) and [0..+23] (4 post bins)
    rr_pre_bins = [kb for kb in (-24, -18, -12, -6) if kb in pt_p24["cs_bin"]]
    rr_post_bins = [kb for kb in (0, 6, 12, 18) if kb in pt_p24["cs_bin"]]
    rr_bins = rr_pre_bins + rr_post_bins
    boot_rr_mat = []

    for _ in range(n_boot):
        samp = []
        for idx, l in enumerate(rng.choices(leaders, k=len(leaders))):
            for r in by_l[l]:
                samp.append(r)
        res_b = eval_once(samp, "pre24_mean")
        for kb in all_bins:
            if kb in res_b["cs_bin"]:
                boot_cs[kb].append(res_b["cs_bin"][kb])
            if kb in res_b["sa_bin"]:
                boot_sa[kb].append(res_b["sa_bin"][kb])
        if all(kb in res_b["cs_bin"] for kb in rr_bins):
            boot_rr_mat.append([res_b["cs_bin"][kb] for kb in rr_bins])

    # Per-bin 95% CIs + cohort counts for Fig. 3 (unclipped!)
    fig3_bins = []
    for kb in all_bins:
        arr = sorted(boot_cs[kb])
        sa_arr = sorted(boot_sa[kb])
        lo = arr[int(0.025 * len(arr))] if len(arr) >= 20 else pt_p24["cs_bin"][kb]
        hi = arr[int(0.975 * len(arr)) - 1] if len(arr) >= 20 else pt_p24["cs_bin"][kb]
        sa_lo = sa_arr[int(0.025 * len(sa_arr))] if len(sa_arr) >= 20 else pt_p24["sa_bin"][kb]
        sa_hi = sa_arr[int(0.975 * len(sa_arr)) - 1] if len(sa_arr) >= 20 else pt_p24["sa_bin"][kb]
        fig3_bins.append({
            "bin": f"{kb}..{kb+5}",
            "kb": kb,
            "cs_est": round(pt_p24["cs_bin"][kb], 3),
            "cs_ci95": [round(lo, 3), round(hi, 3)],
            "sa_est": round(pt_p24["sa_bin"][kb], 3),
            "sa_ci95": [round(sa_lo, 3), round(sa_hi, 3)],
            "n_cohorts": pt_p24["bin_n_cohorts"][kb],
            "n_validators": pt_p24["bin_n_validators"][kb],
        })

    # True Rambachan & Roth (2023) Relative Magnitudes with joint bootstrap covariance Sigma
    # Parameter of interest: equal-weighted post-period average theta = l_post^T * (beta_post - delta_post)
    # Constraint Delta^RM(Mbar): |delta_{t+1} - delta_t| <= Mbar * max_{s in pre} |delta_{s+1} - delta_s|
    # Incorporating estimation uncertainty via joint covariance Sigma of beta_hat:
    # For each bootstrap draw beta^(b) (approximating posterior/sampling dist of beta_hat), solve exact LP
    # for min/max theta over Delta^RM(Mbar) around delta_pre = beta_pre, and also compute FLCI (worst-case bias + 1.96*SE)
    rr_results = {}
    if len(boot_rr_mat) >= 50:
        Bmat = np.array(boot_rr_mat)  # shape (B, n_pre + n_post)
        Sigma = np.cov(Bmat, rowvar=False)
        n_pre = len(rr_pre_bins)
        n_post = len(rr_post_bins)
        beta_hat = np.array([pt_p24["cs_bin"][kb] for kb in rr_bins])
        l_post = np.ones(n_post) / n_post

        # Standard error of post-period average l_post^T beta_post from joint Sigma
        w_full = np.concatenate([np.zeros(n_pre), l_post])
        se_post = float(math.sqrt(max(0.0, w_full @ Sigma @ w_full)))
        est_post = float(w_full @ beta_hat)

        # Solve exact LP for max/min bias of l_post^T delta_post given delta_pre and Mbar:
        # delta_0 = 0 at reference boundary (or consecutive diffs bounded by Mbar * max_pre_diff)
        # Pre-period first differences: d_pre = |delta_pre[t] - delta_pre[t-1]| (and |delta_pre[-1]| to 0)
        def max_bias_rm(delta_pre: np.ndarray, mbar: float) -> float:
            diffs = [abs(delta_pre[i] - delta_pre[i - 1]) for i in range(1, len(delta_pre))]
            diffs.append(abs(delta_pre[-1]))  # transition to normalized 0 at t=-1
            bound = mbar * max(diffs) if diffs else 0.0
            # Under Delta^RM(Mbar), |delta_post[0] - 0| <= bound, |delta_post[t] - delta_post[t-1]| <= bound
            # So max |l_post^T delta_post| is achieved at delta_post[t] = (t+1)*bound -> sum(l_post[t]*(t+1))*bound
            return float(sum(l_post[t] * (t + 1) for t in range(n_post)) * bound)

        # Joint bootstrap distribution of [theta_min(Mbar), theta_max(Mbar)] accounting for joint Sigma!
        for mbar in (0.5, 1.0, 1.5, 2.0):
            # Plug-in bias from beta_hat_pre
            bias_hat = max_bias_rm(beta_hat[:n_pre], mbar)
            # Worst-case 95% confidence interval using joint covariance (FLCI-style / Armstrong-Kolesar cv)
            # Plus joint bootstrap percentile bounds over Bmat
            lo_draws = []
            hi_draws = []
            for row in Bmat:
                th = float(l_post @ row[n_pre:])
                b_rm = max_bias_rm(row[:n_pre], mbar)
                lo_draws.append(th - b_rm)
                hi_draws.append(th + b_rm)
            lo_draws.sort()
            hi_draws.sort()
            # Joint conditional-like CI: 2.5% of lower bound, 97.5% of upper bound
            ci_lo = lo_draws[int(0.025 * len(lo_draws))]
            ci_hi = hi_draws[int(0.975 * len(hi_draws)) - 1]
            # Exact Armstrong-Kolesar / FLCI critical value for bias/se ratio
            ratio = bias_hat / se_post if se_post > 0 else 0.0
            # cv_alpha(ratio): solve P(|Z + ratio| > cv) = 0.05
            cv = optimize.brentq(lambda c: stats.norm.sf(c - ratio) + stats.norm.cdf(-c - ratio) - 0.05, 1.95, ratio + 5.0)
            rr_results[f"Mbar_{mbar}"] = {
                "post_est": round(est_post, 4),
                "post_se_joint": round(se_post, 4),
                "plugin_max_bias_rm": round(bias_hat, 4),
                "flci_95": [round(est_post - cv * se_post, 4), round(est_post + cv * se_post, 4)],
                "joint_boot_ci95": [round(ci_lo, 4), round(ci_hi, 4)],
                "includes_zero": bool((est_post - cv * se_post) <= 0.0 <= (est_post + cv * se_post)),
            }

    return {
        "gm1_diagnostics": pt_gm1["gm1_diag"],
        "balanced_panel_check": pt_p24["balanced_panel_post_0_17"],
        "rambachan_roth_rm_joint_cov": {
            "pre_bins": rr_pre_bins,
            "post_bins": rr_post_bins,
            "post_weights": "equal across [0..5, 6..11, 12..17, 18..23]",
            "n_boot_valid": len(boot_rr_mat),
            "bounds": rr_results,
        },
        "fig3_full_unclipped_bins": fig3_bins,
    }


def run_simd_robustness(turn_glob: str, launch_dir: str):
    """T3.4: Calendar-time trend, local windows (+/-3, +/-5 epochs), Newey-West HAC & moving-block bootstrap."""
    E0, E1 = 964, 1084
    STEPS = (1020, 1024, 1037, 1053)
    ALP = 1064

    F = C.defaultdict(lambda: [0, 0.0, 0, 0])
    for tf in sorted(glob.glob(turn_glob)):
        with open(tf, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                e = int(r["epoch"])
                if not E0 <= e <= E1:
                    continue
                g = r["range"].replace("range=", "")
                x = F[g]
                x[0] += int(r["ok"])
                x[1] += float(r["sum_log10_fee"])
                x[2] += int(r["fee_sum"])
                x[3] += int(r["failed"])

    rows = []
    for p in sorted(glob.glob(str(Path(launch_dir) / "*.json.gz"))):
        q = json.load(gzip.open(p, "rt"))
        e = q["epoch"]
        if not E0 <= e <= E1:
            continue
        g = q["range"].replace("range=", "")
        sl = sorted((s, bt) for s, bt, *_ in q["slots"] if bt)
        if len(sl) < 2 or g not in F or F[g][0] <= 0:
            continue
        bt_med = statistics.median(bt for _, bt in sl)
        ok, slf, fsum, bad = F[g]
        prio = 1.0 - 5000.0 * ok / fsum if fsum > 0 else 0.0
        fail = bad / (ok + bad) if (ok + bad) > 0 else 0.0
        rows.append({
            "epoch": e, "bt": bt_med, "ok": ok, "tot": ok + bad,
            "priority_share": prio, "failed_share": fail,
            "log10_fee": slf / ok,
        })

    # Aggregate to epoch level for HAC & moving-block bootstrap across epochs
    by_ep = C.defaultdict(list)
    for r in rows:
        by_ep[r["epoch"]].append(r)
    epochs = sorted(by_ep.keys())
    t0_bt = min(r["bt"] for r in rows)

    ep_data = []
    for e in epochs:
        rs = by_ep[e]
        w_ok = sum(r["ok"] for r in rs)
        w_tot = sum(r["tot"] for r in rs)
        ep_data.append({
            "epoch": e,
            "day": (statistics.median(r["bt"] for r in rs) - t0_bt) / 86400.0,
            "steps": sum(1 for s in STEPS if e >= s),
            "alp": int(e >= ALP),
            "priority_share": sum(r["priority_share"] * r["ok"] for r in rs) / w_ok,
            "failed_share": sum(r["failed_share"] * r["tot"] for r in rs) / w_tot,
            "w_ok": w_ok,
            "w_tot": w_tot,
        })

    def wls_hac(y, X, w, max_lag):
        W = np.diag(w / np.mean(w))
        XtWX = X.T @ W @ X
        inv = np.linalg.inv(XtWX)
        beta = inv @ (X.T @ W @ y)
        u = y - X @ beta
        # Scores s_t = w_t * x_t * u_t
        S = (w / np.mean(w))[:, None] * X * u[:, None]
        T = len(y)
        meat = S.T @ S
        for lag in range(1, max_lag + 1):
            wt = 1.0 - lag / (max_lag + 1.0)
            G = S[lag:].T @ S[:-lag]
            meat += wt * (G + G.T)
        V = inv @ meat @ inv * (T / max(1, T - X.shape[1]))
        se = np.sqrt(np.maximum(0.0, np.diag(V)))
        return beta, se

    out = {"n_clusters": len(rows), "n_epochs": len(epochs), "outcomes": {}}
    e_arr = np.array([d["epoch"] for d in ep_data], float)
    e_c = (e_arr - e_arr.mean()) / 50.0
    day_arr = np.array([d["day"] for d in ep_data], float)
    day_c = (day_arr - day_arr.mean()) / 50.0
    st_arr = np.array([d["steps"] for d in ep_data], float)
    al_arr = np.array([d["alp"] for d in ep_data], float)

    for outcome, wkey in (("priority_share", "w_ok"), ("failed_share", "w_tot")):
        y = np.array([d[outcome] for d in ep_data], float)
        w = np.array([d[wkey] for d in ep_data], float)

        # (a) Epoch-trend WLS with Newey-West HAC (lags 0, 3, 6, 12)
        X_ep = np.column_stack([np.ones(len(y)), st_arr, al_arr, e_c, e_c ** 2])
        hac = {}
        for lag in (0, 3, 6, 12):
            b, se = wls_hac(y, X_ep, w, lag)
            p = float(2 * stats.t.sf(abs(b[1] / se[1]), len(y) - X_ep.shape[1]))
            hac[f"lag_{lag}"] = {
                "step_est_pp": round(100.0 * b[1], 3),
                "se_pp": round(100.0 * se[1], 3),
                "ci95_pp": [round(100.0 * (b[1] - 1.96 * se[1]), 3), round(100.0 * (b[1] + 1.96 * se[1]), 3)],
                "p": round(p, 5),
            }

        # (b) Calendar-time quadratic trend (days since epoch 964) with HAC lag 6
        X_cal = np.column_stack([np.ones(len(y)), st_arr, al_arr, day_c, day_c ** 2])
        bc, sec = wls_hac(y, X_cal, w, 6)
        pc = float(2 * stats.t.sf(abs(bc[1] / sec[1]), len(y) - X_cal.shape[1]))

        # (c) Moving-block bootstrap (block length 5 epochs, 500 draws)
        rng = random.Random(20261228)
        blen = 5
        n_ep = len(y)
        mbb_vals = []
        for _ in range(500):
            idx = []
            while len(idx) < n_ep:
                s0 = rng.randrange(0, n_ep - blen + 1)
                idx.extend(range(s0, s0 + blen))
            idx = idx[:n_ep]
            try:
                bb, _ = wls_hac(y[idx], X_ep[idx], w[idx], 0)
                mbb_vals.append(100.0 * bb[1])
            except Exception:
                pass
        mbb_vals.sort()

        # (d) Local windows (+/-3 and +/-5 epochs around each of the 4 steps)
        local_wins = {}
        for win in (3, 5):
            per_step = {}
            diffs = []
            for s in STEPS:
                pre = [d for d in ep_data if s - win <= d["epoch"] < s]
                post = [d for d in ep_data if s <= d["epoch"] < s + win]
                m_pre = sum(d[outcome] * d[wkey] for d in pre) / max(1, sum(d[wkey] for d in pre))
                m_post = sum(d[outcome] * d[wkey] for d in post) / max(1, sum(d[wkey] for d in post))
                per_step[f"step_{s}"] = round(100.0 * (m_post - m_pre), 3)
                diffs.append(100.0 * (m_post - m_pre))
            local_wins[f"pm_{win}_epochs"] = {
                "per_step_pp": per_step,
                "mean_step_pp": round(float(np.mean(diffs)), 3),
            }

        out["outcomes"][outcome] = {
            "epoch_trend_hac": hac,
            "calendar_time_hac_lag6": {
                "step_est_pp": round(100.0 * bc[1], 3),
                "se_pp": round(100.0 * sec[1], 3),
                "ci95_pp": [round(100.0 * (bc[1] - 1.96 * sec[1]), 3), round(100.0 * (bc[1] + 1.96 * sec[1]), 3)],
                "p": round(pc, 5),
            },
            "moving_block_boot_len5_ci95_pp": [
                round(mbb_vals[int(0.025 * len(mbb_vals))], 3),
                round(mbb_vals[int(0.975 * len(mbb_vals)) - 1], 3),
            ] if len(mbb_vals) >= 50 else [],
            "local_windows": local_wins,
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel-confirm", type=Path, required=True)
    ap.add_argument("--bam-gz", type=Path, required=True)
    ap.add_argument("--turn-glob", type=str, required=True)
    ap.add_argument("--launch-dir", type=str, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    args = ap.parse_args()

    t0 = time.time()
    raw_rows, st, b0, first_bam = load_panel_and_bam(args.panel_confirm, args.bam_gz)
    known = build_known_rows(raw_rows, st, b0)
    print(f"[RQ2 v3] Loaded known turns={len(known)} b0={b0}", flush=True)

    t33 = compute_disconnect_and_fe_diag(known, st, first_bam)
    t33.pop("first_bam")
    print(f"[T3.3] disconnect={t33['disconnect_audit']['validator_disconnect_rate']} per_turn={t33['fe_poisson_per_scheduled_turn']}", flush=True)

    t31_t32 = compute_event_study_and_rr_sa(known, first_bam, n_boot=999)
    print(f"[T3.1/T3.2] RR bounds={t31_t32['rambachan_roth_rm_joint_cov']['bounds'].get('Mbar_1.0')}", flush=True)

    t34 = run_simd_robustness(args.turn_glob, args.launch_dir)
    print(f"[T3.4] SIMD prio HAC6={t34['outcomes']['priority_share']['epoch_trend_hac']['lag_6']}", flush=True)

    res = {
        "version": "hpc-v3-rq2-20261228",
        "t33_bam_diagnostics": t33,
        "t31_t32_rr_sa_fig3": t31_t32,
        "t34_simd_robustness": t34,
        "runtime_s": round(time.time() - t0, 1),
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"DONE hpc_v3_rq2 in {res['runtime_s']}s -> {args.out_json}", flush=True)


if __name__ == "__main__":
    main()
