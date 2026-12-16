#!/usr/bin/env python3
"""M5 v2, step 3: does the dual model (swap sequence + wallet-pool neighbourhood) beat GBDT on T2?

Inputs: seq_v1 (m5v2_seq_extract.py) and build_v1/windows.parquet (window features used by the step-2 GBDT).
Branches:
  seq    : Transformer encoder over the wallet's swaps in the cluster (per-swap context features), mean+max+attn pool;
  pool   : attention pooling over the pools the wallet traded in (pool context + the wallet's role in the pool);
  static : MLP over the step-2 window features (behaviour group).
Variants: seq, pool, dual (seq+pool, the analogue of our HGT+sequence model), hybrid (dual+static), static_mlp.
Training: minibatches of whole sets, listwise loss (softmax over the set, target = attacker window), AdamW.
Number of epochs: chosen by 5-fold CV on dev grouped by target wallet (mean hit@1, ties by AUPRC); then 10 seeds on
all of dev, averaged, scored once on holdout. Same metrics and bootstrap as step 2 (set_metrics, boot).
Protocol B (wallet-disjoint): dev and holdout pooled, 5 folds grouped by target wallet; every fold refits GBDT
(grid by inner CV) and the neural variants (epochs from protocol A), 5 seeds each.
Also: GBDT on window features + per-window aggregates of the sequence/pool context ("gbdt_ctx"), to separate the
value of the new inputs from the value of the architecture, and a rank-average of GBDT and hybrid.
"""
from __future__ import annotations

import argparse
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
from scipy.stats import rankdata
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).parent))
from m5v2_eval_baselines import RT, boot, fit_gbdt, set_metrics  # noqa: E402

L_MAX, P_MAX = 128, 16
import os
DEV = torch.device(os.environ.get("M5_DEVICE", "cuda" if torch.cuda.is_available() else "cpu"))
torch.set_num_threads(int(os.environ.get("M5_THREADS", "4")))
EPOCH_GRID = [5, 10, 20, 30, 45, 60]


# ----------------------------------------------------------------------------- data
class Store:
    def __init__(self, seq_dir: Path, build_dir: Path, wids: list[str]):
        em = json.loads((seq_dir / "extract_meta.json").read_text())
        self.seq_cols, self.pool_cols = em["seq_cols"], em["pool_cols"]
        seq = pq.read_table(seq_dir / "seq.parquet").to_pandas()
        pools = pq.read_table(seq_dir / "pools.parquet").to_pandas()
        keys = sorted(c[2:] for c in pq.read_schema(seq_dir / "static_f.parquet").names if c.startswith("f_"))
        self.static_cols = ["f_" + k for k in keys if k not in RT]
        F = pq.read_table(seq_dir / "static_f.parquet", columns=["wid"] + self.static_cols).to_pandas().set_index("wid")
        self.idx = {w: i for i, w in enumerate(wids)}
        n = len(wids)
        self.S = np.zeros((n, L_MAX, len(self.seq_cols)), np.float32)
        self.Sm = np.zeros((n, L_MAX), bool)
        self.P = np.zeros((n, P_MAX, len(self.pool_cols)), np.float32)
        self.Pm = np.zeros((n, P_MAX), bool)
        self.len = np.zeros(n, int)
        for w, g in seq.groupby("wid", sort=False):
            i = self.idx.get(w)
            if i is None:
                continue
            x = g.sort_values("t")[self.seq_cols].to_numpy(np.float32)
            self.len[i] = len(x)
            if len(x) > L_MAX:  # keep order, spread evenly
                x = x[np.linspace(0, len(x) - 1, L_MAX).round().astype(int)]
            self.S[i, :len(x)] = x
            self.Sm[i, :len(x)] = True
        for w, g in pools.groupby("wid", sort=False):
            i = self.idx.get(w)
            if i is None:
                continue
            x = g.sort_values("p_w_n", ascending=False)[self.pool_cols].to_numpy(np.float32)[:P_MAX]
            self.P[i, :len(x)] = x
            self.Pm[i, :len(x)] = True
        self.X = F.loc[wids, self.static_cols].to_numpy(np.float32)
        self.Xnan = np.isnan(self.X)
        # per-window aggregates of the new context, for gbdt_ctx
        agg = []
        for i in range(n):
            s, m = self.S[i], self.Sm[i]
            p, pm = self.P[i], self.Pm[i]
            a = np.concatenate([s[m].mean(0) if m.any() else np.full(s.shape[1], np.nan),
                                s[m].max(0) if m.any() else np.full(s.shape[1], np.nan),
                                p[pm].mean(0) if pm.any() else np.full(p.shape[1], np.nan)])
            agg.append(a)
        self.ctx = np.array(agg, np.float32)

    def norm(self, train_idx: np.ndarray):
        """z-score stats from training windows only."""
        s = self.S[train_idx][self.Sm[train_idx]]
        p = self.P[train_idx][self.Pm[train_idx]]
        x = np.where(self.Xnan[train_idx], np.nan, self.X[train_idx])
        st = dict(sm=s.mean(0), ss=s.std(0) + 1e-4, pm=p.mean(0), ps=p.std(0) + 1e-4,
                  xm=np.nanmean(x, 0), xs=np.nanstd(x, 0) + 1e-4)
        st["xm"] = np.nan_to_num(st["xm"])
        st["xs"] = np.nan_to_num(st["xs"], nan=1.0)
        return st

    def tensors(self, ii: np.ndarray, st: dict):
        lb = max(1, int(self.Sm[ii].sum(1).max()))  # trim padding to the longest sequence in the batch
        pb = max(1, int(self.Pm[ii].sum(1).max()))
        S, P, Sm, Pm = self._tensors(ii, st)
        return S[:, :lb], Sm[:, :lb], P[:, :pb], Pm[:, :pb], self._x

    def _tensors(self, ii: np.ndarray, st: dict):
        S = (self.S[ii] - st["sm"]) / st["ss"] * self.Sm[ii][..., None]
        P = (self.P[ii] - st["pm"]) / st["ps"] * self.Pm[ii][..., None]
        X = np.where(self.Xnan[ii], 0.0, (self.X[ii] - st["xm"]) / st["xs"])
        X = np.concatenate([np.clip(X, -6, 6), self.Xnan[ii].astype(np.float32)], 1)
        t = lambda a, d=torch.float32: torch.as_tensor(np.ascontiguousarray(a), dtype=d, device=DEV)
        self._x = t(X)
        return t(np.clip(S, -6, 6)), t(np.clip(P, -6, 6)), t(self.Sm[ii], torch.bool), t(self.Pm[ii], torch.bool)


# ----------------------------------------------------------------------------- model
class AttnPool(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.q = nn.Linear(d, 1)

    def forward(self, h, m):
        a = self.q(h).squeeze(-1).masked_fill(~m, -1e4)
        w = torch.softmax(a, -1) * m.any(-1, keepdim=True)
        return (w.unsqueeze(-1) * h).sum(1)


class Dual(nn.Module):
    def __init__(self, ds, dp, dx, use, d=64, drop=0.2):
        super().__init__()
        self.use = use
        out = 0
        if "seq" in use:
            self.se = nn.Sequential(nn.Linear(ds, d), nn.GELU(), nn.Linear(d, d))
            layer = nn.TransformerEncoderLayer(d, 4, 2 * d, drop, batch_first=True, norm_first=True)
            self.enc = nn.TransformerEncoder(layer, 2, enable_nested_tensor=False)
            self.sp = AttnPool(d)
            out += 3 * d + 1
        if "pool" in use:
            self.pe = nn.Sequential(nn.Linear(dp, d), nn.GELU(), nn.Dropout(drop), nn.Linear(d, d), nn.GELU())
            self.pp = AttnPool(d)
            out += 2 * d
        if "static" in use:
            self.xe = nn.Sequential(nn.Linear(dx, d), nn.GELU(), nn.Dropout(drop), nn.Linear(d, d), nn.GELU())
            out += d
        self.head = nn.Sequential(nn.LayerNorm(out), nn.Dropout(drop), nn.Linear(out, d), nn.GELU(), nn.Linear(d, 1))

    def forward(self, S, Sm, P, Pm, X):
        z = []
        if "seq" in self.use:
            h = self.enc(self.se(S), src_key_padding_mask=~Sm)
            m = Sm.unsqueeze(-1).float()
            n = m.sum(1).clamp(min=1)
            z += [(h * m).sum(1) / n, h.masked_fill(~Sm.unsqueeze(-1), -1e4).max(1).values * (n > 0).float(),
                  self.sp(h, Sm), torch.log1p(m.sum(1))]
        if "pool" in self.use:
            h = self.pe(P)
            m = Pm.unsqueeze(-1).float()
            z += [(h * m).sum(1) / m.sum(1).clamp(min=1), self.pp(h, Pm)]
        if "static" in self.use:
            z.append(self.xe(X))
        return self.head(torch.cat(z, -1)).squeeze(-1)


VARIANTS = {"seq": ("seq",), "pool": ("pool",), "dual": ("seq", "pool"), "hybrid": ("seq", "pool", "static"),
            "static_mlp": ("static",)}


def train_eval(store, tr_sets, ev_sets, use, epochs_list, seed, lr=1e-3, bs=16):
    """tr_sets/ev_sets: list of index arrays (window rows, target first). Returns {epochs: scores per ev window}."""
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tr_idx = np.unique(np.concatenate(tr_sets))
    st = store.norm(tr_idx)
    ds, dp, dx = store.S.shape[2], store.P.shape[2], 2 * store.X.shape[1]
    model = Dual(ds, dp, dx, use).to(DEV)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    E = max(epochs_list)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=E * ((len(tr_sets) + bs - 1) // bs), pct_start=0.1)
    ev_all = np.concatenate(ev_sets) if ev_sets else np.array([], int)
    out = {}
    for ep in range(1, E + 1):
        model.train()
        for b in range(0, len(tr_sets), bs):
            if b == 0:
                order = rng.permutation(len(tr_sets))
            chunk = [tr_sets[j] for j in order[b:b + bs]]
            ii = np.concatenate(chunk)
            sc = model(*store.tensors(ii, st))
            loss, o = 0.0, 0
            for c in chunk:
                s = sc[o:o + len(c)]
                loss = loss + Fn.cross_entropy(s.unsqueeze(0), torch.zeros(1, dtype=torch.long, device=DEV))
                o += len(c)
            opt.zero_grad()
            (loss / len(chunk)).backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
        if ep in epochs_list and len(ev_all):
            model.eval()
            with torch.no_grad():
                out[ep] = np.concatenate([model(*store.tensors(ev_all[k:k + 512], st)).float().cpu().numpy()
                                          for k in range(0, len(ev_all), 512)])
    return out


def sets_of(M: pd.DataFrame, store: Store):
    """list of window-index arrays (target first) + aligned label / set arrays for the flattened order."""
    out, ys, ss, ws = [], [], [], []
    for s, g in M.groupby("set", sort=True):
        g = g.sort_values("label", ascending=False)
        out.append(np.array([store.idx[w] for w in g.wid]))
        ys.append(g.label.to_numpy())
        ss.append(np.full(len(g), s))
        ws.append(np.full(len(g), g.tgt_wallet.iloc[0]))
    return out, np.concatenate(ys), np.concatenate(ss), np.concatenate(ws)


def metrics(sc, y, sets, unseen=None):
    h, r = set_metrics(sc, y, sets)
    ci = boot(sc, y, sets)
    row = {"hit1": h, "ci_hit1": ci[0], "mean_rank": r, "auprc": float(average_precision_score(y, sc)), "ci_auprc": ci[2],
           "n_sets": int(len(np.unique(sets)))}
    if unseen is not None and unseen.any():
        hu, ru = set_metrics(sc[unseen], y[unseen], sets[unseen])
        row.update(unseen_hit1=hu, unseen_ci_hit1=boot(sc[unseen], y[unseen], sets[unseen])[0],
                   n_unseen_sets=int(len(np.unique(sets[unseen]))))
    return row


def wallet_macro(sc, y, sets, wallets, draws=1000, seed=0):
    """hit@1 averaged per target wallet first (each wallet weighs the same); bootstrap over wallets."""
    per = {}
    for s0 in np.unique(sets):
        m = sets == s0
        p = sc[m][y[m] == 1][0]
        per.setdefault(wallets[m][0], []).append(float((sc[m][y[m] == 0] >= p).sum() == 0))
    v = np.array([np.mean(x) for x in per.values()])
    rng = np.random.default_rng(seed)
    bs = [rng.choice(v, len(v)).mean() for _ in range(draws)]
    return {"wallet_macro_hit1": float(v.mean()), "ci_wallet_macro_hit1": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
            "n_wallets": int(len(v))}


def pick_epochs(store, M_dev, use, seed=0):
    sets, y, ss, w = sets_of(M_dev, store)
    grp = np.array([M_dev[M_dev.set == s0].tgt_wallet.iloc[0] for s0 in sorted(M_dev.set.unique())])
    res = {e: [] for e in EPOCH_GRID}
    for tr, va in GroupKFold(5).split(np.zeros(len(sets)), groups=grp):
        o = train_eval(store, [sets[i] for i in tr], [sets[i] for i in va], use, EPOCH_GRID, seed)
        yv = np.concatenate([np.r_[1, np.zeros(len(sets[i]) - 1)] for i in va])
        sv = np.concatenate([np.full(len(sets[i]), k) for k, i in enumerate(va)])
        for e, sc in o.items():
            res[e].append((set_metrics(sc, yv, sv)[0], average_precision_score(yv, sc)))
    summ = {e: (float(np.mean([a for a, _ in v])), float(np.mean([b for _, b in v]))) for e, v in res.items()}
    best = max(summ, key=lambda e: summ[e])
    return best, summ


def gbdt_scores(Xtr, ytr, gtr, Xte, seeds):
    g, cv = fit_gbdt(Xtr, ytr, gtr)
    return np.mean([HistGradientBoostingClassifier(random_state=s, **g).fit(Xtr, ytr).predict_proba(Xte)[:, 1]
                    for s in range(seeds)], 0), g


def rank_in_sets(sc, sets):
    out = np.empty_like(sc, dtype=float)
    for s in np.unique(sets):
        m = sets == s
        out[m] = rankdata(sc[m]) / m.sum()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", type=Path, required=True)
    ap.add_argument("--build", type=Path, required=True)
    ap.add_argument("--sets", choices=["std", "hard"], default="std")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--variants", default="seq,pool,dual,hybrid,static_mlp")
    ap.add_argument("--protocol_b", action="store_true")
    ap.add_argument("--b_only_from", type=Path, default=None, help="skip protocol A; take epochs from this result json")
    a = ap.parse_args()
    t0 = time.time()
    M = pd.read_parquet(a.seq / f"sets_{a.sets}.parquet")
    wids = sorted(set(M.wid))
    store = Store(a.seq, a.build, wids)
    print(f"device {DEV}; windows {len(wids)}; seq len median {np.median(store.len):.0f} p95 {np.percentile(store.len, 95):.0f}"
          f" max {store.len.max()}; truncated {(store.len > L_MAX).mean():.3f}", flush=True)
    dev, hol = M[M.split == "dev"], M[M.split == "holdout"]
    tr_sets, _, _, _ = sets_of(dev, store)
    te_sets, yte, ste, wte = sets_of(hol, store)
    unseen = ~np.isin(wte, dev.tgt_wallet.unique())
    te_idx = np.concatenate(te_sets)
    tr_idx = np.concatenate(tr_sets)
    ytr = np.concatenate([np.r_[1, np.zeros(len(s) - 1)] for s in tr_sets])
    gtr = np.concatenate([np.full(len(s), dev[dev.set == k].tgt_wallet.iloc[0]) for s, k in zip(tr_sets, sorted(dev.set.unique()))])
    res = {"sets": a.sets, "protocol_A": {}, "epochs": {}, "n": {"dev_sets": len(tr_sets), "holdout_sets": len(te_sets),
           "holdout_unseen_sets": int(len(np.unique(ste[unseen]))), "chance_hit1": float(np.mean([1 / len(s) for s in te_sets]))}}
    A = res["protocol_A"]
    neural = {}
    if a.b_only_from:
        res["epochs"] = json.loads(a.b_only_from.read_text())["epochs"]
        neural = {v: None for v in a.variants.split(",")}
    else:
        run_a(a, store, dev, tr_sets, te_sets, yte, ste, unseen, tr_idx, te_idx, ytr, gtr, res, neural, t0)
    if a.protocol_b:
        run_b(a, store, M, res, neural, t0)
    res["seconds"] = time.time() - t0
    res["device"] = str(DEV)
    a.out.write_text(json.dumps(res, indent=1))
    return 0


def run_a(a, store, dev, tr_sets, te_sets, yte, ste, unseen, tr_idx, te_idx, ytr, gtr, res, neural, t0):
    A = res["protocol_A"]
    # GBDT references on the same rows
    Xs_tr, Xs_te = np.nan_to_num(store.X[tr_idx], nan=-1.0), np.nan_to_num(store.X[te_idx], nan=-1.0)
    sc_g, g = gbdt_scores(Xs_tr, ytr, gtr, Xs_te, a.seeds)
    A["gbdt"] = metrics(sc_g, yte, ste, unseen) | {"params": g}
    Xc_tr = np.nan_to_num(np.concatenate([store.X[tr_idx], store.ctx[tr_idx]], 1), nan=-1.0)
    Xc_te = np.nan_to_num(np.concatenate([store.X[te_idx], store.ctx[te_idx]], 1), nan=-1.0)
    sc_gc, gc = gbdt_scores(Xc_tr, ytr, gtr, Xc_te, a.seeds)
    A["gbdt_ctx"] = metrics(sc_gc, yte, ste, unseen) | {"params": gc}
    for k in ("gbdt", "gbdt_ctx"):
        print(f"[A] {k:10s} hit@1 {A[k]['hit1']:.3f} {A[k]['ci_hit1']} AUPRC {A[k]['auprc']:.3f} unseen {A[k].get('unseen_hit1')}", flush=True)
    for v in a.variants.split(","):
        use = VARIANTS[v]
        best, summ = pick_epochs(store, dev, use)
        res["epochs"][v] = {"best": best, "cv": {str(e): s for e, s in summ.items()}}
        sc = np.mean([train_eval(store, tr_sets, te_sets, use, [best], seed)[best] for seed in range(a.seeds)], 0)
        neural[v] = sc
        A[v] = metrics(sc, yte, ste, unseen)
        print(f"[A] {v:10s} ep {best:2d} (cv {summ[best][0]:.3f}) hit@1 {A[v]['hit1']:.3f} {A[v]['ci_hit1']} "
              f"AUPRC {A[v]['auprc']:.3f} unseen {A[v].get('unseen_hit1')}  t={time.time() - t0:.0f}s", flush=True)
    for v in ("hybrid", "dual"):
        if v in neural:
            ens = rank_in_sets(sc_g, ste) + rank_in_sets(neural[v], ste) + 1e-6 * sc_g
            A[f"gbdt+{v}_rankavg"] = metrics(ens, yte, ste, unseen)
            print(f"[A] gbdt+{v} rank-avg hit@1 {A[f'gbdt+{v}_rankavg']['hit1']:.3f}", flush=True)


def run_b(a, store, M, res, neural, t0):
    allM = M.copy()
    sets, y, ss, ws = sets_of(allM, store)
    grp = np.array([allM[allM.set == s0].tgt_wallet.iloc[0] for s0 in sorted(allM.set.unique())])
    pooled = {k: np.zeros(len(y)) for k in ["gbdt", "gbdt_ctx"] + list(neural)}
    offs = np.cumsum([0] + [len(s) for s in sets])
    for fold, (tr, va) in enumerate(GroupKFold(5).split(np.zeros(len(sets)), groups=grp)):
        tri, vai = np.concatenate([sets[i] for i in tr]), np.concatenate([sets[i] for i in va])
        ytr_b = np.concatenate([np.r_[1, np.zeros(len(sets[i]) - 1)] for i in tr])
        gtr_b = np.concatenate([np.full(len(sets[i]), grp[i]) for i in tr])
        pos = np.concatenate([np.arange(offs[i], offs[i + 1]) for i in va])
        pooled["gbdt"][pos] = gbdt_scores(np.nan_to_num(store.X[tri], nan=-1.0), ytr_b, gtr_b,
                                          np.nan_to_num(store.X[vai], nan=-1.0), 5)[0]
        pooled["gbdt_ctx"][pos] = gbdt_scores(
            np.nan_to_num(np.concatenate([store.X[tri], store.ctx[tri]], 1), nan=-1.0), ytr_b, gtr_b,
            np.nan_to_num(np.concatenate([store.X[vai], store.ctx[vai]], 1), nan=-1.0), 5)[0]
        for v in neural:
            e = res["epochs"][v]["best"]
            pooled[v][pos] = np.mean([train_eval(store, [sets[i] for i in tr], [sets[i] for i in va], VARIANTS[v], [e], s)[e]
                                      for s in range(5)], 0)
        print(f"[B] fold {fold} done t={time.time() - t0:.0f}s", flush=True)
    res["protocol_B"] = {k: metrics(v, y, ss) | wallet_macro(v, y, ss, ws) for k, v in pooled.items()}
    np.savez_compressed(str(a.out).replace(".json", "_B_scores.npz"), y=y, sets=ss, wallets=ws,
                        **{k: v for k, v in pooled.items()})
    if "hybrid" in pooled:
        res["protocol_B"]["gbdt+hybrid_rankavg"] = metrics(ens_b := rank_in_sets(pooled["gbdt"], ss) + rank_in_sets(pooled["hybrid"], ss)
                                                            + 1e-6 * pooled["gbdt"], y, ss) | wallet_macro(ens_b, y, ss, ws)
    res["n"]["B_sets"] = len(sets)
    res["n"]["B_wallets"] = int(len(np.unique(grp)))
    for k, r in res["protocol_B"].items():
        print(f"[B] {k:22s} hit@1 {r['hit1']:.3f} {r['ci_hit1']} AUPRC {r['auprc']:.3f} wallet-macro {r['wallet_macro_hit1']:.3f} {r['ci_wallet_macro_hit1']}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
