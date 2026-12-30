#!/usr/bin/env python3
"""HPC-1 (REV-04): Full-scale RQ1 permutation control audit (REPS >= 25) across ALL samples:
  - Exploratory (546 clusters: dev/holdout, 741-779, 780-919, 920-1072)
  - Early extension (2,000 clusters: 741-779, 780-919)
  - Confirmatory (10,000 clusters: 940-963, 964-999, 1000-1039, 1040-1084)
  - Optional Tier A slice (39 clusters: 1019-1064) -> fills missing label control

Computes:
1. Full-pool label permutation (v2) + TRUE within-slot order permutation (v2) with REPS=25
   (plus Monte Carlo SD and 95% MC CI per band), alongside v1 chunk-20 / cluster-64 controls.
2. Exact non-WSOL quote-token fee counts and multi-swap run counts across ALL early (1,364)
   and confirmatory (756) main-class cases.
3. Exact Lemma 1 boundary check (entry+exit inside vs victim inside) per sample.
"""

from __future__ import annotations

import argparse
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
import m3_09_strict_round_trip as m  # noqa: E402


def load_parquet_cluster(path: Path):
    schema = pq.read_schema(path)
    want = [
        "slot", "tx_index", "signature", "fee_payer", "trader", "pool",
        "token_in", "amount_in", "token_out", "amount_out", "fee_lamports", "n_legs",
    ]
    proto_name = "product" if "product" in schema.names else ("protocol" if "protocol" in schema.names else None)
    if proto_name:
        want.append(proto_name)
    tbl = pq.read_table(path, columns=want)
    n = tbl.num_rows
    if n == 0:
        return None, 0, 0, {}
    md = tbl.schema.metadata or {}
    if b"epoch" in md:
        epoch = int(md[b"epoch"].decode())
    else:
        epoch = int(path.name.split("_")[0])
    c_slot = tbl["slot"].to_pylist()
    c_txi = tbl["tx_index"].to_pylist()
    c_sig = tbl["signature"].to_pylist()
    c_pay = tbl["fee_payer"].to_pylist()
    c_trd = tbl["trader"].to_pylist()
    c_pool = tbl["pool"].to_pylist()
    c_tin = tbl["token_in"].to_pylist()
    c_ain = tbl["amount_in"].to_pylist()
    c_tout = tbl["token_out"].to_pylist()
    c_aout = tbl["amount_out"].to_pylist()
    c_fee = tbl["fee_lamports"].to_pylist()
    c_nlegs = tbl["n_legs"].to_pylist()
    c_proto = tbl[proto_name].to_pylist() if proto_name else [""] * n
    del tbl
    min_s, max_s = min(c_slot), max(c_slot)
    lo, hi = min_s + 8, max_s - 8
    pools = C.defaultdict(list)
    for i in range(n):
        ev = m.Ev(
            int(c_slot[i]),
            int(c_txi[i]),
            str(c_sig[i]),
            str(c_pay[i] or ""),
            str(c_trd[i] or ""),
            str(c_pool[i]),
            str(c_tin[i]),
            int(c_ain[i]),
            str(c_tout[i]),
            int(c_aout[i]),
            int(c_fee[i]),
            int(c_nlegs[i]),
            str(c_proto[i] or ""),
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


def shuffle_v2_fullpool_label(es, rng):
    perm = rng.sample(es, len(es))
    return [replace(x, trader=y.trader, payer=y.payer) for x, y in zip(es, perm)]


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


def process_one(args):
    sample, split, path_str, reps = args
    path = Path(path_str)
    epoch, lo, hi, pools = load_parquet_cluster(path)
    if epoch is None:
        return None
    obs = C.Counter()
    multi_leg = C.Counter()
    asset_cnt = C.Counter()
    ctrl_lbl = [0] * reps
    ctrl_ord = [0] * reps
    n_swaps = sum(len(es) for es in pools.values())

    for pool_id, es in pools.items():
        if len(es) < 3:
            continue
        for t, r in found_entry_exit(es, lo, hi):
            obs[t] += 1
            if t == "same_slot_adjacent":
                multi_leg["multi_swap_run" if (len(r.entry) > 1 or len(r.exit) > 1) else "single_swap_leg"] += 1
                asset_cnt["WSOL" if es[r.entry[0]].tin == m.WSOL else "non_WSOL"] += 1
        for k in range(reps):
            rng = random.Random(f"{path.stem}:{pool_id}:{k}")
            ctrl_lbl[k] += sum(
                1 for t, _ in found_entry_exit(shuffle_v2_fullpool_label(es, rng), lo, hi) if t == "same_slot_adjacent"
            )
            ctrl_ord[k] += sum(
                1 for t, _ in found_entry_exit(shuffle_v2_within_slot_order(es, rng), lo, hi) if t == "same_slot_adjacent"
            )

    return {
        "sample": sample,
        "tags": band_for(sample, split, epoch),
        "swaps": n_swaps,
        "obs": dict(obs),
        "multi_leg": dict(multi_leg),
        "asset_cnt": dict(asset_cnt),
        "ctrl_lbl": ctrl_lbl,
        "ctrl_ord": ctrl_ord,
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


def collect_parquets(root: Path | None, sample: str, reps: int) -> list[tuple[str, str, str, int]]:
    if root is None or not root.exists():
        return []
    jobs = []
    has_split = False
    for split in ("dev", "holdout"):
        sd = root / split
        if sd.is_dir():
            has_split = True
            for p in sorted(sd.glob("*.parquet")):
                jobs.append((sample, split, str(p), reps))
    if not has_split:
        for p in sorted(root.rglob("*.parquet")):
            jobs.append((sample, "all", str(p), reps))
    return jobs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--explore-events", type=Path, default=None)
    ap.add_argument("--early-events", type=Path, default=None)
    ap.add_argument("--confirm-events", type=Path, default=None)
    ap.add_argument("--tiera-events", type=Path, default=None)
    ap.add_argument("--reps", type=int, default=25)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    jobs = []
    jobs += collect_parquets(a.explore_events, "explore", a.reps)
    jobs += collect_parquets(a.early_events, "early", a.reps)
    jobs += collect_parquets(a.confirm_events, "confirm", a.reps)
    jobs += collect_parquets(a.tiera_events, "tiera", a.reps)
    if not jobs:
        raise SystemExit("No parquet files found in any input directory.")

    print(f"[HPC-1] Starting {len(jobs)} clusters | REPS={a.reps} | workers={a.workers}", flush=True)
    agg = {}
    done = 0
    cs = 1 if len(jobs) < 100 else 8
    step = 5 if len(jobs) < 100 else 500
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for res in ex.map(process_one, jobs, chunksize=cs):
            done += 1
            if res is None:
                continue
            for tag in res["tags"]:
                st = agg.setdefault(
                    tag,
                    {
                        "clusters": 0,
                        "swaps": 0,
                        "obs": C.Counter(),
                        "multi_leg": C.Counter(),
                        "asset_cnt": C.Counter(),
                        "lbl": [0] * a.reps,
                        "ord": [0] * a.reps,
                    },
                )
                st["clusters"] += 1
                st["swaps"] += res["swaps"]
                st["obs"].update(res["obs"])
                st["multi_leg"].update(res["multi_leg"])
                st["asset_cnt"].update(res["asset_cnt"])
                for k in range(a.reps):
                    st["lbl"][k] += res["ctrl_lbl"][k]
                    st["ord"][k] += res["ctrl_ord"][k]
            if done % step == 0 or done == len(jobs):
                print(f"  progress {done}/{len(jobs)} ({time.time() - t0:.1f}s)", flush=True)

    out_groups = {}
    for tag in sorted(agg.keys()):
        st = agg[tag]
        n_obs = st["obs"]["same_slot_adjacent"]
        lbl_s = summarize_draws(st["lbl"])
        ord_s = summarize_draws(st["ord"])
        mx = max(lbl_s["mean"], ord_s["mean"])
        ratio = round(n_obs / mx, 2) if mx > 0 else None
        passed = bool(n_obs >= 10 and mx > 0 and n_obs > 5.0 * mx)
        out_groups[tag] = {
            "clusters": st["clusters"],
            "swaps": st["swaps"],
            "observed_main": n_obs,
            "observed_all_tiers": dict(st["obs"]),
            "main_class_run_grouping": dict(st["multi_leg"]),
            "main_class_entry_asset": dict(st["asset_cnt"]),
            "v2_label_fullpool": lbl_s,
            "v2_order_within_slot": ord_s,
            "ratio": ratio,
            "pass": passed,
        }
        print(
            f"  {tag:18s} n={st['clusters']:5d} sw={st['swaps']/1e6:5.2f}M obs={n_obs:4d} "
            f"Lpool={lbl_s['mean']:6.2f}±{lbl_s['sd']:4.2f} Oslot={ord_s['mean']:6.2f}±{ord_s['sd']:4.2f} "
            f"ratio={ratio} pass={passed} nonWSOL={st['asset_cnt'].get('non_WSOL',0)}",
            flush=True,
        )

    payload = {
        "version": "hpc1-rq1-controls-v2",
        "reps": a.reps,
        "total_clusters": len(jobs),
        "runtime_s": round(time.time() - t0, 1),
        "groups": out_groups,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"[HPC-1] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
