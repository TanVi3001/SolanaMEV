#!/usr/bin/env python3
"""RQ2 v5 Audit (Flaws 1 & 2 — Attenuation Debiasing, Non-Absorbing DiD, Disconnect
Endogeneity, Uniform Placebo Skewness Diagnosis, and Secondary Outcome Placebos).

Runs locally on the frozen confirmatory panel (panel_confirm.csv + leader_epoch_bam_rq2c.csv.gz)
and locked JSON evidence without touching any pre-frozen CODE.sha256 script.
"""
from __future__ import annotations

import argparse
import collections as C
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "causal"))
import rq2_confirm_analysis as rq2  # noqa: E402

EV = ROOT / "validation" / "evidence"


def compute_did_m(rows: list[tuple], per: float = 1e5, weighted: bool = True) -> dict:
    """de Chaisemartin & D'Haultfoeuille (AER 2020) DID_M estimator for non-absorbing treatments.

    Aggregates turn-level observations to validator-epoch cells (l, e) with binary status D_{l,e}
    and rate Y_{l,e} = cases / swaps * per. For each consecutive epoch pair (e-1, e) where validator
    l is observed in both epochs:
      - Joiners (switchers-in): D_{l,e-1}=0 -> D_{l,e}=1, compared against stable untreated (0->0) in e
      - Leavers (switchers-out): D_{l,e-1}=1 -> D_{l,e}=0, compared against stable treated (1->1) in e
      - DID_M combines joiners (+) and leavers (-) weighted by swap exposure (or cell count).
      - Placebo DID_M^{pl} evaluates lagged changes (e-2 -> e-1) for future switchers vs stayers.
    """
    # Build validator-epoch cells
    cells = C.defaultdict(lambda: [0, 0, set()])  # (l, e) -> [cases, swaps, {D}]
    for l, e, d, s, y in rows:
        c = cells[(l, e)]
        c[0] += y
        c[1] += s
        c[2].add(d)

    ve = {}
    for (l, e), (y, s, ds) in cells.items():
        if len(ds) == 1 and s > 0:
            ve[(l, e)] = (next(iter(ds)), y / s * per, float(s))

    by_epoch = C.defaultdict(lambda: {"00": [], "01": [], "11": [], "10": []})
    for (l, e), (d1, y1, s1) in ve.items():
        prev = ve.get((l, e - 1))
        if prev is None:
            continue
        d0, y0, s0 = prev
        dy = y1 - y0
        wt = s1 if weighted else 1.0
        key = f"{d0}{d1}"
        by_epoch[e][key].append((l, dy, wt))

    def wmean(lst):
        ws = sum(x[2] for x in lst)
        if ws <= 0:
            return None, 0.0
        return sum(x[1] * x[2] for x in lst) / ws, ws

    join_num = join_w = 0.0
    leave_num = leave_w = 0.0
    n_join_cells = n_leave_cells = 0
    for e, grp in by_epoch.items():
        if grp["01"] and grp["00"]:
            m01, w01 = wmean(grp["01"])
            m00, _ = wmean(grp["00"])
            join_num += w01 * (m01 - m00)
            join_w += w01
            n_join_cells += len(grp["01"])
        if grp["10"] and grp["11"]:
            m10, w10 = wmean(grp["10"])
            m11, _ = wmean(grp["11"])
            # Switching OUT (1 -> 0): treatment effect is -(m10 - m11) = m11 - m10
            leave_num += w10 * (m11 - m10)
            leave_w += w10
            n_leave_cells += len(grp["10"])

    did_plus = join_num / join_w if join_w > 0 else float("nan")
    did_minus = leave_num / leave_w if leave_w > 0 else float("nan")
    did_m = (join_num + leave_num) / (join_w + leave_w) if (join_w + leave_w) > 0 else float("nan")

    # Placebo DID_M^{pl}: lagged change (e-2 -> e-1) for switchers at e whose status was stable at e-2==e-1
    pl_num = pl_w = 0.0
    for (l, e), (d1, _, s1) in ve.items():
        p1 = ve.get((l, e - 1))
        p2 = ve.get((l, e - 2))
        if p1 is None or p2 is None:
            continue
        if p2[0] != p1[0]:
            continue  # must be stable prior to e
    # Compute placebo epoch-by-epoch
    pl_ep = C.defaultdict(lambda: {"000": [], "001": [], "111": [], "110": []})
    for (l, e), (d1, _, s1) in ve.items():
        p1 = ve.get((l, e - 1))
        p2 = ve.get((l, e - 2))
        if p1 is None or p2 is None or p2[0] != p1[0]:
            continue
        dy_lag = p1[1] - p2[1]
        wt = p1[2] if weighted else 1.0
        pl_ep[e][f"{p2[0]}{p1[0]}{d1}"].append((l, dy_lag, wt))
    for e, grp in pl_ep.items():
        if grp["001"] and grp["000"]:
            m_sw, w_sw = wmean(grp["001"])
            m_st, _ = wmean(grp["000"])
            pl_num += w_sw * (m_sw - m_st)
            pl_w += w_sw
        if grp["110"] and grp["111"]:
            m_sw, w_sw = wmean(grp["110"])
            m_st, _ = wmean(grp["111"])
            pl_num += w_sw * (m_st - m_sw)
            pl_w += w_sw
    did_pl = pl_num / pl_w if pl_w > 0 else float("nan")

    return {
        "did_m": did_m,
        "did_joiners": did_plus,
        "did_leavers": did_minus,
        "did_placebo": did_pl,
        "n_join_cells": n_join_cells,
        "n_leave_cells": n_leave_cells,
        "join_weight_share": join_w / (join_w + leave_w) if (join_w + leave_w) > 0 else None,
    }


def _precompute_transitions(rows: list[tuple], per: float = 1e5, weighted: bool = True):
    """Pre-aggregate turn rows into validator-level transition lists for O(N_transitions) bootstrap."""
    cells = C.defaultdict(lambda: [0, 0, set()])
    for l, e, d, s, y in rows:
        c = cells[(l, e)]
        c[0] += y
        c[1] += s
        c[2].add(d)
    ve = {}
    for (l, e), (y, s, ds) in cells.items():
        if len(ds) == 1 and s > 0:
            ve[(l, e)] = (next(iter(ds)), y / s * per, float(s))

    by_l_trans = C.defaultdict(list)  # l -> [(e, key, dy, wt)]
    by_l_pl = C.defaultdict(list)     # l -> [(e, key3, dy_lag, wt)]
    for (l, e), (d1, y1, s1) in ve.items():
        p1 = ve.get((l, e - 1))
        if p1 is not None:
            d0, y0, s0 = p1
            by_l_trans[l].append((e, f"{d0}{d1}", y1 - y0, s1 if weighted else 1.0))
            p2 = ve.get((l, e - 2))
            if p2 is not None and p2[0] == d0:
                by_l_pl[l].append((e, f"{p2[0]}{d0}{d1}", y0 - p2[1], s0 if weighted else 1.0))
    return by_l_trans, by_l_pl


def _eval_did_m_from_leaders(leaders_sel: list[str], by_l_trans: dict, by_l_pl: dict) -> dict:
    # Epoch-level sums: sum_wy, sum_w, count
    ep_wy = C.defaultdict(float)
    ep_w = C.defaultdict(float)
    ep_n = C.defaultdict(int)
    eps = set()
    for l in leaders_sel:
        for e, k, dy, wt in by_l_trans.get(l, ()):
            eps.add(e)
            ek = (e, k)
            ep_wy[ek] += dy * wt
            ep_w[ek] += wt
            ep_n[ek] += 1

    join_num = join_w = leave_num = leave_w = 0.0
    n_join = n_leave = 0
    for e in eps:
        w01 = ep_w.get((e, "01"), 0.0)
        w00 = ep_w.get((e, "00"), 0.0)
        if w01 > 0 and w00 > 0:
            join_num += w01 * (ep_wy[(e, "01")] / w01 - ep_wy[(e, "00")] / w00)
            join_w += w01
            n_join += ep_n[(e, "01")]
        w10 = ep_w.get((e, "10"), 0.0)
        w11 = ep_w.get((e, "11"), 0.0)
        if w10 > 0 and w11 > 0:
            leave_num += w10 * (ep_wy[(e, "11")] / w11 - ep_wy[(e, "10")] / w10)
            leave_w += w10
            n_leave += ep_n[(e, "10")]

    pl_wy = C.defaultdict(float)
    pl_w = C.defaultdict(float)
    pl_eps = set()
    for l in leaders_sel:
        for e, k3, dy, wt in by_l_pl.get(l, ()):
            pl_eps.add(e)
            ek = (e, k3)
            pl_wy[ek] += dy * wt
            pl_w[ek] += wt
    pl_num = pl_wt = 0.0
    for e in pl_eps:
        w1 = pl_w.get((e, "001"), 0.0)
        w0 = pl_w.get((e, "000"), 0.0)
        if w1 > 0 and w0 > 0:
            pl_num += w1 * (pl_wy[(e, "001")] / w1 - pl_wy[(e, "000")] / w0)
            pl_wt += w1
        w1 = pl_w.get((e, "110"), 0.0)
        w0 = pl_w.get((e, "111"), 0.0)
        if w1 > 0 and w0 > 0:
            pl_num += w1 * (pl_wy[(e, "111")] / w0 - pl_wy[(e, "110")] / w1)
            pl_wt += w1

    return {
        "did_m": (join_num + leave_num) / (join_w + leave_w) if (join_w + leave_w) > 0 else float("nan"),
        "did_joiners": join_num / join_w if join_w > 0 else float("nan"),
        "did_leavers": leave_num / leave_w if leave_w > 0 else float("nan"),
        "did_placebo": pl_num / pl_wt if pl_wt > 0 else float("nan"),
        "n_join_cells": n_join,
        "n_leave_cells": n_leave,
        "join_weight_share": join_w / (join_w + leave_w) if (join_w + leave_w) > 0 else None,
    }


def boot_did_m(rows: list[tuple], n_boot: int = 999, seed: int = 20261231, weighted: bool = True) -> dict:
    by_l_trans, by_l_pl = _precompute_transitions(rows, weighted=weighted)
    leaders = sorted({r[0] for r in rows})
    pt = _eval_did_m_from_leaders(leaders, by_l_trans, by_l_pl)
    rng = random.Random(seed)
    nL = len(leaders)

    draws_m, draws_j, draws_lv, draws_pl = [], [], [], []
    for _ in range(n_boot):
        sel = [leaders[rng.randrange(nL)] for _ in range(nL)]
        r = _eval_did_m_from_leaders(sel, by_l_trans, by_l_pl)
        if math.isfinite(r["did_m"]):
            draws_m.append(r["did_m"])
        if math.isfinite(r["did_joiners"]):
            draws_j.append(r["did_joiners"])
        if math.isfinite(r["did_leavers"]):
            draws_lv.append(r["did_leavers"])
        if math.isfinite(r["did_placebo"]):
            draws_pl.append(r["did_placebo"])

    def ci_and_p(val, arr):
        a = np.array(arr, float)
        lo, hi = float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))
        se = float(a.std(ddof=1))
        p = float(2 * stats.norm.sf(abs(val / se))) if se > 0 else 1.0
        return {"est": round(val, 4), "se": round(se, 4), "ci95": [round(lo, 4), round(hi, 4)], "p": round(p, 4)}

    return {
        "weighted": weighted,
        "n_boot": n_boot,
        "n_join_cells": pt["n_join_cells"],
        "n_leave_cells": pt["n_leave_cells"],
        "join_weight_share": round(pt["join_weight_share"], 4),
        "did_m": ci_and_p(pt["did_m"], draws_m),
        "did_joiners": ci_and_p(pt["did_joiners"], draws_j),
        "did_leavers": ci_and_p(pt["did_leavers"], draws_lv),
        "did_placebo": ci_and_p(pt["did_placebo"], draws_pl),
    }


def disconnect_endogeneity_audit(rows: list[tuple], first: dict) -> dict:
    """Test whether post-adoption BAM disconnection (D=0 after e > first[l]) correlates with:
    (1) epoch network swap density, (2) epoch network strict-rule MEV rate,
    (3) validator's own log swap volume in epoch e, and (4) validator's lagged MEV rate at e-1.
    Runs linear probability model with validator fixed effects & validator-clustered SEs.
    """
    # Epoch totals
    ep_sw = C.defaultdict(float)
    ep_cases = C.defaultdict(float)
    ep_turns = C.defaultdict(int)
    ve = C.defaultdict(lambda: [0, 0, set(), 0])  # cases, swaps, {D}, turns
    for l, e, d, s, y in rows:
        ep_sw[e] += s
        ep_cases[e] += y
        ep_turns[e] += 1
        c = ve[(l, e)]
        c[0] += y
        c[1] += s
        c[2].add(d)
        c[3] += 1

    cell = {}
    for (l, e), (y, s, ds, trn) in ve.items():
        if len(ds) == 1 and s > 0:
            cell[(l, e)] = (next(iter(ds)), y / s * 1e5, s, trn)

    # Collect post-first-adoption cells (e > first[l]) for ever-BAM validators
    obs = []
    for (l, e), (d, rate, s, trn) in cell.items():
        g = first.get(l)
        if g is None or e <= g:
            continue
        prev = cell.get((l, e - 1))
        lag_rate = prev[1] if prev is not None else float("nan")
        ep_sw_per_turn = ep_sw[e] / max(1, ep_turns[e])
        ep_mev_rate = ep_cases[e] / max(1.0, ep_sw[e]) * 1e5
        own_sw_per_turn = s / max(1, trn)
        obs.append({
            "l": l, "e": e,
            "off_bam": 1.0 - float(d),
            "log_ep_sw_turn": math.log(ep_sw_per_turn),
            "ep_mev_rate": ep_mev_rate,
            "log_own_sw_turn": math.log(own_sw_per_turn),
            "lag_own_mev_rate": lag_rate,
        })

    def fe_lpm(data: list[dict], x_col: str) -> dict:
        sub = [r for r in data if math.isfinite(r[x_col])]
        # Demean within validator l (validator FE)
        by_l = C.defaultdict(list)
        for r in sub:
            by_l[r["l"]].append(r)
        xs, ys, ls = [], [], []
        for idx, (l, grp) in enumerate(by_l.items()):
            if len(grp) < 2:
                continue
            mx = sum(r[x_col] for r in grp) / len(grp)
            my = sum(r["off_bam"] for r in grp) / len(grp)
            for r in grp:
                xs.append(r[x_col] - mx)
                ys.append(r["off_bam"] - my)
                ls.append(idx)
        x = np.array(xs, float)
        y = np.array(ys, float)
        g = np.array(ls, int)
        # Standardize x for interpretable 1-SD effect on P(disconnect)
        sd_x = float(np.std([r[x_col] for r in sub]))
        x_std = x / sd_x if sd_x > 1e-12 else x
        denom = float(x_std @ x_std)
        beta = float((x_std @ y) / denom)
        resid = y - beta * x_std
        # Validator-clustered CR1 SE
        nG = len(set(ls))
        scores = np.bincount(g, weights=x_std * resid)
        v = float(np.sum(scores ** 2)) / (denom ** 2) * (nG / max(1, nG - 1))
        se = math.sqrt(max(0.0, v))
        p = float(2 * stats.norm.sf(abs(beta / se))) if se > 0 else 1.0
        return {
            "n_cells": len(sub),
            "n_validators": nG,
            "beta_per_1sd_pp": round(beta * 100, 3),
            "se_pp": round(se * 100, 3),
            "p": round(p, 4),
        }

    # Also compute summary of disconnect rates and high-uptime subsample FE Poisson
    by_l_post = C.defaultdict(lambda: [0, 0])
    for r in obs:
        by_l_post[r["l"]][0] += int(r["off_bam"] == 0)
        by_l_post[r["l"]][1] += 1
    high_uptime_leaders = {l for l, (on, tot) in by_l_post.items() if on / tot >= 0.90}
    never_l = {l for l, _, _, _, _ in rows if l not in first}
    sub_rows = [r for r in rows if (r[0] in high_uptime_leaders or r[0] in never_l)]
    res_hu = rq2.primary(sub_rows)

    return {
        "n_post_adoption_cells": len(obs),
        "overall_off_bam_cell_rate": round(sum(r["off_bam"] for r in obs) / max(1, len(obs)), 4),
        "predictor_log_epoch_swap_density": fe_lpm(obs, "log_ep_sw_turn"),
        "predictor_epoch_mev_rate": fe_lpm(obs, "ep_mev_rate"),
        "predictor_log_own_swap_density": fe_lpm(obs, "log_own_sw_turn"),
        "predictor_lag_own_mev_rate": fe_lpm(obs, "lag_own_mev_rate"),
        "high_uptime_ge90pct_subsample": {
            "n_high_uptime_adopters": len(high_uptime_leaders),
            "primary_fe_poisson": {
                "est_pct": round(res_hu["rate_ratio_minus_1"] * 100, 2),
                "ci95_pct": [round(x * 100, 2) for x in res_hu["ci95"]],
                "p": round(res_hu["p"], 4),
                "cases_used": res_hu["cases_used"],
                "leaders_used": res_hu["leaders_used"],
            } if res_hu else None,
        },
    }


def uniform_placebo_skewness_diagnosis(rows: list[tuple], first: dict) -> dict:
    """Quantify why the pre-registered uniform placebo is negatively skewed [-42.7%, +1.7%]:
    Compare turn count / swap volume distribution of actual BAM adopters vs non-adopters."""
    l_turns = C.Counter()
    l_swaps = C.Counter()
    l_cases = C.Counter()
    for l, e, d, s, y in rows:
        l_turns[l] += 1
        l_swaps[l] += s
        l_cases[l] += y
    adopters = [l for l in l_turns if l in first]
    non_adopters = [l for l in l_turns if l not in first]

    def desc(ls):
        ts = np.array([l_turns[l] for l in ls], float)
        sw = np.array([l_swaps[l] for l in ls], float)
        cs = np.array([l_cases[l] for l in ls], float)
        return {
            "n_leaders": len(ls),
            "median_turns": round(float(np.median(ts)), 1),
            "mean_turns": round(float(np.mean(ts)), 1),
            "total_turns": int(ts.sum()),
            "total_cases": int(cs.sum()),
            "share_with_cases_pct": round(float((cs > 0).mean() * 100), 1),
            "pooled_rate_per_1e5": round(float(cs.sum() / sw.sum() * 1e5), 3),
        }

    return {
        "adopters": desc(adopters),
        "never_adopters": desc(non_adopters),
        "adopter_to_nonadopter_mean_turns_ratio": round(
            float(np.mean([l_turns[l] for l in adopters])) / max(1e-9, float(np.mean([l_turns[l] for l in non_adopters]))),
            2,
        ),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path, required=True)
    ap.add_argument("--bam", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    st, b0, first = rq2.load_bam(a.bam)
    rows, drop = rq2.build([a.panel], st, b0)
    prim = rq2.primary(rows)

    # 1. Noise-attenuation debiased bounds using exact confirmatory RQ1 order-control noise share
    rq1_full = json.loads((EV / "hpc-v2.1-20261227/hpc1_rq1_controls_full.json").read_text(encoding="utf-8"))
    if "groups" not in rq1_full or not isinstance(rq1_full["groups"], dict):
        raise ValueError("Schema mismatch in hpc1_rq1_controls_full.json: missing top-level 'groups' dict")
    expected_conf_keys = ("confirm_940-963", "confirm_964-999", "confirm_1000-1039", "confirm_1040-1084")
    conf_obs = 0.0
    conf_ord = 0.0
    for k in expected_conf_keys:
        if k not in rq1_full["groups"]:
            raise ValueError(f"Schema mismatch in hpc1_rq1_controls_full.json: missing group '{k}'")
        v = rq1_full["groups"][k]
        if "observed_main" not in v or "v2_order_within_slot" not in v or "mean" not in v["v2_order_within_slot"]:
            raise ValueError(f"Schema mismatch in hpc1_rq1_controls_full.json group '{k}': missing observed_main/v2_order_within_slot.mean")
        conf_obs += float(v["observed_main"])
        conf_ord += float(v["v2_order_within_slot"]["mean"])
    if conf_obs <= 0:
        raise ValueError(f"Invalid confirmatory observed_main total: {conf_obs}")
    noise_frac = conf_ord / conf_obs
    rho_order = 1.0 - noise_frac

    hist_bam = json.loads((EV / "hpc-v2.1-20261227/rq2_historical_bam_audit.json").read_text(encoding="utf-8"))
    hist_p = hist_bam["fe_poisson_comparisons"]["resolved_hybrid_vote_account_fe"]

    def debiased_grid(est: float, lo: float, hi: float) -> list[dict]:
        out = []
        for rho in (0.50, 0.60, round(rho_order, 4), 0.80, 1.00):
            out.append({
                "signal_share_rho": rho,
                "debiased_est_pct": round(max(-100.0, est / rho * 100), 1),
                "debiased_ci95_lo_pct": round(max(-100.0, lo / rho * 100), 1),
                "debiased_ci95_hi_pct": round(hi / rho * 100, 1),
            })
        return out

    attenuation = {
        "confirmatory_obs_cases": conf_obs,
        "confirmatory_expected_order_noise": round(conf_ord, 2),
        "order_noise_fraction": round(noise_frac, 4),
        "implied_signal_fraction_rho_order": round(rho_order, 4),
        "primary_fe_poisson_debiased": debiased_grid(prim["rate_ratio_minus_1"], prim["ci95"][0], prim["ci95"][1]),
        "historical_trillium_fe_poisson_debiased": debiased_grid(
            hist_p["rate_ratio_minus_1"], hist_p["ci95"][0], hist_p["ci95"][1]
        ),
    }

    # 2. Non-absorbing DiD (de Chaisemartin & D'Haultfoeuille DID_M, 999 leader-clustered bootstraps)
    did_m_w = boot_did_m(rows, n_boot=999, seed=20261231, weighted=True)
    did_m_u = boot_did_m(rows, n_boot=999, seed=20261232, weighted=False)

    # 3. Disconnect endogeneity audit + >=90% high-uptime subsample
    disc_audit = disconnect_endogeneity_audit(rows, first)

    # 4. Uniform placebo skewness diagnosis
    skew_diag = uniform_placebo_skewness_diagnosis(rows, first)

    # 5. Secondary BAM outcomes with exact pre-registered placebo_95 intervals
    sec_json = json.loads(
        (EV / "rq2-prereg-20261213/bam_secondary_run_452502/rq2_bam_secondary_rq2c.json").read_text(encoding="utf-8")
    )
    sec_summary = {}
    raw_ps = []
    keys_sec = list(sec_json["outcomes"].keys())
    for k in keys_sec:
        v = sec_json["outcomes"][k]
        z = abs(v["estimate"] / v["se"]) if v["se"] > 0 else 0.0
        raw_ps.append(float(2 * stats.norm.sf(z)))
    # Holm step-down across 3 secondary outcomes
    order = sorted(range(len(raw_ps)), key=lambda i: raw_ps[i])
    holm_ps = [0.0] * len(raw_ps)
    mx_h = 0.0
    for rank, idx in enumerate(order):
        mx_h = max(mx_h, min(1.0, raw_ps[idx] * (len(raw_ps) - rank)))
        holm_ps[idx] = mx_h
    for idx, k in enumerate(keys_sec):
        v = sec_json["outcomes"][k]
        scale = 100.0 if k in ("failed_share", "launch_s0") else 1.0
        lead_w = v.get("pretrend_wald")
        lead_p = float(stats.chi2.sf(lead_w, 2)) if lead_w is not None else None
        sec_summary[k] = {
            "unit": "pp" if scale == 100.0 else "log10_fee",
            "est": round(v["estimate"] * scale, 4),
            "ci95": [round(x * scale, 4) for x in v["ci95"]],
            "p_raw": round(raw_ps[idx], 5),
            "p_holm": round(holm_ps[idx], 5),
            "lead_p": round(lead_p, 5) if lead_p is not None else None,
            "placebo_95": [round(x * scale, 4) for x in v["placebo_95"]],
            "outside_placebo": bool(
                v["estimate"] < v["placebo_95"][0] or v["estimate"] > v["placebo_95"][1]
            ),
        }

    payload = {
        "version": "rq2-bam-v5-nonabsorbing-attenuation-20261231",
        "runtime_s": round(time.time() - t0, 2),
        "primary_recheck": {
            "known_bam_turns": len(rows),
            "cases_used": prim["cases_used"],
            "leaders_used": prim["leaders_used"],
            "est_pct": round(prim["rate_ratio_minus_1"] * 100, 2),
            "ci95_pct": [round(x * 100, 2) for x in prim["ci95"]],
            "p": round(prim["p"], 4),
        },
        "noise_attenuation_bounds": attenuation,
        "did_m_swap_weighted": did_m_w,
        "did_m_unweighted": did_m_u,
        "disconnect_endogeneity_audit": disc_audit,
        "uniform_placebo_skewness_diagnosis": skew_diag,
        "secondary_outcomes_with_placebo": sec_summary,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
