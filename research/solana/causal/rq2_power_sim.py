#!/usr/bin/env python3
"""Power of the RQ2 primary test for a given stratified sample, by simulation.

Built only from data already seen (546 exploratory clusters and the leader BAM table):
  leaders and their turn frequencies (epochs >= 900 of the panel, +0.5 smoothing), real BAM status per leader and epoch;
  case-turn probability per turn after epoch 964 (8 / 2124) and cases per case-turn (1.25).
Model: leader propensity ~ Gamma(k) (small k = sandwiches concentrated in a few leaders, as observed); a turn holds a
case burst with probability p * propensity * RR^D * epoch shock; burst size 1 + Poisson(0.25). Same propensity before and
after adoption (parallel trends hold in the simulation; real data may not).
Test: two-way fixed-effect Poisson (leader, epoch), leader-clustered sandwich SE, two-sided 5%.
Args: panel.csv bam.csv.gz out.json
"""
import csv, collections as C, gzip, json, math, sys
import numpy as np

def fe_poisson(li, ei, D, off, y, nL, nE, it=300):
    a = np.zeros(nL); b = np.zeros(nE); beta = 0.0
    for _ in range(it):
        with np.errstate(divide="ignore"):
            a = np.log(np.bincount(li, y, nL) / np.bincount(li, np.exp(off + b[ei] + beta * D), nL))
            b = np.log(np.bincount(ei, y, nE) / np.bincount(ei, np.exp(off + np.nan_to_num(a[li], neginf=-50) + beta * D), nE))
        a = np.nan_to_num(a, neginf=-50); b = np.nan_to_num(b, neginf=-50)
        mu = np.exp(off + a[li] + b[ei] + beta * D); h = np.sum(D * mu)
        if h <= 0: return None
        st = np.sum(D * (y - mu)) / h; beta += max(-1.0, min(1.0, st))
        if abs(st) < 1e-8: break
    mu = np.exp(off + a[li] + b[ei] + beta * D)
    Dt = D.copy()                                  # residualise D on both effects, weights mu
    for _ in range(50):
        Dt -= (np.bincount(li, mu * Dt, nL) / np.maximum(np.bincount(li, mu, nL), 1e-300))[li]
        Dt -= (np.bincount(ei, mu * Dt, nE) / np.maximum(np.bincount(ei, mu, nE), 1e-300))[ei]
    H = np.sum(mu * Dt * Dt)
    if H <= 1e-12: return None
    s = np.bincount(li, Dt * (y - mu), nL)
    return beta, math.sqrt(np.sum(s * s)) / H

def main():
    rng = np.random.default_rng(20261213)
    P = list(csv.DictReader(open(sys.argv[1])))
    st = C.defaultdict(dict)
    for r in csv.DictReader(gzip.open(sys.argv[2], "rt")):
        if r["bam_status"] in ("connected", "not_connected"): st[r["identity_account_at_snapshot"]][int(r["epoch"])] = int(r["bam_status"] == "connected")
    f = C.Counter(r["leader"] for r in P if r["leader"] and int(r["epoch"]) >= 900)
    L = sorted(set(f) | set(st)); w = np.array([f.get(l, 0) + .5 for l in L]); w /= w.sum()
    S = np.full((len(L), 1085 - 940), -1)                                   # status by epoch 940..1084; -1 unknown
    for i, l in enumerate(L):
        for e in range(940, 1085):
            S[i, e - 940] = 0 if e < 964 else st.get(l, {}).get(e, -1)
    p_turn, burst = 8 / 2124, .25
    res = []
    for k in (0.1, 0.3):
        for rr in (0.5, 0.6):
            for n_post, n_pre in ((1500, 500), (2500, 800), (3500, 1000), (5000, 1500)):
                sig = []; ok = 0
                for rep in range(60):
                    lam = rng.gamma(k, 1 / k, len(L))
                    eps = list(range(940, 964)); epo = list(range(964, 1085))
                    cl = [(e, n_pre // len(eps) + (i < n_pre % len(eps))) for i, e in enumerate(eps)] + \
                         [(e, n_post // len(epo) + (i < n_post % len(epo))) for i, e in enumerate(epo)]
                    li, ei, D, off, y = [], [], [], [], []
                    for e, n in cl:
                        t = 12 * n; cnt = rng.multinomial(t, w); idx = np.nonzero(cnt)[0]
                        s = S[idx, e - 940]; keep = s >= 0; idx, s, n_t = idx[keep], s[keep], cnt[idx][keep]
                        shock = rng.gamma(4, .25)
                        mu = np.minimum(p_turn * lam[idx] * np.where(s == 1, rr, 1) * shock, .5)
                        bt = rng.binomial(n_t, mu); yy = bt + rng.poisson(burst * bt)
                        li += list(idx); ei += [e - 940] * len(idx); D += list(s); off += list(np.log(n_t)); y += list(yy)
                    li, ei = np.array(li), np.array(ei); D, off, y = np.array(D, float), np.array(off), np.array(y, float)
                    um = np.unique(li, return_inverse=True)[1]; ue = np.unique(ei, return_inverse=True)[1]
                    r = fe_poisson(um, ue, D, off, y, um.max() + 1, ue.max() + 1)
                    if r is None: continue
                    ok += 1; sig.append(abs(r[0] / r[1]) > 1.96 and r[0] < 0)
                row = {"k": k, "rr": rr, "post_clusters": n_post, "pre_clusters": n_pre, "fits": ok, "power": round(sum(sig) / max(ok, 1), 2)}
                res.append(row); print(row, flush=True)
    json.dump(res, open(sys.argv[3], "w"), indent=1)

if __name__ == "__main__": main()
