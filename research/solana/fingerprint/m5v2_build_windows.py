#!/usr/bin/env python3
"""M5 v2, step 1: wallet-window dataset on Tier B with strict-rule labels.

Unit: one wallet (trader) in one sampled cluster ("window"). Label from the strict rule m3-09-strict-v1.0.0:
  pos  : the wallet has >= 1 main-class (same_slot_adjacent) case in this cluster;
  amb  : the wallet has only other-class round trips here, or is a main-class attacker elsewhere;
  neg  : everything else.
Only pos and neg are used for evaluation; amb is kept and flagged.

Features are computed twice: on all swaps of the window ("full") and after removing the entry and exit legs of
every strict case of the wallet in this window ("masked"). The masked view asks whether a wallet can be recognised
from the rest of its behaviour, which the rule does not read.

Matched sets: for each pos window, up to K neg windows from the same cluster with the same activity bin, where
activity is the number of swaps left after masking. This removes the activity shortcut found in
validation/evidence/m5-diagnosis-20261214 by design.

Outputs (in --out): windows.parquet (all windows, both feature views), matched.parquet (pos + matched neg ids),
sequences.parquet (per-window swap rows for later sequence models), build_meta.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

SOL = "So11111111111111111111111111111111111111112"
MAIN = "same_slot_adjacent"
VERSION = "m5v2-windows-1.0.0"
TOP_PRODUCTS = ["Raydium AMM v4", "PumpSwap AMM", "DAMM v2 / cp_amm", "Raydium CPMM", "Raydium LaunchLab",
                "Meteora DLMM", "Orca Whirlpool", "Raydium CLMM"]


def act_bin(n: int) -> int:
    return 0 if n <= 0 else min(10, int(math.floor(math.log2(n))) + 1)  # 1,2-3,4-7,...


def feats(rows: list[dict], pool_busy: dict[str, int], neighbours: dict[str, tuple[str, str]]) -> dict[str, float]:
    """rows: swaps of one wallet in one cluster, sorted by (slot, tx_index)."""
    n = len(rows)
    f: dict[str, float] = {"n_swaps": float(n)}
    if n == 0:
        return f
    slots = [r["slot"] for r in rows]
    pools = {r["pool"] for r in rows}
    toks = {r["token_out"] if r["token_in"] == SOL else r["token_in"] for r in rows}
    f["n_pools"] = len(pools)
    f["n_tokens"] = len(toks)
    f["n_slots"] = len(set(slots))
    f["swaps_per_slot"] = n / f["n_slots"]
    buys = [r["token_in"] == SOL for r in rows]
    f["buy_share"] = float(np.mean(buys))
    sol_amt = [int(r["amount_in"]) if r["token_in"] == SOL else int(r["amount_out"]) for r in rows
               if SOL in (r["token_in"], r["token_out"])]
    f["sol_side_share"] = len(sol_amt) / n
    f["log_sol_amt_med"] = math.log1p(float(np.median(sol_amt))) if sol_amt else 0.0
    f["log_sol_amt_iqr"] = (math.log1p(float(np.percentile(sol_amt, 75))) - math.log1p(float(np.percentile(sol_amt, 25)))) if sol_amt else 0.0
    fee = np.array([r["fee_lamports"] for r in rows], float)
    f["log_fee_med"] = math.log1p(float(np.median(fee)))
    f["log_fee_max"] = math.log1p(float(fee.max()))
    f["fee_cv"] = float(fee.std() / fee.mean()) if fee.mean() > 0 else 0.0
    f["fee_n_distinct"] = float(len(np.unique(fee)))
    ti = np.array([r["tx_index"] for r in rows], float)
    f["log_txidx_med"] = math.log1p(float(np.median(ti)))
    f["log_txidx_min"] = math.log1p(float(ti.min()))
    f["top10_share"] = float((ti < 10).mean())
    f["multileg_share"] = float(np.mean([r["n_legs"] > 1 for r in rows]))
    f["feepayer_is_trader"] = float(np.mean([r["trader_source"] == "fee_payer" for r in rows]))
    ds = np.diff(slots)
    f["dslot_med"] = float(np.median(ds)) if len(ds) else -1.0
    f["dslot_zero_share"] = float((ds == 0).mean()) if len(ds) else 0.0
    f["span_slots"] = float(slots[-1] - slots[0])
    for p in TOP_PRODUCTS:
        f["prod_" + p.split()[0].lower() + "_" + str(TOP_PRODUCTS.index(p))] = float(np.mean([r["product"] == p for r in rows]))
    f["log_pool_busy_med"] = math.log1p(float(np.median([pool_busy[r["pool"]] for r in rows])))
    # neighbourhood in the same pool and slot (graph context without the rule's round-trip test)
    prev_other = next_other = 0
    for r in rows:
        pv, nx = neighbours.get(r["signature"], ("", ""))
        prev_other += pv not in ("", r["trader"])
        next_other += nx not in ("", r["trader"])
    f["prev_other_share"] = prev_other / n
    f["next_other_share"] = next_other / n
    # same-pool reversal within 8 slots, any amount ratio ("round-trip-like"; ablation group)
    rt = 0
    by_pool: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_pool[r["pool"]].append(r)
    for lst in by_pool.values():
        for i, a in enumerate(lst):
            if a["token_in"] != SOL:
                continue
            for c in lst[i + 1:]:
                if c["slot"] - a["slot"] > 8:
                    break
                if c["token_out"] == SOL:
                    rt += 1
                    break
    f["rt_like"] = float(rt)
    f["rt_like_per_swap"] = rt / n
    return f


_DUMMY = {"slot": 1, "tx_index": 1, "pool": "p", "token_in": SOL, "token_out": "t", "amount_in": "1", "amount_out": "1",
          "fee_lamports": 1, "n_legs": 1, "trader_source": "fee_payer", "product": "x", "signature": "s", "trader": "w"}
FEAT_KEYS = list(feats([_DUMMY, dict(_DUMMY, slot=2, token_in="t", token_out=SOL, signature="s2")], {"p": 2}, {}).keys())


def load_cases(paths: list[Path]) -> list[dict]:
    out = []
    for p in paths:
        with p.open() as fh:
            out += [json.loads(l) for l in fh if l.strip()]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", type=Path, required=True, help="dir with manifest.json, dev/, holdout/")
    ap.add_argument("--cases", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--k", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261214)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(a.seed)

    cases = load_cases(a.cases)
    main_attackers = {c["attacker"] for c in cases if c["tier"] == MAIN}
    by_rw: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for c in cases:
        by_rw[(c["range"], c["attacker"])].append(c)

    man = json.loads((a.events / "manifest.json").read_text())
    matched: list[dict] = []
    lab: dict[tuple[str, str], int] = defaultdict(int)
    pos: list[dict] = []
    wwriter = swriter = None
    for r in man["ranges"]:
        win_rows: list[dict] = []
        seq_by: dict[str, list[dict]] = defaultdict(list)
        t = pq.read_table(a.events / r["file"])
        md = {k.decode(): v.decode() for k, v in (t.schema.metadata or {}).items()}
        rng_name, split, epoch = r["range"], r["split"], int(md["epoch"])
        ev = t.to_pylist()
        ev.sort(key=lambda e: (e["slot"], e["tx_index"]))
        pool_busy: dict[str, int] = defaultdict(int)
        for e in ev:
            pool_busy[e["pool"]] += 1
        neighbours: dict[str, tuple[str, str]] = {}
        last: dict[tuple[int, str], dict] = {}
        for e in ev:
            k = (e["slot"], e["pool"])
            pv = last.get(k)
            neighbours[e["signature"]] = (pv["trader"] if pv else "", "")
            if pv:
                neighbours[pv["signature"]] = (neighbours[pv["signature"]][0], e["trader"])
            last[k] = e
        by_w: dict[str, list[dict]] = defaultdict(list)
        for e in ev:
            by_w[e["trader"]].append(e)
        pos_ids, neg_pool = [], defaultdict(list)
        for w, rows in by_w.items():
            cs = by_rw.get((rng_name, w), [])
            tiers = {c["tier"] for c in cs}
            label = "pos" if MAIN in tiers else ("amb" if (cs or w in main_attackers) else "neg")
            legs = {s for c in cs for s in c["entry_sigs"] + c["exit_sigs"]}
            masked = [x for x in rows if x["signature"] not in legs]
            wid = hashlib.sha1(f"{rng_name}|{w}".encode()).hexdigest()[:16]
            ff = feats(rows, pool_busy, neighbours)
            fm = feats(masked, pool_busy, neighbours)
            row = {"wid": wid, "range": rng_name, "split": split, "epoch": epoch, "wallet": w, "label": label,
                   "n_main_cases": sum(c["tier"] == MAIN for c in cs), "n_other_cases": sum(c["tier"] != MAIN for c in cs),
                   "n_masked_legs": len(rows) - len(masked), "act_bin": act_bin(len(masked))}
            row.update({"f_" + k: float(ff.get(k, math.nan)) for k in FEAT_KEYS})
            row.update({"m_" + k: float(fm.get(k, math.nan)) for k in FEAT_KEYS})
            win_rows.append(row)
            for x in rows:
                seq_by[wid].append({"wid": wid, "slot": x["slot"], "tx_index": x["tx_index"], "pool": x["pool"],
                                 "product": x["product"], "buy": x["token_in"] == SOL,
                                 "sol_amt": int(x["amount_in"]) if x["token_in"] == SOL else (int(x["amount_out"]) if x["token_out"] == SOL else 0),
                                 "fee": x["fee_lamports"], "n_legs": x["n_legs"], "is_leg": x["signature"] in legs})
            if label == "pos":
                pos_ids.append((wid, row["act_bin"]))
            elif label == "neg":
                neg_pool[row["act_bin"]].append(wid)
        for wid, b in pos_ids:
            cand = neg_pool.get(b, [])
            pick = list(rng.choice(cand, size=min(a.k, len(cand)), replace=False)) if cand else []
            matched.append({"set": wid, "wid": wid, "label": 1, "range": rng_name, "split": split, "n_neg_available": len(cand)})
            matched += [{"set": wid, "wid": p, "label": 0, "range": rng_name, "split": split, "n_neg_available": len(cand)} for p in pick]
            keep_seq = [wid] + pick
            seq_rows = [x for k in keep_seq for x in seq_by[k]]
            if not seq_rows:
                continue
            st = pa.Table.from_pylist(seq_rows, schema=swriter.schema if swriter else None)
            swriter = swriter or pq.ParquetWriter(a.out / "sequences.parquet", st.schema)
            swriter.write_table(st)
        for w in win_rows:
            lab[(w["split"], w["label"])] += 1
            if w["label"] == "pos":
                pos.append(w)
        wt = pa.Table.from_pylist(win_rows, schema=wwriter.schema if wwriter else None)
        wwriter = wwriter or pq.ParquetWriter(a.out / "windows.parquet", wt.schema)
        wwriter.write_table(wt)
    wwriter.close()
    swriter.close()
    pq.write_table(pa.Table.from_pylist(matched), a.out / "matched.parquet")
    meta = {"version": VERSION, "seed": a.seed, "k": a.k, "events_manifest_sha256": hashlib.sha256((a.events / "manifest.json").read_bytes()).hexdigest(),
            "cases_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in a.cases},
            "windows": sum(lab.values()), "labels": {f"{s}/{l}": n for (s, l), n in sorted(lab.items())},
            "pos_windows_empty_after_mask": sum(w["m_n_swaps"] == 0 for w in pos),
            "pos_windows": len(pos), "pos_wallets": len({w["wallet"] for w in pos}),
            "matched_sets_with_fewer_than_k": sum(1 for m in matched if m["label"] == 1 and m["n_neg_available"] < a.k)}
    (a.out / "build_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
