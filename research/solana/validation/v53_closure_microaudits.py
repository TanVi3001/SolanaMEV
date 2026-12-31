#!/usr/bin/env python3
"""v5.3 Closure Micro-Audits (Priorities 1-3 Final TDSC Polish, 100% CPU / zero torch):
1. BAM DID_M Joiner-Outlier & Swap-Weight Concentration Audit (Priority 1):
   Explains why swap-weighted DID_M (+2.95, p=0.031) diverges from unweighted DID_M (+2.53, p=0.133)
   and FE Poisson (-8.5%, p=0.626) via joiner cell sparsity, top-cell leverage, and trimmed DID_M.
2. RQ4 40-Feature Cluster-Context GBDT (`gbdt_cluster_ctx`) on `std` and `hard` (Priority 2):
   Closes the architectural comparison between Table 10 (`GBDT+context`, seq/pool summaries) and
   Table 11 / PU screening (`GBDT+cl. ctx (40)`, within-cluster z-scores).
3. RQ3 R4 MCP k=2, 4, 8 (shuffled) Attacker Profit Pi(R) & Net User Welfare (Scenarios B & C)
   plus FM-AMM 400-ms Ordinary-Swap Revert-Cost Sensitivity (Priority 3).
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
import pandas as pd
import pyarrow.parquet as pq
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "replay"))
sys.path.insert(0, str(ROOT / "fingerprint"))

import m6_replay_v2 as v2  # noqa: E402
import m6_replay_v3 as v3  # noqa: E402
import m6_replay_v5_welfare_jitter_fees as w5  # noqa: E402
from m5v2_eval_baselines import RT  # noqa: E402

CTX_COLS = [
    "f_log_fee_med", "f_n_swaps", "f_top10_share", "f_n_pools",
    "f_multileg_share", "f_swaps_per_slot", "f_log_sol_amt_med",
]


def build_ctx_chunk(X32_sub: np.ndarray, rids_sub: np.ndarray, ctx_col_idx: list[int],
                    cl_mu: np.ndarray, cl_sd: np.ndarray, cl_logn: np.ndarray) -> np.ndarray:
    vals = X32_sub[:, ctx_col_idx]
    z = np.clip((vals - cl_mu[rids_sub]) / cl_sd[rids_sub], -10.0, 10.0)
    z = np.where(np.isfinite(z), z, 0.0)
    return np.concatenate([X32_sub, z.astype(np.float32), cl_logn[rids_sub][:, None].astype(np.float32)], axis=1)


def eval_set_ranking(scores: np.ndarray, y: np.ndarray, set_ids: np.ndarray, wallets: np.ndarray,
                     n_boot: int = 500) -> dict:
    df = pd.DataFrame({"s": set_ids, "w": wallets, "y": y, "sc": scores})
    w_hits = C.defaultdict(list)
    s_hits = []
    ranks = []
    for _, g in df.groupby("s", sort=False):
        sc = g["sc"].to_numpy()
        yy = g["y"].to_numpy()
        pos_sc = sc[yy == 1][0]
        gt = int((sc > pos_sc).sum())
        eq = int((sc == pos_sc).sum())
        rk = gt + 0.5 * (eq + 1)
        hit1 = 1.0 if (gt == 0 and eq == 1) else (1.0 / eq if gt == 0 else 0.0)
        s_hits.append(hit1)
        ranks.append(rk)
        w_hits[g["w"].iloc[0]].append(hit1)

    w_arr = {w: float(np.mean(v)) for w, v in w_hits.items()}
    w_hit1 = float(np.mean(list(w_arr.values())))
    s_hit1 = float(np.mean(s_hits))
    m_rank = float(np.mean(ranks))
    auprc = float(average_precision_score(y, scores))

    rng = np.random.default_rng(20261231)
    w_vals = np.array(list(w_arr.values()), float)
    boots = [float(w_vals[rng.integers(0, len(w_vals), size=len(w_vals))].mean()) for _ in range(n_boot)]
    return {
        "n_sets": len(s_hits),
        "n_wallets": len(w_arr),
        "W_hit1": round(w_hit1, 4),
        "W_hit1_ci95": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
        "S_hit1": round(s_hit1, 4),
        "mean_rank": round(m_rank, 3),
        "raw_auprc": round(auprc, 4),
    }


def fit_gbdt_inner_cpu(X: np.ndarray, y: np.ndarray, groups: np.ndarray) -> dict:
    """Exact inner 3-fold GroupKFold GBDT hyperparameter selection matching hpc_2_fast_split."""
    grid = [
        {"max_depth": 3, "learning_rate": 0.05, "max_iter": 150, "min_samples_leaf": 20, "l2_regularization": 1.0},
        {"max_depth": 4, "learning_rate": 0.05, "max_iter": 200, "min_samples_leaf": 20, "l2_regularization": 1.0},
        {"max_depth": 4, "learning_rate": 0.03, "max_iter": 300, "min_samples_leaf": 30, "l2_regularization": 1.0},
    ]
    best_ap, best_p = -1.0, grid[1]
    splits = list(GroupKFold(3).split(X, y, groups))
    for p in grid:
        oof = np.zeros(len(y), dtype=np.float64)
        for tr, va in splits:
            clf = HistGradientBoostingClassifier(random_state=0, **p).fit(X[tr], y[tr])
            oof[va] = clf.predict_proba(X[va])[:, 1]
        ap = float(average_precision_score(y, oof))
        if ap > best_ap:
            best_ap, best_p = ap, p
    return best_p


# =============================================================================
# PART 1: BAM DID_M Joiner Outlier & Winsorization Audit
# =============================================================================
def run_bam_didm_diagnostics(panel_csv: Path, bam_gz: Path) -> dict:
    bam_map: dict[tuple[str, int], int] = {}
    with gzip.open(bam_gz, "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ldr = r.get("identity_account_at_snapshot") or r.get("leader") or ""
            st = (r.get("bam_status") or "").strip().lower()
            if st in ("connected", "1", "true", "bam", "yes", "on", "active"):
                bam_map[(ldr, int(r["epoch"]))] = 1
            elif st in ("not_connected", "0", "false", "non_bam", "non-bam", "no", "off", "inactive"):
                bam_map[(ldr, int(r["epoch"]))] = 0

    cells: dict[tuple[str, int], list] = {}
    with panel_csv.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ldr = r["leader"]
            ep = int(r["epoch"])
            d = bam_map.get((ldr, ep))
            if d is None:
                continue
            sw = int(r["swaps"])
            cs = int(r["cases"])
            if sw <= 0:
                continue
            key = (ldr, ep)
            if key not in cells:
                cells[key] = [d, 0, 0]
            cells[key][1] += sw
            cells[key][2] += cs

    ve = {k: (v[0], 1e5 * v[2] / v[1], float(v[1]), v[2]) for k, v in cells.items()}
    by_ep = C.defaultdict(lambda: {"00": [], "01": [], "11": [], "10": []})
    for (l, e), (d1, y1, s1, c1) in ve.items():
        prev = ve.get((l, e - 1))
        if prev is None:
            continue
        d0, y0, s0, c0 = prev
        by_ep[e][f"{d0}{d1}"].append((l, e, y1 - y0, s1, c1, c0))

    join_cells = []
    leave_cells = []
    for e, grp in by_ep.items():
        if grp["01"] and grp["00"]:
            w00 = sum(x[3] for x in grp["00"])
            m00 = sum(x[2] * x[3] for x in grp["00"]) / w00
            for l, ep, dy, s1, c1, c0 in grp["01"]:
                join_cells.append({
                    "leader": l, "epoch": ep, "dy": dy, "excess_dy": dy - m00,
                    "swaps": s1, "cases_t": c1, "cases_t1": c0, "w_contrib": s1 * (dy - m00),
                })
        if grp["10"] and grp["11"]:
            w11 = sum(x[3] for x in grp["11"])
            m11 = sum(x[2] * x[3] for x in grp["11"]) / w11
            for l, ep, dy, s1, c1, c0 in grp["10"]:
                leave_cells.append({
                    "leader": l, "epoch": ep, "dy": dy, "excess_dy": m11 - dy,
                    "swaps": s1, "cases_t": c1, "cases_t1": c0, "w_contrib": s1 * (m11 - dy),
                })

    tot_w = sum(x["swaps"] for x in join_cells) + sum(x["swaps"] for x in leave_cells)
    tot_num = sum(x["w_contrib"] for x in join_cells) + sum(x["w_contrib"] for x in leave_cells)
    did_m_exact = tot_num / tot_w if tot_w > 0 else float("nan")

    join_pos = [x for x in join_cells if x["cases_t"] > 0]
    join_sorted = sorted(join_cells, key=lambda x: x["w_contrib"], reverse=True)

    trimmed = {}
    for k in (1, 3, 5, 10):
        drop_set = {(x["leader"], x["epoch"]) for x in join_sorted[:k]}
        j_keep = [x for x in join_cells if (x["leader"], x["epoch"]) not in drop_set]
        num_k = sum(x["w_contrib"] for x in j_keep) + sum(x["w_contrib"] for x in leave_cells)
        w_k = sum(x["swaps"] for x in j_keep) + sum(x["swaps"] for x in leave_cells)
        trimmed[f"drop_top_{k}_joiners"] = round(num_k / w_k, 3)

    mean_sw_pos = float(np.mean([x["swaps"] for x in join_pos])) if join_pos else 0.0
    mean_sw_zero = float(np.mean([x["swaps"] for x in join_cells if x["cases_t"] == 0]))
    top5_share_of_num = sum(x["w_contrib"] for x in join_sorted[:5]) / max(1e-9, tot_num)

    return {
        "n_join_cells": len(join_cells),
        "n_leave_cells": len(leave_cells),
        "join_cells_with_cases_gt0": len(join_pos),
        "join_cells_zero_cases_pct": round(100.0 * (len(join_cells) - len(join_pos)) / max(1, len(join_cells)), 1),
        "join_mean_swaps_if_cases_gt0": round(mean_sw_pos, 1),
        "join_mean_swaps_if_cases_eq0": round(mean_sw_zero, 1),
        "did_m_recomputed": round(did_m_exact, 3),
        "top5_joiners_share_of_didm_numerator": round(top5_share_of_num, 3),
        "top3_joiners_cases_and_swaps": [
            {"epoch": x["epoch"], "cases_t": x["cases_t"], "cases_t1": x["cases_t1"], "swaps": int(x["swaps"]), "dy": round(x["dy"], 2)}
            for x in join_sorted[:3]
        ],
        "trimmed_did_m_swap_weighted": trimmed,
    }


# =============================================================================
# PART 2: RQ4 40-Feature `gbdt_cluster_ctx` on Table 10 `std` and `hard`
# =============================================================================
def run_rq4_clctx_std_hard(build_dir: Path, seq_dir: Path, seeds: int = 3) -> dict:
    t0 = time.time()
    wp = build_dir / "windows.parquet"
    pf = pq.ParquetFile(wp)
    keys = sorted(c[2:] for c in pf.schema_arrow.names if c.startswith("f_"))
    feat_cols = ["f_" + k for k in keys if k not in RT]
    ctx_col_idx = [feat_cols.index(c) for c in CTX_COLS]

    m_std = pd.read_parquet(seq_dir / "sets_std.parquet")
    set_first = m_std.groupby("set", sort=False).first().reset_index()
    att_fold = {}
    for fi, (_, va) in enumerate(GroupKFold(5).split(np.zeros(len(set_first)), groups=set_first["tgt_wallet"].to_numpy())):
        for w in set_first.iloc[va]["tgt_wallet"].unique():
            att_fold[w] = fi

    att_wallets: set[str] = set()
    for batch in pf.iter_batches(batch_size=300_000, columns=["wallet", "label"]):
        df = batch.to_pandas()
        att_wallets.update(df.loc[df["label"] == "pos", "wallet"].tolist())

    range_to_id: dict[str, int] = {}
    cl_cnt = C.defaultdict(int)
    cl_sum = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))
    cl_sq = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))
    cl_nv = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))

    for batch in pf.iter_batches(batch_size=300_000, columns=["range", "wallet", "n_main_cases", "n_other_cases"] + CTX_COLS):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        keep = (w_in & (nm == 0) & (no == 0)) | ((~w_in) & (nm == 0))
        k_df = df.loc[keep]
        for rv, grp in k_df.groupby("range", sort=False):
            if rv not in range_to_id:
                range_to_id[rv] = len(range_to_id)
            rid = range_to_id[rv]
            arr = grp[CTX_COLS].to_numpy(dtype=np.float64)
            valid = np.isfinite(arr)
            cl_cnt[rid] += len(grp)
            cl_nv[rid] += valid.sum(axis=0)
            az = np.where(valid, arr, 0.0)
            cl_sum[rid] += az.sum(axis=0)
            cl_sq[rid] += (az ** 2).sum(axis=0)

    nr = len(range_to_id)
    cl_mu = np.zeros((nr, len(CTX_COLS)), dtype=np.float32)
    cl_sd = np.ones((nr, len(CTX_COLS)), dtype=np.float32)
    cl_logn = np.zeros(nr, dtype=np.float32)
    for rid in range(nr):
        nv = np.maximum(cl_nv[rid], 1.0)
        mu = cl_sum[rid] / nv
        sd = np.sqrt(np.maximum(0.0, cl_sq[rid] / nv - mu ** 2))
        sd = np.where(sd < 1e-6, 1.0, sd)
        cl_mu[rid] = mu.astype(np.float32)
        cl_sd[rid] = sd.astype(np.float32)
        cl_logn[rid] = np.log1p(cl_cnt[rid])

    std_wids = set(m_std["wid"].tolist())
    wid_to_x40: dict[str, np.ndarray] = {}
    pos_rows = []
    neg_by_key: dict[tuple[int, int, int], list[np.ndarray]] = C.defaultdict(list)

    pos_keys_needed: set[tuple[int, int, int]] = set()
    for batch in pf.iter_batches(batch_size=300_000, columns=["range", "wallet", "act_bin", "n_main_cases", "n_other_cases", "f_log_fee_med"]):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        is_tgt = w_in & (df["n_main_cases"].to_numpy() == 0) & (df["n_other_cases"].to_numpy() == 0)
        if is_tgt.any():
            sub = df.loc[is_tgt]
            for rv, ab, lfm in zip(sub["range"], sub["act_bin"], sub["f_log_fee_med"]):
                fb = int(math.floor((0.0 if not math.isfinite(lfm) else float(lfm)) * 2.0))
                pos_keys_needed.add((range_to_id[rv], int(ab), fb))

    neg_seen: dict[tuple[int, int, int], int] = C.defaultdict(int)
    rng_res = np.random.default_rng(20261231)
    for batch in pf.iter_batches(batch_size=100_000, columns=["wid", "range", "wallet", "act_bin", "n_main_cases", "n_other_cases"] + feat_cols):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        is_tgt = w_in & (nm == 0) & (no == 0)
        is_neg = (~w_in) & (nm == 0)
        in_std = df["wid"].isin(std_wids).to_numpy()

        rids = np.fromiter((range_to_id.get(r, -1) for r in df["range"]), dtype=np.int32, count=len(df))
        lfm = np.nan_to_num(df["f_log_fee_med"].to_numpy(dtype=np.float64), nan=0.0)
        fbs = np.floor(lfm * 2.0).astype(np.int32)
        abs_ = df["act_bin"].to_numpy(dtype=np.int32)

        sub_idx = np.where(in_std | is_tgt | is_neg)[0]
        keep_local = [
            idx for idx in sub_idx
            if in_std[idx] or is_tgt[idx] or (is_neg[idx] and (int(rids[idx]), int(abs_[idx]), int(fbs[idx])) in pos_keys_needed)
        ]
        if not keep_local:
            continue

        kdf = df.iloc[keep_local]
        x32 = kdf[feat_cols].to_numpy(dtype=np.float32)
        krids = rids[keep_local]
        x40 = build_ctx_chunk(x32, krids, ctx_col_idx, cl_mu, cl_sd, cl_logn)
        wids_k = kdf["wid"].tolist()
        wals_k = kdf["wallet"].tolist()
        kabs = abs_[keep_local]
        kfbs = fbs[keep_local]
        ktgt = is_tgt[keep_local]
        kneg = is_neg[keep_local]
        kstd = in_std[keep_local]

        for j in range(len(keep_local)):
            if kstd[j]:
                wid_to_x40[wids_k[j]] = x40[j]
            if ktgt[j] and wals_k[j] in att_fold:
                pos_rows.append((wals_k[j], int(krids[j]), int(kabs[j]), int(kfbs[j]), x40[j]))
            elif kneg[j]:
                hk = (int(krids[j]), int(kabs[j]), int(kfbs[j]))
                neg_seen[hk] += 1
                lst = neg_by_key[hk]
                if len(lst) < 60:
                    lst.append(x40[j])
                else:
                    r_idx = int(rng_res.integers(0, neg_seen[hk]))
                    if r_idx < 60:
                        lst[r_idx] = x40[j]

    X_std = np.stack([wid_to_x40[w] for w in m_std["wid"].tolist()], axis=0)
    y_std = m_std["label"].to_numpy(dtype=np.int8)
    s_std = m_std["set"].to_numpy()
    w_std = m_std["tgt_wallet"].to_numpy()
    f_std = np.array([att_fold[w] for w in w_std], dtype=np.int8)

    oof_std = np.zeros(len(y_std), dtype=np.float64)
    for fi in range(5):
        tr, va = (f_std != fi), (f_std == fi)
        best_p = fit_gbdt_inner_cpu(X_std[tr], y_std[tr], w_std[tr])
        for s in range(seeds):
            clf = HistGradientBoostingClassifier(random_state=s, **best_p).fit(X_std[tr], y_std[tr])
            oof_std[va] += clf.predict_proba(X_std[va])[:, 1] / seeds
    res_std = eval_set_ranking(oof_std, y_std, s_std, w_std)

    rng = np.random.default_rng(20261231)
    h_X, h_y, h_s, h_w = [], [], [], []
    sid = 0
    for wv, rid, ab, fb, x_pos in pos_rows:
        cands = neg_by_key.get((rid, ab, fb))
        if not cands:
            continue
        kk = min(20, len(cands))
        pick = rng.choice(len(cands), size=kk, replace=False)
        h_X.append(x_pos); h_y.append(1); h_s.append(sid); h_w.append(wv)
        for pi in pick:
            h_X.append(cands[int(pi)]); h_y.append(0); h_s.append(sid); h_w.append(wv)
        sid += 1

    X_hard = np.stack(h_X, axis=0)
    y_hard = np.array(h_y, dtype=np.int8)
    s_hard = np.array(h_s, dtype=np.int32)
    w_hard = np.array(h_w)
    f_hard = np.array([att_fold[w] for w in h_w], dtype=np.int8)

    oof_hard = np.zeros(len(y_hard), dtype=np.float64)
    for fi in range(5):
        tr, va = (f_hard != fi), (f_hard == fi)
        best_p = fit_gbdt_inner_cpu(X_hard[tr], y_hard[tr], w_hard[tr])
        for s in range(seeds):
            clf = HistGradientBoostingClassifier(random_state=s, **best_p).fit(X_hard[tr], y_hard[tr])
            oof_hard[va] += clf.predict_proba(X_hard[va])[:, 1] / seeds
    res_hard = eval_set_ranking(oof_hard, y_hard, s_hard, w_hard)

    print(f"  [RQ4 cl_ctx 40] std: W={res_std['W_hit1']*100:.1f}%, S={res_std['S_hit1']*100:.1f}%, rk={res_std['mean_rank']:.2f}, AP={res_std['raw_auprc']:.3f}", flush=True)
    print(f"  [RQ4 cl_ctx 40] hard: W={res_hard['W_hit1']*100:.1f}%, S={res_hard['S_hit1']*100:.1f}%, rk={res_hard['mean_rank']:.2f}, AP={res_hard['raw_auprc']:.3f} ({time.time()-t0:.1f}s)", flush=True)
    return {"std": res_std, "hard": res_hard, "runtime_s": round(time.time() - t0, 1)}


# =============================================================================
# PART 3: RQ3 R4 MCP k=2, 4, 8 (shuf.) Profit/Welfare & FM-AMM Revert Sensitivity
# =============================================================================
def _rq3_worker(task: tuple) -> dict:
    idx, r, lim, sel_seeds, eval_seeds = task
    st = r["state"]
    sw = st["swaps"]
    legs = st["_legs"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    cf_out, _ = v2.run_groups(st, v2.seq(rest), legs, None, lim)

    best_r0_p = -1e30
    best_r0_out = cf_out
    for al in w5.ALPHAS:
        w_out, prof = v2.run_groups(st, v2.seq(sw), legs, al, lim)
        p_net = prof - (2.0 * w5.BASE_FEE if al > 0 else 0.0)
        if p_net > best_r0_p:
            best_r0_p, best_r0_out = p_net, w_out

    r0_loss = 0.0
    r0_ord_fail = r0_ord_tot = 0.0
    for s in rest:
        sig = s["sig"]
        q1 = best_r0_out.get(sig)
        if sig in legs["victims"]:
            q0 = cf_out.get(sig)
            if q1 is not None and q0 is not None and q0 > 0:
                r0_loss += s["din"] * (1.0 - q1 / q0)
        else:
            r0_ord_tot += 1.0
            if q1 is None:
                r0_ord_fail += 1.0

    out = {"attacker": r["attacker"], "r0_loss": r0_loss, "r0_ord_fail": r0_ord_fail, "r0_ord_tot": r0_ord_tot}
    for k in (2, 4, 8):
        order_fn = lambda ct, g, kk=k: v3.make_r4_order(rest, kk, ct[1], ct[0], g, True)
        fee_fn = lambda ct, kk=k: 2 * ct[0] + 2 * (kk - 1) * ct[1]
        out[f"R4_k{k}_shuf_spam"] = w5.eval_causal_full(
            st, lim, best_r0_out, order_fn, w5.R4_SPAM_GRID,
            sel_seeds, eval_seeds, cf_out,
            fee_per_copy=w5.BASE_FEE, fee_copies_fn=fee_fn,
        )
    return out


def run_rq3_r4_shuf_and_revert(analysis_dir: Path, rq3_v5_json: Path, workers: int = 4) -> dict:
    t0 = time.time()
    r3_v5 = json.loads(rq3_v5_json.read_text(encoding="utf-8"))
    cases = [json.loads(ln) for ln in (analysis_dir / "rebuilt.jsonl").open("r", encoding="utf-8") if ln.strip()]
    sol_cases = [r for r in cases if r.get("status") == "ok" and r.get("asset") == w5.WSOL and r.get("state")]
    sol_cases.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    T = json.loads((analysis_dir / "timing_leaders.json").read_text(encoding="utf-8"))
    LIM = json.loads((analysis_dir / "limits.json").read_text(encoding="utf-8"))
    for r in sol_cases:
        v2.prepare(r, T)
    pool_rho = {
        k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k]
        for k in ("victim", "other")
    }

    res_all = {}
    for sc in ("B", "C"):
        rng_lim = random.Random(20261215)
        rng_draw = random.Random(20261228)
        tasks = []
        for idx, r in enumerate(sol_cases):
            st = r["state"]
            lim, *_ = v3.build_limits(r, LIM, pool_rho, rng_lim, sc, exclude_router=False)
            if sc == "C" and not all(v in lim for v in st["_legs"]["victims"]):
                continue
            sel_seeds = [rng_draw.randrange(1 << 30) for _ in range(w5.SEL_DRAWS)]
            eval_seeds = [rng_draw.randrange(1 << 30) for _ in range(w5.EVAL_DRAWS)]
            tasks.append((idx, r, lim, sel_seeds, eval_seeds))

        with cf.ProcessPoolExecutor(max_workers=workers) as ex:
            rows = list(ex.map(_rq3_worker, tasks, chunksize=8))

        tot_r0_loss = sum(x["r0_loss"] for x in rows) / 1e9
        tot_ord = sum(x["r0_ord_tot"] for x in rows)
        tot_r0_fail = sum(x["r0_ord_fail"] for x in rows)

        r4_out = {}
        by_att = C.defaultdict(list)
        for x in rows:
            by_att[x["attacker"]].append(x)
        atts = sorted(by_att.keys())
        rng_b = random.Random(20261231)

        for k in (2, 4, 8):
            rk = f"R4_k{k}_shuf_spam"
            loss_sol = sum(x[rk]["loss"] for x in rows) / 1e9
            saved_sol = tot_r0_loss - loss_sol
            prof_sol = sum(x[rk]["profit"] for x in rows) / 1e9
            slip_sol = sum(x[rk]["ord_slip_sol"] for x in rows)
            net_sol = saved_sol - slip_sol
            fail_pct = 100.0 * sum(x[rk]["ord_fail"] for x in rows) / max(1.0, sum(x[rk]["ord_tot"] for x in rows))

            boots = []
            for _ in range(1000):
                samp = [x for a in rng_b.choices(atts, k=len(atts)) for x in by_att[a]]
                s_saved = sum(x["r0_loss"] - x[rk]["loss"] for x in samp) / 1e9
                s_slip = sum(x[rk]["ord_slip_sol"] for x in samp)
                boots.append(s_saved - s_slip)
            boots.sort()
            r4_out[rk] = {
                "n_cases": len(rows),
                "victim_red_pct": round(100.0 * saved_sol / max(1e-9, tot_r0_loss), 2),
                "attacker_profit_sol": round(prof_sol, 2),
                "ord_fail_pct": round(fail_pct, 2),
                "ord_slippage_cost_sol": round(slip_sol, 2),
                "net_user_welfare_gain_sol": round(net_sol, 2),
                "net_welfare_ci95_sol": [round(boots[25], 1), round(boots[975], 1)],
            }

        fm400 = r3_v5["scenarios"][sc]["core_welfare_and_profit"]["R2_FMAMM_400ms"]
        r0_fail_rate = tot_r0_fail / max(1.0, tot_ord)
        fm_fail_rate = fm400["ord_fail_pct"] / 100.0
        extra_reverts = max(0.0, (fm_fail_rate - r0_fail_rate) * tot_ord)
        base_net = fm400["net_user_welfare_gain_sol"]
        revert_tiers = {}
        for label, cost_sol in (
            ("base_fee_5k_lamports", 5e-6),
            ("typical_prio_100k_lamports", 1e-4),
            ("congestion_10x_1M_lamports", 1e-3),
            ("severe_retry_10M_lamports_0.01SOL", 1e-2),
        ):
            ded = extra_reverts * cost_sol
            revert_tiers[label] = {
                "cost_per_revert_sol": cost_sol,
                "total_revert_cost_sol": round(ded, 3),
                "adjusted_net_welfare_sol": round(base_net - ded, 2),
            }

        res_all[sc] = {
            "n_cases": len(rows),
            "r0_loss_sol": round(tot_r0_loss, 2),
            "total_ordinary_swaps": int(round(tot_ord)),
            "r0_ordinary_reverts": int(round(tot_r0_fail)),
            "fmamm_400ms_incremental_reverts": int(round(extra_reverts)),
            "r4_shuffled_spam": r4_out,
            "fmamm_400ms_revert_cost_sensitivity": revert_tiers,
        }
        print(f"  [RQ3 Sc.{sc}] ord_swaps={int(tot_ord)}, FM-AMM extra_reverts={int(round(extra_reverts))}, adj@0.01SOL={revert_tiers['severe_retry_10M_lamports_0.01SOL']['adjusted_net_welfare_sol']:+.2f} SOL", flush=True)
        for k in (2, 4, 8):
            d = r4_out[f"R4_k{k}_shuf_spam"]
            print(f"    R4_k{k}_shuf_spam: Pi={d['attacker_profit_sol']:.2f} SOL, NetW={d['net_user_welfare_gain_sol']:+.2f} {d['net_welfare_ci95_sol']} SOL", flush=True)

    return {"scenarios": res_all, "runtime_s": round(time.time() - t0, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel-csv", type=Path, required=True)
    ap.add_argument("--bam-gz", type=Path, required=True)
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--seq-dir", type=Path, required=True)
    ap.add_argument("--analysis-dir", type=Path, required=True)
    ap.add_argument("--rq3-v5-json", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    print("[1/3] Running BAM DID_M joiner-outlier diagnostics...", flush=True)
    p1 = run_bam_didm_diagnostics(a.panel_csv, a.bam_gz)
    print(json.dumps(p1, indent=2), flush=True)

    print("\n[2/3] Running RQ4 40-feature GBDT+cl.ctx on std & hard...", flush=True)
    p2 = run_rq4_clctx_std_hard(a.build_dir, a.seq_dir, seeds=3)

    print("\n[3/3] Running RQ3 R4 k=2,4,8 (shuf.) welfare & FM-AMM revert-cost sensitivity...", flush=True)
    p3 = run_rq3_r4_shuf_and_revert(a.analysis_dir, a.rq3_v5_json, workers=a.workers)

    payload = {
        "version": "v53-closure-microaudits-20261231",
        "runtime_s": round(time.time() - t0, 1),
        "bam_didm_joiner_diagnostics": p1,
        "rq4_clctx40_std_hard": p2,
        "rq3_r4_shuf_and_revert_sensitivity": p3,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"\n[ALL DONE] Wrote {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
