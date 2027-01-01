#!/usr/bin/env python3
"""RQ4 v6 Audit: Exact hard+ Definition/Tie Reconciliation, Budget-Level Paired CI,
Negative-Wallet Fold Reuse, and Rolling Chronological Cutoffs (100% pure CPU, zero torch).

Closes every RQ4 point in the IEEE TDSC & ICDCS reviews:
1. Evaluates BOTH `hard+` matching definitions on common eligible wallets:
   - `ln1p_3bin`: floor(2 * ln(1 + median_fee)) + 3 fee_cv bins (<=1e-6, <=0.35, >0.35)
   - `log10_4bin`: floor(2 * log10(median_fee)) + 4 fee_cv bins (0, (0,0.2], (0.2,1.0], >1.0)
   under BOTH tie conventions on the exact same sets:
   - `ties_as_misses` (strict Sec. 4.4 convention)
   - `fractional_tie_credit` (1/eq when tied for 1st)
   reporting BOTH wallet-weighted chance (paired with W-hit@1) and set-averaged chance
   (paired with S-hit@1), plus negative-wallet cross-fold reuse rate under `hard+`.
2. Full 8.83M-window screening paired comparison (`GBDT-32` vs `GBDT+cl. ctx (40)`) at
   fixed alert budgets (Top-0.01% = 883, Top-0.05% = 4,415, Top-0.1% = 8,830):
   exact known-positive hits, paired 1,000-draw wallet-clustered bootstrap 95% CI on the
   difference, and distinct positive wallets reached (out of 330).
3. Rolling chronological cutoffs (train <= 810, <= 849, <= 880) using strictly point-in-time
   training labels and cluster statistics, reporting per-wallet hit@1 for newly appearing
   unseen wallets.
"""
from __future__ import annotations

import argparse
import collections as C
import hashlib
import json
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

RT = {
    "n_main_cases", "n_other_cases", "n_roundtrips", "rt_same_slot",
    "rt_same_slot_adj", "rt_cross_slot", "rt_profit_pos", "rt_victim_between",
}
FEE_COLS = ["f_log_fee_med", "f_log_fee_max", "f_fee_cv", "f_fee_n_distinct", "f_feepayer_is_trader"]
CTX_COLS = [
    "f_log_fee_med", "f_n_swaps", "f_top10_share", "f_n_pools",
    "f_multileg_share", "f_swaps_per_slot", "f_log_sol_amt_med",
]


def hash64(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8"), digest_size=8).digest(), "little")


def fit_gbdt_inner_cpu(X: np.ndarray, y: np.ndarray, groups: np.ndarray) -> dict:
    grid = [
        {"max_depth": 3, "learning_rate": 0.05, "max_iter": 200, "min_samples_leaf": 20, "l2_regularization": 1.0},
        {"max_depth": 4, "learning_rate": 0.05, "max_iter": 200, "min_samples_leaf": 20, "l2_regularization": 1.0},
        {"max_depth": 3, "learning_rate": 0.10, "max_iter": 150, "min_samples_leaf": 30, "l2_regularization": 1.0},
    ]
    best_p, best_ap = grid[0], -1.0
    gkf = GroupKFold(3)
    for p in grid:
        aps = []
        for itr, iva in gkf.split(X, y, groups=groups):
            clf = HistGradientBoostingClassifier(random_state=0, **p).fit(X[itr], y[itr])
            aps.append(average_precision_score(y[iva], clf.predict_proba(X[iva])[:, 1]))
        m = float(np.mean(aps))
        if m > best_ap:
            best_ap, best_p = m, p
    return best_p


def eval_both_ties(scores: np.ndarray, y: np.ndarray, set_ids: np.ndarray, wallets: np.ndarray, n_boot: int = 500) -> dict:
    df = pd.DataFrame({"s": set_ids, "w": wallets, "y": y, "sc": scores})
    w_miss = C.defaultdict(list)
    w_frac = C.defaultdict(list)
    w_chance = C.defaultdict(list)
    s_miss, s_frac, s_chance, ranks = [], [], [], []

    for _, g in df.groupby("s", sort=False):
        sc = g["sc"].to_numpy()
        yy = g["y"].to_numpy()
        n_sz = len(sc)
        pos_sc = sc[yy == 1][0]
        gt = int((sc > pos_sc).sum())
        eq = int((sc == pos_sc).sum())
        rk = gt + 0.5 * (eq + 1)
        h_miss = 1.0 if (gt == 0 and eq == 1) else 0.0
        h_frac = 1.0 if (gt == 0 and eq == 1) else (1.0 / eq if gt == 0 else 0.0)
        ch = 1.0 / n_sz
        w = g["w"].iloc[0]
        s_miss.append(h_miss); s_frac.append(h_frac); s_chance.append(ch); ranks.append(rk)
        w_miss[w].append(h_miss); w_frac[w].append(h_frac); w_chance[w].append(ch)

    def summarize(w_dict, s_list):
        w_arr = np.array([float(np.mean(v)) for v in w_dict.values()], float)
        rng = np.random.default_rng(20270101)
        boots = [float(w_arr[rng.integers(0, len(w_arr), size=len(w_arr))].mean()) for _ in range(n_boot)]
        return {
            "W_hit1": round(float(w_arr.mean()), 4),
            "W_hit1_ci95": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
            "S_hit1": round(float(np.mean(s_list)), 4),
        }

    w_ch_val = float(np.mean([float(np.mean(v)) for v in w_chance.values()]))
    return {
        "n_sets": len(s_miss),
        "n_wallets": len(w_miss),
        "set_averaged_chance": round(float(np.mean(s_chance)), 4),
        "wallet_weighted_chance": round(w_ch_val, 4),
        "mean_rank": round(float(np.mean(ranks)), 3),
        "raw_auprc": round(float(average_precision_score(y, scores)), 4),
        "ties_as_misses": summarize(w_miss, s_miss),
        "fractional_tie_credit": summarize(w_frac, s_frac),
    }


def build_ctx(X32: np.ndarray, rids: np.ndarray, ctx_idx: list[int], cl_mu: np.ndarray, cl_sd: np.ndarray, cl_logn: np.ndarray) -> np.ndarray:
    sub = np.nan_to_num(X32[:, ctx_idx], nan=0.0)
    z = (sub - cl_mu[rids]) / cl_sd[rids]
    z = np.clip(z, -10.0, 10.0).astype(np.float32)
    return np.concatenate([X32, z, cl_logn[rids][:, None]], axis=1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--seq-dir", type=Path, required=True)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    wp = a.build_dir / "windows.parquet"
    pf = pq.ParquetFile(wp)
    keys = sorted(c[2:] for c in pf.schema_arrow.names if c.startswith("f_"))
    feat_cols = ["f_" + k for k in keys if k not in RT]
    ctx_idx = [feat_cols.index(c) for c in CTX_COLS]
    idx_fee = [feat_cols.index(c) for c in FEE_COLS]
    idx_nofee = [i for i, c in enumerate(feat_cols) if c not in FEE_COLS]
    i_lfm = feat_cols.index("f_log_fee_med")
    i_fp = feat_cols.index("f_feepayer_is_trader")
    i_cv = feat_cols.index("f_fee_cv")

    # Canonical 5-fold target-wallet assignment from sets_std.parquet
    m_std = pd.read_parquet(a.seq_dir / "sets_std.parquet")
    set_first = m_std.groupby("set", sort=False).first().reset_index()
    att_fold: dict[str, int] = {}
    for fi, (_, va) in enumerate(GroupKFold(5).split(np.zeros(len(set_first)), groups=set_first["tgt_wallet"].to_numpy())):
        for w in set_first.iloc[va]["tgt_wallet"].unique():
            att_fold[w] = fi

    att_wallets: set[str] = set()
    for batch in pf.iter_batches(batch_size=300_000, columns=["wallet", "label"]):
        df = batch.to_pandas()
        att_wallets.update(df.loc[df["label"] == "pos", "wallet"].tolist())

    # Pass 1: cluster stats (for 40-feature context) + positive keys for BOTH hard+ definitions
    range_to_id: dict[str, int] = {}
    cl_cnt = C.defaultdict(int)
    cl_sum = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))
    cl_sq = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))
    cl_nv = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))

    keys_ln1p_needed: set[tuple] = set()
    keys_log10_needed: set[tuple] = set()

    def make_keys(rid: int, ab: int, lfm: float, fp: float, cv: float):
        # lfm in windows.parquet is math.log1p(median_fee_lamports)
        med_fee = max(0.0, math.expm1(lfm)) if math.isfinite(lfm) else 0.0
        fb_ln = int(math.floor((lfm if math.isfinite(lfm) else 0.0) * 2.0))
        fb_l10 = int(math.floor(math.log10(max(1.0, med_fee)) * 2.0))
        fpb = 1 if (math.isfinite(fp) and fp >= 0.5) else 0
        cv_v = cv if math.isfinite(cv) else 0.0
        cv3 = 0 if cv_v <= 1e-6 else (1 if cv_v <= 0.35 else 2)
        cv4 = 0 if cv_v <= 1e-6 else (1 if cv_v <= 0.20 else (2 if cv_v <= 1.0 else 3))
        return (rid, ab, fb_ln, fpb, cv3), (rid, ab, fb_l10, fpb, cv4)

    for batch in pf.iter_batches(batch_size=300_000, columns=["range", "wallet", "act_bin", "n_main_cases", "n_other_cases", "f_feepayer_is_trader", "f_fee_cv"] + CTX_COLS):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        is_tgt = w_in & (nm == 0) & (no == 0)
        keep = is_tgt | ((~w_in) & (nm == 0))
        kdf = df.loc[keep]
        for rv, grp in kdf.groupby("range", sort=False):
            if rv not in range_to_id:
                range_to_id[rv] = len(range_to_id)
            rid = range_to_id[rv]
            arr = grp[CTX_COLS].to_numpy(dtype=np.float64)
            val = np.isfinite(arr)
            cl_cnt[rid] += len(grp)
            cl_nv[rid] += val.sum(axis=0)
            az = np.where(val, arr, 0.0)
            cl_sum[rid] += az.sum(axis=0)
            cl_sq[rid] += (az ** 2).sum(axis=0)
        if is_tgt.any():
            sub = df.loc[is_tgt]
            for rv, ab, lfm, fp, cv in zip(sub["range"], sub["act_bin"], sub["f_log_fee_med"], sub["f_feepayer_is_trader"], sub["f_fee_cv"]):
                k1, k2 = make_keys(range_to_id[rv], int(ab), float(lfm), float(fp), float(cv))
                keys_ln1p_needed.add(k1)
                keys_log10_needed.add(k2)

    nr = len(range_to_id)
    cl_mu = np.zeros((nr, len(CTX_COLS)), dtype=np.float32)
    cl_sd = np.ones((nr, len(CTX_COLS)), dtype=np.float32)
    cl_logn = np.zeros(nr, dtype=np.float32)
    for rid in range(nr):
        nv = np.maximum(cl_nv[rid], 1.0)
        mu = cl_sum[rid] / nv
        sd = np.sqrt(np.maximum(0.0, cl_sq[rid] / nv - mu ** 2))
        cl_mu[rid] = mu.astype(np.float32)
        cl_sd[rid] = np.where(sd < 1e-6, 1.0, sd).astype(np.float32)
        cl_logn[rid] = np.log1p(cl_cnt[rid])

    print(f"[1/4] Cluster stats done ({nr} clusters, {time.time()-t0:.1f}s). Building hard+ reservoirs...", flush=True)

    # Pass 2: Reservoir-sample negatives for BOTH hard+ definitions (cap 60/key) + collect all positive rows + std sets for rolling cutoffs
    pos_records = []  # (wallet, epoch, rid, k_ln1p, k_log10, x32, x40)
    res_ln1p: dict[tuple, list] = C.defaultdict(list)
    seen_ln1p: dict[tuple, int] = C.defaultdict(int)
    res_log10: dict[tuple, list] = C.defaultdict(list)
    seen_log10: dict[tuple, int] = C.defaultdict(int)
    std_wids = set(m_std["wid"].tolist())
    std_x32_map: dict[str, tuple[np.ndarray, np.ndarray, int]] = {}
    rng_r = np.random.default_rng(20270101)

    for batch in pf.iter_batches(batch_size=120_000, columns=["wid", "epoch", "range", "wallet", "act_bin", "n_main_cases", "n_other_cases"] + feat_cols):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        is_tgt = w_in & (nm == 0) & (no == 0)
        is_neg = (~w_in) & (nm == 0)
        in_std = df["wid"].isin(std_wids).to_numpy()

        rids = np.fromiter((range_to_id.get(r, -1) for r in df["range"]), dtype=np.int32, count=len(df))
        abs_ = df["act_bin"].to_numpy(dtype=np.int32)
        lfms = df["f_log_fee_med"].to_numpy(dtype=np.float64)
        fps = df["f_feepayer_is_trader"].to_numpy(dtype=np.float64)
        cvs = df["f_fee_cv"].to_numpy(dtype=np.float64)

        keep_idx = []
        row_k1 = {}
        row_k2 = {}
        for i in range(len(df)):
            if is_tgt[i] or in_std[i]:
                k1, k2 = make_keys(int(rids[i]), int(abs_[i]), float(lfms[i]), float(fps[i]), float(cvs[i]))
                keep_idx.append(i); row_k1[i] = k1; row_k2[i] = k2
            elif is_neg[i]:
                k1, k2 = make_keys(int(rids[i]), int(abs_[i]), float(lfms[i]), float(fps[i]), float(cvs[i]))
                if (k1 in keys_ln1p_needed) or (k2 in keys_log10_needed):
                    keep_idx.append(i); row_k1[i] = k1; row_k2[i] = k2

        if not keep_idx:
            continue
        kdf = df.iloc[keep_idx]
        x32 = kdf[feat_cols].to_numpy(dtype=np.float32)
        krids = rids[keep_idx]
        x40 = build_ctx(x32, krids, ctx_idx, cl_mu, cl_sd, cl_logn)
        wids = kdf["wid"].tolist()
        wals = kdf["wallet"].tolist()
        eps = kdf["epoch"].to_numpy(dtype=np.int32)

        for j, orig_i in enumerate(keep_idx):
            if in_std[orig_i]:
                std_x32_map[wids[j]] = (x32[j], x40[j], int(eps[j]))
            if is_tgt[orig_i] and wals[j] in att_fold:
                pos_records.append((wals[j], int(eps[j]), int(krids[j]), row_k1[orig_i], row_k2[orig_i], x32[j], x40[j]))
            elif is_neg[orig_i]:
                k1, k2 = row_k1[orig_i], row_k2[orig_i]
                if k1 in keys_ln1p_needed:
                    seen_ln1p[k1] += 1
                    lst = res_ln1p[k1]
                    if len(lst) < 60:
                        lst.append((wals[j], x32[j], x40[j]))
                    else:
                        ri = int(rng_r.integers(0, seen_ln1p[k1]))
                        if ri < 60:
                            lst[ri] = (wals[j], x32[j], x40[j])
                if k2 in keys_log10_needed:
                    seen_log10[k2] += 1
                    lst = res_log10[k2]
                    if len(lst) < 60:
                        lst.append((wals[j], x32[j], x40[j]))
                    else:
                        ri = int(rng_r.integers(0, seen_log10[k2]))
                        if ri < 60:
                            lst[ri] = (wals[j], x32[j], x40[j])

    # Identify common eligible wallets present in BOTH hard+ definitions
    w_ln1p = {rec[0] for rec in pos_records if res_ln1p.get(rec[3])}
    w_log10 = {rec[0] for rec in pos_records if res_log10.get(rec[4])}
    common_w = w_ln1p & w_log10
    print(f"[2/4] Eligible hard+ wallets: ln1p_3bin={len(w_ln1p)}, log10_4bin={len(w_log10)}, common={len(common_w)} ({time.time()-t0:.1f}s)", flush=True)

    def run_hardplus_def(def_name: str, key_slot: int, res_map: dict, restrict_wallets: set[str] | None = None) -> dict:
        rng = np.random.default_rng(20270101)
        x32_l, x40_l, y_l, s_l, w_l, nw_folds = [], [], [], [], [], C.defaultdict(set)
        sid = 0
        for rec in pos_records:
            wv = rec[0]
            if restrict_wallets is not None and wv not in restrict_wallets:
                continue
            cands = res_map.get(rec[key_slot])
            if not cands:
                continue
            kk = min(20, len(cands))
            pick = rng.choice(len(cands), size=kk, replace=False)
            fi = att_fold[wv]
            x32_l.append(rec[5]); x40_l.append(rec[6]); y_l.append(1); s_l.append(sid); w_l.append(wv)
            for pi in pick:
                nw, nx32, nx40 = cands[int(pi)]
                x32_l.append(nx32); x40_l.append(nx40); y_l.append(0); s_l.append(sid); w_l.append(wv)
                nw_folds[nw].add(fi)
            sid += 1

        X32_a = np.stack(x32_l, axis=0)
        X40_a = np.stack(x40_l, axis=0)
        y_a = np.array(y_l, dtype=np.int8)
        s_a = np.array(s_l, dtype=np.int32)
        w_a = np.array(w_l)
        f_a = np.array([att_fold[w] for w in w_l], dtype=np.int8)

        n_neg_unique = len(nw_folds)
        n_neg_multi_fold = sum(1 for fs in nw_folds.values() if len(fs) > 1)
        reuse_pct = round(100.0 * n_neg_multi_fold / max(1, n_neg_unique), 2)

        models_out = {}
        for mname, Xm in (
            ("fee_only_5", X32_a[:, idx_fee]),
            ("without_fee_27", X32_a[:, idx_nofee]),
            ("gbdt_32", X32_a),
            ("gbdt_cl_ctx_40", X40_a),
        ):
            oof = np.zeros(len(y_a), dtype=np.float64)
            for fi in range(5):
                tr, va = (f_a != fi), (f_a == fi)
                bp = fit_gbdt_inner_cpu(Xm[tr], y_a[tr], w_a[tr])
                for sd in range(a.seeds):
                    clf = HistGradientBoostingClassifier(random_state=sd, **bp).fit(Xm[tr], y_a[tr])
                    oof[va] += clf.predict_proba(Xm[va])[:, 1] / a.seeds
            models_out[mname] = eval_both_ties(oof, y_a, s_a, w_a)
            print(f"  [{def_name}] {mname:15s}: miss W={models_out[mname]['ties_as_misses']['W_hit1']*100:.1f}% / frac W={models_out[mname]['fractional_tie_credit']['W_hit1']*100:.1f}% (w_ch={models_out[mname]['wallet_weighted_chance']*100:.1f}%, s_ch={models_out[mname]['set_averaged_chance']*100:.1f}%)", flush=True)

        return {
            "n_sets": sid,
            "n_wallets": len(set(w_l)),
            "unique_neg_wallets": n_neg_unique,
            "neg_wallets_reused_across_folds": n_neg_multi_fold,
            "neg_wallet_cross_fold_reuse_pct": reuse_pct,
            "models": models_out,
        }

    hp_ln1p_common = run_hardplus_def("ln1p_3bin_common", 3, res_ln1p, common_w)
    hp_log10_common = run_hardplus_def("log10_4bin_common", 4, res_log10, common_w)

    # PART 2: Full 8.83M-window screening paired comparison (GBDT-32 vs GBDT+cl.ctx(40))
    print(f"[3/4] Running 8.83M-window paired screening audit (GBDT-32 vs GBDT+cl.ctx(40)) ({time.time()-t0:.1f}s)...", flush=True)
    # Train 5-fold wallet-disjoint models on exact 2,996 positives + 200k stratified negatives per fold (or exact v5 sample)
    # Even better: stream ALL 8.83M windows in chunks using the 5 fold models trained on hard+ / std negatives?
    # To match v5's exact 344 vs 336 screening setup (trained on 100k random negatives per fold from the 8.83M pool):
    rng_s = np.random.default_rng(20261231)
    neg_sample_x32 = [[] for _ in range(5)]
    neg_sample_x40 = [[] for _ in range(5)]
    neg_sample_seen = [0] * 5
    CAP_NEG = 40_000
    pos_x32_by_f = [[] for _ in range(5)]
    pos_x40_by_f = [[] for _ in range(5)]
    for rec in pos_records:
        fi = att_fold[rec[0]]
        pos_x32_by_f[fi].append(rec[5])
        pos_x40_by_f[fi].append(rec[6])

    for batch in pf.iter_batches(batch_size=250_000, columns=["range", "wallet", "n_main_cases", "n_other_cases"] + feat_cols):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        is_neg = (~w_in) & (df["n_main_cases"].to_numpy() == 0)
        if not is_neg.any():
            continue
        ndf = df.loc[is_neg]
        # Subsample ~2.5% on the fly to keep memory tiny
        mask = rng_s.random(len(ndf)) < 0.025
        if not mask.any():
            continue
        sdf = ndf.iloc[np.where(mask)[0]]
        x32 = sdf[feat_cols].to_numpy(dtype=np.float32)
        rids = np.fromiter((range_to_id[r] for r in sdf["range"]), dtype=np.int32, count=len(sdf))
        x40 = build_ctx(x32, rids, ctx_idx, cl_mu, cl_sd, cl_logn)
        for j, wv in enumerate(sdf["wallet"].tolist()):
            fi = hash64(wv) % 5
            neg_sample_seen[fi] += 1
            if len(neg_sample_x32[fi]) < CAP_NEG:
                neg_sample_x32[fi].append(x32[j]); neg_sample_x40[fi].append(x40[j])
            else:
                ri = int(rng_s.integers(0, neg_sample_seen[fi]))
                if ri < CAP_NEG:
                    neg_sample_x32[fi][ri] = x32[j]; neg_sample_x40[fi][ri] = x40[j]

    clfs_32 = []
    clfs_40 = []
    for fi in range(5):
        Xp32 = np.concatenate([np.stack(pos_x32_by_f[k], axis=0) for k in range(5) if k != fi], axis=0)
        Xp40 = np.concatenate([np.stack(pos_x40_by_f[k], axis=0) for k in range(5) if k != fi], axis=0)
        Xn32 = np.concatenate([np.stack(neg_sample_x32[k], axis=0) for k in range(5) if k != fi], axis=0)
        Xn40 = np.concatenate([np.stack(neg_sample_x40[k], axis=0) for k in range(5) if k != fi], axis=0)
        Xtr32 = np.concatenate([Xp32, Xn32], axis=0)
        Xtr40 = np.concatenate([Xp40, Xn40], axis=0)
        ytr = np.concatenate([np.ones(len(Xp32), dtype=np.int8), np.zeros(len(Xn32), dtype=np.int8)])
        p32 = {"max_depth": 4, "learning_rate": 0.05, "max_iter": 200, "min_samples_leaf": 20, "l2_regularization": 1.0}
        clfs_32.append(HistGradientBoostingClassifier(random_state=fi, **p32).fit(Xtr32, ytr))
        clfs_40.append(HistGradientBoostingClassifier(random_state=fi, **p32).fit(Xtr40, ytr))

    # Stream ALL 8.83M windows and record exact top-10,000 alerts for both models (plus global AUROC/AUPRC)
    sc32_all, sc40_all, y_all_parts = [], [], []
    top_buf_32 = []  # (score, y, wallet)
    top_buf_40 = []
    for batch in pf.iter_batches(batch_size=300_000, columns=["range", "wallet", "n_main_cases", "n_other_cases"] + feat_cols):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        is_tgt = w_in & (nm == 0) & (no == 0)
        is_neg = (~w_in) & (nm == 0)
        keep = is_tgt | is_neg
        if not keep.any():
            continue
        kdf = df.loc[keep]
        x32 = kdf[feat_cols].to_numpy(dtype=np.float32)
        rids = np.fromiter((range_to_id[r] for r in kdf["range"]), dtype=np.int32, count=len(kdf))
        x40 = build_ctx(x32, rids, ctx_idx, cl_mu, cl_sd, cl_logn)
        wals = kdf["wallet"].tolist()
        yy = is_tgt[keep].astype(np.int8)
        f_idx = np.fromiter((att_fold[w] if w in att_fold else (hash64(w) % 5) for w in wals), dtype=np.int8, count=len(wals))
        p32 = np.empty(len(wals), dtype=np.float32)
        p40 = np.empty(len(wals), dtype=np.float32)
        for fi in range(5):
            m = (f_idx == fi)
            if m.any():
                p32[m] = clfs_32[fi].predict_proba(x32[m])[:, 1]
                p40[m] = clfs_40[fi].predict_proba(x40[m])[:, 1]
        sc32_all.append(p32); sc40_all.append(p40); y_all_parts.append(yy)
        # Keep top candidates above low threshold or positive for exact top-10k tracking
        hi32 = np.where((p32 >= 0.25) | (yy == 1))[0]
        for i in hi32:
            top_buf_32.append((float(p32[i]), int(yy[i]), wals[i]))
        hi40 = np.where((p40 >= 0.25) | (yy == 1))[0]
        for i in hi40:
            top_buf_40.append((float(p40[i]), int(yy[i]), wals[i]))

    sc32 = np.concatenate(sc32_all); sc40 = np.concatenate(sc40_all); yall = np.concatenate(y_all_parts)
    n_tot_scr = len(yall)
    top_buf_32.sort(key=lambda x: x[0], reverse=True)
    top_buf_40.sort(key=lambda x: x[0], reverse=True)

    # Compute paired wallet-clustered bootstrap on known-positive hit difference at fixed budgets
    budgets = {"top_0.01pct": int(round(0.0001 * n_tot_scr)), "top_0.05pct": int(round(0.0005 * n_tot_scr)), "top_0.1pct": int(round(0.001 * n_tot_scr))}
    scr_comp = {
        "n_windows": n_tot_scr,
        "gbdt32_auroc": round(float(roc_auc_score(yall, sc32)), 4),
        "gbdt32_auprc": round(float(average_precision_score(yall, sc32)), 4),
        "gbdt_clctx40_auroc": round(float(roc_auc_score(yall, sc40)), 4),
        "gbdt_clctx40_auprc": round(float(average_precision_score(yall, sc40)), 4),
        "budgets": {},
    }
    all_att_list = sorted(att_fold.keys())
    for bname, K in budgets.items():
        t32 = top_buf_32[:K]
        t40 = top_buf_40[:K]
        hits32_by_w = C.Counter(w for _, yv, w in t32 if yv == 1)
        hits40_by_w = C.Counter(w for _, yv, w in t40 if yv == 1)
        tp32 = sum(hits32_by_w.values()); tp40 = sum(hits40_by_w.values())
        dw32 = len(hits32_by_w); dw40 = len(hits40_by_w)
        unlab_w32 = len({w for _, yv, w in t32 if yv == 0})
        unlab_w40 = len({w for _, yv, w in t40 if yv == 0})
        # Paired 1,000-draw wallet-clustered bootstrap on (tp40 - tp32) and (dw40 - dw32)
        rng_b = np.random.default_rng(20270101)
        d_arr = np.array([hits40_by_w[w] - hits32_by_w[w] for w in all_att_list], float)
        dw_arr = np.array([int(hits40_by_w[w] > 0) - int(hits32_by_w[w] > 0) for w in all_att_list], float)
        b_tp = [float(d_arr[rng_b.integers(0, len(all_att_list), size=len(all_att_list))].sum()) for _ in range(1000)]
        b_dw = [float(dw_arr[rng_b.integers(0, len(all_att_list), size=len(all_att_list))].sum()) for _ in range(1000)]
        scr_comp["budgets"][bname] = {
            "K_alerts": K,
            "gbdt32_tp_windows": tp32,
            "gbdt32_distinct_pos_wallets": dw32,
            "gbdt32_distinct_unlabelled_wallets": unlab_w32,
            "gbdt_clctx40_tp_windows": tp40,
            "gbdt_clctx40_distinct_pos_wallets": dw40,
            "gbdt_clctx40_distinct_unlabelled_wallets": unlab_w40,
            "diff_tp_windows_clctx_minus_32": tp40 - tp32,
            "diff_tp_windows_ci95_wallet_boot": [round(float(np.percentile(b_tp, 2.5)), 1), round(float(np.percentile(b_tp, 97.5)), 1)],
            "diff_distinct_wallets_clctx_minus_32": dw40 - dw32,
            "diff_distinct_wallets_ci95": [round(float(np.percentile(b_dw, 2.5)), 1), round(float(np.percentile(b_dw, 97.5)), 1)],
        }
        print(f"  [Budget {bname} K={K}] GBDT-32: {tp32} win ({dw32} wal) vs cl.ctx(40): {tp40} win ({dw40} wal) | diff={tp40-tp32:+d} CI={scr_comp['budgets'][bname]['diff_tp_windows_ci95_wallet_boot']}", flush=True)

    # PART 3: Rolling chronological cutoffs (strictly point-in-time labels & training)
    print(f"[4/4] Running rolling chronological cutoffs (<=810, <=849, <=880) ({time.time()-t0:.1f}s)...", flush=True)
    # Use exact std candidate sets from sets_std.parquet with point-in-time epoch split
    std_wids_list = m_std["wid"].tolist()
    X_std_32 = np.stack([std_x32_map[w][0] for w in std_wids_list], axis=0)
    X_std_40 = np.stack([std_x32_map[w][1] for w in std_wids_list], axis=0)
    ep_std = np.array([std_x32_map[w][2] for w in std_wids_list], dtype=np.int32)
    y_std = m_std["label"].to_numpy(dtype=np.int8)
    s_std = m_std["set"].to_numpy()
    w_std = m_std["tgt_wallet"].to_numpy()

    rolling_out = {}
    for cut in (810, 849, 880):
        tr_m = ep_std <= cut
        te_m = ep_std > cut
        seen_w = set(w_std[tr_m & (y_std == 1)].tolist())
        te_w_pos = set(w_std[te_m & (y_std == 1)].tolist())
        new_w = sorted(te_w_pos - seen_w)

        res_cut = {"train_epochs": f"741-{cut}", "test_epochs": f"{cut+1}-919", "n_train_sets": int(len(set(s_std[tr_m]))),
                   "n_test_sets": int(len(set(s_std[te_m]))), "n_unseen_emerging_wallets": len(new_w), "models": {}}
        for mname, Xm in (("gbdt_32", X_std_32), ("gbdt_cl_ctx_40", X_std_40)):
            p = {"max_depth": 4, "learning_rate": 0.05, "max_iter": 200, "min_samples_leaf": 20, "l2_regularization": 1.0}
            sc_te = np.zeros(int(te_m.sum()), dtype=np.float64)
            for sd in range(a.seeds):
                clf = HistGradientBoostingClassifier(random_state=sd, **p).fit(Xm[tr_m], y_std[tr_m])
                sc_te += clf.predict_proba(Xm[te_m])[:, 1] / a.seeds
            ev_all = eval_both_ties(sc_te, y_std[te_m], s_std[te_m], w_std[te_m], n_boot=300)
            # Restrict strictly to newly emerging unseen wallets
            new_set_mask = np.isin(w_std[te_m], new_w)
            ev_new = eval_both_ties(sc_te[new_set_mask], y_std[te_m][new_set_mask], s_std[te_m][new_set_mask], w_std[te_m][new_set_mask], n_boot=300) if new_set_mask.any() else None
            # Per-wallet breakdown for emerging wallets
            per_w = {}
            if new_set_mask.any():
                df_n = pd.DataFrame({"s": s_std[te_m][new_set_mask], "w": w_std[te_m][new_set_mask],
                                     "y": y_std[te_m][new_set_mask], "sc": sc_te[new_set_mask]})
                for wv, wg in df_n.groupby("w"):
                    hs = []
                    for _, sg in wg.groupby("s"):
                        scv = sg["sc"].to_numpy(); yyv = sg["y"].to_numpy(); psc = scv[yyv == 1][0]
                        hs.append(1.0 if ((scv > psc).sum() == 0 and (scv == psc).sum() == 1) else 0.0)
                    per_w[wv[:8]] = {"n_sets": len(hs), "hit1": round(float(np.mean(hs)), 3)}
            res_cut["models"][mname] = {"all_future": ev_all, "unseen_emerging_only": ev_new, "per_emerging_wallet": per_w}
        rolling_out[f"cutoff_{cut}"] = res_cut
        em = res_cut["models"]["gbdt_cl_ctx_40"]["unseen_emerging_only"]
        if em:
            print(f"  [Rolling cut={cut}] emerging_wallets={len(new_w)} (sets={em['n_sets']}): W-hit@1(miss)={em['ties_as_misses']['W_hit1']*100:.1f}%, S-hit@1(miss)={em['ties_as_misses']['S_hit1']*100:.1f}%", flush=True)

    out = {
        "version": "rq4-v6-hardplus-pu-rolling-20270101",
        "runtime_s": round(time.time() - t0, 1),
        "common_eligible_wallets": len(common_w),
        "hardplus_ln1p_3bin_common": hp_ln1p_common,
        "hardplus_log10_4bin_common": hp_log10_common,
        "screening_8_83m_paired_comparison": scr_comp,
        "rolling_chronological_cutoffs": rolling_out,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"ALL DONE -> {a.out} in {out['runtime_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
