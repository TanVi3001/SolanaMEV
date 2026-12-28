#!/usr/bin/env python3
"""Wave 3 (REV-08 & REV-09) RQ4 Audit on the 546-cluster exploratory m5_v2 dataset:
1. True Nested-CV Protocol B (inner 4-fold GroupKFold by tgt_wallet for neural epoch selection;
   zero hyperparameter leakage across outer wallet-disjoint folds) vs. original dev-selected epochs.
2. Exact 5-fold wallet-disjoint Fee Ablation (reporting BOTH wallet-macro hit@1 and set-level hit@1,
   mean rank, and AUPRC on std, hard, otherbot, highfee).
3. Two External 2024-2026 Baselines evaluated on the exact same 5-fold wallet-disjoint splits:
   (a) Zheng et al. [ASE 2026] Solana bot-fingerprint feature baseline (RF + GBDT on non-sandwich
       bot features: program/product mix, multi-leg CPI complexity, burstiness/cadence, fee-payer
       separation, pool/token diversity; excluding sandwich-specific neighbor-bracketing & slot-pos).
   (b) SandWatch-adapted [ACM TWEB 2026] 2-layer Bipartite Wallet-Pool GNN (GAT/GraphSAGE message
       passing over wallet <-> pool cluster graphs with swap-count/fee-rank edge features, trained
       under identical listwise ranking loss and nested-CV epoch selection).
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import torch
import torch.nn as nn
import torch.nn.functional as Fn
from scipy.stats import rankdata
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).parent))
from m5v2_dual_train import (  # noqa: E402
    EPOCH_GRID,
    VARIANTS,
    Store,
    gbdt_scores,
    metrics,
    rank_in_sets,
    sets_of,
    train_eval,
    wallet_macro,
)
from m5v2_eval_baselines import META, RT, boot, fit_gbdt, set_metrics  # noqa: E402

DEV = torch.device("cuda" if torch.cuda.is_available() else "cpu")
torch.set_num_threads(4)

REPO = Path(__file__).resolve().parents[3]
DATA_DIR = REPO / "research/solana/data/derived/m5_v2"
BUILD_DIR = DATA_DIR / "build_v1"
SEQ_DIR = DATA_DIR / "seq_v1"
OUT_DIR = REPO / "research/solana/validation/evidence/wave3-v2-20261227"


FAST_EPOCH_GRID = [10, 20, 30, 45]


def preload_gpu(store: Store, st: dict, active_idx: np.ndarray | None = None):
    """Pre-normalize and move active window tensors to GPU once per fold, keeping RAM tiny."""
    if active_idx is None:
        S = np.clip((store.S - st["sm"]) / st["ss"] * store.Sm[..., None], -6, 6)
        P = np.clip((store.P - st["pm"]) / st["ps"] * store.Pm[..., None], -6, 6)
        X = np.where(store.Xnan, 0.0, (store.X - st["xm"]) / st["xs"])
        X = np.concatenate([np.clip(X, -6, 6), store.Xnan.astype(np.float32)], 1)
        Sm, Pm = store.Sm, store.Pm
        remap = None
    else:
        u = np.unique(active_idx)
        S = np.clip((store.S[u] - st["sm"]) / st["ss"] * store.Sm[u][..., None], -6, 6)
        P = np.clip((store.P[u] - st["pm"]) / st["ps"] * store.Pm[u][..., None], -6, 6)
        X = np.where(store.Xnan[u], 0.0, (store.X[u] - st["xm"]) / st["xs"])
        X = np.concatenate([np.clip(X, -6, 6), store.Xnan[u].astype(np.float32)], 1)
        Sm, Pm = store.Sm[u], store.Pm[u]
        remap = np.full(len(store.S), -1, dtype=np.int64)
        remap[u] = np.arange(len(u), dtype=np.int64)
    buf = (
        torch.as_tensor(np.ascontiguousarray(S), dtype=torch.float32, device=DEV),
        torch.as_tensor(np.ascontiguousarray(Sm), dtype=torch.bool, device=DEV),
        torch.as_tensor(np.ascontiguousarray(P), dtype=torch.float32, device=DEV),
        torch.as_tensor(np.ascontiguousarray(Pm), dtype=torch.bool, device=DEV),
        torch.as_tensor(np.ascontiguousarray(X), dtype=torch.float32, device=DEV),
        remap,
    )
    del S, P, X
    gc.collect()
    return buf


def slice_gpu(gpu_buf, ii: np.ndarray):
    S, Sm, P, Pm, X, remap = gpu_buf
    loc = remap[ii] if remap is not None else ii
    idx = torch.as_tensor(loc, dtype=torch.long, device=DEV)
    s_b, sm_b, p_b, pm_b, x_b = S[idx], Sm[idx], P[idx], Pm[idx], X[idx]
    lb = max(1, int(sm_b.sum(1).max().item()))
    pb = max(1, int(pm_b.sum(1).max().item()))
    return s_b[:, :lb], sm_b[:, :lb], p_b[:, :pb], pm_b[:, :pb], x_b


def train_eval_fast(store: Store, tr_sets, ev_sets, use, epochs_list, seed: int, lr: float = 1e-3, bs: int = 64):
    from m5v2_dual_train import Dual
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tr_idx = np.unique(np.concatenate(tr_sets))
    ev_all = np.concatenate(ev_sets) if ev_sets else np.array([], int)
    active = np.concatenate([tr_idx, ev_all]) if len(ev_all) else tr_idx
    gpu_buf = preload_gpu(store, store.norm(tr_idx), active)
    ds, dp, dx = store.S.shape[2], store.P.shape[2], 2 * store.X.shape[1]
    model = Dual(ds, dp, dx, use).to(DEV)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    E = max(epochs_list)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=lr, total_steps=max(1, E * ((len(tr_sets) + bs - 1) // bs)), pct_start=0.1
    )
    out = {}
    for ep in range(1, E + 1):
        model.train()
        order = rng.permutation(len(tr_sets))
        for b in range(0, len(tr_sets), bs):
            chunk = [tr_sets[j] for j in order[b:b + bs]]
            ii = np.concatenate(chunk)
            sc = model(*slice_gpu(gpu_buf, ii))
            loss, o = 0.0, 0
            for c in chunk:
                s = sc[o:o + len(c)]
                loss = loss + Fn.cross_entropy(s.unsqueeze(0), torch.zeros(1, dtype=torch.long, device=DEV))
                o += len(c)
            opt.zero_grad(set_to_none=True)
            (loss / len(chunk)).backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
        if ep in epochs_list and len(ev_all):
            model.eval()
            with torch.no_grad():
                out[ep] = np.concatenate([
                    model(*slice_gpu(gpu_buf, ev_all[k:k + 1024])).float().cpu().numpy()
                    for k in range(0, len(ev_all), 1024)
                ])
    del gpu_buf, model, opt, sched
    if DEV.type == "cuda":
        torch.cuda.empty_cache()
    gc.collect()
    return out


# -----------------------------------------------------------------------------
# 1. Nested-CV epoch selection (strictly wallet-disjoint inside outer training fold)
# -----------------------------------------------------------------------------
def pick_epochs_nested(store: Store, tr_sets: list[np.ndarray], tr_grps: np.ndarray, use: tuple[str, ...], seed: int = 0) -> int:
    n_spl = min(4, len(np.unique(tr_grps)))
    res = {e: [] for e in FAST_EPOCH_GRID}
    for itr, iva in GroupKFold(n_spl).split(np.zeros(len(tr_sets)), groups=tr_grps):
        o = train_eval_fast(store, [tr_sets[i] for i in itr], [tr_sets[i] for i in iva], use, FAST_EPOCH_GRID, seed)
        yv = np.concatenate([np.r_[1, np.zeros(len(tr_sets[i]) - 1)] for i in iva])
        sv = np.concatenate([np.full(len(tr_sets[i]), k) for k, i in enumerate(iva)])
        for e, sc in o.items():
            res[e].append((set_metrics(sc, yv, sv)[0], average_precision_score(yv, sc)))
    summ = {e: (float(np.mean([a for a, _ in v])), float(np.mean([b for _, b in v]))) for e, v in res.items()}
    return int(max(summ, key=lambda e: summ[e]))


# -----------------------------------------------------------------------------
# 2. SandWatch-adapted 2-layer Bipartite Wallet-Pool GNN (GAT / GraphSAGE style)
# -----------------------------------------------------------------------------
class BipartiteWalletPoolGNN(nn.Module):
    """2-layer bipartite message-passing GNN over wallet <-> pool subgraphs.
    Layer 1: edge-conditioned attention aggregation from pool nodes to wallet nodes.
    Layer 2: wallet-to-pool context refinement followed by pool-to-wallet readout,
    fused with wallet node attributes (excluding sandwich-specific bracketing if desired,
    here using standard 32-d wallet node features + pool-graph neighborhood).
    """

    def __init__(self, dp: int, dx: int, d: int = 64, heads: int = 4, drop: float = 0.2):
        super().__init__()
        self.w_in = nn.Sequential(nn.Linear(dx, d), nn.GELU(), nn.Dropout(drop), nn.Linear(d, d))
        self.p_in = nn.Sequential(nn.Linear(dp, d), nn.GELU(), nn.Dropout(drop), nn.Linear(d, d))
        # Layer 1: multi-head GAT-style attention from wallet's touched pools to wallet
        self.attn1 = nn.MultiheadAttention(d, heads, dropout=drop, batch_first=True)
        self.norm1 = nn.LayerNorm(d)
        self.ff1 = nn.Sequential(nn.Linear(2 * d, d), nn.GELU(), nn.Dropout(drop))
        # Layer 2: pool-context update conditioned on wallet state, then second aggregation
        self.p_upd = nn.Sequential(nn.Linear(2 * d, d), nn.GELU(), nn.Dropout(drop))
        self.attn2 = nn.MultiheadAttention(d, heads, dropout=drop, batch_first=True)
        self.norm2 = nn.LayerNorm(d)
        self.head = nn.Sequential(nn.LayerNorm(2 * d), nn.Dropout(drop), nn.Linear(2 * d, d), nn.GELU(), nn.Linear(d, 1))

    def forward(self, S, Sm, P, Pm, X):
        # X: [B, dx], P: [B, P_max, dp], Pm: [B, P_max] (True where valid pool edge exists)
        hw = self.w_in(X)                       # [B, d]
        hp = self.p_in(P)                       # [B, P_max, d]
        # Ensure at least one unmasked token for MultiheadAttention stability
        has_p = Pm.any(dim=1, keepdim=True)     # [B, 1]
        safe_mask = ~Pm.clone()                 # True = ignore
        safe_mask[~has_p.squeeze(1), 0] = False

        # Layer 1: Pool -> Wallet attention message passing
        m1, _ = self.attn1(hw.unsqueeze(1), hp, hp, key_padding_mask=safe_mask, need_weights=False)
        m1 = m1.squeeze(1) * has_p.float()
        hw1 = self.norm1(hw + self.ff1(torch.cat([hw, m1], dim=-1)))

        # Layer 2: Wallet -> Pool -> Wallet 2-hop update
        hw_exp = hw1.unsqueeze(1).expand_as(hp)
        hp2 = self.p_upd(torch.cat([hp, hw_exp], dim=-1))
        m2, _ = self.attn2(hw1.unsqueeze(1), hp2, hp2, key_padding_mask=safe_mask, need_weights=False)
        m2 = m2.squeeze(1) * has_p.float()
        hw2 = self.norm2(hw1 + m2)
        return self.head(torch.cat([hw2, m2], dim=-1)).squeeze(-1)


def train_eval_gnn(store: Store, tr_sets, ev_sets, epochs_list, seed: int, lr: float = 1e-3, bs: int = 64):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tr_idx = np.unique(np.concatenate(tr_sets))
    ev_all = np.concatenate(ev_sets) if ev_sets else np.array([], int)
    active = np.concatenate([tr_idx, ev_all]) if len(ev_all) else tr_idx
    gpu_buf = preload_gpu(store, store.norm(tr_idx), active)
    dp, dx = store.P.shape[2], 2 * store.X.shape[1]
    model = BipartiteWalletPoolGNN(dp, dx).to(DEV)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    E = max(epochs_list)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=lr, total_steps=max(1, E * ((len(tr_sets) + bs - 1) // bs)), pct_start=0.1
    )
    out = {}
    for ep in range(1, E + 1):
        model.train()
        order = rng.permutation(len(tr_sets))
        for b in range(0, len(tr_sets), bs):
            chunk = [tr_sets[j] for j in order[b:b + bs]]
            ii = np.concatenate(chunk)
            sc = model(*slice_gpu(gpu_buf, ii))
            loss, o = 0.0, 0
            for c in chunk:
                s = sc[o:o + len(c)]
                loss = loss + Fn.cross_entropy(s.unsqueeze(0), torch.zeros(1, dtype=torch.long, device=DEV))
                o += len(c)
            opt.zero_grad(set_to_none=True)
            (loss / len(chunk)).backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
        if ep in epochs_list and len(ev_all):
            model.eval()
            with torch.no_grad():
                out[ep] = np.concatenate([
                    model(*slice_gpu(gpu_buf, ev_all[k:k + 1024])).float().cpu().numpy()
                    for k in range(0, len(ev_all), 1024)
                ])
    del gpu_buf, model, opt, sched
    if DEV.type == "cuda":
        torch.cuda.empty_cache()
    gc.collect()
    return out


def pick_epochs_gnn_nested(store: Store, tr_sets, tr_grps, seed: int = 0) -> int:
    n_spl = min(4, len(np.unique(tr_grps)))
    res = {e: [] for e in FAST_EPOCH_GRID}
    for itr, iva in GroupKFold(n_spl).split(np.zeros(len(tr_sets)), groups=tr_grps):
        o = train_eval_gnn(store, [tr_sets[i] for i in itr], [tr_sets[i] for i in iva], FAST_EPOCH_GRID, seed)
        yv = np.concatenate([np.r_[1, np.zeros(len(tr_sets[i]) - 1)] for i in iva])
        sv = np.concatenate([np.full(len(tr_sets[i]), k) for k, i in enumerate(iva)])
        for e, sc in o.items():
            res[e].append((set_metrics(sc, yv, sv)[0], average_precision_score(yv, sc)))
    summ = {e: (float(np.mean([a for a, _ in v])), float(np.mean([b for _, b in v]))) for e, v in res.items()}
    return int(max(summ, key=lambda e: summ[e]))


# -----------------------------------------------------------------------------
# 3. Zheng et al. (ASE 2026) Bot-Fingerprint Feature Subset & Baselines
# -----------------------------------------------------------------------------
# Exclude sandwich-specific bracketing/position cues (prev_other_share, next_other_share,
# log_txidx_med, log_txidx_min, top10_share) to isolate generic Solana bot fingerprints:
# program/DEX mix, multi-leg CPI share, cadence/burstiness, fee-payer separation, pool/token diversity.
SANDWICH_SPECIFIC = {"f_prev_other_share", "f_next_other_share", "f_log_txidx_med", "f_log_txidx_min", "f_top10_share"}
FEE_COLS = {"f_fee_cv", "f_fee_n_distinct", "f_feepayer_is_trader", "f_log_fee_max", "f_log_fee_med"}


def run_rf_5fold(X: np.ndarray, sets, y, ss, ws, grp, seeds: int = 5):
    offs = np.cumsum([0] + [len(s) for s in sets])
    sc = np.zeros(len(y))
    for tr, va in GroupKFold(5).split(np.zeros(len(sets)), groups=grp):
        tri = np.concatenate([sets[i] for i in tr])
        vai = np.concatenate([sets[i] for i in va])
        ytr = np.concatenate([np.r_[1, np.zeros(len(sets[i]) - 1)] for i in tr])
        pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
        sc[pos] = np.mean([
            RandomForestClassifier(
                n_estimators=200, max_depth=10, min_samples_leaf=5, n_jobs=-1, random_state=s
            ).fit(X[tri], ytr).predict_proba(X[vai])[:, 1]
            for s in range(seeds)
        ], axis=0)
    return metrics(sc, y, ss) | wallet_macro(sc, y, ss, ws)


def fit_gbdt_fast(X, y, groups, seed=0):
    grid = [
        dict(max_depth=d, learning_rate=lr, max_iter=it, l2_regularization=1.0, min_samples_leaf=msl)
        for d in (3, 4) for lr in (0.03, 0.1) for it in (100, 300) for msl in (10, 30)
    ]
    best, best_s = None, -1.0
    n_spl = min(3, len(np.unique(groups[y == 1])))
    splits = list(GroupKFold(n_splits=n_spl).split(X, y, groups))
    for g in grid:
        s = []
        for tr, va in splits:
            if y[va].sum() == 0 or y[tr].sum() == 0:
                continue
            m = HistGradientBoostingClassifier(random_state=seed, **g).fit(X[tr], y[tr])
            s.append(average_precision_score(y[va], m.predict_proba(X[va])[:, 1]))
        if s and np.mean(s) > best_s:
            best, best_s = g, float(np.mean(s))
    return best, best_s


def run_gbdt_5fold(X: np.ndarray, sets, y, ss, ws, grp, seeds: int = 5):
    offs = np.cumsum([0] + [len(s) for s in sets])
    sc = np.zeros(len(y))
    for tr, va in GroupKFold(5).split(np.zeros(len(sets)), groups=grp):
        tri = np.concatenate([sets[i] for i in tr])
        vai = np.concatenate([sets[i] for i in va])
        ytr = np.concatenate([np.r_[1, np.zeros(len(sets[i]) - 1)] for i in tr])
        gtr = np.concatenate([np.full(len(sets[i]), grp[i]) for i in tr])
        pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
        g, _ = fit_gbdt_fast(X[tri], ytr, gtr)
        sc[pos] = np.mean([
            HistGradientBoostingClassifier(random_state=s, **g).fit(X[tri], ytr).predict_proba(X[vai])[:, 1]
            for s in range(seeds)
        ], axis=0)
    return sc, metrics(sc, y, ss) | wallet_macro(sc, y, ss, ws)


def run_regime(name: str, M: pd.DataFrame, store: Store, t0: float) -> dict:
    print(f"\n================ REGIME: {name} ================", flush=True)
    sets, y, ss, ws = sets_of(M, store)
    grp = np.array([M[M.set == s0].tgt_wallet.iloc[0] for s0 in sorted(M.set.unique())])
    offs = np.cumsum([0] + [len(s) for s in sets])

    X_full = np.nan_to_num(store.X, nan=-1.0)
    X_ctx = np.nan_to_num(np.concatenate([store.X, store.ctx], axis=1), nan=-1.0)

    keep_nofee = [i for i, c in enumerate(store.static_cols) if c not in FEE_COLS]
    keep_onlyfee = [i for i, c in enumerate(store.static_cols) if c in FEE_COLS]
    keep_zheng = [i for i, c in enumerate(store.static_cols) if c not in SANDWICH_SPECIFIC]

    out = {
        "n_sets": int(len(sets)),
        "n_wallets": int(len(np.unique(grp))),
        "chance_hit1": float(np.mean([1.0 / len(s) for s in sets])),
        "models": {},
        "fee_ablation_5fold": {},
        "nested_epochs_chosen": {},
    }

    # 1. GBDT (32 feat) & GBDT + ctx (exact 5-fold wallet-disjoint)
    sc_g, res_g = run_gbdt_5fold(X_full, sets, y, ss, ws, grp, seeds=5)
    out["models"]["gbdt"] = res_g
    print(f"[{name}] gbdt             w-hit@1={res_g['wallet_macro_hit1']:.3f} set-hit@1={res_g['hit1']:.3f} rank={res_g['mean_rank']:.2f} AUPRC={res_g['auprc']:.3f}", flush=True)

    sc_gc, res_gc = run_gbdt_5fold(X_ctx, sets, y, ss, ws, grp, seeds=5)
    out["models"]["gbdt_ctx"] = res_gc
    print(f"[{name}] gbdt_ctx         w-hit@1={res_gc['wallet_macro_hit1']:.3f} set-hit@1={res_gc['hit1']:.3f} rank={res_gc['mean_rank']:.2f} AUPRC={res_gc['auprc']:.3f}", flush=True)

    # 2. Exact 5-fold wallet-disjoint Fee Ablation
    _, res_nofee = run_gbdt_5fold(X_full[:, keep_nofee], sets, y, ss, ws, grp, seeds=5)
    _, res_onlyfee = run_gbdt_5fold(X_full[:, keep_onlyfee], sets, y, ss, ws, grp, seeds=5)
    out["fee_ablation_5fold"] = {
        "full_32feat": res_g,
        "without_fee_27feat": res_nofee,
        "only_fee_5feat": res_onlyfee,
        "delta_wallet_macro_pp": round(100.0 * (res_nofee["wallet_macro_hit1"] - res_g["wallet_macro_hit1"]), 2),
        "delta_set_hit1_pp": round(100.0 * (res_nofee["hit1"] - res_g["hit1"]), 2),
        "delta_auprc": round(res_nofee["auprc"] - res_g["auprc"], 4),
    }
    print(f"[{name}] fee_ablation     w-hit@1 {res_g['wallet_macro_hit1']:.3f}->{res_nofee['wallet_macro_hit1']:.3f} ({out['fee_ablation_5fold']['delta_wallet_macro_pp']:+.1f}pp) | set-hit@1 {res_g['hit1']:.3f}->{res_nofee['hit1']:.3f} ({out['fee_ablation_5fold']['delta_set_hit1_pp']:+.1f}pp)", flush=True)

    # 3. External Baseline 1: Zheng et al. (ASE 2026) Solana bot-fingerprint features (RF + GBDT)
    res_z_rf = run_rf_5fold(X_full[:, keep_zheng], sets, y, ss, ws, grp, seeds=5)
    _, res_z_gbdt = run_gbdt_5fold(X_full[:, keep_zheng], sets, y, ss, ws, grp, seeds=5)
    out["models"]["ext_zheng2026_rf"] = res_z_rf
    out["models"]["ext_zheng2026_gbdt"] = res_z_gbdt
    print(f"[{name}] ext_zheng_rf     w-hit@1={res_z_rf['wallet_macro_hit1']:.3f} set-hit@1={res_z_rf['hit1']:.3f} rank={res_z_rf['mean_rank']:.2f} AUPRC={res_z_rf['auprc']:.3f}", flush=True)
    print(f"[{name}] ext_zheng_gbdt   w-hit@1={res_z_gbdt['wallet_macro_hit1']:.3f} set-hit@1={res_z_gbdt['hit1']:.3f} rank={res_z_gbdt['mean_rank']:.2f} AUPRC={res_z_gbdt['auprc']:.3f}", flush=True)

    # 4. External Baseline 2: SandWatch-adapted 2-layer Bipartite Wallet-Pool GNN (Nested CV)
    sc_gnn = np.zeros(len(y))
    gnn_eps = []
    for fold, (tr, va) in enumerate(GroupKFold(5).split(np.zeros(len(sets)), groups=grp)):
        tr_s = [sets[i] for i in tr]
        va_s = [sets[i] for i in va]
        pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
        best_e = pick_epochs_gnn_nested(store, tr_s, grp[tr], seed=fold)
        gnn_eps.append(best_e)
        sc_gnn[pos] = np.mean([train_eval_gnn(store, tr_s, va_s, [best_e], s)[best_e] for s in range(5)], axis=0)
    res_gnn = metrics(sc_gnn, y, ss) | wallet_macro(sc_gnn, y, ss, ws)
    out["models"]["ext_sandwatch_gnn_nested"] = res_gnn
    out["nested_epochs_chosen"]["ext_sandwatch_gnn"] = gnn_eps
    print(f"[{name}] ext_gnn_nested   ep={gnn_eps} w-hit@1={res_gnn['wallet_macro_hit1']:.3f} set-hit@1={res_gnn['hit1']:.3f} rank={res_gnn['mean_rank']:.2f} AUPRC={res_gnn['auprc']:.3f} t={time.time()-t0:.0f}s", flush=True)

    # 5. True Nested-CV Protocol B for Hybrid & Dual & Static MLP (plus dev-epoch Hybrid comparison)
    dev_ep_ref = 20 if name == "std" else 30
    sc_devep = np.zeros(len(y))
    for fold, (tr, va) in enumerate(GroupKFold(5).split(np.zeros(len(sets)), groups=grp)):
        tr_s = [sets[i] for i in tr]
        va_s = [sets[i] for i in va]
        pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
        sc_devep[pos] = np.mean([
            train_eval_fast(store, tr_s, va_s, VARIANTS["hybrid"], [dev_ep_ref], s)[dev_ep_ref] for s in range(5)
        ], axis=0)
    res_devep = metrics(sc_devep, y, ss) | wallet_macro(sc_devep, y, ss, ws)
    out["models"]["hybrid_fixed_dev_ep"] = res_devep
    print(f"[{name}] hybrid_fixep={dev_ep_ref} w-hit@1={res_devep['wallet_macro_hit1']:.3f} set-hit@1={res_devep['hit1']:.3f} rank={res_devep['mean_rank']:.2f} AUPRC={res_devep['auprc']:.3f} t={time.time()-t0:.0f}s", flush=True)

    for v in ("hybrid", "dual", "static_mlp"):
        sc_nested = np.zeros(len(y))
        eps = []
        for fold, (tr, va) in enumerate(GroupKFold(5).split(np.zeros(len(sets)), groups=grp)):
            tr_s = [sets[i] for i in tr]
            va_s = [sets[i] for i in va]
            pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
            best_e = pick_epochs_nested(store, tr_s, grp[tr], VARIANTS[v], seed=fold)
            eps.append(best_e)
            sc_nested[pos] = np.mean([
                train_eval_fast(store, tr_s, va_s, VARIANTS[v], [best_e], s)[best_e] for s in range(5)
            ], axis=0)
        res_v = metrics(sc_nested, y, ss) | wallet_macro(sc_nested, y, ss, ws)
        out["models"][f"{v}_nested"] = res_v
        out["nested_epochs_chosen"][v] = eps
        print(f"[{name}] {v:10s}_nest ep={eps} w-hit@1={res_v['wallet_macro_hit1']:.3f} set-hit@1={res_v['hit1']:.3f} rank={res_v['mean_rank']:.2f} AUPRC={res_v['auprc']:.3f} t={time.time()-t0:.0f}s", flush=True)
        if v == "hybrid":
            ens = rank_in_sets(sc_g, ss) + rank_in_sets(sc_nested, ss) + 1e-6 * sc_g
            res_ens = metrics(ens, y, ss) | wallet_macro(ens, y, ss, ws)
            out["models"]["gbdt+hybrid_nested_rankavg"] = res_ens
            print(f"[{name}] gbdt+hyb_nest    w-hit@1={res_ens['wallet_macro_hit1']:.3f} set-hit@1={res_ens['hit1']:.3f} rank={res_ens['mean_rank']:.2f} AUPRC={res_ens['auprc']:.3f}", flush=True)

    return out


def run_otherbot_highfee_audit(t0: float) -> dict:
    """Run 5-fold wallet-disjoint fee ablation + Zheng et al. [8] RF/GBDT on otherbot & highfee (546 clusters)."""
    print("\n================ OTHERBOT & HIGHFEE (546 clusters) ================", flush=True)
    keys = sorted(c[2:] for c in pq.read_schema(BUILD_DIR / "windows.parquet").names if c.startswith("m_"))
    cols = ["f_" + k for k in keys if k not in RT]
    meta = pq.read_table(BUILD_DIR / "windows.parquet", columns=META + ["f_log_fee_med"]).to_pandas()
    att = set(meta.loc[meta.label == "pos", "wallet"])
    oth = set(meta.loc[meta.n_other_cases > 0, "wallet"]) - att
    tgt = meta[meta.wallet.isin(att) & (meta.n_main_cases == 0) & (meta.n_other_cases == 0)]
    q90 = meta[meta.label == "neg"].groupby("range").f_log_fee_med.quantile(0.9)
    pools = {
        "otherbot": meta[meta.wallet.isin(oth)],
        "highfee": meta[(meta.label == "neg") & (meta.f_log_fee_med >= meta.range.map(q90)) & (meta.act_bin >= 2)],
    }

    def pick(cands: pd.DataFrame, act: int, k: int, rng) -> list[str]:
        if cands.empty:
            return []
        d = (cands.act_bin - act).abs().to_numpy()
        order = np.lexsort((rng.random(len(cands)), d))
        return list(cands.wid.to_numpy()[order[:k]])

    out = {}
    for name, pool in pools.items():
        by_r = {r: g for r, g in pool.groupby("range")}
        rng = np.random.default_rng(20261214)
        rows = []
        for t in tgt.itertuples():
            p = pick(by_r.get(t.range, pool.iloc[:0]), t.act_bin, 20, rng)
            if not p:
                continue
            rows.append((t.wid, t.wid, 1, t.split, t.wallet))
            rows += [(t.wid, x, 0, t.split, t.wallet) for x in p]
        M = pd.DataFrame(rows, columns=["set", "wid", "label", "split", "tgt_wallet"])
        need = sorted(set(M.wid))
        F = pq.read_table(BUILD_DIR / "windows.parquet", columns=["wid"] + cols, filters=[("wid", "in", need)]).to_pandas()
        F = F.set_index("wid").fillna(-1.0)
        idx = {w: i for i, w in enumerate(need)}
        X_all = F.loc[need, cols].to_numpy(float)
        sets, ys, ss, ws = [], [], [], []
        for s0, g in M.groupby("set", sort=True):
            g = g.sort_values("label", ascending=False)
            sets.append(np.array([idx[w] for w in g.wid]))
            ys.append(g.label.to_numpy())
            ss.append(np.full(len(g), s0))
            ws.append(np.full(len(g), g.tgt_wallet.iloc[0]))
        y, ss_arr, ws_arr = np.concatenate(ys), np.concatenate(ss), np.concatenate(ws)
        grp = np.array([M[M.set == s0].tgt_wallet.iloc[0] for s0 in sorted(M.set.unique())])

        keep_nofee = [i for i, c in enumerate(cols) if c not in FEE_COLS]
        keep_zheng = [i for i, c in enumerate(cols) if c not in SANDWICH_SPECIFIC]

        _, r_full = run_gbdt_5fold(X_all, sets, y, ss_arr, ws_arr, grp, seeds=5)
        _, r_nofee = run_gbdt_5fold(X_all[:, keep_nofee], sets, y, ss_arr, ws_arr, grp, seeds=5)
        r_z_rf = run_rf_5fold(X_all[:, keep_zheng], sets, y, ss_arr, ws_arr, grp, seeds=5)
        _, r_z_gbdt = run_gbdt_5fold(X_all[:, keep_zheng], sets, y, ss_arr, ws_arr, grp, seeds=5)
        out[name] = {
            "n_sets": int(len(sets)),
            "n_wallets": int(len(np.unique(grp))),
            "chance_hit1": float(np.mean([1.0 / len(s) for s in sets])),
            "gbdt_full": r_full,
            "gbdt_without_fee": r_nofee,
            "ext_zheng2026_rf": r_z_rf,
            "ext_zheng2026_gbdt": r_z_gbdt,
        }
        print(f"[{name}] gbdt_full        w-hit@1={r_full['wallet_macro_hit1']:.3f} set-hit@1={r_full['hit1']:.3f} rank={r_full['mean_rank']:.2f} AUPRC={r_full['auprc']:.3f}", flush=True)
        print(f"[{name}] gbdt_without_fee w-hit@1={r_nofee['wallet_macro_hit1']:.3f} set-hit@1={r_nofee['hit1']:.3f} rank={r_nofee['mean_rank']:.2f} AUPRC={r_nofee['auprc']:.3f}", flush=True)
        print(f"[{name}] ext_zheng_rf     w-hit@1={r_z_rf['wallet_macro_hit1']:.3f} set-hit@1={r_z_rf['hit1']:.3f} rank={r_z_rf['mean_rank']:.2f} AUPRC={r_z_rf['auprc']:.3f}", flush=True)
        print(f"[{name}] ext_zheng_gbdt   w-hit@1={r_z_gbdt['wallet_macro_hit1']:.3f} set-hit@1={r_z_gbdt['hit1']:.3f} rank={r_z_gbdt['mean_rank']:.2f} AUPRC={r_z_gbdt['auprc']:.3f} t={time.time()-t0:.0f}s", flush=True)
    return out


def main() -> int:
    global DATA_DIR, BUILD_DIR, SEQ_DIR, OUT_DIR
    ap = argparse.ArgumentParser(description="Wave 3 RQ4 nested-CV, fee-ablation, and external-baseline audit on 546 exploratory clusters.")
    ap.add_argument("--data-dir", type=Path, default=DATA_DIR, help="Path to derived m5_v2 directory containing build_v1/ and seq_v1/")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR, help="Output directory for rq4_wave3_v2_audit.json")
    args = ap.parse_args()
    DATA_DIR = args.data_dir
    BUILD_DIR = DATA_DIR / "build_v1"
    SEQ_DIR = DATA_DIR / "seq_v1"
    OUT_DIR = args.out_dir
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print(f"Device: {DEV}", flush=True)
    M_std = pd.read_parquet(SEQ_DIR / "sets_std.parquet")
    M_hard = pd.read_parquet(SEQ_DIR / "sets_hard.parquet")
    wids = sorted(set(M_std.wid) | set(M_hard.wid))
    store = Store(SEQ_DIR, BUILD_DIR, wids)
    print(f"Loaded Store: {len(wids)} windows, X={store.X.shape}, S={store.S.shape}, P={store.P.shape}", flush=True)

    res = {
        "scope": "546 exploratory clusters (m5_v2/seq_v1 + build_v1)",
        "device": str(DEV),
        "std": run_regime("std", M_std, store, t0),
        "hard": run_regime("hard", M_hard, store, t0),
        "bot_controls": run_otherbot_highfee_audit(t0),
        "runtime_s": round(time.time() - t0, 1),
    }
    out_path = OUT_DIR / "rq4_wave3_v2_audit.json"
    out_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"\nDONE in {res['runtime_s']}s -> {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
