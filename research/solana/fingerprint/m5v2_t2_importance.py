#!/usr/bin/env python3
"""Which features carry T2 (attacker wallets where they do not attack)? Permutation importance on holdout
(hit@1 drop, 5 repeats) and leave-one-group-out refits. Uses the same sets and GBDT search as m5v2_eval_baselines."""
import sys, json, numpy as np, pyarrow.parquet as pq
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from m5v2_eval_baselines import build_t2, fit_gbdt, set_metrics, META, RT
from sklearn.ensemble import HistGradientBoostingClassifier as H
d = Path(sys.argv[1]); meta = pq.read_table(d / "windows.parquet", columns=META).to_pandas()
M = build_t2(meta, 20, 20261214)
keys = sorted(c[2:] for c in pq.read_schema(d / "windows.parquet").names if c.startswith("m_"))
F = pq.read_table(d / "windows.parquet", columns=["wid"] + ["f_" + k for k in keys], filters=[("wid", "in", sorted(set(M.wid)))]).to_pandas().set_index("wid").fillna(-1.0)
beh = [k for k in keys if k not in RT]
tr, te = M[M.split == "dev"], M[M.split == "holdout"]
def XY(df, cols): return F.loc[df.wid, ["f_" + c for c in cols]].to_numpy(float), df.label.to_numpy()
Xtr, ytr = XY(tr, beh); Xte, yte = XY(te, beh); ste = te.set.to_numpy()
g, _ = fit_gbdt(Xtr, ytr, tr.tgt_wallet.to_numpy())
m = H(random_state=0, **g).fit(Xtr, ytr); base = set_metrics(m.predict_proba(Xte)[:, 1], yte, ste)[0]
rng = np.random.default_rng(0); imp = {}
for j, k in enumerate(beh):
    dr = []
    for _ in range(5):
        X2 = Xte.copy(); X2[:, j] = rng.permutation(X2[:, j]); dr.append(base - set_metrics(m.predict_proba(X2)[:, 1], yte, ste)[0])
    imp[k] = float(np.mean(dr))
print("base hit@1", round(base, 3), g)
for k, v in sorted(imp.items(), key=lambda x: -x[1])[:12]: print(f"  {k:22s} drop {v:.3f}")
G = {"fee": [k for k in beh if "fee" in k], "position": ["log_txidx_med", "log_txidx_min", "top10_share"],
     "neighbour": ["prev_other_share", "next_other_share"], "product": [k for k in beh if k.startswith("prod_")],
     "amount": ["log_sol_amt_med", "log_sol_amt_iqr", "sol_side_share", "buy_share"], "pool_busy": ["log_pool_busy_med"]}
out = {"base_hit1": base, "perm": imp, "drop_group": {}}
for gn, cols in G.items():
    keep = [k for k in beh if k not in cols]
    a, b = XY(tr, keep); c, e = XY(te, keep)
    sc = np.mean([H(random_state=s, **g).fit(a, b).predict_proba(c)[:, 1] for s in range(5)], axis=0)
    out["drop_group"][gn] = set_metrics(sc, e, ste)[0]
    print(f"without {gn:10s} hit@1 {out['drop_group'][gn]:.3f}")
for gn, cols in G.items():
    a, b = XY(tr, cols); c, e = XY(te, cols)
    sc = np.mean([H(random_state=s, **g).fit(a, b).predict_proba(c)[:, 1] for s in range(5)], axis=0)
    out["drop_group"]["only_" + gn] = set_metrics(sc, e, ste)[0]
    print(f"only    {gn:10s} hit@1 {out['drop_group']['only_' + gn]:.3f}")
(d / "t2_importance.json").write_text(json.dumps(out, indent=1))
