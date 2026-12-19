#!/usr/bin/env python3
"""RQ2, slot time and Alpenglow on the 10,000-cluster sample: the model of SLOT_TIME_FEE_LAUNCH_PLAN.md.

Written 2026-12-17 after the extraction finished and before any fee or launch outcome of the sample was read.
Args: turn_fees.csv launch_dir out.json
Unit: one cluster (J1 range), epochs 964-1084.
Fees (turn_fees.csv, interior slots, successful DEX and launchpad transactions):
  log10_fee      sum(log10 fee) / ok                  weight ok
  priority_share 1 - 5000 ok / sum(fee)               weight ok   (upper bound: number of signatures unknown)
  failed_share   failed / (ok + failed)               weight ok + failed
Launches (launch_dir/*.json.gz, Pump.fun): outsider = payer other than the launch's payer, tokens > 0.
  launch_s0      share of launches with an outsider buy in the launch slot           weight launches
  launch_1s      share with an outsider buy within 1 s (slots * measured slot time)   weight launches
  Only launches with 1 s of slots left before the cluster's last slot. Slot time = (last - first block time) / slots of the cluster.
Model: weighted least squares of the cluster mean on number of completed 50 ms steps (epochs >= 1020, 1024, 1037, 1053),
  Alpenglow indicator (>= 1064), linear and quadratic epoch trend, hour-of-day and weekday effects (UTC, median block time of
  the cluster). Errors clustered by epoch (CR1), t with (epochs - 1) degrees of freedom. Holm over the five outcomes, separately
  for the step and for Alpenglow.
Placebo (step): the step pattern (offsets 0, 4, 17, 33) shifted to every start s with s >= 965 and s + 33 <= 1019, fitted on
  epochs 964-1019 without the Alpenglow term. Real step estimate inside the central 95% of placebo estimates -> not
  distinguishable from drift.
Placebo (Alpenglow), not in the plan and descriptive only: a single indicator at every epoch 966-1018, fitted on epochs 964-1019.
"""
import collections as C, csv, datetime as dt, glob, gzip, json, math, statistics, sys
import numpy as np
from scipy import stats

E0, E1 = 964, 1084; STEPS = (1020, 1024, 1037, 1053); ALP = 1064; OUTS = ["log10_fee", "priority_share", "failed_share", "launch_s0", "launch_1s"]

def load(tf, ld):
    F = C.defaultdict(lambda: [0, 0.0, 0, 0]); ep = {}
    for r in csv.DictReader(open(tf)):
        e = int(r["epoch"])
        if not E0 <= e <= E1: continue
        g = r["range"].replace("range=", ""); x = F[g]; ep[g] = e
        x[0] += int(r["ok"]); x[1] += float(r["sum_log10_fee"]); x[2] += int(r["fee_sum"]); x[3] += int(r["failed"])
    T = {}; Ln = {}; drop = C.Counter()
    for p in glob.glob(ld + "/*.json.gz"):
        q = json.load(gzip.open(p, "rt")); e = q["epoch"]
        if not E0 <= e <= E1: continue
        g = q["range"].replace("range=", ""); sl = sorted((s, bt) for s, bt, *_ in q["slots"] if bt)
        if len(sl) < 2: drop["no_slot_times"] += 1; continue
        ms = 1000 * (sl[-1][1] - sl[0][1]) / (sl[-1][0] - sl[0][0]); T[g] = (statistics.median(bt for _, bt in sl), e)
        a = b = n = 0
        for l in q["launches"]:
            if ms <= 0 or l["slot"] + 1000 / ms > q["hi"]: drop["launch_no_1s_left"] += 1; continue
            o = [x for x in l["buys"] if x[2] > 0 and x[3] != l["payer"]]; n += 1
            a += any(x[0] == 0 for x in o); b += any(x[0] * ms <= 1000 for x in o)
        Ln[g] = (a, b, n)
    rows = []
    for g, (t, e) in T.items():
        h = dt.datetime.fromtimestamp(t, dt.timezone.utc); base = {"g": g, "e": e, "hour": h.hour, "wd": h.weekday()}
        if g in F:
            ok, sl10, fs, bad = F[g]
            if ok: rows.append({**base, "k": "log10_fee", "y": sl10 / ok, "w": ok})
            if ok and fs: rows.append({**base, "k": "priority_share", "y": 1 - 5000 * ok / fs, "w": ok})
            if ok + bad: rows.append({**base, "k": "failed_share", "y": bad / (ok + bad), "w": ok + bad})
        a, b, n = Ln[g]
        if n: rows += [{**base, "k": "launch_s0", "y": a / n, "w": n}, {**base, "k": "launch_1s", "y": b / n, "w": n}]
    drop["fee_ranges_without_launch_file"] = len(set(F) - set(T))
    return rows, dict(drop)

def design(R, steps, alp):
    e = np.array([r["e"] for r in R], float); t = (e - 1024) / 60
    cols = [np.ones(len(R)), t, t * t, sum((e >= s).astype(float) for s in steps)]
    if alp: cols.append((e >= alp).astype(float))
    for hcol in range(1, 24): cols.append(np.array([r["hour"] == hcol for r in R], float))
    for d in range(1, 7): cols.append(np.array([r["wd"] == d for r in R], float))
    return np.column_stack(cols)

def wls(R, steps, alp):
    X = design(R, steps, alp); y = np.array([r["y"] for r in R]); w = np.array([r["w"] for r in R], float); g = np.array([r["e"] for r in R])
    keep = X.any(axis=0); keep[:4] = True; X = X[:, keep]
    A = X.T @ (X * w[:, None]); Ai = np.linalg.pinv(A); b = Ai @ (X.T @ (w * y)); u = w * (y - X @ b)
    G = np.unique(g); M = np.zeros_like(A)
    for k in G:
        s = X[g == k].T @ u[g == k]; M += np.outer(s, s)
    n, p = X.shape; c = len(G) / (len(G) - 1) * (n - 1) / (n - p); V = c * Ai @ M @ Ai
    return b, V, len(G)

def holm(ps):
    o = sorted(range(len(ps)), key=lambda i: ps[i]); out = [0.0] * len(ps); m = 0.0
    for r, i in enumerate(o): m = max(m, min(1.0, (len(ps) - r) * ps[i])); out[i] = m
    return out

def main():
    rows, drop = load(sys.argv[1], sys.argv[2]); by = C.defaultdict(list); [by[r["k"]].append(r) for r in rows]
    R = {"design": __doc__, "dropped": drop, "effects": {}}
    for k in OUTS:
        D = by[k]; b, V, G = wls(D, STEPS, ALP); q = stats.t.ppf(0.975, G - 1); pre = [r for r in D if r["e"] < 1020]
        eff = {"clusters": len(D), "epochs": G, "weight_sum": float(sum(r["w"] for r in D)),
               "pre_level": float(sum(r["y"] * r["w"] for r in pre) / sum(r["w"] for r in pre))}
        for name, j in (("step_50ms", 3), ("alpenglow", 4)):
            se = math.sqrt(V[j, j]); tv = b[j] / se
            eff[name] = {"estimate": float(b[j]), "se": se, "ci95": [float(b[j] - q * se), float(b[j] + q * se)], "p": float(2 * stats.t.sf(abs(tv), G - 1))}
        P = [r for r in D if r["e"] <= 1019]
        ps = [float(wls(P, tuple(s + o for o in (0, 4, 17, 33)), None)[0][3]) for s in range(965, 1019 - 33 + 1)]
        pa = [float(wls(P, (s,), None)[0][3]) for s in range(966, 1019)]
        eff["step_50ms"]["placebo"] = {"n": len(ps), "central95": [float(np.percentile(ps, 2.5)), float(np.percentile(ps, 97.5))], "values": ps}
        eff["step_50ms"]["placebo"]["inside"] = bool(eff["step_50ms"]["placebo"]["central95"][0] <= b[3] <= eff["step_50ms"]["placebo"]["central95"][1])
        eff["alpenglow"]["placebo_descriptive"] = {"n": len(pa), "central95": [float(np.percentile(pa, 2.5)), float(np.percentile(pa, 97.5))]}
        R["effects"][k] = eff
    for name in ("step_50ms", "alpenglow"):
        h = holm([R["effects"][k][name]["p"] for k in OUTS])
        for k, v in zip(OUTS, h): R["effects"][k][name]["p_holm"] = v
    json.dump(R, open(sys.argv[3], "w"), indent=1); print("dropped", drop); f = lambda x: float(f"{x:.4g}")
    for k, v in R["effects"].items():
        s, a = v["step_50ms"], v["alpenglow"]
        print(f"{k:15s} n {v['clusters']} pre {f(v['pre_level'])} | step {f(s['estimate'])} [{f(s['ci95'][0])}, {f(s['ci95'][1])}] p {s['p']:.3f} holm {s['p_holm']:.3f} "
              f"placebo95 {[f(x) for x in s['placebo']['central95']]} inside {s['placebo']['inside']} | alp {f(a['estimate'])} [{f(a['ci95'][0])}, {f(a['ci95'][1])}] p {a['p']:.3f} holm {a['p_holm']:.3f}")

if __name__ == "__main__": main()
