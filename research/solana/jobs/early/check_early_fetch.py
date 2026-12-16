#!/usr/bin/env python3
"""Completeness and integrity of the early extension, one row per planned cluster. Exit 1 if any cluster fails.

A cluster passes if its output exists with status done, all 64 slots were processed with no fetch error and no duplicate
signature, the number of blocks equals the number the archive lists for that cluster, every Parquet file matches its
recorded SHA-256 and row count, and the leader file covers the cluster. Failed clusters are listed, never replaced.
"""
import argparse, collections, hashlib, json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pyarrow.parquet as pq
def check(a):
    r, d, blocks = a; bad = []; tx = sw = 0
    try:
        if d is None: return r, ["missing"], 0, 0
        m = json.loads((d / "j1_range_manifest.json").read_text()); q = json.loads((d / "qc.json").read_text())
        if m["status"] != "done" or q["status"] != "complete": bad.append("status")
        if (m["epoch"], m["start_slot"], m["end_slot_exclusive"]) != (r["epoch"], r["start_slot"], r["end_slot_exclusive"]): bad.append("slots")
        if q["slot_count_requested"] != 64 or q["slot_count_processed"] != 64: bad.append("slot_count")
        if q["fetch_error_count"]: bad.append("fetch_errors")
        if q["duplicate_signature_count"]: bad.append("duplicate_signatures")
        if q["present_block_count"] != blocks: bad.append(f"blocks {q['present_block_count']} vs archive {blocks}")
        if m["source_config_sha256"] != r["source_config_sha256"]: bad.append("source_config")
        for name, p in m["parquet"].items():
            if hashlib.sha256((d / name).read_bytes()).hexdigest() != p["sha256"]: bad.append("hash " + name)
            elif pq.read_metadata(d / name).num_rows != p["rows"]: bad.append("rows " + name)
        tx = m["parquet"]["transactions.parquet"]["rows"]; sw = m["parquet"]["swaps.parquet"]["rows"]
        if not tx or not sw: bad.append("empty")
        L = {x["slot"] for x in map(json.loads, open(d / "leaders.jsonl")) if x["leader"]}
        if len(L) < blocks: bad.append(f"leaders {len(L)}/{blocks}")
    except Exception as x: bad.append(f"{type(x).__name__}: {x}"[:160])
    return r, bad, tx, sw
def main():
    ap = argparse.ArgumentParser(); [ap.add_argument(x, type=Path, required=True) for x in ("--plan", "--archive-check", "--j1-root", "--out")]
    ap.add_argument("--workers", type=int, default=8); ap.add_argument("--only-fetched", action="store_true", help="smoke test: ignore clusters not fetched yet"); a = ap.parse_args()
    plan = json.loads(a.plan.read_text()); blocks = {k: v for e in json.loads(a.archive_check.read_text())["epochs"] for k, v in e["clusters"].items()}
    found = {p.parent.name.replace("range=", ""): p.parent for p in a.j1_root.rglob("j1_range_manifest.json") if ".staging" not in str(p)}
    rs = [r for u in plan["units"] for r in u["ranges"]]
    if a.only_fetched: rs = [r for r in rs if r["range_id"] in found]
    with ThreadPoolExecutor(a.workers) as ex: R = list(ex.map(check, [(r, found.get(r["range_id"]), blocks[r["window_ids"][0]]) for r in rs]))
    ep = collections.defaultdict(lambda: [0, 0, 0, 0])
    for r, bad, tx, sw in R:
        x = ep[r["epoch"]]; x[0] += 1; x[1] += not bad; x[2] += tx; x[3] += sw
    F = [{"window": r["window_ids"][0], "range_id": r["range_id"], "problems": b} for r, b, _, _ in R if b]
    a.out.write_text(json.dumps({"plan_sha256": plan["plan_sha256"], "clusters": len(R), "passed": len(R) - len(F), "failed": F, "transactions": sum(x[2] for x in R),
        "swap_rows": sum(x[3] for x in R), "epochs": {e: dict(zip(("clusters", "passed", "transactions", "swap_rows"), v)) for e, v in sorted(ep.items())}}, indent=1) + "\n")
    print(f"clusters {len(R)} passed {len(R) - len(F)} failed {len(F)}"); [print(x) for x in F[:20]]; sys.exit(bool(F) or not R)
if __name__ == "__main__": main()
