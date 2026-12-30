#!/usr/bin/env python3
"""Chance controls for different-wallet sandwich patterns (RQ1, "evasive" class) on cached Tier B swaps.

Rule, fixed before the first run (2026-12-15), taken from m3_09 with one change: the exit is made by another wallet.
  entry a by A, exit c by B (trader B != A, and A does not trade back itself in the span), both plain single-leg swaps,
  opposite directions, profit after both network fees > 0, at least one swap of a third wallet in the entry direction in
  between. Each entry and each exit is used once (first match in ledger order).
  amount   exact: c sells exactly the raw amount a bought; near: ratio in [0.95, 1] but not exact.
  link     payer: both legs have the same fee payer; none: no link visible on the swap transactions.
  span     adjacent (one slot, first victim at most 5 transactions after the entry), distant, s1, s2_4, s5_8.
Controls as in evaluate_strict_rule: order (pool swaps in random order) and label (wallets permuted in blocks of 20).
Criterion, same as for the main class: observed >= 10 and > 5 x the larger control mean, in dev and in holdout.
Direction check: `opp` counts patterns that meet every condition except that the swaps in between go only AGAINST the entry;
trading bots without a victim should produce both kinds.
Args: --events DIR --out FILE [--reps 5] [--workers 3]
"""
import argparse, collections as C, hashlib, json, random, statistics, sys
from dataclasses import replace
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "validation"), str(ROOT / "jobs"), str(ROOT / "detection")]
import evaluate_strict_rule as ev
from m3_09_strict_round_trip import WSOL
from proc_map import proc_map
def patterns(es, lo, hi):
    used = set(); n = len(es)
    for i, a in enumerate(es):
        if a.nlegs != 1 or a.slot < lo or a.aout <= 0: continue
        best = None
        for j in range(i + 1, n):
            c = es[j]
            if c.slot - a.slot > 8 or c.slot > hi: break
            if c.tin == a.tin: continue
            if c.trader == a.trader: break                      # A closes or trades back itself
            if j in used or c.nlegs != 1: continue
            if not 0.95 <= c.ain / a.aout <= 1: continue
            if c.aout - a.ain - ((a.fee + c.fee) if a.tin == WSOL else 0) <= 0: continue
            best = j; break
        if best is None: continue
        c = es[best]; no = {a.trader, c.trader, a.payer, c.payer}
        mid = [k for k in range(i + 1, best) if es[k].trader not in no and es[k].payer not in no]
        if not mid: continue
        v = [k for k in mid if es[k].tin == a.tin]; used.add(best); sp = c.slot - a.slot
        f = es[(v or mid)[0]]
        s = ("adjacent" if f.slot == a.slot and f.txi - a.txi <= 5 else "distant") if sp == 0 else "s1" if sp == 1 else "s2_4" if sp <= 4 else "s5_8"
        yield "|".join(("victim" if v else "opp", "exact" if c.ain == a.aout else "near", "payer" if a.payer == c.payer else "none", s)), i, (v or mid)[0], best
def one(job):
    f, reps = Path(job[0]), job[1]; meta, pools = ev.load(f); lo, hi = int(meta["lo"]), int(meta["hi"])
    cases = []; ctl = {k: [C.Counter() for _ in range(reps)] for k in ("label", "order")}
    for p, es in pools.items():
        if len(es) < 3: continue
        for t, i, v, j in patterns(es, lo, hi):
            a, x, c = es[i], es[v], es[j]
            cases.append({"t": t, "epoch": int(meta["epoch"]), "range": meta["range"], "pool": p, "A": a.trader, "B": c.trader, "payer_A": a.payer, "payer_B": c.payer,
                          "entry": a.sig, "victim": x.sig, "exit": c.sig, "profit": str(c.aout - a.ain), "asset": a.tin, "entry_raw": str(a.ain), "slot": a.slot})
        for k in range(reps):
            rng = random.Random(f"{meta['range']}:{p}:{k}"); lab = []
            for s in range(0, len(es), 20):
                b = es[s:s + 20]; lab += [replace(x, trader=y.trader, payer=y.payer) for x, y in zip(b, rng.sample(b, len(b)))]
            ctl["label"][k].update(t for t, *_ in patterns(lab, lo, hi))
            o = [replace(x, slot=y.slot, txi=y.txi) for x, y in zip(rng.sample(es, len(es)), es)]
            ctl["order"][k].update(t for t, *_ in patterns(o, lo, hi))
    return {"cases": cases, "ctl": ctl, "split": f.parent.name, "epoch": int(meta["epoch"])}
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--events", type=Path, required=True); ap.add_argument("--out", type=Path, required=True); ap.add_argument("--reps", type=int, default=5); ap.add_argument("--workers", type=int, default=3); ap.add_argument("--limit", type=int); a = ap.parse_args()
    if a.out.exists(): sys.exit("out exists")
    fs = sorted(a.events.glob("*/*.parquet"))[:a.limit]; obs = C.defaultdict(C.Counter); ct = {k: C.defaultdict(lambda: [C.Counter() for _ in range(a.reps)]) for k in ("label", "order")}; cases = []
    for n, (_, r) in enumerate(proc_map(__file__, "one", [(str(f), a.reps) for f in fs], a.workers), 1):
        g = [r["split"], "epoch<780" if r["epoch"] < 780 else "780-919" if r["epoch"] < 920 else ">=920"]
        for x in g:
            obs[x].update(c["t"] for c in r["cases"])
            for k in ct:
                for q, c in zip(ct[k][x], r["ctl"][k]): q.update(c)
        cases += [{**c, "split": r["split"]} for c in r["cases"]]
        if n % 50 == 0: print(n, flush=True)
    keys = sorted({t for x in obs.values() for t in x}); T = []
    for x in obs:
        for t in keys:
            u = t.split("|"); T.append({"group": x, "kind": u[0], "amount": u[1], "link": u[2], "span": u[3], "observed": obs[x][t], **{k + "_mean": statistics.mean(c[t] for c in ct[k][x]) for k in ct}})
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"files": len(fs), "reps": a.reps, "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "table": T}, indent=1))
    a.out.with_name(a.out.stem + "_cases.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cases if c["t"].startswith("victim") or c["t"].endswith("adjacent")))
    for r in T:
        if r["group"] in ("dev", "holdout"): print(r["group"], r["kind"], r["amount"], r["link"], r["span"], r["observed"], round(r["label_mean"], 1), round(r["order_mean"], 1))
if __name__ == "__main__": main()
