#!/usr/bin/env python3
"""SandWatch-style homogeneous GNN baseline for Table VI (`fp_sandwatch_*`).

Implements an Ethereum-style homogeneous transaction-graph GNN detector
(2-layer homogeneous GraphSAGE/GCN over the wallet-program-pool interaction
graph, ignoring Solana-specific heterogeneous edge types and action-sequence
Transformers) on the exact same M5 graph bundle, 4 OOD/temporal splits, 5 seeds,
and metric helpers as `m5_gpu_trainer.py` (v3.1.0).

Outputs:
  - `table4_sandwatch_results.json` (+ `.sha256`)
  - `step3_m5_sandwatch_real.jsonl` (+ `.sha256`) with the 4 approved paper keys:
      `fp_sandwatch_in`, `fp_sandwatch_ood`, `fp_sandwatch_unseen`, `fp_sandwatch_f1`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

SOLANA_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SOLANA_ROOT.parents[1]
sys.path.insert(0, str(SOLANA_ROOT / "fingerprint"))
sys.path.insert(0, str(SOLANA_ROOT / "jobs" / "kaggle"))

from m5_02_to_05_eval_harness import (  # noqa: E402
    DEFAULT_SEEDS,
    OOD_SPLITS,
    compute_auprc,
    compute_macro_f1_and_recall,
    mean_and_ci95,
)
from m5_gpu_trainer import (  # noqa: E402
    _split_train_val,
    split_fit_val,
    _tune_threshold,
    load_graph_bundle,
    make_split_masks,
    make_synthetic_bundle,
    prepare_tensors,
    set_seed,
)

RUNNER_VERSION = "m5-sandwatch-homognn-v1.1.0"  # v1.1.0: --lr/--patience flags, records val AUPRC; defaults unchanged


class HomoGraphSAGEConv(nn.Module):
    """Mean-aggregation homogeneous GraphSAGE layer (edge-type agnostic)."""

    def __init__(self, in_dim: int, out_dim: int) -> None:
        super().__init__()
        self.lin_self = nn.Linear(in_dim, out_dim)
        self.lin_neigh = nn.Linear(in_dim, out_dim)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        if edge_index.numel() == 0:
            return self.lin_self(x)
        src, dst = edge_index[0], edge_index[1]
        n = x.size(0)
        agg = torch.zeros_like(x)
        agg.index_add_(0, dst, x[src])
        deg = torch.zeros(n, device=x.device, dtype=x.dtype)
        deg.index_add_(0, dst, torch.ones(src.size(0), device=x.device, dtype=x.dtype))
        agg = agg / deg.clamp(min=1.0).unsqueeze(-1)
        return self.lin_self(x) + self.lin_neigh(agg)


class SandWatchHomoGNN(nn.Module):
    """Homogeneous 2-layer GraphSAGE over basic wallet summary + untyped edges."""

    def __init__(self, n_nodes: int, tab_dim: int = 12, hidden: int = 96, dropout: float = 0.2) -> None:
        super().__init__()
        self.n_nodes = n_nodes
        self.tab_proj = nn.Linear(tab_dim, hidden)
        self.non_wallet_emb = nn.Parameter(torch.randn(1, hidden) * 0.02)
        self.conv1 = HomoGraphSAGEConv(hidden, hidden)
        self.norm1 = nn.LayerNorm(hidden)
        self.conv2 = HomoGraphSAGEConv(hidden, hidden)
        self.norm2 = nn.LayerNorm(hidden)
        self.drop = nn.Dropout(dropout)
        self.head = nn.Linear(hidden, 1)

    def forward(self, tab: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        n_w = tab.size(0)
        h_w = F.gelu(self.tab_proj(tab))
        if self.n_nodes > n_w:
            h_other = self.non_wallet_emb.expand(self.n_nodes - n_w, -1)
            h = torch.cat([h_w, h_other], dim=0)
        else:
            h = h_w
        h = self.drop(F.gelu(self.norm1(self.conv1(h, edge_index))))
        h = self.drop(F.gelu(self.norm2(self.conv2(h, edge_index))))
        return self.head(h[:n_w]).squeeze(-1)


def _git_short_head() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except Exception:
        return "unknown"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run_one_seed(
    data: dict[str, Any],
    train_mask: np.ndarray,
    test_mask: np.ndarray,
    *,
    seed: int,
    device: torch.device,
    epochs: int = 60,
    hidden: int = 96,
    patience: int = 12,
    lr: float = 2e-3,
    split_name: str | None = None,
    val_mode: str = "random",
) -> dict[str, float]:
    set_seed(seed)
    fit_mask, val_mask = split_fit_val(data, train_mask, seed, split_name=split_name, val_mode=val_mode)
    fit_idx = torch.from_numpy(np.where(fit_mask)[0]).long().to(device)
    val_idx = np.where(val_mask)[0]
    te_idx = np.where(test_mask)[0]

    # Standardize tabular features on fit_mask only (zero test leakage)
    tab_np = data["tab_feats"].astype(np.float32).copy()
    mu = tab_np[fit_mask].mean(axis=0, keepdims=True)
    sd = tab_np[fit_mask].std(axis=0, keepdims=True)
    sd = np.where(sd < 1e-6, 1.0, sd)
    tab_np = np.clip((tab_np - mu) / sd, -6.0, 6.0)

    tab = torch.from_numpy(tab_np).to(device)
    y_t = torch.from_numpy(data["y"]).long().to(device)
    ei = data["edge_index"].to(device)

    model = SandWatchHomoGNN(n_nodes=int(data["total_nodes"]), tab_dim=tab.size(1), hidden=hidden).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, epochs))

    n_pos = int(data["y"][fit_mask].sum())
    n_neg = int(fit_mask.sum()) - n_pos
    pw = float(min(25.0, max(1.0, n_neg / max(1, n_pos))))
    pos_weight = torch.tensor([pw], device=device)

    y_val_list = data["y"][val_idx].tolist()
    best_val_auprc = -1.0
    best_thr = 0.5
    best_state = None
    stale = 0

    for ep in range(epochs):
        model.train()
        opt.zero_grad(set_to_none=True)
        logits = model(tab, ei)
        loss = F.binary_cross_entropy_with_logits(logits[fit_idx], y_t[fit_idx].float(), pos_weight=pos_weight)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
        opt.step()
        sched.step()

        if (ep + 1) % 4 == 0 or ep == epochs - 1:
            model.eval()
            with torch.no_grad():
                v_probs = torch.sigmoid(model(tab, ei)).cpu().numpy()
            v_scores = v_probs[val_idx].tolist()
            v_auprc = compute_auprc(y_val_list, v_scores)
            if v_auprc > best_val_auprc + 1e-4:
                best_val_auprc = v_auprc
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                best_thr = _tune_threshold(y_val_list, v_scores)
                stale = 0
            else:
                stale += 4
                if patience > 0 and stale >= patience:
                    break

    if best_state is not None:
        model.load_state_dict({k: v.to(device) for k, v in best_state.items()})

    model.eval()
    with torch.no_grad():
        probs = torch.sigmoid(model(tab, ei)).cpu().numpy()

    if device.type == "cuda":
        del model, opt, sched, tab, y_t, ei, fit_idx
        torch.cuda.empty_cache()

    y_true = data["y"][te_idx].tolist()
    y_score = probs[te_idx].tolist()
    y_pred = [1 if s >= best_thr else 0 for s in y_score]
    m = compute_macro_f1_and_recall(y_true, y_pred)
    return {
        "auprc": compute_auprc(y_true, y_score),
        "macro_f1": m["macro_f1"],
        "recall": m["recall_pos"],
        "threshold": float(best_thr),
        "val_auprc": float(best_val_auprc),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", type=Path, default=None)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--run-id", type=str, default="m5-sandwatch-v1.0.0")
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--hidden", type=int, default=96)
    ap.add_argument("--patience", type=int, default=12)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--val-mode", type=str, choices=["random", "temporal"], default="random")
    args = ap.parse_args()

    t0 = time.monotonic()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    bundle = make_synthetic_bundle() if args.synthetic else load_graph_bundle(args.bundle)
    # Use no_tip_edge ablation (Ethereum-style graph has no Solana Jito tip edges)
    data = prepare_tensors(bundle, ablation="no_tip_edge")

    per_seed: dict[str, list[dict[str, float]]] = {}
    summary: list[dict[str, Any]] = []
    for split_name in OOD_SPLITS:
        rows: list[dict[str, float]] = []
        for seed in DEFAULT_SEEDS:
            tr_mask, te_mask = make_split_masks(data, split_name, seed)
            res = run_one_seed(
                data,
                tr_mask,
                te_mask,
                seed=int(seed),
                device=device,
                epochs=args.epochs,
                hidden=args.hidden,
                patience=args.patience,
                lr=args.lr,
                split_name=split_name,
                val_mode=args.val_mode,
            )
            rows.append({"seed": int(seed), **res})
            print(f"[SandWatch] split={split_name} seed={seed} auprc={res['auprc']:.4f} f1={res['macro_f1']:.4f} rec={res['recall']:.4f}", flush=True)
        per_seed[split_name] = rows
        auprc_ci = mean_and_ci95([r["auprc"] for r in rows])
        f1_ci = mean_and_ci95([r["macro_f1"] for r in rows])
        rec_ci = mean_and_ci95([r["recall"] for r in rows])
        summary.append({
            "model": "SandWatch_HomoGNN",
            "split": split_name,
            "auprc_mean": round(auprc_ci["mean"], 6),
            "auprc_lo": round(auprc_ci["lo"], 6),
            "auprc_hi": round(auprc_ci["hi"], 6),
            "macro_f1_mean": round(f1_ci["mean"], 6),
            "macro_f1_lo": round(f1_ci["lo"], 6),
            "macro_f1_hi": round(f1_ci["hi"], 6),
            "recall_mean": round(rec_ci["mean"], 6),
            "recall_lo": round(rec_ci["lo"], 6),
            "recall_hi": round(rec_ci["hi"], 6),
            "n_seeds": len(rows),
        })

    by_split = {r["split"]: r for r in summary}
    paper_keys = {
        "fp_sandwatch_in": f"{by_split['in_distribution_temporal']['auprc_mean']:.3f}",
        "fp_sandwatch_ood": f"{by_split['ood_before_after_protocol_upgrade']['auprc_mean']:.3f}",
        "fp_sandwatch_unseen": f"{by_split['ood_leave_one_pattern_out']['recall_mean'] * 100.0:.1f}",
        "fp_sandwatch_f1": f"{by_split['in_distribution_temporal']['macro_f1_mean'] * 100.0:.1f}",
    }
    elapsed = round(time.monotonic() - t0, 4)
    peak_vram_mb = round(torch.cuda.max_memory_allocated() / (1024.0 * 1024.0), 2) if torch.cuda.is_available() else 0.0
    report = {
        "runner_version": RUNNER_VERSION,
        "device": str(device),
        "n_wallets": int(data["n_wallets"]),
        "n_seeds": len(DEFAULT_SEEDS),
        "elapsed_seconds": elapsed,
        "peak_vram_mb": peak_vram_mb,
        "config": {"epochs": args.epochs, "hidden": args.hidden, "patience": args.patience, "lr": args.lr, "val_mode": args.val_mode},
        "val_auprc_mean_by_split": {k: float(np.mean([r["val_auprc"] for r in v])) for k, v in per_seed.items()},
        "summary": summary,
        "per_seed": per_seed,
        "paper_keys": paper_keys,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "table4_sandwatch_results.json"
    json_bytes = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    json_path.write_bytes(json_bytes)
    json_sha = _sha256_bytes(json_bytes)
    (args.out_dir / "table4_sandwatch_results.json.sha256").write_text(f"{json_sha}  {json_path.name}\n", encoding="ascii", newline="\n")

    commit = _git_short_head()
    machine = platform.node() or "unknown"
    jsonl_path = args.out_dir / "step3_m5_sandwatch_real.jsonl"
    jsonl_bytes = (
        "\n".join(
            json.dumps({"key": k, "value": v, "run": args.run_id, "commit": commit, "machine": machine}, separators=(",", ":"))
            for k, v in paper_keys.items()
        )
        + "\n"
    ).encode("utf-8")
    jsonl_path.write_bytes(jsonl_bytes)
    jsonl_sha = _sha256_bytes(jsonl_bytes)
    (args.out_dir / "step3_m5_sandwatch_real.jsonl.sha256").write_text(f"{jsonl_sha}  {jsonl_path.name}\n", encoding="ascii", newline="\n")
    print(json.dumps({"status": "PASS", "paper_keys": paper_keys, "elapsed_seconds": elapsed, "peak_vram_mb": peak_vram_mb, "json_sha256": json_sha, "jsonl_sha256": jsonl_sha}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
