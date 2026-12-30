#!/usr/bin/env python3
"""Wave 2 (REV-04 & REV-05 Lemma 1): Parallel RQ1 permutation control alignment & boundary audit.

Runs across all 546 exploratory cluster Parquets (epochs 741-1072, 278 dev + 268 holdout)
using ProcessPoolExecutor to compare:
1. v1 code controls (20-swap local label shuffle, 64-slot cluster-wide order shuffle) vs.
   v2 prose-matched controls (full-pool label shuffle, TRUE within-slot order shuffle)
   across REPS=25 Monte Carlo draws (mean, SD, 95% MC CI).
2. Lemma 1 boundary check: entry+exit inside [lo, hi] vs. victim inside [lo, hi],
   and multi-swap run grouping vs. strictly single-swap legs.
3. WSOL-only vs. non-WSOL quote-token fee handling counts.
"""

from __future__ import annotations

import collections as C
import concurrent.futures as cf
import json
import math
import os
import random
import sys
import time
from dataclasses import replace
from pathlib import Path

import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "research" / "solana" / "detection"))
import m3_09_strict_round_trip as m  # noqa: E402

REPS = 25
EVENTS_ROOT = REPO / "research" / "solana" / "data" / "derived" / "m5_v2" / "events"


def load_parquet_cluster(path: Path):
    tbl = pq.read_table(path)
    cols = tbl.to_pydict()
    n = tbl.num_rows
    if n == 0:
        return None, 0, 0, {}
    slots = cols["slot"]
    min_s, max_s = min(slots), max(slots)
    lo, hi = min_s + 8, max_s - 8
    epoch = int(path.name.split("_")[0])
    pools = C.defaultdict(list)
    for i in range(n):
        ev = m.Ev(
            int(cols["slot"][i]),
            int(cols["tx_index"][i]),
            str(cols["signature"][i]),
            str(cols["fee_payer"][i] or ""),
            str(cols["trader"][i] or ""),
            str(cols["pool"][i]),
            str(cols["token_in"][i]),
            int(cols["amount_in"][i]),
            str(cols["token_out"][i]),
            int(cols["amount_out"][i]),
            int(cols["fee_lamports"][i]),
            int(cols["n_legs"][i]),
            str(cols["product"][i] or cols["protocol"][i] or ""),
        )
        pools[ev.pool].append(ev)
    for p in pools:
        pools[p].sort(key=lambda x: (x.slot, x.txi))
    return epoch, lo, hi, pools


def found_entry_exit(es, lo, hi):
    for r in m.round_trips(es, 8):
        if lo <= es[r.entry[0]].slot and es[r.exit[-1]].slot <= hi:
            t = m.tier(es, r)
            if t:
                yield t, r


def found_victim_interior(es, lo, hi):
    for r in m.round_trips(es, 8):
        if any(lo <= es[v].slot <= hi for v in r.victims):
            t = m.tier(es, r)
            if t:
                yield t, r


def shuffle_v1_label(es, rng):
    out = []
    for s in range(0, len(es), 20):
        b = es[s : s + 20]
        out.extend(replace(x, trader=y.trader, payer=y.payer) for x, y in zip(b, rng.sample(b, len(b))))
    return out


def shuffle_v2_fullpool_label(es, rng):
    perm = rng.sample(es, len(es))
    return [replace(x, trader=y.trader, payer=y.payer) for x, y in zip(es, perm)]


def shuffle_v1_cluster_order(es, rng):
    perm = rng.sample(es, len(es))
    return [replace(x, slot=y.slot, txi=y.txi) for x, y in zip(perm, es)]


def shuffle_v2_within_slot_order(es, rng):
    by_slot = C.defaultdict(list)
    for x in es:
        by_slot[x.slot].append(x)
    out = []
    for sl in sorted(by_slot.keys()):
        grp = by_slot[sl]
        if len(grp) == 1:
            out.append(grp[0])
        else:
            perm = rng.sample(grp, len(grp))
            out.extend(replace(x, txi=y.txi) for x, y in zip(perm, grp))
    return out


def band_of(epoch: int) -> str:
    if epoch <= 779:
        return "741-779"
    if epoch <= 919:
        return "780-919"
    return "920-1072"


def process_one(args):
    split, path_str = args
    path = Path(path_str)
    epoch, lo, hi, pools = load_parquet_cluster(path)
    if epoch is None:
        return None
    obs = C.Counter()
    obs_vic = C.Counter()
    multi_leg = C.Counter()
    asset_cnt = C.Counter()
    ctrl_modes = ("v1_label_20", "v2_label_pool", "v1_order_cluster", "v2_order_slot")
    ctrl = {cm: [0] * REPS for cm in ctrl_modes}
    n_swaps = sum(len(es) for es in pools.values())

    for pool_id, es in pools.items():
        if len(es) < 3:
            continue
        for t, r in found_entry_exit(es, lo, hi):
            obs[t] += 1
            if t == "same_slot_adjacent":
                multi_leg["multi_swap_run" if (len(r.entry) > 1 or len(r.exit) > 1) else "single_swap_leg"] += 1
                asset_cnt["WSOL" if es[r.entry[0]].tin == m.WSOL else "non_WSOL"] += 1
        for t, _ in found_victim_interior(es, lo, hi):
            obs_vic[t] += 1

        for k in range(REPS):
            rng = random.Random(f"{path.stem}:{pool_id}:{k}")
            ctrl["v1_label_20"][k] += sum(1 for t, _ in found_entry_exit(shuffle_v1_label(es, rng), lo, hi) if t == "same_slot_adjacent")
            ctrl["v2_label_pool"][k] += sum(1 for t, _ in found_entry_exit(shuffle_v2_fullpool_label(es, rng), lo, hi) if t == "same_slot_adjacent")
            ctrl["v1_order_cluster"][k] += sum(1 for t, _ in found_entry_exit(shuffle_v1_cluster_order(es, rng), lo, hi) if t == "same_slot_adjacent")
            ctrl["v2_order_slot"][k] += sum(1 for t, _ in found_entry_exit(shuffle_v2_within_slot_order(es, rng), lo, hi) if t == "same_slot_adjacent")

    return {
        "split": split,
        "band": band_of(epoch),
        "swaps": n_swaps,
        "obs": dict(obs),
        "obs_vic": dict(obs_vic),
        "multi_leg": dict(multi_leg),
        "asset_cnt": dict(asset_cnt),
        "ctrl": ctrl,
    }


def summarize_draws(vals: list[int]) -> dict:
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / max(1, len(vals) - 1)
    sd = math.sqrt(var)
    sv = sorted(vals)
    return {
        "mean": round(mean, 2),
        "sd": round(sd, 2),
        "min": sv[0],
        "max": sv[-1],
        "ci95_mc": [
            round(mean - 1.96 * sd / math.sqrt(len(vals)), 2),
            round(mean + 1.96 * sd / math.sqrt(len(vals)), 2),
        ],
    }


def main() -> None:
    t0 = time.time()
    out_path = Path(sys.argv[1])
    out_path.parent.mkdir(parents=True, exist_ok=True)

    jobs = []
    for split in ("dev", "holdout"):
        for p in sorted((EVENTS_ROOT / split).glob("*.parquet")):
            jobs.append((split, str(p)))

    n_workers = min(8, os.cpu_count() or 4)
    print(f"Processing {len(jobs)} clusters with REPS={REPS} across {n_workers} workers...", flush=True)

    groups = ("dev", "holdout", "741-779", "780-919", "920-1072", "all_546")
    obs = {g: C.Counter() for g in groups}
    obs_vic = {g: C.Counter() for g in groups}
    multi_leg_entry_exit = C.Counter()
    asset_counts = C.Counter()
    ctrl_modes = ("v1_label_20", "v2_label_pool", "v1_order_cluster", "v2_order_slot")
    ctrl = {g: {cm: [0] * REPS for cm in ctrl_modes} for g in groups}
    cluster_counts = C.Counter()
    swap_counts = C.Counter()

    done = 0
    with cf.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res in ex.map(process_one, jobs, chunksize=4):
            done += 1
            if res is None:
                continue
            tags = (res["split"], res["band"], "all_546")
            multi_leg_entry_exit.update(res["multi_leg"])
            asset_counts.update(res["asset_cnt"])
            for g in tags:
                cluster_counts[g] += 1
                swap_counts[g] += res["swaps"]
                obs[g].update(res["obs"])
                obs_vic[g].update(res["obs_vic"])
                for cm in ctrl_modes:
                    arr = res["ctrl"][cm]
                    for k in range(REPS):
                        ctrl[g][cm][k] += arr[k]
            if done % 100 == 0 or done == len(jobs):
                print(f"  {done}/{len(jobs)} clusters ({time.time() - t0:.1f}s)", flush=True)

    summary = {
        "files": len(jobs),
        "reps": REPS,
        "runtime_s": round(time.time() - t0, 1),
        "main_class_run_grouping": dict(multi_leg_entry_exit),
        "main_class_entry_asset": dict(asset_counts),
        "lemma1_boundary_check": {
            tier: {
                "entry_exit_inside": obs["all_546"][tier],
                "victim_inside": obs_vic["all_546"][tier],
                "diff": obs_vic["all_546"][tier] - obs["all_546"][tier],
            }
            for tier in ("same_slot_adjacent", "same_slot_distant", "span_1", "span_2_4", "span_5_8")
        },
        "groups": {},
    }

    for g in groups:
        n_obs = obs[g]["same_slot_adjacent"]
        row = {
            "clusters": cluster_counts[g],
            "swaps": swap_counts[g],
            "observed_main": n_obs,
            "controls": {},
        }
        for cm in ctrl_modes:
            row["controls"][cm] = summarize_draws(ctrl[g][cm])
        v1_max = max(row["controls"]["v1_label_20"]["mean"], row["controls"]["v1_order_cluster"]["mean"])
        v2_max = max(row["controls"]["v2_label_pool"]["mean"], row["controls"]["v2_order_slot"]["mean"])
        row["v1_ratio"] = round(n_obs / v1_max, 2) if v1_max > 0 else None
        row["v2_ratio"] = round(n_obs / v2_max, 2) if v2_max > 0 else None
        row["v1_pass"] = bool(n_obs >= 10 and v1_max > 0 and n_obs > 5 * v1_max)
        row["v2_pass"] = bool(n_obs >= 10 and v2_max > 0 and n_obs > 5 * v2_max)
        summary["groups"][g] = row

    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved {out_path} in {summary['runtime_s']}s")
    for g in groups:
        r = summary["groups"][g]
        c = r["controls"]
        print(
            f"  {g:10s} (n={r['clusters']:3d}): obs={r['observed_main']:3d} | "
            f"v1(L20={c['v1_label_20']['mean']:5.1f}, O64={c['v1_order_cluster']['mean']:5.1f}, rat={r['v1_ratio']}) | "
            f"v2(Lpool={c['v2_label_pool']['mean']:5.1f}, Oslot={c['v2_order_slot']['mean']:5.1f}, rat={r['v2_ratio']})"
        )


if __name__ == "__main__":
    main()
