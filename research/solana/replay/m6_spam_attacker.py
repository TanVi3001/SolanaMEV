#!/usr/bin/env python3
"""RQ3 with a stronger attacker: several copies of each leg that check the pool before they trade, and an exit in parts.

Fixed before the first run (2026-12-15). Cases, pool model and real limits as in m6_strict_real_limits.py, scenario B.
Attacker program: an entry copy buys only if no entry was made yet and at least one victim is still to come (a program can read the victims'
balances or the pool state); an exit copy sells only if the entry was made and no victim is still to come. Other copies fail and cost the base fee.
  R1     n copies of the entry and n of the exit, all shuffled with the other swaps.        n in 1, 2, 4, 8, 16, 32
  R4 k   the colluding proposer places one entry before and one exit after the victims of its list; n more copies of each leg go to every
         other proposer at random places.                                                    n in 0, 1, 2, 4, 8
  R2 w   entry in the first victim's window (as before), exit split evenly over the next q windows. q in 1, 2, 4
  R0     observed order (no reason to send copies).
For each case and rule the attacker takes the entry size and n (or q) with the highest mean profit after a fee per copy (5,000 lamports by default), or abstains.
Optimistic for the attacker: it knows the victims and their limits before the order is drawn. No priority fees or tips, no limit on copies per block.
Loss and failures as in m6_strict_real_limits. Args: rebuilt.jsonl timing_leaders.json limits.json out.json [max cases] [lamports per copy]"""
import collections as C, json, random, sys
_v, sys.argv = sys.argv, sys.argv[:1]; import m6_strict_r0_r4 as m; sys.argv = _v
FEE = int(_v[6]) if len(_v) > 6 else 5000
DR = 40; AL = (.5, 1, 1.5, 2, 3, 5)
def play(st, order, al, lim, size):
    """order: swaps and the marks 'E', 'X'. Returns outputs, profit in the input asset."""
    r = dict(st["reserves"]); kp = st["keep"]; L = st["_legs"]; A = L["asset"]; B = next(k for k in r if k != A); todo = set(L["victims"]); y = {}; have = paid = got = 0.0; done = False
    for s in order:
        if s == "E":
            if not done and todo: paid = size * al; have = m.swap(r, kp, {"in": A, "out": B}, paid); done = True
        elif s == "X":
            if done and not todo and have > 0: got += m.swap(r, kp, {"in": B, "out": A}, have); have = 0.0
        else:
            q = dict(r); o = m.swap(q, kp, s, s["din"]); todo.discard(s["sig"])
            if s["sig"] in lim and o < lim[s["sig"]]: y[s["sig"]] = None
            else: r = q; y[s["sig"]] = o
    if have > 0: got += m.swap(r, kp, {"in": B, "out": A}, have)
    return y, got - paid
def loss(st, w, b): return sum(s["din"] * (b[s["sig"]] / w[s["sig"]] - 1) for s in st["swaps"] if s["sig"] in st["_legs"]["victims"] and w.get(s["sig"]) and b.get(s["sig"]))
def main():
    T = json.load(open(sys.argv[2])); LIM = json.load(open(sys.argv[3])); R = [r for r in map(json.loads, open(sys.argv[1])) if r["status"] == "ok" and r["asset"] == m.WSOL]
    if len(sys.argv) > 5: R = R[:int(sys.argv[5])]
    pool = {k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k] for k in ("victim", "other")}; rng = random.Random(20261215); rows = C.defaultdict(list)
    for r in R:
        st = m.prepare(r, T); L = st["_legs"]; att = L["entry"] | L["exit"]; sw = [s for s in st["swaps"] if s["sig"] not in att]; size = sum(s["din"] for s in st["swaps"] if s["sig"] in L["entry"])
        y0, _ = m.run(st, m.seq(st["swaps"]), L); lim = {}; V = L["victims"]
        for s in sw:
            rho = LIM.get(f"{st['entry'][0]}|{s['sig']}", {}).get("rho"); lim[s["sig"]] = (rho if rho is not None else rng.choice(pool["victim" if s["sig"] in V else "other"])) * y0[s["sig"]] * (1 - 1e-9)
        def best(plans, fresh=None):
            """plans: {option: [(order with attacker, order without, copies)]}"""
            top = None; base = {}
            for opt, P in plans.items():
                for al in AL:
                    res = [(play(st, p, al, lim, size), q) for p, q, _ in P]; pr = sum(x[0][1] - FEE * c for x, (_, _, c) in zip(res, P)) / len(P)
                    if top is None or pr > top[0]: top = (pr, opt, al, res)
            on = top[0] > 0; opt, al = top[1], top[2]; P = plans[opt] if opt == 0 and len(plans[opt]) == 1 else fresh(opt) if on else next(iter(plans.values())); n = len(P); f = l = pr = 0.0
            for p, b, c in P:                     # fresh draws: the choice and its evaluation never share random orders
                y, _ = play(st, b, 0, lim, size); w, g = play(st, p, al, lim, size) if on else (y, 0.0)
                f += sum(w[s["sig"]] is None for s in sw)
                if on: l += loss(st, w, y); pr += g - FEE * c
            return {"profit": pr / n, "opt": opt if on else None, "alpha": al if on else 0, "loss": l / n, "fail": f / n}
        res = {}; i0 = min(i for i, s in enumerate(sw) if s["sig"] in V); i1 = max(i for i, s in enumerate(sw) if s["sig"] in V)
        res["R0"] = best({0: [(sw[:i0] + ["E"] + sw[i0:i1 + 1] + ["X"] + sw[i1 + 1:], sw, 2)]})
        def r1(n):
            out = []
            for _ in range(DR): o = sw + ["E"] * n + ["X"] * n; o = rng.sample(o, len(o)); out.append((o, [s for s in o if s not in ("E", "X")], 2 * n))
            return out
        res["R1 one copy"] = best({1: r1(1)}, r1); res["R1 copies"] = best({n: r1(n) for n in (1, 2, 4, 8, 16, 32)}, r1)
        for k in (2, 4, 8):
            def r4(n, k=k):
                out = []
                for _ in range(DR):
                    lane = [[] for _ in range(k)]; a = rng.randrange(k)
                    for s in sw: lane[rng.randrange(k)].append(s)
                    full = []; c = 2
                    for j in range(k):
                        x = list(lane[j]); vi = [i for i, s in enumerate(x) if s["sig"] in V]
                        if j == a: x = (x[:vi[0]] + ["E"] + x[vi[0]:vi[-1] + 1] + ["X"] + x[vi[-1] + 1:]) if vi else ["E"] + x + ["X"]
                        else:
                            for z in ["E"] * n + ["X"] * n: x.insert(rng.randrange(len(x) + 1), z)
                            c += 2 * n
                        full.append(x)
                    od = rng.sample(range(k), k); o = [s for j in od for s in full[j]]; out.append((o, [s for s in o if s not in ("E", "X")], c))
                return out
            res[f"R4_k{k} one proposer"] = best({0: r4(0)}, r4); res[f"R4_k{k} copies"] = best({n: r4(n) for n in (0, 1, 2, 4, 8)}, r4)
        for w in (50, 100, 200, 400):                 # batches: use the group executor of the base module
            tb = lambda s: int(st["_t"][s["sig"]] // w); v0 = min(tb(s) for s in sw if s["sig"] in V); nb = max(max(tb(s) for s in sw), v0) + 6; A = L["asset"]; B = next(x for x in st["reserves"] if x != A)
            def r2(al, q):
                rr = dict(st["reserves"]); y = {}; have = paid = got = 0.0; part = 0.0
                for b in range(nb):
                    g = [(s, s["din"]) for s in sw if tb(s) == b]; e = {"sig": "E", "in": A, "out": B}; x = {"sig": "X", "in": B, "out": A}
                    if al and b == v0: g.append((e, size * al))
                    if al and v0 < b <= v0 + q and part: g.append((x, part))
                    while g:
                        r0 = dict(rr); o = m.batch(rr, st["keep"], g); bad = [s["sig"] for (s, _), z in zip(g, o) if z < lim.get(s["sig"], 0)]
                        if not bad: break
                        rr.clear(); rr.update(r0); y.update({z: None for z in bad}); g = [z for z in g if z[0]["sig"] not in bad]
                    else: o = []
                    for (s, d), z in zip(g, o):
                        if s["sig"] == "E": paid = d; have = z; part = have / q
                        elif s["sig"] == "X": got += z; have -= d
                        else: y[s["sig"]] = z
                return y, got - paid
            ba, _ = r2(0, 1); o = [(p - FEE * (1 + q), q, al, y) for q in (1, 2, 4) for al in AL for y, p in [r2(al, q)]]
            for name, qs in (("one exit", (1,)), ("split exit", (1, 2, 4))):
                t = max((x for x in o if x[1] in qs), key=lambda x: x[0]); on = t[0] > 0; y = t[3] if on else ba
                res[f"R2_w{w} {name}"] = {"profit": max(0, t[0]), "opt": t[1] if on else None, "alpha": t[2] if on else 0, "loss": loss(st, y, ba) if on else 0.0, "fail": sum(y[s["sig"]] is None for s in sw)}
        for k, x in res.items(): rows[k].append({**x, "a": r["attacker"], "n": len(sw)})
    A = sorted({r["attacker"] for r in R}); out = {"cases": len(R)}
    for k, xs in rows.items():
        by = C.defaultdict(list); [by[x["a"]].append((x, b)) for x, b in zip(xs, rows["R0"])]; g = random.Random(1); v = []
        f = lambda Z: 1 - sum(x["loss"] for x, _ in Z) / sum(b["loss"] for _, b in Z)
        for _ in range(1000): v.append(f([z for a in g.choices(A, k=len(A)) for z in by[a]]))
        v.sort(); out[k] = {"loss_sol": round(sum(x["loss"] for x in xs) / 1e9, 2), "reduction": [round(f([z for b in by.values() for z in b]), 3), round(v[25], 3), round(v[974], 3)], "profit_sol": round(sum(x["profit"] for x in xs) / 1e9, 2),
                            "fail": round(sum(x["fail"] for x in xs) / sum(x["n"] for x in xs), 4), "no_trade": sum(x["opt"] is None for x in xs), "options": sorted(C.Counter(str(x["opt"]) for x in xs).items())}
        print(k, out[k])
    json.dump(out, open(sys.argv[4], "w"), indent=1)
if __name__ == "__main__": main()
