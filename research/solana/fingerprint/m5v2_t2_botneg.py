#!/usr/bin/env python3
"""T2 against other bots: is the fingerprint specific to sandwich attackers, or does it mark any bot?

Targets: the T2 targets of step 2 (windows of main-class attacker wallets in clusters where they have no strict
case). Negatives, two kinds, up to K=20 per set from the same cluster (same activity bin first, then nearest bins):
  otherbot : windows of wallets that make other-class strict round trips (cross-slot / non-adjacent) somewhere and
             are never main-class attackers; label "amb" in build_v1. These are round-trip traders, mostly bots.
  highfee  : ordinary negative windows with median fee in the top decile of their cluster and >= 2 swaps.
Evaluation with GBDT on the behaviour features:
  transfer : model trained on the step-2 standard T2 dev sets, scored on the new holdout sets (does the existing
             score separate sandwich attackers from other bots?);
  trained  : model trained on the new dev sets, tested on the new holdout sets;
  disjoint : 5 folds grouped by target wallet over all sets (each model refit), wallet-macro hit@1.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.ensemble import HistGradientBoostingClassifier as H
from sklearn.metrics import average_precision_score as ap
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).parent))
from m5v2_eval_baselines import META, RT, boot, build_t2, fit_gbdt, set_metrics  # noqa: E402

K, SEED = 20, 20261214


def pick(cands: pd.DataFrame, act: int, k: int, rng) -> list[str]:
    if cands.empty:
        return []
    d = (cands.act_bin - act).abs().to_numpy()
    order = np.lexsort((rng.random(len(cands)), d))
    return list(cands.wid.to_numpy()[order[:k]])


def wallet_macro(sc, y, sets, wallets):
    per = {}
    for s in np.unique(sets):
        m = sets == s
        p = sc[m][y[m] == 1][0]
        per.setdefault(wallets[m][0], []).append(float((sc[m][y[m] == 0] >= p).sum() == 0))
    v = np.array([np.mean(x) for x in per.values()])
    rng = np.random.default_rng(0)
    bs = [rng.choice(v, len(v)).mean() for _ in range(1000)]
    return float(v.mean()), [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], int(len(v))


def summarise(sc, M):
    y, s, w = M.label.to_numpy(), M.set.to_numpy(), M.tgt_wallet.to_numpy()
    h, r = set_metrics(sc, y, s)
    ci = boot(sc, y, s)
    wm, wci, nw = wallet_macro(sc, y, s, w)
    k1 = M.groupby("set").size()
    return {"hit1": h, "ci_hit1": ci[0], "mean_rank": r, "auprc": float(ap(y, sc)), "wallet_macro_hit1": wm,
            "ci_wallet_macro": wci, "n_wallets": nw, "n_sets": int(M.set.nunique()), "chance_hit1": float((1 / k1).mean())}


def main() -> int:
    d = Path(sys.argv[1])
    out = Path(sys.argv[2])
    keys = sorted(c[2:] for c in pq.read_schema(d / "windows.parquet").names if c.startswith("m_"))
    cols = ["f_" + k for k in keys if k not in RT]
    meta = pq.read_table(d / "windows.parquet", columns=META + ["f_log_fee_med"]).to_pandas()
    att = set(meta.loc[meta.label == "pos", "wallet"])
    oth = set(meta.loc[meta.n_other_cases > 0, "wallet"]) - att
    tgt = meta[meta.wallet.isin(att) & (meta.n_main_cases == 0) & (meta.n_other_cases == 0)]
    q90 = meta[meta.label == "neg"].groupby("range").f_log_fee_med.quantile(0.9)
    pools = {
        "otherbot": meta[meta.wallet.isin(oth)],
        "highfee": meta[(meta.label == "neg") & (meta.f_log_fee_med >= meta.range.map(q90)) & (meta.act_bin >= 2)],
    }
    std = build_t2(meta, K, SEED)
    sets = {}
    for name, pool in pools.items():
        by_r = {r: g for r, g in pool.groupby("range")}
        rng = np.random.default_rng(SEED)
        rows = []
        for t in tgt.itertuples():
            p = pick(by_r.get(t.range, pool.iloc[:0]), t.act_bin, K, rng)
            if not p:
                continue
            rows.append((t.wid, t.wid, 1, t.split, t.wallet))
            rows += [(t.wid, x, 0, t.split, t.wallet) for x in p]
        sets[name] = pd.DataFrame(rows, columns=["set", "wid", "label", "split", "tgt_wallet"])
    need = sorted(set(std.wid).union(*[set(m.wid) for m in sets.values()]))
    F = pq.read_table(d / "windows.parquet", columns=["wid"] + cols, filters=[("wid", "in", need)]).to_pandas()
    F = F.set_index("wid").fillna(-1.0)
    X = lambda M: F.loc[M.wid, cols].to_numpy(float)
    res = {"n_other_bot_wallets": len(oth), "features": cols}
    # transfer model: step-2 standard T2 dev sets
    sd = std[std.split == "dev"]
    g0, _ = fit_gbdt(X(sd), sd.label.to_numpy(), sd.tgt_wallet.to_numpy())
    m0 = [H(random_state=s, **g0).fit(X(sd), sd.label.to_numpy()) for s in range(10)]
    for name, M in sets.items():
        tr, te = M[M.split == "dev"], M[M.split == "holdout"]
        r = {"mean_set_size": float(M.groupby("set").size().mean())}
        r["transfer"] = summarise(np.mean([m.predict_proba(X(te))[:, 1] for m in m0], 0), te)
        g, _ = fit_gbdt(X(tr), tr.label.to_numpy(), tr.tgt_wallet.to_numpy())
        r["trained"] = summarise(np.mean([H(random_state=s, **g).fit(X(tr), tr.label.to_numpy()).predict_proba(X(te))[:, 1]
                                          for s in range(10)], 0), te) | {"params": g}
        sc = np.zeros(len(M))
        grp = M.tgt_wallet.to_numpy()
        for trf, vaf in GroupKFold(5).split(M, groups=grp):
            a, b = M.iloc[trf], M.iloc[vaf]
            gg, _ = fit_gbdt(X(a), a.label.to_numpy(), a.tgt_wallet.to_numpy())
            sc[vaf] = np.mean([H(random_state=s, **gg).fit(X(a), a.label.to_numpy()).predict_proba(X(b))[:, 1] for s in range(5)], 0)
        r["disjoint"] = summarise(sc, M)
        res[name] = r
        for k in ("transfer", "trained", "disjoint"):
            x = r[k]
            print(f"{name:8s} {k:9s} hit@1 {x['hit1']:.3f} [{x['ci_hit1'][0]:.3f},{x['ci_hit1'][1]:.3f}] "
                  f"wallet-macro {x['wallet_macro_hit1']:.3f} [{x['ci_wallet_macro'][0]:.3f},{x['ci_wallet_macro'][1]:.3f}] "
                  f"AUPRC {x['auprc']:.3f} chance {x['chance_hit1']:.3f} sets {x['n_sets']}", flush=True)
    out.write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
