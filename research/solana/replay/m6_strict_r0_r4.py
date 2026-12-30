#!/usr/bin/env python3
"""Replay of the rebuilt strict cases under R0-R4, for a static and an adaptive attacker.

Victim loss in a run = sum over victims of din * (out without attacker / out with attacker - 1), in the victim's input
asset, where both runs use the same mechanism and the same random draws. Only SOL-input cases are summed.

Rules
  R0  observed order.
  R1  uniform random order of the slot's pool swaps (100 draws).
  R2  frequent batch auction with window w ms. Arrival time = tx_index / (largest swap tx_index in the slot + 1) * 400 ms,
      a proxy because arrival times are not observed. Swaps in one window clear at one uniform price: opposite flows are
      matched without fee and the net flow trades against the pool at the pool's average price (fee on the net only).
  R3  penalty on leaders with an abnormal case count. A leader is flagged if P(Poisson(rate * its interior slots) >= its
      main-class cases) < 0.05 / number of leaders. Static: cases in flagged leaders' slots do not happen. Adaptive:
      each leader keeps its count at the largest value that is not flagged and keeps its highest-loss cases.
  R4  k concurrent proposers with equal weight (no stake data per proposer). Routing model: each non-attacker swap goes to
      one proposer drawn uniformly; the attacker colludes with one proposer drawn uniformly and its legs go there. The block
      is the proposers' lists concatenated in a uniformly random order; each list keeps the observed order (100 draws).

Attackers
  static    the observed legs are kept (same sizes; under R2 at their observed times). No slippage limits; no profit reported.
  adaptive  chooses the entry size (alpha times the observed entry, alpha in ALPHAS, 0 = no trade) to maximise expected
            profit; the exit sells exactly the tokens bought. Victims revert if their output is below their observed
            output times (1 - TOL); the observed output is the least the victim accepted. Placement: R0/R1 keep the
            observed positions (R1 then shuffles); R2 entry joins the window in which the first victim arrives (it cannot
            act before seeing the victim) and the exit goes in the next window; R4 the attacker trades only if a victim
            was routed to its proposer and places the legs around the victims in that list.
The adaptive attacker cannot spam copies, split orders, pay for priority or move to other slots or pools.
Args: rebuilt.jsonl timing_leaders.json out.json [TOL]
"""
import collections as C, json, math, random, sys, time
from pathlib import Path
WSOL = "So11111111111111111111111111111111111111112"
ALPHAS = (0, .1, .25, .5, .75, 1, 1.5, 2, 3, 5, 8)
DRAWS = 100
TOL = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0

def swap(r, kp, s, din):
    o = r[s["out"]] * din * kp[s["in"]] / (r[s["in"]] + din * kp[s["in"]]); r[s["in"]] += din; r[s["out"]] -= o; return o

def batch(r, kp, orders):
    """Uniform-price clearing of orders [(order, din)] on a constant-product pool; returns outputs, updates r."""
    if len(orders) == 1: return [swap(r, kp, orders[0][0], orders[0][1])]
    A = orders[0][0]["in"]; B = orders[0][0]["out"]
    sa = sum(d for o, d in orders if o["in"] == A); sb = sum(d for o, d in orders if o["in"] == B)
    rA, rB = r[A], r[B]
    def ain(x): return rA * x / ((rB - x) * kp[A])            # A the pool needs to give x of B
    def aout(y): return rA * y * kp[B] / (rB + y * kp[B])     # A the pool pays for y of B
    m = rA / rB
    if sa > 0 and (sb == 0 or sa / sb > m / kp[A]):           # net buy of B
        lo, hi = 0.0, rB * (1 - 1e-12)
        for _ in range(200):
            x = (lo + hi) / 2
            if ain(x) * (x + sb) < sa * x: lo = x
            else: hi = x
        x = lo; p = ain(x) / x if x > 0 else m; r[A] += ain(x); r[B] -= x
    elif sb > 0 and (sa == 0 or sa / sb < m * kp[B]):         # net sell of B
        lo, hi = 0.0, sb
        for _ in range(200):
            y = (lo + hi) / 2
            if (sa * y / aout(y) if y > 0 else 0) + y < sb: lo = y
            else: hi = y
        y = hi; p = aout(y) / y; r[A] -= aout(y); r[B] += y
    else: p = sa / sb                                         # inside the fee band: matched without the pool
    return [d / p if o["in"] == A else d * p for o, d in orders]

def run(st, groups, legs, scale=None, limit=None):
    """Execute groups (lists of swaps; a group of one is sequential). scale: entry size factor (adaptive) or None (static).
    Returns ({sig: output or None if reverted}, attacker profit in entry asset; tokens still held at the end of the slot
    are sold into the pool after the slot's last swap)."""
    r = dict(st["reserves"]); kp = st["keep"]; out = {}; bought = 0.0; paid = 0.0; got = 0.0; sold = 0.0
    for g in groups:
        while True:
            orders = []
            for s in g:
                if s["sig"] in out and out[s["sig"]] is None: continue
                if scale is not None and s["sig"] in legs["entry"]: d = s["din"] * scale
                elif scale is not None and s["sig"] in legs["exit"]: d = bought if s["sig"] == legs["last_exit"] else 0
                else: d = s["din"]
                if d > 0: orders.append((s, d))
            if not orders: break
            r0 = dict(r); y = batch(r, kp, orders) if len(orders) > 1 else None
            if y is None:
                s, d = orders[0]; rr = dict(r); o = swap(rr, kp, s, d)
                if limit and s["sig"] in limit and o < limit[s["sig"]]: out[s["sig"]] = None; break
                r.update(rr); y = [o]
            bad = [s["sig"] for (s, d), o in zip(orders, y) if limit and s["sig"] in limit and o < limit[s["sig"]]]
            if bad: r.clear(); r.update(r0); out.update({b: None for b in bad}); continue
            for (s, d), o in zip(orders, y):
                out[s["sig"]] = o
                if s["sig"] in legs["entry"]: paid += d; bought += o
                elif s["sig"] in legs["exit"]: got += o; sold += d
            break
    A = legs["asset"]; B = next(k for k in r if k != A); left = bought - sold
    if left > 1e-9: got += swap(r, kp, {"in": B, "out": A}, left)     # unwind what is still held at the end of the slot
    return out, got - paid

def victim_loss(st, groups_with, groups_without, legs, scale, limit):
    w, prof = run(st, groups_with, legs, scale, limit); f, _ = run(st, groups_without, legs, scale, limit)
    L = 0.0
    for s in st["swaps"]:
        if s["sig"] in legs["victims"] and w.get(s["sig"]) and f.get(s["sig"]): L += s["din"] * (f[s["sig"]] / w[s["sig"]] - 1)
    return L, prof, sum(1 for s in st["swaps"] if s["sig"] in legs["victims"] and w.get(s["sig"]) is None)

def seq(sw): return [[s] for s in sw]

def evaluate(st, make, rng, draws):
    """make(rng) -> (groups with attacker, groups without). Static: alpha=None. Adaptive: best alpha by mean profit."""
    legs = st["_legs"]; seeds = [rng.random() for _ in range(draws)]
    plans = [make(random.Random(sd)) for sd in seeds]
    stat = [victim_loss(st, p[0], p[1], legs, None, None) for p in plans]
    best = None
    for al in ALPHAS:
        if al == 0: res = [(0.0, 0.0, 0)] * len(plans)
        else: res = [victim_loss(st, p[2] if len(p) > 2 else p[0], p[1], legs, al, st["_limit"]) for p in plans]
        mp = sum(x[1] for x in res) / len(res)
        if best is None or mp > best[0] + 1e-9: best = (mp, al, res)
    m = lambda xs, i: sum(x[i] for x in xs) / len(xs)
    return {"static_loss": m(stat, 0), "adaptive_loss": m(best[2], 0), "adaptive_profit": best[0],
            "adaptive_alpha": best[1], "adaptive_reverts": m(best[2], 2)}

def prepare(r, T):
    st = r["state"]; legs = {"entry": set(st["entry"]), "exit": set(st["exit"]), "victims": set(st["victims"])}
    ex = [s["sig"] for s in st["swaps"] if s["sig"] in legs["exit"]]; legs["last_exit"] = ex[-1]
    legs["asset"] = next(s["in"] for s in st["swaps"] if s["sig"] in legs["entry"]); st["_legs"] = legs
    y0, _ = run(st, seq(st["swaps"]), legs)              # modelled R0 outputs, so alpha = 1 reproduces the limit exactly
    st["_limit"] = {k: y0[k] * (1 - TOL) * (1 - 1e-9) for k in legs["victims"]}
    t = T["cases"][st["entry"][0]]; n = t["max_tx_index"] + 1
    st["_t"] = {s["sig"]: 400.0 * t["tx_index"][s["sig"]] / n for s in st["swaps"]}
    return st

def rules(st):
    sw = st["swaps"]; legs = st["_legs"]; isleg = lambda s: s["sig"] in legs["entry"] or s["sig"] in legs["exit"]
    rest = [s for s in sw if not isleg(s)]
    R = {"R0": lambda g: (seq(sw), seq(rest)),
         "R1": lambda g: (lambda q: (seq(q), seq([s for s in q if not isleg(s)])))(g.sample(sw, len(sw)))}
    for w in (50, 100, 200, 400):
        def r2(g, w=w):
            tb = lambda s: int(st["_t"][s["sig"]] // w); nb = max(tb(s) for s in sw) + 2
            def groups(items, when):
                G = [[] for _ in range(nb + 1)]
                for s in items: G[when(s)].append(s)
                return [x for x in G if x]
            v0 = min(tb(s) for s in sw if s["sig"] in legs["victims"])
            adapt = lambda s: v0 if s["sig"] in legs["entry"] else v0 + 1 if s["sig"] in legs["exit"] else tb(s)
            return groups(sw, tb), groups(rest, tb), groups(sw, adapt)
        R[f"R2_w{w}"] = r2
    for k in (2, 4, 8):
        def r4(g, k=k):
            lane = {s["sig"]: g.randrange(k) for s in rest}; a = g.randrange(k); order = list(range(k)); g.shuffle(order)
            for s in sw:
                if isleg(s): lane[s["sig"]] = a
            merge = lambda items: [s for j in order for s in items if lane[s["sig"]] == j]
            hit = any(lane[s["sig"]] == a for s in sw if s["sig"] in legs["victims"])
            adapt = seq(merge(sw)) if hit else seq(merge(rest))       # no victim seen: no trade
            return seq(merge(sw)), seq(merge(rest)), adapt
        R[f"R4_k{k}"] = r4
    return R

def main():
    t0 = time.time(); T = json.load(open(sys.argv[2])); rng = random.Random(20261213)
    R = [json.loads(l) for l in open(sys.argv[1])]; R = [r for r in R if r["status"] == "ok" and r["asset"] == WSOL]
    if len(sys.argv) > 5: R = R[:int(sys.argv[5])]
    rows = []
    for r in R:
        st = prepare(r, T); res = {}
        for name, make in rules(st).items():
            res[name] = evaluate(st, make, rng, 1 if name.startswith(("R0", "R2")) else DRAWS)
        rows.append((r, res))
    # R3 from leader counts
    L = T["leaders"]; nl = len(L); rate = sum(v[1] for v in L.values()) / sum(v[0] for v in L.values()); thr = 0.05 / nl
    def tail(mu, c): return 1 - sum(math.exp(-mu) * mu ** i / math.factorial(i) for i in range(c))
    flag = {l for l, (n, c) in L.items() if c > 0 and tail(rate * n, c) < thr}
    cap = {l: max(c for c in range(L[l][1] + 1) if c == 0 or tail(rate * L[l][0], c) >= thr) for l in flag}
    by = C.defaultdict(list)
    for r, res in rows: by[T["cases"][r["state"]["entry"][0]]["leader"]].append((res["R0"]["static_loss"], r["state"]["entry"][0]))
    kept = set()
    for l, xs in by.items():
        xs.sort(reverse=True); kept |= {e for _, e in (xs if l not in flag else xs[:cap[l]])}
    for r, res in rows:
        e = r["state"]["entry"][0]; b = res["R0"]["static_loss"]; fl = T["cases"][e]["leader"] in flag
        res["R3"] = {"static_loss": 0.0 if fl else b, "adaptive_loss": b if e in kept else 0.0}
    names = list(rows[0][1].keys()); att = C.defaultdict(list)
    for x in rows: att[x[0]["attacker"]].append(x)
    A = list(att.values()); base = sum(x[1]["R0"]["static_loss"] for x in rows); out = {}
    for n in names:
        o = {}
        for kind in ("static", "adaptive"):
            tot = sum(x[1][n][f"{kind}_loss"] for x in rows); bs = []
            for _ in range(1000):
                s = [x for g in rng.choices(A, k=len(A)) for x in g]; d = sum(x[1]["R0"]["static_loss"] for x in s)
                bs.append(1 - sum(x[1][n][f"{kind}_loss"] for x in s) / d)
            bs.sort(); o[f"{kind}_loss_sol"] = round(tot / 1e9, 3); o[f"{kind}_reduction"] = round(1 - tot / base, 3)
            o[f"{kind}_reduction_ci95_by_attacker"] = [round(bs[25], 3), round(bs[974], 3)]
        if n != "R3":
            o["adaptive_attacker_profit_sol"] = round(sum(x[1][n]["adaptive_profit"] for x in rows) / 1e9, 3)
            o["adaptive_no_trade_cases"] = sum(x[1][n]["adaptive_alpha"] == 0 for x in rows)
            o["adaptive_alpha_median"] = sorted(x[1][n]["adaptive_alpha"] for x in rows)[len(rows) // 2]
            o["adaptive_victim_reverts"] = round(sum(x[1][n]["adaptive_reverts"] for x in rows), 1)
        out[n] = o
    S = {"sol_cases": len(rows), "attackers": len(A), "r0_observed_loss_sol": round(base / 1e9, 3), "victim_tolerance": TOL,
         "r3_flagged_leaders": len(flag), "r3_leaders": nl, "r3_cases_in_flagged_leader_slots": sum(T["cases"][r["state"]["entry"][0]]["leader"] in flag for r, _ in rows),
         "rules": out, "runtime_s": round(time.time() - t0, 1)}
    Path(sys.argv[3]).write_text(json.dumps(S, indent=1)); print(json.dumps(S, indent=1))

if __name__ == "__main__": main()
