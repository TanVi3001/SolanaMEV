#!/usr/bin/env python3
"""BAM and outcomes that do not use the sandwich rule: fees, failed share, launch-slot buys. Same design as the primary RQ2 model.

Unit: leader turn in the cluster interior. Outcome y of a turn, weight w:
  log10_fee     mean log10 fee of successful DEX transactions, w = their number
  failed_share  failed / all DEX transactions, w = their number
  launch_s0     share of Pump.fun launches of the turn that an outsider buys in the launch slot, w = launches
Model: weighted least squares with leader and epoch effects; D = leader runs BAM in the epoch (load_bam of rq2_confirm_analysis);
interval from leader-clustered variance. Placebo: adoption epochs permuted among adopters. Leads: 1-12 and 13-24 epochs before adoption.
Args: turn_fees.csv panel.csv bam.csv.gz launch_dir out.json [first_epoch] [placebo draws]"""
import collections as C, csv, glob, gzip, json, math, sys
import numpy as np
from rq2_confirm_analysis import load_bam
def fit(l, e, X, y, w):
    L = {}; E = {}; li = np.array([L.setdefault(x, len(L)) for x in l]); ei = np.array([E.setdefault(x, len(E)) for x in e]); nL, nE = len(L), len(E); M = np.column_stack([y, X]).astype(float)
    for _ in range(2000):
        o = M.copy()
        for g, n in ((li, nL), (ei, nE)): s = np.bincount(g, w, n); M -= np.stack([np.bincount(g, w * M[:, j], n) / s for j in range(M.shape[1])], 1)[g]
        if np.abs(M - o).max() < 1e-9: break
    Y, Z = M[:, 0], M[:, 1:]; H = (Z * w[:, None]).T @ Z
    if np.linalg.matrix_rank(H, tol=1e-6) < Z.shape[1]: return None
    I = np.linalg.inv(H); b = I @ (Z.T @ (w * Y)); r = Y - Z @ b; S = np.stack([np.bincount(li, w * r * Z[:, j], nL) for j in range(Z.shape[1])], 1); G = nL
    return b, I @ (S.T @ S) @ I * G / (G - 1)
def main():
    st, b0, first = load_bam(sys.argv[3]); e0 = int(sys.argv[6]) if len(sys.argv) > 6 else 940; nd = int(sys.argv[7]) if len(sys.argv) > 7 else 199
    who = {(r["range"].replace("range=", ""), int(r["turn"])): r["leader"] for r in csv.DictReader(open(sys.argv[2])) if r["leader"] and r["leader"] != "CONFLICT"}; D = C.defaultdict(list); drop = C.Counter()
    def d(l, e):
        if e < b0: return 0
        return st.get((l, e))
    for r in csv.DictReader(open(sys.argv[1])):
        e = int(r["epoch"]); l = who.get((r["range"].replace("range=", ""), int(r["turn"])))
        if e < e0: continue
        if not l: drop["no_leader"] += 1; continue
        if d(l, e) is None: drop["bam_unknown"] += 1; continue
        ok, bad = int(r["ok"]), int(r["failed"])
        if ok: D["log10_fee"].append((l, e, float(r["sum_log10_fee"]) / ok, ok))
        if ok + bad: D["failed_share"].append((l, e, bad / (ok + bad), ok + bad))
    for p in glob.glob(sys.argv[4] + "/*.json.gz"):
        q = json.load(gzip.open(p, "rt")); T = C.defaultdict(list); g = q["range"].replace("range=", "")
        for x in q["launches"]: T[x["slot"] // 4].append(any(b[0] == 0 and b[2] > 0 and b[3] != x["payer"] for b in x["buys"]))
        for t, v in T.items():
            l = who.get((g, t)); e = q["epoch"]
            if e >= e0 and l and d(l, e) is not None: D["launch_s0"].append((l, e, sum(v) / len(v), len(v)))
    out = {"first_bam_epoch": b0, "dropped": dict(drop), "outcomes": {}}; rng = np.random.default_rng(20261215)
    for k, rows in D.items():
        l = [r[0] for r in rows]; e = np.array([r[1] for r in rows]); y = np.array([r[2] for r in rows]); w = np.array([r[3] for r in rows], float); x = np.array([d(a, b) for a, b in zip(l, e)], float)
        f = fit(l, e, x[:, None], y, w)
        if f is None: out["outcomes"][k] = {"turns": len(rows), "note": "not identified"}; continue
        b, s = float(f[0][0]), math.sqrt(f[1][0, 0]); ad = sorted({a for a in l if a in first}); pl = []
        for _ in range(nd):
            m = dict(zip(ad, rng.permutation([first[a] for a in ad]))); z = np.array([a in m and c >= m[a] for a, c in zip(l, e)], float); q = fit(l, e, z[:, None], y, w)
            if q: pl.append(float(q[0][0]))
        rel = np.array([first[a] - c if a in first else 0 for a, c in zip(l, e)]); P = fit(l, e, np.column_stack([x, (rel >= 1) & (rel <= 12), (rel >= 13) & (rel <= 24)]), y, w)
        out["outcomes"][k] = {"turns": len(rows), "leaders": len(set(l)), "turns_D1": int(x.sum()), "level": float(np.average(y, weights=w)), "estimate": b, "se": s, "ci95": [b - 1.96 * s, b + 1.96 * s],
                              "placebo_95": [float(np.quantile(pl, q)) for q in (.025, .975)] if pl else None, "pretrend_wald": float(P[0][1:] @ np.linalg.solve(P[1][1:, 1:], P[0][1:])) if P else None}
        print(k, {a: (round(c, 4) if isinstance(c, float) else c) for a, c in out["outcomes"][k].items()})
    json.dump(out, open(sys.argv[5], "w"), indent=1); print(out["dropped"])
if __name__ == "__main__": main()
