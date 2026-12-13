"""Compare sandwich candidates from the old and new pipelines on local ranges with raw blocks.

Old: extractor v1 + pair-grouped M3-02. New: extractor v2 + pool-grouped M3-02. Same thresholds.
Each case is checked against raw instructions: do all three transactions swap in one common pool,
with the front-run and victim in one direction and the back-run in the other?
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "detection"), str(ROOT / "validation")]
import swap_extractor as v1  # noqa: E402
import swap_extractor_v2 as v2  # noqa: E402
from m3_02_by_pool import detect_cross_slot_and_evasive_by_pool  # noqa: E402
from m3_02_cross_slot import M302Config, detect_cross_slot_and_evasive  # noqa: E402
from raw_swap_truth import load_truth  # noqa: E402
from validate_swap_extractor_v2 import ranges  # noqa: E402

W = 8


def side(rec: dict, mint_in: str) -> int:
    d = {rec["mint_a"]: rec["d_a"], rec["mint_b"]: rec["d_b"]}.get(mint_in, 0)
    return (d > 0) - (d < 0)


def verdict(c, truth: dict) -> str:
    """same_pool | direction_mismatch | no_common_pool | unknown (a leg has no listed-venue record)."""
    sigs = [c.frontrun_sigs[0], c.victim_sig, c.backrun_sigs[0]]
    recs = [truth.get(s, {}).get("pools") or {} for s in sigs]
    common = set(recs[0]) & set(recs[1]) & set(recs[2])
    if any((side(recs[0][p], c.base_mint), side(recs[1][p], c.base_mint), side(recs[2][p], c.base_mint)) == (1, 1, -1)
           for p in common):
        return "same_pool"
    if common:
        return "direction_mismatch"
    if all(recs) and not any(truth[s]["unresolved"] or truth[s]["curve"] for s in sigs):
        # every leg traded at listed venues, so a shared unlisted pool is still possible: check callers
        return "no_common_listed_pool"
    return "unknown"


def one(args) -> dict:
    ep, rd, raw = args
    import pyarrow.parquet as pq
    sl = pq.read_table(rd / "swaps.parquet", columns=["slot"])["slot"].to_pylist()
    lo, hi = min(sl), max(sl)
    lo, hi = lo - lo % 64, hi + (63 - hi % 64)
    lo, hi = lo + W, hi - W
    cfg = M302Config(windows=(W,))
    res: dict = {"epoch": ep, "range": rd.relative_to(ROOT).as_posix()}
    t = time.time()
    e1, _ = v1.extract_swaps_from_range_dir(rd)
    c1 = detect_cross_slot_and_evasive(e1, cfg)[0][W]
    t1 = time.time()
    e2, _ = v2.extract_swaps_from_range_dir(rd)
    t2 = time.time()
    c2 = detect_cross_slot_and_evasive_by_pool(e2, cfg)[0][W]
    res["seconds"] = {"v1_all": round(t1 - t, 1), "v2_extract": round(t2 - t1, 1), "v2_detect": round(time.time() - t2, 1)}
    truth = load_truth(raw)
    sets = {}
    for name, ev, cs in (("v1", e1, c1), ("v2", e2, c2)):
        cs = [c for c in cs if lo <= c.victim_slot <= hi]
        r: Counter = Counter(events=sum(lo <= e.slot <= hi for e in ev), cases=len(cs))
        best: dict = {}
        for c in cs:
            p = c.pattern[:2]
            vd = verdict(c, truth)
            r[f"{p}:cases"] += 1
            r[f"{p}:{vd}"] += 1
            k = (c.victim_sig, c.base_mint, c.target_mint)
            best[k] = min(best.get(k, "H9"), p)  # H1 before H2 before H3
        for p in best.values():
            r["victims"] += 1
            r[f"victims_{p}"] += 1
        r["swap_transactions"] = len({e.signature for e in ev if lo <= e.slot <= hi})
        res[name] = dict(r)
        sets[name] = (best, {(c.victim_sig, c.base_mint, c.target_mint): verdict(c, truth) for c in cs})
    b1, b2 = sets["v1"][0], sets["v2"][0]
    gone = Counter(sets["v1"][1][k] for k in set(b1) - set(b2))
    res["victims_v1_kept_in_v2"], res["victims_v1_dropped"] = len(set(b1) & set(b2)), dict(gone)
    res["new_victims"] = len(set(b2) - set(b1))
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    rows, tot = [], {"v1": Counter(), "v2": Counter(), "dropped": Counter(), "x": Counter()}
    for r in ranges():
        with ProcessPoolExecutor(1) as ex:
            x = ex.submit(one, r).result()
        rows.append(x)
        tot["v1"].update(x["v1"]); tot["v2"].update(x["v2"]); tot["dropped"].update(x["victims_v1_dropped"])
        tot["x"].update(kept=x["victims_v1_kept_in_v2"], new=x["new_victims"])
        print(x["epoch"], x["seconds"], {k: (x[k]["cases"], x[k].get("victims", 0)) for k in ("v1", "v2")}, flush=True)
    res = {"window": W, "pooled": {k: dict(sorted(v.items())) for k, v in tot.items()}, "ranges": rows}
    print(json.dumps(res["pooled"], indent=1))
    if a.out:
        a.out.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
