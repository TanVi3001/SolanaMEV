#!/usr/bin/env python3
"""Wave 2 (REV-07): Multi-signature priority_share audit & SIMD-0525 step-by-step indicator check.

1. Multi-signature priority_share verification:
   Scans real raw Solana block .json.gz files across epochs (741, 835, 911, 1000, 1019, 1020, 1064)
   to measure exact numRequiredSignatures distribution for successful non-vote transactions and
   compute exact priority-fee share vs. the 1-signature upper bound (1 - 5000*n_ok / sum(fee)).
2. SIMD-0525 separate step-indicator WLS (epochs 1020, 1024, 1037, 1053):
   Fits separate incremental step dummies on the local 596-cluster rq2_pilot tierB dataset
   (covering epochs 964-1072 across all four SIMD-0525 transitions) to test whether fee and
   failure reductions accumulate across steps rather than coming from a single regime shift.

Usage:
    python rq2_simd_v2_audit.py out.json
"""

from __future__ import annotations

import collections as C
import csv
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
from scipy import stats

REPO = Path(__file__).resolve().parents[3]
RAW_ROOT = REPO / "research" / "solana" / "data" / "raw"
PILOT_TURN = REPO / "research" / "solana" / "data" / "derived" / "rq2_pilot" / "tierB_turn.csv"
PILOT_LAUNCH_DIR = REPO / "research" / "solana" / "data" / "derived" / "rq2_pilot" / "tierB"
VOTE_PROGRAM = "Vote111111111111111111111111111111111111111"


def audit_multisig_priority_share() -> dict:
    """Scan local raw Solana block .json.gz files for exact numRequiredSignatures."""
    by_ep = C.defaultdict(
        lambda: {
            "blocks": 0,
            "ok_tx": 0,
            "multisig_tx": 0,
            "sig_sum": 0,
            "fee_sum": 0,
            "sig_hist": C.Counter(),
        }
    )
    block_files = sorted(RAW_ROOT.rglob("blocks/slot-*.json.gz"))
    for p in block_files:
        ep_part = [x for x in p.parts if x.startswith("epoch=")][0]
        ep = int(ep_part.split("=")[1])
        try:
            raw = json.loads(gzip.open(p, "rt", encoding="utf-8").read())
            blk = raw.get("result") if isinstance(raw, dict) and "result" in raw else raw
        except Exception:
            continue
        if not isinstance(blk, dict):
            continue
        txs = blk.get("transactions") or []
        st = by_ep[ep]
        st["blocks"] += 1
        for tx in txs:
            meta = tx.get("meta") or {}
            if meta.get("err") is not None:
                continue
            msg = (tx.get("transaction") or {}).get("message") or {}
            # Skip pure vote transactions to match DEX/non-vote transaction population
            akeys = msg.get("accountKeys") or []
            key_strs = [k if isinstance(k, str) else k.get("pubkey", "") for k in akeys]
            if VOTE_PROGRAM in key_strs and len(key_strs) <= 6:
                continue
            hdr = msg.get("header") or {}
            nsig = int(hdr.get("numRequiredSignatures") or len((tx.get("transaction") or {}).get("signatures") or [1]))
            fee = int(meta.get("fee") or 0)
            if fee <= 0:
                continue
            st["ok_tx"] += 1
            if nsig > 1:
                st["multisig_tx"] += 1
            st["sig_sum"] += nsig
            st["fee_sum"] += fee
            st["sig_hist"][min(nsig, 5)] += 1

    out_ep = {}
    tot_blk = tot_ok = tot_ms = tot_sig = tot_fee = 0
    for ep in sorted(by_ep.keys()):
        st = by_ep[ep]
        if st["ok_tx"] == 0 or st["fee_sum"] == 0:
            continue
        tot_blk += st["blocks"]
        tot_ok += st["ok_tx"]
        tot_ms += st["multisig_tx"]
        tot_sig += st["sig_sum"]
        tot_fee += st["fee_sum"]
        ub = 1.0 - 5000.0 * st["ok_tx"] / st["fee_sum"]
        exact = 1.0 - 5000.0 * st["sig_sum"] / st["fee_sum"]
        out_ep[str(ep)] = {
            "blocks": st["blocks"],
            "ok_nonvote_tx": st["ok_tx"],
            "multisig_pct": round(100.0 * st["multisig_tx"] / st["ok_tx"], 2),
            "mean_sigs": round(st["sig_sum"] / st["ok_tx"], 4),
            "priority_share_upper_bound": round(ub, 5),
            "priority_share_exact": round(exact, 5),
            "inflation_pp": round(100.0 * (ub - exact), 3),
        }

    ub_all = 1.0 - 5000.0 * tot_ok / tot_fee if tot_fee else 0.0
    ex_all = 1.0 - 5000.0 * tot_sig / tot_fee if tot_fee else 0.0
    return {
        "total_blocks": tot_blk,
        "total_ok_nonvote_tx": tot_ok,
        "multisig_pct": round(100.0 * tot_ms / max(1, tot_ok), 2),
        "mean_sigs": round(tot_sig / max(1, tot_ok), 4),
        "priority_share_upper_bound": round(ub_all, 5),
        "priority_share_exact": round(ex_all, 5),
        "inflation_pp": round(100.0 * (ub_all - ex_all), 3),
        "by_epoch": out_ep,
    }


def wls_cluster_cr1(X: np.ndarray, y: np.ndarray, w: np.ndarray, g: np.ndarray):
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
    c = len(G) / max(1, len(G) - 1) * (n - 1) / max(1, n - p)
    V = c * Ai @ M @ Ai
    return b, V, len(G)


def audit_simd_separate_steps() -> dict:
    """Fit separate incremental step dummies (1020, 1024, 1037, 1053) on local tierB pilot (964-1072)."""
    E0, E1 = 964, 1084
    F = C.defaultdict(lambda: [0, 0.0, 0, 0])
    for r in csv.DictReader(open(PILOT_TURN, encoding="utf-8")):
        e = int(r["epoch"])
        if not (E0 <= e <= E1):
            continue
        g = r["range"].replace("range=", "")
        x = F[g]
        x[0] += int(r["ok"])
        x[1] += float(r["sum_log10_fee"])
        x[2] += int(r["fee_sum"])
        x[3] += int(r["failed"])

    T = {}
    for p in glob.glob(str(PILOT_LAUNCH_DIR / "*.json.gz")):
        q = json.loads(gzip.open(p, "rt", encoding="utf-8").read())
        e = q["epoch"]
        if not (E0 <= e <= E1):
            continue
        g = q["range"].replace("range=", "")
        sl = sorted((s, bt) for s, bt, *_ in q["slots"] if bt)
        if len(sl) < 2:
            continue
        T[g] = (statistics.median(bt for _, bt in sl), e)

    by = C.defaultdict(list)
    for g, (t_med, e) in T.items():
        if g not in F:
            continue
        ok, sl10, fs, bad = F[g]
        h = dt.datetime.fromtimestamp(t_med, dt.timezone.utc)
        base = {"g": g, "e": e, "hour": h.hour, "wd": h.weekday()}
        if ok and fs:
            by["priority_share"].append({**base, "y": 1.0 - 5000.0 * ok / fs, "w": ok})
        if ok + bad:
            by["failed_share"].append({**base, "y": bad / (ok + bad), "w": ok + bad})
        if ok:
            by["log10_fee"].append({**base, "y": sl10 / ok, "w": ok})

    out = {"scope": "local tierB pilot clusters (epochs 964-1072)", "outcomes": {}}
    steps = (1020, 1024, 1037, 1053)
    for k in ("priority_share", "failed_share", "log10_fee"):
        D = by[k]
        e = np.array([r["e"] for r in D], float)
        t = (e - 1024.0) / 60.0
        y = np.array([r["y"] for r in D], float)
        w = np.array([r["w"] for r in D], float)
        g_arr = np.array([r["e"] for r in D], int)

        # (A) Linear S_c specification
        cols_lin = [np.ones(len(D)), t, t * t, sum((e >= s).astype(float) for s in steps), (e >= 1064).astype(float)]
        for hcol in range(1, 24):
            cols_lin.append(np.array([r["hour"] == hcol for r in D], float))
        for dcol in range(1, 7):
            cols_lin.append(np.array([r["wd"] == dcol for r in D], float))
        X_lin = np.column_stack(cols_lin)
        keep_l = X_lin.any(axis=0)
        keep_l[:5] = True
        b_l, V_l, G = wls_cluster_cr1(X_lin[:, keep_l], y, w, g_arr)
        se_l = math.sqrt(max(0.0, V_l[3, 3]))
        q = stats.t.ppf(0.975, max(1, G - 1))

        # (B) Separate 4 step dummies: I[e>=1020], I[e>=1024], I[e>=1037], I[e>=1053] + Alpenglow I[e>=1064]
        cols_sep = [np.ones(len(D)), t, t * t]
        for s in steps:
            cols_sep.append((e >= s).astype(float))
        cols_sep.append((e >= 1064).astype(float))
        for hcol in range(1, 24):
            cols_sep.append(np.array([r["hour"] == hcol for r in D], float))
        for dcol in range(1, 7):
            cols_sep.append(np.array([r["wd"] == dcol for r in D], float))
        X_sep = np.column_stack(cols_sep)
        keep_s = X_sep.any(axis=0)
        keep_s[:8] = True
        b_s, V_s, G = wls_cluster_cr1(X_sep[:, keep_s], y, w, g_arr)

        # Regime-level weighted means across the 5 slot-time regimes (400, 350, 300, 250, 200ms pre-Alp)
        regimes = [
            ("400ms_pre1020", 964, 1019),
            ("350ms_1020_1023", 1020, 1023),
            ("300ms_1024_1036", 1024, 1036),
            ("250ms_1037_1052", 1037, 1052),
            ("200ms_1053_1063", 1053, 1063),
            ("200ms_alpenglow_1064+", 1064, 1084),
        ]
        reg_means = {}
        for rname, r0, r1 in regimes:
            sub = [r for r in D if r0 <= r["e"] <= r1]
            if sub:
                sw = sum(r["w"] for r in sub)
                reg_means[rname] = {"clusters": len(sub), "wmean": round(sum(r["y"] * r["w"] for r in sub) / sw, 5)}

        step_ests = {}
        for idx, s in enumerate(steps):
            j = 3 + idx
            se_j = math.sqrt(max(0.0, V_s[j, j]))
            tv = b_s[j] / se_j if se_j > 0 else 0.0
            step_ests[f"step_{s}"] = {
                "est": round(float(b_s[j]), 5),
                "se": round(se_j, 5),
                "ci95": [round(float(b_s[j] - q * se_j), 5), round(float(b_s[j] + q * se_j), 5)],
                "p": round(float(2 * stats.t.sf(abs(tv), max(1, G - 1))), 4),
            }

        out["outcomes"][k] = {
            "clusters": len(D),
            "epochs": G,
            "linear_step_50ms": {
                "est": round(float(b_l[3]), 5),
                "se": round(se_l, 5),
                "ci95": [round(float(b_l[3] - q * se_l), 5), round(float(b_l[3] + q * se_l), 5)],
                "p": round(float(2 * stats.t.sf(abs(b_l[3] / se_l), max(1, G - 1))), 4) if se_l > 0 else 1.0,
            },
            "separate_steps": step_ests,
            "regime_weighted_means": reg_means,
        }
    return out


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print("Usage: python rq2_simd_v2_audit.py <out.json>")
        raise SystemExit(0 if len(sys.argv) >= 2 else 1)
    t0 = time.time()
    out_path = Path(sys.argv[1])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ms = audit_multisig_priority_share()
    print("Multisig audit:", {k: v for k, v in ms.items() if k != "by_epoch"})
    simd = audit_simd_separate_steps()
    for k, v in simd["outcomes"].items():
        print(f"SIMD {k}: lin={v['linear_step_50ms']['est']} | steps={ {s: d['est'] for s, d in v['separate_steps'].items()} }")
        print(f"   regimes: { {r: d['wmean'] for r, d in v['regime_weighted_means'].items()} }")
    res = {"runtime_s": round(time.time() - t0, 1), "multisig_priority_share": ms, "simd_separate_steps_pilot": simd}
    out_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"Saved {out_path}")


if __name__ == "__main__":
    main()
