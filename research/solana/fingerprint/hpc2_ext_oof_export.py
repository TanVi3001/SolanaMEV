#!/usr/bin/env python3
"""Export OOF score arrays (.npy) for external 2026 baselines on full 2,314 clusters (330 wallets).

Reproduces the exact 5-fold wallet-disjoint GroupKFold predictions from `hpc_2_fast_split.py` for:
  1. Zheng et al. [10] RF (`oof_zheng_rf_{std,hard}.npy`)
  2. Zheng et al. [10] GBDT (`oof_zheng_gbdt_{std,hard}.npy`)
  3. SandWatch-adapted Bipartite GAT GNN [19] (`oof_sandwatch_gnn_{std,hard}.npy`),
     using the exact inner 4-fold nested-CV epochs locked in `hpc2_rq4_2314_full.json`:
     std = [20, 45, 45, 30, 30], hard = [45, 45, 20, 45, 45].
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).parent))
from hpc_2_fast_split import (  # noqa: E402
    DEV,
    SANDWICH_SPECIFIC,
    load_store,
    metrics,
    run_gbdt_5fold,
    save_json,
    sets_of,
    train_eval_net,
    wallet_macro,
)

LOCKED_GNN_EPOCHS = {
    "std": [20, 45, 45, 30, 30],
    "hard": [45, 45, 20, 45, 45],
}


def run_rf_5fold_oof(X: np.ndarray, sets, y, ss, ws, grp, seeds: int = 5):
    offs = np.cumsum([0] + [len(s) for s in sets])
    sc = np.zeros(len(y), dtype=np.float64)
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
    return sc, metrics(sc, y, ss) | wallet_macro(sc, y, ss, ws)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", type=Path, required=True)
    ap.add_argument("--seq", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--seeds", type=int, default=5)
    args = ap.parse_args()

    t0 = time.time()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    store = load_store(args.seq, args.build)
    X_full = np.nan_to_num(store.X, nan=-1.0)
    keep_zheng = [i for i, c in enumerate(store.static_cols) if c not in SANDWICH_SPECIFIC]

    summary = {"version": "hpc2-ext-oof-v2.1.3", "device": str(DEV), "regimes": {}}

    for name in ("std", "hard"):
        M = pd.read_parquet(args.seq / f"sets_{name}.parquet")
        sets, y, ss, ws = sets_of(M, store)
        grp = np.array([M[M.set == s0].tgt_wallet.iloc[0] for s0 in sorted(M.set.unique())])
        offs = np.cumsum([0] + [len(s) for s in sets])
        reg_out = {}

        # 1. Zheng et al. RF
        sc_rf, res_rf = run_rf_5fold_oof(X_full[:, keep_zheng], sets, y, ss, ws, grp, seeds=args.seeds)
        np.save(args.out_dir / f"oof_zheng_rf_{name}.npy", sc_rf)
        reg_out["ext_zheng2026_rf"] = res_rf
        print(f"[EXT {name}] zheng_rf   W={res_rf['wallet_macro_hit1']:.4f} S={res_rf['hit1']:.4f} R={res_rf['mean_rank']:.3f} AP={res_rf['auprc']:.4f} t={time.time()-t0:.0f}s", flush=True)

        # 2. Zheng et al. GBDT
        sc_gbdt, res_gbdt = run_gbdt_5fold(X_full[:, keep_zheng], sets, y, ss, ws, grp, seeds=args.seeds)
        np.save(args.out_dir / f"oof_zheng_gbdt_{name}.npy", sc_gbdt)
        reg_out["ext_zheng2026_gbdt"] = res_gbdt
        print(f"[EXT {name}] zheng_gbdt W={res_gbdt['wallet_macro_hit1']:.4f} S={res_gbdt['hit1']:.4f} R={res_gbdt['mean_rank']:.3f} AP={res_gbdt['auprc']:.4f} t={time.time()-t0:.0f}s", flush=True)

        # 3. SandWatch-adapted Bipartite GAT GNN (exact locked nested epochs)
        eps = LOCKED_GNN_EPOCHS[name]
        sc_gnn = np.zeros(len(y), dtype=np.float64)
        for fold, (tr, va) in enumerate(GroupKFold(5).split(np.zeros(len(sets)), groups=grp)):
            tr_s = [sets[i] for i in tr]
            va_s = [sets[i] for i in va]
            pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
            best_e = eps[fold]
            sc_gnn[pos] = np.mean(
                [train_eval_net(store, tr_s, va_s, "gnn", [best_e], s)[best_e] for s in range(args.seeds)],
                axis=0,
            )
            print(f"[EXT {name}] gnn fold {fold+1}/5 ep={best_e} t={time.time()-t0:.0f}s", flush=True)
        res_gnn = metrics(sc_gnn, y, ss) | wallet_macro(sc_gnn, y, ss, ws)
        np.save(args.out_dir / f"oof_sandwatch_gnn_{name}.npy", sc_gnn)
        reg_out["ext_sandwatch_gnn_nested"] = res_gnn
        print(f"[EXT {name}] sandwatch  W={res_gnn['wallet_macro_hit1']:.4f} S={res_gnn['hit1']:.4f} R={res_gnn['mean_rank']:.3f} AP={res_gnn['auprc']:.4f} t={time.time()-t0:.0f}s", flush=True)

        summary["regimes"][name] = reg_out
        save_json(args.out_dir / "hpc2_ext_oof_check.json", summary)

    summary["runtime_s"] = round(time.time() - t0, 1)
    save_json(args.out_dir / "hpc2_ext_oof_check.json", summary)
    print(f"[EXT DONE] runtime={summary['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
