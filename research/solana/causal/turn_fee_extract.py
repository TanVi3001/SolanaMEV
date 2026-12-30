#!/usr/bin/env python3
"""Fees per leader turn (slot // 4) of one J1 range, interior slots [start+8, end-9] as in the RQ2 plan. Args: range_dirs.lst out.csv [part parts]
Columns: epoch, range, turn, ok, sum_log10_fee, fee_sum, failed, cu. DEX, launchpad transactions only; Jito tips are not in the tables."""
import collections as C, csv, math, sys
import pyarrow.parquet as pq
L = open(sys.argv[1]).read().split(); L = L[int(sys.argv[3])::int(sys.argv[4])] if len(sys.argv) > 4 else L
with open(sys.argv[2], "w", newline="") as f:
    w = csv.writer(f); w.writerow(["epoch", "range", "turn", "ok", "sum_log10_fee", "fee_sum", "failed", "cu"])
    for d in L:
        s = pq.read_table(d + "/slots.parquet", columns=["epoch", "slot"]).to_pydict(); ep = s["epoch"][0]; lo, hi = min(s["slot"]) + 8, max(s["slot"]) - 8; T = C.defaultdict(lambda: [0, 0.0, 0, 0, 0])
        t = pq.read_table(d + "/transactions.parquet", columns=["slot", "transaction_status", "fee_lamports", "compute_units_consumed"])
        for a, b, c, u in zip(*(x.to_pylist() for x in t.columns)):
            if not lo <= a <= hi: continue
            r = T[a // 4]
            if b == "success": r[0] += 1; r[1] += math.log10(max(c, 1)); r[2] += c; r[4] += u or 0
            else: r[3] += 1
        for k, r in sorted(T.items()): w.writerow([ep, d.rstrip("/").split("/")[-1], k, r[0], round(r[1], 4), r[2], r[3], r[4]])
        f.flush()
