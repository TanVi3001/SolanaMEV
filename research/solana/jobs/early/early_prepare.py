#!/usr/bin/env python3
"""Inputs of the early-sample analysis: keeps clusters and cases of passing epoch bands only (EARLY_SAMPLE_PLAN.md, point 7).
Args: events_dir strict_dir bands.json j1_root out_dir. Writes out/events_pass (links), out/strict_pass, out/leader_map.json."""
import collections as C, json, sys
from pathlib import Path
import pyarrow.parquet as pq
ev, sd, bd, j1, out = map(Path, sys.argv[1:6])
ok = [tuple(map(int, b.split("-"))) for b in json.load(open(bd))["pass_bands"]]
good = lambda e: any(lo <= e <= hi for lo, hi in ok)
n = C.Counter()
for s in ("dev", "holdout"):
    (out / "events_pass" / s).mkdir(parents=True, exist_ok=True); (out / "strict_pass" / s).mkdir(parents=True, exist_ok=True)
    for f in sorted((ev / s).glob("*.parquet")):
        e = int(pq.read_schema(f).metadata[b"epoch"]); n["clusters"] += 1
        if good(e):
            n["clusters_pass"] += 1; l = out / "events_pass" / s / f.name
            if not l.exists(): l.symlink_to(f.resolve())
    if not (sd / s / "cases.jsonl").exists(): (out / "strict_pass" / s / "cases.jsonl").write_text(""); continue
    L = [l for l in open(sd / s / "cases.jsonl")]; K = [l for l in L if good(json.loads(l)["epoch"])]
    (out / "strict_pass" / s / "cases.jsonl").write_text("".join(K)); n["cases"] += len(L); n["cases_pass"] += len(K)
T = C.defaultdict(set)
for f in j1.rglob("leaders.jsonl"):
    if ".staging" in f.parts: continue
    for l in open(f):
        r = json.loads(l)
        if r["leader"]: T[r["slot"] // 4].add(r["leader"])
json.dump({str(k): next(iter(v)) for k, v in T.items() if len(v) == 1}, open(out / "leader_map.json", "w"))
print("pass bands", ok, dict(n), "turns", len(T), "conflicting", sum(len(v) > 1 for v in T.values()))
