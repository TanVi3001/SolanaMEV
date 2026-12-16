#!/usr/bin/env python3
"""Analysis of TIP_SAMPLE_PLAN.md. Args: sample.jsonl jito.jsonl rpc_check.jsonl out.json"""
import collections as C, json, math, sys
E = 432000; ST = [(1019, 1020), (1023, 1024), (1036, 1037), (1052, 1053)]; T975 = {10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145}
TIP = set("96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5 HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49 DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL 3AVi9Tg9Uo68tJfuvoKvqKNWKkC5wPdSSdeBnizKZ6jT".split())
def tp(t, df):
    f = lambda x: (1 + x * x / df) ** (-(df + 1) / 2); c = math.gamma((df + 1) / 2) / math.sqrt(df * math.pi) / math.gamma(df / 2); n = 4000; h = abs(t) / n
    return max(0.0, 1 - 2 * c * (f(0) + f(abs(t)) + sum((4 if i % 2 else 2) * f(i * h) for i in range(1, n))) * h / 3)
S = [json.loads(l) for l in open(sys.argv[1])]; J = {r["sig"]: r for r in map(json.loads, open(sys.argv[2])) if r["status"] != "failed"}; B = C.defaultdict(list)
for r in S:
    j = J.get(r["sig"])
    if j: B[r["block"]].append((r, (j["tip"] or 0) / max(1, j["n"]) if j["status"] == "bundle" else None))
def out(x): t = sum(v or 0 for _, v in x); return {"n": len(x), "bundle_share": sum(v is not None for _, v in x) / len(x), "log10_tip": sum(math.log10(1 + (v or 0)) for _, v in x) / len(x), "tip_cost_share": t / (t + sum(r["fee"] for r, _ in x))}
O = {b: out(x) for b, x in B.items()}; pl = [(a, a + 5000) for e in (1019, 1020, 1023, 1024, 1036, 1037, 1052, 1053, 1063, 1064) for s in (0, 200000, 210000, 215000) for a in [e * E + s] if not (s == 0 and e % 1 == 0 and e in (1019, 1023, 1036, 1052, 1063)) and a in O and a + 5000 in O]
R = {"levels": {str(b): O[b] for b in sorted(O)}, "placebos": len(pl), "effects": {}, "check": {}}; df = len(pl) - 1; K = ("bundle_share", "log10_tip", "tip_cost_share")
for who, ps in (("per 50 ms step", ST), ("Alpenglow", [(1063, 1064)])):
    P = []
    for k in K:
        sd = math.sqrt(sum((O[b][k] - O[a][k]) ** 2 for a, b in pl) / len(pl)); j = [O[q * E][k] - O[q * E - 5000][k] for _, q in ps]; e = sum(j) / len(j); se = sd / math.sqrt(len(j)); p = tp(e / se, df); P.append((p, k))
        R["effects"][f"{who}: {k}"] = {"estimate": e, "ci95": [e - T975[df] * se, e + T975[df] * se], "p": p, "jumps": j, "pre": sum(O[q * E - 5000][k] for _, q in ps) / len(ps)}
    P.sort(); run = 0
    for i, (p, k) in enumerate(P): run = max(run, min(1, p * (3 - i))); R["effects"][f"{who}: {k}"]["p_holm"] = run
X = {r["sig"]: r["tx"] for r in map(json.loads, open(sys.argv[3]))}; n = C.defaultdict(C.Counter)
for r in S:
    t = X.get(r["sig"]); j = J.get(r["sig"])
    if r["rank"] >= 40 or not t or not j: continue
    m = t["meta"]; k = [a["pubkey"] for a in t["transaction"]["message"]["accountKeys"]]; tip = sum(b - a for q, a, b in zip(k, m["preBalances"], m["postBalances"]) if q in TIP)
    c = n[r["block"]]; c["n"] += 1; c["api_bundle"] += j["status"] == "bundle"; c["chain_tip"] += tip > 0; c["tip_not_in_api"] += tip > 0 and j["status"] == "none"; c["api_only"] += tip <= 0 and j["status"] == "bundle"
R["check"] = {str(b): dict(c) for b, c in sorted(n.items())}; R["check_total"] = dict(sum(n.values(), C.Counter())); R["check_steps"] = {f"{p}->{q}": [n[q * E - 5000]["tip_not_in_api"], n[q * E - 5000]["n"], n[q * E]["tip_not_in_api"], n[q * E]["n"]] for p, q in ST + [(1063, 1064)]}
json.dump(R, open(sys.argv[4], "w"), indent=1); f = lambda x: float(f"{x:.4g}")
print("placebos", len(pl), "looked up", sum(o["n"] for o in O.values())); [print(k, "pre", f(v["pre"]), "est", f(v["estimate"]), "CI", [f(x) for x in v["ci95"]], "p", round(v["p"], 3), "holm", round(v["p_holm"], 3), "jumps", [f(x) for x in v["jumps"]]) for k, v in R["effects"].items()]; print(R["check_total"], R["check_steps"])
