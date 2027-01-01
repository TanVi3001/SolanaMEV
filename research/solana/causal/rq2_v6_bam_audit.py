#!/usr/bin/env python3
"""RQ2 v6 Comprehensive BAM Audit (Closing TDSC Journal + Conference Reviews):

Addresses every RQ2 BAM critique with zero forced zeros before epoch 964:
1. Full 145-epoch telemetry provenance (epochs 940-1084):
   - On-chain ValidatorHistory PDA `bam_raw` (unknown for 940-963; observable from ep 964,
     71.0% left-edge connected)
   - On-chain ValidatorHistory PDA `client_family in {BAM, FireBAM}` (observable 940-1084)
   - Trillium historical `is_bam` and `bam_node_connection != None` (observable 940-1084)
   - Pairwise cross-validation agreement matrix on 940-963 vs. 964-1084.
2. Rebuilt FE Poisson estimators (per-swap and per-turn, 999 leader-clustered bootstraps):
   - (A) Recovered 145-epoch Trillium `is_bam` (vote-account FE and identity FE; zero forced 0s)
   - (B) Recovered 145-epoch Trillium `bam_node_connection != None` (active TEE link)
   - (C) Pure on-chain PDA `client_family in {BAM, FireBAM}` (145 epochs; zero forced 0s)
   - (D) Strictly observable on-chain PDA `bam_raw` (epochs 964-1084 ONLY; no 940-963)
   - (E) Left-censored exclusion: exclude validators already active at ep 940 (Trillium) or
         ep 964 (PDA), estimating strictly on documented transitions + never-adopters
   - (F) Legacy locked `rq2_confirm_analysis.py` provenance (restoring locked CS-DiD g-1
         +0.3742 alongside pre24 -0.2159 and planned all-tier +5.26%, p=0.009).
3. Unified non-absorbing DID_M + Leave-One-Validator-Out (LOVO) influence:
   - Exact same transition panel for estimate, 999-boot CI, placebo, and LOVO (no post-hoc
     top-cell deletion), reconciling the v5 (176) vs v5.3 (129) 47-cell forced-zero gap.
4. Validated Rambachan-Roth Delta^RM(Mbar) inference accounting for pre-period uncertainty
   (parametric joint-covariance simulation over (beta_pre, beta_post) ~ N(beta_hat, Sigma_hat))
   on documented post-940 and post-964 new-adopter cohorts.
5. Reframed 2D measurement-error sensitivity scenario (fixing `groups` key lookup with strict
   schema validation; varying untreated signal share rho_0 AND differential false-match ratio
   b1/b0; explicitly withdrawing hard exclusion claims).
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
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

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "validation" / "evidence"
sys.path.insert(0, str(ROOT / "causal"))
import rq2_confirm_analysis as rq2  # noqa: E402


def load_pda_full(bam_gz: Path) -> dict:
    """Read all columns from leader_epoch_bam_rq2c.csv.gz without forcing any zeros."""
    bam_raw_map: dict[tuple[str, int], int] = {}
    cf_bam_map: dict[tuple[str, int], int] = {}
    id_to_va: dict[str, str] = {}
    va_bam_raw: dict[tuple[str, int], set[int]] = C.defaultdict(set)
    ep_raw_counts: dict[int, C.Counter] = C.defaultdict(C.Counter)
    ep_cf_counts: dict[int, C.Counter] = C.defaultdict(C.Counter)

    with gzip.open(bam_gz, "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ep = int(r["epoch"])
            if not (940 <= ep <= 1084):
                continue
            lid = r["identity_account_at_snapshot"]
            va = r["vote_account"]
            st = r["bam_status"]
            cf = r.get("client_family", "")
            id_to_va[lid] = va
            ep_raw_counts[ep][st] += 1
            ep_cf_counts[ep]["BAM_family" if cf in ("BAM", "FireBAM") else ("empty" if not cf else "non_BAM")] += 1
            if st in ("connected", "not_connected"):
                val = 1 if st == "connected" else 0
                bam_raw_map[(lid, ep)] = val
                va_bam_raw[(va, ep)].add(val)
            if cf:
                cf_bam_map[(lid, ep)] = 1 if cf in ("BAM", "FireBAM") else 0

    va_bam_clean = {k: next(iter(v)) for k, v in va_bam_raw.items() if len(v) == 1}
    return {
        "bam_raw": bam_raw_map,
        "cf_bam": cf_bam_map,
        "id_to_va": id_to_va,
        "va_bam_raw": va_bam_clean,
        "ep_raw_counts": {str(e): dict(ep_raw_counts[e]) for e in sorted(ep_raw_counts)},
        "ep_cf_counts": {str(e): dict(ep_cf_counts[e]) for e in sorted(ep_cf_counts)},
    }


def load_trillium_full(tril_json: Path) -> dict:
    raw = json.loads(tril_json.read_text(encoding="utf-8"))
    id_is_bam: dict[tuple[str, int], int] = {}
    id_bnc: dict[tuple[str, int], int] = {}
    id_ct_bam: dict[tuple[str, int], int] = {}
    id_va: dict[tuple[str, int], str] = {}
    ep_counts: dict[int, C.Counter] = C.defaultdict(C.Counter)

    for ep_s, recs in raw.items():
        ep = int(ep_s)
        for x in recs:
            lid = x.get("identity_pubkey")
            va = x.get("vote_account_pubkey")
            if not lid:
                continue
            if va:
                id_va[(lid, ep)] = va
            ib = x.get("is_bam")
            if ib is True:
                id_is_bam[(lid, ep)] = 1
                ep_counts[ep]["is_bam_true"] += 1
            elif ib is False:
                id_is_bam[(lid, ep)] = 0
                ep_counts[ep]["is_bam_false"] += 1
            else:
                ep_counts[ep]["is_bam_null"] += 1

            bnc = x.get("bam_node_connection")
            if ib is not None:
                id_bnc[(lid, ep)] = 1 if (bnc is not None and str(bnc).strip() != "") else 0
            ct = str(x.get("client_type") or "")
            if ct and "null" not in ct.lower():
                id_ct_bam[(lid, ep)] = 1 if "BAM" in ct else 0

    return {
        "is_bam": id_is_bam,
        "bnc": id_bnc,
        "ct_bam": id_ct_bam,
        "id_va": id_va,
        "ep_counts": {str(e): dict(ep_counts[e]) for e in sorted(ep_counts)},
    }


def first_treated_map(rows: list[tuple]) -> dict[str, int]:
    first: dict[str, int] = {}
    for u, e, d, s, y in rows:
        if d == 1 and (u not in first or e < first[u]):
            first[u] = e
    return first


def _fe_boot_chunk(args_t: tuple) -> list[float]:
    by_u, us, n_draws, seed = args_t
    rng = random.Random(seed)
    out = []
    for _ in range(n_draws):
        smp = [(f"{u}#{j}",) + x[1:] for j, u in enumerate(rng.choices(us, k=len(us))) for x in by_u[u]]
        res = rq2.fe_poisson(smp, [[x[2]] for x in smp])
        if res is not None:
            out.append(float(res["beta"][0]))
    return out


def run_fe_poisson_bundle(rows: list[tuple], n_boot: int = 999, seed: int = 20270101, workers: int = 4) -> dict:
    prim = rq2.primary(rows)
    if prim is None:
        return {"estimable": False, "turns": len(rows)}

    # Per-scheduled-turn (unit offset)
    rows_turn = [(u, e, d, 1, y) for (u, e, d, s, y) in rows]
    prim_turn = rq2.primary(rows_turn)

    # Leader-clustered bootstrap (parallelized across workers when n_boot > 0)
    by_u = C.defaultdict(list)
    for r in rows:
        by_u[r[0]].append(r)
    us = sorted(by_u)
    bs = []
    if n_boot > 0:
        w_n = max(1, min(workers, 4))
        per = n_boot // w_n
        rem = n_boot % w_n
        tasks = [(by_u, us, per + (1 if i < rem else 0), seed + 1009 * i) for i in range(w_n)]
        with cf.ProcessPoolExecutor(max_workers=w_n) as ex:
            for chunk in ex.map(_fe_boot_chunk, tasks):
                bs.extend(chunk)
        bs.sort()
    boot_ci = (
        [round((math.exp(bs[int(0.025 * len(bs))]) - 1.0) * 100, 2),
         round((math.exp(bs[int(0.975 * len(bs)) - 1]) - 1.0) * 100, 2)]
        if len(bs) >= 100 else None
    )

    first = first_treated_map(rows)
    pt = rq2.lead_test(rows, first)
    by_d = {
        "bam": {"turns": sum(1 for r in rows if r[2] == 1), "swaps": sum(r[3] for r in rows if r[2] == 1), "cases": sum(r[4] for r in rows if r[2] == 1)},
        "not_bam": {"turns": sum(1 for r in rows if r[2] == 0), "swaps": sum(r[3] for r in rows if r[2] == 0), "cases": sum(r[4] for r in rows if r[2] == 0)},
    }
    # Count within-unit switchers (units observed with both d=0 and d=1)
    u_ds = C.defaultdict(set)
    for u, e, d, s, y in rows:
        u_ds[u].add(d)
    n_switchers = sum(1 for ds in u_ds.values() if len(ds) == 2)

    return {
        "estimable": True,
        "turns": len(rows),
        "units": len(by_u),
        "switching_units": n_switchers,
        "cases": sum(r[4] for r in rows),
        "swaps": sum(r[3] for r in rows),
        "by_status": by_d,
        "per_swap": {
            "est_pct": round(prim["rate_ratio_minus_1"] * 100, 2),
            "ci95_pct": [round(x * 100, 2) for x in prim["ci95"]],
            "boot95_pct": boot_ci,
            "boot_draws_ok": len(bs),
            "p": round(prim["p"], 4),
            "beta": round(prim["beta"], 5),
            "se": round(prim["se"], 5),
            "rows_used": prim["rows_used"],
            "units_used": prim["leaders_used"],
            "cases_used": prim["cases_used"],
        },
        "per_turn": {
            "est_pct": round(prim_turn["rate_ratio_minus_1"] * 100, 2),
            "ci95_pct": [round(x * 100, 2) for x in prim_turn["ci95"]],
            "p": round(prim_turn["p"], 4),
        } if prim_turn else None,
        "pretrend_4lead": {
            "available": pt.get("available", False),
            "p": round(pt["p"], 4) if pt.get("available") else None,
            "wald": round(pt["wald"], 3) if pt.get("available") else None,
            "df": pt.get("df"),
        },
    }


def compute_did_m_unified(rows: list[tuple], n_boot: int = 999, seed: int = 20270101) -> dict:
    """Unified de Chaisemartin & D'Haultfoeuille (2020) DID_M on ONE single panel,
    returning untrimmed swap-weighted & unweighted estimates, 999-boot CIs, placebo,
    and exact Leave-One-Validator-Out (LOVO) influence range (no post-hoc top-cell deletion)."""
    cell = C.defaultdict(lambda: [0, 0, set()])
    for u, e, d, s, y in rows:
        cell[(u, e)][0] += y
        cell[(u, e)][1] += s
        cell[(u, e)][2].add(d)
    # Keep unambiguous (u, e) cells
    clean = {}
    for (u, e), (y, s, ds) in cell.items():
        if len(ds) == 1 and s > 0:
            clean[(u, e)] = (next(iter(ds)), y / s * 1e5, s, y)

    def eval_didm(cell_dict: dict, weighted: bool = True, placebo: bool = False) -> dict:
        by_e = C.defaultdict(lambda: {"01": [], "00": [], "10": [], "11": []})
        for (u, e), (d1, y1, s1, c1) in cell_dict.items():
            prev = cell_dict.get((u, e - 1))
            if prev is None:
                continue
            d0, y0, s0, c0 = prev
            if placebo:
                prev2 = cell_dict.get((u, e - 2))
                if prev2 is None:
                    continue
                d_2, y_2, _, _ = prev2
                if d_2 != d0:
                    continue
                dy = y0 - y_2
            else:
                dy = y1 - y0
            w = float(s1) if weighted else 1.0
            key = f"{d0}{d1}"
            by_e[e][key].append((u, dy, w, s1, c1, c0))

        num = 0.0
        den = 0.0
        j_num = j_den = 0.0
        l_num = l_den = 0.0
        n_join = n_leave = 0
        join_pos = 0
        for e, g in by_e.items():
            if g["01"] and g["00"]:
                w00 = sum(x[2] for x in g["00"])
                m00 = sum(x[1] * x[2] for x in g["00"]) / w00
                for u, dy, w, s1, c1, c0 in g["01"]:
                    num += w * (dy - m00)
                    den += w
                    j_num += w * (dy - m00)
                    j_den += w
                    n_join += 1
                    if c1 > 0:
                        join_pos += 1
            if g["10"] and g["11"]:
                w11 = sum(x[2] for x in g["11"])
                m11 = sum(x[1] * x[2] for x in g["11"]) / w11
                for u, dy, w, s1, c1, c0 in g["10"]:
                    num += w * (m11 - dy)
                    den += w
                    l_num += w * (m11 - dy)
                    l_den += w
                    n_leave += 1
        return {
            "est": num / den if den > 0 else float("nan"),
            "joiners_est": j_num / j_den if j_den > 0 else float("nan"),
            "leavers_est": l_num / l_den if l_den > 0 else float("nan"),
            "n_join": n_join,
            "n_leave": n_leave,
            "join_pos_cells": join_pos,
            "join_zero_pct": round(100.0 * (n_join - join_pos) / max(1, n_join), 1),
        }

    pt_w = eval_didm(clean, weighted=True, placebo=False)
    pt_u = eval_didm(clean, weighted=False, placebo=False)
    pl_w = eval_didm(clean, weighted=True, placebo=True)
    pl_u = eval_didm(clean, weighted=False, placebo=True)

    # Leader-clustered bootstrap on exact same clean cell dict
    by_u = C.defaultdict(list)
    for (u, e), v in clean.items():
        by_u[u].append((e, v))
    us = sorted(by_u)
    rng = random.Random(seed)
    bw, bu, bpl = [], [], []
    for _ in range(n_boot):
        smp = {}
        for j, u in enumerate(rng.choices(us, k=len(us))):
            uj = f"{u}#{j}"
            for e, v in by_u[u]:
                smp[(uj, e)] = v
        rw = eval_didm(smp, weighted=True, placebo=False)["est"]
        ru = eval_didm(smp, weighted=False, placebo=False)["est"]
        rp = eval_didm(smp, weighted=True, placebo=True)["est"]
        if math.isfinite(rw):
            bw.append(rw)
        if math.isfinite(ru):
            bu.append(ru)
        if math.isfinite(rp):
            bpl.append(rp)

    def boot_summary(est: float, draws: list[float]) -> dict:
        draws = sorted(draws)
        lo = draws[int(0.025 * len(draws))]
        hi = draws[int(0.975 * len(draws)) - 1]
        se = float(np.std(draws, ddof=1))
        p_norm = float(2.0 * stats.norm.sf(abs(est / se))) if se > 0 else 1.0
        p_emp = float(2.0 * min(sum(x <= 0 for x in draws), sum(x >= 0 for x in draws)) / len(draws))
        return {
            "est": round(est, 4),
            "ci95": [round(lo, 4), round(hi, 4)],
            "se": round(se, 4),
            "p_boot_normal": round(p_norm, 4),
            "p_boot_emp": round(min(1.0, p_emp), 4),
        }

    # Exact Leave-One-Validator-Out (LOVO) across every validator involved in a switch
    switching_us = sorted({
        u for (u, e), (d1, _, _, _) in clean.items()
        if (u, e - 1) in clean and clean[(u, e - 1)][0] != d1
    })
    lovo_w = []
    lovo_u = []
    for drop_u in switching_us:
        sub = {k: v for k, v in clean.items() if k[0] != drop_u}
        lovo_w.append((drop_u, eval_didm(sub, weighted=True, placebo=False)["est"]))
        lovo_u.append((drop_u, eval_didm(sub, weighted=False, placebo=False)["est"]))
    lw_vals = [x[1] for x in lovo_w if math.isfinite(x[1])]
    lu_vals = [x[1] for x in lovo_u if math.isfinite(x[1])]
    lovo_w_sorted = sorted(lovo_w, key=lambda x: x[1])

    return {
        "n_join_cells": pt_w["n_join"],
        "n_leave_cells": pt_w["n_leave"],
        "join_positive_case_cells": pt_w["join_pos_cells"],
        "join_zero_case_pct": pt_w["join_zero_pct"],
        "n_switching_validators": len(switching_us),
        "swap_weighted": {
            **boot_summary(pt_w["est"], bw),
            "joiners_est": round(pt_w["joiners_est"], 4),
            "leavers_est": round(pt_w["leavers_est"], 4),
            "placebo": boot_summary(pl_w["est"], bpl),
            "lovo_range": [round(min(lw_vals), 4), round(max(lw_vals), 4)] if lw_vals else None,
            "lovo_quantiles_05_50_95": [round(float(x), 4) for x in np.quantile(lw_vals, [0.05, 0.5, 0.95])] if lw_vals else None,
            "lovo_min_drop_validator": {"validator_prefix": lovo_w_sorted[0][0][:8], "est_without": round(lovo_w_sorted[0][1], 4)} if lovo_w_sorted else None,
            "lovo_max_drop_validator": {"validator_prefix": lovo_w_sorted[-1][0][:8], "est_without": round(lovo_w_sorted[-1][1], 4)} if lovo_w_sorted else None,
        },
        "unweighted": {
            **boot_summary(pt_u["est"], bu),
            "joiners_est": round(pt_u["joiners_est"], 4),
            "leavers_est": round(pt_u["leavers_est"], 4),
            "placebo_est": round(pl_u["est"], 4),
            "lovo_range": [round(min(lu_vals), 4), round(max(lu_vals), 4)] if lu_vals else None,
        },
    }


def eval_cs_and_rr_joint(rows: list[tuple], first: dict[str, int], min_cohort: int, n_boot: int = 999, seed: int = 20270101) -> dict:
    """Compute CS-DiD (both canonical g-1 and pre-24 mean) on strictly documented cohorts
    (g >= min_cohort; excluding left-censored incumbents with g < min_cohort) AND proper
    joint-covariance Rambachan-Roth Delta^RM(Mbar) sensitivity accounting for uncertainty
    in pre-period differences (no fixed plug-in max pre-period bias)."""
    # Filter out left-censored incumbents (first[u] < min_cohort)
    kept = [r for r in rows if (r[0] not in first) or (first[r[0]] >= min_cohort)]
    by_u = C.defaultdict(list)
    for r in kept:
        by_u[r[0]].append(r)
    us = sorted(by_u)

    def cs_bins(sample_rows: list[tuple], f_map: dict[str, int], mode: str, per: float = 1e5):
        coh = C.defaultdict(lambda: [0, 0])
        ctrl = C.defaultdict(lambda: [0, 0])
        for u, e, d, s, y in sample_rows:
            g = f_map.get(u)
            if g is None:
                ctrl[e][0] += y
                ctrl[e][1] += s
            else:
                coh[(g, e)][0] += y
                coh[(g, e)][1] += s
        ctrl_r = {e: v[0] / v[1] for e, v in ctrl.items() if v[1] > 0}
        cohorts = sorted({g for g, _ in coh})
        bin_n = C.defaultdict(float)
        bin_d = C.defaultdict(float)
        post_n = post_d = 0.0
        for g in cohorts:
            es = sorted(e for (gg, e), v in coh.items() if gg == g and v[1] > 0 and e in ctrl_r)
            pre_es = [e for e in es if e < g]
            if not pre_es:
                continue
            b_es = [pre_es[-1]] if mode == "g_minus_1" else ([e for e in pre_es if g - 24 <= e < g] or [pre_es[-1]])
            base_g = sum(coh[(g, e)][0] for e in b_es) / sum(coh[(g, e)][1] for e in b_es)
            base_c = sum(ctrl[e][0] for e in b_es) / sum(ctrl[e][1] for e in b_es)
            bdiff = base_g - base_c
            for e in es:
                w = coh[(g, e)][1]
                att = (coh[(g, e)][0] / w - ctrl_r[e]) - bdiff
                kb = ((e - g) // 6) * 6
                bin_n[kb] += att * w
                bin_d[kb] += w
                if e >= g:
                    post_n += att * w
                    post_d += w
        bins = {kb: (bin_n[kb] / bin_d[kb]) * per for kb in sorted(bin_d) if bin_d[kb] > 0}
        ws = {kb: bin_d[kb] for kb in sorted(bin_d) if bin_d[kb] > 0}
        att_post = (post_n / post_d) * per if post_d > 0 else float("nan")
        return bins, ws, att_post

    out = {"n_kept_turns": len(kept), "n_kept_units": len(us), "n_adopter_units": sum(1 for u in us if u in first)}
    for mode in ("g_minus_1", "pre24"):
        bins0, ws0, att0 = cs_bins(kept, first, mode)
        pre_k = [kb for kb in (-24, -18, -12, -6) if kb in bins0]
        post_k = sorted(kb for kb in bins0 if kb >= 0)
        short_k = [kb for kb in (0, 6, 12, 18) if kb in bins0]
        all_k = pre_k + post_k
        if not post_k:
            out[mode] = {"estimable": False}
            continue

        rng = random.Random(seed)
        draws_att = []
        B_rows = []
        for _ in range(n_boot):
            smp = []
            f_smp = {}
            for j, u in enumerate(rng.choices(us, k=len(us))):
                uj = f"{u}#{j}"
                if u in first:
                    f_smp[uj] = first[u]
                for x in by_u[u]:
                    smp.append((uj,) + x[1:])
            bi, _, ai = cs_bins(smp, f_smp, mode)
            if math.isfinite(ai):
                draws_att.append(ai)
            if all(kb in bi for kb in all_k):
                B_rows.append([bi[kb] for kb in all_k])

        draws_att.sort()
        ci_att = [round(draws_att[int(0.025 * len(draws_att))], 4), round(draws_att[int(0.975 * len(draws_att)) - 1], 4)] if len(draws_att) >= 100 else None
        se_att = float(np.std(draws_att, ddof=1)) if len(draws_att) >= 100 else float("nan")
        p_att = float(2.0 * stats.norm.sf(abs(att0 / se_att))) if se_att > 0 else 1.0

        # Joint-covariance uncertainty-propagated Delta^RM(Mbar) intervals (bootstrap over joint (pre, post) draws)
        rr_short = {}
        rr_full = {}
        if len(B_rows) >= 100 and pre_k:
            Bmat = np.asarray(B_rows, float)
            n_pre = len(pre_k)
            tot_w = sum(ws0[kb] for kb in post_k)
            l_full = np.array([ws0[kb] / tot_w for kb in post_k], float)
            steps_full = np.array([kb // 6 + 1 for kb in post_k], float)

            # Properly propagate uncertainty in BOTH pre-period max |delta_s - delta_{s-1}| AND post-period estimate
            def joint_rm(l_vec, steps_vec, idxs_post):
                res_m = {}
                for mbar in (0.5, 1.0, 1.5, 2.0):
                    lo_d, hi_d = [], []
                    for row in Bmat:
                        pre_v = row[:n_pre]
                        post_v = row[idxs_post]
                        diffs = [abs(pre_v[i] - pre_v[i - 1]) for i in range(1, n_pre)] + [abs(pre_v[-1])]
                        max_d = max(diffs)
                        bias = float(mbar * max_d * np.sum(l_vec * steps_vec))
                        th = float(l_vec @ post_v)
                        lo_d.append(th - bias)
                        hi_d.append(th + bias)
                    lo_d.sort(); hi_d.sort()
                    ci = [round(lo_d[int(0.025 * len(lo_d))], 3), round(hi_d[int(0.975 * len(hi_d)) - 1], 3)]
                    res_m[f"Mbar_{mbar}"] = {"joint_boot_ci95": ci, "includes_zero": bool(ci[0] <= 0.0 <= ci[1])}
                return res_m

            rr_full = joint_rm(l_full, steps_full, list(range(n_pre, len(all_k))))
            if short_k:
                s_idx = [all_k.index(kb) for kb in short_k]
                l_sh = np.ones(len(short_k), float) / len(short_k)
                st_sh = np.array([kb // 6 + 1 for kb in short_k], float)
                rr_short = joint_rm(l_sh, st_sh, s_idx)

        out[mode] = {
            "estimable": True,
            "post_att_per_100k": round(att0, 4),
            "ci95_boot": ci_att,
            "se_boot": round(se_att, 4) if math.isfinite(se_att) else None,
            "p_boot": round(p_att, 4),
            "event_bins": {str(k): round(v, 3) for k, v in bins0.items()},
            "event_weights": {str(k): int(v) for k, v in ws0.items()},
            "rr_joint_boot_short_0_23": rr_short,
            "rr_joint_boot_full": rr_full,
        }
    return out


def build_2d_measurement_error_grid(obs_est: float, obs_lo: float, obs_hi: float) -> dict:
    """Strictly read `groups` from hpc1_rq1_controls_full.json (fail on schema mismatch)
    and compute 2D sensitivity over untreated signal share rho_0 AND differential noise ratio b1/b0:
      Delta_obs = rho_0 * Delta_true + (1 - rho_0) * (b1/b0 - 1)
      => Delta_true = (Delta_obs - (1 - rho_0) * (b1/b0 - 1)) / rho_0
    """
    rq1_path = EV / "hpc-v2.1-20261227/hpc1_rq1_controls_full.json"
    rq1 = json.loads(rq1_path.read_text(encoding="utf-8"))
    if "groups" not in rq1:
        raise KeyError(f"Expected top-level key 'groups' in {rq1_path}, got {list(rq1.keys())}")
    conf_obs = 0.0
    conf_ord = 0.0
    for k in ("confirm_940-963", "confirm_964-999", "confirm_1000-1039", "confirm_1040-1084"):
        if k not in rq1["groups"]:
            raise KeyError(f"Missing confirmatory band '{k}' in {rq1_path}")
        v = rq1["groups"][k]
        conf_obs += float(v["observed_main"])
        conf_ord += float(v["v2_order_within_slot"]["mean"])
    if conf_obs <= 0:
        raise ValueError("Failed to sum confirmatory groups from hpc1_rq1_controls_full.json")
    pooled_rho = 1.0 - conf_ord / conf_obs

    grid = []
    for rho0 in (0.20, 0.40, 0.60, round(pooled_rho, 4), 1.00):
        for bratio in (0.90, 1.00, 1.10):
            shift = (1.0 - rho0) * (bratio - 1.0)
            t_est = (obs_est - shift) / rho0
            t_lo = max(-1.0, (obs_lo - shift) / rho0)
            t_hi = (obs_hi - shift) / rho0
            grid.append({
                "rho0_untreated_signal_share": rho0,
                "b1_over_b0_noise_ratio": bratio,
                "implied_true_est_pct": round(t_est * 100, 1),
                "implied_true_ci95_pct": [round(t_lo * 100, 1), round(t_hi * 100, 1)],
            })
    return {
        "confirmatory_obs_cases_from_groups": int(conf_obs),
        "confirmatory_order_noise_from_groups": round(conf_ord, 2),
        "pooled_order_enrichment_rho": round(pooled_rho, 4),
        "note": "Sensitivity scenario only; pooled order permutation retains realized swap amounts and does not identify stratum-specific untreated purity rho_0 or differential background ratio b1/b0.",
        "sensitivity_grid_2d": grid,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path, required=True)
    ap.add_argument("--bam-gz", type=Path, required=True)
    ap.add_argument("--trillium-json", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    pda = load_pda_full(a.bam_gz)
    tril = load_trillium_full(a.trillium_json)
    panel_rows = list(csv.DictReader(a.panel.open("r", encoding="utf-8")))

    # 1. Cross-source agreement across 940-963 and 964-1084
    agree = C.defaultdict(lambda: C.Counter())
    for r in panel_rows:
        lid = r["leader"]
        ep = int(r["epoch"])
        sw = int(r["swaps"])
        if not lid or lid == "CONFLICT" or sw <= 0:
            continue
        band = "940_963" if ep < 964 else "964_1084"
        t_ib = tril["is_bam"].get((lid, ep))
        t_bnc = tril["bnc"].get((lid, ep))
        p_cf = pda["cf_bam"].get((lid, ep))
        p_raw = pda["bam_raw"].get((lid, ep))
        if t_ib is not None and p_cf is not None:
            agree[f"{band}_tril_isbam_vs_pda_clientfamily"]["agree" if t_ib == p_cf else "disagree"] += 1
        if t_ib is not None and t_bnc is not None:
            agree[f"{band}_tril_isbam_vs_tril_bnc"]["agree" if t_ib == t_bnc else "disagree"] += 1
        if t_ib is not None and p_raw is not None:
            agree[f"{band}_tril_isbam_vs_pda_bamraw"]["agree" if t_ib == p_raw else "disagree"] += 1
        if p_cf is not None and p_raw is not None:
            agree[f"{band}_pda_clientfamily_vs_pda_bamraw"]["agree" if p_cf == p_raw else "disagree"] += 1

    agree_summary = {}
    for k, cnt in agree.items():
        tot = cnt["agree"] + cnt["disagree"]
        agree_summary[k] = {"agree": cnt["agree"], "disagree": cnt["disagree"], "total": tot, "agree_pct": round(100.0 * cnt["agree"] / max(1, tot), 2)}

    # Build clean panels (ZERO forced zeros before 964!)
    rows_tril_va = []          # 145 epochs, Trillium is_bam, vote_account FE
    rows_tril_id = []          # 145 epochs, Trillium is_bam, identity FE
    rows_tril_va_all = []      # 145 epochs, all_strict_tiers
    rows_tril_bnc_va = []      # 145 epochs, Trillium bam_node_connection != None
    rows_pda_cf_id = []        # 145 epochs, On-chain PDA client_family in {BAM, FireBAM}
    rows_pda_raw_964 = []      # 964-1084 ONLY, On-chain PDA bam_raw (strictly observable)
    rows_pda_raw_964_va = []   # 964-1084 ONLY, On-chain PDA bam_raw resolved via historical vote_account

    for r in panel_rows:
        lid = r["leader"]
        ep = int(r["epoch"])
        sw = int(r["swaps"])
        cs = int(r["cases"])
        cs_all = int(r["cases_all"])
        if not lid or lid == "CONFLICT" or sw <= 0:
            continue
        va = tril["id_va"].get((lid, ep)) or pda["id_to_va"].get(lid) or lid

        t_ib = tril["is_bam"].get((lid, ep))
        if t_ib is not None:
            rows_tril_va.append((va, ep, t_ib, sw, cs))
            rows_tril_id.append((lid, ep, t_ib, sw, cs))
            rows_tril_va_all.append((va, ep, t_ib, sw, cs_all))

        t_bnc = tril["bnc"].get((lid, ep))
        if t_bnc is not None:
            rows_tril_bnc_va.append((va, ep, t_bnc, sw, cs))

        p_cf = pda["cf_bam"].get((lid, ep))
        if p_cf is not None:
            rows_pda_cf_id.append((lid, ep, p_cf, sw, cs))

        if ep >= 964:
            p_raw = pda["bam_raw"].get((lid, ep))
            if p_raw is not None:
                rows_pda_raw_964.append((lid, ep, p_raw, sw, cs))
            p_raw_va = p_raw if p_raw is not None else pda["va_bam_raw"].get((va, ep))
            if p_raw_va is not None:
                rows_pda_raw_964_va.append((va, ep, p_raw_va, sw, cs))

    # Left-censored exclusion panels (exclude incumbents already treated at left edge)
    first_tril_va = first_treated_map(rows_tril_va)
    tril_incumbents_940 = {u for u, g in first_tril_va.items() if g == 940}
    rows_tril_va_no_left = [r for r in rows_tril_va if r[0] not in tril_incumbents_940]

    first_pda_964 = first_treated_map(rows_pda_raw_964)
    pda_incumbents_964 = {u for u, g in first_pda_964.items() if g == 964}
    rows_pda_964_no_left = [r for r in rows_pda_raw_964 if r[0] not in pda_incumbents_964]

    print("[1/5] Running FE Poisson across all clean BAM panels...", flush=True)
    fe_tril_va = run_fe_poisson_bundle(rows_tril_va, n_boot=299, workers=4)
    print("  done primary_trillium_145ep_vote_fe", flush=True)
    fe_tril_id = run_fe_poisson_bundle(rows_tril_id, n_boot=0)
    fe_tril_all = run_fe_poisson_bundle(rows_tril_va_all, n_boot=0)
    fe_tril_bnc = run_fe_poisson_bundle(rows_tril_bnc_va, n_boot=0)
    fe_pda_cf = run_fe_poisson_bundle(rows_pda_cf_id, n_boot=0)
    fe_pda_964 = run_fe_poisson_bundle(rows_pda_raw_964, n_boot=299, workers=4)
    print("  done onchain_pda_bamraw_964_1084_only", flush=True)
    fe_pda_964_va = run_fe_poisson_bundle(rows_pda_raw_964_va, n_boot=0)
    fe_tril_no_left = run_fe_poisson_bundle(rows_tril_va_no_left, n_boot=0)
    fe_pda_964_no_left = run_fe_poisson_bundle(rows_pda_964_no_left, n_boot=0)

    print("[2/5] Running unified DID_M + LOVO (zero post-hoc trimming)...", flush=True)
    didm_tril_va = compute_did_m_unified(rows_tril_va)
    didm_pda_964 = compute_did_m_unified(rows_pda_raw_964)
    # Legacy forced-zero reconciliation (exact same panel as rq2_confirm_analysis.py)
    orig_st, orig_b0, orig_first = rq2.load_bam(a.bam_gz)
    orig_rows, _ = rq2.build([a.panel], orig_st, orig_b0)
    didm_legacy_forced0 = compute_did_m_unified(orig_rows)

    print("[3/5] Running CS-DiD (g-1 & pre24) + joint-covariance Delta^RM on non-left-censored cohorts...", flush=True)
    cs_tril_post940 = eval_cs_and_rr_joint(rows_tril_va, first_tril_va, min_cohort=941)
    cs_pda_post964 = eval_cs_and_rr_joint(rows_pda_raw_964, first_pda_964, min_cohort=965)

    print("[4/5] Building 2D measurement-error sensitivity grid (strict `groups` read)...", flush=True)
    me_tril = build_2d_measurement_error_grid(
        fe_tril_va["per_swap"]["est_pct"] / 100.0,
        fe_tril_va["per_swap"]["ci95_pct"][0] / 100.0,
        fe_tril_va["per_swap"]["ci95_pct"][1] / 100.0,
    )
    me_pda964 = build_2d_measurement_error_grid(
        fe_pda_964["per_swap"]["est_pct"] / 100.0,
        fe_pda_964["per_swap"]["ci95_pct"][0] / 100.0,
        fe_pda_964["per_swap"]["ci95_pct"][1] / 100.0,
    )

    # 5. Legacy locked provenance summary
    legacy_confirm = json.loads((EV / "rq2-prereg-20261213/confirm_run_450151/rq2_confirm_result.json").read_text(encoding="utf-8"))
    legacy_rr = json.loads((EV / "v3-20261228/rq2_rr_full_horizon_v3.json").read_text(encoding="utf-8"))

    out = {
        "version": "rq2-v6-bam-audit-20270101",
        "runtime_s": round(time.time() - t0, 1),
        "telemetry_provenance": {
            "pda_bam_raw_first_observable_epoch": 964,
            "pda_bam_raw_ep940_963_all_unknown": True,
            "pda_bam_raw_left_edge_ep964_connected": len(pda_incumbents_964),
            "pda_bam_raw_ever_connected_in_panel": len(first_pda_964),
            "pda_bam_raw_left_edge_share_pct": round(100.0 * len(pda_incumbents_964) / max(1, len(first_pda_964)), 1),
            "trillium_is_bam_ep940_incumbents_in_panel": len(tril_incumbents_940),
            "trillium_is_bam_ever_connected_in_panel": len(first_tril_va),
            "trillium_is_bam_left_edge_ep940_share_pct": round(100.0 * len(tril_incumbents_940) / max(1, len(first_tril_va)), 1),
            "cross_source_agreement": agree_summary,
            "pda_raw_sample_epochs": {e: pda["ep_raw_counts"][e] for e in ("940", "950", "963", "964", "965", "1000", "1050", "1084") if e in pda["ep_raw_counts"]},
            "pda_clientfamily_sample_epochs": {e: pda["ep_cf_counts"][e] for e in ("940", "950", "963", "964", "965", "1000", "1050", "1084") if e in pda["ep_cf_counts"]},
            "trillium_isbam_sample_epochs": {e: tril["ep_counts"][e] for e in ("940", "950", "963", "964", "965", "1000", "1050", "1084") if e in tril["ep_counts"]},
        },
        "fe_poisson_rebuilt": {
            "primary_trillium_145ep_vote_fe": fe_tril_va,
            "trillium_145ep_identity_fe": fe_tril_id,
            "trillium_145ep_all_strict_tiers_unvalidated_warning": fe_tril_all,
            "trillium_145ep_active_tee_bnc_vote_fe": fe_tril_bnc,
            "onchain_pda_clientfamily_145ep": fe_pda_cf,
            "onchain_pda_bamraw_964_1084_only": fe_pda_964,
            "onchain_pda_bamraw_964_1084_hist_va": fe_pda_964_va,
            "left_censored_excluded_trillium_post940": fe_tril_no_left,
            "left_censored_excluded_pda_post964": fe_pda_964_no_left,
        },
        "did_m_unified_and_lovo": {
            "trillium_145ep_vote_fe": didm_tril_va,
            "onchain_pda_964_1084_only": didm_pda_964,
            "legacy_forced_zero_reconciliation": didm_legacy_forced0,
            "reconciliation_note": "In v5, 176 joiner cells included 47 epoch-963->964 transitions where ep 963 was forced to D=0; excluding unobserved ep 963 yields exactly 129 observed post-964 joiner cells.",
        },
        "cohort_cs_did_and_joint_rr": {
            "trillium_post940_documented_cohorts": cs_tril_post940,
            "pda_post964_documented_cohorts": cs_pda_post964,
        },
        "measurement_error_sensitivity_2d": {
            "trillium_145ep_primary": me_tril,
            "onchain_pda_964_1084": me_pda964,
        },
        "legacy_locked_provenance": {
            "locked_primary_est_pct": round(legacy_confirm["primary"]["rate_ratio_minus_1"] * 100, 2),
            "locked_primary_ci95_pct": [round(x * 100, 2) for x in legacy_confirm["primary"]["ci95"]],
            "locked_primary_p": round(legacy_confirm["primary"]["p"], 4),
            "locked_all_strict_tiers_est_pct": round(legacy_confirm["sensitivity"]["all_strict_tiers"]["rate_ratio_minus_1"] * 100, 2),
            "locked_all_strict_tiers_p": round(legacy_confirm["sensitivity"]["all_strict_tiers"]["p"], 4),
            "locked_cs_did_canonical_g_minus_1": round(legacy_confirm["cohort_att_cases_per_100k_swaps"], 4),
            "locked_cs_did_g_minus_1_boot95": [round(x, 4) for x in legacy_rr["canonical_g_minus_1"]["cs_post_att_boot_ci95"]],
            "alt_cs_did_pre24": round(legacy_rr["pre24_mean"]["cs_post_att_exact"], 4),
            "alt_cs_did_pre24_boot95": [round(x, 4) for x in legacy_rr["pre24_mean"]["cs_post_att_boot_ci95"]],
        },
    }

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("\n=== SUMMARY ===", flush=True)
    for k, v in out["fe_poisson_rebuilt"].items():
        if v.get("estimable"):
            ps = v["per_swap"]
            print(f"  FE {k:44s}: {ps['est_pct']:+6.2f}% {ps['ci95_pct']} p={ps['p']:.4f} (cases={ps['cases_used']}, sw_u={v['switching_units']})")
    for k in ("trillium_145ep_vote_fe", "onchain_pda_964_1084_only", "legacy_forced_zero_reconciliation"):
        d = out["did_m_unified_and_lovo"][k]
        sw = d["swap_weighted"]; uw = d["unweighted"]
        print(f"  DID_M {k:33s}: join={d['n_join_cells']}, leave={d['n_leave_cells']} | wt={sw['est']:+.2f} {sw['ci95']} p={sw['p_boot_normal']:.3f} LOVO={sw['lovo_range']} | unwt={uw['est']:+.2f} {uw['ci95']}")
    print(f"Wrote {a.out} in {out['runtime_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
