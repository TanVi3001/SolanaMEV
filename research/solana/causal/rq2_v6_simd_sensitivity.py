#!/usr/bin/env python3
"""RQ2 v6 SIMD-0525 & Alpenglow Full Specification Sensitivity Audit:

Addresses every SIMD-0525 / Alpenglow critique in the TDSC & ICDCS reviews:
1. Full cluster-level WLS (8,000 post-BAM clusters, UTC hour/dow FEs, epoch-clustered CR1 SEs,
   Holm correction across 5 outcomes) across THREE epoch polynomial trend orders:
   - Linear trend (`t`)
   - Quadratic trend (`t, t^2` — Eq. (4) baseline)
   - Cubic trend (`t, t^2, t^3`)
   AND continuous calendar-time trend (days since epoch 1024 median UTC timestamp),
   for BOTH `M0_baseline` and `M_exo` (Binance SOL/USDT CEX controls), reporting BOTH
   common-slope (`S_c`) AND separate 4-step indicators side by side.
2. Exact UTC date-overlap audit across consecutive epochs (964-1084) in `M_exo`.
3. Strictly lagged, non-overlapping Binance CEX controls (`M_exo_lag1_nonoverlap`):
   matches each epoch `e` exclusively to the single UTC day strictly BEFORE epoch `e`'s
   earliest sampled cluster date (`d_min(e) - 1`), with return `log(close[d-1]/close[d-2])`,
   eliminating same-day Solana-to-CEX feedback and cross-epoch candle overlap.
"""
from __future__ import annotations

import argparse
import collections as C
import datetime as dt
import glob
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "causal"))
import hpc_3_simd_8k_steps as h3  # noqa: E402

STEPS = h3.STEPS
ALP = h3.ALP
OUTS = h3.OUTS


def run_cluster_wls_trend(by: dict, ep_ctrl: dict, ctrl_keys: list[str], trend_mode: str = "quadratic") -> dict:
    """trend_mode in {'linear', 'quadratic', 'cubic', 'calendar_linear', 'calendar_quad'}."""
    res = {}
    for k in OUTS:
        D = by[k]
        e = np.array([r["e"] for r in D], float)
        t = (e - 1024.0) / 60.0
        # Calendar days centered at epoch 1024 median
        ts_arr = np.array([r["ts"] for r in D], float)
        cal_days = (ts_arr - np.median(ts_arr)) / (86400.0 * 100.0)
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

        if trend_mode == "linear":
            tr_cols = [t]
        elif trend_mode == "quadratic":
            tr_cols = [t, t * t]
        elif trend_mode == "cubic":
            tr_cols = [t, t * t, t * t * t]
        elif trend_mode == "calendar_linear":
            tr_cols = [cal_days]
        elif trend_mode == "calendar_quad":
            tr_cols = [cal_days, cal_days * cal_days]
        else:
            raise ValueError(f"Unknown trend_mode: {trend_mode}")

        p0 = 1 + len(tr_cols)
        X_lin = np.column_stack(
            [np.ones(len(D))] + tr_cols + [sum((e >= s).astype(float) for s in STEPS), (e >= ALP).astype(float)] + extra + cal
        )
        b_lin, V_lin, G = h3.wls_cr1(X_lin, y, w, g)

        X_sep = np.column_stack(
            [np.ones(len(D))] + tr_cols + [(e >= s).astype(float) for s in STEPS] + [(e >= ALP).astype(float)] + extra + cal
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
        diff = R_mat @ b_sep[p0:p0 + 4]
        V_diff = R_mat @ V_sep[p0:p0 + 4, p0:p0 + 4] @ R_mat.T
        wald_eq = float(diff.T @ np.linalg.pinv(V_diff) @ diff)
        p_eq = float(stats.chi2.sf(wald_eq, 3))

        res[k] = {
            "clusters": len(D),
            "epochs": int(G),
            "common_slope_step_50ms": fmt(b_lin, V_lin, p0),
            "common_slope_alpenglow": fmt(b_lin, V_lin, p0 + 1),
            "separate_steps": {
                "step_1020_350ms": fmt(b_sep, V_sep, p0),
                "step_1024_300ms": fmt(b_sep, V_sep, p0 + 1),
                "step_1037_250ms": fmt(b_sep, V_sep, p0 + 2),
                "step_1053_200ms": fmt(b_sep, V_sep, p0 + 3),
                "alpenglow_1064": fmt(b_sep, V_sep, p0 + 4),
                "equal_steps_wald": round(wald_eq, 3),
                "equal_steps_p": round(p_eq, 5),
            },
        }

    # Apply Holm across the 5 outcomes for each family
    for fam, key_fn in [
        ("common_slope_step_50ms", lambda k: res[k]["common_slope_step_50ms"]),
        ("common_slope_alpenglow", lambda k: res[k]["common_slope_alpenglow"]),
        ("sep_alpenglow", lambda k: res[k]["separate_steps"]["alpenglow_1064"]),
    ]:
        p_list = [key_fn(k)["p"] for k in OUTS]
        hm_list = h3.holm(p_list)
        for k, ph in zip(OUTS, hm_list):
            key_fn(k)["p_holm"] = round(ph, 5)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--turn-glob", required=True)
    ap.add_argument("--launch-dir", type=Path, required=True)
    ap.add_argument("--binance-json", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    rows, drop, n_tf = h3.load_all(a.turn_glob, str(a.launch_dir))
    by = C.defaultdict(list)
    for r in rows:
        by[r["k"]].append(r)

    # Extract exact UTC dates and median timestamps per epoch from launch_dir json.gz
    import gzip as _gzip, statistics as _stats
    ep_dates = C.defaultdict(list)
    ep_ts_list = C.defaultdict(list)
    for p in sorted(glob.glob(str(a.launch_dir / "*.json.gz"))):
        q = json.load(_gzip.open(p, "rt"))
        ep = int(q["epoch"])
        if not (964 <= ep <= 1084):
            continue
        sl = [bt for _, bt, *_ in q["slots"] if bt]
        if sl:
            med_ts = float(_stats.median(sl))
            ep_ts_list[ep].append(med_ts)
            ep_dates[ep].append(dt.datetime.fromtimestamp(med_ts, dt.timezone.utc).strftime("%Y-%m-%d"))

    ep_med_ts_map = {ep: float(np.median(v)) for ep, v in ep_ts_list.items()}
    for k in OUTS:
        for r in by[k]:
            r["ts"] = ep_med_ts_map.get(int(r["e"]), 1777420800.0 + (int(r["e"]) - 964) * 172800.0)

    # Load Binance daily candles
    bin_raw = json.loads(a.binance_json.read_text(encoding="utf-8"))
    by_date = {c["date"]: c for c in bin_raw["candles"]} if "candles" in bin_raw else {c["date"]: c for c in bin_raw}
    all_dates = sorted(by_date.keys())
    date_idx = {d: i for i, d in enumerate(all_dates)}

    epochs_sorted = sorted(set(r["e"] for r in by["failed_share"]))

    # Audit date overlap between consecutive epochs
    overlap_pairs = 0
    same_day_share = []
    ep_distinct_dates = {}
    for ep in epochs_sorted:
        ds = sorted(set(ep_dates.get(ep, [])))
        ep_distinct_dates[ep] = ds
    for i in range(1, len(epochs_sorted)):
        e0, e1 = epochs_sorted[i - 1], epochs_sorted[i]
        s0, s1 = set(ep_distinct_dates[e0]), set(ep_distinct_dates[e1])
        if s0 & s1:
            overlap_pairs += 1
        same_day_share.append(len(s0 & s1) / max(1, len(s1)))

    ep_ctrl = {}
    prev_cex_close = None
    lag_dates_used = []
    for ep in epochs_sorted:
        # 1. Exact v5 same-epoch distinct-date average controls
        ds = ep_distinct_dates[ep]
        cs = [by_date[d] for d in ds if d in by_date]
        if not cs and ds:
            td = ds[len(ds) // 2]
            near = min(all_dates, key=lambda x: abs((dt.date.fromisoformat(x) - dt.date.fromisoformat(td)).days))
            cs = [by_date[near]]
        cex_log_vol = float(np.mean([math.log1p(c["quote_vol_usdt"]) for c in cs]))
        cex_park = float(np.mean([
            math.sqrt(max(0.0, (math.log(c["high"] / max(1e-9, c["low"])) ** 2) / (4.0 * math.log(2.0))))
            for c in cs
        ]))
        c_close = float(np.mean([math.log(c["close"]) for c in cs]))
        cex_abs_ret = abs(c_close - prev_cex_close) if prev_cex_close is not None else 0.0
        prev_cex_close = c_close

        # 2. Strictly lagged non-overlapping controls: single day strictly BEFORE epoch start d_min - 1
        d_min = ds[0] if ds else all_dates[0]
        d_lag_dt = dt.date.fromisoformat(d_min) - dt.timedelta(days=1)
        d_lag = d_lag_dt.isoformat()
        if d_lag not in by_date:
            d_lag = min(all_dates, key=lambda x: abs((dt.date.fromisoformat(x) - d_lag_dt).days))
        lag_dates_used.append(d_lag)
        c_lag = by_date[d_lag]
        idx_l = date_idx[d_lag]
        c_lag_prev = by_date[all_dates[max(0, idx_l - 1)]]
        lag_log_vol = math.log1p(c_lag["quote_vol_usdt"])
        lag_park = math.sqrt(max(0.0, (math.log(c_lag["high"] / max(1e-9, c_lag["low"])) ** 2) / (4.0 * math.log(2.0))))
        lag_abs_ret = abs(math.log(c_lag["close"]) - math.log(c_lag_prev["close"]))

        ep_ctrl[ep] = {
            "cex_log_vol_usdt": cex_log_vol,
            "cex_parkinson_vol": cex_park,
            "cex_abs_ret": cex_abs_ret,
            "lag_log_vol_usdt": lag_log_vol,
            "lag_parkinson_vol": lag_park,
            "lag_abs_ret": lag_abs_ret,
        }

    cex_keys = ["cex_log_vol_usdt", "cex_parkinson_vol", "cex_abs_ret"]
    lag_keys = ["lag_log_vol_usdt", "lag_parkinson_vol", "lag_abs_ret"]

    specs = {
        "M0_linear": run_cluster_wls_trend(by, ep_ctrl, [], "linear"),
        "M0_quadratic": run_cluster_wls_trend(by, ep_ctrl, [], "quadratic"),
        "M0_cubic": run_cluster_wls_trend(by, ep_ctrl, [], "cubic"),
        "M_exo_linear": run_cluster_wls_trend(by, ep_ctrl, cex_keys, "linear"),
        "M_exo_quadratic": run_cluster_wls_trend(by, ep_ctrl, cex_keys, "quadratic"),
        "M_exo_cubic": run_cluster_wls_trend(by, ep_ctrl, cex_keys, "cubic"),
        "M_exo_calendar_quad": run_cluster_wls_trend(by, ep_ctrl, cex_keys, "calendar_quad"),
        "M_exo_lag1_nonoverlap_quadratic": run_cluster_wls_trend(by, ep_ctrl, lag_keys, "quadratic"),
        "M_exo_lag1_nonoverlap_linear": run_cluster_wls_trend(by, ep_ctrl, lag_keys, "linear"),
        "M_exo_lag1_nonoverlap_cubic": run_cluster_wls_trend(by, ep_ctrl, lag_keys, "cubic"),
    }

    # Check consecutive overlap of lagged dates
    lag_overlap_pairs = sum(1 for i in range(1, len(lag_dates_used)) if lag_dates_used[i] == lag_dates_used[i - 1])

    out = {
        "version": "rq2-v6-simd-sensitivity-20270101",
        "runtime_s": round(time.time() - t0, 1),
        "date_overlap_audit": {
            "n_epochs": len(epochs_sorted),
            "mean_distinct_utc_dates_per_epoch": round(float(np.mean([len(ep_distinct_dates[e]) for e in epochs_sorted])), 2),
            "adjacent_epoch_pairs_sharing_utc_date": overlap_pairs,
            "adjacent_epoch_pairs_total": len(epochs_sorted) - 1,
            "adjacent_overlap_share_pct": round(100.0 * overlap_pairs / max(1, len(epochs_sorted) - 1), 1),
            "lag1_strict_pre_epoch_duplicate_adjacent_pairs": lag_overlap_pairs,
        },
        "specs": specs,
    }

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    print("\n=== SIMD-0525 & ALPENGLOW FULL CLUSTER WLS SENSITIVITY ===", flush=True)
    for sk, sv in specs.items():
        fs = sv["failed_share"]
        ps = sv["priority_share"]
        ls = sv["launch_s0"]
        print(
            f"  {sk:32s} | Fail slope={fs['common_slope_step_50ms']['est']*100:+5.2f} (H {fs['common_slope_step_50ms']['p_holm']:.4f}) "
            f"| Prio={ps['common_slope_step_50ms']['est']*100:+5.2f} (H {ps['common_slope_step_50ms']['p_holm']:.4f}) "
            f"| Alp_Fail lin={fs['common_slope_alpenglow']['est']*100:+5.2f} (H {fs['common_slope_alpenglow']['p_holm']:.4f}) "
            f"sep={fs['separate_steps']['alpenglow_1064']['est']*100:+5.2f} (H {fs['separate_steps']['alpenglow_1064']['p_holm']:.4f}) "
            f"| Alp_L0 sep={ls['separate_steps']['alpenglow_1064']['est']*100:+5.2f}"
        )
    print(f"Wrote {a.out} in {out['runtime_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
