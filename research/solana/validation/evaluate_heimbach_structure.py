"""Chance controls for the Solana rules of Heimbach et al. (arXiv:2609.28115v1, Sec. 4 and App. B) on cached Tier B swaps.

Implemented from the text: H1 structure (aggregated runs, back legs resell 99-101 % of the front output, victim in the
front direction, of at least 1 % of the front size, at a worse price, SOL fronts of at least 0.01 SOL) and H2 (a victim
is not a leg of a candidate). H3 needs at least 100 sandwiches per wallet over the study window. A 0.2 % sample cannot
supply that, so H3 is only approximated: profit share >= 60 %, leg density >= 25 %, and a smaller count floor.
Not implemented: exits completed after the window, token transfers to a second wallet. Published thresholds, no tuning.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
sys.path.insert(0, str(ROOT / "validation"))
sys.path.insert(0, str(ROOT / "jobs"))
from evaluate_strict_rule import load  # noqa: E402
from m3_09_strict_round_trip import WSOL, round_trips  # noqa: E402
from proc_map import proc_map  # noqa: E402

SPANS = ("0", "1", "2-4", "5-8")


def found(es, lo, hi):
    c = []
    for r in round_trips(es, 8):
        a0, size = es[r.entry[0]], sum(es[i].ain for i in r.entry)
        out = sum(es[i].aout for i in r.entry)
        if not (0.99 <= r.ratio <= 1.01) or (a0.tin == WSOL and size < 10**7):
            continue
        if lo <= a0.slot and es[r.exit[-1]].slot <= hi:
            vs = [j for j in r.victims if es[j].ain * 100 >= size and es[j].ain * out > size * es[j].aout]
            c.append((r, vs))
    legs = {i for r, _ in c for i in r.entry + r.exit}
    for r, vs in c:
        if any(j not in legs for j in vs):
            s = "0" if r.span == 0 else "1" if r.span == 1 else "2-4" if r.span <= 4 else "5-8"
            yield [r.wallet, s, r.profit > 0, len({es[i].sig for i in r.entry + r.exit}), es[r.entry[-1]].sig]


def one(job) -> dict:
    f, reps = Path(job[0]), job[1]
    meta, pools = load(f)
    lo, hi = int(meta["lo"]), int(meta["hi"])
    res, swaps = defaultdict(list), Counter()
    for p, es in pools.items():
        swaps.update((e.trader or e.payer) for e in es if lo <= e.slot <= hi)
        if len(es) < 3:
            continue
        res["real"] += found(es, lo, hi)
        for k in range(reps):
            rng = random.Random(f"{meta['range']}:{p}:{k}")
            lab = []
            for s in range(0, len(es), 20):
                b = es[s:s + 20]
                lab += [replace(x, trader=y.trader, payer=y.payer) for x, y in zip(b, rng.sample(b, len(b)))]
            res[f"label{k}"] += found(lab, lo, hi)
            res[f"order{k}"] += found([replace(x, slot=y.slot, txi=y.txi) for x, y in zip(rng.sample(es, len(es)), es)], lo, hi)
    return {"res": res, "swaps": swaps}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--events", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.out.exists():
        raise SystemExit(f"{a.out} exists")
    fs = sorted(str(p) for s in ("dev", "holdout") for p in (a.events / s).glob("*.parquet"))
    R, swaps = defaultdict(list), Counter()
    for _, r in proc_map(__file__, "one", [(f, a.reps) for f in fs], a.workers):
        swaps.update(r["swaps"])
        for k, v in r["res"].items():
            R[k] += v

    def keep(rows, floor):
        n, pos, legs = Counter(), Counter(), Counter()
        for w, _, p, l, _ in rows:
            n[w] += 1; pos[w] += p; legs[w] += l  # noqa: E702
        ok = {w for w in n if n[w] >= floor and pos[w] >= 0.6 * n[w] and legs[w] >= 0.25 * swaps[w]}
        return [r for r in rows if r[0] in ok]

    tab = []
    for name, f in [("structure (H1+H2)", lambda x: x)] + [
            (f"structure + profit 60% + density 25% + count>={c}", lambda x, c=c: keep(x, c)) for c in (1, 2, 3, 5)]:
        sets = {k: f(v) for k, v in R.items()}
        for s in ("all",) + SPANS:
            cnt = {k: sum(s in ("all", r[1]) for r in v) for k, v in sets.items()}
            row = {"rule": name, "span": s, "observed": cnt.get("real", 0)}
            for c in ("label", "order"):
                row[c + "_mean"] = statistics.mean(cnt.get(f"{c}{k}", 0) for k in range(a.reps))
            row["wallets"] = len({r[0] for r in sets["real"] if s in ("all", r[1])})
            tab.append(row)
            print(row, flush=True)
    a.out.write_text(json.dumps({"source": "arXiv:2609.28115v1", "reps": a.reps, "ranges": len(fs), "note": __doc__,
                                 "table": tab, "real": R["real"]}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
