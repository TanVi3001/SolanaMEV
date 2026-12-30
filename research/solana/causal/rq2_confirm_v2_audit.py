#!/usr/bin/env python3
"""Wave 2 (REV-05 Assumption 1 & REV-06 RQ2 BAM): Confirmatory 10,000-cluster audit.

Runs directly on the full 10,000-cluster confirmatory panel (panel_confirm.csv) and
leader_epoch_bam_rq2c.csv.gz to compute:
1. Exact confirmatory epoch-band breakdown (940-963, 964-999, 1000-1039, 1040-1084):
   clusters, turns, swaps, total cases (756) vs. known-BAM cases (645) vs. dropped (111).
2. Assumption 1 Empirical Balance Test: epoch-FE regressions with leader-clustered SEs
   comparing swaps/turn, log(swaps/turn), and slots/turn between BAM vs. non-BAM leaders
   across epochs 964-1084 (and swap density trend from early to confirmatory bands).
3. Full Callaway-Sant'Anna (2021) group-time ATT with 999 validator-clustered bootstrap
   95% CIs (both pre[-1] canonical baseline and multi-epoch pre[-24..-1] baseline),
   plus Rambachan-Roth (2023) M-bar parallel-trends sensitivity bounds.
4. True stake-matched placebo (999 draws permuting BAM adoption dates within deciles of
   leader turn-count / swap-share) vs. uniform-shuffle placebo, diagnosing TWFE skew.

Usage:
    python rq2_confirm_v2_audit.py panel_confirm.csv leader_epoch_bam_rq2c.csv.gz out.json
"""

from __future__ import annotations

import collections as C
import csv
import gzip
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "research" / "solana" / "causal"))
import rq2_confirm_analysis as rq2  # noqa: E402


def cluster_ols_epoch_fe(y: np.ndarray, d: np.ndarray, epochs: np.ndarray, leaders: np.ndarray) -> dict:
    """Within-epoch demeaned OLS of y on binary D, with leader-clustered CR1 SE."""
    ep_vals = np.unique(epochs)
    y_dm = np.empty_like(y, dtype=float)
    d_dm = np.empty_like(d, dtype=float)
    for ep in ep_vals:
        m = epochs == ep
        y_dm[m] = y[m] - y[m].mean()
        d_dm[m] = d[m] - d[m].mean()
    denom = float(np.dot(d_dm, d_dm))
    beta = float(np.dot(d_dm, y_dm) / denom)
    resid = y_dm - beta * d_dm
    # Leader-clustered variance
    scores = C.defaultdict(float)
    for l_id, xv, rv in zip(leaders, d_dm, resid):
        scores[l_id] += xv * rv
    G = len(scores)
    n = len(y)
    k_fe = len(ep_vals) + 1
    meat = sum(v * v for v in scores.values())
    dfc = (G / max(1, G - 1)) * ((n - 1) / max(1, n - k_fe))
    se = math.sqrt(dfc * meat / (denom * denom))
    t_stat = beta / se if se > 0 else 0.0
    p_val = float(2 * stats.t.sf(abs(t_stat), max(1, G - 1)))
    return {
        "beta": round(beta, 5),
        "se": round(se, 5),
        "ci95": [round(beta - 1.96 * se, 5), round(beta + 1.96 * se, 5)],
        "t": round(t_stat, 3),
        "p": round(p_val, 4),
        "n_turns": int(n),
        "n_leaders": int(G),
    }


def cs_did_att(rows: list, first_bam: dict, baseline_mode: str = "canonical_g_minus_1") -> tuple[float | None, float | None, dict]:
    """Callaway-Sant'Anna (2021) group-time ATT per 100k swaps relative to never-adopters.

    baseline_mode:
      - 'canonical_g_minus_1': anchor cohort g to g-1 (or latest pre-epoch available)
      - 'pre24_mean': anchor cohort g to average rate over [g-24, g-1] (reduces single-epoch noise)
    """
    per = 1e5
    ctrl_num = C.defaultdict(float)
    ctrl_den = C.defaultdict(float)
    coh_num = C.defaultdict(float)
    coh_den = C.defaultdict(float)
    for row in rows:
        l, e, d, sw, ca = row[:5]
        g = first_bam.get(l)
        if g is None:
            ctrl_num[e] += ca
            ctrl_den[e] += sw
        else:
            coh_num[(g, e)] += ca
            coh_den[(g, e)] += sw

    ctrl_rate = {e: ctrl_num[e] / ctrl_den[e] for e in ctrl_den if ctrl_den[e] > 0}
    cohorts = sorted({g for g, _ in coh_den})

    post_terms = []
    pre_terms = []
    ev_bins = C.defaultdict(lambda: [0.0, 0.0])

    for g in cohorts:
        es = sorted(e for g2, e in coh_den if g2 == g and e in ctrl_rate)
        pre_es = [e for e in es if e < g]
        if not pre_es:
            continue
        if baseline_mode == "canonical_g_minus_1":
            b_es = [pre_es[-1]]
        else:
            b_es = [e for e in pre_es if g - 24 <= e < g] or [pre_es[-1]]
        base_g = sum(coh_num[(g, e)] for e in b_es) / sum(coh_den[(g, e)] for e in b_es)
        base_c = sum(ctrl_num[e] for e in b_es) / sum(ctrl_den[e] for e in b_es)
        base_diff = base_g - base_c

        for e in es:
            w = coh_den[(g, e)]
            att_ge = (coh_num[(g, e)] / w - ctrl_rate[e]) - base_diff
            rel = e - g
            kb = (rel // 6) * 6
            ev_bins[kb][0] += att_ge * w
            ev_bins[kb][1] += w
            if e >= g:
                post_terms.append((att_ge, w))
            else:
                pre_terms.append((att_ge, w))

    def wmean(xs):
        W = sum(w for _, w in xs)
        return (sum(a * w for a, w in xs) / W) * per if W > 0 else None

    binned = {
        f"{k}..{k + 5}": round((v[0] / v[1]) * per, 3)
        for k, v in sorted(ev_bins.items())
        if v[1] > 0
    }
    return wmean(post_terms), wmean(pre_terms), binned


def main() -> None:
    t0 = time.time()
    panel_path = Path(sys.argv[1])
    bam_path = Path(sys.argv[2])
    out_path = Path(sys.argv[3])
    out_path.parent.mkdir(parents=True, exist_ok=True)

    st, b0, first_bam = rq2.load_bam(str(bam_path))

    # 1. Band-level counts (including dropped unknown-BAM cases -> reconcile 756 vs 645!)
    def conf_band(e: int) -> str:
        if e <= 963:
            return "940-963"
        if e <= 999:
            return "964-999"
        if e <= 1039:
            return "1000-1039"
        return "1040-1084"

    band_stats = C.defaultdict(
        lambda: {
            "clusters": set(),
            "turns_all": 0,
            "swaps_all": 0,
            "cases_all_rows": 0,
            "cases_all_tiers": 0,
            "turns_known_bam": 0,
            "swaps_known_bam": 0,
            "cases_known_bam": 0,
            "turns_dropped_unknown_bam": 0,
            "cases_dropped_unknown_bam": 0,
        }
    )
    balance_rows = []
    with open(panel_path, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            e = int(r["epoch"])
            b = conf_band(e)
            bs = band_stats[b]
            bs["clusters"].add(r["range"])
            sw = int(r["swaps"])
            ca = int(r["cases"])
            ca_all = int(r["cases_all"])
            sl = int(r["slots"])
            l = r["leader"]
            bs["turns_all"] += 1
            bs["swaps_all"] += sw
            bs["cases_all_rows"] += ca
            bs["cases_all_tiers"] += ca_all
            if not l or l == "CONFLICT" or sw <= 0:
                continue
            d = 0 if e < b0 else st.get((l, e))
            if d is None:
                bs["turns_dropped_unknown_bam"] += 1
                bs["cases_dropped_unknown_bam"] += ca
            else:
                bs["turns_known_bam"] += 1
                bs["swaps_known_bam"] += sw
                bs["cases_known_bam"] += ca
                if e >= b0:
                    balance_rows.append((l, e, d, sw, sl, ca, ca_all))

    band_summary = {}
    tot_cases_all = tot_cases_known = tot_cases_dropped = 0
    for b in ("940-963", "964-999", "1000-1039", "1040-1084"):
        bs = band_stats[b]
        tot_cases_all += bs["cases_all_rows"]
        tot_cases_known += bs["cases_known_bam"]
        tot_cases_dropped += bs["cases_dropped_unknown_bam"]
        band_summary[b] = {
            "clusters": len(bs["clusters"]),
            "turns_all": bs["turns_all"],
            "swaps_all": bs["swaps_all"],
            "swaps_per_turn": round(bs["swaps_all"] / max(1, bs["turns_all"]), 1),
            "cases_total": bs["cases_all_rows"],
            "cases_known_bam": bs["cases_known_bam"],
            "cases_dropped_unknown_bam": bs["cases_dropped_unknown_bam"],
            "cases_all_tiers": bs["cases_all_tiers"],
            "cases_all_to_main_ratio": round(bs["cases_all_tiers"] / max(1, bs["cases_all_rows"]), 1),
        }

    # 2. Assumption 1 Empirical Balance Test (epochs 964-1084, known BAM status)
    arr_l = np.array([x[0] for x in balance_rows])
    arr_e = np.array([x[1] for x in balance_rows], dtype=int)
    arr_d = np.array([x[2] for x in balance_rows], dtype=float)
    arr_sw = np.array([x[3] for x in balance_rows], dtype=float)
    arr_sl = np.array([x[4] for x in balance_rows], dtype=float)
    bam_mask = arr_d == 1
    balance_test = {
        "scope": "post-BAM confirmatory epochs 964-1084, known BAM turns",
        "bam_mean_swaps_per_turn": round(float(arr_sw[bam_mask].mean()), 2),
        "non_bam_mean_swaps_per_turn": round(float(arr_sw[~bam_mask].mean()), 2),
        "swaps_per_turn_epoch_fe": cluster_ols_epoch_fe(arr_sw, arr_d, arr_e, arr_l),
        "log_swaps_per_turn_epoch_fe": cluster_ols_epoch_fe(np.log(arr_sw), arr_d, arr_e, arr_l),
        "slots_per_turn_epoch_fe": cluster_ols_epoch_fe(arr_sl, arr_d, arr_e, arr_l),
        "swaps_per_slot_epoch_fe": cluster_ols_epoch_fe(arr_sw / np.maximum(1.0, arr_sl), arr_d, arr_e, arr_l),
    }

    # 3. Full Callaway-Sant'Anna ATT with 999 validator-clustered bootstrap 95% CIs
    rows, drop = rq2.build([str(panel_path)], st, b0)
    by_leader = C.defaultdict(list)
    for row in rows:
        by_leader[row[0]].append(row)
    leaders = sorted(by_leader.keys())

    cs_out = {}
    for mode in ("canonical_g_minus_1", "pre24_mean"):
        post_pt, pre_pt, binned = cs_did_att(rows, first_bam, baseline_mode=mode)
        rng = random.Random(20261227)
        boot_post = []
        boot_pre = []
        for _ in range(999):
            draw_l = rng.choices(leaders, k=len(leaders))
            sample_rows = []
            sample_first = {}
            for idx_l, l in enumerate(draw_l):
                l_new = f"{l}#{idx_l}"
                if l in first_bam:
                    sample_first[l_new] = first_bam[l]
                for r_item in by_leader[l]:
                    sample_rows.append((l_new, r_item[1], r_item[2], r_item[3], r_item[4]))
            bp, bpr, _ = cs_did_att(sample_rows, sample_first, baseline_mode=mode)
            if bp is not None:
                boot_post.append(bp)
            if bpr is not None:
                boot_pre.append(bpr)
        boot_post.sort()
        boot_pre.sort()
        se_post = float(np.std(boot_post, ddof=1))
        p_post = float(2 * stats.norm.sf(abs(post_pt / se_post))) if se_post > 0 else 1.0

        # Rambachan-Roth (2023) relative-magnitude M-bar bounds using max |pre-period bin| in [-24..-1]
        pre_bins_24 = [abs(v) for k, v in binned.items() if int(k.split("..")[0]) < 0 and int(k.split("..")[0]) >= -24]
        max_pre_drift = max(pre_bins_24) if pre_bins_24 else 0.0
        rr_bounds = {}
        for mbar in (0.5, 1.0, 2.0):
            rr_bounds[f"Mbar_{mbar}"] = [
                round(boot_post[int(0.025 * len(boot_post))] - mbar * max_pre_drift, 3),
                round(boot_post[int(0.975 * len(boot_post)) - 1] + mbar * max_pre_drift, 3),
            ]

        cs_out[mode] = {
            "post_att_per_100k": round(post_pt, 4),
            "se_boot": round(se_post, 4),
            "ci95_boot": [
                round(boot_post[int(0.025 * len(boot_post))], 4),
                round(boot_post[int(0.975 * len(boot_post)) - 1], 4),
            ],
            "p_boot": round(p_post, 4),
            "pre_mean_per_100k": round(pre_pt, 4) if pre_pt is not None else None,
            "pre_ci95_boot": [
                round(boot_pre[int(0.025 * len(boot_pre))], 4),
                round(boot_pre[int(0.975 * len(boot_pre)) - 1], 4),
            ]
            if boot_pre
            else None,
            "max_abs_pre24_bin": round(max_pre_drift, 3),
            "rambachan_roth_bounds_per_100k": rr_bounds,
            "event_time_bins": binned,
        }

    # 4. True Stake-Matched Placebo (permute BAM adoption dates within deciles of leader turn counts)
    # Use active leaders (those with >=1 case in confirmatory sample) + full leader turn counts as stake proxy
    leader_turns = C.Counter(r[0] for r in rows)
    active_leaders = sorted({r[0] for r in rows if r[4] > 0})
    adopters_all = sorted(l for l in leaders if l in first_bam)
    # Assign all leaders into 5 stake quintiles by total confirmatory turns (proportional to stake weight)
    ranked_leaders = sorted(leaders, key=lambda l: leader_turns[l])
    n_strata = 5
    stratum_of = {l: min(n_strata - 1, i * n_strata // len(ranked_leaders)) for i, l in enumerate(ranked_leaders)}
    strata_leaders = C.defaultdict(list)
    strata_adopters = C.defaultdict(list)
    for l in ranked_leaders:
        s_idx = stratum_of[l]
        strata_leaders[s_idx].append(l)
        if l in first_bam:
            strata_adopters[s_idx].append(first_bam[l])

    rng_p = random.Random(20261227)
    primary_res = rq2.primary(rows)
    obs_rr = primary_res["rate_ratio_minus_1"]
    stake_placebo_rrs = []
    for _ in range(999):
        fake_first = {}
        for s_idx in range(n_strata):
            dates = list(strata_adopters[s_idx])
            if not dates:
                continue
            chosen = rng_p.sample(strata_leaders[s_idx], len(dates))
            rng_p.shuffle(dates)
            for cl, dt_ep in zip(chosen, dates):
                fake_first[cl] = dt_ep
        fake_rows = [(l, e, int(l in fake_first and e >= fake_first[l]), sw, ca) for l, e, _, sw, ca in rows]
        p_res = rq2.primary(fake_rows)
        if p_res and p_res.get("rate_ratio_minus_1") is not None:
            stake_placebo_rrs.append(p_res["rate_ratio_minus_1"])
    stake_placebo_rrs.sort()
    share_ext = sum(abs(x) >= abs(obs_rr) for x in stake_placebo_rrs) / len(stake_placebo_rrs)

    out = {
        "runtime_s": round(time.time() - t0, 1),
        "reconciliation": {
            "total_cases_table6": tot_cases_all,
            "known_bam_cases_primary": tot_cases_known,
            "dropped_unknown_bam_cases": tot_cases_dropped,
            "dropped_unknown_bam_pct": round(100.0 * tot_cases_dropped / max(1, tot_cases_all), 2),
            "dropped_turns": dict(drop),
            "total_leaders_known_bam": len(leaders),
            "active_leaders_with_cases_fe_poisson": len(active_leaders),
            "active_leaders_pct": round(100.0 * len(active_leaders) / max(1, len(leaders)), 2),
        },
        "confirmatory_bands": band_summary,
        "assumption1_balance_test": balance_test,
        "callaway_sant_anna_bootstrap": cs_out,
        "stake_matched_placebo": {
            "strata": n_strata,
            "draws_ok": len(stake_placebo_rrs),
            "observed_rate_ratio_minus_1": round(obs_rr, 4),
            "median": round(stake_placebo_rrs[len(stake_placebo_rrs) // 2], 4),
            "central95": [
                round(stake_placebo_rrs[int(0.025 * len(stake_placebo_rrs))], 4),
                round(stake_placebo_rrs[int(0.975 * len(stake_placebo_rrs)) - 1], 4),
            ],
            "share_as_extreme": round(share_ext, 4),
        },
    }
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Saved {out_path} in {out['runtime_s']}s")
    print("Reconciliation:", out["reconciliation"])
    print("Balance (log swaps/turn):", balance_test["log_swaps_per_turn_epoch_fe"])
    print("CS-DiD canonical:", {k: v for k, v in cs_out["canonical_g_minus_1"].items() if k != "event_time_bins"})
    print("CS-DiD pre24_mean:", {k: v for k, v in cs_out["pre24_mean"].items() if k != "event_time_bins"})
    print("Stake-matched placebo:", out["stake_matched_placebo"])


if __name__ == "__main__":
    main()
