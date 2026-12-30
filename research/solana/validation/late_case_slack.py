#!/usr/bin/env python3
"""Slack of the victims of the main-class cases from epoch 920 on (exploratory clusters), read as in real_limits_decode.py.
Amounts come from the event cache. Args: late_cases.json late_tx.jsonl out.json"""
import glob, json, sys
from pathlib import Path
sys.path[:0] = ["replay", "validation", "jobs", "detection"]; import real_limits_decode as d, evaluate_strict_rule as ev
T = {x["sig"]: x["tx"] for x in map(json.loads, open(sys.argv[2]))}; F = {Path(f).stem.split("_", 1)[1]: f for f in glob.glob("data/derived/m5_v2/events/*/*.parquet")}; O = []
for c in json.load(open(sys.argv[1])):
    _, P = ev.load(Path(F[c["range"].replace("range=", "")])); S = {e.sig: e for e in P[c["pool"]]}; v = []
    for s in c["victim_sigs"]:
        o = d.one({"sig": s, "din": S[s].ain, "dout": S[s].aout}, c["pool"], T.get(s)); v.append([o["src"], round(1 - o["rho"], 4) if "rho" in o else None])
    r = [x[1] for x in v if x[1] is not None]; O.append({"epoch": c["epoch"], "attacker": c["attacker"], "venue": c["venue"], "victims": v, "min_slack": min(r) if r else None}); print(c["epoch"], c["venue"], len(v), "read", len(r), "min slack", O[-1]["min_slack"])
R = [o for o in O if o["min_slack"] is not None]; print("cases", len(O), "read", len(R), "within 0.5%", sum(o["min_slack"] <= .005 for o in R)); json.dump(O, open(sys.argv[3], "w"), indent=1)
