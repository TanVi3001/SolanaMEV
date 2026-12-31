#!/usr/bin/env python3
"""RQ2 v5 Audit (Flaw 4 — Exogenous Market Controls Ladder & Alpenglow +7.00 pp Breakdown).

Eliminates potential post-treatment 'bad controls' (swap density, DEX volume, launch count)
in SIMD-0525 Eq. (4) by evaluating a strict 5-tier progressive control ladder across all
8,000 post-BAM confirmatory clusters (epochs 964-1084):
  1. M0_baseline: pre-registered cluster-level WLS (quadratic epoch trend + UTC hour/dow).
  2. M_exo_cex: 100% strictly exogenous off-Solana Binance SOL/USDT controls ONLY
     (epoch-aligned log USDT quote volume, absolute log close return, Parkinson intraday vol).
  3. M_exo_price_only: on-chain WSOL-USDC implied price vol & abs return ONLY (zero volume/density).
  4. M_no_swap_density: drops mechanical post-treatment mediator `log_swap_density` from M2.
  5. M2_full_original: original 5-control specification from v4 for side-by-side comparison.

Also logs the exact correlation of `log_swap_density` with SIMD-0525 slot-cut step count
and reports full Alpenglow (epoch 1064) failed-transaction & launch shifts across every tier.
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import datetime as dt
import glob
import gzip
import json
import math
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "causal"))
import hpc_3_simd_8k_steps as h3  # noqa: E402
import rq2_simd_market_controls_v4 as v4  # noqa: E402

E0, E1 = 964, 1084


def build_epoch_utc_dates(launch_dir: str) -> dict[int, list[str]]:
    ep_dates = C.defaultdict(list)
    for p in sorted(glob.glob(str(Path(launch_dir) / "*.json.gz"))):
        q = json.load(gzip.open(p, "rt"))
        e = int(q["epoch"])
        if not (E0 <= e <= E1):
            continue
        sl = [bt for _, bt, *_ in q["slots"] if bt]
        if sl:
            med_ts = statistics.median(sl)
            d_str = dt.datetime.fromtimestamp(med_ts, dt.timezone.utc).strftime("%Y-%m-%d")
            ep_dates[e].append(d_str)
    return ep_dates


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--turn-glob", required=True)
    ap.add_argument("--launch-dir", required=True)
    ap.add_argument("--confirm-events", type=Path, default=None)
    ap.add_argument("--binance-json", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    rows, drop, n_tf = h3.load_all(a.turn_glob, a.launch_dir)
    by = C.defaultdict(list)
    for r in rows:
        by[r["k"]].append(r)

    # Load frozen Binance SOL/USDT daily candles
    bn = json.loads(a.binance_json.read_text(encoding="utf-8"))
    by_date = {c["date"]: c for c in bn["candles"]}
    all_dates = sorted(by_date.keys())
    ep_dates = build_epoch_utc_dates(a.launch_dir)

    # Launches per cluster
    ep_l_sum = C.defaultdict(float)
    ep_l_cnt = C.defaultdict(int)
    for r in by["launch_s0"]:
        ep_l_sum[r["e"]] += r["w"]
        ep_l_cnt[r["e"]] += 1

    # Scan confirmatory parquets if provided (full 5-tier ladder); otherwise run M0 + 100% exogenous CEX
    ep_sw = C.defaultdict(int)
    ep_cl = C.defaultdict(int)
    ep_vol = C.defaultdict(float)
    ep_lpx = C.defaultdict(list)
    has_parquets = a.confirm_events is not None and a.confirm_events.exists()
    if has_parquets:
        parquets = []
        for split in ("dev", "holdout"):
            parquets.extend(sorted((a.confirm_events / split).glob("*.parquet")))
        with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
            for res in ex.map(v4.scan_market_cluster, [str(p) for p in parquets], chunksize=16):
                if res is None:
                    continue
                ep, n_sw, sol_v, med_lpx, _ = res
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
    prev_cex_close = None
    cex_matched_epochs = 0
    for ep in epochs_sorted:
        nc = max(1, ep_cl[ep])
        vol_per_cl = ep_vol[ep] / nc
        sw_per_slot = ep_sw[ep] / (48.0 * nc)
        l_per_cl = ep_l_sum[ep] / max(1, ep_l_cnt[ep])
        p_vol = float(np.std(ep_lpx[ep])) if len(ep_lpx[ep]) >= 3 else 0.0
        abs_ret = abs(ep_med_px[ep] - prev_px) if prev_px is not None else 0.0
        prev_px = ep_med_px[ep]

        # Match epoch UTC dates to Binance daily candles (100% off-Solana exogenous)
        ds = sorted(set(ep_dates.get(ep, [])))
        cs = [by_date[d] for d in ds if d in by_date]
        if not cs and ds:
            # Nearest date fallback
            target_d = ds[len(ds) // 2]
            nearest = min(all_dates, key=lambda x: abs((dt.date.fromisoformat(x) - dt.date.fromisoformat(target_d)).days))
            cs = [by_date[nearest]]
        if cs:
            cex_matched_epochs += 1
            cex_log_vol = float(np.mean([math.log1p(c["quote_vol_usdt"]) for c in cs]))
            cex_park = float(np.mean([
                math.sqrt(max(0.0, (math.log(c["high"] / max(1e-9, c["low"])) ** 2) / (4.0 * math.log(2.0))))
                for c in cs
            ]))
            c_close = float(np.mean([math.log(c["close"]) for c in cs]))
            cex_abs_ret = abs(c_close - prev_cex_close) if prev_cex_close is not None else 0.0
            prev_cex_close = c_close
        else:
            cex_log_vol = cex_park = cex_abs_ret = 0.0

        ep_ctrl[ep] = {
            "log_dex_vol_sol": math.log1p(vol_per_cl),
            "log_swap_density": math.log1p(sw_per_slot),
            "log_launches": math.log1p(l_per_cl),
            "sol_usdc_price_vol": p_vol,
            "sol_usdc_abs_ret": abs_ret,
            "cex_log_vol_usdt": cex_log_vol,
            "cex_parkinson_vol": cex_park,
            "cex_abs_ret": cex_abs_ret,
        }

    # Check mechanical correlation between slot-cut steps S_e and controls
    s_vec = np.array([sum(1 for st in h3.STEPS if ep >= st) for ep in epochs_sorted], float)
    cex_vol_vec = np.array([ep_ctrl[ep]["cex_log_vol_usdt"] for ep in epochs_sorted], float)
    corr_s_cex = float(np.corrcoef(s_vec, cex_vol_vec)[0, 1])

    specs = {
        "M0_baseline": v4.run_spec(by, ep_ctrl, []),
        "M_exo_cex_only": v4.run_spec(by, ep_ctrl, ["cex_log_vol_usdt", "cex_parkinson_vol", "cex_abs_ret"]),
    }
    corr_s_dens = None
    if has_parquets:
        dens_vec = np.array([ep_ctrl[ep]["log_swap_density"] for ep in epochs_sorted], float)
        corr_s_dens = round(float(np.corrcoef(s_vec, dens_vec)[0, 1]), 4)
        specs["M_exo_onchain_price_only"] = v4.run_spec(by, ep_ctrl, ["sol_usdc_price_vol", "sol_usdc_abs_ret"])
        specs["M_no_swap_density"] = v4.run_spec(by, ep_ctrl, ["log_dex_vol_sol", "log_launches", "sol_usdc_price_vol", "sol_usdc_abs_ret"])
        specs["M2_full_original"] = v4.run_spec(
            by, ep_ctrl,
            ["log_dex_vol_sol", "log_swap_density", "log_launches", "sol_usdc_price_vol", "sol_usdc_abs_ret"],
        )

    payload = {
        "version": "rq2-simd-exogenous-v5-20261231",
        "runtime_s": round(time.time() - t0, 1),
        "epochs_covered": len(epochs_sorted),
        "cex_matched_epochs": cex_matched_epochs,
        "mediator_diagnostics": {
            "corr_simd_steps_vs_log_swap_density": corr_s_dens,
            "corr_simd_steps_vs_cex_log_vol": round(corr_s_cex, 4),
        },
        "specs": specs,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"[SIMD-v5] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    for sp_name, sp_res in specs.items():
        f_lin = sp_res["failed_share"]["linear_step_50ms"]
        p_lin = sp_res["priority_share"]["linear_step_50ms"]
        a_f = sp_res["failed_share"]["separate_steps"]["alpenglow_1064"]
        a_l = sp_res["launch_s0"]["separate_steps"]["alpenglow_1064"]
        print(
            f"  {sp_name:26s} | Fail/50ms={f_lin['est']*100:+.2f}pp (Holm p={f_lin['p_holm']:.4f}) "
            f"| Prio/50ms={p_lin['est']*100:+.2f}pp (p={p_lin['p']:.4f}, Holm={p_lin['p_holm']:.4f}) "
            f"| Alp_Fail={a_f['est']*100:+.2f}pp (Holm={a_f['p_holm']:.4f}) "
            f"| Alp_Launch={a_l['est']*100:+.2f}pp (Holm={a_l['p_holm']:.4f})",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
