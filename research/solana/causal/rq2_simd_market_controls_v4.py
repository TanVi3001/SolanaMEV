#!/usr/bin/env python3
"""RQ2 Part-3 Audit (R3-08): SIMD-0525 Separate-Step Indicators with Epoch Market-Regime Controls.

Extends hpc_3_simd_8k_steps.py across all 8,000 post-BAM confirmatory clusters (epochs 964-1084)
without modifying any frozen script. Extracts per-epoch market-regime controls directly from the
confirmatory Parquet swaps and launch archives:
  1. log_dex_vol_sol: log total SOL-side DEX volume per sampled cluster-slot in epoch e
  2. log_swap_density: log mean swaps per interior slot in epoch e
  3. log_launches_per_cluster: log mean Pump.fun token launches per cluster in epoch e
  4. sol_usdc_price_vol: realized epoch-level SOL/USDC implied log-price volatility
     (computed from WSOL <-> USDC swaps across all pools in epoch e) + sol_usdc_abs_ret

Evaluates Eq. (4) with 4 separate SIMD-0525 transition indicators (1020, 1024, 1037, 1053) +
Alpenglow (1064) across all 5 outcomes under:
  - M0_baseline: exact hpc_3_simd_8k_steps.py specification (quadratic epoch trend + UTC hour/dow)
  - M1_activity: M0 + log_dex_vol_sol + log_swap_density + log_launches_per_cluster
  - M2_full_market: M1 + sol_usdc_price_vol + sol_usdc_abs_ret

Usage:
    python rq2_simd_market_controls_v4.py \
      --turn-glob "/datastore/dungtrt/solmev_exp_20261215/rq2c_turn_*.csv" \
      --launch-dir /datastore/dungtrt/solmev_exp_20261215/rq2c \
      --confirm-events /datastore/dungtrt/solanamev_rq2c/events \
      --workers 8 \
      --out /datastore/dungtrt/solmev_v3_hpc/outputs/rq2_simd_market_controls_v4.json
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "causal"))
import hpc_3_simd_8k_steps as h3  # noqa: E402

WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
E0, E1 = 964, 1084
STEPS = h3.STEPS
ALP = h3.ALP
OUTS = h3.OUTS


def scan_market_cluster(path_str: str):
    path = Path(path_str)
    tbl = pq.read_table(path, columns=["slot", "token_in", "amount_in", "token_out", "amount_out"])
    if tbl.num_rows == 0:
        return None
    md = tbl.schema.metadata or {}
    epoch = int(md[b"epoch"].decode()) if b"epoch" in md else int(path.name.split("_")[0])
    if not (E0 <= epoch <= E1):
        return None
    cols = tbl.to_pydict()
    slots = cols["slot"]
    lo, hi = min(slots) + 8, max(slots) - 8

    n_sw = 0
    sol_vol = 0.0
    usdc_prices = []
    for sl, tin, ain, tout, aout in zip(
        slots, cols["token_in"], cols["amount_in"], cols["token_out"], cols["amount_out"]
    ):
        if sl < lo or sl > hi:
            continue
        n_sw += 1
        tin_s, tout_s = str(tin or ""), str(tout or "")
        ai, ao = float(ain or 0), float(aout or 0)
        if tin_s == WSOL:
            sol_vol += ai / 1e9
            if tout_s == USDC and ai >= 1e8 and ao > 0:  # >= 0.1 SOL for clean price quote
                px = (ao / 1e6) / (ai / 1e9)
                if 5.0 <= px <= 2000.0:
                    usdc_prices.append(math.log(px))
        elif tout_s == WSOL:
            sol_vol += ao / 1e9
            if tin_s == USDC and ao >= 1e8 and ai > 0:
                px = (ai / 1e6) / (ao / 1e9)
                if 5.0 <= px <= 2000.0:
                    usdc_prices.append(math.log(px))
    med_lpx = float(np.median(usdc_prices)) if usdc_prices else float("nan")
    return (epoch, n_sw, sol_vol, med_lpx, len(usdc_prices))


def run_spec(by: dict, ep_ctrl: dict, ctrl_keys: list[str]) -> dict:
    res = {}
    for k in OUTS:
        D = by[k]
        e = np.array([r["e"] for r in D], float)
        t = (e - 1024.0) / 60.0
        y = np.array([r["y"] for r in D], float)
        w = np.array([r["w"] for r in D], float)
        g = np.array([r["e"] for r in D], int)
        cal = [np.array([r["hour"] == h for r in D], float) for h in range(1, 24)] + [
            np.array([r["wd"] == d for r in D], float) for d in range(1, 7)
        ]
        extra = []
        for ck in ctrl_keys:
            v = np.array([ep_ctrl[int(ev)][ck] for ev in e], float)
            sd = float(v.std())
            if sd > 1e-12:
                v = (v - v.mean()) / sd
            extra.append(v)

        X_lin = np.column_stack(
            [np.ones(len(D)), t, t * t, sum((e >= s).astype(float) for s in STEPS), (e >= ALP).astype(float)]
            + extra + cal
        )
        b_lin, V_lin, G = h3.wls_cr1(X_lin, y, w, g)

        X_sep = np.column_stack(
            [np.ones(len(D)), t, t * t]
            + [(e >= s).astype(float) for s in STEPS]
            + [(e >= ALP).astype(float)]
            + extra + cal
        )
        b_sep, V_sep, _ = h3.wls_cr1(X_sep, y, w, g)
        q = stats.t.ppf(0.975, G - 1)

        def fmt(b_arr, V_arr, j):
            est = float(b_arr[j])
            se = math.sqrt(max(0.0, float(V_arr[j, j])))
            pv = float(2 * stats.t.sf(abs(est / se), G - 1)) if se > 0 else 1.0
            return {
                "est": round(est, 5),
                "se": round(se, 5),
                "ci95": [round(est - q * se, 5), round(est + q * se, 5)],
                "p": round(pv, 5),
            }

        R_mat = np.array([[1, -1, 0, 0], [0, 1, -1, 0], [0, 0, 1, -1]], float)
        diff = R_mat @ b_sep[3:7]
        V_diff = R_mat @ V_sep[3:7, 3:7] @ R_mat.T
        wald_eq = float(diff.T @ np.linalg.pinv(V_diff) @ diff)
        p_eq = float(stats.chi2.sf(wald_eq, 3))

        res[k] = {
            "clusters": len(D),
            "epochs": int(G),
            "linear_step_50ms": fmt(b_lin, V_lin, 3),
            "linear_alpenglow": fmt(b_lin, V_lin, 4),
            "separate_steps": {
                "step_1020_350ms": fmt(b_sep, V_sep, 3),
                "step_1024_300ms": fmt(b_sep, V_sep, 4),
                "step_1037_250ms": fmt(b_sep, V_sep, 5),
                "step_1053_200ms": fmt(b_sep, V_sep, 6),
                "alpenglow_1064": fmt(b_sep, V_sep, 7),
                "equal_steps_wald": round(wald_eq, 3),
                "equal_steps_p": round(p_eq, 5),
            },
        }

    for key in ("linear_step_50ms", "linear_alpenglow"):
        hs = h3.holm([res[k][key]["p"] for k in OUTS])
        for k, hp in zip(OUTS, hs):
            res[k][key]["p_holm"] = round(hp, 5)
    for sk in ("step_1020_350ms", "step_1024_300ms", "step_1037_250ms", "step_1053_200ms", "alpenglow_1064"):
        hs = h3.holm([res[k]["separate_steps"][sk]["p"] for k in OUTS])
        for k, hp in zip(OUTS, hs):
            res[k]["separate_steps"][sk]["p_holm"] = round(hp, 5)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--turn-glob", required=True)
    ap.add_argument("--launch-dir", required=True)
    ap.add_argument("--confirm-events", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    rows, drop, n_tf = h3.load_all(a.turn_glob, a.launch_dir)
    by = C.defaultdict(list)
    for r in rows:
        by[r["k"]].append(r)

    # Launches per cluster by epoch from launch_s0 weights
    ep_l_sum = C.defaultdict(float)
    ep_l_cnt = C.defaultdict(int)
    for r in by["launch_s0"]:
        ep_l_sum[r["e"]] += r["w"]
        ep_l_cnt[r["e"]] += 1

    # Scan confirmatory parquets for epoch-level DEX volume, swap density, and WSOL-USDC implied price
    parquets = []
    for split in ("dev", "holdout"):
        parquets.extend(sorted((a.confirm_events / split).glob("*.parquet")))

    ep_sw = C.defaultdict(int)
    ep_cl = C.defaultdict(int)
    ep_vol = C.defaultdict(float)
    ep_lpx = C.defaultdict(list)
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for res in ex.map(scan_market_cluster, [str(p) for p in parquets], chunksize=16):
            if res is None:
                continue
            ep, n_sw, sol_v, med_lpx, n_q = res
            ep_cl[ep] += 1
            ep_sw[ep] += n_sw
            ep_vol[ep] += sol_v
            if math.isfinite(med_lpx):
                ep_lpx[ep].append(med_lpx)

    epochs_sorted = sorted(set(r["e"] for r in by["failed_share"]))
    ep_med_px = {}
    last_px = None
    for ep in epochs_sorted:
        if ep_lpx[ep]:
            ep_med_px[ep] = float(np.median(ep_lpx[ep]))
            last_px = ep_med_px[ep]
        else:
            ep_med_px[ep] = last_px if last_px is not None else 0.0

    ep_ctrl = {}
    prev_px = None
    for ep in epochs_sorted:
        nc = max(1, ep_cl[ep])
        vol_per_cl = ep_vol[ep] / nc
        sw_per_slot = ep_sw[ep] / (48.0 * nc)
        l_per_cl = ep_l_sum[ep] / max(1, ep_l_cnt[ep])
        p_vol = float(np.std(ep_lpx[ep])) if len(ep_lpx[ep]) >= 3 else 0.0
        abs_ret = abs(ep_med_px[ep] - prev_px) if prev_px is not None else 0.0
        prev_px = ep_med_px[ep]
        ep_ctrl[ep] = {
            "log_dex_vol_sol": math.log1p(vol_per_cl),
            "log_swap_density": math.log1p(sw_per_slot),
            "log_launches": math.log1p(l_per_cl),
            "sol_usdc_price_vol": p_vol,
            "sol_usdc_abs_ret": abs_ret,
        }

    payload = {
        "version": "rq2-simd-market-controls-v4-20261229",
        "runtime_s": round(time.time() - t0, 1),
        "epochs_covered": len(epochs_sorted),
        "specs": {
            "M0_baseline": run_spec(by, ep_ctrl, []),
            "M1_activity_controls": run_spec(by, ep_ctrl, ["log_dex_vol_sol", "log_swap_density", "log_launches"]),
            "M2_full_market_controls": run_spec(
                by, ep_ctrl,
                ["log_dex_vol_sol", "log_swap_density", "log_launches", "sol_usdc_price_vol", "sol_usdc_abs_ret"],
            ),
        },
        "market_controls_summary": {
            ck: {
                "mean": round(float(np.mean([ep_ctrl[e][ck] for e in epochs_sorted])), 4),
                "std": round(float(np.std([ep_ctrl[e][ck] for e in epochs_sorted])), 4),
            }
            for ck in ("log_dex_vol_sol", "log_swap_density", "log_launches", "sol_usdc_price_vol", "sol_usdc_abs_ret")
        },
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"[R3-08] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
