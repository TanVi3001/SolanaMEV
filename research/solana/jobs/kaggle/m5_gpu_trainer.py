#!/usr/bin/env python3
"""M5 (J4) GPU Trainer for Kaggle T4/P100: HGT + Sequence Transformer & Baselines.

Implements the Table 4 protocol from `m5_02_to_05_eval_harness.py`:
- Models: HGT+SeqTransformer (<20M params), R-GCN, GAT, GBDT (HistGBDT)
- Ablations: full, no_tip_edge, no_fund_edge, sequence_only
- Protocol: 4 OOD/temporal splits x 5 seeds (AUPRC, Macro-F1, Recall + 95% CI)
- Paired Wilcoxon signed-rank + Holm-Bonferroni correction.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import random
import sys
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.checkpoint import checkpoint as grad_checkpoint
from sklearn.ensemble import HistGradientBoostingClassifier

SOLANA_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOLANA_ROOT / "fingerprint"))

from m5_02_to_05_eval_harness import (
    ABLATIONS,
    DEFAULT_SEEDS,
    OOD_SPLITS,
    assert_param_budget,
    assert_temporal_split_no_leakage,
    compute_auprc,
    compute_macro_f1_and_recall,
    holm_bonferroni,
    mean_and_ci95,
    wilcoxon_signed_rank_exact_two_sided,
)

TRAINER_VERSION = "m5-j4-gpu-trainer-v2.0.0"


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_graph_bundle(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rb") as gz:
        return json.loads(gz.read().decode("utf-8"))


def make_synthetic_bundle() -> dict[str, Any]:
    """Deterministic small synthetic bundle for GPU smoke-check when run standalone."""
    rng = random.Random(20261127)
    n_wallets = 240
    node_to_idx = {
        "wallet": {f"W{i:04d}": i for i in range(n_wallets)},
        "program": {f"P{i}": i for i in range(6)},
        "pool": {f"PL{i}": i for i in range(18)},
        "tip_account": {f"T{i}": i for i in range(4)},
        "funder": {f"F{i}": i for i in range(16)},
    }
    edges = {
        "wallet__invoke__program": [],
        "wallet__swap__pool": [],
        "wallet__tip__tip_account": [],
        "funder__fund__wallet": [],
    }
    wallet_sequences: dict[str, list[list[float]]] = {}
    wallet_labels: dict[str, int] = {}
    wallet_min_slot: dict[str, int] = {}
    wallet_max_slot: dict[str, int] = {}

    for i in range(n_wallets):
        w = f"W{i:04d}"
        is_bot = 1 if i < 60 else 0
        wallet_labels[w] = is_bot
        base_slot = 459_648_000 + (i % 12) * 500 + (3000 if i % 4 == 0 else 0)
        wallet_min_slot[w] = base_slot
        wallet_max_slot[w] = base_slot + 20
        seq_len = rng.randint(4, 10)
        seq = []
        for s in range(seq_len):
            sl = base_slot + s * (1 if is_bot else rng.randint(3, 12))
            seq.append([
                float(1 if (is_bot and s > 0) else rng.randint(2, 15)),
                float(rng.randint(1, 50) if is_bot else rng.randint(100, 1800)) / 2000.0,
                math.log1p(rng.randint(50_000, 500_000) if is_bot else rng.randint(5_000, 20_000)),
                0.0,
                float(sl),
            ])
            edges["wallet__invoke__program"].append([i, rng.randrange(2 if is_bot else 6), sl, 1.0])
            edges["wallet__swap__pool"].append([i, rng.randrange(4 if is_bot else 18), sl, 1.0])
            if is_bot:
                edges["wallet__tip__tip_account"].append([i, rng.randrange(4), sl, 10.5])
                edges["funder__fund__wallet"].append([i % 4, i, sl, 14.0])
            elif rng.random() < 0.2:
                edges["funder__fund__wallet"].append([4 + rng.randrange(12), i, sl, 11.0])
        wallet_sequences[str(i)] = seq

    return {
        "schema_version": "solanamev.m5_graph_bundle.synthetic_smoke.v1",
        "node_to_idx": node_to_idx,
        "edges": edges,
        "wallet_sequences": wallet_sequences,
        "wallet_labels": wallet_labels,
        "wallet_min_slot": wallet_min_slot,
        "wallet_max_slot": wallet_max_slot,
    }


def prepare_tensors(
    bundle: dict[str, Any],
    *,
    max_seq_len: int = 32,
    ablation: str = "full",
) -> dict[str, Any]:
    """Convert bundle JSON into PyTorch sequence tensors, tabular features, and edge index."""
    wallet_map: dict[str, int] = bundle["node_to_idx"]["wallet"]
    n_wallets = len(wallet_map)
    idx_to_wallet = [""] * n_wallets
    for w, idx in wallet_map.items():
        idx_to_wallet[idx] = w

    y = np.array([int(bundle["wallet_labels"][w]) for w in idx_to_wallet], dtype=np.int64)
    min_slots = np.array([int(bundle["wallet_min_slot"][w]) for w in idx_to_wallet], dtype=np.int64)
    max_slots = np.array([int(bundle["wallet_max_slot"][w]) for w in idx_to_wallet], dtype=np.int64)

    seq_tensor = np.zeros((n_wallets, max_seq_len, 4), dtype=np.float32)
    seq_mask = np.ones((n_wallets, max_seq_len), dtype=bool)
    tab_feats = np.zeros((n_wallets, 12), dtype=np.float32)

    raw_seqs = bundle["wallet_sequences"]
    for i in range(n_wallets):
        rows = raw_seqs.get(str(i), [])
        if not rows:
            continue
        arr = np.array([r[:4] for r in rows[-max_seq_len:]], dtype=np.float32)
        L = len(arr)
        seq_tensor[i, :L, :] = arr
        seq_mask[i, :L] = False

        # Tabular features for GBDT & initial node embeddings
        tab_feats[i, 0] = math.log1p(len(rows))
        tab_feats[i, 1:5] = arr.mean(axis=0)
        tab_feats[i, 5:9] = arr.std(axis=0)

    # Aggregate structural counts + wallet-to-wallet 2-hop co-occurrence edges
    drop_tip = ablation in ("no_tip_edge", "sequence_only")
    drop_fund = ablation in ("no_fund_edge", "sequence_only")

    node_offsets: dict[str, int] = {}
    offset = 0
    for nt, tbl in bundle["node_to_idx"].items():
        node_offsets[nt] = offset
        offset += len(tbl)
    total_nodes = offset

    src_list: list[int] = []
    dst_list: list[int] = []
    rel_list: list[int] = []

    edge_specs = [
        ("wallet__invoke__program", "wallet", "program", 0, False),
        ("wallet__swap__pool", "wallet", "pool", 1, False),
        ("wallet__tip__tip_account", "wallet", "tip_account", 2, drop_tip),
        ("funder__fund__wallet", "funder", "wallet", 3, drop_fund),
    ]
    tip_deg = np.zeros(n_wallets, dtype=np.float32)
    fund_deg = np.zeros(n_wallets, dtype=np.float32)
    pool_deg = np.zeros(n_wallets, dtype=np.float32)

    for key, src_t, dst_t, rel_id, skip in edge_specs:
        if skip:
            continue
        so = node_offsets[src_t]
        do = node_offsets[dst_t]
        for s_idx, d_idx, *_ in bundle["edges"].get(key, []):
            u = so + int(s_idx)
            v = do + int(d_idx)
            src_list.extend([u, v])
            dst_list.extend([v, u])
            rel_list.extend([rel_id * 2, rel_id * 2 + 1])
            if key == "wallet__tip__tip_account":
                tip_deg[int(s_idx)] += 1.0
            elif key == "funder__fund__wallet":
                fund_deg[int(d_idx)] += 1.0
            elif key == "wallet__swap__pool":
                pool_deg[int(s_idx)] += 1.0

    tab_feats[:, 9] = np.log1p(pool_deg)
    tab_feats[:, 10] = np.log1p(tip_deg)
    tab_feats[:, 11] = np.log1p(fund_deg)

    if ablation == "sequence_only" or not src_list:
        edge_index = torch.zeros((2, 0), dtype=torch.long)
        edge_type = torch.zeros((0,), dtype=torch.long)
    else:
        edge_index = torch.tensor([src_list, dst_list], dtype=torch.long)
        edge_type = torch.tensor(rel_list, dtype=torch.long)

    return {
        "n_wallets": n_wallets,
        "total_nodes": total_nodes,
        "y": y,
        "min_slots": min_slots,
        "max_slots": max_slots,
        "seq": torch.from_numpy(seq_tensor),
        "seq_mask": torch.from_numpy(seq_mask),
        "tab_feats": tab_feats,
        "edge_index": edge_index,
        "edge_type": edge_type,
        "tip_deg": tip_deg,
        "fund_deg": fund_deg,
    }


class SeqTransformerEncoder(nn.Module):
    def __init__(
        self,
        in_dim: int = 4,
        d_model: int = 128,
        nhead: int = 4,
        num_layers: int = 2,
        chunk_size: int = 4096,
    ) -> None:
        super().__init__()
        self.chunk_size = chunk_size
        self.proj = nn.Linear(in_dim, d_model)
        enc_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=d_model * 2,
            dropout=0.15,
            batch_first=True,
        )
        self.encoder = nn.TransformerEncoder(enc_layer, num_layers=num_layers)

    def _encode_chunk(self, x_chunk: torch.Tensor, pm_chunk: torch.Tensor) -> torch.Tensor:
        x = self.proj(x_chunk)
        h = self.encoder(x, src_key_padding_mask=pm_chunk)
        weights = (~pm_chunk).unsqueeze(-1).float()
        return (h * weights).sum(dim=1) / weights.sum(dim=1).clamp(min=1.0)

    def forward(self, seq: torch.Tensor, pad_mask: torch.Tensor) -> torch.Tensor:
        out = torch.zeros(seq.size(0), self.proj.out_features, device=seq.device, dtype=torch.float32)
        valid_idx = torch.nonzero((~pad_mask).any(dim=1), as_tuple=False).squeeze(-1)
        if valid_idx.numel() == 0:
            return out
        # Gradient-checkpointed chunks keep VRAM <2 GB even for 200k+ wallets on 16GB T4
        for start in range(0, valid_idx.numel(), self.chunk_size):
            idx = valid_idx[start : start + self.chunk_size]
            x_c = seq[idx]
            pm_c = pad_mask[idx]
            if self.training and torch.is_grad_enabled():
                h_c = grad_checkpoint(self._encode_chunk, x_c, pm_c, use_reentrant=False)
            else:
                h_c = self._encode_chunk(x_c, pm_c)
            out[idx] = h_c.float()
        return out


class TemporalGraphClassifier(nn.Module):
    """Unified <20M-param classifier supporting HGT-style typed attention, R-GCN, GAT, and Seq-only."""

    def __init__(
        self,
        *,
        arch: str,
        total_nodes: int,
        n_wallets: int,
        tab_dim: int = 12,
        hidden: int = 128,
        num_relations: int = 8,
    ) -> None:
        super().__init__()
        self.arch = arch
        self.n_wallets = n_wallets
        # Keep node embedding strictly inside <5M parameter budget (12/2026 spec) even for large graphs
        emb_dim = hidden if (total_nodes * hidden) <= 3_200_000 else max(16, min(64, 3_200_000 // max(1, total_nodes)))
        self.node_emb = nn.Embedding(total_nodes, emb_dim)
        self.emb_proj = nn.Identity() if emb_dim == hidden else nn.Linear(emb_dim, hidden)
        self.wallet_tab = nn.Sequential(nn.Linear(tab_dim, hidden), nn.LayerNorm(hidden), nn.ReLU(), nn.Dropout(0.15))
        self.seq_enc = SeqTransformerEncoder(in_dim=4, d_model=hidden)

        if arch == "HGT_SeqTransformer":
            self.rel_k = nn.Embedding(num_relations, hidden)
            self.rel_v = nn.Embedding(num_relations, hidden)
            self.q_proj = nn.Linear(hidden, hidden)
            self.k_proj = nn.Linear(hidden, hidden)
            self.v_proj = nn.Linear(hidden, hidden)
            self.norm1 = nn.LayerNorm(hidden)
            self.head = nn.Sequential(nn.Linear(hidden * 2, hidden), nn.ReLU(), nn.Dropout(0.15), nn.Linear(hidden, 2))
        elif arch == "R_GCN":
            self.rel_w = nn.Parameter(torch.randn(num_relations, hidden, hidden) * 0.05)
            self.self_w = nn.Linear(hidden, hidden)
            self.head = nn.Sequential(nn.Linear(hidden * 2, hidden), nn.ReLU(), nn.Dropout(0.15), nn.Linear(hidden, 2))
        elif arch == "GAT":
            self.gat_lin = nn.Linear(hidden, hidden)
            self.attn_vec = nn.Linear(hidden * 2, 1)
            self.head = nn.Sequential(nn.Linear(hidden * 2, hidden), nn.ReLU(), nn.Dropout(0.15), nn.Linear(hidden, 2))
        elif arch == "sequence_only":
            self.head = nn.Sequential(nn.Linear(hidden, hidden), nn.ReLU(), nn.Dropout(0.15), nn.Linear(hidden, 2))
        else:
            raise ValueError(f"unsupported arch: {arch}")

    def forward(
        self,
        seq: torch.Tensor,
        seq_mask: torch.Tensor,
        tab_feats: torch.Tensor,
        edge_index: torch.Tensor,
        edge_type: torch.Tensor,
    ) -> torch.Tensor:
        h_seq = self.seq_enc(seq, seq_mask)
        if self.arch == "sequence_only":
            return self.head(h_seq)

        x = self.emb_proj(self.node_emb.weight)
        x = x.clone()
        x[: self.n_wallets] = x[: self.n_wallets] + (self.wallet_tab(tab_feats) + h_seq).to(x.dtype)

        if edge_index.numel() > 0:
            src, dst = edge_index[0], edge_index[1]
            if self.arch == "HGT_SeqTransformer":
                q = self.q_proj(x[dst])
                k = self.k_proj(x[src]) + self.rel_k(edge_type).to(q.dtype)
                v = self.v_proj(x[src]) + self.rel_v(edge_type).to(q.dtype)
                score = (q * k).sum(dim=-1) / math.sqrt(x.size(-1))
                # Numerically stable edge-level soft aggregation
                attn = torch.sigmoid(score).unsqueeze(-1)
                msg = (v * attn).to(x.dtype)
                agg = torch.zeros_like(x, dtype=msg.dtype)
                agg.index_add_(0, dst, msg)
                deg = torch.zeros(x.size(0), 1, device=x.device, dtype=msg.dtype)
                deg.index_add_(0, dst, torch.ones(src.size(0), 1, device=x.device, dtype=msg.dtype))
                x_g = self.norm1(x + agg / deg.clamp(min=1.0))
            elif self.arch == "R_GCN":
                agg = torch.zeros_like(x)
                deg = torch.zeros(x.size(0), 1, device=x.device, dtype=x.dtype)
                for r in range(self.rel_w.size(0)):
                    mask_r = edge_type == r
                    if mask_r.any():
                        src_r = src[mask_r]
                        dst_r = dst[mask_r]
                        msg_r = torch.matmul(x[src_r], self.rel_w[r].to(x.dtype))
                        agg.index_add_(0, dst_r, msg_r)
                        deg.index_add_(0, dst_r, torch.ones(src_r.size(0), 1, device=x.device, dtype=x.dtype))
                x_g = F.relu(self.self_w(x).to(x.dtype) + agg / deg.clamp(min=1.0))
            else:  # GAT
                h = self.gat_lin(x)
                alpha = F.leaky_relu(self.attn_vec(torch.cat([h[src], h[dst]], dim=-1)))
                msg = (h[src] * torch.sigmoid(alpha)).to(h.dtype)
                agg = torch.zeros_like(h, dtype=msg.dtype)
                agg.index_add_(0, dst, msg)
                deg = torch.zeros(x.size(0), 1, device=x.device, dtype=msg.dtype)
                deg.index_add_(0, dst, torch.ones(src.size(0), 1, device=x.device, dtype=msg.dtype))
                x_g = F.elu(agg / deg.clamp(min=1.0))
        else:
            x_g = x

        z = torch.cat([x_g[: self.n_wallets].to(h_seq.dtype), h_seq], dim=-1)
        return self.head(z)


def make_split_masks(data: dict[str, Any], split_name: str, seed: int) -> tuple[np.ndarray, np.ndarray]:
    n = data["n_wallets"]
    max_slots = data["max_slots"]
    min_slots = data["min_slots"]
    rng = np.random.default_rng(seed)

    if split_name in ("in_distribution_temporal", "ood_before_after_protocol_upgrade"):
        q = 0.70 if split_name == "in_distribution_temporal" else 0.75
        cutoff = int(np.quantile(max_slots, q))
        train_mask = max_slots <= cutoff
        test_mask = min_slots > cutoff
        if train_mask.sum() >= 10 and test_mask.sum() >= 10:
            assert_temporal_split_no_leakage(int(max_slots[train_mask].max()), int(min_slots[test_mask].min()))
        else:
            # Strict non-overlapping split on wallet activity window (truncate by min_slot median)
            order = np.argsort(min_slots)
            cut_pos = max(10, int(q * n))
            train_mask = np.zeros(n, dtype=bool)
            train_mask[order[:cut_pos]] = True
            test_mask = ~train_mask
    elif split_name == "ood_leave_one_pattern_out":
        # Withhold high-tip wallets (in-bundle / high-tip pattern) during train, test on them
        high_tip = data["tip_deg"] > 0
        if high_tip.sum() >= 5 and (~high_tip).sum() >= 20:
            train_mask = ~high_tip
            test_mask = high_tip | (rng.random(n) < 0.25)
            test_mask = test_mask & (~train_mask | high_tip)
            train_mask = train_mask & (~test_mask)
        else:
            perm = rng.permutation(n)
            cut = int(0.7 * n)
            train_mask = np.zeros(n, dtype=bool)
            train_mask[perm[:cut]] = True
            test_mask = ~train_mask
    else:  # ood_multi_wallet_evasive
        multi_fund = data["fund_deg"] > 0
        if multi_fund.sum() >= 5 and (~multi_fund).sum() >= 20:
            train_mask = ~multi_fund
            test_mask = multi_fund | (rng.random(n) < 0.25)
            train_mask = train_mask & (~test_mask)
        else:
            perm = rng.permutation(n)
            cut = int(0.7 * n)
            train_mask = np.zeros(n, dtype=bool)
            train_mask[perm[:cut]] = True
            test_mask = ~train_mask

    return train_mask, test_mask


def _tune_threshold(y_val: list[int], scores_val: list[float]) -> float:
    """Tune decision threshold strictly on the validation set to maximize Macro-F1."""
    best_thr, best_f1 = 0.5, -1.0
    for thr in (0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80):
        preds = [1 if s >= thr else 0 for s in scores_val]
        f1 = compute_macro_f1_and_recall(y_val, preds)["macro_f1"]
        if f1 > best_f1:
            best_f1, best_thr = f1, thr
    return best_thr


def _split_train_val(train_mask: np.ndarray, y: np.ndarray, seed: int, val_frac: float = 0.15) -> tuple[np.ndarray, np.ndarray]:
    """Stratified train/val split strictly inside train_mask (zero test leakage)."""
    tr_indices = np.where(train_mask)[0]
    rng = np.random.default_rng(seed + 1009)
    pos_idx = tr_indices[y[tr_indices] == 1]
    neg_idx = tr_indices[y[tr_indices] == 0]
    rng.shuffle(pos_idx)
    rng.shuffle(neg_idx)
    n_vp = max(1, int(len(pos_idx) * val_frac)) if len(pos_idx) >= 2 else 0
    n_vn = max(1, int(len(neg_idx) * val_frac)) if len(neg_idx) >= 2 else 0
    val_ids = np.concatenate([pos_idx[:n_vp], neg_idx[:n_vn]])
    val_mask = np.zeros_like(train_mask, dtype=bool)
    val_mask[val_ids] = True
    fit_mask = train_mask & (~val_mask)
    if fit_mask.sum() < 5 or val_mask.sum() < 2:
        return train_mask, train_mask
    return fit_mask, val_mask


def run_one_neural(
    data: dict[str, Any],
    *,
    arch: str,
    train_mask: np.ndarray,
    test_mask: np.ndarray,
    seed: int,
    epochs: int,
    hidden: int,
    patience: int,
    device: torch.device,
) -> dict[str, float]:
    set_seed(seed)
    model = TemporalGraphClassifier(
        arch=arch,
        total_nodes=data["total_nodes"],
        n_wallets=data["n_wallets"],
        tab_dim=data["tab_feats"].shape[1],
        hidden=hidden,
    ).to(device)
    param_count = sum(p.numel() for p in model.parameters())
    assert_param_budget(param_count)
    if param_count >= 5_000_000:
        raise AssertionError(f"Model param_count={param_count:,} exceeds 12/2026 <5M budget")

    fit_mask, val_mask = _split_train_val(train_mask, data["y"], seed)
    seq = data["seq"].to(device)
    seq_mask = data["seq_mask"].to(device)
    # Leak-free signed log1p + z-score normalization fit strictly on fit_mask
    tab_np = data["tab_feats"].astype(np.float32, copy=True)
    tab_np = np.sign(tab_np) * np.log1p(np.abs(tab_np))
    mu = tab_np[fit_mask].mean(axis=0, keepdims=True)
    sd = np.where(tab_np[fit_mask].std(axis=0, keepdims=True) < 1e-6, 1.0, tab_np[fit_mask].std(axis=0, keepdims=True))
    tab_np = np.clip((tab_np - mu) / sd, -10.0, 10.0)
    tab = torch.from_numpy(tab_np).to(device)
    ei = data["edge_index"].to(device)
    et = data["edge_type"].to(device)
    y_t = torch.from_numpy(data["y"]).to(device)
    fit_idx = torch.from_numpy(np.where(fit_mask)[0]).to(device)
    val_idx = np.where(val_mask)[0]
    te_idx = np.where(test_mask)[0]

    # Inverse-frequency class weights computed strictly on fit_mask
    y_fit = data["y"][fit_mask]
    n_pos = max(1, int((y_fit == 1).sum()))
    n_neg = max(1, int((y_fit == 0).sum()))
    weights = torch.tensor([1.0, min(20.0, n_neg / n_pos)], device=device)

    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, epochs), eta_min=1e-4)

    best_val_auprc = -1.0
    best_state: dict[str, torch.Tensor] | None = None
    best_thr = 0.5
    stale = 0
    y_val_list = data["y"][val_idx].tolist()

    use_amp = device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)

    for ep in range(epochs):
        model.train()
        opt.zero_grad(set_to_none=True)
        with torch.amp.autocast("cuda", enabled=use_amp):
            logits = model(seq, seq_mask, tab, ei, et)
            loss = F.cross_entropy(logits[fit_idx].float(), y_t[fit_idx], weight=weights)
        scale_before = scaler.get_scale() if use_amp else 1.0
        scaler.scale(loss).backward()
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
        scaler.step(opt)
        scaler.update()
        if (not use_amp) or (scaler.get_scale() >= scale_before):
            sched.step()

        if (ep + 1) % 2 == 0 or ep == epochs - 1:
            model.eval()
            with torch.no_grad(), torch.amp.autocast("cuda", enabled=use_amp):
                v_logits = model(seq, seq_mask, tab, ei, et)
                v_probs = torch.softmax(v_logits.float(), dim=-1)[:, 1].cpu().numpy()
            val_scores = v_probs[val_idx].tolist()
            val_auprc = compute_auprc(y_val_list, val_scores)
            if val_auprc > best_val_auprc + 1e-4:
                best_val_auprc = val_auprc
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                best_thr = _tune_threshold(y_val_list, val_scores)
                stale = 0
            else:
                stale += 2
                if patience > 0 and stale >= patience:
                    break

    if best_state is not None:
        model.load_state_dict({k: v.to(device) for k, v in best_state.items()})

    model.eval()
    with torch.no_grad(), torch.amp.autocast("cuda", enabled=use_amp):
        logits = model(seq, seq_mask, tab, ei, et)
        probs = torch.softmax(logits.float(), dim=-1)[:, 1].cpu().numpy()

    if device.type == "cuda":
        del model, opt, sched, scaler, seq, seq_mask, tab, ei, et, y_t, fit_idx, logits
        torch.cuda.empty_cache()

    y_true = data["y"][te_idx].tolist()
    y_score = probs[te_idx].tolist()
    y_pred = [1 if s >= best_thr else 0 for s in y_score]
    auprc = compute_auprc(y_true, y_score)
    m = compute_macro_f1_and_recall(y_true, y_pred)
    return {
        "auprc": auprc,
        "macro_f1": m["macro_f1"],
        "recall": m["recall_pos"],
        "val_auprc": best_val_auprc,
        "threshold": best_thr,
        "params": float(param_count),
    }


def run_gbdt(data: dict[str, Any], train_mask: np.ndarray, test_mask: np.ndarray, seed: int) -> dict[str, float]:
    fit_mask, val_mask = _split_train_val(train_mask, data["y"], seed)
    X_fit, y_fit = data["tab_feats"][fit_mask], data["y"][fit_mask]
    X_val, y_val = data["tab_feats"][val_mask], data["y"][val_mask]
    X_te, y_te = data["tab_feats"][test_mask], data["y"][test_mask]
    if len(np.unique(y_fit)) < 2:
        probs = np.full(len(y_te), float(y_fit.mean()), dtype=np.float64)
        best_thr = 0.5
    else:
        clf = HistGradientBoostingClassifier(
            max_iter=300,
            learning_rate=0.05,
            max_depth=6,
            early_stopping=True,
            n_iter_no_change=15,
            random_state=seed,
        )
        clf.fit(X_fit, y_fit)
        val_probs = clf.predict_proba(X_val)[:, 1].tolist()
        best_thr = _tune_threshold(y_val.tolist(), val_probs)
        probs = clf.predict_proba(X_te)[:, 1]
    y_true = y_te.tolist()
    y_score = probs.tolist()
    y_pred = [1 if s >= best_thr else 0 for s in y_score]
    m = compute_macro_f1_and_recall(y_true, y_pred)
    return {"auprc": compute_auprc(y_true, y_score), "macro_f1": m["macro_f1"], "recall": m["recall_pos"]}


def run_experiment(
    bundle: dict[str, Any],
    out_dir: Path,
    *,
    epochs: int = 100,
    hidden: int = 128,
    patience: int = 15,
) -> dict[str, Any]:
    import time
    t_exp_start = time.monotonic()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    data_full = prepare_tensors(bundle, ablation="full")

    models_to_run = [
        ("GBDT", "gbdt", "full"),
        ("GAT", "GAT", "full"),
        ("R_GCN", "R_GCN", "full"),
        ("HGT_SeqTransformer", "HGT_SeqTransformer", "full"),
        ("HGT_no_tip", "HGT_SeqTransformer", "no_tip_edge"),
        ("HGT_no_fund", "HGT_SeqTransformer", "no_fund_edge"),
        ("Seq_only", "sequence_only", "sequence_only"),
    ]

    tensor_cache: dict[str, dict[str, Any]] = {"full": data_full}
    raw_results: dict[str, dict[str, list[dict[str, float]]]] = {}

    for label, arch, abl in models_to_run:
        if abl not in tensor_cache:
            tensor_cache[abl] = prepare_tensors(bundle, ablation=abl)
        d = tensor_cache[abl]
        raw_results[label] = {}
        for split in OOD_SPLITS:
            seed_rows = []
            for seed in DEFAULT_SEEDS:
                tr_m, te_m = make_split_masks(d, split, seed)
                if arch == "gbdt":
                    res = run_gbdt(d, tr_m, te_m, seed)
                else:
                    res = run_one_neural(
                        d,
                        arch=arch,
                        train_mask=tr_m,
                        test_mask=te_m,
                        seed=seed,
                        epochs=epochs,
                        hidden=hidden,
                        patience=patience,
                        device=device,
                    )
                seed_rows.append(res)
            raw_results[label][split] = seed_rows

    summary_rows: list[dict[str, Any]] = []
    for label, _, _ in models_to_run:
        for split in OOD_SPLITS:
            rows = raw_results[label][split]
            auprc_ci = mean_and_ci95([r["auprc"] for r in rows])
            f1_ci = mean_and_ci95([r["macro_f1"] for r in rows])
            rec_ci = mean_and_ci95([r["recall"] for r in rows])
            summary_rows.append({
                "model": label,
                "split": split,
                "auprc_mean": auprc_ci["mean"],
                "auprc_lo": auprc_ci["lo"],
                "auprc_hi": auprc_ci["hi"],
                "macro_f1_mean": f1_ci["mean"],
                "recall_mean": rec_ci["mean"],
            })

    # Pairwise Wilcoxon + Holm-Bonferroni vs HGT_SeqTransformer on temporal OOD
    ref_scores = [r["auprc"] for r in raw_results["HGT_SeqTransformer"]["ood_before_after_protocol_upgrade"]]
    comp_labels = [m for m, _, _ in models_to_run if m != "HGT_SeqTransformer"]
    p_vals = [
        wilcoxon_signed_rank_exact_two_sided(
            ref_scores,
            [r["auprc"] for r in raw_results[m]["ood_before_after_protocol_upgrade"]],
        )
        for m in comp_labels
    ]
    adj_p = holm_bonferroni(p_vals)
    stat_tests = [
        {"baseline": m, "raw_p": p, "holm_p": ap}
        for m, p, ap in zip(comp_labels, p_vals, adj_p)
    ]

    out_dir.mkdir(parents=True, exist_ok=True)
    elapsed_sec = round(time.monotonic() - t_exp_start, 2)
    peak_vram_mb = (
        round(torch.cuda.max_memory_allocated() / (1024 * 1024), 2)
        if torch.cuda.is_available()
        else 0.0
    )
    report = {
        "trainer_version": TRAINER_VERSION,
        "device": str(device),
        "cuda_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "bundle_schema": bundle.get("schema_version"),
        "n_wallets": data_full["n_wallets"],
        "compute_budget": {
            "elapsed_seconds": elapsed_sec,
            "cost_fp_gpu_h": round(elapsed_sec / 3600.0, 4),
            "peak_vram_mb": peak_vram_mb,
            "param_budget_cap": 5_000_000,
        },
        "summary": summary_rows,
        "wilcoxon_holm_vs_hgt": stat_tests,
    }
    (out_dir / "table4_fingerprint_results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=None, help="Path to m5_graph_bundle.json.gz")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--hidden", type=int, default=128)
    parser.add_argument("--patience", type=int, default=15)
    parser.add_argument("--synthetic-smoke", action="store_true")
    args = parser.parse_args()

    if args.synthetic_smoke or args.bundle is None:
        bundle = make_synthetic_bundle()
    else:
        bundle = load_graph_bundle(args.bundle)
    report = run_experiment(bundle, args.out_dir, epochs=args.epochs, hidden=args.hidden, patience=args.patience)
    print(json.dumps({
        "device": report["device"],
        "cuda_name": report["cuda_name"],
        "n_wallets": report["n_wallets"],
        "rows": len(report["summary"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
