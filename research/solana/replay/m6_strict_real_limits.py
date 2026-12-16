#!/usr/bin/env python3
"""RQ3 again with the slippage limits the senders really set (real_limits_decode.py). Rules and cases of m6_strict_r0_r4, unchanged.

A swap with limit rho reverts if its modelled output is below rho times its modelled output in the observed block. A reverted swap does
not move the pool, so later swaps see the effect. Observed swaps all landed, so failures under R0 with the observed attack are 0
by construction; failures of a rule are the extra ones it causes. Transactions that failed on chain are not in the cases.
Swaps whose limit could not be read: scenario B (main) a limit drawn from the read limits of the same role; scenario C only cases in
which the limits of all victims were read, other unread swaps without limit. (Version 1 also had A, unread = no limit for victims too;
it let the attacker take without bound from victims we know nothing about and is superseded.)
Attacker: none, static (observed legs) or adaptive: entry size with the highest mean profit, knowing all limits, trades only at a profit.
In the older run victims had no slack at all; here the adaptive attacker can push each victim to its real limit.
Loss: only victims that land in both runs; a reverted victim loses its fee, counted as a failure instead.
Intervals: 1,000 resamples of attacker wallets. Args: rebuilt.jsonl timing_leaders.json limits.json out.json [max cases]"""
import collections as C, json, random, sys
_v, sys.argv = sys.argv, sys.argv[:1]; import m6_strict_r0_r4 as m; sys.argv = _v   # m reads argv[4] as its own tolerance
DR = 60
def main():
    T = json.load(open(sys.argv[2])); LIM = json.load(open(sys.argv[3])); R = [r for r in map(json.loads, open(sys.argv[1])) if r["status"] == "ok" and r["asset"] == m.WSOL]
    if len(sys.argv) > 5: R = R[:int(sys.argv[5])]
    pool = {k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k] for k in ("victim", "other")}; out = {}
    R0_ = R
    for sc in ("B", "C"):
        R = R0_ if sc == "B" else [r for r in R0_ if all("rho" in LIM.get(f"{r['state']['entry'][0]}|{v}", {}) for v in r["state"]["victims"])]
        rng = random.Random(20261215); rows = C.defaultdict(list)
        for r in R:
            st = m.prepare(r, T); legs = st["_legs"]; att = legs["entry"] | legs["exit"]; ord_ = [s["sig"] for s in st["swaps"] if s["sig"] not in att]
            y0, _ = m.run(st, m.seq(st["swaps"]), legs); lim = {}; known = set()
            for s in ord_:
                o = LIM.get(f"{st['entry'][0]}|{s}", {}); role = "victim" if s in legs["victims"] else "other"; rho = o.get("rho")
                if rho is not None: known.add(s)
                elif sc == "B": rho = rng.choice(pool[role])
                if rho is not None: lim[s] = rho * y0[s] * (1 - 1e-9)
            for name, make in m.rules(st).items():
                n = 1 if name.startswith(("R0", "R2")) else DR; plans = [make(random.Random(rng.random())) for _ in range(n)]
                def go(kind, al=None):
                    L = P = 0.0; f = C.Counter()
                    for p in plans:
                        g = p[1] if kind == "none" else p[0] if kind == "static" else p[2] if len(p) > 2 else p[0]
                        w, prof = m.run(st, g, legs, al, lim); P += prof
                        for s in ord_:
                            if w.get(s) is None: f["all"] += 1; f["known"] += s in known; f["victim"] += s in legs["victims"]
                        if kind != "none":
                            b, _ = m.run(st, p[1], legs, al, lim)
                            for s in st["swaps"]:
                                if s["sig"] in legs["victims"] and w.get(s["sig"]) and b.get(s["sig"]): L += s["din"] * (b[s["sig"]] / w[s["sig"]] - 1)
                    return L / n, P / n, {k: v / n for k, v in f.items()}
                no, sta = go("none"), go("static"); best = (0.0, 0.0, no[2], 0)
                for al in m.ALPHAS[1:]:
                    x = go("adaptive", al)
                    if x[1] > best[1] + 1e-9: best = (*x, al)
                rows[name].append({"a": r["attacker"], "n": len(ord_), "known": len(known), "none": no, "static": sta, "adaptive": best})
        A = sorted({r["attacker"] for r in R}); o = {}
        for name, xs in rows.items():
            by = C.defaultdict(list); [by[x["a"]].append((x, b)) for x, b in zip(xs, rows["R0"])]; allx = [z for w in by.values() for z in w]; q = {}
            def put(k, f):
                g = random.Random(1); v = []
                for _ in range(1000):
                    try: v.append(f([z for w in g.choices(A, k=len(A)) for z in by[w]]))
                    except ZeroDivisionError: pass
                v.sort(); q[k] = [round(f(allx), 4), round(v[int(.025 * len(v))], 4), round(v[int(.975 * len(v)) - 1], 4)]
            for k in ("none", "static", "adaptive"):
                put(f"fail_{k}", lambda L: sum(x[k][2].get("all", 0) for x, _ in L) / sum(x["n"] for x, _ in L))
                put(f"fail_known_{k}", lambda L: sum(x[k][2].get("known", 0) for x, _ in L) / sum(x["known"] for x, _ in L))
            for k in ("static", "adaptive"):
                q[f"loss_sol_{k}"] = round(sum(x[k][0] for x in xs) / 1e9, 3); put(f"reduction_{k}", lambda L: 1 - sum(x[k][0] for x, _ in L) / sum(b[k][0] for _, b in L))
            q["profit_sol_adaptive"] = round(sum(x["adaptive"][1] for x in xs) / 1e9, 3); q["no_trade"] = sum(x["adaptive"][3] == 0 for x in xs); o[name] = q
        out[sc] = o
        top = sorted((x["adaptive"][0] / 1e9 for x in rows["R0"]), reverse=True); out[sc + "_top_R0_adaptive_losses"] = top[:10]; print("top R0 adaptive losses", [round(x, 2) for x in top[:6]])
        print("scenario", sc, "cases", len(R), "ordinary", sum(x["n"] for x in rows["R0"]), "with limit read", sum(x["known"] for x in rows["R0"]))
        for n, q in o.items(): print(n, {k: v for k, v in q.items()})
    json.dump(out, open(sys.argv[4], "w"), indent=1)
if __name__ == "__main__": main()
