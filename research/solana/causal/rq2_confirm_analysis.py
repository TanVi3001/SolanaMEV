#!/usr/bin/env python3
"""RQ2 analysis as fixed in validation/evidence/rq2-prereg-20261213/ANALYSIS_PLAN.md.

Args: panel.csv bam.csv.gz out.json [--pool other_panel.csv ...]
Panel columns: epoch, range, turn, leader, slots, swaps, cases, cases_all (as written by build_strict_turn_panel.py).
"""
import argparse, csv, collections as C, gzip, json, math, random
import numpy as np

def load_bam(path):
    st = C.defaultdict(set)
    for r in csv.DictReader(gzip.open(path, "rt")):
        if r["bam_status"] in ("connected", "not_connected"):
            st[(r["identity_account_at_snapshot"], int(r["epoch"]))].add(r["bam_status"] == "connected")
    st = {k: int(next(iter(v))) for k, v in st.items() if len(v) == 1}
    b0 = min(e for (l, e), v in st.items() if v)
    first = {}
    for (l, e), v in st.items():
        if v and (l not in first or e < first[l]): first[l] = e
    return st, b0, first

def build(panels, st, b0, outcome="cases", unknown_as_zero=False):
    rows, drop = [], C.Counter()
    for p in panels:
        for r in csv.DictReader(open(p)):
            l, e, s = r["leader"], int(r["epoch"]), int(r["swaps"])
            if not l or l == "CONFLICT": drop["no_or_conflicting_leader"] += 1; continue
            if s <= 0: drop["no_swaps"] += 1; continue
            if e < b0: d = 0
            elif (l, e) in st: d = st[(l, e)]
            elif unknown_as_zero: d = 0
            else: drop["bam_unknown"] += 1; continue
            rows.append((l, e, d, s, int(r[outcome])))
    return rows, drop

def fe_poisson(rows, X, it=400):
    """Poisson with leader and epoch effects, offset log swaps. X: n x k. Returns beta, clustered V, H, fitted pieces."""
    Ls = {}; Es = {}
    li = np.array([Ls.setdefault(r[0], len(Ls)) for r in rows]); ei = np.array([Es.setdefault(r[1], len(Es)) for r in rows])
    y = np.array([r[4] for r in rows], float); off = np.log(np.array([r[3] for r in rows], float)); X = np.asarray(X, float)
    nL, nE, k = len(Ls), len(Es), X.shape[1]
    keepL = np.bincount(li, y, nL) > 0; keepE = np.bincount(ei, y, nE) > 0   # groups with no case carry no information
    m = keepL[li] & keepE[ei]
    li, ei, y, off, X = li[m], ei[m], y[m], off[m], X[m]
    if y.sum() == 0 or np.all(X.std(0) == 0): return None
    a = np.zeros(nL); b = np.zeros(nE); beta = np.zeros(k)
    for _ in range(it):
        xb = X @ beta
        a = np.log(np.maximum(np.bincount(li, y, nL), 1e-300) / np.maximum(np.bincount(li, np.exp(off + b[ei] + xb), nL), 1e-300))
        b = np.log(np.maximum(np.bincount(ei, y, nE), 1e-300) / np.maximum(np.bincount(ei, np.exp(off + a[li] + xb), nE), 1e-300))
        mu = np.exp(off + a[li] + b[ei] + xb)
        g = X.T @ (y - mu); H = (X * mu[:, None]).T @ X
        try: step = np.linalg.solve(H + 1e-10 * np.eye(k), g)
        except np.linalg.LinAlgError: return None
        step = np.clip(step, -1, 1); beta += step
        if np.max(np.abs(step)) < 1e-8: break
    mu = np.exp(off + a[li] + b[ei] + X @ beta)
    Xt = X.copy()
    for _ in range(100):
        Xt -= np.stack([np.bincount(li, mu * Xt[:, j], nL) / np.maximum(np.bincount(li, mu, nL), 1e-300) for j in range(k)], 1)[li]
        Xt -= np.stack([np.bincount(ei, mu * Xt[:, j], nE) / np.maximum(np.bincount(ei, mu, nE), 1e-300) for j in range(k)], 1)[ei]
    H = (Xt * mu[:, None]).T @ Xt
    if np.linalg.cond(H) > 1e12: return None
    S = np.stack([np.bincount(li, Xt[:, j] * (y - mu), nL) for j in range(k)], 1)
    Hi = np.linalg.inv(H); V = Hi @ (S.T @ S) @ Hi
    nG = int(np.sum(np.bincount(li, minlength=nL) > 0)); V *= nG / max(nG - 1, 1)
    return {"beta": beta, "V": V, "rows_used": int(m.sum()), "leaders_used": nG, "cases_used": int(y.sum())}

def primary(rows):
    r = fe_poisson(rows, [[x[2]] for x in rows])
    if r is None: return None
    b, se = float(r["beta"][0]), float(math.sqrt(r["V"][0, 0]))
    z = b / se; p = math.erfc(abs(z) / math.sqrt(2))
    return {"rate_ratio_minus_1": math.exp(b) - 1, "ci95": [math.exp(b - 1.96 * se) - 1, math.exp(b + 1.96 * se) - 1], "p": p,
            "beta": b, "se": se, "rows_used": r["rows_used"], "leaders_used": r["leaders_used"], "cases_used": r["cases_used"]}

def lead_test(rows, first):
    X = []
    for l, e, d, s, y in rows:
        g = first.get(l); lead = [0, 0, 0, 0]
        if g is not None and d == 0 and e < g and g - e <= 24: lead[(g - e - 1) // 6] = 1
        X.append([d] + lead)
    X = np.array(X, float); yv = np.array([r[4] for r in rows])
    keep = [0] + [j for j in range(1, 5) if yv[X[:, j] == 1].sum() > 0]   # a lead bin with no case has no finite estimate
    r = fe_poisson(rows, X[:, keep])
    if r is None or len(keep) == 1: return {"available": False}
    bl = r["beta"][1:]; Vl = r["V"][1:, 1:]
    try: W = float(bl @ np.linalg.solve(Vl, bl))
    except np.linalg.LinAlgError: return {"available": False}
    df = len(bl)
    p = chi2_sf(W, df)
    return {"available": True, "lead_bins_without_cases": [["1-6", "7-12", "13-18", "19-24"][j - 1] for j in range(1, 5) if j not in keep],
            "leads_used": [["1-6", "7-12", "13-18", "19-24"][j - 1] for j in keep[1:]],
            "lead_rate_ratios_minus_1": [math.exp(x) - 1 for x in bl], "wald": W, "df": df, "p": p,
            "beta_D_with_leads": float(r["beta"][0])}

def chi2_sf(x, k):
    # regularised upper incomplete gamma Q(k/2, x/2) by series / continued fraction
    a, x = k / 2, x / 2
    if x <= 0: return 1.0
    if x < a + 1:
        s = t = 1 / a; n = a
        for _ in range(500): n += 1; t *= x / n; s += t
        return max(0.0, 1 - s * math.exp(-x + a * math.log(x) - math.lgamma(a)))
    b = x + 1 - a; c = 1e300; d = 1 / b; h = d
    for i in range(1, 500):
        an = -i * (i - a); b += 2; d = an * d + b; d = 1 / (d if abs(d) > 1e-300 else 1e-300)
        c = b + an / c; c = c if abs(c) > 1e-300 else 1e-300; h *= d * c
    return h * math.exp(-x + a * math.log(x) - math.lgamma(a))

def cohort_att(rows, first, per=1e5):
    agg = C.defaultdict(lambda: [0, 0])
    for l, e, d, s, y in rows:
        key = first.get(l, "never")                     # cohort = first connected epoch in the ValidatorHistory snapshot
        agg[(key, e)][0] += y; agg[(key, e)][1] += s
    rate = lambda g, e: agg[(g, e)][0] / agg[(g, e)][1] if agg[(g, e)][1] else None
    eps = sorted({e for _, e in agg}); out = []; prof = C.defaultdict(lambda: [0.0, 0.0])
    for g in sorted({g for g, _ in agg if g != "never"}):
        pre = [e for e in eps if e < g and rate(g, e) is not None and rate("never", e) is not None]
        if not pre: continue
        base = pre[-1]
        for e in eps:
            if e == base or rate(g, e) is None or rate("never", e) is None: continue
            att = (rate(g, e) - rate(g, base)) - (rate("never", e) - rate("never", base)); w = agg[(g, e)][1]
            out.append((g, e, att, w)); k = e - g
            prof[k][0] += att * w; prof[k][1] += w
    f = lambda xs: sum(a * w for a, w in xs) / sum(w for _, w in xs) if xs else None
    post = f([(a, w) for g, e, a, w in out if e >= g]); pre_m = f([(a, w) for g, e, a, w in out if e < g])
    binned = C.defaultdict(lambda: [0.0, 0.0])
    for k, (s, w) in prof.items(): kb = (k // 6) * 6; binned[kb][0] += s; binned[kb][1] += w
    return post * per if post is not None else None, pre_m * per if pre_m is not None else None, \
        {f"{k}..{k + 5}": round(v[0] / v[1] * per, 3) for k, v in sorted(binned.items()) if v[1]}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("panel"); ap.add_argument("bam"); ap.add_argument("out")
    ap.add_argument("--pool", nargs="*", default=[]); ap.add_argument("--draws", type=int, default=999); a = ap.parse_args()
    st, b0, first = load_bam(a.bam); rng = random.Random(20261214)
    rows, drop = build([a.panel], st, b0)
    out = {"first_bam_epoch": b0, "turns": len(rows), "dropped": dict(drop), "leaders": len({r[0] for r in rows}),
           "cases": sum(r[4] for r in rows), "swaps": sum(r[3] for r in rows),
           "by_status": {k: {"turns": sum(1 for r in rows if r[2] == d), "cases": sum(r[4] for r in rows if r[2] == d),
                             "swaps": sum(r[3] for r in rows if r[2] == d)} for k, d in (("bam", 1), ("not_bam", 0))}}
    out["primary"] = primary(rows)
    byL = C.defaultdict(list)
    for r in rows: byL[r[0]].append(r)
    Ls = sorted(byL); bs = []
    for _ in range(a.draws):
        smp = [(f"{l}#{j}",) + x[1:] for j, l in enumerate(rng.choices(Ls, k=len(Ls))) for x in byL[l]]
        res = fe_poisson(smp, [[x[2]] for x in smp])
        if res is not None: bs.append(float(res["beta"][0]))
    bs.sort()
    out["primary_bootstrap"] = {"draws_ok": len(bs), "ci95": [math.exp(bs[int(.025 * len(bs))]) - 1, math.exp(bs[int(.975 * len(bs)) - 1]) - 1] if len(bs) >= 100 else None}
    out["pretrend"] = lead_test(rows, first)
    att, pre_m, prof = cohort_att(rows, first)
    out["cohort_att_cases_per_100k_swaps"] = att; out["cohort_pre_mean_per_100k"] = pre_m; out["cohort_event_time_per_100k"] = prof
    adopters = sorted({r[0] for r in rows if r[0] in first}); gs = [first[l] for l in adopters]; pl = []
    for _ in range(a.draws):
        rng.shuffle(gs); fake = dict(zip(adopters, gs))
        res = fe_poisson(rows, [[int(r[0] in fake and r[1] >= fake[r[0]] and r[1] >= b0)] for r in rows])
        if res is not None: pl.append(float(res["beta"][0]))
    if pl and out["primary"]:
        b = out["primary"]["beta"]; pl.sort()
        out["placebo"] = {"draws_ok": len(pl), "share_as_extreme": sum(abs(x) >= abs(b) for x in pl) / len(pl),
                          "central95_rate_ratio_minus_1": [math.exp(pl[int(.025 * len(pl))]) - 1, math.exp(pl[int(.975 * len(pl)) - 1]) - 1]}
    sens = {}
    r2, _ = build([a.panel], st, b0, unknown_as_zero=True); sens["unknown_as_0"] = primary(r2)
    r3, _ = build([a.panel], st, b0, outcome="cases_all"); sens["all_strict_tiers"] = primary(r3)
    if a.pool: r4, _ = build([a.panel] + a.pool, st, b0); sens["pooled_with_exploratory"] = primary(r4)
    rE = fe_poisson([("all", e, d, s, y) for l, e, d, s, y in rows], [[r[2]] for r in rows])
    sens["epoch_effects_only_descriptive"] = None if rE is None else {"rate_ratio_minus_1": math.exp(rE["beta"][0]) - 1}
    out["sensitivity"] = sens
    p, pt = out["primary"], out["pretrend"]
    if p is None: verdict = "primary not estimable"
    elif pt.get("available") and pt["p"] < 0.10: verdict = "descriptive only (pre-trend p < 0.10)"
    elif p["ci95"][0] > 0 or p["ci95"][1] < 0: verdict = "effect"
    else: verdict = f"bound: BAM did not reduce the rate by more than {-p['ci95'][0] * 100:.0f}%"
    out["verdict_by_plan"] = verdict
    json.dump(out, open(a.out, "w"), indent=1, default=float); print(json.dumps(out, indent=1, default=float))

if __name__ == "__main__": main()
