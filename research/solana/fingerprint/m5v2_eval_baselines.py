#!/usr/bin/env python3
"""M5 v2, step 2: can attacker wallets be recognised from behaviour, with the activity shortcut removed?

Two tasks, both on matched sets (one target window + up to K neg windows from the same cluster and activity bin):
  T1 masked : windows with a main-class case, features computed after removing the case legs; only windows with
              at least one swap left (sets from matched.parquet, built with the masked activity bin).
  T2 elsewhere : windows of main-class attacker wallets in clusters where they have no strict case of any class;
              negatives drawn here with the full activity bin (no legs to remove).
Train on the dev half, test once on the holdout half (the strict rule's split). Because one wallet can appear in
both halves, results are also given for holdout sets whose target wallet has no target window in dev ("unseen").
Metrics: hit@1 and mean rank of the target inside its set (chance about 1/(K+1) and (K+2)/2; ties count half),
pooled AUPRC. 95% intervals: bootstrap over holdout sets (1,000 draws). Models: count of swaps, logistic regression,
gradient boosting (settings by 5-fold CV on dev grouped by wallet, then 10 seeds).
Feature groups: count; behaviour (all but round-trip-like counts); all.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

RT = {"rt_like", "rt_like_per_swap"}
META = ["wid", "range", "split", "wallet", "label", "n_main_cases", "n_other_cases", "act_bin", "f_n_swaps", "m_n_swaps"]


def set_metrics(score, y, sets):
    hits, ranks = [], []
    for s in np.unique(sets):
        m = sets == s
        sc, yy = score[m], y[m]
        p = sc[yy == 1][0]
        r = 1 + (sc[yy == 0] > p).sum() + 0.5 * (sc[yy == 0] == p).sum()
        ranks.append(r)
        hits.append(1.0 if r == 1 else 0.0)
    return float(np.mean(hits)), float(np.mean(ranks))


def boot(score, y, sets, draws=1000, seed=0):
    rng = np.random.default_rng(seed)
    us = np.unique(sets)
    idx = {s: np.where(sets == s)[0] for s in us}
    out = []
    for _ in range(draws):
        pick = rng.choice(us, size=len(us), replace=True)
        ii = np.concatenate([idx[s] for s in pick])
        ss = np.concatenate([np.full(len(idx[s]), j) for j, s in enumerate(pick)])
        h, r = set_metrics(score[ii], y[ii], ss)
        out.append((h, r, average_precision_score(y[ii], score[ii])))
    a = np.array(out)
    return [[float(np.percentile(a[:, k], 2.5)), float(np.percentile(a[:, k], 97.5))] for k in range(3)]


def fit_gbdt(X, y, groups, seed=0):
    grid = [dict(max_depth=d, learning_rate=lr, max_iter=it, l2_regularization=1.0, min_samples_leaf=msl)
            for d in (2, 3, 4) for lr in (0.03, 0.1) for it in (100, 300) for msl in (10, 30)]
    best, best_s = None, -1.0
    n_spl = min(5, len(np.unique(groups[y == 1])))
    for g in grid:
        s = []
        for tr, va in GroupKFold(n_splits=n_spl).split(X, y, groups):
            if y[va].sum() == 0 or y[tr].sum() == 0:
                continue
            m = HistGradientBoostingClassifier(random_state=seed, **g).fit(X[tr], y[tr])
            s.append(average_precision_score(y[va], m.predict_proba(X[va])[:, 1]))
        if s and np.mean(s) > best_s:
            best, best_s = g, float(np.mean(s))
    return best, best_s


def build_t2(meta, k, seed):
    rng = np.random.default_rng(seed)
    att = set(meta.loc[meta.label == "pos", "wallet"])
    tgt = meta[meta.wallet.isin(att) & (meta.n_main_cases == 0) & (meta.n_other_cases == 0)]
    neg = meta[meta.label == "neg"]
    pool = {key: g.wid.to_numpy() for key, g in neg.groupby(["range", "act_bin"])}
    rows = []
    for t in tgt.itertuples():
        cand = pool.get((t.range, t.act_bin), np.array([]))
        pick = rng.choice(cand, size=min(k, len(cand)), replace=False) if len(cand) else []
        if len(pick) == 0:
            continue
        rows.append((t.wid, t.wid, 1, t.range, t.split, t.wallet))
        rows += [(t.wid, p, 0, t.range, t.split, t.wallet) for p in pick]
    import pandas as pd
    return pd.DataFrame(rows, columns=["set", "wid", "label", "range", "split", "tgt_wallet"])


def run_task(name, M, F, pre, keys, seeds, res):
    tr, te = M[M.split == "dev"], M[M.split == "holdout"]
    dev_wallets = set(tr.loc[tr.label == 1, "tgt_wallet"])
    unseen = ~te.tgt_wallet.isin(dev_wallets).to_numpy()
    groups = {"count": ["n_swaps"], "behaviour": [k for k in keys if k not in RT], "all": keys}
    for gname, cols in groups.items():
        cc = [pre + c for c in cols]
        Xtr = F.loc[tr.wid, cc].to_numpy(float); ytr = tr.label.to_numpy(); gtr = tr.tgt_wallet.to_numpy()
        Xte = F.loc[te.wid, cc].to_numpy(float); yte = te.label.to_numpy(); ste = te.set.to_numpy()
        models = {"logistic": [make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, class_weight="balanced"))
                               .fit(Xtr, ytr).predict_proba(Xte)[:, 1]]}
        if gname == "count":
            models = {"count_score": [Xte[:, 0]]}
        else:
            g, cv = fit_gbdt(Xtr, ytr, gtr)
            models["gbdt"] = [HistGradientBoostingClassifier(random_state=s, **g).fit(Xtr, ytr).predict_proba(Xte)[:, 1]
                              for s in range(seeds)]
        for mname, scores in models.items():
            sc = np.mean(scores, axis=0)
            h, r = set_metrics(sc, yte, ste)
            ci = boot(sc, yte, ste)
            hu, ru = set_metrics(sc[unseen], yte[unseen], ste[unseen]) if unseen.any() else (None, None)
            ciu = boot(sc[unseen], yte[unseen], ste[unseen]) if unseen.any() else None
            row = {"task": name, "features": gname, "model": mname, "hit1": h, "ci_hit1": ci[0], "mean_rank": r,
                   "ci_rank": ci[1], "auprc": float(average_precision_score(yte, sc)), "ci_auprc": ci[2],
                   "unseen_hit1": hu, "unseen_ci_hit1": ciu[0] if ciu else None, "unseen_mean_rank": ru,
                   "n_unseen_sets": int(len(np.unique(ste[unseen])))}
            if mname == "gbdt":
                row.update(gbdt_params=g, gbdt_cv_auprc_dev=cv,
                           seed_sd_auprc=float(np.std([average_precision_score(yte, s) for s in scores])))
            res["results"].append(row)
            print(f"{name:9s} {gname:9s} {mname:11s} hit@1 {h:.3f} [{ci[0][0]:.3f},{ci[0][1]:.3f}] rank {r:5.2f} "
                  f"AUPRC {row['auprc']:.3f} | unseen hit@1 {hu if hu is None else round(hu, 3)} (n={row['n_unseen_sets']})", flush=True)
    k1 = te.groupby("set").size()
    res["n"][name] = {"dev_sets": int(tr.set.nunique()), "holdout_sets": int(te.set.nunique()),
                      "holdout_unseen_sets": int(len(np.unique(te.set.to_numpy()[unseen]))),
                      "dev_target_wallets": len(dev_wallets), "holdout_target_wallets": int(te.tgt_wallet.nunique()),
                      "chance_hit1": float((1 / k1).mean()), "chance_rank": float(((k1 + 1) / 2).mean()),
                      "holdout_pos_share": float(te.label.mean())}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--k", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261214)
    a = ap.parse_args()
    meta = pq.read_table(a.data / "windows.parquet", columns=META).to_pandas()
    wallet_of = dict(zip(meta.wid, meta.wallet))

    M1 = pq.read_table(a.data / "matched.parquet").to_pandas()
    keep = set(meta.loc[(meta.label == "pos") & (meta.m_n_swaps > 0), "wid"])
    M1 = M1[M1.set.isin(keep)].copy()
    M1["tgt_wallet"] = M1.set.map(wallet_of)
    M1 = M1[M1.groupby("set").label.transform("size") > 1]
    M2 = build_t2(meta, a.k, a.seed)

    need = sorted(set(M1.wid) | set(M2.wid))
    schema = pq.read_schema(a.data / "windows.parquet")
    keys = sorted(c[2:] for c in schema.names if c.startswith("m_"))
    F = pq.read_table(a.data / "windows.parquet", columns=["wid"] + ["f_" + k for k in keys] + ["m_" + k for k in keys],
                      filters=[("wid", "in", need)]).to_pandas().set_index("wid").fillna(-1.0)
    res = {"n": {}, "results": [], "features": keys}
    run_task("T1_masked", M1, F, "m_", keys, a.seeds, res)
    run_task("T2_elsewhere", M2, F, "f_", keys, a.seeds, res)
    print(json.dumps(res["n"], indent=1))
    a.out.write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
