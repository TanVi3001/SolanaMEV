#!/usr/bin/env python3
"""Leader-turn panel for RQ2: one row per 4-slot leader turn inside the interior slots of each Tier B cluster.

Columns: epoch, range, turn, leader, slots (interior slots of the turn), swaps (swap events), cases (strict main-class
cases, tier same_slot_adjacent), attackers (distinct), cases_all (all strict tiers). Leaders come from leader-map JSON
files and/or leaders.jsonl written by the fetch (SOLMEV_CAPTURE_LEADER=1); a turn with two different leaders is CONFLICT. Args: --events DIR [DIR...] --cases FILE [FILE...] --leaders FILE [...] --out CSV
"""
import argparse, collections as C, csv, json
from pathlib import Path
import pyarrow.parquet as pq
ap = argparse.ArgumentParser(); ap.add_argument("--events", nargs="+", type=Path, required=True); ap.add_argument("--cases", nargs="+", type=Path, required=True)
ap.add_argument("--leaders", nargs="*", type=Path, default=[]); ap.add_argument("--leaders-j1-root", nargs="*", type=Path, default=[]); ap.add_argument("--out", type=Path, required=True); a = ap.parse_args()
L = {}
for p in a.leaders:
    for k, v in json.loads(p.read_text()).items():
        if L.setdefault(int(k), v) != v: raise SystemExit(f"leader maps disagree on turn {k}")
T = C.defaultdict(set)                     # leaders captured during the fetch (Fee reward of each block)
for root in a.leaders_j1_root:
    for f in root.rglob("leaders.jsonl"):
        for l in open(f):
            r = json.loads(l)
            if r["leader"]: T[r["slot"] // 4].add(r["leader"])
for t, v in T.items():
    v = next(iter(v)) if len(v) == 1 else "CONFLICT"
    if L.setdefault(t, v) != v: L[t] = "CONFLICT"
cs = C.defaultdict(list); ca = C.Counter()
for p in a.cases:
    for l in open(p):
        c = json.loads(l)
        ca[(c["range"], c["slot"] // 4)] += 1
        if c["tier"] == "same_slot_adjacent": cs[(c["range"], c["slot"] // 4)].append(c["attacker"])
rows = []; seen = set()
for d in a.events:
    for f in sorted(d.glob("*/*.parquet")):
        md = {k.decode(): v.decode() for k, v in pq.read_schema(f).metadata.items()}
        rg, lo, hi, ep = md["range"], int(md["lo"]), int(md["hi"]), int(md["epoch"])
        if rg in seen: raise SystemExit(f"range {rg} twice")
        seen.add(rg); n = C.Counter(s for s in pq.read_table(f, columns=["slot"])["slot"].to_pylist() if lo <= s <= hi)
        for t in range(lo // 4, hi // 4 + 1):
            sl = [s for s in range(4 * t, 4 * t + 4) if lo <= s <= hi]
            x = cs.get((rg, t), [])
            rows.append({"epoch": ep, "range": rg, "turn": t, "leader": L.get(t, ""), "slots": len(sl), "swaps": sum(n[s] for s in sl),
                         "cases": len(x), "attackers": len(set(x)), "cases_all": ca.get((rg, t), 0)})
with open(a.out, "w", newline="") as f:
    w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
print(len(seen), "ranges", len(rows), "turns", sum(r["cases"] for r in rows), "cases", sum(not r["leader"] for r in rows), "turns without leader")
