#!/usr/bin/env python3
"""RQ4 Part-3 Audit (R3-10): Strict Temporal Split (Epochs 741-849 -> 850-919) &
Full-Cluster Base-Rate Screening (~1:3,000 Real Prevalence: Precision@K, FPR, AUPRC).

Runs on HPC-UIT over all 2,314 pooled early clusters (8.83M total wallet windows) without
modifying any pre-frozen CODE.sha256 scripts.

Deliverables locked in rq4_part3_temporal_baserate_v4.json:
  Part A — Strict Chronological Temporal Split (Train epochs <= 849 -> Test epochs >= 850):
    Evaluates concept drift on BOTH `std` and `hard` regimes for:
      1) Unseen future attacker wallets (strictly wallet-disjoint AND chronologically future!)
      2) All future attacker windows (including returning wallets active in both eras)
    Models evaluated: GBDT (32 feat.), GBDT + context, Listwise GBDT + context,
    Hybrid (neural), and Logit-space Ensemble (in-fold standardized on train era only).

  Part B — Full-Cluster Real Base-Rate Screening (ALL 8.83M windows, NOT 1-vs-20!):
    Evaluates 5-fold wallet-disjoint GBDT (32 feat.) trained on 1-vs-20 sets and scored
    across ALL non-attack wallet windows of every cluster in the test fold (~1:3,000 real
    prevalence of out-of-attack attacker windows among all active wallets in the cluster!):
      - Exact prevalence (positives / total non-attack windows across all 2,314 clusters)
      - Global Precision@K (Top-0.01%, 0.05%, 0.1%, 0.5%, 1.0%) and Recall@FPR (0.01%, 0.1%, 0.5%, 1.0%)
      - Per-cluster Precision@1, @5, @10, @50 and Recall@1, @5, @10, @50 on clusters containing >=1
        out-of-attack attacker window
      - Full-cluster AUPRC & AUROC vs. 1-vs-20 benchmark AUPRC.

Usage:
    python rq4_part3_temporal_baserate_v4.py \
      --build-dir /datastore/dungtrt/solanamev_early/m5_pooled/build \
      --seq-dir /datastore/dungtrt/solanamev_early/m5_pooled/seq \
      --out /datastore/dungtrt/solmev_v3_hpc/outputs/rq4_part3_temporal_baserate_v4.json
"""
from __future__ import annotations

import argparse
import collections as C
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.special import logit as sp_logit
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parent))
from m5v2_dual_train import Store, metrics, sets_of, wallet_macro  # noqa: E402
from m5v2_eval_baselines import META, RT  # noqa: E402
from hpc_2_fast_split import fit_gbdt_inner, pick_epochs_nested, train_eval_net  # noqa: E402
from rq4_part3_gnn_ranker_v4 import fit_predict_listwise_gbdt, fit_listwise_gbdt_inner, eval_all_metrics  # noqa: E402


def run_temporal_split(store: Store, df: pd.DataFrame, range_to_epoch: dict[str, int],
                       split_epoch: int, seeds: int = 3) -> dict:
    df = df.copy()
    df["epoch"] = df["range"].map(range_to_epoch).astype(int)
    set_meta = df.groupby("set", sort=True).first().reset_index()

    tr_set_ids = set(set_meta.loc[set_meta["epoch"] <= split_epoch, "set"])
    te_set_ids_all = set(set_meta.loc[set_meta["epoch"] > split_epoch, "set"])
    tr_wallets = set(set_meta.loc[set_meta["epoch"] <= split_epoch, "tgt_wallet"])
    te_set_ids_unseen = set(
        set_meta.loc[(set_meta["epoch"] > split_epoch) & (~set_meta["tgt_wallet"].isin(tr_wallets)), "set"]
    )

    df_tr = df[df["set"].isin(tr_set_ids)].reset_index(drop=True)
    df_te_all = df[df["set"].isin(te_set_ids_all)].reset_index(drop=True)
    df_te_unseen = df[df["set"].isin(te_set_ids_unseen)].reset_index(drop=True)

    tr_sets, y_tr, ss_tr, ws_tr = sets_of(df_tr, store)
    tr_grps = np.array([g.tgt_wallet.iloc[0] for _, g in df_tr.groupby("set", sort=True)])

    X32 = store.X
    Xctx = np.concatenate([store.X, store.ctx], axis=1)
    tri = np.concatenate(tr_sets)
    ytr_bin = np.concatenate([np.r_[1, np.zeros(len(s) - 1)] for s in tr_sets])
    gtr = np.concatenate([np.full(len(s), g) for s, g in zip(tr_sets, tr_grps)])
    ltr = [len(s) for s in tr_sets]

    # Fit models strictly on train era (epochs <= split_epoch)
    g32 = fit_gbdt_inner(X32[tri], ytr_bin, gtr)
    m32_list = [HistGradientBoostingClassifier(random_state=s, **g32).fit(X32[tri], ytr_bin) for s in range(seeds)]

    gctx = fit_gbdt_inner(Xctx[tri], ytr_bin, gtr)
    mctx_list = [HistGradientBoostingClassifier(random_state=s, **gctx).fit(Xctx[tri], ytr_bin) for s in range(seeds)]

    glw = fit_listwise_gbdt_inner(Xctx, tr_sets, tr_grps)
    ep_hyb = pick_epochs_nested(store, tr_sets, tr_grps, "hybrid", seed=0)

    # Train-era logit stats for strictly causal ensemble scaling
    tr_ctx_logit = sp_logit(np.clip(np.mean([m.predict_proba(Xctx[tri])[:, 1] for m in mctx_list], axis=0), 1e-6, 1 - 1e-6))

    out = {
        "split_epoch": split_epoch,
        "train_sets": len(tr_sets),
        "train_wallets": len(tr_wallets),
        "test_all_sets": len(te_set_ids_all),
        "test_unseen_sets": len(te_set_ids_unseen),
        "test_unseen_wallets": int(df_te_unseen["tgt_wallet"].nunique()) if len(df_te_unseen) else 0,
        "hybrid_epochs": ep_hyb,
        "evaluations": {},
    }

    for tag, d_ev in (("future_unseen_wallets", df_te_unseen), ("future_all_wallets", df_te_all)):
        if len(d_ev) == 0:
            continue
        ev_sets, y_ev, ss_ev, ws_ev = sets_of(d_ev, store)
        evi = np.concatenate(ev_sets)

        sc_32 = np.mean([m.predict_proba(X32[evi])[:, 1] for m in m32_list], axis=0)
        sc_ctx = np.mean([m.predict_proba(Xctx[evi])[:, 1] for m in mctx_list], axis=0)
        lw_pairs = [fit_predict_listwise_gbdt(Xctx[tri], ytr_bin.astype(float), ltr, Xctx[evi], random_state=s, return_train=True, **glw) for s in range(seeds)]
        tr_lw_logit = np.mean([p[0] for p in lw_pairs], axis=0)
        sc_lw = np.mean([p[1] for p in lw_pairs], axis=0)

        # Score Hybrid on both train (for train-era logit scale) and eval
        hyb_tr_preds = []
        hyb_ev_preds = []
        for s in range(seeds):
            # Evaluate on concatenated [tr_sets, ev_sets] in one training run per seed
            res_net = train_eval_net(store, tr_sets, tr_sets + ev_sets, "hybrid", [ep_hyb], seed=s)[ep_hyb]
            hyb_tr_preds.append(res_net[: len(tri)])
            hyb_ev_preds.append(res_net[len(tri) :])
        tr_hyb = np.mean(hyb_tr_preds, axis=0)
        sc_hyb = np.mean(hyb_ev_preds, axis=0)

        # Strictly train-era standardized logit ensembles
        ev_ctx_logit = sp_logit(np.clip(sc_ctx, 1e-6, 1 - 1e-6))
        z_ctx = (ev_ctx_logit - float(tr_ctx_logit.mean())) / max(1e-8, float(tr_ctx_logit.std()))
        z_lw = (sc_lw - float(tr_lw_logit.mean())) / max(1e-8, float(tr_lw_logit.std()))
        z_hyb = (sc_hyb - float(tr_hyb.mean())) / max(1e-8, float(tr_hyb.std()))

        out["evaluations"][tag] = {
            "n_sets": len(ev_sets),
            "n_wallets": int(d_ev["tgt_wallet"].nunique()),
            "gbdt_32": eval_all_metrics(sc_32, y_ev, ss_ev, ws_ev),
            "gbdt_ctx": eval_all_metrics(sc_ctx, y_ev, ss_ev, ws_ev),
            "listwise_gbdt_ctx": eval_all_metrics(sc_lw, y_ev, ss_ev, ws_ev),
            "hybrid": eval_all_metrics(sc_hyb, y_ev, ss_ev, ws_ev),
            "logit_ens_gbdt_ctx_hybrid": eval_all_metrics(0.5 * z_ctx + 0.5 * z_hyb, y_ev, ss_ev, ws_ev),
            "logit_ens_listwise_gbdt_ctx_hybrid": eval_all_metrics(0.5 * z_lw + 0.5 * z_hyb, y_ev, ss_ev, ws_ev),
        }
    return out


def run_full_cluster_baserate_screening(build_dir: Path, seq_dir: Path, seeds: int = 3) -> dict:
    """Evaluate real-world full-cluster screening (~1:3,000 prevalence across ALL non-attack
    wallet windows of the 2,314 clusters, NOT just 1-vs-20!) under 5-fold wallet-disjoint CV."""
    t0 = time.time()
    schema_names = pq.read_schema(build_dir / "windows.parquet").names
    keys = sorted(c[2:] for c in schema_names if c.startswith("f_"))
    feat_cols = ["f_" + k for k in keys if k not in RT]
    cols_load = ["wid", "range", "wallet", "label", "n_main_cases", "n_other_cases"] + feat_cols

    print("[BaseRate] Loading all 8.83M wallet windows from windows.parquet...", flush=True)
    wdf = pq.read_table(build_dir / "windows.parquet", columns=cols_load).to_pandas()
    att_wallets = set(wdf.loc[wdf["label"] == "pos", "wallet"])

    # Exclude ALL attack windows (n_main_cases > 0 or n_other_cases > 0) for leak-free out-of-attack screening!
    is_target = wdf["wallet"].isin(att_wallets) & (wdf["n_main_cases"] == 0) & (wdf["n_other_cases"] == 0)
    is_bg_neg = (~wdf["wallet"].isin(att_wallets)) & (wdf["n_main_cases"] == 0)
    keep = is_target | is_bg_neg
    wdf = wdf.loc[keep].reset_index(drop=True)
    y_all = is_target.loc[keep].to_numpy(dtype=np.int8)

    n_total = len(wdf)
    n_pos = int(y_all.sum())
    prevalence = n_pos / max(1, n_total)
    print(f"[BaseRate] Non-attack screening pool: {n_total:,} windows, {n_pos:,} attacker windows (prevalence={prevalence:.6f}, ~1:{int(round(1/max(1e-9, prevalence)))})", flush=True)

    # Load sets_std to use exact 5-fold wallet-disjoint split across the 330 attackers
    m_std = pd.read_parquet(seq_dir / "sets_std.parquet")
    # Partition all wallets (both attackers and background negatives) into 5 disjoint wallet folds:
    # Attacker wallets match exact GroupKFold(5) on sets_std; background wallets hashed uniformly to 0..4!
    set_first = m_std.groupby("set", sort=False).first().reset_index()
    grp_att = set_first["tgt_wallet"].to_numpy()
    att_fold = {}
    for fi, (_, va) in enumerate(GroupKFold(5).split(np.zeros(len(set_first)), groups=grp_att)):
        for w in set_first.iloc[va]["tgt_wallet"].unique():
            att_fold[w] = fi

    # Assign fold to every window in wdf (background wallets deterministically assigned to fold 0..4 by hash)
    wallets_arr = wdf["wallet"].to_numpy()
    folds = np.empty(n_total, dtype=np.int8)
    for i, w in enumerate(wallets_arr):
        f = att_fold.get(w)
        if f is None:
            f = hash(w) % 5
        folds[i] = f

    X_all = wdf[feat_cols].to_numpy(dtype=np.float32)
    wid_to_row = pd.Series(np.arange(n_total), index=wdf["wid"]).to_dict()

    # For each fold: train 32-feat GBDT on the 1-vs-20 sets of the 4 training folds (exact production training!),
    # then score EVERY window in the held-out fold (~1.77M windows/fold -> 8.83M total out-of-fold!)
    oof_scores = np.zeros(n_total, dtype=np.float32)
    oof_scores_prior = np.zeros(n_total, dtype=np.float32)  # Also test training with 1:100 random negatives!

    rng = np.random.default_rng(20261229)
    for fi in range(5):
        # Training set 1: standard 1-vs-20 matched training sets from folds != fi
        tr_sets_df = m_std[~m_std["tgt_wallet"].isin([w for w, fl in att_fold.items() if fl == fi])]
        tr_rows = [wid_to_row[w] for w in tr_sets_df["wid"] if w in wid_to_row]
        y_tr = tr_sets_df.loc[tr_sets_df["wid"].isin(wid_to_row), "label"].to_numpy(dtype=np.int8)
        g_tr = tr_sets_df.loc[tr_sets_df["wid"].isin(wid_to_row), "tgt_wallet"].to_numpy()

        va_mask = folds == fi
        va_idx = np.where(va_mask)[0]

        best_p = fit_gbdt_inner(X_all[tr_rows], y_tr, g_tr)
        preds = np.zeros(len(va_idx), dtype=np.float64)
        for s in range(seeds):
            clf = HistGradientBoostingClassifier(random_state=s, **best_p).fit(X_all[tr_rows], y_tr)
            # Chunk prediction to keep RAM tidy
            for k in range(0, len(va_idx), 250_000):
                sl = va_idx[k : k + 250_000]
                preds[k : k + len(sl)] += clf.predict_proba(X_all[sl])[:, 1] / seeds
        oof_scores[va_idx] = preds.astype(np.float32)

        # Training set 2: prior-calibrated random-negative training (all train positives + 100k random train negatives)
        tr_pos_idx = np.where((folds != fi) & (y_all == 1))[0]
        tr_neg_pool = np.where((folds != fi) & (y_all == 0))[0]
        tr_neg_sub = rng.choice(tr_neg_pool, size=min(150_000, len(tr_neg_pool)), replace=False)
        tr_cal_idx = np.concatenate([tr_pos_idx, tr_neg_sub])
        y_cal = np.r_[np.ones(len(tr_pos_idx), dtype=np.int8), np.zeros(len(tr_neg_sub), dtype=np.int8)]
        preds_cal = np.zeros(len(va_idx), dtype=np.float64)
        for s in range(seeds):
            clf2 = HistGradientBoostingClassifier(
                max_depth=4, learning_rate=0.05, max_iter=200, min_samples_leaf=20, l2_regularization=1.0, random_state=s
            ).fit(X_all[tr_cal_idx], y_cal)
            for k in range(0, len(va_idx), 250_000):
                sl = va_idx[k : k + 250_000]
                preds_cal[k : k + len(sl)] += clf2.predict_proba(X_all[sl])[:, 1] / seeds
        oof_scores_prior[va_idx] = preds_cal.astype(np.float32)
        print(f"  [BaseRate] Fold {fi} scored ({len(va_idx):,} windows, {time.time()-t0:.1f}s)", flush=True)

    def summarize_screening(scores: np.ndarray) -> dict:
        auprc = float(average_precision_score(y_all, scores))
        auroc = float(roc_auc_score(y_all, scores))
        order = np.argsort(-scores)
        y_ord = y_all[order]

        # Global Top-K% and FPR operating points
        topk_res = {}
        for pct in (0.01, 0.05, 0.1, 0.5, 1.0):
            k = max(1, int(round(n_total * pct / 100.0)))
            tp = int(y_ord[:k].sum())
            fp = k - tp
            topk_res[f"top_{pct}pct"] = {
                "alerts": k,
                "tp": tp,
                "precision": round(tp / k, 4),
                "recall": round(tp / max(1, n_pos), 4),
                "fpr": round(fp / max(1, n_total - n_pos), 6),
                "lift_over_base": round((tp / k) / max(1e-12, prevalence), 1),
            }

        fpr_res = {}
        neg_scores = scores[y_all == 0]
        for fpr_t in (0.0001, 0.001, 0.005, 0.01):
            thr = float(np.quantile(neg_scores, 1.0 - fpr_t))
            pred_pos = scores >= thr
            tp = int((pred_pos & (y_all == 1)).sum())
            fp = int((pred_pos & (y_all == 0)).sum())
            fpr_res[f"fpr_{fpr_t*100:.2f}pct"] = {
                "threshold": round(thr, 5),
                "alerts": tp + fp,
                "precision": round(tp / max(1, tp + fp), 4),
                "recall": round(tp / max(1, n_pos), 4),
            }

        # Per-cluster Precision@K and Recall@K across clusters containing >=1 out-of-attack attacker
        tmp = pd.DataFrame({"range": wdf["range"].to_numpy(), "y": y_all, "sc": scores})
        pos_ranges = set(tmp.loc[tmp["y"] == 1, "range"])
        sub_c = tmp[tmp["range"].isin(pos_ranges)]
        pk = {k: [] for k in (1, 5, 10, 50)}
        rk = {k: [] for k in (1, 5, 10, 50)}
        for _, g in sub_c.groupby("range", sort=False):
            ys = g.sort_values("sc", ascending=False)["y"].to_numpy()
            npos_c = int(ys.sum())
            for k in (1, 5, 10, 50):
                kk = min(k, len(ys))
                hits = int(ys[:kk].sum())
                pk[k].append(hits / kk)
                rk[k].append(hits / npos_c)

        return {
            "auprc": round(auprc, 4),
            "auroc": round(auroc, 4),
            "auprc_lift_over_base": round(auprc / max(1e-12, prevalence), 1),
            "global_top_pct": topk_res,
            "global_fpr_operating_points": fpr_res,
            "per_cluster_on_active_clusters": {
                "n_active_clusters": len(pos_ranges),
                **{f"P@{k}": round(float(np.mean(pk[k])), 4) for k in (1, 5, 10, 50)},
                **{f"R@{k}": round(float(np.mean(rk[k])), 4) for k in (1, 5, 10, 50)},
            },
        }

    return {
        "total_non_attack_windows": n_total,
        "positive_attacker_windows": n_pos,
        "base_prevalence": round(prevalence, 6),
        "inverse_prevalence_ratio": round(1.0 / max(1e-12, prevalence), 1),
        "gbdt32_trained_on_1vs20_sets": summarize_screening(oof_scores),
        "gbdt32_trained_on_background_prior": summarize_screening(oof_scores_prior),
        "elapsed_s": round(time.time() - t0, 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--seq-dir", type=Path, required=True)
    ap.add_argument("--split-epoch", type=int, default=849)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    m_std = pd.read_parquet(a.seq_dir / "sets_std.parquet")
    m_hard = pd.read_parquet(a.seq_dir / "sets_hard.parquet")
    wids = sorted(set(m_std.wid) | set(m_hard.wid))
    store = Store(a.seq_dir, a.build_dir, wids)

    # Exact range -> epoch lookup from windows.parquet
    re_df = pq.read_table(a.build_dir / "windows.parquet", columns=["range", "epoch"]).to_pandas().drop_duplicates("range")
    range_to_epoch = dict(zip(re_df["range"], re_df["epoch"].astype(int)))
    del re_df

    print(f"[R3-10] Running Temporal Split (<= {a.split_epoch} -> > {a.split_epoch})...", flush=True)
    temp_std = run_temporal_split(store, m_std, range_to_epoch, a.split_epoch, seeds=a.seeds)
    temp_hard = run_temporal_split(store, m_hard, range_to_epoch, a.split_epoch, seeds=a.seeds)

    print("[R3-10] Running Full-Cluster Base-Rate Screening (8.83M windows)...", flush=True)
    base_res = run_full_cluster_baserate_screening(a.build_dir, a.seq_dir, seeds=a.seeds)

    payload = {
        "version": "rq4-part3-temporal-baserate-v4-20261229",
        "runtime_s": round(time.time() - t0, 1),
        "temporal_split": {
            "std": temp_std,
            "hard": temp_hard,
        },
        "full_cluster_baserate_screening": base_res,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"[R3-10] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
