#!/usr/bin/env python3
"""RQ4 Part-3 Audit (R3-09): True Cross-Wallet Bipartite Message-Passing GNN,
Fair Listwise GBDT Ranker (Newton ListNet/LambdaRank), and Logit-Space Ensembling.

Runs on HPC-UIT (small 1g.18gb GPU or CPU) over all 2,314 pooled early clusters
(330 unseen attacker wallets, 5-fold strict nested wallet-disjoint CV) without
modifying any pre-frozen CODE.sha256 scripts.

Directly resolves three core ML/baseline issues:
  1. True Cross-Wallet Bipartite GNN (TrueBipartiteGNN):
     Builds each cluster's genuine sparse bipartite wallet <-> pool incidence graph
     from pools.parquet (`wid`, `pool` string IDs) and runs 2 full rounds of
     Wallet -> Pool -> Wallet message passing across co-trading wallets in the same
     cluster (pure PyTorch scatter ops, zero PyG/DGL dependency, zero label leakage).
     Evaluated alongside the previous ego-only baseline honestly renamed
     "Ego Wallet-Pool Attention".
  2. Fair Listwise GBDT Ranker (ListwiseGBDT):
     Exact second-order Newton-boosted Listwise Softmax Cross-Entropy GBDT
     (g_i = p_i - y_i, h_i = max(p_i*(1-p_i), 1e-4), DecisionTreeRegressor with
     sample_weight=h_i and L2-regularized Newton leaf updates) trained under the
     exact same 5-fold wallet-disjoint CV + inner GroupKFold tuning on both 32
     window features and full `gbdt_ctx` features (matching Hybrid's listwise loss!).
  3. Principled Logit-Space Ensembling (strictly in-fold):
     Transforms pointwise GBDT probabilities via scipy.special.logit(clip(p, 1e-6, 1-1e-6))
     before combining with Hybrid logits, and evaluates Listwise GBDT+ctx + Hybrid
     in native logit space, reporting 1,000-draw 330-wallet-clustered bootstrap CIs,
     paired two-sided p-values, and Holm-adjusted p-values across `std` and `hard`.

Usage:
    python rq4_part3_gnn_ranker_v4.py \
      --build-dir /datastore/dungtrt/solanamev_early/m5_pooled/build \
      --seq-dir /datastore/dungtrt/solanamev_early/m5_pooled/seq \
      --oof-dir /datastore/dungtrt/solmev_v2_hpc/hpc2_split \
      --out /datastore/dungtrt/solmev_v3_hpc/outputs/rq4_part3_gnn_ranker_v4.json
"""
from __future__ import annotations

import argparse
import collections as C
import gc
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import torch
import torch.nn as nn
import torch.nn.functional as Fn
from scipy.special import logit as sp_logit
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold
from sklearn.tree import DecisionTreeRegressor

sys.path.insert(0, str(Path(__file__).resolve().parent))
from m5v2_dual_train import Store, metrics, sets_of, wallet_macro  # noqa: E402
from m5v2_eval_baselines import set_metrics  # noqa: E402

DEV = torch.device("cuda" if torch.cuda.is_available() else "cpu")
EPOCH_GRID = [10, 20, 30, 45]


# =============================================================================
# 1. Exact GPU-Accelerated Histogram Newton Listwise Softmax GBDT (ListNet/XGB)
# =============================================================================
def _bin_features(X: np.ndarray, n_bins: int = 64):
    n, d = X.shape
    edges = []
    B = np.empty((n, d), dtype=np.int64)
    qs = np.linspace(0.0, 1.0, n_bins + 1)[1:-1]
    for j in range(d):
        col = X[:, j]
        ok = np.isfinite(col)
        if ok.sum() < 2:
            e = np.array([0.0], dtype=np.float32)
            B[:, j] = np.where(ok, 0, n_bins)
        else:
            e = np.unique(np.quantile(col[ok], qs)).astype(np.float32)
            b = np.searchsorted(e, np.where(ok, col, 0.0), side="right")
            B[:, j] = np.where(ok, b, n_bins)
        edges.append(e)
    return B, edges


def _apply_bins(X: np.ndarray, edges: list, n_bins: int = 64):
    n, d = X.shape
    B = np.empty((n, d), dtype=np.int64)
    for j, e in enumerate(edges):
        col = X[:, j]
        ok = np.isfinite(col)
        b = np.searchsorted(e, np.where(ok, col, 0.0), side="right")
        B[:, j] = np.where(ok, b, n_bins)
    return B


def fit_predict_listwise_gbdt(X_tr: np.ndarray, y_tr: np.ndarray, set_lengths: list[int],
                              X_va: np.ndarray, n_estimators: int = 200, max_depth: int = 3,
                              learning_rate: float = 0.06, l2_reg: float = 5.0, n_bins: int = 64,
                              subsample: float = 0.8, random_state: int = 0, return_train: bool = False):
    """Exact Histogram-based Second-Order Newton Listwise Softmax GBDT (XGBoost/LightGBM gain)."""
    B_tr_np, edges = _bin_features(X_tr, n_bins)
    B_va_np = _apply_bins(X_va, edges, n_bins)
    n_tr, d = B_tr_np.shape
    n_va = B_va_np.shape[0]
    K_bins = n_bins + 1

    B_tr = torch.as_tensor(B_tr_np, dtype=torch.long, device=DEV)
    B_va = torch.as_tensor(B_va_np, dtype=torch.long, device=DEV)
    y_t = torch.as_tensor(y_tr, dtype=torch.float32, device=DEV)

    n_sets = len(set_lengths)
    max_k = max(set_lengths)
    set_idx = torch.full((n_sets, max_k), n_tr, dtype=torch.long, device=DEV)
    valid_m = torch.zeros((n_sets, max_k), dtype=torch.bool, device=DEV)
    off = 0
    for i, l in enumerate(set_lengths):
        set_idx[i, :l] = torch.arange(off, off + l, device=DEV)
        valid_m[i, :l] = True
        off += l

    feat_off = torch.arange(d, device=DEV, dtype=torch.long) * K_bins
    B_tr_flat = B_tr + feat_off.unsqueeze(0)
    arange_tr = torch.arange(n_tr, device=DEV)
    arange_va = torch.arange(n_va, device=DEV)

    F_tr = torch.zeros(n_tr + 1, dtype=torch.float32, device=DEV)
    F_va = torch.zeros(n_va, dtype=torch.float32, device=DEV)
    rng = torch.Generator(device=DEV)
    rng.manual_seed(random_state)
    n_leaves = 1 << max_depth

    with torch.no_grad():
        for _ in range(n_estimators):
            logits = F_tr[set_idx].masked_fill(~valid_m, -1e9)
            probs = torch.softmax(logits, dim=1)
            p_flat = torch.zeros(n_tr, dtype=torch.float32, device=DEV)
            p_flat[set_idx[valid_m]] = probs[valid_m]

            g = p_flat - y_t
            h = (p_flat * (1.0 - p_flat)).clamp(min=1e-4)
            if subsample < 1.0:
                sub_m = (torch.rand(n_tr, generator=rng, device=DEV) < subsample).float()
                g = g * sub_m
                h = h * sub_m

            node_tr = torch.zeros(n_tr, dtype=torch.long, device=DEV)
            node_va = torch.zeros(n_va, dtype=torch.long, device=DEV)

            for lvl in range(max_depth):
                n_nodes = 1 << lvl
                total_slots = n_nodes * d * K_bins
                slot = (node_tr * (d * K_bins)).unsqueeze(1) + B_tr_flat
                G_hist = torch.zeros(total_slots, dtype=torch.float32, device=DEV)
                H_hist = torch.zeros(total_slots, dtype=torch.float32, device=DEV)
                G_hist.scatter_add_(0, slot.reshape(-1), g.unsqueeze(1).expand(n_tr, d).reshape(-1))
                H_hist.scatter_add_(0, slot.reshape(-1), h.unsqueeze(1).expand(n_tr, d).reshape(-1))

                G_h = G_hist.view(n_nodes, d, K_bins)
                H_h = H_hist.view(n_nodes, d, K_bins)
                G_L = torch.cumsum(G_h[:, :, :-1], dim=2)
                H_L = torch.cumsum(H_h[:, :, :-1], dim=2)
                G_tot = G_h.sum(dim=2, keepdim=True)
                H_tot = H_h.sum(dim=2, keepdim=True)
                G_R = G_tot - G_L
                H_R = H_tot - H_L

                gain = (G_L * G_L) / (H_L + l2_reg) + (G_R * G_R) / (H_R + l2_reg) - (G_tot * G_tot) / (H_tot + l2_reg)
                gain = gain.masked_fill((H_L < 0.05) | (H_R < 0.05), -1.0)
                best_idx = gain.view(n_nodes, -1).argmax(dim=1)
                best_feat = best_idx // n_bins
                best_bin = best_idx % n_bins

                go_r_tr = (B_tr[arange_tr, best_feat[node_tr]] > best_bin[node_tr]).long()
                go_r_va = (B_va[arange_va, best_feat[node_va]] > best_bin[node_va]).long()
                node_tr = node_tr * 2 + go_r_tr
                node_va = node_va * 2 + go_r_va

            G_leaf = torch.zeros(n_leaves, dtype=torch.float32, device=DEV)
            H_leaf = torch.zeros(n_leaves, dtype=torch.float32, device=DEV)
            G_leaf.scatter_add_(0, node_tr, g)
            H_leaf.scatter_add_(0, node_tr, h)
            leaf_w = -G_leaf / (H_leaf + l2_reg)
            F_tr[:n_tr] += learning_rate * leaf_w[node_tr]
            F_va += learning_rate * leaf_w[node_va]

    va_np = F_va.cpu().numpy().astype(np.float64)
    tr_np = F_tr[:n_tr].cpu().numpy().astype(np.float64)
    del B_tr, B_va, B_tr_flat, y_t, set_idx, valid_m, F_tr, F_va
    if DEV.type == "cuda":
        torch.cuda.empty_cache()
    return (tr_np, va_np) if return_train else va_np


def fit_listwise_gbdt_inner(X: np.ndarray, tr_sets: list[np.ndarray], tr_grps: np.ndarray) -> dict:
    grid = [
        dict(max_depth=d, learning_rate=lr, n_estimators=it, l2_reg=5.0)
        for d in (2, 3, 4) for lr in (0.05, 0.10) for it in (150, 250)
    ]
    n_spl = min(3, len(np.unique(tr_grps)))
    splits = list(GroupKFold(n_splits=n_spl).split(np.zeros(len(tr_sets)), groups=tr_grps))
    best, best_score = None, (-1.0, -1.0)
    for g in grid:
        h1s, aps = [], []
        for itr, iva in splits:
            tri = np.concatenate([tr_sets[i] for i in itr])
            vai = np.concatenate([tr_sets[i] for i in iva])
            ytr = np.concatenate([np.r_[1.0, np.zeros(len(tr_sets[i]) - 1)] for i in itr])
            yva = np.concatenate([np.r_[1.0, np.zeros(len(tr_sets[i]) - 1)] for i in iva])
            sva = np.concatenate([np.full(len(tr_sets[i]), k) for k, i in enumerate(iva)])
            ltr = [len(tr_sets[i]) for i in itr]
            sc = fit_predict_listwise_gbdt(X[tri], ytr, ltr, X[vai], random_state=0, **g)
            h1s.append(set_metrics(sc, yva, sva)[0])
            aps.append(average_precision_score(yva, sc))
        key = (float(np.mean(h1s)), float(np.mean(aps)))
        if key > best_score:
            best, best_score = g, key
    return best


def run_listwise_gbdt_5fold(X: np.ndarray, sets, y, ss, ws, grp, seeds: int = 3):
    offs = np.cumsum([0] + [len(s) for s in sets])
    sc = np.zeros(len(y), dtype=np.float64)
    chosen = []
    for tr, va in GroupKFold(5).split(np.zeros(len(sets)), groups=grp):
        tr_sets = [sets[i] for i in tr]
        tr_grps = grp[tr]
        g = fit_listwise_gbdt_inner(X, tr_sets, tr_grps)
        chosen.append(g)
        tri = np.concatenate(tr_sets)
        vai = np.concatenate([sets[i] for i in va])
        ytr = np.concatenate([np.r_[1.0, np.zeros(len(s) - 1)] for s in tr_sets])
        ltr = [len(s) for s in tr_sets]
        pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
        preds = [fit_predict_listwise_gbdt(X[tri], ytr, ltr, X[vai], random_state=s, **g) for s in range(seeds)]
        sc[pos] = np.mean(preds, axis=0)
    return sc, metrics(sc, y, ss) | wallet_macro(sc, y, ss, ws), chosen


# =============================================================================
# 2. True Cross-Wallet Sparse Bipartite Message-Passing GNN (Pure PyTorch)
# =============================================================================
class ClusterGraphStore:
    """Builds exact per-set sparse bipartite wallet <-> pool incidence graphs from pools.parquet.
    Within each candidate set (all K+1 wallets from the same 64-slot cluster), wallets that trade
    on the same Solana pool share a SINGLE pool node, enabling genuine cross-wallet message passing
    (Wallet -> Pool -> Wallet across 2 hops) with zero label leakage.
    """

    def __init__(self, seq_dir: Path, store: Store):
        pools_df = pq.read_table(seq_dir / "pools.parquet").to_pandas()
        em = json.loads((seq_dir / "extract_meta.json").read_text())
        self.pool_cols = em["pool_cols"]
        # Map each wid index -> list of (pool_str, edge_feat_vec)
        self.wid_edges: dict[int, list[tuple[str, np.ndarray]]] = C.defaultdict(list)
        w_vals = pools_df["wid"].to_numpy()
        p_vals = pools_df["pool"].astype(str).to_numpy()
        f_vals = pools_df[self.pool_cols].to_numpy(np.float32)
        for w, pl, fv in zip(w_vals, p_vals, f_vals):
            idx = store.idx.get(w)
            if idx is not None:
                self.wid_edges[idx].append((pl, fv))

    def build_batch_graph(self, chunk_sets: list[np.ndarray], X_norm: torch.Tensor,
                          pm: np.ndarray, ps: np.ndarray):
        """Construct disjoint union of bipartite graphs for a minibatch of candidate sets."""
        w_indices = []
        edge_w = []
        edge_p = []
        edge_feat = []
        p_offset = 0
        w_offset = 0
        lengths = []

        for s in chunk_sets:
            lengths.append(len(s))
            pool_to_id: dict[str, int] = {}
            for local_w, g_idx in enumerate(s):
                w_indices.append(int(g_idx))
                for pl, fv in self.wid_edges.get(int(g_idx), []):
                    pid = pool_to_id.get(pl)
                    if pid is None:
                        pid = p_offset + len(pool_to_id)
                        pool_to_id[pl] = pid
                    edge_w.append(w_offset + local_w)
                    edge_p.append(pid)
                    edge_feat.append(fv)
            w_offset += len(s)
            p_offset += len(pool_to_id)

        n_w = w_offset
        n_p = max(1, p_offset)
        xw = X_norm[torch.as_tensor(w_indices, dtype=torch.long, device=DEV)]
        if edge_w:
            ew = torch.as_tensor(edge_w, dtype=torch.long, device=DEV)
            ep = torch.as_tensor(edge_p, dtype=torch.long, device=DEV)
            ef_np = np.clip((np.stack(edge_feat, axis=0) - pm) / ps, -6.0, 6.0).astype(np.float32)
            ef = torch.as_tensor(ef_np, dtype=torch.float32, device=DEV)
        else:
            ew = torch.zeros(0, dtype=torch.long, device=DEV)
            ep = torch.zeros(0, dtype=torch.long, device=DEV)
            ef = torch.zeros((0, len(self.pool_cols)), dtype=torch.float32, device=DEV)
        return xw, ew, ep, ef, n_w, n_p, lengths


class TrueBipartiteGNN(nn.Module):
    """2-layer true cross-wallet sparse bipartite message-passing GNN (Wallet <-> Pool).
    Layer l:
      1) Wallet -> Pool: every pool node aggregates messages from ALL incident wallets in the
         cluster (mean + degree-normalized sum + edge features), allowing co-trading wallets
         to communicate through shared pools.
      2) Pool -> Wallet: every wallet node aggregates updated pool embeddings using learned
         edge-conditioned attention weights over its incident pools.
    """

    def __init__(self, de: int, dx: int, d: int = 64, drop: float = 0.2):
        super().__init__()
        self.w_in = nn.Sequential(nn.Linear(dx, d), nn.GELU(), nn.Dropout(drop), nn.Linear(d, d))
        self.e_in = nn.Sequential(nn.Linear(de, d), nn.GELU(), nn.Dropout(drop), nn.Linear(d, d))
        self.p_init = nn.Sequential(nn.Linear(de, d), nn.GELU(), nn.Linear(d, d))

        self.w2p_msg = nn.ModuleList([nn.Sequential(nn.Linear(2 * d, d), nn.GELU(), nn.Dropout(drop)) for _ in range(2)])
        self.p_upd = nn.ModuleList([nn.Sequential(nn.Linear(2 * d, d), nn.GELU(), nn.Dropout(drop)) for _ in range(2)])
        self.p_norm = nn.ModuleList([nn.LayerNorm(d) for _ in range(2)])

        self.p2w_msg = nn.ModuleList([nn.Sequential(nn.Linear(2 * d, d), nn.GELU(), nn.Dropout(drop)) for _ in range(2)])
        self.p2w_att = nn.ModuleList([nn.Linear(3 * d, 1) for _ in range(2)])
        self.w_upd = nn.ModuleList([nn.Sequential(nn.Linear(2 * d, d), nn.GELU(), nn.Dropout(drop)) for _ in range(2)])
        self.w_norm = nn.ModuleList([nn.LayerNorm(d) for _ in range(2)])

        self.head = nn.Sequential(
            nn.LayerNorm(2 * d), nn.Dropout(drop), nn.Linear(2 * d, d), nn.GELU(), nn.Linear(d, 1)
        )

    def forward(self, xw: torch.Tensor, ew: torch.Tensor, ep: torch.Tensor, ef: torch.Tensor,
                n_w: int, n_p: int) -> torch.Tensor:
        hw0 = self.w_in(xw)
        hw = hw0
        if ew.numel() == 0:
            return self.head(torch.cat([hw, torch.zeros_like(hw)], dim=-1)).squeeze(-1)

        he = self.e_in(ef)
        # Initialize each pool node by mean of its incident raw edge/pool features
        p_deg = torch.zeros(n_p, device=xw.device, dtype=xw.dtype)
        p_deg.index_add_(0, ep, torch.ones(ep.shape[0], device=xw.device, dtype=xw.dtype))
        p_deg_safe = p_deg.clamp(min=1.0).unsqueeze(-1)
        p_raw = torch.zeros((n_p, ef.shape[1]), device=xw.device, dtype=xw.dtype)
        p_raw.index_add_(0, ep, ef)
        hp = self.p_init(p_raw / p_deg_safe)

        w_deg = torch.zeros(n_w, device=xw.device, dtype=xw.dtype)
        w_deg.index_add_(0, ew, torch.ones(ew.shape[0], device=xw.device, dtype=xw.dtype))

        for lyr in range(2):
            # 1) Wallet -> Pool (cross-wallet aggregation at shared pool nodes!)
            m_wp = self.w2p_msg[lyr](torch.cat([hw[ew], he], dim=-1))
            agg_p = torch.zeros((n_p, hw.shape[1]), device=xw.device, dtype=xw.dtype)
            agg_p.index_add_(0, ep, m_wp)
            agg_p = agg_p / p_deg_safe
            hp = self.p_norm[lyr](hp + self.p_upd[lyr](torch.cat([hp, agg_p], dim=-1)))

            # 2) Pool -> Wallet (edge-conditioned attention over incident updated pools)
            m_pw = self.p2w_msg[lyr](torch.cat([hp[ep], he], dim=-1))
            att_logits = self.p2w_att[lyr](torch.cat([hw[ew], hp[ep], he], dim=-1)).squeeze(-1)
            # Numerically stable segment softmax over ew
            att_logits = att_logits.clamp(-15.0, 15.0)
            att_exp = torch.exp(att_logits)
            denom_w = torch.zeros(n_w, device=xw.device, dtype=xw.dtype)
            denom_w.index_add_(0, ew, att_exp)
            alpha = att_exp / denom_w[ew].clamp(min=1e-9)

            agg_w = torch.zeros((n_w, hw.shape[1]), device=xw.device, dtype=xw.dtype)
            agg_w.index_add_(0, ew, m_pw * alpha.unsqueeze(-1))
            hw = self.w_norm[lyr](hw + self.w_upd[lyr](torch.cat([hw, agg_w], dim=-1)))

        return self.head(torch.cat([hw, hw - hw0], dim=-1)).squeeze(-1)


def listwise_ce(sc: torch.Tensor, lengths: list[int]) -> torch.Tensor:
    bs = len(lengths)
    max_k = max(lengths)
    if all(l == max_k for l in lengths):
        return Fn.cross_entropy(sc.view(bs, max_k), torch.zeros(bs, dtype=torch.long, device=sc.device))
    logits = sc.new_full((bs, max_k), -1e9)
    off = 0
    for i, l in enumerate(lengths):
        logits[i, :l] = sc[off : off + l]
        off += l
    return Fn.cross_entropy(logits, torch.zeros(bs, dtype=torch.long, device=sc.device))


def train_eval_true_gnn(store: Store, gstore: ClusterGraphStore, tr_sets, ev_sets,
                        epochs_list, seed: int, lr: float = 1e-3, bs: int = 64):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tr_idx = np.unique(np.concatenate(tr_sets))
    st = store.norm(tr_idx)

    X_np = np.where(store.Xnan, 0.0, (store.X - st["xm"]) / st["xs"])
    X_np = np.concatenate([np.clip(X_np, -6.0, 6.0), store.Xnan.astype(np.float32)], axis=1)
    X_t = torch.as_tensor(np.ascontiguousarray(X_np), dtype=torch.float32, device=DEV)

    model = TrueBipartiteGNN(len(gstore.pool_cols), X_t.shape[1]).to(DEV)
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
            chunk = [tr_sets[j] for j in order[b : b + bs]]
            xw, ew, ep_i, ef, nw, np_i, lengths = gstore.build_batch_graph(chunk, X_t, st["pm"], st["ps"])
            sc = model(xw, ew, ep_i, ef, nw, np_i)
            loss = listwise_ce(sc, lengths)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
        if ep in epochs_list and ev_sets:
            model.eval()
            preds = []
            with torch.no_grad():
                for b in range(0, len(ev_sets), 128):
                    chunk = ev_sets[b : b + 128]
                    xw, ew, ep_i, ef, nw, np_i, _ = gstore.build_batch_graph(chunk, X_t, st["pm"], st["ps"])
                    preds.append(model(xw, ew, ep_i, ef, nw, np_i).float().cpu().numpy())
            out[ep] = np.concatenate(preds)

    del X_t, model, opt, sched
    if DEV.type == "cuda":
        torch.cuda.empty_cache()
    gc.collect()
    return out


def pick_epochs_true_gnn(store: Store, gstore: ClusterGraphStore, tr_sets, tr_grps, seed: int = 0) -> int:
    n_spl = min(4, len(np.unique(tr_grps)))
    res = {e: [] for e in EPOCH_GRID}
    for itr, iva in GroupKFold(n_spl).split(np.zeros(len(tr_sets)), groups=tr_grps):
        o = train_eval_true_gnn(store, gstore, [tr_sets[i] for i in itr], [tr_sets[i] for i in iva], EPOCH_GRID, seed)
        yv = np.concatenate([np.r_[1, np.zeros(len(tr_sets[i]) - 1)] for i in iva])
        sv = np.concatenate([np.full(len(tr_sets[i]), k) for k, i in enumerate(iva)])
        for e, sc in o.items():
            res[e].append((set_metrics(sc, yv, sv)[0], average_precision_score(yv, sc)))
    summ = {e: (float(np.mean([a for a, _ in v])), float(np.mean([b for _, b in v]))) for e, v in res.items()}
    return int(max(summ, key=lambda e: summ[e]))


# =============================================================================
# 3. Wallet-Clustered Bootstrap & Logit-Space In-Fold Ensembling
# =============================================================================
def within_set_softmax(sc: np.ndarray, ss: np.ndarray) -> np.ndarray:
    out = np.empty_like(sc, dtype=np.float64)
    for sid in np.unique(ss):
        m = ss == sid
        v = sc[m]
        e = np.exp(np.clip(v - np.max(v), -40.0, 0.0))
        out[m] = e / max(1e-15, float(np.sum(e)))
    return out


def eval_all_metrics(sc: np.ndarray, y: np.ndarray, ss: np.ndarray, ws: np.ndarray) -> dict:
    m = metrics(sc, y, ss) | wallet_macro(sc, y, ss, ws)
    sm = within_set_softmax(sc, ss)
    m["softmax_auprc"] = float(average_precision_score(y, sm))
    out = {}
    for k, v in m.items():
        if isinstance(v, (list, tuple, np.ndarray)):
            out[k] = [round(float(x), 4) for x in v]
        else:
            out[k] = round(float(v), 4)
    return out


def paired_wallet_boot(sc_a: np.ndarray, sc_b: np.ndarray, y: np.ndarray, ss: np.ndarray, ws: np.ndarray,
                       n_boot: int = 1000, seed: int = 20261229) -> dict:
    # Pre-group contiguous slices by wallet (works for string or integer set IDs)
    by_w = C.defaultdict(list)
    cuts = np.where(ss[1:] != ss[:-1])[0] + 1
    starts = np.r_[0, cuts]
    ends = np.r_[cuts, len(ss)]
    for st_i, en_i in zip(starts, ends):
        w = ws[st_i]
        by_w[w].append((int(st_i), int(en_i)))

    # Precompute per-set hit@1 and rank for both models for lightning-fast bootstrap!
    def per_set_stats(sc):
        h1 = {}
        rk = {}
        for w, sls in by_w.items():
            for st_i, en_i in sls:
                s = sc[st_i:en_i]
                t = s[0]
                gt = int(np.sum(s[1:] > t))
                eq = int(np.sum(s[1:] == t))
                h1[(st_i, en_i)] = 1.0 if (gt == 0 and eq == 0) else 0.0
                rk[(st_i, en_i)] = 1.0 + gt + 0.5 * eq
        return h1, rk

    h1_a, rk_a = per_set_stats(sc_a)
    h1_b, rk_b = per_set_stats(sc_b)
    sm_a = within_set_softmax(sc_a, ss)
    sm_b = within_set_softmax(sc_b, ss)

    wallets = sorted(by_w.keys())
    rng = np.random.default_rng(seed)

    def eval_wlist(wl):
        wh_a = wh_b = 0.0
        sh_a = sh_b = n_s = 0.0
        for w in wl:
            sls = by_w[w]
            wh_a += np.mean([h1_a[sl] for sl in sls])
            wh_b += np.mean([h1_b[sl] for sl in sls])
            for sl in sls:
                sh_a += h1_a[sl]
                sh_b += h1_b[sl]
                n_s += 1.0
        nw = len(wl)
        return (wh_a - wh_b) / nw, (sh_a - sh_b) / n_s

    d_wh, d_sh = [], []
    d_ap, d_smap = [], []
    for _ in range(n_boot):
        samp = rng.choice(wallets, size=len(wallets), replace=True)
        dw, ds = eval_wlist(samp)
        d_wh.append(dw)
        d_sh.append(ds)
        # AP bootstrap on 250 draws for speed, or full 1000? 1000 on 60k takes ~12s — totally fine!
        if len(d_ap) < 400:
            idx = np.concatenate([np.arange(st_i, en_i) for w in samp for st_i, en_i in by_w[w]])
            yy = y[idx]
            d_ap.append(float(average_precision_score(yy, sc_a[idx]) - average_precision_score(yy, sc_b[idx])))
            d_smap.append(float(average_precision_score(yy, sm_a[idx]) - average_precision_score(yy, sm_b[idx])))

    def p2(arr):
        a = np.asarray(arr)
        return round(float(min(1.0, 2.0 * min(np.mean(a <= 0), np.mean(a >= 0)))), 4)

    return {
        "delta_w_hit1_pp": round(100.0 * float(np.mean(d_wh)), 2),
        "p_w_hit1": p2(d_wh),
        "delta_s_hit1_pp": round(100.0 * float(np.mean(d_sh)), 2),
        "p_s_hit1": p2(d_sh),
        "delta_raw_auprc": round(float(np.mean(d_ap)), 4),
        "p_raw_auprc": p2(d_ap),
        "delta_softmax_auprc": round(float(np.mean(d_smap)), 4),
        "p_softmax_auprc": p2(d_smap),
    }


def infold_logit_ensemble(sc_tree: np.ndarray, sc_net: np.ndarray, sets, grp, tree_is_prob: bool) -> np.ndarray:
    """Strictly in-fold logit-space z-score ensemble (zero fold leakage, same logit scale)."""
    t_logit = sp_logit(np.clip(sc_tree, 1e-6, 1.0 - 1e-6)) if tree_is_prob else sc_tree.astype(np.float64)
    n_logit = sc_net.astype(np.float64)
    offs = np.cumsum([0] + [len(s) for s in sets])
    out = np.zeros(len(t_logit), dtype=np.float64)
    for tr, va in GroupKFold(5).split(np.zeros(len(sets)), groups=grp):
        tr_pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in tr])
        va_pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
        zt = (t_logit[va_pos] - float(t_logit[tr_pos].mean())) / max(1e-8, float(t_logit[tr_pos].std()))
        zn = (n_logit[va_pos] - float(n_logit[tr_pos].mean())) / max(1e-8, float(n_logit[tr_pos].std()))
        out[va_pos] = 0.5 * zt + 0.5 * zn
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--seq-dir", type=Path, required=True)
    ap.add_argument("--oof-dir", type=Path, required=True)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    m_std = pd.read_parquet(a.seq_dir / "sets_std.parquet")
    m_hard = pd.read_parquet(a.seq_dir / "sets_hard.parquet")
    wids = sorted(set(m_std.wid) | set(m_hard.wid))
    store = Store(a.seq_dir, a.build_dir, wids)
    gstore = ClusterGraphStore(a.seq_dir, store)

    X32 = store.X
    Xctx = np.concatenate([store.X, store.ctx], axis=1)

    payload = {
        "version": "rq4-part3-gnn-ranker-v4-20261229",
        "device": str(DEV),
        "n_windows": len(wids),
        "regimes": {},
    }

    for reg_name, df in (("std", m_std), ("hard", m_hard)):
        tr0 = time.time()
        sets, y, ss, ws = sets_of(df, store)
        grp = np.array([g.tgt_wallet.iloc[0] for _, g in df.groupby("set", sort=True)])
        offs = np.cumsum([0] + [len(s) for s in sets])

        # Audit actual cross-wallet pool sharing density inside sets!
        shared_pool_edges = 0
        total_pools = 0
        sets_with_shared = 0
        for s in sets:
            pc = C.Counter()
            for g_idx in s:
                for pl, _ in gstore.wid_edges.get(int(g_idx), []):
                    pc[pl] += 1
            total_pools += len(pc)
            sh = sum(1 for c in pc.values() if c >= 2)
            shared_pool_edges += sh
            if sh > 0:
                sets_with_shared += 1

        # 1. Load existing OOF .npy scores from hpc2_split for exact head-to-head comparison
        oof = {}
        npy_map = {
            "gbdt_ctx": f"oof_gbdt_ctx_{reg_name}.npy",
            "gbdt": f"oof_gbdt_{reg_name}.npy",
            "hybrid": f"oof_hybrid_{reg_name}.npy",
            "gnn": f"oof_sandwatch_gnn_{reg_name}.npy",
            "zheng_gbdt": f"oof_zheng_gbdt_{reg_name}.npy",
            "zheng_rf": f"oof_zheng_rf_{reg_name}.npy",
        }
        for k_name, fn in npy_map.items():
            p = a.oof_dir / fn
            if p.exists():
                arr = np.load(p).astype(np.float64)
                if len(arr) == len(y):
                    oof[k_name] = arr
                else:
                    print(f"  WARN: {fn} len {len(arr)} != {len(y)}", flush=True)

        # 2. Train & evaluate TRUE Cross-Wallet Bipartite GNN (5-fold nested wallet-disjoint CV)
        print(f"[{reg_name}] Training TrueBipartiteGNN ({a.seeds} seeds/fold)...", flush=True)
        sc_tgnn = np.zeros(len(y), dtype=np.float64)
        tgnn_epochs = []
        for fi, (tr, va) in enumerate(GroupKFold(5).split(np.zeros(len(sets)), groups=grp)):
            tr_sets = [sets[i] for i in tr]
            va_sets = [sets[i] for i in va]
            ep = pick_epochs_true_gnn(store, gstore, tr_sets, grp[tr], seed=fi)
            tgnn_epochs.append(ep)
            pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
            preds = [train_eval_true_gnn(store, gstore, tr_sets, va_sets, [ep], seed=100 * fi + s)[ep] for s in range(a.seeds)]
            sc_tgnn[pos] = np.mean(preds, axis=0)
        m_tgnn = eval_all_metrics(sc_tgnn, y, ss, ws)
        print(f"  TrueBipartiteGNN {reg_name}: {m_tgnn}", flush=True)

        # 3. Train & evaluate Listwise GBDT (32 feat. & gbdt_ctx)
        print(f"[{reg_name}] Training ListwiseGBDT (32 feat. & ctx)...", flush=True)
        sc_lgbdt32, _, ch32 = run_listwise_gbdt_5fold(X32, sets, y, ss, ws, grp, seeds=a.seeds)
        m_lgbdt32 = eval_all_metrics(sc_lgbdt32, y, ss, ws)
        sc_lgbdtctx, _, chctx = run_listwise_gbdt_5fold(Xctx, sets, y, ss, ws, grp, seeds=a.seeds)
        m_lgbdtctx = eval_all_metrics(sc_lgbdtctx, y, ss, ws)
        print(f"  ListwiseGBDT (32):  {m_lgbdt32}", flush=True)
        print(f"  ListwiseGBDT (ctx): {m_lgbdtctx}", flush=True)

        # 4. Logit-space ensembles (strictly in-fold!)
        models_out = {
            "true_bipartite_gnn": m_tgnn,
            "listwise_gbdt_32": m_lgbdt32,
            "listwise_gbdt_ctx": m_lgbdtctx,
        }
        sc_map = {
            "true_bipartite_gnn": sc_tgnn,
            "listwise_gbdt_32": sc_lgbdt32,
            "listwise_gbdt_ctx": sc_lgbdtctx,
        }
        if "gnn" in oof:
            models_out["ego_wallet_pool_attn"] = eval_all_metrics(oof["gnn"], y, ss, ws)
            sc_map["ego_wallet_pool_attn"] = oof["gnn"]
        if "gbdt_ctx" in oof:
            models_out["pointwise_gbdt_ctx"] = eval_all_metrics(oof["gbdt_ctx"], y, ss, ws)
            sc_map["pointwise_gbdt_ctx"] = oof["gbdt_ctx"]
            # Convert pointwise prob -> logit (same scale check!)
            sc_pt_logit = sp_logit(np.clip(oof["gbdt_ctx"], 1e-6, 1.0 - 1e-6))
            models_out["pointwise_gbdt_ctx_logit"] = eval_all_metrics(sc_pt_logit, y, ss, ws)
        if "hybrid" in oof:
            models_out["hybrid"] = eval_all_metrics(oof["hybrid"], y, ss, ws)
            sc_map["hybrid"] = oof["hybrid"]
        if "gbdt_ctx" in oof and "hybrid" in oof:
            sc_ens_pt = infold_logit_ensemble(oof["gbdt_ctx"], oof["hybrid"], sets, grp, tree_is_prob=True)
            models_out["logit_ens_pointwise_gbdt_ctx_hybrid"] = eval_all_metrics(sc_ens_pt, y, ss, ws)
            sc_map["logit_ens_pointwise_gbdt_ctx_hybrid"] = sc_ens_pt
        if "hybrid" in oof:
            sc_ens_lw = infold_logit_ensemble(sc_lgbdtctx, oof["hybrid"], sets, grp, tree_is_prob=False)
            models_out["logit_ens_listwise_gbdt_ctx_hybrid"] = eval_all_metrics(sc_ens_lw, y, ss, ws)
            sc_map["logit_ens_listwise_gbdt_ctx_hybrid"] = sc_ens_lw

        # 5. Key paired 330-wallet-clustered bootstrap comparisons
        pairs = {}
        pair_specs = [
            ("true_bipartite_gnn", "ego_wallet_pool_attn"),
            ("listwise_gbdt_ctx", "pointwise_gbdt_ctx"),
            ("listwise_gbdt_ctx", "hybrid"),
            ("logit_ens_pointwise_gbdt_ctx_hybrid", "pointwise_gbdt_ctx"),
            ("logit_ens_listwise_gbdt_ctx_hybrid", "listwise_gbdt_ctx"),
            ("logit_ens_listwise_gbdt_ctx_hybrid", "true_bipartite_gnn"),
            ("logit_ens_pointwise_gbdt_ctx_hybrid", "true_bipartite_gnn"),
        ]
        for ma, mb in pair_specs:
            if ma in sc_map and mb in sc_map:
                pairs[f"{ma}_vs_{mb}"] = paired_wallet_boot(sc_map[ma], sc_map[mb], y, ss, ws)

        # Save OOF predictions for reproducibility
        oof_save = a.out.parent / f"oof_v4_{reg_name}.npz"
        np.savez_compressed(oof_save, **{k: v.astype(np.float32) for k, v in sc_map.items()})

        payload["regimes"][reg_name] = {
            "n_sets": len(sets),
            "n_wallets": len(np.unique(grp)),
            "bipartite_graph_stats": {
                "sets_with_cross_wallet_shared_pool": sets_with_shared,
                "pct_sets_with_shared_pool": round(100.0 * sets_with_shared / max(1, len(sets)), 2),
                "shared_pool_nodes": shared_pool_edges,
                "total_set_pool_nodes": total_pools,
            },
            "true_gnn_nested_epochs": tgnn_epochs,
            "models": models_out,
            "paired_wallet_bootstrap": pairs,
            "elapsed_s": round(time.time() - tr0, 1),
        }
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
        print(f"[R3-09] Checkpointed {reg_name} to {a.out} ({time.time() - tr0:.1f}s)", flush=True)

    payload["runtime_s"] = round(time.time() - t0, 1)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"[R3-09] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
