#!/usr/bin/env python3
"""T2 with hard negatives: negatives from the same cluster, same activity bin AND same fee bin (median fee, 0.5-log
steps), so that "pays high priority fees" alone cannot separate targets. Same model search and metrics."""
import sys, json, numpy as np, pandas as pd, pyarrow.parquet as pq
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from m5v2_eval_baselines import fit_gbdt, set_metrics, boot, META, RT
from sklearn.ensemble import HistGradientBoostingClassifier as H
from sklearn.metrics import average_precision_score as ap
d = Path(sys.argv[1])
meta = pq.read_table(d / "windows.parquet", columns=META + ["f_log_fee_med"]).to_pandas()
meta["fee_bin"] = np.floor(meta.f_log_fee_med * 2).astype(int)
att = set(meta.loc[meta.label == "pos", "wallet"])
tgt = meta[meta.wallet.isin(att) & (meta.n_main_cases == 0) & (meta.n_other_cases == 0)]
neg = meta[meta.label == "neg"]
pool = {k: g.wid.to_numpy() for k, g in neg.groupby(["range", "act_bin", "fee_bin"])}
rng = np.random.default_rng(20261214); rows = []; sizes = []
for t in tgt.itertuples():
    c = pool.get((t.range, t.act_bin, t.fee_bin), np.array([]))
    if len(c) == 0: continue
    p = rng.choice(c, size=min(20, len(c)), replace=False); sizes.append(len(p))
    rows.append((t.wid, t.wid, 1, t.split, t.wallet)); rows += [(t.wid, x, 0, t.split, t.wallet) for x in p]
M = pd.DataFrame(rows, columns=["set", "wid", "label", "split", "tgt_wallet"])
keys = sorted(c[2:] for c in pq.read_schema(d / "windows.parquet").names if c.startswith("m_"))
F = pq.read_table(d / "windows.parquet", columns=["wid"] + ["f_" + k for k in keys], filters=[("wid", "in", sorted(set(M.wid)))]).to_pandas().set_index("wid").fillna(-1.0)
tr, te = M[M.split == "dev"], M[M.split == "holdout"]; ste = te.set.to_numpy()
k1 = te.groupby("set").size(); out = {"targets_with_set": int(M.set.nunique()), "targets_total": len(tgt),
    "holdout_sets": int(te.set.nunique()), "mean_set_size": float(k1.mean()), "chance_hit1": float((1 / k1).mean())}
print(out)
for name, cols in {"behaviour": [k for k in keys if k not in RT], "behaviour_no_fee": [k for k in keys if k not in RT and "fee" not in k]}.items():
    cc = ["f_" + c for c in cols]
    Xtr, ytr = F.loc[tr.wid, cc].to_numpy(float), tr.label.to_numpy(); Xte, yte = F.loc[te.wid, cc].to_numpy(float), te.label.to_numpy()
    g, _ = fit_gbdt(Xtr, ytr, tr.tgt_wallet.to_numpy())
    sc = np.mean([H(random_state=s, **g).fit(Xtr, ytr).predict_proba(Xte)[:, 1] for s in range(10)], axis=0)
    h, r = set_metrics(sc, yte, ste); ci = boot(sc, yte, ste)
    out[name] = {"hit1": h, "ci_hit1": ci[0], "mean_rank": r, "auprc": float(ap(yte, sc)), "ci_auprc": ci[2]}
    print(name, json.dumps(out[name]))
(d / "t2_hardneg.json").write_text(json.dumps(out, indent=1))
