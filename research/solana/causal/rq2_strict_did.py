#!/usr/bin/env python3
"""RQ2: does a leader's BAM status change the rate of strict-rule sandwiches in its slots?

Unit: 4-slot leader turn (panel from build_strict_turn_panel.py). Treatment: the leader's ValidatorHistory BAM flag in that
epoch (connected = 1, not_connected = 0). Before the first epoch in which any leader is connected every leader counts as
untreated; in later epochs a leader with unknown status is dropped. Outcome: strict main-class cases; exposure: swap events.
  1. Balance: swaps per turn under BAM versus not, within epoch (Assumption 1 needs similar order flow).
  2. Two-way fixed-effect Poisson (leader and epoch effects, offset log swaps). Only leaders whose status changes inside
     the sample identify the effect. 95% interval from a bootstrap over leaders.
  3. Staggered comparison in the style of Callaway and Sant'Anna: for each adoption cohort (first connected epoch in the
     sample) the change in case rate from its last sampled pre-adoption epoch, minus the same change for never-connected
     leaders; aggregated by swaps; event-time profile for pre-trends.
  4. Placebo: adoption epochs permuted among leaders that ever adopt.
Descriptive evidence on 40 sampled epochs with few cases; read the intervals, not the point estimates.
Args: panel.csv leader_epoch_bam.csv.gz [more bam csv ...] out.json
"""
import csv, collections as C, gzip, json, math, random, sys
import numpy as np

def read(panel, bams):
    st = {}
    for b in bams:
        for r in csv.DictReader(gzip.open(b, "rt")):
            if r["bam_status"] in ("connected", "not_connected"):
                st.setdefault((r["identity_account_at_snapshot"], int(r["epoch"])), set()).add(r["bam_status"] == "connected")
    st = {k: next(iter(v)) for k, v in st.items() if len(v) == 1}          # drop identities with conflicting rows
    b0 = min(e for (l, e), v in st.items() if v)                           # first epoch in which any leader is connected
    P = []; drop = C.Counter()
    for r in csv.DictReader(open(panel)):
        l, e = r["leader"], int(r["epoch"])
        if not l: drop["no_leader"] += 1; continue
        if e < b0: d = 0                                                     # BAM did not exist yet: every leader untreated
        elif (l, e) in st: d = int(st[(l, e)])
        else: drop["bam_unknown"] += 1; continue
        P.append((l, e, d, int(r["swaps"]), int(r["cases"]), r["range"]))
    return P, drop, b0

def poisson_fe(P, it=500):
    """Two-way FE Poisson with offset; returns beta (log rate ratio) or None if not identified."""
    yl = C.Counter(); ye = C.Counter()
    for l, e, d, s, y, _ in P: yl[l] += y; ye[e] += y
    Q = [p for p in P if yl[p[0]] > 0 and ye[p[1]] > 0 and p[3] > 0]
    if not Q: return None
    Ls = {l: i for i, l in enumerate(sorted({p[0] for p in Q}))}; Es = {e: i for i, e in enumerate(sorted({p[1] for p in Q}))}
    li = np.array([Ls[p[0]] for p in Q]); ei = np.array([Es[p[1]] for p in Q]); D = np.array([p[2] for p in Q], float)
    off = np.log(np.array([p[3] for p in Q], float)); y = np.array([p[4] for p in Q], float)
    # identification: some leader with cases must have both statuses
    mix = C.defaultdict(set)
    for p in Q: mix[p[0]].add(p[2])
    if not any(len(v) == 2 for v in mix.values()): return None
    a = np.zeros(len(Ls)); b = np.zeros(len(Es)); beta = 0.0
    for _ in range(it):
        eta = off + b[ei] + beta * D
        a = np.log(np.bincount(li, y, len(Ls)) / np.bincount(li, np.exp(eta), len(Ls)))
        eta = off + a[li] + beta * D
        b = np.log(np.bincount(ei, y, len(Es)) / np.bincount(ei, np.exp(eta), len(Es)))
        mu = np.exp(off + a[li] + b[ei] + beta * D)
        g = np.sum(D * (y - mu)); h = np.sum(D * mu)
        if h <= 0: return None
        step = g / h; beta += max(-2, min(2, step))
        if abs(step) < 1e-9: break
    return beta if abs(beta) < 20 else None

def cs_att(P, cohorts):
    """Swap-weighted ATT and event-time profile against never-connected leaders."""
    agg = C.defaultdict(lambda: [0, 0])                       # (group, epoch) -> [cases, swaps]
    for l, e, d, s, y, _ in P:
        g = cohorts.get(l, "never"); agg[(g, e)][0] += y; agg[(g, e)][1] += s
    rate = lambda g, e: agg[(g, e)][0] / agg[(g, e)][1] if agg[(g, e)][1] else None
    eps = sorted({e for _, e in agg}); out = []; prof = C.defaultdict(lambda: [0.0, 0.0])
    for g in sorted({g for g, _ in agg if g != "never"}):
        pre = [e for e in eps if e < g and rate(g, e) is not None and rate("never", e) is not None]
        if not pre: continue
        base = pre[-1]
        for e in eps:
            if e == base or rate(g, e) is None or rate("never", e) is None: continue
            att = (rate(g, e) - rate(g, base)) - (rate("never", e) - rate("never", base)); w = agg[(g, e)][1]
            out.append((g, e, att, w)); k = eps.index(e) - eps.index(g) if e >= g else -(len([x for x in pre if x > e]) + 1)
            prof[k][0] += att * w; prof[k][1] += w
    post = [(a, w) for g, e, a, w in out if e >= g]; prepr = [(a, w) for g, e, a, w in out if e < g]
    f = lambda xs: sum(a * w for a, w in xs) / sum(w for _, w in xs) if xs else None
    return f(post), f(prepr), {k: v[0] / v[1] for k, v in sorted(prof.items()) if v[1]}

def main():
    P, drop, b0 = read(sys.argv[1], sys.argv[2:-1]); rng = random.Random(20261213); per = 1e5
    leaders = sorted({p[0] for p in P}); byL = C.defaultdict(list)
    for p in P: byL[p[0]].append(p)
    status = C.defaultdict(dict)
    for l, e, d, *_ in P: status[l][e] = d
    cohorts = {}
    for l, s in status.items():
        es = sorted(s)
        if s[es[-1]] == 1 and any(v == 0 for v in s.values()) and all(s[e] <= s[e2] for e, e2 in zip(es, es[1:])): cohorts[l] = min(e for e in es if s[e])
    never = {l for l, s in status.items() if not any(s.values())}
    Pcs = [p for p in P if p[0] in never or p[0] in cohorts]
    # 1. balance: within-epoch log ratio of mean swaps per turn, BAM vs not, weighted by turns
    by = C.defaultdict(lambda: [[0, 0], [0, 0]])
    for l, e, d, s, y, _ in P: by[e][d][0] += s; by[e][d][1] += 1
    num = den = 0.0
    for e, ((s0, n0), (s1, n1)) in by.items():
        if n0 and n1 and s0 and s1: w = n0 * n1 / (n0 + n1); num += w * math.log((s1 / n1) / (s0 / n0)); den += w
    bal = math.exp(num / den) - 1 if den else None
    # raw descriptive
    raw = {k: {"turns": sum(1 for p in P if p[2] == d), "swaps": sum(p[3] for p in P if p[2] == d), "cases": sum(p[4] for p in P if p[2] == d),
               "turns_with_case": sum(1 for p in P if p[2] == d and p[4] > 0), "leaders": len({p[0] for p in P if p[2] == d})} for k, d in (("bam", 1), ("not_bam", 0))}
    for v in raw.values(): v["cases_per_100k_swaps"] = round(v["cases"] / v["swaps"] * per, 2) if v["swaps"] else None
    switch = [l for l in leaders if len(set(status[l].values())) == 2]
    sw_cases = sum(p[4] for p in P if p[0] in switch)
    beta = poisson_fe(P); bs = []
    for _ in range(500):
        smp = [p for l in rng.choices(leaders, k=len(leaders)) for p in byL[l]]
        b = poisson_fe(smp)
        if b is not None: bs.append(b)
    bs.sort(); ci = [math.exp(bs[int(.025 * len(bs))]) - 1, math.exp(bs[int(.975 * len(bs)) - 1]) - 1] if len(bs) > 40 else None
    att, pre, prof = cs_att(Pcs, cohorts); bsa = []
    Lc = sorted({p[0] for p in Pcs}); byc = C.defaultdict(list)
    for p in Pcs: byc[p[0]].append(p)
    for _ in range(500):
        smp = [p for l in rng.choices(Lc, k=len(Lc)) for p in byc[l]]; x = cs_att(smp, cohorts)[0]
        if x is not None: bsa.append(x)
    bsa.sort()
    plac = []
    adopters = sorted(cohorts); gs = [cohorts[l] for l in adopters]
    for _ in range(200):
        rng.shuffle(gs); fake = dict(zip(adopters, gs))
        Q = [(l, e, int(l in fake and e >= fake[l]), s, y, r) for l, e, d, s, y, r in P]; b = poisson_fe(Q)
        if b is not None: plac.append(b)
    out = {"first_bam_epoch": b0, "turns_used": len(P), "dropped_turns": dict(drop), "leaders": len(leaders), "raw": raw,
           "balance_swaps_per_turn_bam_vs_not": None if bal is None else round(bal, 3),
           "switching_leaders": len(switch), "cases_in_switching_leaders": sw_cases,
           "poisson_fe_rate_ratio_minus_1": None if beta is None else round(math.exp(beta) - 1, 3),
           "poisson_fe_ci95_bootstrap_leaders": None if ci is None else [round(x, 3) for x in ci], "poisson_fe_bootstrap_ok": len(bs),
           "cs_cohorts": len(cohorts), "cs_never_leaders": len(never),
           "cs_att_cases_per_100k_swaps": None if att is None else round(att * per, 3),
           "cs_att_ci95": [round(bsa[int(.025 * len(bsa))] * per, 3), round(bsa[int(.975 * len(bsa)) - 1] * per, 3)] if len(bsa) > 40 else None,
           "cs_pre_period_mean_per_100k": None if pre is None else round(pre * per, 3),
           "cs_event_time_per_100k": {str(k): round(v * per, 3) for k, v in prof.items()},
           "placebo_rate_ratio_minus_1_quantiles": [round(math.exp(sorted(plac)[int(q * (len(plac) - 1))]) - 1, 3) for q in (.025, .5, .975)] if plac else None,
           "placebo_ok": len(plac)}
    json.dump(out, open(sys.argv[-1], "w"), indent=1); print(json.dumps(out, indent=1))

if __name__ == "__main__": main()
