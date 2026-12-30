#!/usr/bin/env python3
"""Draw the sample of TIP_SAMPLE_PLAN.md. Args: <list of Tier A range dirs> <out.jsonl>. Runs where the J1 tables are."""
import bisect, hashlib, heapq, json, sys
import pyarrow.parquet as pq
E = 432000; B = set()
for p, q in [(1019, 1020), (1023, 1024), (1036, 1037), (1052, 1053), (1063, 1064)]:
    B |= {q * E - 5000, q * E, q * E + 5000}
    for e in (p, q): B |= {e * E + s + d for s in (200000, 210000, 215000) for d in (0, 5000)}
G = sorted(B); H = {b: [] for b in B}; n = {b: 0 for b in B}
for d in open(sys.argv[1]).read().split():
    for b in pq.ParquetFile(d + "/transactions.parquet").iter_batches(50000, columns=["slot", "signature", "transaction_status", "fee_lamports"]):
        for s, g, st, f in zip(*(c.to_pylist() for c in b.columns)):
            i = bisect.bisect_right(G, s) - 1
            if st != "success" or i < 0 or s - G[i] >= 5000: continue
            a = G[i]
            n[a] += 1; k = -int(hashlib.sha256(("tip-20261215:" + g).encode()).hexdigest()[:15], 16)
            if len(H[a]) < 400: heapq.heappush(H[a], (k, g, s, f))
            elif k > H[a][0][0]: heapq.heapreplace(H[a], (k, g, s, f))
with open(sys.argv[2], "w") as o:
    for a in sorted(H):
        for r, (k, g, s, f) in enumerate(sorted(H[a], reverse=True)): o.write(json.dumps({"block": a, "rank": r, "sig": g, "slot": s, "fee": f, "block_tx": n[a]}) + "\n")
print({a: (n[a], len(H[a])) for a in sorted(H)})
