#!/usr/bin/env python3
"""HPC-2 (REV-08 & REV-09): Full 2,314-cluster (330 unseen attacker wallets) RQ4 Nested CV,
5-Fold Wallet-Disjoint Fee Ablation, and External 2024-2026 Baselines on H200 GPU.

Produces the complete Table IX + otherbot/highfee + fee ablation JSON with 95% bootstrap CIs
across all 4 metrics (W-hit@1, S-hit@1, Mean Rank, AUPRC) and zero epoch-selection leakage:
  1. Internal models (5-fold wallet-disjoint, TRUE nested 4-fold inner CV for neural epochs):
     pool, seq, dual, static_mlp, gbdt (32 feat), gbdt_ctx, hybrid (nested), gbdt+hybrid (nested)
  2. External 2024-2026 baselines on exact same 5-fold wallet-disjoint splits:
     - Zheng et al. [ASE 2026] Solana bot-fingerprint features (RF & GBDT)
     - SandWatch-adapted [ACM TWEB 2026] 2-layer Bipartite Wallet-Pool GAT GNN (nested CV)
  3. Exact 5-fold wallet-disjoint Fee Ablation on std, hard, otherbot, and highfee.

Usage:
    python hpc_2_rq4_2314_full.py --build /datastore/dungtrt/solanamev_early/m5_pooled/build \
                                  --seq /datastore/dungtrt/solanamev_early/m5_pooled/seq \
                                  --out /datastore/dungtrt/solmev_v2_hpc/hpc2_rq4_2314_full.json
"""

from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import torch
import torch.nn as nn
import torch.nn.functional as Fn
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).parent))
from m5v2_dual_train import (  # noqa: E402
    VARIANTS,
    Dual,
    Store,
    metrics,
    rank_in_sets,
    sets_of,
    wallet_macro,
)
from m5v2_eval_baselines import META, RT, set_metrics  # noqa: E402
from m5v2_wave3_audit import (  # noqa: E402
    FEE_COLS,
    SANDWICH_SPECIFIC,
    BipartiteWalletPoolGNN,
)

DEV = torch.device("cuda" if torch.cuda.is_available() else "cpu")
EPOCH_GRID = [10, 20, 30, 45]


def preload_gpu(store: Store, st: dict, active_idx: np.ndarray):
    u = np.unique(active_idx)
    S = np.clip((store.S[u] - st["sm"]) / st["ss"] * store.Sm[u][..., None], -6, 6)
    P = np.clip((store.P[u] - st["pm"]) / st["ps"] * store.Pm[u][..., None], -6, 6)
    X = np.where(store.Xnan[u], 0.0, (store.X[u] - st["xm"]) / st["xs"])
    X = np.concatenate([np.clip(X, -6, 6), store.Xnan[u].astype(np.float32)], 1)
    remap = np.full(len(store.S), -1, dtype=np.int64)
    remap[u] = np.arange(len(u), dtype=np.int64)
    buf = (
        torch.as_tensor(np.ascontiguousarray(S), dtype=torch.float32, device=DEV),
        torch.as_tensor(np.ascontiguousarray(store.Sm[u]), dtype=torch.bool, device=DEV),
        torch.as_tensor(np.ascontiguousarray(P), dtype=torch.float32, device=DEV),
        torch.as_tensor(np.ascontiguousarray(store.Pm[u]), dtype=torch.bool, device=DEV),
        torch.as_tensor(np.ascontiguousarray(X), dtype=torch.float32, device=DEV),
        remap,
    )
    del S, P, X
    return buf


def slice_gpu(buf, ii: np.ndarray):
    S, Sm, P, Pm, X, remap = buf
    idx = torch.as_tensor(remap[ii], dtype=torch.long, device=DEV)
    s_b, sm_b, p_b, pm_b, x_b = S[idx], Sm[idx], P[idx], Pm[idx], X[idx]
    lb = max(1, int(sm_b.sum(1).max().item()))
    pb = max(1, int(pm_b.sum(1).max().item()))
    return s_b[:, :lb], sm_b[:, :lb], p_b[:, :pb], pm_b[:, :pb], x_b


def train_eval_net(store: Store, tr_sets, ev_sets, kind: str, epochs_list, seed: int, lr: float = 1e-3, bs: int = 64):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tr_idx = np.unique(np.concatenate(tr_sets))
    ev_all = np.concatenate(ev_sets) if ev_sets else np.array([], int)
    active = np.concatenate([tr_idx, ev_all]) if len(ev_all) else tr_idx
    buf = preload_gpu(store, store.norm(tr_idx), active)
    ds, dp, dx = store.S.shape[2], store.P.shape[2], 2 * store.X.shape[1]
    if kind == "gnn":
        model = BipartiteWalletPoolGNN(dp, dx).to(DEV)
    else:
        model = Dual(ds, dp, dx, VARIANTS[kind]).to(DEV)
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
            sc = model(*slice_gpu(buf, ii))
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
                    model(*slice_gpu(buf, ev_all[k:k + 1024])).float().cpu().numpy()
                    for k in range(0, len(ev_all), 1024)
                ])
    del buf, model, opt, sched
    if DEV.type == "cuda":
        torch.cuda.empty_cache()
    gc.collect()
    return out


def pick_epochs_nested(store: Store, tr_sets, tr_grps, kind: str, seed: int = 0) -> int:
    n_spl = min(4, len(np.unique(tr_grps)))
    res = {e: [] for e in EPOCH_GRID}
    for itr, iva in GroupKFold(n_spl).split(np.zeros(len(tr_sets)), groups=tr_grps):
        o = train_eval_net(store, [tr_sets[i] for i in itr], [tr_sets[i] for i in iva], kind, EPOCH_GRID, seed)
        yv = np.concatenate([np.r_[1, np.zeros(len(tr_sets[i]) - 1)] for i in iva])
        sv = np.concatenate([np.full(len(tr_sets[i]), k) for k, i in enumerate(iva)])
        for e, sc in o.items():
            res[e].append((set_metrics(sc, yv, sv)[0], average_precision_score(yv, sc)))
    summ = {e: (float(np.mean([a for a, _ in v])), float(np.mean([b for _, b in v]))) for e, v in res.items()}
    return int(max(summ, key=lambda e: summ[e]))


def fit_gbdt_inner(X, y, groups, seed=0):
    grid = [
        dict(max_depth=d, learning_rate=lr, max_iter=it, l2_regularization=1.0, min_samples_leaf=msl)
        for d in (2, 3, 4) for lr in (0.03, 0.1) for it in (100, 300) for msl in (10, 30)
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
    return best


def run_gbdt_5fold(X: np.ndarray, sets, y, ss, ws, grp, seeds: int = 5):
    offs = np.cumsum([0] + [len(s) for s in sets])
    sc = np.zeros(len(y))
    for tr, va in GroupKFold(5).split(np.zeros(len(sets)), groups=grp):
        tri = np.concatenate([sets[i] for i in tr])
        vai = np.concatenate([sets[i] for i in va])
        ytr = np.concatenate([np.r_[1, np.zeros(len(sets[i]) - 1)] for i in tr])
        gtr = np.concatenate([np.full(len(sets[i]), grp[i]) for i in tr])
        pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
        g = fit_gbdt_inner(X[tri], ytr, gtr)
        sc[pos] = np.mean([
            HistGradientBoostingClassifier(random_state=s, **g).fit(X[tri], ytr).predict_proba(X[vai])[:, 1]
            for s in range(seeds)
        ], axis=0)
    return sc, metrics(sc, y, ss) | wallet_macro(sc, y, ss, ws)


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


def run_regime(name: str, M: pd.DataFrame, store: Store, t0: float, seeds: int = 5) -> dict:
    print(f"\n================ [HPC-2] REGIME: {name} ================", flush=True)
    sets, y, ss, ws = sets_of(M, store)
    grp = np.array([M[M.set == s0].tgt_wallet.iloc[0] for s0 in sorted(M.set.unique())])
    offs = np.cumsum([0] + [len(s) for s in sets])
    set_sizes = np.array([len(s) for s in sets], dtype=float)

    X_full = np.nan_to_num(store.X, nan=-1.0)
    X_ctx = np.nan_to_num(np.concatenate([store.X, store.ctx], axis=1), nan=-1.0)
    keep_nofee = [i for i, c in enumerate(store.static_cols) if c not in FEE_COLS]
    keep_onlyfee = [i for i, c in enumerate(store.static_cols) if c in FEE_COLS]
    keep_zheng = [i for i, c in enumerate(store.static_cols) if c not in SANDWICH_SPECIFIC]

    out = {
        "n_sets": int(len(sets)),
        "n_wallets": int(len(np.unique(grp))),
        "chance_hit1": float((1.0 / set_sizes).mean()),
        "chance_rank": float(((set_sizes + 1.0) / 2.0).mean()),
        "models": {},
        "fee_ablation_5fold": {},
        "nested_epochs_chosen": {},
    }

    # Tabular & external tabular baselines
    sc_g, res_g = run_gbdt_5fold(X_full, sets, y, ss, ws, grp, seeds=seeds)
    out["models"]["gbdt"] = res_g
    print(f"[{name}] gbdt           W={res_g['wallet_macro_hit1']:.3f} S={res_g['hit1']:.3f} R={res_g['mean_rank']:.2f} AP={res_g['auprc']:.3f} t={time.time()-t0:.0f}s", flush=True)

    sc_gc, res_gc = run_gbdt_5fold(X_ctx, sets, y, ss, ws, grp, seeds=seeds)
    out["models"]["gbdt_ctx"] = res_gc
    print(f"[{name}] gbdt_ctx       W={res_gc['wallet_macro_hit1']:.3f} S={res_gc['hit1']:.3f} R={res_gc['mean_rank']:.2f} AP={res_gc['auprc']:.3f} t={time.time()-t0:.0f}s", flush=True)

    _, res_nofee = run_gbdt_5fold(X_full[:, keep_nofee], sets, y, ss, ws, grp, seeds=seeds)
    _, res_onlyfee = run_gbdt_5fold(X_full[:, keep_onlyfee], sets, y, ss, ws, grp, seeds=seeds)
    out["fee_ablation_5fold"] = {
        "full_32feat": res_g,
        "without_fee_27feat": res_nofee,
        "only_fee_5feat": res_onlyfee,
        "delta_wallet_macro_pp": round(100.0 * (res_nofee["wallet_macro_hit1"] - res_g["wallet_macro_hit1"]), 2),
        "delta_set_hit1_pp": round(100.0 * (res_nofee["hit1"] - res_g["hit1"]), 2),
        "delta_auprc": round(res_nofee["auprc"] - res_g["auprc"], 4),
    }
    print(f"[{name}] fee_ablation   dW={out['fee_ablation_5fold']['delta_wallet_macro_pp']:+.1f}pp dS={out['fee_ablation_5fold']['delta_set_hit1_pp']:+.1f}pp", flush=True)

    res_z_rf = run_rf_5fold(X_full[:, keep_zheng], sets, y, ss, ws, grp, seeds=seeds)
    _, res_z_gbdt = run_gbdt_5fold(X_full[:, keep_zheng], sets, y, ss, ws, grp, seeds=seeds)
    out["models"]["ext_zheng2026_rf"] = res_z_rf
    out["models"]["ext_zheng2026_gbdt"] = res_z_gbdt
    print(f"[{name}] ext_zheng_rf   W={res_z_rf['wallet_macro_hit1']:.3f} S={res_z_rf['hit1']:.3f} R={res_z_rf['mean_rank']:.2f} AP={res_z_rf['auprc']:.3f}", flush=True)
    print(f"[{name}] ext_zheng_gbdt W={res_z_gbdt['wallet_macro_hit1']:.3f} S={res_z_gbdt['hit1']:.3f} R={res_z_gbdt['mean_rank']:.2f} AP={res_z_gbdt['auprc']:.3f}", flush=True)

    # All neural variants + SandWatch-adapted Bipartite GNN under strict nested CV
    for kind in ("pool", "seq", "dual", "static_mlp", "gnn", "hybrid"):
        sc_net = np.zeros(len(y))
        eps = []
        for fold, (tr, va) in enumerate(GroupKFold(5).split(np.zeros(len(sets)), groups=grp)):
            tr_s = [sets[i] for i in tr]
            va_s = [sets[i] for i in va]
            pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
            best_e = pick_epochs_nested(store, tr_s, grp[tr], kind, seed=fold)
            eps.append(best_e)
            sc_net[pos] = np.mean(
                [train_eval_net(store, tr_s, va_s, kind, [best_e], s)[best_e] for s in range(seeds)],
                axis=0,
            )
        label = "ext_sandwatch_gnn_nested" if kind == "gnn" else f"{kind}_nested"
        res_k = metrics(sc_net, y, ss) | wallet_macro(sc_net, y, ss, ws)
        out["models"][label] = res_k
        out["nested_epochs_chosen"][label] = eps
        print(f"[{name}] {label:24s} ep={eps} W={res_k['wallet_macro_hit1']:.3f} S={res_k['hit1']:.3f} R={res_k['mean_rank']:.2f} AP={res_k['auprc']:.3f} t={time.time()-t0:.0f}s", flush=True)
        if kind == "hybrid":
            ens = rank_in_sets(sc_g, ss) + rank_in_sets(sc_net, ss) + 1e-6 * sc_g
            res_ens = metrics(ens, y, ss) | wallet_macro(ens, y, ss, ws)
            out["models"]["gbdt+hybrid_nested_rankavg"] = res_ens
            print(f"[{name}] {'gbdt+hybrid_nested':24s} W={res_ens['wallet_macro_hit1']:.3f} S={res_ens['hit1']:.3f} R={res_ens['mean_rank']:.2f} AP={res_ens['auprc']:.3f}", flush=True)
            ens_ctx = rank_in_sets(sc_gc, ss) + rank_in_sets(sc_net, ss) + 1e-6 * sc_gc
            res_ens_ctx = metrics(ens_ctx, y, ss) | wallet_macro(ens_ctx, y, ss, ws)
            out["models"]["gbdt_ctx+hybrid_nested_rankavg"] = res_ens_ctx
            print(f"[{name}] {'gbdt_ctx+hybrid_nested':24s} W={res_ens_ctx['wallet_macro_hit1']:.3f} S={res_ens_ctx['hit1']:.3f} R={res_ens_ctx['mean_rank']:.2f} AP={res_ens_ctx['auprc']:.3f}", flush=True)

    return out


def run_bot_controls(build_dir: Path, t0: float, seeds: int = 5) -> dict:
    print("\n================ [HPC-2] OTHERBOT & HIGHFEE (2,314 clusters) ================", flush=True)
    keys = sorted(c[2:] for c in pq.read_schema(build_dir / "windows.parquet").names if c.startswith("m_"))
    cols = ["f_" + k for k in keys if k not in RT]
    meta = pq.read_table(build_dir / "windows.parquet", columns=META + ["f_log_fee_med"]).to_pandas()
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
        F = pq.read_table(build_dir / "windows.parquet", columns=["wid"] + cols, filters=[("wid", "in", need)]).to_pandas()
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

        _, r_full = run_gbdt_5fold(X_all, sets, y, ss_arr, ws_arr, grp, seeds=seeds)
        _, r_nofee = run_gbdt_5fold(X_all[:, keep_nofee], sets, y, ss_arr, ws_arr, grp, seeds=seeds)
        r_z_rf = run_rf_5fold(X_all[:, keep_zheng], sets, y, ss_arr, ws_arr, grp, seeds=seeds)
        _, r_z_gbdt = run_gbdt_5fold(X_all[:, keep_zheng], sets, y, ss_arr, ws_arr, grp, seeds=seeds)
        out[name] = {
            "n_sets": int(len(sets)),
            "n_wallets": int(len(np.unique(grp))),
            "chance_hit1": float(np.mean([1.0 / len(s) for s in sets])),
            "gbdt_full": r_full,
            "gbdt_without_fee": r_nofee,
            "ext_zheng2026_rf": r_z_rf,
            "ext_zheng2026_gbdt": r_z_gbdt,
        }
        print(f"[{name}] gbdt_full  W={r_full['wallet_macro_hit1']:.3f} S={r_full['hit1']:.3f} AP={r_full['auprc']:.3f} | nofee W={r_nofee['wallet_macro_hit1']:.3f} | zheng_rf W={r_z_rf['wallet_macro_hit1']:.3f} t={time.time()-t0:.0f}s", flush=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", type=Path, required=True)
    ap.add_argument("--seq", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seeds", type=int, default=5)
    a = ap.parse_args()

    t0 = time.time()
    print(f"[HPC-2] Device={DEV} | build={a.build} | seq={a.seq}", flush=True)
    M_std = pd.read_parquet(a.seq / "sets_std.parquet")
    M_hard = pd.read_parquet(a.seq / "sets_hard.parquet")
    wids = sorted(set(M_std.wid) | set(M_hard.wid))
    store = Store(a.seq, a.build, wids)
    print(f"[HPC-2] Loaded Store: {len(wids)} windows, X={store.X.shape}, S={store.S.shape}, P={store.P.shape}", flush=True)

    res = {
        "version": "hpc2-rq4-2314-nested-v2",
        "device": str(DEV),
        "build_dir": str(a.build),
        "seq_dir": str(a.seq),
        "std": run_regime("std", M_std, store, t0, seeds=a.seeds),
        "hard": run_regime("hard", M_hard, store, t0, seeds=a.seeds),
        "bot_controls": run_bot_controls(a.build, t0, seeds=a.seeds),
        "runtime_s": round(time.time() - t0, 1),
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"[HPC-2] DONE in {res['runtime_s']}s -> {a.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
