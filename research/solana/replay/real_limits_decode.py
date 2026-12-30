#!/usr/bin/env python3
"""Slippage limits the senders really set, for the swaps of the rebuilt strict cases. Args: rebuilt.jsonl tx.jsonl out.json

rho = the smallest share of the observed output at which the transaction still lands (1 = no slack, 0.9 = 10% slack).
  min-output orders  rho = minimum output / observed output;   max-input orders  rho = observed input / maximum input.
Sources, all that are found are used and the tightest one counts, because every check must pass:
  jupiter   JUP6 route instructions carry quoted output and slippage_bps; limit = quote * (1 - bps / 10^4). `quote` is kept too.
  direct    the DEX instruction is sent by the user itself (top level).
  inner     the DEX instruction is called by another program and carries a minimum output above 1 unit. Maximum inputs of
            called instructions are not used: routers set them to the amount being spent, which would look like zero slack.
  router    another top-level program: a u64 next to (8 or 16 bytes after, or 8 before) a u64 equal to the swap's input (within 3%), lying
            between 30% and 100% of the observed output. This is an inference, reported separately.
Multi-hop orders: the router limit is compared with the output of the whole order, found among the pool output and the payer's
balance changes; the same rho is then applied to this pool's output (other hops assumed unchanged).
direct_none: the user's own DEX instruction has a minimum of 0 or 1, so there is no limit (rho = 0).
none: a called DEX instruction carries 0 or 1 and no other limit was found. The sender may still have a limit we cannot read."""
import collections as C, json, struct, sys
B58 = {c: i for i, c in enumerate("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")}
def b58(s):
    n = 0
    for c in s: n = n * 58 + B58[c]
    return b"\0" * (len(s) - len(s.lstrip("1"))) + n.to_bytes((n.bit_length() + 7) // 8, "big")
u64 = lambda b, o: struct.unpack_from("<Q", b, o)[0] if len(b) >= o + 8 else None
DEX = {"675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8", "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA", "cpamdpZCGKUy5JxQXB4dcpGPiikHawvSWAd6mEn1sGG", "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C",
       "LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj", "CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK", "whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc"}
JUP = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"; AMM4 = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
MINOUT = {"33e685a4017f83ad", "c62e1552b4d9e870", "f8c69e91e17587c8", "8fbe5adac41e33de", "faea0d7bd59c13ec", "9527de9bd37c981a", "2b04ed0b1ac91e62"}
MAXIN_OUT_FIRST = {"66063d1201daebea", "18d3742869039938", "5fc8472208090ba6"}      # (amount out, max in)
MAXIN_FIRST = {"37d96256a34ab4ad"}                                                   # (max in, amount out)
JUP_V1 = {"e517cb977ae3ad2a", "c1209b3341d69c81", "96564774a75d0e68", "e6798f50779f6aaa"}; JUP_V2 = {"bb64facc31c4af14": 8, "d19853937cfed8e9": 9}
def dex(pid, b):
    """-> ('min', limit) / ('max', limit) or None if the layout is not known"""
    if pid == AMM4:
        if b[0] in (9, 16): return "min", u64(b, 9)
        if b[0] in (11, 17): return "max", u64(b, 1)
        return None
    d = b[:8].hex()
    if d in MINOUT: return "min", u64(b, 16)
    if d in MAXIN_OUT_FIRST: return "max", u64(b, 16)
    if d in MAXIN_FIRST: return "max", u64(b, 8)
    if d == "414b3f4ceb5b5b88" and len(b) > 24: return ("max" if b[24] == 2 else "min"), u64(b, 16)
def jup(b):
    d = b[:8].hex()
    if d in JUP_V1: return u64(b, len(b) - 19), u64(b, len(b) - 11), struct.unpack_from("<H", b, len(b) - 3)[0]
    if d in JUP_V2: o = JUP_V2[d]; return u64(b, o), u64(b, o + 8), struct.unpack_from("<H", b, o + 16)[0]
def finals(t):
    m = t["meta"]; k = t["transaction"]["message"]["accountKeys"]; p = k[0]["pubkey"]; d = C.Counter()
    for sg, xs in ((-1, m["preTokenBalances"]), (1, m["postTokenBalances"])):
        for x in xs or []:
            if x.get("owner") == p: d[x["mint"]] += sg * int(x["uiTokenAmount"]["amount"])
    sol = m["postBalances"][0] - m["preBalances"][0] + m["fee"]; v = list(d.values()) + [sol, sol + 2039280, sol - 2039280]
    return [x for x in v if x > 0], [-x for x in v if x < 0]
def one(s, pool, t):
    """s: swap of the replay state (din, dout as seen by the pool)"""
    if not t or t["meta"]["err"]: return {"src": "no_tx"}
    msg = t["transaction"]["message"]; top = msg["instructions"]; inn = [i for g in t["meta"]["innerInstructions"] or [] for i in g["instructions"]]
    outs, ins = finals(t); outs = [s["dout"]] + outs; ins = [s["din"]] + ins; F = []; r = {"programs": [i["programId"] for i in top], "zero": False}
    near = lambda a, L, hi=1.0: min((x for x in L if x > 0 and a / x <= hi * 1.005), key=lambda x: abs(a / x - 1), default=None)
    for lv, xs in (("direct", top), ("inner", inn)):
        for i in xs:
            if "data" not in i: continue
            b = b58(i["data"]); q = dex(i["programId"], b) if b and i["programId"] in DEX else None
            if not q or q[1] is None: continue
            if pool not in i.get("accounts", ()) and not (lv == "direct" and any(x and abs(x / s["din"] - 1) < .03 for x in (u64(b, 1), u64(b, 8)))): continue
            if lv == "direct" and q[0] == "min" and q[1] <= 1: F.append(("direct_none", 0.0)); continue
            if q[0] == "min" and q[1] > 1: F.append((lv, q[1] / s["dout"]))
            elif q[0] == "min": r["zero"] = True
            elif q[1] >= 2 ** 63 or q[1] > 1000 * s["din"]: r["zero"] = True
            elif lv == "inner": r["zero"] = True       # routers compute this maximum while running, so it is always tight
            else: F.append((lv, min(1.0, 1.003 * s["din"] / q[1])))      # the pool sees the input net of some fees (about 0.3%)
    for i in top:
        if "data" not in i: continue
        b = b58(i["data"])
        if i["programId"] == JUP:
            q = jup(b)
            if q and q[1] and q[2] <= 10000:
                L = q[1] * (1 - q[2] / 1e4); f = near(L, outs)
                if f: F.append(("jupiter", L / f)); r |= {"bps": q[2], "quote_gap": q[1] / f - 1}
        elif i["programId"] not in DEX:
            for o in range(0, len(b) - 15):
                a, c, e = u64(b, o), u64(b, o + 8), u64(b, o + 16)
                for x, y in ((a, c), (c, a), (a, e)):
                    if x and y and any(abs(x / z - 1) < .03 for z in ins):
                        f = [y / z for z in outs if .3 <= y / z <= 1.0]
                        if f: F.append(("router", max(f)))
    ok = [x for x in F if x[1] <= 1.005]; r["bad"] = len(F) - len(ok)
    if ok: src, v = max(ok, key=lambda x: x[1]); r |= {"src": src, "rho": min(1.0, v), "all": ok}
    else: r["src"] = "bad" if F else "none" if r["zero"] else "unread"
    return r
def main():
    T = {x["sig"]: x["tx"] for x in map(json.loads, open(sys.argv[2]))}; O = {}
    for r in map(json.loads, open(sys.argv[1])):
        if r["status"] != "ok" or not r["asset"].startswith("So111"): continue
        st = r["state"]; leg = set(st["entry"]) | set(st["exit"]); vic = set(st["victims"])
        for s in st["swaps"]:
            if s["sig"] in leg or s["sig"] not in T: continue
            o = one(s, r["pool"], T[s["sig"]]); o |= {"role": "victim" if s["sig"] in vic else "other", "case": st["entry"][0]}; O[f"{st['entry'][0]}|{s['sig']}"] = o
    json.dump(O, open(sys.argv[3], "w"))
    for role in ("victim", "other"):
        X = [o for o in O.values() if o["role"] == role]; print(role, len(X), C.Counter(o["src"] for o in X).most_common())
        for k in ("direct", "direct_none", "jupiter", "inner", "router"):
            v = sorted(1 - o["rho"] for o in X if o["src"] == k)
            if v: print("  slack", k, len(v), [round(v[int(len(v) * q)], 4) for q in (.1, .25, .5, .75, .9)])
    un = C.Counter(next((p for p in o["programs"] if not p.startswith(("Comp", "AToken", "1111", "Token", "Memo"))), "?") for o in O.values() if o["src"] in ("none", "unread", "bad")); print("no limit read, main program", un.most_common(12))
    import random                                        # false matches of the router scan: same instructions, output of another swap
    g = random.Random(1); Q = [(r["pool"], s) for r in map(json.loads, open(sys.argv[1])) if r["status"] == "ok" for s in r["state"]["swaps"] if s["sig"] in T]; h = C.Counter()
    for pl, s in Q:
        x = one(dict(s, dout=s["dout"] * 10 ** g.uniform(-3, 3)), pl, dict(T[s["sig"]], meta=dict(T[s["sig"]]["meta"], preTokenBalances=[], postTokenBalances=[], postBalances=T[s["sig"]]["meta"]["preBalances"])) if T[s["sig"]] else None)
        h["n"] += 1; h["router"] += any(a == "router" for a, _ in x.get("all", ()))
    print("router scan against a random output size", dict(h)); two = [(dict(o["all"])) for o in O.values() if len({a for a, _ in o.get("all", ())}) > 1]; print("orders with two sources", len(two), two[:4])
if __name__ == "__main__": main()
