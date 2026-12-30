#!/usr/bin/env python3
"""RQ2, slot-time steps and Alpenglow: jumps of fee and launch outcomes at the activation slot (exploratory, Tier A).

Design, written before any outcome was read (2026-12-15):
  boundary jump  mean of the first 5,000 slots of the new epoch minus mean of the last 5,000 slots of the old epoch.
  placebo jump   same difference between two adjacent blocks of 5,000 slots inside one epoch, where nothing was activated:
                 mid-epoch pairs and, in the new epochs, slots 0-4,999 against 5,000-9,999.
  average effect of one 50 ms step: mean of the four SIMD-0525 jumps, 95% interval = mean +- t * SD(placebo) / sqrt(4), t with
                 (number of placebos - 1) degrees of freedom, SD taken around zero. Alpenglow: its single jump +- t * SD(placebo).
                 Holm adjustment over the outcomes of each family (fees, launches).
This uses the placebo jumps as the noise scale because traffic is correlated over minutes, so per-transaction errors are too small.
It cannot exclude effects of epoch turnover itself (new leader schedule); ordinary epoch turnovers are needed for that.
Outcomes. Fees, successful DEX transactions: mean log10 fee; median fee; priority share 1 - 5000 n / sum(fee) (upper bound: the
number of signatures is unknown); failed share of DEX transactions. Jito tips are not in the tables.
Launches (Pump.fun): outsider = payer other than the launch's payer. any_s0: an outsider buys in the launch slot; any_400ms / any_1s: within
that time, slots * measured slot time; first_ms: median time to the first outsider buy within 30 s (missing = 30 s);
share_s0: launch-slot buys over outsider buys in the first 10 s; n_10s: mean outsider buys in the first 10 s.
Launches with less than 30 s left in the block are dropped.
Args: <dir of extracts> <out.json>
"""
import collections as C, gzip, json, math, statistics as st, sys
from pathlib import Path
E = 432000; STEPS = [(1019, 1020), (1023, 1024), (1036, 1037), (1052, 1053)]; ALP = (1063, 1064)
T975 = {10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 9: 2.262, 8: 2.306}
def tp(t, df):   # two-sided p of Student t, numerical
    f = lambda x: (1 + x * x / df) ** (-(df + 1) / 2); c = math.gamma((df + 1) / 2) / math.sqrt(df * math.pi) / math.gamma(df / 2)
    n = 4000; h = abs(t) / n; s = f(0) + f(abs(t)) + sum((4 if i % 2 else 2) * f(i * h) for i in range(1, n)); return max(0.0, 1 - 2 * c * s * h / 3)
def load(d):
    fees = {}; slots = {}; L = []
    for p in Path(d).glob("*.json.gz"):
        r = json.load(gzip.open(p, "rt"))
        for s, bt, n in r["slots"]: slots[s] = bt
        for b, ok, n, fe, cu, h in r["fees"]: fees.setdefault((b, ok), []).append((n, fe, cu, h))
        for l in r["launches"]: L.append({**l, "hi": r["hi"]})
    return fees, slots, L
def block(D, a):
    """outcomes over slots [a, a + 5000)"""
    fees, slots, L = D; b = a + 5000; ss = sorted(s for s in range(a, b) if slots.get(s)); ms = 1000 * (slots[ss[-1]] - slots[ss[0]]) / (ss[-1] - ss[0])
    h = C.Counter(); n = fe = bad = 0
    for k in range(a // 100, b // 100):
        for x in fees.get((k, True), ()): n += x[0]; fe += x[1]; h.update(dict(x[3]))
        for x in fees.get((k, False), ()): bad += x[0]
    acc = 0
    for q, v in sorted(h.items()):
        acc += v
        if acc >= n / 2: med = 10 ** ((q + .5) / 20); break
    o = {"slot_ms": ms, "mean_log10_fee": sum((q + .5) / 20 * v for q, v in h.items()) / n, "median_fee": med, "priority_share": 1 - 5000 * n / fe, "failed_share": bad / (bad + n), "dex_tx_per_s": n / (5000 * ms / 1000)}
    W = [l for l in L if a <= l["slot"] < b and l["slot"] + 30000 / ms <= l["hi"]]; X = []
    for l in W:
        o_ = [x for x in l["buys"] if x[2] > 0 and x[3] != l["payer"]]; t10 = [x for x in o_ if x[0] * ms <= 1e4]; f = min((x[0] for x in o_), default=None)
        X.append((any(x[0] == 0 for x in o_), any(x[0] * ms < 400 for x in o_), any(x[0] * ms < 1000 for x in o_), min(3e4, f * ms) if f is not None else 3e4, sum(x[0] == 0 for x in t10), len(t10)))
    m = lambda i: sum(x[i] for x in X) / len(X)
    o |= {"launches": len(X), "any_s0": m(0), "any_400ms": m(1), "any_1s": m(2), "first_ms": st.median(x[3] for x in X), "share_s0": sum(x[4] for x in X) / max(1, sum(x[5] for x in X)), "n_10s": m(5)}
    return o
FEES = ("mean_log10_fee", "median_fee", "priority_share", "failed_share"); LA = ("any_s0", "any_400ms", "any_1s", "first_ms", "share_s0", "n_10s")
def main():
    D = load(sys.argv[1]); have = D[1]; full = lambda a: all(any(have.get(s) for s in range(x, x + 50)) for x in range(a, a + 5000, 50))
    pairs = {f"{p}->{q}": (q * E - 5000, q * E) for p, q in STEPS + [ALP]}; plac = {}
    for e in sorted({x for p in STEPS + [ALP] for x in p}):
        for s in (0, 200000, 210000, 215000):
            a = e * E + s
            if s == 0 and e not in {q for _, q in STEPS + [ALP]}: continue
            if full(a) and full(a + 5000) : plac[f"{e}+{s}"] = (a, a + 5000)
    B = {}; get = lambda a: B.setdefault(a, block(D, a)); R = {"boundaries": {}, "placebos": {}, "levels": {}}
    J = lambda a, b, k: get(b)[k] - get(a)[k]
    for n, (a, b) in pairs.items(): R["boundaries"][n] = {k: J(a, b, k) for k in get(a)}; R["levels"][n] = [get(a), get(b)]
    for n, (a, b) in plac.items(): R["placebos"][n] = {k: J(a, b, k) for k in get(a)}; R["levels"]["placebo " + n] = [get(a), get(b)]
    N = len(plac); df = N - 1; t = T975[df]; R["effects"] = {}
    for fam in (FEES, LA):
        for who, names in (("per 50 ms step", [f"{p}->{q}" for p, q in STEPS]), ("Alpenglow", [f"{ALP[0]}->{ALP[1]}"])):
            ps = []
            for k in fam:
                sd = math.sqrt(sum(x[k] ** 2 for x in R["placebos"].values()) / N); e = sum(R["boundaries"][n][k] for n in names) / len(names); se = sd / math.sqrt(len(names))
                p = tp(e / se, df); ps.append((p, k)); R["effects"][f"{who}: {k}"] = {"estimate": e, "ci95": [e - t * se, e + t * se], "p": p, "placebo_sd": sd, "pre_level": sum(R["levels"][n][0][k] for n in names) / len(names), "jumps": [R["boundaries"][n][k] for n in names]}
            ps.sort(); run = 0
            for i, (p, k) in enumerate(ps): run = max(run, min(1, p * (len(ps) - i))); R["effects"][f"{who}: {k}"]["p_holm"] = run
    json.dump(R, open(sys.argv[2], "w"), indent=1)
    print("placebos", N, list(plac)); r = lambda x: float(f"{x:.4g}")
    for k, v in R["effects"].items(): print(f"{k:32s} pre {r(v['pre_level'])}  est {r(v['estimate'])} CI [{r(v['ci95'][0])}, {r(v['ci95'][1])}] p {v['p']:.3f} holm {v['p_holm']:.3f} jumps {[r(x) for x in v['jumps']]}")
    for n, v in R["levels"].items(): print(n, [(r(x["slot_ms"]), x["launches"], r(x["dex_tx_per_s"])) for x in v])
if __name__ == "__main__": main()
