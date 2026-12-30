#!/usr/bin/env python3
"""What can the 121-epoch sample show about slot time and Alpenglow? Expected standard errors for SLOT_TIME_FEE_LAUNCH_PLAN.md.

Epoch means from the exploratory clusters (epochs >= 900); residuals from a line through epochs with the step effects removed by local
differences are not reliable with so few epochs, so the epoch-level noise is the SD of residuals after linear + quadratic trend, steps left in
(this overstates the noise if steps matter). Noise splits into sampling noise (scaled to the new clusters per epoch) and epoch noise.
Design: epochs 964-1084, steps at 1020, 1024, 1037, 1053, Alpenglow 1064, linear and quadratic trend. Args: turn_fees.csv launch_dir out.json"""
import collections as C, csv, glob, gzip, json, sys
import numpy as np
Y = C.defaultdict(lambda: C.defaultdict(list))
for r in csv.DictReader(open(sys.argv[1])):
    e = int(r["epoch"]); ok, bad = int(r["ok"]), int(r["failed"])
    if e >= 900 and ok: Y["log10_fee"][e, r["range"]].append((float(r["sum_log10_fee"]), ok)); Y["failed_share"][e, r["range"]].append((bad, ok + bad))
for p in glob.glob(sys.argv[2] + "/*.gz"):
    q = json.load(gzip.open(p, "rt"))
    if q["epoch"] >= 900:
        for x in q["launches"]: Y["launch_s0"][q["epoch"], q["range"]].append((any(b[0] == 0 and b[2] > 0 and b[3] != x["payer"] for b in x["buys"]), 1))
ep = np.arange(964, 1085); t = (ep - 1024) / 60; X = np.column_stack([np.ones(len(ep)), t, t * t, sum((ep >= s).astype(float) for s in (1020, 1024, 1037, 1053)), ep >= 1064]); V = np.linalg.inv(X.T @ X); O = {}
for k, d in Y.items():
    by = C.defaultdict(list); [by[e].append((sum(a for a, _ in v), sum(b for _, b in v))) for (e, _), v in d.items()]; E = sorted(by); m = np.array([sum(a for a, _ in by[e]) / sum(b for _, b in by[e]) for e in E]); rng = np.random.default_rng(1)
    s2 = np.mean([np.var([(lambda z: z[:, 0].sum() / z[:, 1].sum())(np.array(by[e], float)[rng.integers(0, len(by[e]), len(by[e]))]) for _ in range(200)]) for e in E if len(by[e]) > 2]); u = (np.array(E) - 1000) / 60; Z = np.column_stack([np.ones(len(E)), u, u * u]); r = m - Z @ np.linalg.lstsq(Z, m, rcond=None)[0]; tot = r @ r / (len(E) - 3); n0 = np.mean([len(by[e]) for e in E]); ev = max(0.0, tot - s2); sig = np.sqrt(ev + s2 * n0 / 66)
    O[k] = {"epochs_used": len(E), "level": float(m.mean()), "epoch_sd": float(np.sqrt(ev)), "sampling_sd_now": float(np.sqrt(s2)), "se_per_50ms_step": float(sig * np.sqrt(V[3, 3])), "se_alpenglow": float(sig * np.sqrt(V[4, 4]))}; O[k]["detectable_80pct_step"] = 2.8 * O[k]["se_per_50ms_step"]; O[k]["detectable_80pct_alpenglow"] = 2.8 * O[k]["se_alpenglow"]; print(k, {a: round(b, 4) for a, b in O[k].items()})
json.dump(O, open(sys.argv[3], "w"), indent=1)
