#!/usr/bin/env python3
"""Were the victims of the strict cases pushed to the slippage limit they had set? The rule does not use limits, so this is outside evidence.
Slack = 1 - rho (real_limits_decode.py). Unit: (case, swap). Groups, all from the same slots and pools:
  victim; other same direction as the entry; its subset `behind`: the swap just before it in the pool was also in that direction (pushed
  by ordinary flow, not by the attacker). Other swaps that themselves are legs of another wallet's round trip in the slot are dropped.
Case share: cases with at least one victim within 0.1% / 0.5% of its limit. Wallet share: mean over attackers. Intervals resample attackers.
Args: rebuilt.jsonl limits.json out.json"""
import collections as C, json, random, sys
R = [r for r in map(json.loads, open(sys.argv[1])) if r["status"] == "ok" and r["asset"].startswith("So111")]; L = json.load(open(sys.argv[2])); X = []; case = []
for r in R:
    st = r["state"]; sw = st["swaps"]; legs = set(st["entry"]) | set(st["exit"]); v = set(st["victims"]); e = st["entry"][0]; d = r["asset"]; best = None
    for i, s in enumerate(sw):
        o = L.get(f"{e}|{s['sig']}")
        if not o or "rho" not in o: continue
        sl = 1 - o["rho"]; g = "victim" if s["sig"] in v else "other_same" if s["in"] == d else "other_opposite"
        back = any(t["in"] != s["in"] and (abs(t["din"] / s["dout"] - 1) < .05 or abs(t["dout"] / s["din"] - 1) < .05) for t in sw if t is not s)
        if g != "victim" and back: g = "dropped_round_trip"
        X.append((g, sl, r["attacker"], r["epoch"], o["src"])); 
        if g == "other_same" and i and sw[i - 1]["in"] == d and sw[i - 1]["sig"] not in legs: X.append(("behind", sl, r["attacker"], r["epoch"], o["src"]))
        if g == "victim": best = min(sl, best if best is not None else 9)
    if best is not None: case.append((r["attacker"], r["epoch"], best, float(r["net_profit_raw"])))
A = sorted({c[0] for c in case}); O = {"groups": {}, "cases": len(case)}; g = random.Random(1); q = lambda v, p: round(sorted(v)[int(p * len(v))], 5)
for k in ("victim", "other_same", "behind", "other_opposite", "dropped_round_trip"):
    v = [x[1] for x in X if x[0] == k]; O["groups"][k] = {"n": len(v), "q25_50_75": [q(v, .25), q(v, .5), q(v, .75)], "within_0.1pct": round(sum(x <= .001 for x in v) / len(v), 3), "within_0.5pct": round(sum(x <= .005 for x in v) / len(v), 3)}
by = C.defaultdict(list); [by[c[0]].append(c) for c in case]
for t in (.001, .005):
    f = lambda z: sum(c[2] <= t for c in z) / len(z); b = sorted(f([c for w in g.choices(A, k=len(A)) for c in by[w]]) for _ in range(2000))
    O[f"case_share_{t}"] = [round(f(case), 3), round(b[50], 3), round(b[1949], 3)]; O[f"wallet_mean_{t}"] = round(sum(f(z) for z in by.values()) / len(by), 3)
    for lo, hi in ((0, 779), (780, 919), (920, 1100)): z = [c for c in case if lo <= c[1] <= hi]; O[f"case_share_{t}_{lo}_{hi}"] = [round(f(z), 3), len(z)]
O["victims_by_source_within_0.5pct"] = {s: [sum(x[0] == "victim" and x[4] == s and x[1] <= .005 for x in X), sum(x[0] == "victim" and x[4] == s for x in X)] for s in ("direct", "jupiter", "router", "inner", "direct_none")}
O["loose_cases_gt5pct"] = sum(c[2] > .05 for c in case); json.dump(O, open(sys.argv[3], "w"), indent=1); print(json.dumps(O, indent=0))
