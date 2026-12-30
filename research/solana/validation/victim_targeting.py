"""Do persistent round-trip wallets enter right before someone else's swap in the same direction?

Wallets: those kept by structure + profit 60 % + density 25 % + count >= 3 (evaluate_heimbach_structure.py).
Every round trip of these wallets with 99-101 % resold is used, with or without a victim, so the set is not selected
on the outcome. Outcome: another wallet's swap in the pool within 5 transactions after the last entry swap (same slot),
in the entry direction ("same") or against it ("opp"). Reference: the same question asked after up to 40 other swaps
of other wallets in the same direction as the entry, at most 60 swaps away in the same pool.
Intervals: bootstrap over wallets.
"""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
sys.path.insert(0, str(ROOT / "validation"))
from evaluate_strict_rule import load  # noqa: E402
from m3_09_strict_round_trip import round_trips  # noqa: E402

events, real, out = Path(sys.argv[1]), json.load(open(sys.argv[2]))["real"], Path(sys.argv[3])
if out.exists():
    raise SystemExit(f"{out} exists")
fs = [p for s in ("dev", "holdout") for p in sorted((events / s).glob("*.parquet"))]
swaps, data = Counter(), []
for f in fs:
    meta, pools = load(f)
    lo, hi = int(meta["lo"]), int(meta["hi"])
    for es in pools.values():
        swaps.update((e.trader or e.payer) for e in es if lo <= e.slot <= hi)
n, pos, legs = Counter(), Counter(), Counter()
for w, _, p, l, _ in real:
    n[w] += 1; pos[w] += p; legs[w] += l  # noqa: E702
W = {w for w in n if n[w] >= 3 and pos[w] >= .6 * n[w] and legs[w] >= .25 * swaps[w]}


def after(es, i, skip):
    e, r = es[i], [0, 0]
    for j in range(i + 1, min(i + 12, len(es))):
        x = es[j]
        if x.slot != e.slot or x.txi - e.txi > 5:
            break
        if x.txi > e.txi and (x.trader or x.payer) not in skip and x.payer != e.payer:
            r[x.tin != e.tin] = 1
    return r


for f in fs:
    meta, pools = load(f)
    lo, hi = int(meta["lo"]), int(meta["hi"])
    for p, es in pools.items():
        if not any((e.trader or e.payer) in W for e in es):
            continue
        rng = random.Random(meta["range"] + p)
        for r in round_trips(es, 8):
            if r.wallet not in W or not .99 <= r.ratio <= 1.01 or es[r.entry[0]].slot < lo or es[r.exit[-1]].slot > hi:
                continue
            i = r.entry[-1]
            c = [j for j in range(max(0, i - 60), min(len(es), i + 61)) if es[j].tin == es[i].tin
                 and (es[j].trader or es[j].payer) != r.wallet and (es[j].trader or es[j].payer) not in W]
            if len(c) < 5:
                continue
            c = rng.sample(c, min(40, len(c)))
            ref = [after(es, j, {es[j].trader or es[j].payer, r.wallet}) for j in c]
            s = "0" if r.span == 0 else "1" if r.span == 1 else "2-4" if r.span <= 4 else "5-8"
            data.append((r.wallet, s, *after(es, i, {r.wallet}), sum(x[0] for x in ref) / len(ref), sum(x[1] for x in ref) / len(ref)))
res = []
for s in ("0", "1", "2-4", "5-8"):
    by = defaultdict(list)
    for d in data:
        if d[1] == s:
            by[d[0]].append(d[2:])
    rng, ws, bs = random.Random(1), sorted(by), []
    m = lambda rows: [sum(x[k] for x in rows) / len(rows) for k in range(4)]  # noqa: E731
    for _ in range(2000):
        x = m([y for w in rng.choices(ws, k=len(ws)) for y in by[w]])
        bs.append(x[0] - x[2])
    bs.sort()
    x = m([y for w in ws for y in by[w]])
    res.append({"span": s, "round_trips": sum(map(len, by.values())), "wallets": len(ws), "same": x[0], "opp": x[1],
                "ref_same": x[2], "ref_opp": x[3], "excess_same": x[0] - x[2], "ci95": [bs[49], bs[1949]]})
    print({k: round(v, 3) if isinstance(v, float) else v for k, v in res[-1].items()}, flush=True)
out.write_text(json.dumps({"note": __doc__, "persistent_wallets": len(W), "table": res}, indent=1) + "\n")
