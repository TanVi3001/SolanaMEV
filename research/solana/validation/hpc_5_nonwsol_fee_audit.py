#!/usr/bin/env python3
"""HPC-5 (B6 audit): Exact SOL-equivalent network-fee deduction audit for non-WSOL
same_slot_adjacent cases across all sampled clusters (exploratory, early, confirmatory,
and optionally Tier A).

Preserves the pre-frozen detection script (`m3_09_strict_round_trip.py`, CODE.sha256)
untouched while auditing every main-class case whose entry asset is non-WSOL:
  1. Converts entry-asset raw profit into lamports using:
     (a) direct WSOL counter-asset price from the attack's own entry/exit swaps
         (conservative min of entry and exit WSOL-per-unit price, plus entry price),
     (b) median same-cluster WSOL-paired swap price for that asset, or
     (c) fallback cross-cluster median WSOL-paired price for stablecoins/assets.
  2. Deducts exact network fees (`r.fees` in lamports) and tests whether
     `profit_lamports - r.fees > 0`.
  3. Reports exact survival / drop counts per sample and epoch band, proving whether
     any RQ1 Pass/Fail gate verdict changes under cross-asset fee deduction.
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import json
import statistics
import sys
import time
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
import m3_09_strict_round_trip as m  # noqa: E402


def band_for(sample: str, split: str, epoch: int) -> list[str]:
    if sample == "explore":
        b = "explore_741-779" if epoch <= 779 else ("explore_780-919" if epoch <= 919 else "explore_920-1072")
        return [f"explore_{split}", b, "explore_all"]
    if sample == "early":
        b = "early_741-779" if epoch <= 779 else "early_780-919"
        return [b, "early_all"]
    if sample == "confirm":
        if epoch <= 963:
            b = "confirm_940-963"
        elif epoch <= 999:
            b = "confirm_964-999"
        elif epoch <= 1039:
            b = "confirm_1000-1039"
        else:
            b = "confirm_1040-1084"
        return [b, "confirm_all"]
    return [f"{sample}_all"]


def process_one(args: tuple[str, str, str]) -> dict | None:
    sample, split, path_str = args
    path = Path(path_str)
    tbl = pq.read_table(path)
    n = tbl.num_rows
    if n == 0:
        return None
    cols = tbl.to_pydict()
    slots = cols["slot"]
    min_s, max_s = min(slots), max(slots)
    lo, hi = min_s + 8, max_s - 8
    md = tbl.schema.metadata or {}
    epoch = int(md[b"epoch"].decode()) if b"epoch" in md else int(path.name.split("_")[0])

    pools = C.defaultdict(list)
    proto_col = cols.get("product") or cols.get("protocol") or [""] * n
    wsol_prices = C.defaultdict(list)  # asset -> list of lamports per raw unit

    for i in range(n):
        tin = str(cols["token_in"][i])
        tout = str(cols["token_out"][i])
        ain = int(cols["amount_in"][i])
        aout = int(cols["amount_out"][i])
        if ain > 0 and aout > 0:
            if tin == m.WSOL and tout != m.WSOL:
                wsol_prices[tout].append(ain / aout)
            elif tout == m.WSOL and tin != m.WSOL:
                wsol_prices[tin].append(aout / ain)
        ev = m.Ev(
            int(cols["slot"][i]),
            int(cols["tx_index"][i]),
            str(cols["signature"][i]),
            str(cols["fee_payer"][i] or ""),
            str(cols["trader"][i] or ""),
            str(cols["pool"][i]),
            tin,
            ain,
            tout,
            aout,
            int(cols["fee_lamports"][i]),
            int(cols["n_legs"][i]),
            str(proto_col[i] or ""),
        )
        pools[ev.pool].append(ev)

    for p in pools:
        pools[p].sort(key=lambda x: (x.slot, x.txi))

    tags = band_for(sample, split, epoch)
    wsol_main = 0
    nonwsol_records = []
    # Also export cluster median WSOL price for major stablecoins if needed for fallback
    stable_prices = {}
    for q in m.QUOTES:
        if q != m.WSOL and wsol_prices.get(q):
            stable_prices[q] = statistics.median(wsol_prices[q])

    for pool_id, es in pools.items():
        if len(es) < 3:
            continue
        for r in m.round_trips(es, 8):
            if not (lo <= es[r.entry[0]].slot and es[r.exit[-1]].slot <= hi):
                continue
            if m.tier(es, r) != "same_slot_adjacent":
                continue
            tin = es[r.entry[0]].tin
            tout = es[r.entry[0]].tout
            if tin == m.WSOL:
                wsol_main += 1
                continue

            entry_ain = sum(es[i].ain for i in r.entry)
            entry_aout = sum(es[i].aout for i in r.entry)
            exit_ain = sum(es[i].ain for i in r.exit)
            exit_aout = sum(es[i].aout for i in r.exit)

            method = "unpriced"
            lam_per_unit_entry = None
            lam_per_unit_cons = None

            if tout == m.WSOL and entry_ain > 0 and exit_aout > 0:
                method = "direct_wsol_counter"
                p_ent = entry_aout / entry_ain
                p_ext = exit_ain / exit_aout
                lam_per_unit_entry = p_ent
                lam_per_unit_cons = min(p_ent, p_ext)
            elif wsol_prices.get(tin):
                method = "cluster_wsol_median"
                p_med = statistics.median(wsol_prices[tin])
                lam_per_unit_entry = p_med
                lam_per_unit_cons = p_med

            rec = {
                "sample": sample,
                "tags": tags,
                "epoch": epoch,
                "slot": es[r.entry[0]].slot,
                "cluster": path.stem,
                "pool": pool_id,
                "wallet": r.wallet,
                "entry_asset": tin,
                "counter_asset": tout,
                "is_stablecoin_entry": tin in m.QUOTES,
                "profit_raw": int(r.profit),
                "fees_lamports": int(r.fees),
                "pricing_method": method,
                "lam_per_unit_entry": lam_per_unit_entry,
                "lam_per_unit_cons": lam_per_unit_cons,
            }
            if lam_per_unit_cons is not None:
                rec["profit_lamports_entry"] = round(r.profit * lam_per_unit_entry, 2)
                rec["profit_lamports_cons"] = round(r.profit * lam_per_unit_cons, 2)
                rec["net_after_fee_entry"] = round(r.profit * lam_per_unit_entry - r.fees, 2)
                rec["net_after_fee_cons"] = round(r.profit * lam_per_unit_cons - r.fees, 2)
                rec["survives_entry"] = bool(r.profit * lam_per_unit_entry - r.fees > 0)
                rec["survives_cons"] = bool(r.profit * lam_per_unit_cons - r.fees > 0)
            nonwsol_records.append(rec)

    return {
        "sample": sample,
        "tags": tags,
        "epoch": epoch,
        "wsol_main": wsol_main,
        "nonwsol_records": nonwsol_records,
        "stable_prices": stable_prices,
    }


def collect_parquets(root: Path | None, sample: str) -> list[tuple[str, str, str]]:
    if root is None or not root.exists():
        return []
    jobs = []
    has_split = False
    for split in ("dev", "holdout"):
        sd = root / split
        if sd.is_dir():
            has_split = True
            for p in sorted(sd.glob("*.parquet")):
                jobs.append((sample, split, str(p)))
    if not has_split:
        for p in sorted(root.rglob("*.parquet")):
            jobs.append((sample, "all", str(p)))
    return jobs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--explore-events", type=Path, default=None)
    ap.add_argument("--early-events", type=Path, default=None)
    ap.add_argument("--confirm-events", type=Path, default=None)
    ap.add_argument("--tiera-events", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    jobs = []
    jobs += collect_parquets(a.explore_events, "explore")
    jobs += collect_parquets(a.early_events, "early")
    jobs += collect_parquets(a.confirm_events, "confirm")
    jobs += collect_parquets(a.tiera_events, "tiera")
    if not jobs:
        raise SystemExit("No parquet files found.")

    print(f"[HPC-5] Auditing non-WSOL fees across {len(jobs)} files | workers={a.workers}", flush=True)
    wsol_by_tag = C.Counter()
    all_records: list[dict] = []
    epoch_stable_prices: dict[tuple[int, str], list[float]] = C.defaultdict(list)
    global_stable_prices: dict[str, list[float]] = C.defaultdict(list)

    done = 0
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for res in ex.map(process_one, jobs, chunksize=16):
            done += 1
            if res is None:
                continue
            for tag in res["tags"]:
                wsol_by_tag[tag] += res["wsol_main"]
            all_records.extend(res["nonwsol_records"])
            ep = res["epoch"]
            for q, val in res["stable_prices"].items():
                epoch_stable_prices[(ep, q)].append(val)
                global_stable_prices[q].append(val)
            if done % 1000 == 0 or done == len(jobs):
                print(f"  progress {done}/{len(jobs)} | non_wsol={len(all_records)} ({time.time() - t0:.1f}s)", flush=True)

    # Apply epoch/global stablecoin fallback for any unpriced stablecoin entry asset
    for rec in all_records:
        if rec["pricing_method"] == "unpriced":
            q = rec["entry_asset"]
            ep = rec["epoch"]
            p_fb = None
            if epoch_stable_prices.get((ep, q)):
                p_fb = statistics.median(epoch_stable_prices[(ep, q)])
                rec["pricing_method"] = "epoch_stable_median"
            elif global_stable_prices.get(q):
                p_fb = statistics.median(global_stable_prices[q])
                rec["pricing_method"] = "global_stable_median"
            if p_fb is not None:
                rec["lam_per_unit_entry"] = p_fb
                rec["lam_per_unit_cons"] = p_fb
                rec["profit_lamports_entry"] = round(rec["profit_raw"] * p_fb, 2)
                rec["profit_lamports_cons"] = round(rec["profit_raw"] * p_fb, 2)
                rec["net_after_fee_entry"] = round(rec["profit_raw"] * p_fb - rec["fees_lamports"], 2)
                rec["net_after_fee_cons"] = round(rec["profit_raw"] * p_fb - rec["fees_lamports"], 2)
                rec["survives_entry"] = bool(rec["profit_raw"] * p_fb - rec["fees_lamports"] > 0)
                rec["survives_cons"] = bool(rec["profit_raw"] * p_fb - rec["fees_lamports"] > 0)

    # Aggregate summary by tag
    all_tags = sorted(set(wsol_by_tag.keys()) | {t for r in all_records for t in r["tags"]})
    summary_by_tag = {}
    for tag in all_tags:
        recs = [r for r in all_records if tag in r["tags"]]
        n_wsol = wsol_by_tag[tag]
        n_non = len(recs)
        n_tot = n_wsol + n_non
        methods = C.Counter(r["pricing_method"] for r in recs)
        priced = [r for r in recs if r["pricing_method"] != "unpriced"]
        surv_cons = sum(1 for r in priced if r["survives_cons"])
        drop_cons = sum(1 for r in priced if not r["survives_cons"])
        surv_entry = sum(1 for r in priced if r["survives_entry"])
        drop_entry = sum(1 for r in priced if not r["survives_entry"])
        unpriced = n_non - len(priced)
        summary_by_tag[tag] = {
            "total_main": n_tot,
            "wsol_main": n_wsol,
            "non_wsol_main": n_non,
            "non_wsol_pct": round(100.0 * n_non / n_tot, 2) if n_tot else 0.0,
            "pricing_methods": dict(methods),
            "priced": len(priced),
            "unpriced": unpriced,
            "survives_after_fee_conservative": surv_cons,
            "dropped_after_fee_conservative": drop_cons,
            "survives_after_fee_entry_price": surv_entry,
            "dropped_after_fee_entry_price": drop_entry,
            "retained_total_conservative": n_wsol + surv_cons,
            "dropped_pct_of_total_conservative": round(100.0 * (drop_cons + unpriced) / n_tot, 2) if n_tot else 0.0,
        }
        print(
            f"  {tag:18s}: tot={n_tot:4d} nonWSOL={n_non:3d} ({summary_by_tag[tag]['non_wsol_pct']:4.2f}%) "
            f"priced={len(priced):3d} surv_cons={surv_cons:3d} drop_cons={drop_cons:2d} unpriced={unpriced:2d}",
            flush=True,
        )

    payload = {
        "version": "hpc5-nonwsol-fee-audit-v2.1.3",
        "files_scanned": len(jobs),
        "runtime_s": round(time.time() - t0, 1),
        "summary_by_tag": summary_by_tag,
        "non_wsol_cases": all_records,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"[HPC-5] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
