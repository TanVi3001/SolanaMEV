#!/usr/bin/env python3
"""Failed transactions that touched the attacked pool in the slot of a rebuilt case. Runs where the J1 tables are.
The tables hold no pool address for most venues, but token balances are kept for failed transactions too. A pool is recognised by its
token vault in the entry transaction: the (owner, mint) that pays out the bought token, with a balance within a factor 2 (Raydium v4
pools share one owner). Args: cases.json [[range, slot, pool, entry_sig], ...] range_dirs.lst out.jsonl"""
import collections as C, json, sys
import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
D = {d.split("range=")[-1].strip("/").replace("r-", ""): d for d in open(sys.argv[2]).read().split()}; K = C.defaultdict(list); n = C.Counter()
for r, s, p, e in json.load(open(sys.argv[1])): K[r.replace("range=", "").replace("r-", "")].append((s, p, e))
def bal(x):
    d = C.defaultdict(int)
    for r in json.loads(x) if x else (): d[r.get("owner"), r["mint"]] += int(r["uiTokenAmount"]["amount"])
    return d
SOL = "So11111111111111111111111111111111111111112"
with open(sys.argv[3], "w") as o:
    for r, xs in K.items():
        t = pq.read_table(D[r] + "/transactions.parquet", columns=["slot", "tx_index", "signature", "transaction_status", "transaction_error_json", "fee_payer", "fee_lamports", "program_ids_json", "pre_token_balances_json", "post_token_balances_json"], filters=pc.field("slot").isin(pa.array(sorted({x[0] for x in xs}), pa.uint64()))).to_pylist()
        for s, p, e in xs:
            T = [x for x in t if x["slot"] == s]; en = next(x for x in T if x["signature"] == e); a, z = bal(en["pre_token_balances_json"]), bal(en["post_token_balances_json"])
            F = [x for x in T if x["transaction_status"] != "success"]; n["cases"] += 1; n["tx"] += len(T); n["failed"] += len(F)
            v = [(a[k] - z[k], k) for k in a if k[1] != SOL and a[k] > z.get(k, 0)]
            if not v: n["no_vault"] += 1; continue
            k = max(v)[1]; n["pools"] += 1
            for x in F:
                b = bal(x["pre_token_balances_json"]).get(k)
                if b and .5 < b / a[k] < 2:
                    n["failed_on_pool"] += 1; o.write(json.dumps({"case": e, "slot": s, "pool": p, "sig": x["signature"], "txi": x["tx_index"], "err": x["transaction_error_json"], "payer": x["fee_payer"], "fee": x["fee_lamports"], "programs": x["program_ids_json"]}) + "\n")
print(dict(n))
