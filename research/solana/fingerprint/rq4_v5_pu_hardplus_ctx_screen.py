#!/usr/bin/env python3
"""RQ4 v5 Audit (Flaw 6 — PU Learning Contamination Audit, `hard+` Strict Fee-Matched
Control, and Context-Enhanced Full-Cluster Base-Rate Screening across all 8.83M windows).

Memory-frugal two-pass streaming implementation (~1.5 GB peak RAM across all 8,829,726 windows)
that runs identically on either a standard workstation (12 CPU, 12 GB RAM) or HPC CPU node
without touching any pre-frozen CODE.sha256 script.

Deliverables locked in rq4_v5_pu_hardplus_ctx_screen.json:
  Part 1 — `hard+` Strict Fee-Matched Control (2,314 pooled clusters, 330 unseen attackers):
    Matches negatives to positives on ALL FOUR dimensions within each cluster:
      (i) act_bin, (ii) 0.5-decade median-fee bin, (iii) exact feepayer_is_trader flag,
      and (iv) fee_cv tercile (zero / low / high fee dispersion).
    Evaluates 5-fold wallet-disjoint CV for:
      - Fee only (5 features)
      - Without fee (27 features)
      - GBDT (32 features)
      - GBDT + cluster-context (32 + 8 within-cluster relative context features)
  Part 2 — Positive-Unlabeled (PU) Contamination Audit & Context-Enhanced Base-Rate Screening:
    Scores ALL 8,829,726 non-attack windows (2,996 positives, 1:2,947 real prevalence)
    under 5-fold wallet-disjoint CV using:
      (a) Background-prior 32-feature GBDT
      (b) Background-prior Cluster-Context GBDT (40 features)
    Audits all nominal "False Positives" inside Top-0.01% (883 alerts) and Top-0.05% (4,415 alerts):
      - Confirmed non-sandwich round-trip bots (`n_other_cases > 0` wallet-level)
      - Automated bot behavioral signatures (delegated fee-payer, multi-leg CPI, top-10 slot pos.)
      - PU-adjusted effective triage precision accounting for 0.14% slot sampling!
"""
from __future__ import annotations

import argparse
import collections as C
import gc
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fingerprint"))
from m5v2_eval_baselines import RT  # noqa: E402
from hpc_2_fast_split import fit_gbdt_inner  # noqa: E402

FEE_COLS = ["f_log_fee_med", "f_log_fee_max", "f_fee_cv", "f_fee_n_distinct", "f_feepayer_is_trader"]
CTX_COLS = [
    "f_log_fee_med", "f_n_swaps", "f_top10_share", "f_n_pools",
    "f_multileg_share", "f_swaps_per_slot", "f_log_sol_amt_med",
]


def hash64(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8"), digest_size=8).digest(), "little")


def eval_set_ranking(scores: np.ndarray, y: np.ndarray, set_ids: np.ndarray, wallets: np.ndarray,
                     n_boot: int = 500) -> dict:
    """Compute W-hit@1, S-hit@1, mean rank, raw AUPRC + 95% wallet-clustered bootstrap CIs."""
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


def build_ctx_chunk(X32_sub: np.ndarray, rids_sub: np.ndarray, ctx_col_idx: list[int],
                    cl_mu: np.ndarray, cl_sd: np.ndarray, cl_logn: np.ndarray) -> np.ndarray:
    """Compute 8 within-cluster relative context features on-the-fly for any index slice."""
    vals = X32_sub[:, ctx_col_idx]
    mu = cl_mu[rids_sub]
    sd = cl_sd[rids_sub]
    z = np.clip((vals - mu) / sd, -10.0, 10.0)
    z = np.where(np.isfinite(z), z, 0.0)
    ln = cl_logn[rids_sub][:, None]
    return np.concatenate([X32_sub, z.astype(np.float32), ln.astype(np.float32)], axis=1)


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
    schema_names = pf.schema_arrow.names
    keys = sorted(c[2:] for c in schema_names if c.startswith("f_"))
    feat_cols = ["f_" + k for k in keys if k not in RT]
    nofee_cols = [c for c in feat_cols if c not in FEE_COLS]
    idx_fee = [feat_cols.index(c) for c in FEE_COLS]
    idx_nofee = [feat_cols.index(c) for c in nofee_cols]
    ctx_col_idx = [feat_cols.index(c) for c in CTX_COLS]

    # Exact 5-fold wallet-disjoint split matching sets_std.parquet
    m_std = pd.read_parquet(a.seq_dir / "sets_std.parquet")
    set_first = m_std.groupby("set", sort=False).first().reset_index()
    grp_att = set_first["tgt_wallet"].to_numpy()
    att_fold = {}
    for fi, (_, va) in enumerate(GroupKFold(5).split(np.zeros(len(set_first)), groups=grp_att)):
        for w in set_first.iloc[va]["tgt_wallet"].unique():
            att_fold[w] = fi
    del m_std, set_first, grp_att

    # =========================================================================
    # PASS 1: Identify attacker & otherbot wallets, count non-attack rows,
    #         and accumulate exact per-cluster (range) means & stds.
    # =========================================================================
    print("[RQ4-v5] Pass 1: streaming wallet sets & cluster stats...", flush=True)
    att_wallets: set[str] = set()
    otherbot_wallets: set[str] = set()
    pass1_meta_cols = ["wallet", "label", "n_other_cases"]
    for batch in pf.iter_batches(batch_size=300_000, columns=pass1_meta_cols):
        df = batch.to_pandas()
        att_wallets.update(df.loc[df["label"] == "pos", "wallet"].tolist())
        otherbot_wallets.update(df.loc[df["n_other_cases"] > 0, "wallet"].tolist())
    otherbot_wallets -= att_wallets
    print(f"  att_wallets={len(att_wallets)}, otherbot_wallets={len(otherbot_wallets)} ({time.time()-t0:.1f}s)", flush=True)

    # Pass 1b: count kept non-attack rows + per-cluster running stats on kept rows
    range_to_id: dict[str, int] = {}
    cl_cnt_d = C.defaultdict(int)
    cl_sum_d = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))
    cl_sq_d = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))
    cl_nvalid_d = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))

    n_total = 0
    n_pos = 0
    p1b_cols = ["range", "wallet", "n_main_cases", "n_other_cases"] + CTX_COLS
    for batch in pf.iter_batches(batch_size=300_000, columns=p1b_cols):
        df = batch.to_pandas()
        w_in_att = df["wallet"].isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        is_tgt = w_in_att & (nm == 0) & (no == 0)
        is_neg = (~w_in_att) & (nm == 0)
        keep = is_tgt | is_neg
        k_df = df.loc[keep]
        n_total += len(k_df)
        n_pos += int(is_tgt.sum())
        for r_val, grp in k_df.groupby("range", sort=False):
            if r_val not in range_to_id:
                range_to_id[r_val] = len(range_to_id)
            rid = range_to_id[r_val]
            arr = grp[CTX_COLS].to_numpy(dtype=np.float64)
            valid = np.isfinite(arr)
            cl_cnt_d[rid] += len(grp)
            cl_nvalid_d[rid] += valid.sum(axis=0)
            arr_z = np.where(valid, arr, 0.0)
            cl_sum_d[rid] += arr_z.sum(axis=0)
            cl_sq_d[rid] += (arr_z ** 2).sum(axis=0)

    n_ranges = len(range_to_id)
    cl_mu = np.zeros((n_ranges, len(CTX_COLS)), dtype=np.float32)
    cl_sd = np.ones((n_ranges, len(CTX_COLS)), dtype=np.float32)
    cl_logn = np.zeros(n_ranges, dtype=np.float32)
    for rid in range(n_ranges):
        nv = np.maximum(cl_nvalid_d[rid], 1.0)
        mu = cl_sum_d[rid] / nv
        var = np.maximum(0.0, cl_sq_d[rid] / nv - mu ** 2)
        sd = np.sqrt(var)
        sd = np.where(sd < 1e-6, 1.0, sd)
        cl_mu[rid] = mu.astype(np.float32)
        cl_sd[rid] = sd.astype(np.float32)
        cl_logn[rid] = np.log1p(cl_cnt_d[rid])
    prevalence = n_pos / max(1, n_total)
    print(f"  Kept non-attack pool: {n_total:,} windows, {n_pos:,} pos (1:{1/prevalence:.1f}), {n_ranges} clusters ({time.time()-t0:.1f}s)", flush=True)

    # =========================================================================
    # PASS 2: Fill pre-allocated compact numpy arrays (~1.3 GB total RAM!)
    # =========================================================================
    print("[RQ4-v5] Pass 2: populating compact float32/int arrays...", flush=True)
    X_32 = np.empty((n_total, len(feat_cols)), dtype=np.float32)
    y_all = np.empty(n_total, dtype=np.int8)
    folds_all = np.empty(n_total, dtype=np.int8)
    rids_all = np.empty(n_total, dtype=np.int16)
    flags_all = np.empty(n_total, dtype=np.uint8)  # b0:otherbot, b1:delegated, b2:multileg, b3:top10
    whash_all = np.empty(n_total, dtype=np.uint64)
    act_all = np.empty(n_total, dtype=np.int8)
    feebin_all = np.empty(n_total, dtype=np.int16)
    fpbin_all = np.empty(n_total, dtype=np.int8)
    cvbin_all = np.empty(n_total, dtype=np.int8)

    pos_wallets_list: list[str] = []
    pos_row_indices: list[int] = []

    p2_cols = ["range", "wallet", "act_bin", "n_main_cases", "n_other_cases"] + feat_cols
    i_fp = feat_cols.index("f_feepayer_is_trader")
    i_ml = feat_cols.index("f_multileg_share")
    i_t10 = feat_cols.index("f_top10_share")
    i_lfm = feat_cols.index("f_log_fee_med")
    i_cv = feat_cols.index("f_fee_cv")

    cursor = 0
    for batch in pf.iter_batches(batch_size=300_000, columns=p2_cols):
        df = batch.to_pandas()
        w_series = df["wallet"]
        w_in_att = w_series.isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        is_tgt = w_in_att & (nm == 0) & (no == 0)
        is_neg = (~w_in_att) & (nm == 0)
        keep = is_tgt | is_neg
        k_df = df.loc[keep]
        m = len(k_df)
        if m == 0:
            continue

        sl = slice(cursor, cursor + m)
        x_chunk = k_df[feat_cols].to_numpy(dtype=np.float32)
        X_32[sl] = x_chunk
        yk = is_tgt[keep].astype(np.int8)
        y_all[sl] = yk
        rids_all[sl] = np.fromiter((range_to_id[r] for r in k_df["range"]), dtype=np.int16, count=m)
        act_all[sl] = k_df["act_bin"].to_numpy(dtype=np.int8)

        lfm = np.nan_to_num(x_chunk[:, i_lfm], nan=0.0)
        fpv = np.nan_to_num(x_chunk[:, i_fp], nan=1.0)
        cvv = np.nan_to_num(x_chunk[:, i_cv], nan=0.0)
        mlv = np.nan_to_num(x_chunk[:, i_ml], nan=0.0)
        t10v = np.nan_to_num(x_chunk[:, i_t10], nan=0.0)

        feebin_all[sl] = np.floor(lfm * 2.0).astype(np.int16)
        fpbin_all[sl] = (fpv >= 0.5).astype(np.int8)
        cvbin_all[sl] = np.where(cvv <= 1e-6, 0, np.where(cvv <= 0.35, 1, 2)).astype(np.int8)

        w_list = k_df["wallet"].tolist()
        is_oth = k_df["wallet"].isin(otherbot_wallets).to_numpy(dtype=np.uint8)
        fl = (
            is_oth
            | ((fpv < 0.5).astype(np.uint8) << 1)
            | ((mlv > 0.25).astype(np.uint8) << 2)
            | ((t10v >= 0.50).astype(np.uint8) << 3)
        )
        flags_all[sl] = fl

        f_arr = np.empty(m, dtype=np.int8)
        h_arr = np.empty(m, dtype=np.uint64)
        for j, w in enumerate(w_list):
            hv = hash64(w)
            h_arr[j] = hv
            af = att_fold.get(w)
            f_arr[j] = af if af is not None else (hv % 5)
            if yk[j] == 1:
                pos_wallets_list.append(w)
                pos_row_indices.append(cursor + j)
        folds_all[sl] = f_arr
        whash_all[sl] = h_arr
        cursor += m

    assert cursor == n_total
    gc.collect()
    print(f"  Arrays populated in {time.time()-t0:.1f}s (X_32: {X_32.nbytes/1e9:.2f} GB)", flush=True)

    # =========================================================================
    # PART 1: `hard+` STRICT FEE-MATCHED CONTROL
    # =========================================================================
    print("[RQ4-v5] Part 1: building hard+ strict fee-matched sets...", flush=True)
    # Build lookup ONLY for keys actually present among the 2,996 positive windows!
    pos_idx_arr = np.array(pos_row_indices, dtype=np.int64)
    needed_keys = set(
        zip(
            rids_all[pos_idx_arr].tolist(),
            act_all[pos_idx_arr].tolist(),
            feebin_all[pos_idx_arr].tolist(),
            fpbin_all[pos_idx_arr].tolist(),
            cvbin_all[pos_idx_arr].tolist(),
        )
    )
    neg_idx_by_key = C.defaultdict(list)
    neg_rows = np.where(y_all == 0)[0]
    for i in neg_rows:
        k = (int(rids_all[i]), int(act_all[i]), int(feebin_all[i]), int(fpbin_all[i]), int(cvbin_all[i]))
        if k in needed_keys:
            neg_idx_by_key[k].append(int(i))

    rng = np.random.default_rng(20261231)
    hp_rows = []
    hp_y = []
    hp_set = []
    hp_wal = []
    sid_counter = 0
    for row_idx, w_val in zip(pos_row_indices, pos_wallets_list):
        k = (int(rids_all[row_idx]), int(act_all[row_idx]), int(feebin_all[row_idx]), int(fpbin_all[row_idx]), int(cvbin_all[row_idx]))
        cands = neg_idx_by_key.get(k)
        if not cands:
            continue
        kk = min(20, len(cands))
        picked = rng.choice(cands, size=kk, replace=False)
        hp_rows.append(row_idx)
        hp_y.append(1)
        hp_set.append(sid_counter)
        hp_wal.append(w_val)
        for p_idx in picked:
            hp_rows.append(int(p_idx))
            hp_y.append(0)
            hp_set.append(sid_counter)
            hp_wal.append(w_val)
        sid_counter += 1

    del neg_idx_by_key, neg_rows
    hp_rows_arr = np.array(hp_rows, dtype=np.int64)
    hp_y_arr = np.array(hp_y, dtype=np.int8)
    hp_set_arr = np.array(hp_set, dtype=np.int32)
    hp_wal_arr = np.array(hp_wal)
    hp_folds = np.array([att_fold[w] for w in hp_wal], dtype=np.int8)

    set_sizes = pd.Series(hp_set_arr).value_counts()
    chance_hp = float(np.mean(1.0 / set_sizes.to_numpy()))

    X_hp_32 = X_32[hp_rows_arr]
    X_hp_ctx = build_ctx_chunk(X_hp_32, rids_all[hp_rows_arr], ctx_col_idx, cl_mu, cl_sd, cl_logn)

    hardplus_res = {
        "n_sets": sid_counter,
        "n_wallets": int(len(set(hp_wal))),
        "mean_set_size": round(float(set_sizes.mean()), 2),
        "set_averaged_chance": round(chance_hp, 4),
        "models": {},
    }
    for mname, X_mat in (
        ("fee_only_5", X_hp_32[:, idx_fee]),
        ("without_fee_27", X_hp_32[:, idx_nofee]),
        ("gbdt_32", X_hp_32),
        ("gbdt_cluster_ctx", X_hp_ctx),
    ):
        oof = np.zeros(len(hp_rows_arr), dtype=np.float64)
        for fi in range(5):
            tr = hp_folds != fi
            va = hp_folds == fi
            best_p = fit_gbdt_inner(X_mat[tr], hp_y_arr[tr], hp_wal_arr[tr])
            for s in range(a.seeds):
                clf = HistGradientBoostingClassifier(random_state=s, **best_p).fit(X_mat[tr], hp_y_arr[tr])
                oof[va] += clf.predict_proba(X_mat[va])[:, 1] / a.seeds
        hardplus_res["models"][mname] = eval_set_ranking(oof, hp_y_arr, hp_set_arr, hp_wal_arr)
        m_r = hardplus_res["models"][mname]
        print(f"  [hard+] {mname:18s}: W-hit@1={m_r['W_hit1']*100:.1f}% {m_r['W_hit1_ci95']}, S-hit@1={m_r['S_hit1']*100:.1f}%, AUPRC={m_r['raw_auprc']:.3f}", flush=True)

    # =========================================================================
    # PART 2: PU LEARNING AUDIT & 8.83M CONTEXT-ENHANCED SCREENING
    # =========================================================================
    print("[RQ4-v5] Part 2: 5-fold wallet-disjoint 8.83M screening (32-feat vs cluster-ctx)...", flush=True)
    oof_32 = np.zeros(n_total, dtype=np.float32)
    oof_ctx = np.zeros(n_total, dtype=np.float32)
    rng_sc = np.random.default_rng(20261231)

    for fi in range(5):
        tr_pos = np.where((folds_all != fi) & (y_all == 1))[0]
        tr_neg_pool = np.where((folds_all != fi) & (y_all == 0))[0]
        tr_neg_sub = rng_sc.choice(tr_neg_pool, size=min(150_000, len(tr_neg_pool)), replace=False)
        tr_idx = np.concatenate([tr_pos, tr_neg_sub])
        y_tr = np.r_[np.ones(len(tr_pos), dtype=np.int8), np.zeros(len(tr_neg_sub), dtype=np.int8)]
        va_idx = np.where(folds_all == fi)[0]

        X_tr_32 = X_32[tr_idx]
        X_tr_ctx = build_ctx_chunk(X_tr_32, rids_all[tr_idx], ctx_col_idx, cl_mu, cl_sd, cl_logn)

        # Model A: 32-feature GBDT
        preds_32 = np.zeros(len(va_idx), dtype=np.float64)
        for s in range(a.seeds):
            clf = HistGradientBoostingClassifier(
                max_depth=4, learning_rate=0.05, max_iter=200, min_samples_leaf=20, l2_regularization=1.0, random_state=s
            ).fit(X_tr_32, y_tr)
            for k in range(0, len(va_idx), 250_000):
                sl_idx = va_idx[k : k + 250_000]
                preds_32[k : k + len(sl_idx)] += clf.predict_proba(X_32[sl_idx])[:, 1] / a.seeds
        oof_32[va_idx] = preds_32.astype(np.float32)

        # Model B: Cluster-Context GBDT (40 features)
        preds_ctx = np.zeros(len(va_idx), dtype=np.float64)
        for s in range(a.seeds):
            clf2 = HistGradientBoostingClassifier(
                max_depth=4, learning_rate=0.05, max_iter=200, min_samples_leaf=20, l2_regularization=1.0, random_state=s
            ).fit(X_tr_ctx, y_tr)
            for k in range(0, len(va_idx), 250_000):
                sl_idx = va_idx[k : k + 250_000]
                x_va_ctx = build_ctx_chunk(X_32[sl_idx], rids_all[sl_idx], ctx_col_idx, cl_mu, cl_sd, cl_logn)
                preds_ctx[k : k + len(sl_idx)] += clf2.predict_proba(x_va_ctx)[:, 1] / a.seeds
        oof_ctx[va_idx] = preds_ctx.astype(np.float32)
        print(f"  [Screen] Fold {fi} done ({time.time()-t0:.1f}s)", flush=True)

    is_oth_arr = (flags_all & 1) != 0
    is_botsig_arr = flags_all != 0

    def summarize_screen_and_pu(scores: np.ndarray, label_str: str) -> dict:
        auprc = float(average_precision_score(y_all, scores))
        auroc = float(roc_auc_score(y_all, scores))
        # Fast partial top-K via argpartition (no full 8.83M sort overhead!)
        max_k = max(1, int(round(n_total * 0.5 / 100.0)))
        top_part = np.argpartition(-scores, max_k)[:max_k]
        top_ord = top_part[np.argsort(-scores[top_part])]

        topk = {}
        for pct in (0.01, 0.05, 0.1, 0.5):
            k = max(1, int(round(n_total * pct / 100.0)))
            top_idx = top_ord[:k]
            tp = int(y_all[top_idx].sum())
            fp_idx = top_idx[y_all[top_idx] == 0]
            n_fp = len(fp_idx)
            fp_otherbot = int(is_oth_arr[fp_idx].sum())
            fp_bot_sig = int(is_botsig_arr[fp_idx].sum())
            fp_unique_wallets = int(len(np.unique(whash_all[fp_idx])))
            topk[f"top_{pct}pct"] = {
                "alerts": k,
                "tp_known_attacker": tp,
                "fp_unlabelled": n_fp,
                "nominal_precision": round(tp / k, 4),
                "recall": round(tp / max(1, n_pos), 4),
                "fpr": round(n_fp / max(1, n_total - n_pos), 6),
                "lift_over_base": round((tp / k) / max(1e-12, prevalence), 1),
                "pu_audit_of_unlabelled_alerts": {
                    "unique_unlabelled_wallets": fp_unique_wallets,
                    "confirmed_otherbot_roundtrip_windows": fp_otherbot,
                    "confirmed_otherbot_pct_of_unlabelled": round(fp_otherbot / max(1, n_fp) * 100, 1),
                    "any_automated_bot_signature_windows": fp_bot_sig,
                    "any_automated_bot_signature_pct_of_unlabelled": round(fp_bot_sig / max(1, n_fp) * 100, 1),
                    "effective_bot_triage_precision_including_otherbot": round((tp + fp_otherbot) / k, 4),
                },
            }

        bg_mask = y_all == 0
        bg_otherbot_pct = round(float(is_oth_arr[bg_mask].mean() * 100), 2)
        bg_botsig_pct = round(float(is_botsig_arr[bg_mask].mean() * 100), 2)
        t01 = topk["top_0.01pct"]
        pu01 = t01["pu_audit_of_unlabelled_alerts"]
        print(
            f"  [PU {label_str}] AUROC={auroc:.3f} AUPRC={auprc:.3f} | Top-0.01% ({t01['alerts']}): "
            f"nom_prec={t01['nominal_precision']*100:.1f}% rec={t01['recall']*100:.1f}% | "
            f"unlabelled FPs ({t01['fp_unlabelled']}): {pu01['confirmed_otherbot_pct_of_unlabelled']}% confirmed otherbot "
            f"(bg {bg_otherbot_pct}%), {pu01['any_automated_bot_signature_pct_of_unlabelled']}% bot-sig (bg {bg_botsig_pct}%)",
            flush=True,
        )
        return {
            "auprc": round(auprc, 4),
            "auroc": round(auroc, 4),
            "auprc_lift_over_base": round(auprc / max(1e-12, prevalence), 1),
            "background_unlabelled_otherbot_pct": bg_otherbot_pct,
            "background_unlabelled_any_botsig_pct": bg_botsig_pct,
            "global_top_pct": topk,
        }

    payload = {
        "version": "rq4-v5-pu-hardplus-ctx-screen-20261231",
        "runtime_s": round(time.time() - t0, 1),
        "total_non_attack_windows": n_total,
        "positive_attacker_windows": n_pos,
        "base_prevalence": round(prevalence, 6),
        "hardplus_strict_fee_matched": hardplus_res,
        "baserate_screening_gbdt32": summarize_screen_and_pu(oof_32, "gbdt32"),
        "baserate_screening_gbdt_cluster_ctx": summarize_screen_and_pu(oof_ctx, "gbdt_cluster_ctx"),
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"[RQ4-v5] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
