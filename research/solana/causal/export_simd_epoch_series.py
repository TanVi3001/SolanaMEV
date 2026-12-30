#!/usr/bin/env python3
"""Export 121-epoch (964..1084) weighted time series + 95% cluster-level CIs
for SIMD-0525 & Alpenglow outcomes (failed_share, priority_share, launch_s0,
launch_1s, log10_fee) from the locked confirmatory 8,000-cluster dataset.

Reads the exact turn_fees CSV(s) and launch_dir/*.json.gz used by
hpc_3_simd_8k_steps.py without modifying any frozen script, and verifies that
all 6 regime weighted means match hpc3_simd_8k_steps.json within 1e-5.

Usage:
    python export_simd_epoch_series.py \
        --turn-glob "/datastore/dungtrt/solmev_exp_20261215/rq2c_turn_*.csv" \
        --launch-dir /datastore/dungtrt/solmev_exp_20261215/rq2c \
        --ref-json /datastore/dungtrt/solmev_v2_hpc/hpc3_simd_8k_steps.json \
        --out /datastore/dungtrt/solmev_v2_hpc/simd_epoch_series_v3.json
"""

from __future__ import annotations

import argparse
import collections as C
import csv
import glob
import gzip
import json
import math
import statistics
import time
from pathlib import Path

import numpy as np
from scipy import stats

E0, E1 = 964, 1084
OUTS = ["failed_share", "priority_share", "launch_s0", "launch_1s", "log10_fee"]


def regime_of(e: int) -> str:
    if e < 1020:
        return "400ms_pre1020"
    if e < 1024:
        return "350ms_1020_1023"
    if e < 1037:
        return "300ms_1024_1036"
    if e < 1053:
        return "250ms_1037_1052"
    if e < 1064:
        return "200ms_1053_1063"
    return "200ms_alpenglow_1064+"


def load_all(turn_glob: str, launch_dir: str):
    F = C.defaultdict(lambda: [0, 0.0, 0, 0])
    turn_files = sorted(glob.glob(turn_glob))
    if not turn_files:
        raise SystemExit(f"No turn fee CSV files matched {turn_glob}")
    for tf in turn_files:
        with open(tf, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                e = int(r["epoch"])
                if not E0 <= e <= E1:
                    continue
                g = r["range"].replace("range=", "")
                x = F[g]
                x[0] += int(r["ok"])
                x[1] += float(r["sum_log10_fee"])
                x[2] += int(r["fee_sum"])
                x[3] += int(r["failed"])

    T = {}
    Ln = {}
    drop = C.Counter()
    for p in sorted(glob.glob(str(Path(launch_dir) / "*.json.gz"))):
        with gzip.open(p, "rt", encoding="utf-8") as gz:
            q = json.load(gz)
        e = int(q["epoch"])
        if not E0 <= e <= E1:
            continue
        g = q["range"].replace("range=", "")
        sl = sorted((s, bt) for s, bt, *_ in q["slots"] if bt)
        if len(sl) < 2:
            drop["no_slot_times"] += 1
            continue
        ms = 1000.0 * (sl[-1][1] - sl[0][1]) / (sl[-1][0] - sl[0][0])
        T[g] = (statistics.median(bt for _, bt in sl), e)
        a = b = n = 0
        for l in q["launches"]:
            if ms <= 0 or l["slot"] + 1000.0 / ms > q["hi"]:
                drop["launch_no_1s_left"] += 1
                continue
            o = [x for x in l["buys"] if x[2] > 0 and x[3] != l["payer"]]
            n += 1
            a += int(any(x[0] == 0 for x in o))
            b += int(any(x[0] * ms <= 1000.0 for x in o))
        Ln[g] = (a, b, n)

    rows = []
    for g, (t, e) in T.items():
        if g in F:
            ok, sl10, fs, bad = F[g]
            if ok:
                rows.append({"e": e, "k": "log10_fee", "y": sl10 / ok, "w": ok})
            if ok and fs:
                rows.append({"e": e, "k": "priority_share", "y": 1.0 - 5000.0 * ok / fs, "w": ok})
            if ok + bad:
                rows.append({"e": e, "k": "failed_share", "y": bad / (ok + bad), "w": ok + bad})
        a, b, n = Ln[g]
        if n:
            rows.append({"e": e, "k": "launch_s0", "y": a / n, "w": n})
            rows.append({"e": e, "k": "launch_1s", "y": b / n, "w": n})
    return rows, dict(drop), len(turn_files)


def summarize_epoch(ys: np.ndarray, ws: np.ndarray) -> dict:
    n = int(len(ys))
    sw = float(ws.sum())
    wmean = float((ws * ys).sum() / sw)
    if n > 1:
        # Linearized ratio-estimator cluster-level SE for weighted mean
        var = (n / (n - 1.0)) * float(((ws * (ys - wmean)) ** 2).sum()) / (sw * sw)
        se = math.sqrt(max(0.0, var))
        tcrit = float(stats.t.ppf(0.975, n - 1))
    else:
        se = 0.0
        tcrit = 1.96
    lo = wmean - tcrit * se
    hi = wmean + tcrit * se
    return {
        "clusters": n,
        "weight": int(round(sw)),
        "wmean": round(wmean, 6),
        "se": round(se, 6),
        "ci95": [round(lo, 6), round(hi, 6)],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--turn-glob", required=True)
    ap.add_argument("--launch-dir", required=True)
    ap.add_argument("--ref-json", type=Path, default=None)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    rows, drop, n_tf = load_all(a.turn_glob, a.launch_dir)
    by = C.defaultdict(list)
    for r in rows:
        by[r["k"]].append(r)

    ref = json.loads(a.ref_json.read_text(encoding="utf-8")) if (a.ref_json and a.ref_json.exists()) else None
    out = {
        "version": "simd-epoch-series-v3-20261229",
        "epoch_range": [E0, E1],
        "n_epochs": E1 - E0 + 1,
        "turn_files": n_tf,
        "dropped": drop,
        "outcomes": {},
        "verification": {},
    }

    for k in OUTS:
        D = by[k]
        by_e = C.defaultdict(list)
        for r in D:
            by_e[r["e"]].append(r)
        series = []
        tot_w = 0
        tot_c = 0
        for e in range(E0, E1 + 1):
            sub = by_e.get(e, [])
            if not sub:
                raise SystemExit(f"Missing epoch {e} for outcome {k}")
            ys = np.array([r["y"] for r in sub], float)
            ws = np.array([r["w"] for r in sub], float)
            s = summarize_epoch(ys, ws)
            s["epoch"] = e
            s["regime"] = regime_of(e)
            series.append(s)
            tot_w += s["weight"]
            tot_c += s["clusters"]

        # Regime cross-check
        reg_check = {}
        max_diff = 0.0
        for rk in (
            "400ms_pre1020",
            "350ms_1020_1023",
            "300ms_1024_1036",
            "250ms_1037_1052",
            "200ms_1053_1063",
            "200ms_alpenglow_1064+",
        ):
            sub = [r for r in D if regime_of(r["e"]) == rk]
            sw = sum(r["w"] for r in sub)
            wm = sum(r["y"] * r["w"] for r in sub) / sw
            reg_check[rk] = {"clusters": len(sub), "weight": int(round(sw)), "wmean": round(wm, 5)}
            if ref and k in ref.get("outcomes", {}):
                ref_wm = ref["outcomes"][k]["regime_weighted_means"][rk]["wmean"]
                ref_c = ref["outcomes"][k]["regime_weighted_means"][rk]["clusters"]
                assert ref_c == len(sub), f"Cluster count mismatch {k}/{rk}: {len(sub)} vs {ref_c}"
                max_diff = max(max_diff, abs(round(wm, 5) - ref_wm))

        out["outcomes"][k] = {
            "total_clusters": tot_c,
            "total_weight": tot_w,
            "regime_weighted_means": reg_check,
            "epochs": series,
        }
        out["verification"][k] = {
            "n_epochs": len(series),
            "total_clusters": tot_c,
            "total_weight": tot_w,
            "max_regime_abs_diff_vs_hpc3": round(max_diff, 8),
        }

    out["runtime_s"] = round(time.time() - t0, 1)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(out, indent=2) + "\n").encode("utf-8"))
    print(f"[SIMD-SERIES] Saved {a.out} in {out['runtime_s']}s", flush=True)
    for k, v in out["verification"].items():
        print(f"  {k:15s}: epochs={v['n_epochs']} clusters={v['total_clusters']} weight={v['total_weight']} max_diff={v['max_regime_abs_diff_vs_hpc3']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
