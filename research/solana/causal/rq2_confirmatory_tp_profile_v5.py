#!/usr/bin/env python3
"""RQ2 v5 Confirmatory 756-Case Execution Profile (Flaw 1):
Scans all 10,000 confirmatory clusters (/datastore/dungtrt/solanamev_rq2c/events) using the exact
frozen strict rule (m3_09_strict_round_trip.py) to profile the 756 confirmatory strict-rule cases
versus early passing cases:
  - tx_span distribution (tx_span == 2 share vs >=3)
  - delegated fee-payer share (payer != trader)
  - WSOL entry asset share and net profit-to-fee multiple (median, IQR, share >= 5x fee)
  - pool swap density in the victim's slot (explaining order-permutation failure)
  - multi-leg CPI share and venue breakdown.
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import json
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
import m3_09_strict_round_trip as rt  # noqa: E402


def scan_cluster(path_str: str) -> list[dict]:
    p = Path(path_str)
    tbl = pq.read_table(p)
    if tbl.num_rows == 0:
        return []
    meta = tbl.schema.metadata or {}
    cols = tbl.to_pydict()
    slots = cols["slot"]
    lo = int(meta[b"lo"]) if b"lo" in meta else (min(slots) + 8)
    hi = int(meta[b"hi"]) if b"hi" in meta else (max(slots) - 8)
    epoch = int(meta[b"epoch"]) if b"epoch" in meta else None
    txis = cols["tx_index"]
    sigs = cols["signature"]
    payers = cols["fee_payer"]
    traders = cols["trader"]
    pools = cols["pool"]
    tins = cols["token_in"]
    ains = cols["amount_in"]
    touts = cols["token_out"]
    aouts = cols["amount_out"]
    fees = cols["fee_lamports"]
    nlegs = cols["n_legs"]
    prods = cols["product"]
    protos = cols["protocol"]

    by_pool = C.defaultdict(list)
    for i in range(tbl.num_rows):
        ev = rt.Ev(
            slot=int(slots[i]),
            txi=int(txis[i]),
            sig=str(sigs[i]),
            payer=str(payers[i] or ""),
            trader=str(traders[i] or ""),
            pool=str(pools[i] or ""),
            tin=str(tins[i] or ""),
            ain=int(ains[i] or 0),
            tout=str(touts[i] or ""),
            aout=int(aouts[i] or 0),
            fee=int(fees[i] or 0),
            nlegs=int(nlegs[i] or 1),
            venue=str(prods[i] or protos[i] or "unknown"),
        )
        by_pool[ev.pool].append(ev)

    cases = []
    for pool, evs in by_pool.items():
        evs.sort(key=lambda e: (e.slot, e.txi))
        slot_counts = C.Counter(e.slot for e in evs)
        for c in rt.round_trips(evs, max_span=8):
            if rt.tier(evs, c) != "same_slot_adjacent":
                continue
            v_slot = evs[c.victims[0]].slot
            if not (lo <= v_slot <= hi):
                continue
            e0 = evs[c.entry[0]]
            ex = evs[c.exit[-1]]
            tx_span = ex.txi - e0.txi
            delegated = (e0.payer != e0.trader) or (ex.payer != ex.trader)
            is_wsol = e0.tin == rt.WSOL
            net_p = rt.net_profit(evs, c)
            prof_fee_ratio = (net_p / max(1, c.fees)) if is_wsol else None
            cases.append({
                "epoch": epoch,
                "slot": v_slot,
                "tx_span": tx_span,
                "delegated_payer": delegated,
                "is_wsol": is_wsol,
                "profit_lamports": int(net_p) if is_wsol else None,
                "fees_lamports": int(c.fees),
                "profit_fee_ratio": round(prof_fee_ratio, 2) if prof_fee_ratio is not None else None,
                "pool_slot_swaps": int(slot_counts[v_slot]),
                "entry_nlegs": int(e0.nlegs),
                "venue": e0.venue,
                "n_victims": len(c.victims),
            })
    return cases


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm-events", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    parquets = []
    for split in ("dev", "holdout"):
        parquets.extend(sorted((a.confirm_events / split).glob("*.parquet")))

    all_cases = []
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for res in ex.map(scan_cluster, [str(p) for p in parquets], chunksize=16):
            all_cases.extend(res)

    n = len(all_cases)
    tx_spans = [c["tx_span"] for c in all_cases]
    p_ratios = [c["profit_fee_ratio"] for c in all_cases if c["profit_fee_ratio"] is not None]
    pool_dens = [c["pool_slot_swaps"] for c in all_cases]
    venues = C.Counter(c["venue"] for c in all_cases)

    payload = {
        "version": "rq2-confirmatory-tp-profile-v5-20261231",
        "runtime_s": round(time.time() - t0, 1),
        "total_confirmatory_strict_cases": n,
        "tx_span_eq_2_count": sum(1 for x in tx_spans if x == 2),
        "tx_span_eq_2_pct": round(100.0 * sum(1 for x in tx_spans if x == 2) / max(1, n), 2),
        "tx_span_le_4_pct": round(100.0 * sum(1 for x in tx_spans if x <= 4) / max(1, n), 2),
        "tx_span_median": float(np.median(tx_spans)) if tx_spans else None,
        "delegated_payer_pct": round(100.0 * sum(1 for c in all_cases if c["delegated_payer"]) / max(1, n), 2),
        "multileg_entry_pct": round(100.0 * sum(1 for c in all_cases if c["entry_nlegs"] > 1) / max(1, n), 2),
        "wsol_cases": len(p_ratios),
        "wsol_profit_gt_fee_pct": round(100.0 * sum(1 for x in p_ratios if x >= 1.0) / max(1, len(p_ratios)), 2),
        "wsol_profit_ge_5x_fee_pct": round(100.0 * sum(1 for x in p_ratios if x >= 5.0) / max(1, len(p_ratios)), 2),
        "wsol_profit_fee_ratio_median": round(float(np.median(p_ratios)), 2) if p_ratios else None,
        "wsol_profit_fee_ratio_iqr": [round(float(np.percentile(p_ratios, 25)), 2), round(float(np.percentile(p_ratios, 75)), 2)] if p_ratios else None,
        "pool_slot_swaps_median": round(float(np.median(pool_dens)), 1) if pool_dens else None,
        "pool_slot_swaps_mean": round(float(np.mean(pool_dens)), 1) if pool_dens else None,
        "venue_counts": dict(venues.most_common()),
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(payload, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
