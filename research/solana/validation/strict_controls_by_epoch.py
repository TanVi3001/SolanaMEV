#!/usr/bin/env python3
"""Chance controls of the frozen strict rule, by epoch band, on one or more cached event sets.

Why: the rule passed its controls on the 12/2026 Tier B sample, where most cases are in early epochs, and failed on
Tier A (epochs 1019-1064). M5 labels may only come from epoch bands where the rule beats its controls. This script
reuses evaluate_strict_rule.one() unchanged (same rule, same two controls, same seeds) and only regroups the counts
by epoch band instead of by split. Bands and the criterion are fixed in validation/M5_LABEL_BANDS.md before the
confirmatory events are read.

Usage:
  strict_controls_by_epoch.py run   --events DIR [DIR ...] --out-dir OUT [--reps 5] [--workers 16]
                                    [--shard I --nshards N]
  strict_controls_by_epoch.py merge --parts OUT/part_*.json --out OUT/bands.json
'run' without --shard does both steps. Output bands.json: per band, observed main-class cases, control means and
maxima, pass flag; plus cases.jsonl with the epoch band of every case (same records as evaluate_strict_rule).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "validation"))
sys.path.insert(0, str(ROOT / "jobs"))
import evaluate_strict_rule as ev  # noqa: E402
from proc_map import proc_map  # noqa: E402

MAIN = "same_slot_adjacent"
# Fixed bands (see validation/M5_LABEL_BANDS.md). Early bands cover the exploratory sample; the confirmatory frame is
# 940-1084 and is split at 964 (first BAM epoch, also the RQ2 strata boundary) and then into ~40-epoch bands.
BANDS = [(0, 779), (780, 919), (920, 939), (940, 963), (964, 999), (1000, 1039), (1040, 1084), (1085, 10**6)]
FACTOR = 5.0          # same criterion as the frozen rule: observed > 5 x max(control means)
MIN_OBSERVED = 10     # a band with fewer main-class cases cannot pass


def band_of(epoch: int) -> str:
    for lo, hi in BANDS:
        if lo <= epoch <= hi:
            return f"{lo}-{hi}"
    raise ValueError(epoch)


def one_tagged(job) -> dict:
    """Worker: frozen evaluate_strict_rule.one() plus the range's epoch."""
    import pyarrow.parquet as pq
    f, reps = job
    md = {k.decode(): v.decode() for k, v in pq.read_schema(f).metadata.items()}
    r = ev.one((f, reps))
    r["epoch"] = int(md["epoch"])
    r["range"] = md["range"]
    r["file"] = str(f)
    return r


def files_of(dirs: list[Path]) -> list[Path]:
    fs = []
    for d in dirs:
        for s in ("dev", "holdout"):
            fs += sorted((d / s).glob("*.parquet"))
    return fs


def run(a) -> None:
    fs = files_of(a.events)
    if a.nshards > 1:
        fs = fs[a.shard::a.nshards]
    a.out_dir.mkdir(parents=True, exist_ok=True)
    part = a.out_dir / (f"part_{a.shard:03d}.json" if a.nshards > 1 else "part_all.json")
    if part.exists():
        raise SystemExit(f"{part} exists; remove it to recompute")
    per_band: dict[str, dict] = {}
    cases = []
    for _, r in proc_map(__file__, "one_tagged", [(str(f), a.reps) for f in fs], a.workers):
        b = band_of(r["epoch"])
        pb = per_band.setdefault(b, {"ranges": 0, "events": 0, "observed": Counter(),
                                     "ctrl": {k: [Counter() for _ in range(a.reps)] for k in ("label", "order")}})
        pb["ranges"] += 1
        pb["events"] += r["events"]
        pb["observed"].update(c["tier"] for c in r["cases"])
        for k in ("label", "order"):
            for i, c in enumerate(r["ctrl"][k]):
                pb["ctrl"][k][i].update(c)
        for c in r["cases"]:
            c["epoch_band"] = b
        cases += r["cases"]
    part.write_text(json.dumps({"reps": a.reps, "events_dirs": [str(d) for d in a.events], "files": len(fs),
                                "bands": per_band, "cases": cases}), encoding="utf-8")
    print("wrote", part, "files", len(fs))


def merge(parts: list[Path], out: Path) -> dict:
    reps, bands, cases, dirs, nfiles = None, {}, [], set(), 0
    for p in parts:
        d = json.loads(p.read_text(encoding="utf-8"))
        if reps is not None and d["reps"] != reps:
            raise SystemExit("parts were run with different --reps")
        reps = d["reps"]
        dirs |= set(d["events_dirs"])
        nfiles += d["files"]
        cases += d["cases"]
        for b, pb in d["bands"].items():
            t = bands.setdefault(b, {"ranges": 0, "events": 0, "observed": Counter(),
                                     "ctrl": {k: [Counter() for _ in range(reps)] for k in ("label", "order")}})
            t["ranges"] += pb["ranges"]
            t["events"] += pb["events"]
            t["observed"].update(pb["observed"])
            for k in ("label", "order"):
                for i, c in enumerate(pb["ctrl"][k]):
                    t["ctrl"][k][i].update(c)
    table = []
    for lo, hi in BANDS:
        b = f"{lo}-{hi}"
        if b not in bands:
            continue
        t = bands[b]
        row = {"band": b, "ranges": t["ranges"], "events": t["events"]}
        for tier in ev.TIERS:
            xs = {k: [c.get(tier, 0) for c in t["ctrl"][k]] for k in ("label", "order")}
            row[tier] = {"observed": t["observed"].get(tier, 0),
                         **{f"{k}_mean": statistics.mean(v) for k, v in xs.items()},
                         **{f"{k}_max": max(v) for k, v in xs.items()}}
        m = row[MAIN]
        bar = FACTOR * max(m["label_mean"], m["order_mean"])
        row["pass"] = m["observed"] >= MIN_OBSERVED and m["observed"] > bar
        row["ratio_to_control"] = (m["observed"] / max(m["label_mean"], m["order_mean"])
                                   if max(m["label_mean"], m["order_mean"]) > 0 else None)
        table.append(row)
    res = {"criterion": f"main class observed >= {MIN_OBSERVED} and > {FACTOR} x max(label mean, order mean)",
           "reps": reps, "events_dirs": sorted(dirs), "files": nfiles,
           "sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in
                      ("detection/m3_09_strict_round_trip.py", "validation/evaluate_strict_rule.py",
                       "validation/strict_controls_by_epoch.py")},
           "pass_bands": [r["band"] for r in table if r["pass"]], "table": table}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    with (out.parent / "cases_banded.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(c, sort_keys=True) + "\n" for c in cases)
    for r in table:
        m = r[MAIN]
        print(f"{r['band']:>11} ranges {r['ranges']:5d} obs {m['observed']:4d} label {m['label_mean']:7.2f} "
              f"order {m['order_mean']:7.2f} pass {r['pass']}")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--events", type=Path, nargs="+", required=True)
    r.add_argument("--out-dir", type=Path, required=True)
    r.add_argument("--reps", type=int, default=5)
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--shard", type=int, default=0)
    r.add_argument("--nshards", type=int, default=1)
    g = sub.add_parser("merge")
    g.add_argument("--parts", type=Path, nargs="+", required=True)
    g.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "run":
        run(a)
        if a.nshards == 1:
            merge([a.out_dir / "part_all.json"], a.out_dir / "bands.json")
    else:
        merge(a.parts, a.out)


if __name__ == "__main__":
    main()
