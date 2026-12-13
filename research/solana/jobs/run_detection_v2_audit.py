"""Pool-level sandwich detection (extractor v2) with placebo controls over J1 ranges.

Writes new files only. Three controls tell a detection rule apart from coincidence:
  order    swaps of a pool get a random order (wallets, sides and amounts stay attached)
  wallet   order and prices stay, wallets are permuted among the swaps of a pool (H1/H2 only)
  ratio    H3 pairs are histogrammed by back-run/front-run ratio; linked wallets that unwind the
           same position must pile up near 1.0 relative to neighbouring ratios
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import sys
import time
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "jobs"))
sys.path.insert(0, str(ROOT / "detection"))
from m3_02_by_pool import BY_POOL_VERSION, group_by_pool  # noqa: E402
from m3_02_cross_slot import HEURISTIC_VERSION, M302Config, detect_for_window  # noqa: E402
from proc_map import proc_map  # noqa: E402
from swap_extractor_v2 import EXTRACTOR_VERSION, extract_swaps_from_range_dir  # noqa: E402

WINDOWS = (0, 1, 2, 4, 8)
MARGIN = 8
BIN = 0.02


def detect(pools: dict, lo: int, hi: int, cfg: M302Config, windows=WINDOWS) -> dict[int, list]:
    out: dict[int, list] = {}
    for w in windows:
        out[w] = [c for ev in pools.values() if len(ev) >= 3 for c in detect_for_window(ev, w, cfg)
                  if lo <= c.victim_slot <= hi]
    return out


def victims(cases: dict[int, list]) -> dict[str, int]:
    seen = defaultdict(set)
    for w, cs in cases.items():
        for c in cs:
            p = c.pattern[:2]
            seen[f"W{w}:{p}"].add((c.pool, c.victim_sig))
            if p != "H3":
                seen[f"W{w}:H1H2"].add((c.pool, c.victim_sig))
    return {k: len(v) for k, v in seen.items()}


def one(job: tuple[str, int, int]) -> dict:
    import pyarrow.parquet as pq
    path, reps, seed = job
    rd = Path(path)
    t0 = time.monotonic()
    st = pq.read_table(rd / "slots.parquet", columns=["epoch", "slot"])
    slots = st["slot"].to_pylist()
    lo, hi = min(slots) + MARGIN, max(slots) - MARGIN
    ev, stats = extract_swaps_from_range_dir(rd)
    pools, missing = group_by_pool(ev)
    cfg = M302Config()
    cases = detect(pools, lo, hi, cfg)
    res = {"range": rd.name, "epoch": int(st["epoch"][0].as_py()), "lo": lo, "hi": hi, "stats": stats,
           "events_interior": sum(lo <= e.slot <= hi for e in ev), "events_without_pool": missing,
           "victims": victims(cases), "cases": [c.to_dict() for c in cases[8]]}
    order, wallet = Counter(), Counter()
    for r in range(reps):
        rng = random.Random(f"{seed}:{rd.name}:{r}")
        so, sw = {}, {}
        for p in sorted(pools):
            es = pools[p]
            if len(es) < 3:
                continue
            o = rng.sample(es, len(es))
            so[p] = [replace(x, slot=y.slot, tx_index=y.tx_index) for x, y in zip(o, es)]
            o = rng.sample(es, len(es))
            sw[p] = [replace(y, trader=x.trader, fee_payer=x.fee_payer) for x, y in zip(o, es)]
        order.update(victims(detect(so, lo, hi, cfg)))
        wallet.update(victims(detect(sw, lo, hi, cfg)))
    res["order_placebo_sum"], res["wallet_placebo_sum"] = dict(order), dict(wallet)
    # Same rule with a wide ratio band; every (A, V, B) case falls in one ratio bin.
    wide = M302Config(h3_strict_ratio_min=0.5, h3_strict_ratio_max=1.5)
    hist, fine = Counter(), Counter()
    for c in detect(pools, lo, hi, wide, (8,))[8]:
        if c.pattern[:2] != "H3":
            continue
        x = c.backrun_to_frontrun_ratio
        hist[f"{int((x - 0.5) / BIN + 1e-9) * BIN + 0.5:.2f}"] += 1
        if 0.99 <= x <= 1.01:
            fine["exact" if x == 1.0 else f"{int((x - 0.99) / 0.001 + 1e-9) * 0.001 + 0.99:.3f}"] += 1
    res["h3_ratio_hist"], res["h3_ratio_fine"] = dict(hist), dict(fine)
    res["seconds"] = round(time.monotonic() - t0, 1)
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--j1-root", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--seed", type=int, default=20261212)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    rds = sorted(p.parent for p in a.j1_root.rglob("transactions.parquet")
                 if ".staging" not in str(p) and (p.parent / "swaps.parquet").is_file())
    rds = rds[: a.limit] if a.limit else rds
    a.out_dir.mkdir(parents=True, exist_ok=False)  # never overwrite an earlier result
    t0 = time.monotonic()
    keys = ("victims", "order_placebo_sum", "wallet_placebo_sum", "h3_ratio_hist", "h3_ratio_fine", "stats")
    tot = {k: Counter() for k in keys}
    by_epoch: dict[int, Counter] = defaultdict(Counter)
    events = missing = n_cases = 0
    with (a.out_dir / "cases_w8.jsonl").open("w", encoding="utf-8", newline="\n") as fc, \
         (a.out_dir / "ranges.jsonl").open("w", encoding="utf-8", newline="\n") as fr:
        for i, (_, r) in enumerate(proc_map(__file__, "one", [(str(p), a.reps, a.seed) for p in rds], a.workers), 1):
            for c in r.pop("cases"):
                fc.write(json.dumps({"range": r["range"], **c}, sort_keys=True) + "\n")
                n_cases += 1
            fr.write(json.dumps(r, sort_keys=True) + "\n")
            for k in keys:
                tot[k].update(r[k])
            by_epoch[r["epoch"]].update(r["victims"])
            by_epoch[r["epoch"]]["events"] += r["events_interior"]
            events += r["events_interior"]
            missing += r["events_without_pool"]
            if i % 25 == 0 or i == len(rds):
                print(f"{i}/{len(rds)} ranges | events={events} cases={n_cases} | {time.monotonic() - t0:.0f}s", flush=True)
    table = []
    for w in WINDOWS:
        for p in ("H1", "H2", "H1H2", "H3"):
            k = f"W{w}:{p}"
            o, wl = tot["order_placebo_sum"][k] / a.reps, tot["wallet_placebo_sum"][k] / a.reps
            table.append({"window": w, "pattern": p, "victims": tot["victims"][k],
                          "order_placebo_mean": round(o, 1), "wallet_placebo_mean": round(wl, 1) if p != "H3" else None})
    out = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "versions": {"extractor": EXTRACTOR_VERSION, "grouping": BY_POOL_VERSION, "rules": HEURISTIC_VERSION},
        "sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in
                   ("detection/swap_extractor_v2.py", "detection/m3_02_by_pool.py", "detection/m3_02_cross_slot.py", "jobs/run_detection_v2_audit.py")},
        "j1_root": str(a.j1_root), "ranges": len(rds), "reps": a.reps, "seed": a.seed, "events_interior": events,
        "events_without_pool": missing, "cases_w8": n_cases, "table": table,
        "h3_ratio_hist": dict(sorted(tot["h3_ratio_hist"].items())), "h3_ratio_fine": dict(sorted(tot["h3_ratio_fine"].items())),
        "extraction_stats": dict(tot["stats"]), "by_epoch": {str(k): dict(v) for k, v in sorted(by_epoch.items())},
        "note": "Candidates, not adjudicated sandwiches. The placebo mean estimates how many victims the rule flags by chance.",
        "elapsed_seconds": round(time.monotonic() - t0, 1),
    }
    (a.out_dir / "summary.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for r in table:
        print(r)
    print("H3 ratio", out["h3_ratio_hist"]); print("fine", out["h3_ratio_fine"])


if __name__ == "__main__":
    main()
