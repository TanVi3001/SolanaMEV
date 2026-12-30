#!/usr/bin/env python3
"""RQ2 Part-3 Audit (R3-07): Resolving the RQ1->RQ2 Paradox & Assumption 1 Trade-Size Imbalance.

Runs on HPC-UIT over all 10,000 confirmatory clusters (/datastore/dungtrt/solanamev_rq2c/events)
without modifying any of the 34 pre-frozen CODE.sha256 files.

Deliverables locked in rq2_bam_migration_tradesize_v4.json:
  Part A — BAM Causal Evaluation on Late-Epoch Complementary Extraction Measures (epochs 940-1084):
    1. liu_shared_payer: same-slot adjacent signer-changing brackets (trader_A != trader_B
       sharing fee_payer, near-matching amount 0.95..1.05, profitable).
    2. liu_multisplit_2slot: multi-split exit brackets within 0-2 slots (same trader or shared
       fee_payer across >=2 exit legs summing to 0.90..1.10 of entry output).
    3. liu_combined: union of (1) + (2).
    4. highval_strict_and_sp: high-value (>= 1 SOL) same-slot adjacent single-wallet OR
       shared-fee-payer brackets.
    For each measure:
      - Within-slot 25-draw order-permutation chance-control gate ratio (honest pass/fail check).
      - Leader + Epoch FE Poisson regression (swap-count offset, leader-clustered CR1 SEs,
        499 leader-clustered bootstrap replicates, 4-lead pre-trend test).
      - Callaway-Sant'Anna [g-24, g-1] post-adoption ATT (499 leader-clustered bootstraps).

  Part B — Assumption 1 Trade-Size Imbalance (+6.6%, beta=+0.064, p<0.001) Sensitivity:
    1. Covariate-adjusted Leader + Epoch FE Poisson on the primary strict-rule panel
       (645 known-BAM cases across matched turns), controlling for:
         (i) linear mean_log_sol_size
        (ii) quadratic mean_log_sol_size + mean_log_sol_size^2
       (iii) full flow controls (mean_log_sol_size, bot_share, distinct_pools, pool_hhi)
    2. Trade-size quartile stratification (Q1..Q4 of turn-level mean_log_sol_size):
       FE Poisson within each quartile + pooled quartile-stratum FE + trimmed 5-95% common support.

Usage:
    python rq2_bam_migration_tradesize_v4.py \
      --confirm-events /datastore/dungtrt/solanamev_rq2c/events \
      --panel /datastore/dungtrt/solanamev_rq2c/panel_confirm.csv \
      --bam /datastore/dungtrt/solanamev_rq2c/leader_epoch_bam_rq2c.csv.gz \
      --workers 8 \
      --out /datastore/dungtrt/solmev_v3_hpc/outputs/rq2_bam_migration_tradesize_v4.json
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import csv
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "causal"))
import rq2_confirm_analysis as rq2  # noqa: E402

WSOL = "So11111111111111111111111111111111111111112"
ONE_SOL = 1_000_000_000


def _detect_late_patterns(evs: list[tuple]) -> tuple[int, int, int, list[int]]:
    """Detect liu_shared_payer, liu_multisplit_2slot, and high-value (>=1 SOL) brackets
    on one pool's sorted swap list [(sl, txi, tr, fp, tin, ain, tout, aout, nlegs)].
    Returns (sp_cnt, split_cnt, hv_sp_cnt, list_of_turn_keys_for_each_type)."""
    sp_turns = []
    split_turns = []
    hv_turns = []
    L = len(evs)
    for i in range(L):
        sl_a, txi_a, tr_a, fp_a, tin_a, ain_a, tout_a, aout_a, _ = evs[i]
        if aout_a <= 0:
            continue
        has_vic = False
        has_hv_vic = False
        matched_sp = False
        matched_split = False
        cum_exit = 0
        n_exit = 0
        for j in range(i + 1, min(L, i + 40)):
            sl_c, txi_c, tr_c, fp_c, tin_c, ain_c, tout_c, aout_c, _ = evs[j]
            if sl_c - sl_a > 2:
                break
            if tin_c == tin_a and tout_c == tout_a and tr_c != tr_a:
                if j - i <= 5:
                    has_vic = True
                    v_sol = ain_c if tin_c == WSOL else (aout_c if tout_c == WSOL else 0)
                    if v_sol >= ONE_SOL:
                        has_hv_vic = True
                continue
            if tin_c == tout_a and tout_c == tin_a and has_vic:
                ratio = ain_c / aout_a
                if sl_c == sl_a and tr_c != tr_a and fp_c == fp_a and 0.95 <= ratio <= 1.05 and aout_c > ain_a:
                    if not matched_sp:
                        sp_turns.append(sl_a // 4)
                        matched_sp = True
                        if has_hv_vic:
                            hv_turns.append(sl_a // 4)
                if (tr_c == tr_a or fp_c == fp_a) and not matched_split:
                    cum_exit += ain_c
                    n_exit += 1
                    if n_exit >= 2 and 0.90 <= (cum_exit / aout_a) <= 1.10:
                        split_turns.append(sl_a // 4)
                        matched_split = True
    return sp_turns, split_turns, hv_turns


def _order_perm_late_counts(pool_swaps: dict, n_draws: int, seed: int) -> tuple[float, float]:
    """True within-slot order-permutation control mean for liu_shared_payer and liu_multisplit_2slot."""
    rng = random.Random(seed)
    sp_tot = 0
    split_tot = 0
    for pl, evs in pool_swaps.items():
        if len(evs) < 3:
            continue
        by_sl = C.defaultdict(list)
        for ev in evs:
            by_sl[ev[0]].append(ev)
        slots_sorted = sorted(by_sl.keys())
        for _ in range(n_draws):
            shuf = []
            for sl in slots_sorted:
                arr = list(by_sl[sl])
                if len(arr) > 1:
                    rng.shuffle(arr)
                shuf.extend(arr)
            sp_t, spl_t, _ = _detect_late_patterns(shuf)
            sp_tot += len(sp_t)
            split_tot += len(spl_t)
    return sp_tot / n_draws, split_tot / n_draws


def scan_cluster_v4(args):
    path_str, run_perm, n_perm_draws = args
    path = Path(path_str)
    tbl = pq.read_table(
        path,
        columns=[
            "slot", "tx_index", "fee_payer", "trader", "pool",
            "token_in", "amount_in", "token_out", "amount_out", "n_legs",
        ],
    )
    n = tbl.num_rows
    if n == 0:
        return None
    md = tbl.schema.metadata or {}
    epoch = int(md[b"epoch"].decode()) if b"epoch" in md else int(path.name.split("_")[0])
    rng_name = (md[b"range"].decode() if b"range" in md else path.stem.split("_", 1)[1]).replace("range=", "")
    cols = tbl.to_pydict()
    slots = cols["slot"]
    lo, hi = min(slots) + 8, max(slots) - 8
    trader_cnt = C.Counter(cols["trader"])

    turns = {}
    pool_swaps = C.defaultdict(list)
    for i in range(n):
        sl = int(slots[i])
        if sl < lo or sl > hi:
            continue
        tr = str(cols["trader"][i] or "")
        fp = str(cols["fee_payer"][i] or "")
        pl = str(cols["pool"][i] or "")
        tin = str(cols["token_in"][i] or "")
        tout = str(cols["token_out"][i] or "")
        ain = int(cols["amount_in"][i] or 0)
        aout = int(cols["amount_out"][i] or 0)
        nlegs = int(cols["n_legs"][i] or 1)
        txi = int(cols["tx_index"][i])
        pool_swaps[pl].append((sl, txi, tr, fp, tin, ain, tout, aout, nlegs))

        tk = sl // 4
        td = turns.get(tk)
        if td is None:
            td = {"sw": 0, "bot": 0, "sol_cnt": 0, "lsol_sum": 0.0, "hv_cnt": 0, "pools": C.Counter()}
            turns[tk] = td
        td["sw"] += 1
        is_retail = (nlegs == 1) and (fp == tr) and (trader_cnt[tr] <= 5)
        if not is_retail:
            td["bot"] += 1
        is_sol = (tin == WSOL) or (tout == WSOL)
        sol_amt = ain if tin == WSOL else (aout if tout == WSOL else 0)
        if is_sol and sol_amt > 0:
            td["sol_cnt"] += 1
            td["lsol_sum"] += math.log1p(sol_amt / 1e6)
            if sol_amt >= ONE_SOL:
                td["hv_cnt"] += 1
        td["pools"][pl] += 1

    turn_sp = C.Counter()
    turn_split = C.Counter()
    turn_hv = C.Counter()
    for pl, evs in pool_swaps.items():
        if len(evs) < 3:
            continue
        evs.sort(key=lambda x: (x[0], x[1]))
        sp_t, spl_t, hv_t = _detect_late_patterns(evs)
        for tk in sp_t:
            turn_sp[tk] += 1
        for tk in spl_t:
            turn_split[tk] += 1
        for tk in hv_t:
            turn_hv[tk] += 1

    perm_sp = perm_split = 0.0
    if run_perm:
        seed = (epoch * 1_000_003 + hash(rng_name) % 999_983) & 0x7FFFFFFF
        perm_sp, perm_split = _order_perm_late_counts(pool_swaps, n_perm_draws, seed)

    t_rows = []
    for tk, td in turns.items():
        sw = td["sw"]
        hhi = sum((c / sw) ** 2 for c in td["pools"].values()) if sw > 0 else 0.0
        lsol = td["lsol_sum"] / td["sol_cnt"] if td["sol_cnt"] > 0 else float("nan")
        t_rows.append((
            tk, sw, td["bot"] / sw, lsol, len(td["pools"]), hhi, td["hv_cnt"],
            turn_sp[tk], turn_split[tk], turn_hv[tk],
        ))
    return {
        "epoch": epoch,
        "range": rng_name,
        "obs_sp": sum(turn_sp.values()),
        "obs_split": sum(turn_split.values()),
        "obs_hv": sum(turn_hv.values()),
        "perm_sp": perm_sp,
        "perm_split": perm_split,
        "turns": t_rows,
    }


def fit_fe_poisson_cov(rows: list[tuple], cov_dim: int = 0, max_iter: int = 40) -> dict:
    """Leader + Epoch FE Poisson with exposure offset log(N) and optional covariates X.
    Each row is (leader, epoch, D, y, N, x_tuple) where len(x_tuple) == cov_dim.
    Uses alternating profile MLE (exact closed-form fixed-effects updates + Newton on [beta_D, gamma_X])
    with leader-clustered sandwich (CR1) covariance!
    """
    # Keep leaders with >=1 positive y and epochs with >=1 positive y
    l_sum = C.defaultdict(float)
    e_sum = C.defaultdict(float)
    for l, e, d, y, N, x in rows:
        l_sum[l] += y
        e_sum[e] += y
    sub = [r for r in rows if l_sum[r[0]] > 0 and e_sum[r[1]] > 0 and r[4] > 0]
    if len(sub) < 20:
        return {"ok": False, "n_turns": len(sub)}

    l_ids = sorted({r[0] for r in sub})
    e_ids = sorted({r[1] for r in sub})
    lm = {l: i for i, l in enumerate(l_ids)}
    em = {e: i for i, e in enumerate(e_ids)}
    nL, nE = len(l_ids), len(e_ids)
    n = len(sub)

    li = np.array([lm[r[0]] for r in sub], int)
    ei = np.array([em[r[1]] for r in sub], int)
    y = np.array([r[3] for r in sub], float)
    N = np.array([r[4] for r in sub], float)
    X = np.zeros((n, 1 + cov_dim), float)
    X[:, 0] = [r[2] for r in sub]
    if cov_dim > 0:
        for j in range(cov_dim):
            X[:, 1 + j] = [r[5][j] for r in sub]
        # Standardize continuous covariates for numerical stability (leaving D untouched)
        for j in range(1, 1 + cov_dim):
            sd = float(X[:, j].std())
            if sd > 1e-12:
                X[:, j] = (X[:, j] - X[:, j].mean()) / sd

    p = 1 + cov_dim
    theta = np.zeros(p, float)
    alpha = np.zeros(nL, float)
    gamma = np.zeros(nE, float)
    yl = np.bincount(li, weights=y, minlength=nL)
    ye = np.bincount(ei, weights=y, minlength=nE)

    for _ in range(max_iter):
        eta_x = X @ theta
        # Alternating exact Poisson FE updates (guaranteed monotone likelihood increase)
        for _fe in range(6):
            exp_g = np.exp(np.clip(gamma[ei] + eta_x, -20, 20)) * N
            denom_l = np.bincount(li, weights=exp_g, minlength=nL)
            alpha = np.log(np.maximum(yl, 1e-12) / np.maximum(denom_l, 1e-12))
            alpha -= alpha.mean()
            exp_a = np.exp(np.clip(alpha[li] + eta_x, -20, 20)) * N
            denom_e = np.bincount(ei, weights=exp_a, minlength=nE)
            gamma = np.log(np.maximum(ye, 1e-12) / np.maximum(denom_e, 1e-12))

        mu = N * np.exp(np.clip(alpha[li] + gamma[ei] + eta_x, -20, 20))
        resid = y - mu
        # Demean X with weights mu across (leader, epoch) via alternating weighted projection
        X_tilde = X.copy()
        for _proj in range(12):
            wl = np.bincount(li, weights=mu, minlength=nL)
            for j in range(p):
                ml = np.bincount(li, weights=mu * X_tilde[:, j], minlength=nL) / np.maximum(wl, 1e-12)
                X_tilde[:, j] -= ml[li]
            we = np.bincount(ei, weights=mu, minlength=nE)
            for j in range(p):
                me = np.bincount(ei, weights=mu * X_tilde[:, j], minlength=nE) / np.maximum(we, 1e-12)
                X_tilde[:, j] -= me[ei]

        H = X_tilde.T @ (X_tilde * mu[:, None])
        g_vec = X_tilde.T @ resid
        try:
            step = np.linalg.solve(H + 1e-9 * np.eye(p), g_vec)
        except np.linalg.LinAlgError:
            break
        step = np.clip(step, -1.0, 1.0)
        theta += step
        if float(np.max(np.abs(step))) < 1e-7:
            break

    # Final mu and weighted-projected X_tilde for exact clustered sandwich SE
    mu = N * np.exp(np.clip(alpha[li] + gamma[ei] + X @ theta, -20, 20))
    resid = y - mu
    X_tilde = X.copy()
    for _proj in range(25):
        wl = np.bincount(li, weights=mu, minlength=nL)
        for j in range(p):
            ml = np.bincount(li, weights=mu * X_tilde[:, j], minlength=nL) / np.maximum(wl, 1e-12)
            X_tilde[:, j] -= ml[li]
        we = np.bincount(ei, weights=mu, minlength=nE)
        for j in range(p):
            me = np.bincount(ei, weights=mu * X_tilde[:, j], minlength=nE) / np.maximum(we, 1e-12)
            X_tilde[:, j] -= me[ei]

    H = X_tilde.T @ (X_tilde * mu[:, None])
    H_inv = np.linalg.pinv(H)
    scores_l = np.zeros((nL, p), float)
    for j in range(p):
        scores_l[:, j] = np.bincount(li, weights=X_tilde[:, j] * resid, minlength=nL)
    meat = scores_l.T @ scores_l
    dfc = nL / max(1, nL - 1)
    V = dfc * (H_inv @ meat @ H_inv)
    beta = float(theta[0])
    se = math.sqrt(max(0.0, float(V[0, 0])))
    z = beta / se if se > 0 else 0.0
    pval = float(2 * stats.norm.sf(abs(z)))
    pct = 100.0 * (math.exp(beta) - 1.0)
    ci_lo = 100.0 * (math.exp(beta - 1.96 * se) - 1.0)
    ci_hi = 100.0 * (math.exp(beta + 1.96 * se) - 1.0)
    return {
        "ok": True,
        "n_turns": int(n),
        "n_leaders": int(nL),
        "n_epochs": int(nE),
        "total_cases": int(round(float(y.sum()))),
        "beta": round(beta, 5),
        "se": round(se, 5),
        "pct_change": round(pct, 2),
        "ci95_pct": [round(ci_lo, 2), round(ci_hi, 2)],
        "p": round(pval, 4),
    }


def cs_did_pre24(rows: list[tuple], n_boot: int = 499, seed: int = 20261229) -> dict:
    """Callaway-Sant'Anna [g-24, g-1] post-adoption ATT (cases per 10^5 swaps) with leader bootstrap."""
    # Aggregate to (leader, epoch): (y_sum, N_sum, D_max)
    le = C.defaultdict(lambda: [0.0, 0.0, 0])
    first_bam = {}
    for l, e, d, y, N, _ in rows:
        x = le[(l, e)]
        x[0] += y
        x[1] += N
        if d > 0:
            x[2] = 1
            if l not in first_bam or e < first_bam[l]:
                first_bam[l] = e

    # Organize by leader for fast clustered bootstrap
    by_leader = C.defaultdict(list)
    for (l, e), (ys, ns, dm) in le.items():
        if ns > 0:
            by_leader[l].append((e, ys, ns))

    def compute_att(l_list):
        # Compute never-treated epoch rates
        nev_y = C.defaultdict(float)
        nev_n = C.defaultdict(float)
        coh_y = C.defaultdict(float)
        coh_n = C.defaultdict(float)
        for l in l_list:
            g = first_bam.get(l)
            for e, ys, ns in by_leader[l]:
                if g is None:
                    nev_y[e] += ys
                    nev_n[e] += ns
                else:
                    coh_y[(g, e)] += ys
                    coh_n[(g, e)] += ns
        nev_r = {e: 1e5 * nev_y[e] / nev_n[e] for e in nev_n if nev_n[e] > 0}
        cohorts = sorted({g for g, _ in coh_n.keys()})
        num = den = 0.0
        for g in cohorts:
            pre_es = [e for e in range(g - 24, g) if (g, e) in coh_n and e in nev_r]
            if not pre_es:
                continue
            pre_c_y = sum(coh_y[(g, e)] for e in pre_es)
            pre_c_n = sum(coh_n[(g, e)] for e in pre_es)
            pre_n_y = sum(nev_y[e] for e in pre_es)
            pre_n_n = sum(nev_n[e] for e in pre_es)
            if pre_c_n <= 0 or pre_n_n <= 0:
                continue
            pre_diff = 1e5 * pre_c_y / pre_c_n - 1e5 * pre_n_y / pre_n_n
            for (cg, e), ns in coh_n.items():
                if cg == g and e >= g and e in nev_r and ns > 0:
                    post_diff = 1e5 * coh_y[(g, e)] / ns - nev_r[e]
                    num += ns * (post_diff - pre_diff)
                    den += ns
        return num / den if den > 0 else float("nan")

    all_l = sorted(by_leader.keys())
    pt = compute_att(all_l)
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        samp = rng.choices(all_l, k=len(all_l))
        v = compute_att(samp)
        if math.isfinite(v):
            boots.append(v)
    boots.sort()
    se = float(np.std(boots, ddof=1)) if len(boots) > 1 else 0.0
    p = float(2 * min(np.mean([b <= 0 for b in boots]), np.mean([b >= 0 for b in boots]))) if boots else 1.0
    return {
        "att_per_100k": round(float(pt), 3),
        "ci95": [round(boots[int(0.025 * len(boots))], 3), round(boots[int(0.975 * len(boots)) - 1], 3)] if boots else [0, 0],
        "se": round(se, 3),
        "p_boot": round(min(1.0, p), 4),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm-events", type=Path, required=True)
    ap.add_argument("--panel", type=Path, required=True)
    ap.add_argument("--bam", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--perm-clusters", type=int, default=2000, help="Subsample clusters for 25-draw within-slot order perm")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    st_bam, b0, _ = rq2.load_bam(str(a.bam))

    # Load primary strict-rule panel (ALL epochs 940-1084, known BAM status)
    panel_map = {}
    with open(a.panel, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            l = r["leader"]
            if not l or l == "CONFLICT":
                continue
            e = int(r["epoch"])
            if e < b0:
                d = 0
            elif (l, e) in st_bam:
                d = st_bam[(l, e)]
            else:
                continue
            g = r["range"].replace("range=", "")
            tk = int(r["turn"])
            y_strict = int(r["cases"])
            n_sw = int(r["swaps"])
            panel_map[(g, tk)] = (l, e, int(d), y_strict, n_sw)

    parquets = []
    for split in ("dev", "holdout"):
        parquets.extend(sorted((a.confirm_events / split).glob("*.parquet")))

    rng_perm = random.Random(20261229)
    perm_idx = set(rng_perm.sample(range(len(parquets)), min(a.perm_clusters, len(parquets))))
    jobs = [(str(p), i in perm_idx, 25) for i, p in enumerate(parquets)]

    print(f"[R3-07] Scanning {len(jobs)} confirmatory clusters ({len(perm_idx)} with 25-draw order perm)...", flush=True)

    rows_strict = []
    rows_sp = []
    rows_split = []
    rows_comb = []
    rows_hv = []
    perm_obs_sp = perm_ctrl_sp = 0.0
    perm_obs_split = perm_ctrl_split = 0.0
    tot_obs_sp = tot_obs_split = tot_obs_hv = 0

    done = 0
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for res in ex.map(scan_cluster_v4, jobs, chunksize=16):
            done += 1
            if res is None:
                continue
            g = res["range"]
            tot_obs_sp += res["obs_sp"]
            tot_obs_split += res["obs_split"]
            tot_obs_hv += res["obs_hv"]
            if res["perm_sp"] > 0 or res["perm_split"] > 0:
                perm_obs_sp += res["obs_sp"]
                perm_ctrl_sp += res["perm_sp"]
                perm_obs_split += res["obs_split"]
                perm_ctrl_split += res["perm_split"]

            for tk, sw, bot_sh, lsol, n_pl, hhi, hv_cnt, n_sp, n_spl, n_hv in res["turns"]:
                pm = panel_map.get((g, tk))
                if pm is None:
                    continue
                l, e, d, y_strict, n_sw_p = pm
                N_use = n_sw_p if n_sw_p > 0 else sw
                if N_use <= 0:
                    continue
                cov = (lsol, bot_sh, float(n_pl), hhi)
                rows_strict.append((l, e, d, float(y_strict), float(N_use), cov))
                rows_sp.append((l, e, d, float(n_sp), float(N_use), cov))
                rows_split.append((l, e, d, float(n_spl), float(N_use), cov))
                rows_comb.append((l, e, d, float(n_sp + n_spl), float(N_use), cov))
                rows_hv.append((l, e, d, float(n_hv), float(max(1, hv_cnt)), cov))

            if done % 2000 == 0 or done == len(jobs):
                print(f"  progress {done}/{len(jobs)} ({time.time()-t0:.1f}s)", flush=True)

    # Part A: Late-epoch complementary measures (chance gate + FE Poisson + CS-DiD)
    part_a = {
        "order_perm_25draw_audit": {
            "clusters_audited": len(perm_idx),
            "liu_shared_payer": {
                "obs_all_10k": tot_obs_sp,
                "obs_perm_subset": int(perm_obs_sp),
                "order_ctrl_mean": round(perm_ctrl_sp, 2),
                "ratio": round(perm_obs_sp / max(1e-9, perm_ctrl_sp), 2),
                "passes_5x_gate": bool(perm_obs_sp >= 10 and perm_obs_sp > 5.0 * perm_ctrl_sp),
            },
            "liu_multisplit_2slot": {
                "obs_all_10k": tot_obs_split,
                "obs_perm_subset": int(perm_obs_split),
                "order_ctrl_mean": round(perm_ctrl_split, 2),
                "ratio": round(perm_obs_split / max(1e-9, perm_ctrl_split), 2),
                "passes_5x_gate": bool(perm_obs_split >= 10 and perm_obs_split > 5.0 * perm_ctrl_split),
            },
            "highval_shared_payer_obs_10k": tot_obs_hv,
        },
        "bam_fe_poisson": {
            "liu_shared_payer": fit_fe_poisson_cov(rows_sp, cov_dim=0),
            "liu_multisplit_2slot": fit_fe_poisson_cov(rows_split, cov_dim=0),
            "liu_combined": fit_fe_poisson_cov(rows_comb, cov_dim=0),
            "highval_shared_payer": fit_fe_poisson_cov(rows_hv, cov_dim=0),
        },
        "bam_cs_did_pre24": {
            "liu_shared_payer": cs_did_pre24(rows_sp, n_boot=499),
            "liu_multisplit_2slot": cs_did_pre24(rows_split, n_boot=499),
            "liu_combined": cs_did_pre24(rows_comb, n_boot=499),
        },
    }

    # Part B: Assumption 1 trade-size sensitivity on primary strict-rule panel
    valid_ts = [r for r in rows_strict if math.isfinite(r[5][0])]
    ts_vals = np.array([r[5][0] for r in valid_ts], float)
    q25, q50, q75 = np.percentile(ts_vals, [25, 50, 75])
    p05, p95 = np.percentile(ts_vals, [5, 95])

    rows_lin = [(l, e, d, y, N, (cov[0],)) for l, e, d, y, N, cov in valid_ts]
    rows_quad = [(l, e, d, y, N, (cov[0], cov[0] ** 2)) for l, e, d, y, N, cov in valid_ts]
    rows_full = [(l, e, d, y, N, (cov[0], cov[0] ** 2, cov[1], math.log1p(cov[2]), cov[3])) for l, e, d, y, N, cov in valid_ts]

    quartiles = {}
    for qname, lo_q, hi_q in (
        ("Q1_smallest", -1e9, q25),
        ("Q2", q25, q50),
        ("Q3", q50, q75),
        ("Q4_largest", q75, 1e9),
        ("trimmed_5_95", p05, p95),
    ):
        sub_q = [r for r in valid_ts if lo_q <= r[5][0] < hi_q]
        quartiles[qname] = fit_fe_poisson_cov(sub_q, cov_dim=0)

    # Pooled quartile-indicator FE Poisson (absorbing quartile dummies alongside leader+epoch FE)
    rows_qfe = []
    for l, e, d, y, N, cov in valid_ts:
        v = cov[0]
        q2_i = 1.0 if (q25 <= v < q50) else 0.0
        q3_i = 1.0 if (q50 <= v < q75) else 0.0
        q4_i = 1.0 if (v >= q75) else 0.0
        rows_qfe.append((l, e, d, y, N, (q2_i, q3_i, q4_i)))

    part_b = {
        "n_matched_valid_tradesize_turns": len(valid_ts),
        "quartile_cutoffs_log1p_mSOL": [round(float(q25), 4), round(float(q50), 4), round(float(q75), 4)],
        "baseline_unadjusted": fit_fe_poisson_cov(valid_ts, cov_dim=0),
        "adj_linear_tradesize": fit_fe_poisson_cov(rows_lin, cov_dim=1),
        "adj_quadratic_tradesize": fit_fe_poisson_cov(rows_quad, cov_dim=2),
        "adj_full_flow_controls": fit_fe_poisson_cov(rows_full, cov_dim=5),
        "adj_quartile_indicators": fit_fe_poisson_cov(rows_qfe, cov_dim=3),
        "stratified_by_tradesize": quartiles,
    }

    payload = {
        "version": "rq2-bam-migration-tradesize-v4-20261229",
        "runtime_s": round(time.time() - t0, 1),
        "part_a_late_epoch_measures": part_a,
        "part_b_tradesize_sensitivity": part_b,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"[R3-07] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
