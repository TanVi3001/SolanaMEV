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

TRAINER_VERSION = "m5-j4-gpu-trainer-v3.2.0"
# v3.2.0 adds --struct-init and --lr. Defaults (struct_init="id", lr=3e-3) reproduce v3.1.0 exactly.
#   id       : one free ID embedding per non-wallet node (v3.1.0). Nodes that first appear after the
#              temporal cutoff keep their random initialisation, so test wallets receive untrained input.
#   shared   : one embedding per node type (program, pool, ...); fully inductive.
#   type_id0 : type embedding plus a zero-initialised ID residual with row dropout during training, so
#              nodes never seen in training fall back to the type embedding.
STRUCT_INIT_CHOICES = ("id", "shared", "type_id0")
# v3.2.0 also adds --val-mode. "random" (default, = v3.1.0): stratified 15% of the training wallets.
# "temporal": on the two temporal splits the validation set mirrors the test construction inside the
# training period (fit = wallets whose last slot <= the 85th percentile of training last slots,
# val = training wallets whose first slot is after that cut); pattern splits keep the random split.
VAL_MODE_CHOICES = ("random", "temporal")
TEMPORAL_SPLITS = ("in_distribution_temporal", "ood_before_after_protocol_upgrade")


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
    seq_lens = np.zeros(n_wallets, dtype=np.float32)
    tab_feats = np.zeros((n_wallets, 12), dtype=np.float32)

    raw_seqs = bundle["wallet_sequences"]
    for i in range(n_wallets):
        rows = raw_seqs.get(str(i), [])
        if not rows:
            continue
        seq_lens[i] = float(len(rows))
        arr = np.array([r[:4] for r in rows[-max_seq_len:]], dtype=np.float32)
        L = len(arr)
        seq_tensor[i, :L, :] = arr
        seq_mask[i, :L] = False

        # Tabular features for GBDT & inductive wallet initialization
        tab_feats[i, 0] = math.log1p(len(rows))
        tab_feats[i, 1:5] = arr.mean(axis=0)
        tab_feats[i, 5:9] = arr.std(axis=0)

    drop_pool = ablation in ("no_pool_edge", "sequence_only")
    drop_tip = ablation in ("no_tip_edge", "sequence_only")
    drop_fund = ablation in ("no_fund_edge", "sequence_only")

    node_offsets: dict[str, int] = {}
    offset = 0
    for nt, tbl in bundle["node_to_idx"].items():
        node_offsets[nt] = offset
        offset += len(tbl)
    total_nodes = offset
    assert node_offsets.get("wallet", -1) == 0, "wallet nodes must occupy prefix [0, n_wallets)"

    src_list: list[int] = []
    dst_list: list[int] = []
    rel_list: list[int] = []

    edge_specs = [
        ("wallet__invoke__program", "wallet", "program", 0, False),
        ("wallet__swap__pool", "wallet", "pool", 1, drop_pool),
        ("wallet__tip__tip_account", "wallet", "tip_account", 2, drop_tip),
        ("funder__fund__wallet", "funder", "wallet", 3, drop_fund),
    ]
    tip_deg = np.zeros(n_wallets, dtype=np.float32)
    fund_deg = np.zeros(n_wallets, dtype=np.float32)
    pool_deg = np.zeros(n_wallets, dtype=np.float32)
    edge_counts: dict[str, int] = {}

    # Always count degrees across all edge types so splits remain identical across ablations
    for key, src_t, dst_t, rel_id, skip in edge_specs:
        so = node_offsets[src_t]
        do = node_offsets[dst_t]
        raw_edges = bundle["edges"].get(key, [])
        edge_counts[key] = len(raw_edges)
        for s_idx, d_idx, *_ in raw_edges:
            if not skip:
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

    struct_type = np.zeros(max(1, total_nodes - n_wallets), dtype=np.int64)
    type_names = [nt for nt in bundle["node_to_idx"] if nt != "wallet"]
    for t_i, nt in enumerate(type_names):
        lo = node_offsets[nt] - n_wallets
        struct_type[lo : lo + len(bundle["node_to_idx"][nt])] = t_i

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
        "seq_lens": seq_lens,
        "tab_feats": tab_feats,
        "edge_index": edge_index,
        "edge_type": edge_type,
        "pool_deg": pool_deg,
        "tip_deg": tip_deg,
        "fund_deg": fund_deg,
        "struct_type": torch.from_numpy(struct_type),
        "n_struct_types": max(1, len(type_names)),
        "n_pool_edges": edge_counts.get("wallet__swap__pool", 0),
        "n_tip_edges": edge_counts.get("wallet__tip__tip_account", 0),
        "n_fund_edges": edge_counts.get("funder__fund__wallet", 0),
    }


class SeqTransformerEncoder(nn.Module):
    def __init__(
        self,
        in_dim: int = 4,
        d_model: int = 128,
        nhead: int = 4,
        num_layers: int = 2,
        max_seq_len: int = 32,
        chunk_size: int = 16384,
    ) -> None:
        super().__init__()
        self.chunk_size = chunk_size
        self.proj = nn.Linear(in_dim, d_model)
        self.pos_emb = nn.Parameter(torch.randn(1, max_seq_len, d_model) * 0.02)
        enc_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=d_model * 2,
            dropout=0.15,
            batch_first=True,
        )
        self.encoder = nn.TransformerEncoder(enc_layer, num_layers=num_layers)

    def _encode_chunk(self, x_chunk: torch.Tensor, pm_chunk: torch.Tensor) -> torch.Tensor:
        L = x_chunk.size(1)
        proj_x = self.proj(x_chunk)
        x = proj_x + self.pos_emb[:, :L, :].to(proj_x.dtype)
        h = self.encoder(x, src_key_padding_mask=pm_chunk)
        weights = (~pm_chunk).unsqueeze(-1).float()
        return (h.float() * weights).sum(dim=1) / weights.sum(dim=1).clamp(min=1.0)

    def forward(self, seq: torch.Tensor, pad_mask: torch.Tensor) -> torch.Tensor:
        out = torch.zeros(seq.size(0), self.proj.out_features, device=seq.device, dtype=torch.float32)
        valid_idx = torch.nonzero((~pad_mask).any(dim=1), as_tuple=False).squeeze(-1)
        if valid_idx.numel() == 0:
            return out
        # Gradient-checkpointed chunks keep VRAM low even for 200k+ wallets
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


class HGTLayer(nn.Module):
    def __init__(self, hidden: int, num_relations: int, dropout: float = 0.15) -> None:
        super().__init__()
        self.rel_k = nn.Embedding(num_relations, hidden)
        self.rel_v = nn.Embedding(num_relations, hidden)
        self.q_proj = nn.Linear(hidden, hidden)
        self.k_proj = nn.Linear(hidden, hidden)
        self.v_proj = nn.Linear(hidden, hidden)
        self.out_proj = nn.Linear(hidden, hidden)
        self.norm = nn.LayerNorm(hidden)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor, edge_type: torch.Tensor) -> torch.Tensor:
        if edge_index.numel() == 0:
            return x
        src, dst = edge_index[0], edge_index[1]
        q = self.q_proj(x[dst])
        k = self.k_proj(x[src]) + self.rel_k(edge_type).to(q.dtype)
        v = self.v_proj(x[src]) + self.rel_v(edge_type).to(q.dtype)
        score = (q * k).sum(dim=-1) / math.sqrt(x.size(-1))
        attn = torch.sigmoid(score).unsqueeze(-1)
        msg = (v * attn).float()
        agg = torch.zeros_like(x, dtype=torch.float32)
        agg.index_add_(0, dst, msg)
        deg = torch.zeros(x.size(0), 1, device=x.device, dtype=torch.float32)
        deg.index_add_(0, dst, torch.ones(src.size(0), 1, device=x.device, dtype=torch.float32))
        return self.norm(x.float() + self.drop(self.out_proj((agg / deg.clamp(min=1.0)).to(self.out_proj.weight.dtype)).float()))


class RGCNLayer(nn.Module):
    def __init__(self, hidden: int, num_relations: int, dropout: float = 0.15) -> None:
        super().__init__()
        self.rel_w = nn.Parameter(torch.randn(num_relations, hidden, hidden) * 0.05)
        self.self_w = nn.Linear(hidden, hidden)
        self.norm = nn.LayerNorm(hidden)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor, edge_type: torch.Tensor) -> torch.Tensor:
        if edge_index.numel() == 0:
            return x
        src, dst = edge_index[0], edge_index[1]
        agg = torch.zeros_like(x, dtype=torch.float32)
        deg = torch.zeros(x.size(0), 1, device=x.device, dtype=torch.float32)
        for r in range(self.rel_w.size(0)):
            mask_r = edge_type == r
            if mask_r.any():
                src_r = src[mask_r]
                dst_r = dst[mask_r]
                msg_r = torch.matmul(x[src_r], self.rel_w[r].to(x.dtype)).float()
                agg.index_add_(0, dst_r, msg_r)
                deg.index_add_(0, dst_r, torch.ones(src_r.size(0), 1, device=x.device, dtype=torch.float32))
        upd = F.relu(self.self_w(x).float() + agg / deg.clamp(min=1.0))
        return self.norm(x.float() + self.drop(upd))


class GATLayer(nn.Module):
    def __init__(self, hidden: int, dropout: float = 0.15) -> None:
        super().__init__()
        self.gat_lin = nn.Linear(hidden, hidden)
        self.attn_vec = nn.Linear(hidden * 2, 1)
        self.norm = nn.LayerNorm(hidden)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor, edge_type: torch.Tensor) -> torch.Tensor:
        if edge_index.numel() == 0:
            return x
        src, dst = edge_index[0], edge_index[1]
        h = self.gat_lin(x)
        alpha = F.leaky_relu(self.attn_vec(torch.cat([h[src], h[dst]], dim=-1)))
        msg = (h[src] * torch.sigmoid(alpha)).float()
        agg = torch.zeros_like(h, dtype=torch.float32)
        agg.index_add_(0, dst, msg)
        deg = torch.zeros(x.size(0), 1, device=x.device, dtype=torch.float32)
        deg.index_add_(0, dst, torch.ones(src.size(0), 1, device=x.device, dtype=torch.float32))
        return self.norm(x.float() + self.drop(F.elu(agg / deg.clamp(min=1.0))))


class TemporalGraphClassifier(nn.Module):
    """Inductive <5M-param classifier with 2-hop bipartite message passing & residual head."""

    def __init__(
        self,
        *,
        arch: str,
        total_nodes: int,
        n_wallets: int,
        tab_dim: int = 12,
        hidden: int = 128,
        num_relations: int = 8,
        num_layers: int = 2,
        use_seq: bool = True,
        struct_init: str = "id",
        struct_type: torch.Tensor | None = None,
        n_struct_types: int = 1,
        id_dropout: float = 0.3,
    ) -> None:
        super().__init__()
        if struct_init not in STRUCT_INIT_CHOICES:
            raise ValueError(f"struct_init must be one of {STRUCT_INIT_CHOICES}")
        self.arch = arch
        self.struct_init = struct_init
        self.id_dropout = id_dropout
        self.n_wallets = n_wallets
        self.total_nodes = total_nodes
        self.use_seq = use_seq

        if use_seq:
            self.seq_enc = SeqTransformerEncoder(in_dim=4, d_model=hidden)
        if arch == "sequence_only":
            self.head = nn.Sequential(
                nn.Linear(hidden, hidden),
                nn.LayerNorm(hidden),
                nn.ReLU(),
                nn.Dropout(0.15),
                nn.Linear(hidden, 1),
            )
            return

        self.wallet_tab = nn.Sequential(
            nn.Linear(tab_dim, hidden),
            nn.LayerNorm(hidden),
            nn.ReLU(),
            nn.Dropout(0.15),
        )
        init_in_dim = hidden * 2 if use_seq else hidden
        self.wallet_init = nn.Sequential(nn.Linear(init_in_dim, hidden), nn.LayerNorm(hidden))

        # Only non-wallet structural nodes (pools, programs, tips, funders) get ID embeddings;
        # wallets stay strictly inductive so unseen val/test wallets never rely on untrained IDs.
        n_struct = max(1, total_nodes - n_wallets)
        struct_dim = hidden if (n_struct * hidden) <= 2_500_000 else max(16, min(64, 2_500_000 // n_struct))
        if struct_type is None:
            struct_type = torch.zeros(n_struct, dtype=torch.long)
        self.register_buffer("struct_type", struct_type.long().clone(), persistent=False)
        if struct_init in ("shared", "type_id0"):
            self.type_emb = nn.Embedding(max(1, n_struct_types), hidden)
        if struct_init in ("id", "type_id0"):
            self.struct_emb = nn.Embedding(n_struct, struct_dim)
            if struct_init == "type_id0":
                nn.init.zeros_(self.struct_emb.weight)
            self.struct_proj = nn.Identity() if struct_dim == hidden else nn.Linear(struct_dim, hidden)

        if arch == "HGT_SeqTransformer":
            self.gnn_layers = nn.ModuleList([HGTLayer(hidden, num_relations) for _ in range(num_layers)])
        elif arch == "R_GCN":
            self.gnn_layers = nn.ModuleList([RGCNLayer(hidden, num_relations) for _ in range(num_layers)])
        elif arch == "GAT":
            self.gnn_layers = nn.ModuleList([GATLayer(hidden) for _ in range(num_layers)])
        else:
            raise ValueError(f"unsupported arch: {arch}")

        head_in = hidden * (3 if use_seq else 2)
        self.head = nn.Sequential(
            nn.Linear(head_in, hidden),
            nn.LayerNorm(hidden),
            nn.ReLU(),
            nn.Dropout(0.15),
            nn.Linear(hidden, 1),
        )

    def forward(
        self,
        seq: torch.Tensor,
        seq_mask: torch.Tensor,
        tab_feats: torch.Tensor,
        edge_index: torch.Tensor,
        edge_type: torch.Tensor,
    ) -> torch.Tensor:
        if self.arch == "sequence_only":
            return self.head(self.seq_enc(seq, seq_mask)).squeeze(-1)

        h_tab = self.wallet_tab(tab_feats)
        if self.use_seq:
            h_seq = self.seq_enc(seq, seq_mask).to(h_tab.dtype)
            w_init = self.wallet_init(torch.cat([h_tab, h_seq], dim=-1))
        else:
            w_init = self.wallet_init(h_tab)

        if self.total_nodes > self.n_wallets:
            s_init = self._struct_init_features().to(w_init.dtype)
            x = torch.cat([w_init, s_init], dim=0)
        else:
            x = w_init

        x_g = x
        for layer in self.gnn_layers:
            if self.training and torch.is_grad_enabled() and edge_index.size(1) > 400_000:
                x_g = grad_checkpoint(layer, x_g, edge_index, edge_type, use_reentrant=False)
            else:
                x_g = layer(x_g, edge_index, edge_type)

        parts = [x_g[: self.n_wallets].float()]
        if self.use_seq:
            parts.append(h_seq.float())
        parts.append(h_tab.float())
        return self.head(torch.cat(parts, dim=-1)).squeeze(-1)


def _struct_init_features_impl(self: "TemporalGraphClassifier") -> torch.Tensor:
    if self.struct_init == "id":
        return self.struct_proj(self.struct_emb.weight)
    t = self.type_emb(self.struct_type)
    if self.struct_init == "shared":
        return t
    idv = self.struct_proj(self.struct_emb.weight)
    if self.training and self.id_dropout > 0:
        keep = (torch.rand(idv.size(0), 1, device=idv.device) >= self.id_dropout).to(idv.dtype)
        idv = idv * keep
    return t + idv


TemporalGraphClassifier._struct_init_features = _struct_init_features_impl  # type: ignore[attr-defined]


def _withhold_pattern_split(
    y: np.ndarray,
    pattern_mask: np.ndarray,
    rng: np.random.Generator,
    neg_sample_rate: float = 0.15,
) -> tuple[np.ndarray, np.ndarray] | None:
    n = len(y)
    if pattern_mask.sum() < 5 or (~pattern_mask).sum() < 20:
        return None
    test_mask = pattern_mask | ((~pattern_mask) & (rng.random(n) < neg_sample_rate))
    train_mask = ~test_mask
    if (y[train_mask] == 1).sum() < 3 or (y[test_mask] == 1).sum() < 3:
        return None
    if (y[train_mask] == 0).sum() < 5 or (y[test_mask] == 0).sum() < 5:
        return None
    return train_mask, test_mask


def make_split_masks(data: dict[str, Any], split_name: str, seed: int) -> tuple[np.ndarray, np.ndarray]:
    n = data["n_wallets"]
    y = data["y"]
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
            order = np.argsort(min_slots)
            cut_pos = max(10, int(q * n))
            train_mask = np.zeros(n, dtype=bool)
            train_mask[order[:cut_pos]] = True
            test_mask = ~train_mask
        return train_mask, test_mask

    if split_name == "ood_leave_one_pattern_out":
        # Withhold high-tip wallets if tip edges exist; otherwise withhold high-burst priority-fee wallets
        candidates = [data["tip_deg"] > 0]
        seq_lens = data["seq_lens"]
        q90_len = max(5.0, float(np.quantile(seq_lens, 0.90)))
        candidates.append(seq_lens >= q90_len)
        candidates.append(seq_lens >= max(2.0, float(np.quantile(seq_lens, 0.80))))
        for cand in candidates:
            res = _withhold_pattern_split(y, cand, rng)
            if res is not None:
                return res
    else:  # ood_multi_wallet_evasive
        # Withhold co-funded clusters if funder edges exist; otherwise withhold multi-pool routing bots (pool_deg >= 3)
        pool_deg = data["pool_deg"]
        candidates = [
            data["fund_deg"] > 0,
            pool_deg >= 3.0,
            pool_deg >= max(2.0, float(np.quantile(pool_deg, 0.85))),
        ]
        for cand in candidates:
            res = _withhold_pattern_split(y, cand, rng)
            if res is not None:
                return res

    # Last-resort stratified random split
    perm = rng.permutation(n)
    cut = int(0.7 * n)
    train_mask = np.zeros(n, dtype=bool)
    train_mask[perm[:cut]] = True
    test_mask = ~train_mask
    return train_mask, test_mask


def _tune_threshold(y_val: list[int], scores_val: list[float]) -> float:
    """Tune decision threshold strictly on the validation set to maximize Macro-F1."""
    best_thr, best_f1 = 0.5, -1.0
    for thr in (0.15, 0.25, 0.35, 0.45, 0.50, 0.60, 0.70, 0.80, 0.88, 0.94):
        preds = [1 if s >= thr else 0 for s in scores_val]
        f1 = compute_macro_f1_and_recall(y_val, preds)["macro_f1"]
        if f1 > best_f1:
            best_f1, best_thr = f1, thr
    return best_thr


def split_fit_val(
    data: dict[str, Any],
    train_mask: np.ndarray,
    seed: int,
    *,
    split_name: str | None = None,
    val_mode: str = "random",
) -> tuple[np.ndarray, np.ndarray]:
    """Fit/validation split inside train_mask; never touches test wallets."""
    if val_mode not in VAL_MODE_CHOICES:
        raise ValueError(f"val_mode must be one of {VAL_MODE_CHOICES}")
    y = data["y"]
    if val_mode == "temporal" and split_name in TEMPORAL_SPLITS:
        max_s = data["max_slots"]
        min_s = data["min_slots"]
        cut = int(np.quantile(max_s[train_mask], 0.85))
        fit_mask = train_mask & (max_s <= cut)
        val_mask = train_mask & (min_s > cut)
        if (y[val_mask] == 1).sum() >= 10 and (y[fit_mask] == 1).sum() >= 10 and (y[val_mask] == 0).sum() >= 10:
            return fit_mask, val_mask
    return _split_train_val(train_mask, y, seed)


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
    use_seq: bool = True,
    train_mask: np.ndarray,
    test_mask: np.ndarray,
    seed: int,
    epochs: int,
    hidden: int,
    patience: int,
    device: torch.device,
    lr: float = 3e-3,
    struct_init: str = "id",
    split_name: str | None = None,
    val_mode: str = "random",
) -> dict[str, float]:
    set_seed(seed)
    model = TemporalGraphClassifier(
        arch=arch,
        total_nodes=data["total_nodes"],
        n_wallets=data["n_wallets"],
        tab_dim=data["tab_feats"].shape[1],
        hidden=hidden,
        use_seq=use_seq,
        struct_init=struct_init,
        struct_type=data.get("struct_type"),
        n_struct_types=int(data.get("n_struct_types", 1)),
    ).to(device)
    param_count = sum(p.numel() for p in model.parameters())
    assert_param_budget(param_count)
    if param_count >= 5_000_000:
        raise AssertionError(f"Model param_count={param_count:,} exceeds 12/2026 <5M budget")

    fit_mask, val_mask = split_fit_val(data, train_mask, seed, split_name=split_name, val_mode=val_mode)

    # Leak-free signed log1p + z-score normalization on sequence tokens fit strictly on fit_mask
    seq_np = data["seq"].numpy().astype(np.float32, copy=True)
    seq_mask_np = data["seq_mask"].numpy()
    seq_np = np.sign(seq_np) * np.log1p(np.abs(seq_np))
    valid_fit = (~seq_mask_np) & fit_mask[:, None]
    if valid_fit.any():
        valid_vals = seq_np[valid_fit]
        s_mu = valid_vals.mean(axis=0, keepdims=True)
        s_sd = np.where(valid_vals.std(axis=0, keepdims=True) < 1e-6, 1.0, valid_vals.std(axis=0, keepdims=True))
        seq_np = np.clip((seq_np - s_mu[None, :, :]) / s_sd[None, :, :], -10.0, 10.0)
    seq_np[seq_mask_np] = 0.0
    seq = torch.from_numpy(seq_np).to(device)
    seq_mask = data["seq_mask"].to(device)

    # Leak-free signed log1p + z-score normalization on tabular features fit strictly on fit_mask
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

    # Positive-class weighting computed strictly on fit_mask for BCEWithLogitsLoss
    y_fit = data["y"][fit_mask]
    n_pos = max(1, int((y_fit == 1).sum()))
    n_neg = max(1, int((y_fit == 0).sum()))
    pos_weight = torch.tensor([min(25.0, n_neg / n_pos)], device=device, dtype=torch.float32)

    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, epochs), eta_min=1e-4)

    best_val_auprc = -1.0
    best_state: dict[str, torch.Tensor] | None = None
    best_thr = 0.5
    stale = 0
    y_val_list = data["y"][val_idx].tolist()

    use_amp = device.type == "cuda"
    amp_dtype = torch.bfloat16 if (use_amp and torch.cuda.is_bf16_supported()) else torch.float16
    use_scaler = use_amp and (amp_dtype == torch.float16)
    scaler = torch.amp.GradScaler("cuda", enabled=use_scaler)

    for ep in range(epochs):
        model.train()
        opt.zero_grad(set_to_none=True)
        with torch.amp.autocast("cuda", enabled=use_amp, dtype=amp_dtype):
            logits = model(seq, seq_mask, tab, ei, et)
            loss = F.binary_cross_entropy_with_logits(
                logits[fit_idx].float(), y_t[fit_idx].float(), pos_weight=pos_weight
            )
        if use_scaler:
            scale_before = scaler.get_scale()
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            scaler.step(opt)
            scaler.update()
            if scaler.get_scale() >= scale_before:
                sched.step()
        else:
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            opt.step()
            sched.step()

        if (ep + 1) % 4 == 0 or ep == epochs - 1:
            model.eval()
            with torch.no_grad(), torch.amp.autocast("cuda", enabled=use_amp, dtype=amp_dtype):
                v_logits = model(seq, seq_mask, tab, ei, et)
                v_probs = torch.sigmoid(v_logits.float()).cpu().numpy()
            val_scores = v_probs[val_idx].tolist()
            val_auprc = compute_auprc(y_val_list, val_scores)
            if val_auprc > best_val_auprc + 1e-4:
                best_val_auprc = val_auprc
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                best_thr = _tune_threshold(y_val_list, val_scores)
                stale = 0
            else:
                stale += 4
                if patience > 0 and stale >= patience:
                    break

    if best_state is not None:
        model.load_state_dict({k: v.to(device) for k, v in best_state.items()})

    model.eval()
    with torch.no_grad(), torch.amp.autocast("cuda", enabled=use_amp, dtype=amp_dtype):
        logits = model(seq, seq_mask, tab, ei, et)
        probs = torch.sigmoid(logits.float()).cpu().numpy()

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


def run_gbdt(
    data: dict[str, Any],
    train_mask: np.ndarray,
    test_mask: np.ndarray,
    seed: int,
    *,
    split_name: str | None = None,
    val_mode: str = "random",
) -> dict[str, float]:
    fit_mask, val_mask = split_fit_val(data, train_mask, seed, split_name=split_name, val_mode=val_mode)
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
    models_filter: set[str] | None = None,
    splits_filter: set[str] | None = None,
    device_choice: str = "auto",
    lr: float = 3e-3,
    struct_init: str = "id",
    val_mode: str = "random",
) -> dict[str, Any]:
    import time
    t_exp_start = time.monotonic()
    if device_choice == "cpu":
        device = torch.device("cpu")
    elif device_choice == "cuda":
        device = torch.device("cuda")
    else:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type == "cuda" and torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    data_full = prepare_tensors(bundle, ablation="full")

    models_to_run: list[tuple[str, str, str, bool]] = [
        ("GBDT", "gbdt", "full", True),
        ("GAT", "GAT", "full", True),
        ("R_GCN", "R_GCN", "full", True),
        ("HGT_SeqTransformer", "HGT_SeqTransformer", "full", True),
        ("HGT_no_pool", "HGT_SeqTransformer", "no_pool_edge", True),
        ("HGT_no_seq", "HGT_SeqTransformer", "full", False),
        ("Seq_only", "sequence_only", "sequence_only", True),
    ]
    if data_full["n_tip_edges"] > 0:
        models_to_run.append(("HGT_no_tip", "HGT_SeqTransformer", "no_tip_edge", True))
    if data_full["n_fund_edges"] > 0:
        models_to_run.append(("HGT_no_fund", "HGT_SeqTransformer", "no_fund_edge", True))

    if models_filter:
        known = {m[0] for m in models_to_run}
        unknown = models_filter - known
        if unknown:
            raise ValueError(f"Unknown --models entries: {sorted(unknown)}; valid: {sorted(known)}")
        models_to_run = [m for m in models_to_run if m[0] in models_filter]

    splits_to_run = list(OOD_SPLITS)
    if splits_filter:
        unknown_s = splits_filter - set(OOD_SPLITS)
        if unknown_s:
            raise ValueError(f"Unknown --splits entries: {sorted(unknown_s)}; valid: {OOD_SPLITS}")
        splits_to_run = [s for s in OOD_SPLITS if s in splits_filter]

    out_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = out_dir / "m5_v3_checkpoint.json"
    raw_results: dict[str, dict[str, list[dict[str, float]]]] = {}
    elapsed_by_key: dict[str, float] = {}
    if checkpoint_path.exists():
        try:
            ckpt = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            if ckpt.get("trainer_version") == TRAINER_VERSION:
                raw_results = ckpt.get("raw_results") or {}
                elapsed_by_key = {str(k): float(v) for k, v in (ckpt.get("elapsed_by_key") or {}).items()}
        except Exception:
            raw_results = {}
            elapsed_by_key = {}

    tensor_cache: dict[str, dict[str, Any]] = {"full": data_full}

    for label, arch, abl, use_seq in models_to_run:
        if abl not in tensor_cache:
            tensor_cache[abl] = prepare_tensors(bundle, ablation=abl)
        d = tensor_cache[abl]
        raw_results.setdefault(label, {})
        for split in splits_to_run:
            existing_rows = raw_results[label].get(split)
            if isinstance(existing_rows, list) and len(existing_rows) == len(DEFAULT_SEEDS):
                mean_auprc = float(np.mean([r["auprc"] for r in existing_rows]))
                mean_f1 = float(np.mean([r["macro_f1"] for r in existing_rows]))
                mean_rec = float(np.mean([r["recall"] for r in existing_rows]))
                print(
                    f"[M5] RESUME {label:11s} | {split:34s} | AUPRC={mean_auprc:.4f} "
                    f"F1={mean_f1:.4f} Rec={mean_rec:.4f}",
                    flush=True,
                )
                continue
            t_sp = time.monotonic()
            seed_rows = []
            for seed in DEFAULT_SEEDS:
                tr_m, te_m = make_split_masks(d, split, seed)
                if arch == "gbdt":
                    res = run_gbdt(d, tr_m, te_m, seed, split_name=split, val_mode=val_mode)
                else:
                    res = run_one_neural(
                        d,
                        arch=arch,
                        use_seq=use_seq,
                        train_mask=tr_m,
                        test_mask=te_m,
                        seed=seed,
                        epochs=epochs,
                        hidden=hidden,
                        patience=patience,
                        device=device,
                        lr=lr,
                        struct_init=struct_init,
                        split_name=split,
                        val_mode=val_mode,
                    )
                seed_rows.append(res)
            raw_results[label][split] = seed_rows
            sp_elapsed = round(time.monotonic() - t_sp, 2)
            elapsed_by_key[f"{label}::{split}"] = sp_elapsed
            ckpt_tmp = checkpoint_path.with_suffix(".tmp")
            ckpt_tmp.write_text(
                json.dumps(
                    {
                        "trainer_version": TRAINER_VERSION,
                        "raw_results": raw_results,
                        "elapsed_by_key": elapsed_by_key,
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            ckpt_tmp.replace(checkpoint_path)
            mean_auprc = float(np.mean([r["auprc"] for r in seed_rows]))
            mean_f1 = float(np.mean([r["macro_f1"] for r in seed_rows]))
            mean_rec = float(np.mean([r["recall"] for r in seed_rows]))
            print(
                f"[M5] {label:18s} | {split:34s} | AUPRC={mean_auprc:.4f} "
                f"F1={mean_f1:.4f} Rec={mean_rec:.4f} ({sp_elapsed:.1f}s)",
                flush=True,
            )

    summary_rows: list[dict[str, Any]] = []
    for label, _, _, _ in models_to_run:
        for split in splits_to_run:
            rows = raw_results.get(label, {}).get(split)
            if not rows:
                continue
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

    # Pairwise Wilcoxon + Holm-Bonferroni vs HGT_SeqTransformer on temporal OOD (when full suite ran)
    stat_tests: list[dict[str, Any]] = []
    if "ood_before_after_protocol_upgrade" in raw_results.get("HGT_SeqTransformer", {}):
        ref_scores = [r["auprc"] for r in raw_results["HGT_SeqTransformer"]["ood_before_after_protocol_upgrade"]]
        comp_labels = [
            m for m, _, _, _ in models_to_run
            if m != "HGT_SeqTransformer" and "ood_before_after_protocol_upgrade" in raw_results.get(m, {})
        ]
        if comp_labels:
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
    elapsed_sec = round(sum(elapsed_by_key.values()), 2) if elapsed_by_key else round(time.monotonic() - t_exp_start, 2)
    peak_vram_mb = (
        round(torch.cuda.max_memory_allocated() / (1024 * 1024), 2)
        if device.type == "cuda" and torch.cuda.is_available()
        else 0.0
    )
    report = {
        "trainer_version": TRAINER_VERSION,
        "device": str(device),
        "cuda_name": torch.cuda.get_device_name(0) if device.type == "cuda" and torch.cuda.is_available() else "cpu",
        "bundle_schema": bundle.get("schema_version"),
        "n_wallets": data_full["n_wallets"],
        "config": {"epochs": epochs, "hidden": hidden, "patience": patience, "lr": lr, "struct_init": struct_init, "val_mode": val_mode},
        "val_summary": [
            {"model": lb, "split": sp, "val_auprc_mean": float(np.mean([r.get("val_auprc", float("nan")) for r in rows]))}
            for lb, by in raw_results.items() for sp, rows in by.items() if rows and "val_auprc" in rows[0]
        ],
        "models_filter": sorted(models_filter) if models_filter else None,
        "splits_filter": sorted(splits_filter) if splits_filter else None,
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
    parser.add_argument("--models", type=str, default=None, help="Optional comma-separated model labels to run")
    parser.add_argument("--splits", type=str, default=None, help="Optional comma-separated split names to run")
    parser.add_argument("--device", type=str, choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument("--lr", type=float, default=3e-3)
    parser.add_argument("--struct-init", type=str, choices=list(STRUCT_INIT_CHOICES), default="id")
    parser.add_argument("--val-mode", type=str, choices=list(VAL_MODE_CHOICES), default="random")
    parser.add_argument("--synthetic-smoke", action="store_true")
    args = parser.parse_args()

    if args.synthetic_smoke or args.bundle is None:
        bundle = make_synthetic_bundle()
    else:
        bundle = load_graph_bundle(args.bundle)
    models_filter = {m.strip() for m in args.models.split(",") if m.strip()} if args.models else None
    splits_filter = {s.strip() for s in args.splits.split(",") if s.strip()} if args.splits else None
    report = run_experiment(
        bundle,
        args.out_dir,
        epochs=args.epochs,
        hidden=args.hidden,
        patience=args.patience,
        models_filter=models_filter,
        splits_filter=splits_filter,
        device_choice=args.device,
        lr=args.lr,
        struct_init=args.struct_init,
        val_mode=args.val_mode,
    )
    print(json.dumps({
        "device": report["device"],
        "cuda_name": report["cuda_name"],
        "n_wallets": report["n_wallets"],
        "rows": len(report["summary"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
