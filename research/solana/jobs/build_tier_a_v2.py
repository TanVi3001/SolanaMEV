"""Tier A with extractor v2: one range per process, columnar swap events plus W=8 candidates.

Output per range: <out>/<epoch>_<range>/{events.parquet,cases_w8.jsonl,stats.json}. Pool ids that the
extractor invents ("auth:...") are only unique inside a range, so they get a range prefix here.
Finished ranges are skipped, so an interrupted job can be resubmitted with the same --out-dir.
"""
from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "jobs"))
sys.path.insert(0, str(ROOT / "detection"))
from m3_02_by_pool import BY_POOL_VERSION, detect_cross_slot_and_evasive_by_pool  # noqa: E402
from m3_02_cross_slot import HEURISTIC_VERSION, M302Config  # noqa: E402
from proc_map import proc_map  # noqa: E402
from swap_extractor_v2 import EXTRACTOR_VERSION, extract_swaps_from_range_dir  # noqa: E402

MARGIN = 8


def one(job: tuple[str, str]) -> dict:
    import pyarrow as pa
    import pyarrow.parquet as pq
    rd, out = Path(job[0]), Path(job[1])
    t0 = time.monotonic()
    st = pq.read_table(rd / "slots.parquet", columns=["epoch", "slot"])
    ep, slots = int(st["epoch"][0].as_py()), st["slot"].to_pylist()
    lo, hi = min(slots) + MARGIN, max(slots) - MARGIN
    d = out / f"{ep}_{rd.name.replace('range=', '')}"
    if (d / "stats.json").is_file():
        return json.loads((d / "stats.json").read_text())
    d.mkdir(parents=True, exist_ok=True)
    ev, stats = extract_swaps_from_range_dir(rd)
    t1 = time.monotonic()
    ev.sort(key=lambda e: e.order_key)
    cases = [c for c in detect_cross_slot_and_evasive_by_pool(ev, M302Config(windows=(MARGIN,)))[0][MARGIN]
             if lo <= c.victim_slot <= hi]
    t2 = time.monotonic()
    name = lambda p: f"{d.name}/{p}" if p and p.startswith("auth:") else p  # noqa: E731
    dic = lambda xs: pa.array(xs, pa.string()).dictionary_encode()  # noqa: E731
    pq.write_table(pa.table({
        "slot": pa.array([e.slot for e in ev], pa.int64()), "tx_index": pa.array([e.tx_index for e in ev], pa.int32()),
        "signature": pa.array([e.signature for e in ev]), "trader": dic([e.trader or e.fee_payer for e in ev]),
        "fee_payer": dic([e.fee_payer for e in ev]), "pool": dic([name(e.pool) for e in ev]),
        "program_id": dic([getattr(e, "program_id", None) or getattr(e, "protocol", None) for e in ev]),
        "fee_lamports": pa.array([int(e.fee_lamports) for e in ev], pa.int64()),
        "token_in": dic([e.token_in for e in ev]), "token_out": dic([e.token_out for e in ev]),
    }), d / "events.parquet", compression="zstd")
    pats, victims = Counter(c.pattern[:2] for c in cases), Counter()
    for p in pats:
        victims[p] = len({(c.pool, c.victim_sig) for c in cases if c.pattern[:2] == p})
    with (d / "cases_w8.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for c in cases:
            f.write(json.dumps({**c.to_dict(), "pool": name(c.pool)}, sort_keys=True) + "\n")
    r = {"range": d.name, "source": str(rd), "epoch": ep, "lo": lo, "hi": hi, "slots": len(slots), "events": len(ev),
         "events_interior": sum(lo <= e.slot <= hi for e in ev), "cases": dict(pats), "victims": dict(victims),
         "extraction_stats": stats, "seconds": {"extract": round(t1 - t0, 1), "detect": round(t2 - t1, 1)},
         "max_rss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2),
         "versions": {"extractor": EXTRACTOR_VERSION, "grouping": BY_POOL_VERSION, "rules": HEURISTIC_VERSION}}
    (d / "stats.json").write_text(json.dumps(r, indent=1) + "\n")  # written last: marks the range as finished
    return r


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--j1-root", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    rds = sorted(p.parent for p in a.j1_root.rglob("transactions.parquet")
                 if all((p.parent / n).is_file() for n in ("slots.parquet", "swaps.parquet", "manifest.json")))
    rds = rds[: a.limit] if a.limit else rds
    a.out_dir.mkdir(parents=True, exist_ok=True)
    print(len(rds), "ranges", flush=True)
    bad, rows = 0, []
    for job, r in proc_map(__file__, "one", [(str(p), str(a.out_dir)) for p in rds], a.workers, keep_errors=True):
        if isinstance(r, Exception):
            bad += 1; print("FAILED", job[0], r, flush=True)
        else:
            rows.append(r)
            print(r["range"], r["events"], r["victims"], r["seconds"], f"{r['max_rss_gb']}GB", flush=True)
    print(f"DONE ranges={len(rows)} failed={bad} events={sum(r['events'] for r in rows)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
