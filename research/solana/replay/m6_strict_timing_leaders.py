#!/usr/bin/env python3
"""Inputs for R2 and R3 on the rebuilt strict cases (runs on HPC).

For each rebuilt case: tx_index of every pool swap and the largest tx_index among all swap events of that slot (a lower
bound on block length). For R3: the leader of every interior slot of the Tier B sample, with the number of interior
slots and main-class cases per leader. Args: rebuilt.jsonl events_dir leader_map.json strict_dir out.json
"""
import collections as C, json, sys
from pathlib import Path
import pyarrow.parquet as pq
reb, evd, lm, sd, out = sys.argv[1:6]
R = [json.loads(l) for l in open(reb)]; R = [r for r in R if r["status"] == "ok"]
L = {int(k): v for k, v in json.load(open(lm)).items()}
main = C.Counter()
for s in ("dev", "holdout"):
    for l in open(Path(sd) / s / "cases.jsonl"):
        c = json.loads(l)
        if c["tier"] == "same_slot_adjacent": main[c["slot"]] += 1
by = C.defaultdict(list)
for r in R: by[r["range"]].append(r)
tim = {}; slots = C.Counter(); cases = C.Counter(); unknown = 0
for f in sorted(Path(evd).glob("*/*.parquet")):
    rg = "range=" + f.stem.split("_", 1)[1]; md = {k.decode(): v.decode() for k, v in pq.read_schema(f).metadata.items() if k in (b"lo", b"hi")}
    lo, hi = int(md["lo"]), int(md["hi"])
    for s in range(lo, hi + 1):
        v = L.get(s // 4)
        if v is None: unknown += 1; continue
        slots[v] += 1; cases[v] += main[s]
    if rg not in by: continue
    want = {r["slot"] for r in by[rg]}
    t = pq.read_table(f, columns=["slot", "signature", "tx_index"], filters=[("slot", "in", sorted(want))]).to_pylist()
    mx = C.Counter(); ix = {}
    for e in t: mx[e["slot"]] = max(mx[e["slot"]], e["tx_index"]); ix[e["signature"]] = e["tx_index"]
    for r in by[rg]:
        tim[r["state"]["entry"][0]] = {"max_tx_index": mx[r["slot"]], "tx_index": {s["sig"]: ix.get(s["sig"]) for s in r["state"]["swaps"]}, "leader": L.get(r["slot"] // 4)}
json.dump({"cases": tim, "leaders": {v: [slots[v], cases[v]] for v in slots}, "slots_without_leader": unknown}, open(out, "w"))
print(len(tim), "cases;", len(slots), "leaders;", sum(slots.values()), "interior slots;", sum(cases.values()), "main cases with leader; unknown", unknown)
