#!/usr/bin/env python3
"""HPC-3 (REV-07): Full 8,000-cluster confirmatory SIMD-0525 separate-step indicators
(epochs 1020, 1024, 1037, 1053) + Alpenglow (1064) across ALL 5 outcomes:
  log10_fee, priority_share, failed_share, launch_s0, launch_1s.

Reads the exact extracted confirmatory turn_fees CSV(s) and launch_dir/*.json.gz
on HPC (/datastore/dungtrt/solmev_exp_20261215/) and reports:
1. Replicated linear 50-ms step & Alpenglow estimates (matching Table VII).
2. Separate incremental step indicators I[e>=1020], I[e>=1024], I[e>=1037], I[e>=1053]
   plus Alpenglow I[e>=1064], with CR1 epoch-clustered SEs, 95% CIs, raw & Holm p-values,
   and joint F/Wald test for non-linearity across the 4 steps.
3. Weighted regime means across all 6 regimes (400ms, 350ms, 300ms, 250ms, 200ms pre-Alp, 200ms Alp).

Usage:
    python hpc_3_simd_8k_steps.py --turn-glob "/datastore/dungtrt/solmev_exp_20261215/rq2c_turn_*.csv" \
                                  --launch-dir /datastore/dungtrt/solmev_exp_20261215/rq2c \
                                  --out /datastore/dungtrt/solmev_v2_hpc/hpc3_simd_8k_steps.json
"""

from __future__ import annotations

import argparse
import collections as C
import csv
import datetime as dt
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
STEPS = (1020, 1024, 1037, 1053)
ALP = 1064
OUTS = ["log10_fee", "priority_share", "failed_share", "launch_s0", "launch_1s"]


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
        q = json.load(gzip.open(p, "rt"))
        e = q["epoch"]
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
        h = dt.datetime.fromtimestamp(t, dt.timezone.utc)
        base = {"g": g, "e": e, "hour": h.hour, "wd": h.weekday()}
        if g in F:
            ok, sl10, fs, bad = F[g]
            if ok:
                rows.append({**base, "k": "log10_fee", "y": sl10 / ok, "w": ok})
            if ok and fs:
                rows.append({**base, "k": "priority_share", "y": 1.0 - 5000.0 * ok / fs, "w": ok})
            if ok + bad:
                rows.append({**base, "k": "failed_share", "y": bad / (ok + bad), "w": ok + bad})
        a, b, n = Ln[g]
        if n:
            rows.append({**base, "k": "launch_s0", "y": a / n, "w": n})
            rows.append({**base, "k": "launch_1s", "y": b / n, "w": n})
    return rows, dict(drop), len(turn_files)


def wls_cr1(X: np.ndarray, y: np.ndarray, w: np.ndarray, g: np.ndarray):
    A = X.T @ (X * w[:, None])
    Ai = np.linalg.pinv(A)
    b = Ai @ (X.T @ (w * y))
    u = w * (y - X @ b)
    G = np.unique(g)
    M = np.zeros_like(A)
    for k in G:
        s = X[g == k].T @ u[g == k]
        M += np.outer(s, s)
    n, p = X.shape
    c = (len(G) / max(1, len(G) - 1)) * ((n - 1) / max(1, n - p))
    V = c * Ai @ M @ Ai
    return b, V, len(G)


def holm(ps: list[float]) -> list[float]:
    o = sorted(range(len(ps)), key=lambda i: ps[i])
    out = [0.0] * len(ps)
    m = 0.0
    for r, i in enumerate(o):
        m = max(m, min(1.0, (len(ps) - r) * ps[i]))
        out[i] = m
    return out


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--turn-glob", required=True)
    ap.add_argument("--launch-dir", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    rows, drop, n_tf = load_all(a.turn_glob, a.launch_dir)
    by = C.defaultdict(list)
    for r in rows:
        by[r["k"]].append(r)

    out = {
        "version": "hpc3-simd-8k-separate-steps-v2",
        "turn_files": n_tf,
        "dropped": drop,
        "outcomes": {},
    }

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

        # 1. Linear step model (replication of Table VII)
        X_lin = np.column_stack([np.ones(len(D)), t, t * t, sum((e >= s).astype(float) for s in STEPS), (e >= ALP).astype(float)] + cal)
        b_lin, V_lin, G = wls_cr1(X_lin, y, w, g)
        q = stats.t.ppf(0.975, G - 1)

        def fmt(b_arr, V_arr, j):
            est = float(b_arr[j])
            se = math.sqrt(max(0.0, float(V_arr[j, j])))
            pv = float(2 * stats.t.sf(abs(est / se), G - 1)) if se > 0 else 1.0
            return {"est": round(est, 5), "se": round(se, 5), "ci95": [round(est - q * se, 5), round(est + q * se, 5)], "p": round(pv, 5)}

        # 2. Separate incremental step indicators (I[e>=1020], I[e>=1024], I[e>=1037], I[e>=1053], I[e>=1064])
        X_sep = np.column_stack(
            [np.ones(len(D)), t, t * t]
            + [(e >= s).astype(float) for s in STEPS]
            + [(e >= ALP).astype(float)]
            + cal
        )
        b_sep, V_sep, _ = wls_cr1(X_sep, y, w, g)
        # Joint Wald test of H0: b_1020 = b_1024 = b_1037 = b_1053 (3 linear contrasts)
        R_mat = np.array([[1, -1, 0, 0], [0, 1, -1, 0], [0, 0, 1, -1]], float)
        b_steps = b_sep[3:7]
        V_steps = V_sep[3:7, 3:7]
        diff = R_mat @ b_steps
        V_diff = R_mat @ V_steps @ R_mat.T
        wald_eq = float(diff.T @ np.linalg.pinv(V_diff) @ diff)
        p_eq = float(stats.chi2.sf(wald_eq, 3))

        # Regime weighted means
        reg = {}
        for rk in ("400ms_pre1020", "350ms_1020_1023", "300ms_1024_1036", "250ms_1037_1052", "200ms_1053_1063", "200ms_alpenglow_1064+"):
            sub = [r for r in D if regime_of(r["e"]) == rk]
            if sub:
                sw = sum(r["w"] for r in sub)
                reg[rk] = {"clusters": len(sub), "wmean": round(sum(r["y"] * r["w"] for r in sub) / sw, 5)}

        out["outcomes"][k] = {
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
            "regime_weighted_means": reg,
        }

    # Holm across the 5 outcomes for linear step, alpenglow, and each separate step
    for key in ("linear_step_50ms", "linear_alpenglow"):
        hs = holm([out["outcomes"][k][key]["p"] for k in OUTS])
        for k, hp in zip(OUTS, hs):
            out["outcomes"][k][key]["p_holm"] = round(hp, 5)
    for sk in ("step_1020_350ms", "step_1024_300ms", "step_1037_250ms", "step_1053_200ms", "alpenglow_1064"):
        hs = holm([out["outcomes"][k]["separate_steps"][sk]["p"] for k in OUTS])
        for k, hp in zip(OUTS, hs):
            out["outcomes"][k]["separate_steps"][sk]["p_holm"] = round(hp, 5)

    out["runtime_s"] = round(time.time() - t0, 1)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[HPC-3] Saved {a.out} in {out['runtime_s']}s", flush=True)
    for k in OUTS:
        s = out["outcomes"][k]["separate_steps"]
        print(
            f"  {k:14s} | 1020:{s['step_1020_350ms']['est']:+.4f}(p={s['step_1020_350ms']['p']:.3f}) "
            f"1024:{s['step_1024_300ms']['est']:+.4f}(p={s['step_1024_300ms']['p']:.3f}) "
            f"1037:{s['step_1037_250ms']['est']:+.4f}(p={s['step_1037_250ms']['p']:.3f}) "
            f"1053:{s['step_1053_200ms']['est']:+.4f}(p={s['step_1053_200ms']['p']:.3f}) "
            f"alp:{s['alpenglow_1064']['est']:+.4f}(p={s['alpenglow_1064']['p']:.3f})",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
