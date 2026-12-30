#!/usr/bin/env python3
"""Positive control for multiwallet_slack_funding.py: victims of the known one-wallet cases, read by the same path (amounts from the event cache).
Also the slack distribution of patterns and controls. Args: sample.jsonl tx.jsonl main_tx.jsonl out.json"""
import collections as C, json, sys
from pathlib import Path
sys.path[:0] = ["replay", "validation", "jobs", "detection"]; import real_limits_decode as d, evaluate_strict_rule as ev
rd = lambda p: {q["sig"]: q["tx"] for q in map(json.loads, open(p))}; T, M = rd(sys.argv[2]), rd(sys.argv[3]); F = {f.stem.split("_", 1)[1]: f for f in Path("data/derived/m5_v2/events").glob("*/*.parquet")}; G = C.defaultdict(list)
for l in open(sys.argv[1]):
    s = json.loads(l); G[s["set"]].append(d.one(s, s["pool"], T.get(s["sig"])))
by = C.defaultdict(list)
for sp in ("dev", "holdout"):
    for c in map(json.loads, open(f"validation/evidence/strict-rule-20261212/{sp}/cases.jsonl")):
        if c["tier"] == "same_slot_adjacent": by[c["range"].replace("range=", "")].append(c)
for r, cs in by.items():
    _, P = ev.load(F[r])
    for c in cs:
        E = {e.sig: e for e in P[c["pool"]]}; v = c["victim_sigs"][0]
        if v in M: G["known one-wallet cases"].append(d.one({"sig": v, "din": E[v].ain, "dout": E[v].aout}, c["pool"], M[v]))
O = {}
for k, X in G.items():
    v = sorted(1 - o["rho"] for o in X if "rho" in o); O[k] = {"n": len(X), "read": len(v), "source": dict(C.Counter(o["src"] for o in X)), "q10_25_50_75": [round(v[int(q * len(v))], 4) for q in (.1, .25, .5, .75)], "within_0.5pct": round(sum(x <= .005 for x in v) / len(v), 3), "within_2pct": round(sum(x <= .02 for x in v) / len(v), 3)}; print(k, O[k])
json.dump(O, open(sys.argv[4], "w"), indent=1)
