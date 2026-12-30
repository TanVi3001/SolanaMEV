#!/usr/bin/env python3
"""Per-range extraction for RQ2 outcomes that do not use the sandwich rule: transaction fees and Pump.fun launches.

Args: <range_dir> <out_dir>. Input: J1 compact tables (only DEX, launchpad and tip transactions are kept there).
fees     per 100-slot block and status: count, fee sum, compute units, histogram of fee_lamports (20 bins per decade).
         Fee = base fee + priority fee. The number of signatures is not stored, so the two cannot be separated exactly.
         Jito tips are transfers and are NOT in the tables.
launches a Pump.fun transaction after which a mint with no balance before holds its whole supply (>= 10^14 raw units), the
         largest holder being the curve. `instr` marks whether the transaction carries a create / create_v2 instruction (check).
buys     successful transactions that take the launched token out of its curve, within MAX_MS of the launch by block time
         or 600 slots; payer, tokens, fee, slot and position. Creator and the payer of the launch are flagged, not removed.
"""
import collections, gzip, json, math, sys
from pathlib import Path
import pyarrow.parquet as pq
PUMP = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"; CREATE = {(24, 30, 200, 40, 5, 28, 7, 119), (214, 144, 76, 236, 95, 139, 49, 180)}
A = {c: i for i, c in enumerate("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")}; HOR = 600
def dec8(s):
    n = 0
    for c in s: n = n * 58 + A[c]
    b = n.to_bytes((n.bit_length() + 7) // 8, "big"); return tuple((b"\0" * (len(s) - len(s.lstrip("1"))) + b)[:8])
def bal(raw):
    d = collections.defaultdict(int)
    for r in json.loads(raw) if raw else (): d[(r["mint"], r.get("owner") or "")] += int(r["uiTokenAmount"]["amount"])
    return d
def main():
    rd, out = Path(sys.argv[1]), Path(sys.argv[2]); sl = pq.read_table(rd / "slots.parquet", columns=["epoch", "slot", "block_time_unix", "transaction_count"]).to_pylist()
    ep = sl[0]["epoch"]; tgt = out / f"{ep}_{rd.name.replace('range=', '')}.json.gz"
    if tgt.exists(): return
    f = pq.ParquetFile(rd / "transactions.parquet"); H = {}; creates = set(); cand = []
    for b in pq.ParquetFile(rd / "swaps.parquet").iter_batches(100000, columns=["program_id", "signature", "instruction_data_base58"]):
        for p, s, x in zip(*(b.column(i).to_pylist() for i in range(3))):
            if p == PUMP and x and dec8(x) in CREATE: creates.add(s)
    L = {}
    cols = ["slot", "tx_index", "signature", "transaction_status", "fee_lamports", "compute_units_consumed", "fee_payer", "program_ids_json", "pre_token_balances_json", "post_token_balances_json", "block_time_unix"]
    for b in f.iter_batches(5000, columns=cols):
        for s, i, sig, st, fee, cu, py, pr, pre, post, bt in zip(*(b.column(k).to_pylist() for k in range(len(cols)))):
            ok = st == "success"; h = H.setdefault((s // 100, ok), [0, 0, 0, collections.Counter()]); h[0] += 1; h[1] += fee; h[2] += cu or 0
            h[3][int(math.floor(20 * math.log10(max(fee, 1))))] += 1
            if not ok or not post or PUMP not in (pr or ""): continue
            if sig not in creates and "1000000000000000" not in post: continue
            a, z = bal(pre), bal(post); tot = collections.defaultdict(int)
            for (m, o), v in z.items(): tot[m] += v
            had = {m for m, _ in a}
            for m, t in tot.items():
                if m not in had and t >= 10 ** 14 and m not in L:
                    c = max(((v, o) for (mm, o), v in z.items() if mm == m))[1]
                    L[m] = {"mint": m, "slot": s, "txi": i, "bt": bt, "payer": py, "curve": c, "supply": t, "instr": sig in creates, "creator_buy": t - z[(m, c)], "buys": []}
            if sig in creates: cand.append(sig)
    # second pass: launches with a developer buy do not show the round supply as one balance, so creates are parsed above by signature
    for b in f.iter_batches(5000, columns=cols):
        for s, i, sig, st, fee, cu, py, pr, pre, post, bt in zip(*(b.column(k).to_pylist() for k in range(len(cols)))):
            if st != "success" or not post or PUMP not in (pr or ""): continue
            ms = {w.split('"', 1)[0] for w in post.split('"mint":"')[1:]} & L.keys()
            if not ms: continue
            a, z = bal(pre), bal(post)
            for m in ms:
                q = L[m]
                if (s, i) <= (q["slot"], q["txi"]) or s - q["slot"] > HOR: continue
                d = a.get((m, q["curve"]), 0) - z.get((m, q["curve"]), 0)
                if d: q["buys"].append([s - q["slot"], i, d, py, fee, bt - q["bt"]])
    for q in L.values(): q["buys"].sort(key=lambda x: x[:2])
    R = {"epoch": ep, "range": rd.name, "lo": min(x["slot"] for x in sl), "hi": max(x["slot"] for x in sl), "slots": [[x["slot"], x["block_time_unix"], x["transaction_count"]] for x in sorted(sl, key=lambda x: x["slot"])],
         "create_instructions": len(creates), "creates_matched": sum(q["instr"] for q in L.values()), "fees": [[k[0], k[1], *v[:3], sorted(v[3].items())] for k, v in sorted(H.items())], "launches": list(L.values())}
    t = tgt.with_suffix(".tmp"); gzip.open(t, "wt").write(json.dumps(R)); t.rename(tgt); print(rd.name, ep, len(L), len(creates), R["creates_matched"], flush=True)
main()
