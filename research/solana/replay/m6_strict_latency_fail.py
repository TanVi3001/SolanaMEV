#!/usr/bin/env python3
"""RQ3: added waiting time and slippage failures of ordinary swaps under R0-R4, on the rebuilt strict cases.

Uses m6_strict_r0_r4 unchanged (same cases, same rules, same adaptive choice at victim tolerance 0).
Ordinary swap: every swap of the pool in the slot that is not a leg of the attacker.
Failure: the swap's output is below (1 - s) times its quote, for s in 0.5, 1 and 5 percent. Quote = output of the swap alone on
the pool state at the start of the slot (what a wallet shows before sending). User limits are not observed, so s is assumed, and a
failed swap still moves the pool in this count (no knock-on effects). R0 has failures too; the cost of a rule is the difference.
Attacker: none, static (observed legs) or adaptive (best size under that rule).
Waiting time, for a slot of T ms and arrival t = T * tx_index / block length: R2 until the end of the window; R1 and R4
until the end of the slot, since the order is known only when the slot is complete. R3 adds none. Network and compute time are not modelled.
Args: rebuilt.jsonl timing_leaders.json out.json
"""
import collections as C, json, random, sys
import m6_strict_r0_r4 as m
S = (.005, .01, .05); DR = 100
def main():
    T = json.load(open(sys.argv[2])); R = [json.loads(l) for l in open(sys.argv[1])]; R = [r for r in R if r["status"] == "ok" and r["asset"] == m.WSOL]
    if len(sys.argv) > 4: R = R[:int(sys.argv[4])]
    rng = random.Random(20261215); F = C.defaultdict(list); W = C.defaultdict(list)
    for r in R:
        st = m.prepare(r, T); legs = st["_legs"]; att = legs["entry"] | legs["exit"]; ord_ = [s for s in st["swaps"] if s["sig"] not in att]
        q = {s["sig"]: m.swap(dict(st["reserves"]), st["keep"], s, s["din"]) for s in ord_}
        for name, make in m.rules(st).items():
            n = 1 if name.startswith(("R0", "R2")) else DR; al = m.evaluate(st, make, random.Random(rng.random()), n)["adaptive_alpha"]
            c = C.Counter(); plans = [make(random.Random(rng.random())) for _ in range(n)]
            for p in plans:
                ad = (p[2] if len(p) > 2 else p[0]) if al else p[1]
                for k, g, a in (("none", p[1], None), ("static", p[0], None), ("adaptive", ad, al or None)):
                    y, _ = m.run(st, g, legs, a, None)
                    for s in ord_:
                        for x in S: c[k, x] += y[s["sig"]] < q[s["sig"]] * (1 - x)
            F[name].append((r["attacker"], len(ord_), {k: v / n for k, v in c.items()}))
        for s in ord_:
            t = st["_t"][s["sig"]] / 400
            for TT in (400, 200):
                W["R1/R4 end of slot", TT].append((1 - t) * TT)
                for w in (50, 100, 200, 400):
                    if w <= TT: W[f"R2_w{w}", TT].append(min(w - (t * TT) % w, TT - t * TT))
    out = {"cases": len(R), "ordinary_swaps": sum(x[1] for x in F["R0"]), "fail_share": {}, "wait_ms": {}}
    A = sorted({x[0] for x in F["R0"]})
    for n, xs in F.items():
        by = C.defaultdict(list); [by[x[0]].append(x) for x in xs]; base = C.defaultdict(list); [base[x[0]].append(x) for x in F["R0"]]; o = {}
        for k in ("none", "static", "adaptive"):
            for x in S:
                sh = lambda L: sum(z[2].get((k, x), 0) for z in L) / sum(z[1] for z in L)
                g = random.Random(1); bs = []
                for _ in range(1000):
                    a = g.choices(A, k=len(A)); bs.append(sh([z for w in a for z in by[w]]) - sh([z for w in a for z in base[w]]))
                bs.sort(); o[f"{k}_s{x}"] = {"share": round(sh(xs), 4), "minus_R0": round(sh(xs) - sh(F["R0"]), 4), "ci95_by_attacker": [round(bs[25], 4), round(bs[974], 4)]}
        out["fail_share"][n] = o
    for (n, TT), v in W.items(): v.sort(); out["wait_ms"][f"{n} slot {TT}ms"] = {"mean": round(sum(v) / len(v), 1), "p50": round(v[len(v) // 2], 1), "p95": round(v[int(.95 * len(v))], 1)}
    json.dump(out, open(sys.argv[3], "w"), indent=1)
    for n, o in out["fail_share"].items(): print(n, {k: (v["share"], v["minus_R0"], v["ci95_by_attacker"]) for k, v in o.items() if "0.01" in k})
    print(json.dumps(out["wait_ms"], indent=0), out["cases"], out["ordinary_swaps"])
if __name__ == "__main__": main()
