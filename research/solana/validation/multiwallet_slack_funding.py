#!/usr/bin/env python3
"""Different-wallet patterns, two outside signs: victim at its slippage limit, and a common funder of the two wallets.

Fixed before the limits were read (2026-12-15).
1. Slack of the victim of each adjacent different-wallet pattern against one matched swap (same pool, same direction, right behind a swap of
   that direction by another wallet, in no pattern). Expected among patterns by chance: the control share. Excess share = estimate of real
   attacks, as a share of patterns, interval by resampling clusters.
2. Pairs with the victim within 0.5% of its limit: funder = sender of the first SOL into the wallet, read from the oldest transaction if the
   wallet has at most 3,000 signatures. Control: the same first wallets paired with the second wallet of another pattern of the same epoch.
Args: sample.jsonl tx.jsonl jito.json funders_cache.jsonl out.json"""
import collections as C, json, os, random, sys, time, urllib.request
sys.path.insert(0, "replay"); import real_limits_decode as d
S = [json.loads(l) for l in open(sys.argv[1])]; T = {}
for l in open(sys.argv[2]): q = json.loads(l); T[q["sig"]] = q["tx"]
J = {r["entry"]: r["jito"] for r in json.load(open(sys.argv[3]))["rows"]}; X = []
for s in S:
    if s["sig"] not in T: continue
    o = d.one(s, s["pool"], T[s["sig"]])
    if "rho" in o: X.append({**s, "slack": 1 - o["rho"], "src_l": o["src"], "jito": J.get(s["entry"], "?")})
def share(L, t): return sum(x["slack"] <= t for x in L) / len(L) if L else float("nan")
P = [x for x in X if x["set"] == "pattern"]; K = [x for x in X if x["set"] == "control"]; O = {"read": [len(P), len(K)], "of": dict(C.Counter(s["set"] for s in S))}
G = sorted({x["range"] for x in X}); bp = C.defaultdict(list); bk = C.defaultdict(list); [bp[x["range"]].append(x) for x in P]; [bk[x["range"]].append(x) for x in K]; g = random.Random(1)
for t in (.001, .005):
    v = []
    for _ in range(2000):
        z = g.choices(G, k=len(G)); a = [x for r in z for x in bp[r]]; b = [x for r in z for x in bk[r]]
        if a and b: v.append(share(a, t) - share(b, t))
    v.sort(); O[f"within_{t}"] = {"pattern": round(share(P, t), 4), "control": round(share(K, t), 4), "difference_ci95": [round(v[int(.025 * len(v))], 4), round(v[int(.975 * len(v))], 4)]}
O["by_jito_within_0.005"] = {j: [round(share([x for x in P if x["jito"] == j], .005), 3), sum(x["jito"] == j for x in P)] for j in sorted({x["jito"] for x in P})}
O["by_epoch_within_0.005"] = {f"{a}-{b}": [round(share([x for x in L if a <= x["epoch"] <= b], .005), 3) if any(a <= x["epoch"] <= b for x in L) else None for L in (P, K)] for a, b in ((0, 779), (780, 919), (920, 1100))}
print(json.dumps(O, indent=0)); cache = {r["w"]: r for r in map(json.loads, open(sys.argv[4]))} if os.path.exists(sys.argv[4]) else {}; F = open(sys.argv[4], "a")
def rpc(me, pa):
    for k in range(7):
        try:
            r = json.loads(urllib.request.urlopen(urllib.request.Request("https://api.mainnet-beta.solana.com", json.dumps({"jsonrpc": "2.0", "id": 1, "method": me, "params": pa}).encode(), {"Content-Type": "application/json", "User-Agent": "research"}), timeout=40).read())
            if "error" not in r: time.sleep(.4); return r["result"]
        except Exception: pass
        time.sleep(2 * (k + 1))
def funder(w):
    if w in cache: return cache[w]["funder"]
    bef = None; f = "unread"; n = 0
    for _ in range(3):
        r = rpc("getSignaturesForAddress", [w, {"limit": 1000, **({"before": bef} if bef else {})}])
        if r is None: break
        n += len(r)
        if r: bef = r[-1]["signature"]
        if len(r) < 1000:
            t = rpc("getTransaction", [bef, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}]) if bef else None
            if t:
                I = t["transaction"]["message"]["instructions"] + [i for z in t["meta"]["innerInstructions"] or [] for i in z["instructions"]]
                q = [i["parsed"]["info"].get("source") for i in I if isinstance(i.get("parsed"), dict) and i["parsed"].get("type") in ("transfer", "createAccount") and i.get("program") == "system" and w in (i["parsed"]["info"].get("destination"), i["parsed"]["info"].get("newAccount"))]; f = q[0] if q else "none"
            break
    else: f = "too_active"
    cache[w] = {"w": w, "funder": f, "n": n}; F.write(json.dumps(cache[w]) + "\n"); F.flush(); return f
Q = [x for x in P if x["slack"] <= .005][:150]; ep = C.defaultdict(list); [ep[x["epoch"]].append(x) for x in P]; R = C.Counter(); RC = C.Counter(); hit = []
real = lambda f: f not in ("unread", "none", "too_active")
for x in Q:
    a, b = funder(x["A"]), funder(x["B"]); R["pairs"] += 1; R["both_read"] += real(a) and real(b); same = (real(a) and a in (b, x["B"])) or (real(b) and b == x["A"]); R["linked"] += same
    if same: hit.append({k: x[k] for k in ("epoch", "pool", "entry", "sig", "A", "B", "slack", "jito")} | {"funder_A": a, "funder_B": b})
    c = [z for z in ep[x["epoch"]] if z["B"] in cache and z["B"] != x["B"]]
    if c: z = g.choice(c)["B"]; h = funder(z); RC["pairs"] += 1; RC["both_read"] += real(a) and real(h); RC["linked"] += (real(a) and a in (h, z)) or (real(h) and h == x["A"])
O["funding"] = {"tight_patterns": dict(R), "control_pairs": dict(RC), "linked_cases": hit, "wallet_status": dict(C.Counter(v["funder"] if not real(v["funder"]) else "read" for v in cache.values()))}
print(json.dumps({k: v for k, v in O["funding"].items() if k != "linked_cases"})); [print(h) for h in hit[:12]]; json.dump(O, open(sys.argv[5], "w"), indent=1)
