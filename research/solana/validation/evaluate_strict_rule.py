"""Evaluate the frozen strict rule (m3_09) with two chance controls on one split of the cached Tier B swaps.

label  wallets are permuted among neighbouring swaps (blocks of 20 in a pool); amounts and prices stay in place
order  swaps of a pool get a random order
Pass criterion, fixed before the holdout was opened: in the holdout, class same_slot_adjacent must exceed five
times the mean of each control.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
sys.path.insert(0, str(ROOT / "jobs"))
import m3_09_strict_round_trip as m  # noqa: E402
from proc_map import proc_map  # noqa: E402

TIERS = ("same_slot_adjacent", "same_slot_distant", "span_1", "span_2_4", "span_5_8")


def load(f: Path):
    import pyarrow.parquet as pq
    t = pq.read_table(f)
    meta = {k.decode(): v.decode() for k, v in t.schema.metadata.items() if k in (b"lo", b"hi", b"range", b"epoch")}
    cols = ("slot", "tx_index", "signature", "fee_payer", "trader", "pool", "token_in", "amount_in", "token_out",
            "amount_out", "fee_lamports", "n_legs", "product")
    pools = defaultdict(list)
    for r in zip(*(t[c].to_pylist() for c in cols)):
        if r[5]:
            pools[r[5]].append(m.Ev(*r[:7], int(r[7]), r[8], int(r[9]), *r[10:]))
    return meta, pools


def found(es, lo, hi):
    for r in m.round_trips(es, 8):
        if lo <= es[r.entry[0]].slot and es[r.exit[-1]].slot <= hi and (t := m.tier(es, r)):
            yield t, r


def one(job) -> dict:
    f, reps = Path(job[0]), job[1]
    meta, pools = load(f)
    lo, hi = int(meta["lo"]), int(meta["hi"])
    cases, ctrl = [], {"label": [Counter() for _ in range(reps)], "order": [Counter() for _ in range(reps)]}
    for p, es in pools.items():
        if len(es) < 3:
            continue
        for t, r in found(es, lo, hi):
            a, v = es[r.entry[0]], es[r.victims[0]]
            cases.append({"tier": t, "epoch": int(meta["epoch"]), "range": meta["range"], "pool": p, "venue": a.venue,
                          "attacker": r.wallet, "slot": a.slot, "span": r.span, "entry_sigs": [es[i].sig for i in r.entry],
                          "victim_sigs": [es[i].sig for i in r.victims], "victims": [es[i].trader for i in r.victims],
                          "exit_sigs": [es[i].sig for i in r.exit], "asset": a.tin, "target": a.tout,
                          "net_profit_raw": str(m.net_profit(es, r)), "entry_raw": str(sum(es[i].ain for i in r.entry)),
                          "ratio": r.ratio, "victim_gap": m.victim_gap(es, r),
                          "interior": len(r.victims) + len(r.opposite), "victim_price_worse": v.ain * a.aout > a.ain * v.aout})
        for k in range(reps):
            rng = random.Random(f"{meta['range']}:{p}:{k}")
            lab = []
            for s in range(0, len(es), 20):
                b = es[s:s + 20]
                lab += [replace(x, trader=y.trader, payer=y.payer) for x, y in zip(b, rng.sample(b, len(b)))]
            ctrl["label"][k].update(t for t, _ in found(lab, lo, hi))
            o = [replace(x, slot=y.slot, txi=y.txi) for x, y in zip(rng.sample(es, len(es)), es)]
            ctrl["order"][k].update(t for t, _ in found(o, lo, hi))
    return {"cases": cases, "ctrl": ctrl, "events": sum(map(len, pools.values()))}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--events", type=Path, required=True)
    ap.add_argument("--split", choices=["dev", "holdout"], required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    fs = sorted((a.events / a.split).glob("*.parquet"))
    a.out_dir.mkdir(parents=True, exist_ok=False)  # one run per split; never overwritten
    real, ctrl = Counter(), {k: [Counter() for _ in range(a.reps)] for k in ("label", "order")}
    cases, ev = [], 0
    for _, r in proc_map(__file__, "one", [(str(f), a.reps) for f in fs], a.workers):
        cases += r["cases"]
        ev += r["events"]
        for k in ctrl:
            for i, c in enumerate(r["ctrl"][k]):
                ctrl[k][i].update(c)
    real.update(c["tier"] for c in cases)
    tab = []
    for t in TIERS:
        row = {"tier": t, "observed": real[t]}
        for k in ctrl:
            xs = [c[t] for c in ctrl[k]]
            row[k + "_mean"], row[k + "_max"] = statistics.mean(xs), max(xs)
        g = [c for c in cases if c["tier"] == t]
        row |= {"attackers": len({c["attacker"] for c in g}), "pools": len({c["pool"] for c in g}),
                "epochs": len({c["epoch"] for c in g}), "exactly_one_swap_inside": sum(c["interior"] == 1 for c in g),
                "victim_next_tx": sum(c["victim_gap"] == 1 for c in g), "victim_price_worse": sum(c["victim_price_worse"] for c in g)}
        tab.append(row)
    ad = tab[0]
    out = {"rule": m.RULE_VERSION, "split": a.split, "ranges": len(fs), "events": ev, "reps": a.reps,
           "sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in
                      ("detection/m3_09_strict_round_trip.py", "validation/evaluate_strict_rule.py")},
           "pass": ad["observed"] > 5 * max(ad["label_mean"], ad["order_mean"]), "table": tab}
    with (a.out_dir / "cases.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(c, sort_keys=True) + "\n" for c in cases)
    (a.out_dir / "summary.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
