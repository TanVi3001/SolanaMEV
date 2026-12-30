#!/usr/bin/env python3
"""Why did transactions on the attacked pool fail, and which of them would a rule have saved? Args: rebuilt.jsonl timing_leaders.json failed.jsonl tx.jsonl limits.json out.json

Part 1, all fetched failed transactions: error text from the logs, and whether the payer is a likely bot (at least 3 failures in these slots).
Part 2, failures by slippage with a readable order (direct or router limit, input amount): the order is put back into the slot at its position.
  would pass at R0      its output at that place, observed attack in place, is at least its limit. Should be rare: this tests the reconstruction.
  saved, no attack      fails with the attack and passes without it, same order: the attack caused the failure.
  saved by a rule       share of random orders (R1, R4 k=4) or the batch result (R2 100 ms) in which it passes, observed attack sizes."""
import collections as C, json, random, re, sys
A = sys.argv; sys.argv = A[:1]; import m6_strict_r0_r4 as m, real_limits_decode as d; sys.argv = A
T = json.load(open(A[2])); R = {r["state"]["entry"][0]: r for r in map(json.loads, open(A[1])) if r["status"] == "ok" and r["asset"] == m.WSOL}; X = {}
for l in open(A[4]): q = json.loads(l); X[q["sig"]] = q["tx"]
F = [json.loads(l) for l in open(A[3])]; pay = C.Counter(f["payer"] for f in F); G = [f for f in F if X.get(f["sig"])]; n = C.Counter(); kinds = C.Counter(); out = []; rng = random.Random(1)
def reason(t):
    L = " ".join(t["meta"].get("logMessages") or []); low = L.lower()
    if re.search(r"slippage|exceeds desired|toomuchsol|toolittlesol|minimum amount|insufficient output|amountoutbelowminimum", low.replace(" ", "")) or "slippage" in low or "exceeds desired" in low or "too little" in low or "too much sol" in low: return "slippage"
    if "insufficient funds" in low or "insufficient lamports" in low: return "funds"
    if "computational budget" in low or "exceeded cus" in low: return "compute"
    if "profit" in low or "not profitable" in low or "no arb" in low: return "no profit (bot)"
    a = re.findall(r"Error Message: ([^.]{3,50})", L); return "other: " + a[-1] if a else "other, no text"
def order(t, st):
    """(in mint, amount in, min out) of the order in the pool's two mints, or None. Only min-output and max-input AMM layouts or an adjacent (input, limit) pair."""
    M = list(st["reserves"]); msg = t["transaction"]["message"]; ix = msg["instructions"] + [i for g in t["meta"]["innerInstructions"] or [] for i in g["instructions"]]; tgt = next(x for x in M if x != m.WSOL)
    pre = {(x["mint"]): int(x["uiTokenAmount"]["amount"]) for x in t["meta"]["preTokenBalances"] or [] if x.get("owner") == msg["accountKeys"][0]["pubkey"]}
    for i in ix:
        if "data" not in i or i["programId"] not in d.DEX: continue
        b = d.b58(i["data"]); q = d.dex(i["programId"], b) if b else None
        if not q or q[1] is None or q[1] <= 1: continue
        h = b[:8].hex()
        if h == "33e685a4017f83ad": return tgt, d.u64(b, 8), q[1], "min"                    # PumpSwap sell
        if h == "66063d1201daebea": return m.WSOL, q[1], d.u64(b, 8), "exact_out"           # buy exact tokens for at most q[1]
        if h == "c62e1552b4d9e870": return m.WSOL, d.u64(b, 8), q[1], "min"
        if i["programId"] == d.AMM4 and b[0] in (9, 16):
            a = d.u64(b, 1); side = tgt if pre.get(tgt, -1) >= a and a > 0 and pre.get(tgt, 0) < 1000 * a else m.WSOL; return side, a, q[1], "min"
for f in G:
    t = X[f["sig"]]; k = reason(t); bot = pay[f["payer"]] >= 3; n["fetched"] += 1; kinds[k, "repeat payer" if bot else "single"] += 1
    if k != "slippage": continue
    r = R[f["case"]]; st = m.prepare(json.loads(json.dumps(r)), T); o = order(t, st)
    if not o: n["slippage, order not read"] += 1; continue
    side, a, lim, typ = o; oth = next(x for x in st["reserves"] if x != side); s = {"sig": f["sig"], "in": side, "out": oth, "din": a, "dout": 0}; sw = st["swaps"]; tc = T["cases"][f["case"]]; ti = lambda z: tc["tx_index"][z["sig"]]
    pos = sum(ti(z) < f["txi"] for z in sw); st["_t"][f["sig"]] = 400.0 * f["txi"] / (tc["max_tx_index"] + 1); att = st["_legs"]["entry"] | st["_legs"]["exit"]
    full = sw[:pos] + [s] + sw[pos:]; rest = [z for z in full if z["sig"] not in att]; L = {f["sig"]: lim}; ok = lambda g: m.run(st, g, st["_legs"], None, L)[0].get(f["sig"]) is not None
    st2 = dict(st, swaps=full); rr = m.rules(st2); DR = 60
    x = {"case": f["case"], "sig": f["sig"], "bot": bot, "type": typ, "R0": ok(m.seq(full)), "no_attack": ok(m.seq(rest)), "R1": sum(ok(rr["R1"](random.Random(rng.random()))[0]) for _ in range(DR)) / DR,
         "R2_w100": ok(rr["R2_w100"](rng)[0]), "R4_k4": sum(ok(rr["R4_k4"](random.Random(rng.random()))[0]) for _ in range(DR)) / DR, "after_entry": pos > min(i for i, z in enumerate(sw) if z["sig"] in st["_legs"]["entry"]), "gap": None}
    y = m.run(st, m.seq(full), st["_legs"])[0][f["sig"]]; x["gap"] = y / lim - 1; out.append(x); n["order read"] += 1
print(dict(n)); [print(v, k) for k, v in kinds.most_common(16)]
for g, Z in (("all", out), ("single payer", [x for x in out if not x["bot"]]), ("reconstruction agrees (fails at R0)", [x for x in out if not x["R0"]]), ("agrees, single payer", [x for x in out if not x["R0"] and not x["bot"]])):
    if Z: print(g, "n", len(Z), "cases", len({x["case"] for x in Z}), {k: round(sum(x[k] for x in Z) / len(Z), 3) for k in ("R0", "no_attack", "R1", "R2_w100", "R4_k4", "after_entry")}, "median output/limit-1", round(sorted(x["gap"] for x in Z)[len(Z) // 2], 4))
json.dump({"counts": dict(n), "reasons": [[*k, v] for k, v in kinds.most_common()], "orders": out}, open(A[6], "w"), indent=0)
