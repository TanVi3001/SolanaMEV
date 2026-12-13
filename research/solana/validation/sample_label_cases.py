#!/usr/bin/env python3
"""Draw real candidate cases for blinded labelling: 150 from the held-out ranges and 10 practice cases from the dev ranges.

Strata: A strict same-slot; B same-slot, late victim; C same wallet, 1-8 slots, profitable; D same wallet with a victim,
other rule conditions fail; E different wallets (M3-02 H3). At most three cases per first-leg wallet in a stratum.
With a fourth argument (cases JSON of version 1) it draws version 2: 60 held-out and 5 practice cases that share no displayed
transaction with version 1, at most one case per first-leg wallet in a stratum and no shared leg or victim between cases.
"""
import collections as C, json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "validation"), str(ROOT / "detection"), str(ROOT / "jobs")]
from evaluate_strict_rule import load
import m3_09_strict_round_trip as m
EV, H3, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
N = {"holdout": dict(A=50, B=25, C=25, D=25, E=25), "dev": dict(A=2, B=2, C=2, D=2, E=2)}
SEED, CAP, OLD, V2 = "label-v1-20261212", 3, set(), len(sys.argv) > 4
if V2:
    SEED, CAP = "label-v2-20261213", 1; OLD = {r["sig"] for c in json.loads(Path(sys.argv[4]).read_text())["cases"] for r in c["rows"]}
    N = {"holdout": dict(A=20, B=10, C=10, D=10, E=10), "dev": dict(A=1, B=1, C=1, D=1, E=1)}
rng = random.Random(SEED); split = {("range=" + p.stem.split("_", 1)[1]): (p.parent.name, p) for p in EV.glob("*/*.parquet")}
pop = C.defaultdict(list); seen = set()
for l in open(H3):
    if "H3_evasive" not in l: continue
    c = json.loads(l); k = c["frontrun_sigs"][0]
    if c["range"] in split and k not in seen:
        seen.add(k); pop[split[c["range"]][0], "E"].append((c["range"], c["pool"], c["frontrun_sigs"], [c["victim_sig"]], c["backrun_sigs"], c["attacker_frontrun"]))
for rg, (sp, p) in sorted(split.items()):
    meta, pools = load(p); lo, hi = int(meta["lo"]), int(meta["hi"])
    for pool, es in pools.items():
        for r in m.round_trips(es, 8):
            if not r.victims or es[r.entry[0]].slot < lo or es[r.exit[-1]].slot > hi: continue
            t = m.tier(es, r); s = {"same_slot_adjacent": "A", "same_slot_distant": "B", None: "D"}.get(t, "C")
            pop[sp, s].append((rg, pool, [es[i].sig for i in r.entry], [es[i].sig for i in r.victims], [es[i].sig for i in r.exit], r.wallet))
pick = []; sizes = {}
for sp, n in N.items():
    for s, k in n.items():
        L = sorted(pop[sp, s]); sizes[f"{sp}/{s}"] = len(L); rng.shuffle(L); cap = C.Counter(); got = 0
        for c in L:
            if got == k: break
            if cap[c[5]] >= CAP: continue
            sg = set(c[2] + c[3] + c[4])
            if V2 and sg & OLD: continue
            if V2: OLD |= sg
            cap[c[5]] += 1; got += 1; pick.append((sp, s, c))
        assert got == k, (sp, s, got)
rows = []; by = C.defaultdict(list)
for x in pick: by[x[2][0]].append(x)
for rg, L in by.items():
    meta, pools = load(split[rg][1]); act = C.defaultdict(C.Counter); rt = C.defaultdict(lambda: [0, 0])
    for pool, es in pools.items():
        for e in es: act[e.trader][pool] += 1
        for r in m.round_trips(es, 8): rt[r.wallet][0] += 1; rt[r.wallet][1] += bool(r.victims)
    for sp, s, (_, pool, en, vi, ex, w) in L:
        es = pools[pool]; ix = {e.sig: i for i, e in enumerate(es)}
        a, b = min(ix[x] for x in en), max(ix[x] for x in ex); pre, post = max(0, a - 8), min(len(es), b + 9)
        keep = {j for q in en + vi + ex for j in range(ix[q] - 4, ix[q] + 5)} | set(range(pre, a)) | set(range(b, post))
        if b - a <= 40: keep |= set(range(a, b))
        role = {**{q: "victim" for q in vi}, **{q: "entry" for q in en}, **{q: "exit" for q in ex}}
        show = [{"i": i, "role": role.get(es[i].sig), **{f: getattr(es[i], f) for f in ("slot", "txi", "sig", "payer", "trader", "tin", "tout", "nlegs", "venue")}, "ain": str(es[i].ain), "aout": str(es[i].aout)}
                for i in sorted(k for k in keep if pre <= k < post)]
        ws = {es[ix[q]].trader for q in en + ex}
        rows.append({"split": sp, "stratum": s, "range": rg, "epoch": int(meta["epoch"]), "pool": pool, "rows": show,
                     "wallets": {x: {"swaps_in_pool": act[x][pool], "swaps_all": sum(act[x].values()), "pools": len(act[x]), "round_trips": rt[x][0], "round_trips_with_other_buyer": rt[x][1]} for x in ws}})
OUT.write_text(json.dumps({"seed": SEED, "population": sizes, "cases": rows})); print(len(rows), sizes)
