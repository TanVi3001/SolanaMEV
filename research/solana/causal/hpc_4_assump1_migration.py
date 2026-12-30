#!/usr/bin/env python3
"""HPC-4 (REV-05 Assumption 1 Expanded Balance & REV-04/06 Late-Epoch Migration Audit).

Part 1 — Expanded Assumption 1 Balance Test on ALL 10,000 confirmatory clusters (epochs 964-1084):
  Joins per-cluster swap Parquets with leader turns and BAM status to test balance between BAM and
  non-BAM leaders (with epoch FE + UTC hour-of-day FE + leader-clustered CR1 SEs) across:
    (a) Total, Retail-only (single-leg, trader==fee_payer, <=5 swaps/cluster), and Bot-proxy swaps/turn
    (b) Trade size: mean log1p(SOL), median log1p(SOL), SOL-side share
    (c) Pool distribution: distinct pools/turn, pool HHI concentration, top DEX product shares
    (d) Time-of-day balance: BAM share across 6 four-hour UTC bins (chi-square homogeneity test)

Part 2 — Early (741-919) vs. Confirmatory (940-1084) Signal-Collapse & Migration Diagnosis:
  Directly measures rates (per 100k swaps) across early (2,000 clusters) vs. confirmatory (10,000 clusters) of:
    - strict single-wallet same-slot adjacent (our main class)
    - multi-wallet same-slot adjacent bracketing (Heimbach et al. [7] style)
    - signer-changing / multi-split wide-span bracketing (Liu et al. [8] style: trader_A != trader_B
      sharing same fee_payer OR split-leg opposite round trip within 0-2 slots)
    - separate-fee-payer share and multi-leg CPI share (ecosystem bot-infrastructure shift).

Usage:
    python hpc_4_assump1_migration.py \
      --confirm-events /datastore/dungtrt/solanamev_rq2c/events \
      --early-events /datastore/dungtrt/solanamev_early/events \
      --panel /datastore/dungtrt/solanamev_rq2c/panel_confirm.csv \
      --bam /datastore/dungtrt/solanamev_rq2c/leader_epoch_bam_rq2c.csv.gz \
      --launch-dir /datastore/dungtrt/solmev_exp_20261215/rq2c \
      --workers 16 \
      --out /datastore/dungtrt/solmev_v2_hpc/hpc4_assump1_migration.json
"""

from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import csv
import datetime as dt
import gzip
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
import rq2_confirm_analysis as rq2  # noqa: E402

WSOL = "So11111111111111111111111111111111111111112"


def cluster_ols_fe(y: np.ndarray, d: np.ndarray, strata: np.ndarray, leaders: np.ndarray) -> dict:
    """Within-stratum (epoch or epoch x hour_bin) demeaned OLS of y on D with leader-clustered CR1 SE."""
    uniq = np.unique(strata)
    y_dm = np.empty_like(y, dtype=float)
    d_dm = np.empty_like(d, dtype=float)
    for st in uniq:
        m = strata == st
        y_dm[m] = y[m] - y[m].mean()
        d_dm[m] = d[m] - d[m].mean()
    denom = float(np.dot(d_dm, d_dm))
    if denom <= 1e-12:
        return {"beta": 0.0, "se": 0.0, "p": 1.0, "n": int(len(y)), "leaders": 0}
    beta = float(np.dot(d_dm, y_dm) / denom)
    resid = y_dm - beta * d_dm
    scores = C.defaultdict(float)
    for l_id, xv, rv in zip(leaders, d_dm, resid):
        scores[l_id] += xv * rv
    G = len(scores)
    n = len(y)
    k_fe = len(uniq) + 1
    meat = sum(v * v for v in scores.values())
    dfc = (G / max(1, G - 1)) * ((n - 1) / max(1, n - k_fe))
    se = math.sqrt(max(0.0, dfc * meat / (denom * denom)))
    t_stat = beta / se if se > 0 else 0.0
    p_val = float(2 * stats.t.sf(abs(t_stat), max(1, G - 1)))
    return {
        "beta": round(beta, 5),
        "se": round(se, 5),
        "ci95": [round(beta - 1.96 * se, 5), round(beta + 1.96 * se, 5)],
        "t": round(t_stat, 3),
        "p": round(p_val, 4),
        "n_turns": int(n),
        "n_leaders": int(G),
    }


def scan_cluster_worker(args):
    """Extract per-turn balance stats + multi-wallet/Liu-style heuristic counts from one Parquet."""
    sample, path_str = args
    path = Path(path_str)
    tbl = pq.read_table(
        path,
        columns=[
            "slot", "tx_index", "fee_payer", "trader", "pool",
            "token_in", "amount_in", "token_out", "amount_out", "n_legs", "product",
        ],
    )
    n = tbl.num_rows
    if n == 0:
        return None
    md = tbl.schema.metadata or {}
    epoch = int(md[b"epoch"].decode()) if b"epoch" in md else int(path.name.split("_")[0])
    rng_name = md[b"range"].decode() if b"range" in md else path.stem.split("_", 1)[1]
    cols = tbl.to_pydict()
    slots = cols["slot"]
    min_s, max_s = min(slots), max(slots)
    lo, hi = min_s + 8, max_s - 8

    # Count swaps per trader across cluster to classify retail proxy vs bot proxy
    trader_cnt = C.Counter(cols["trader"])

    # Per-turn metrics (4-slot turn = slot // 4) on interior slots [lo, hi]
    turns = {}
    pool_swaps = C.defaultdict(list)
    n_interior = 0
    n_sep_payer = 0
    n_multileg = 0

    for i in range(n):
        sl = int(slots[i])
        if sl < lo or sl > hi:
            continue
        n_interior += 1
        tr = str(cols["trader"][i] or "")
        fp = str(cols["fee_payer"][i] or "")
        pl = str(cols["pool"][i] or "")
        tin = str(cols["token_in"][i] or "")
        tout = str(cols["token_out"][i] or "")
        ain = int(cols["amount_in"][i] or 0)
        aout = int(cols["amount_out"][i] or 0)
        nlegs = int(cols["n_legs"][i] or 1)
        prod = str(cols["product"][i] or "")
        txi = int(cols["tx_index"][i])

        sep = int(fp != tr)
        ml = int(nlegs > 1)
        n_sep_payer += sep
        n_multileg += ml

        is_sol = (tin == WSOL) or (tout == WSOL)
        sol_amt = ain if tin == WSOL else (aout if tout == WSOL else 0)
        lsol = math.log1p(sol_amt / 1e6) if is_sol and sol_amt > 0 else None
        is_retail = (nlegs == 1) and (sep == 0) and (trader_cnt[tr] <= 5)

        pool_swaps[pl].append((sl, txi, tr, fp, tin, ain, tout, aout, nlegs))

        if sample == "confirm":
            tk = sl // 4
            td = turns.get(tk)
            if td is None:
                td = {
                    "swaps": 0, "retail": 0, "bot": 0, "sol_cnt": 0, "lsol_sum": 0.0,
                    "pools": C.Counter(), "raydium": 0, "pumpswap": 0, "meteora": 0, "orca": 0,
                }
                turns[tk] = td
            td["swaps"] += 1
            if is_retail:
                td["retail"] += 1
            else:
                td["bot"] += 1
            if lsol is not None:
                td["sol_cnt"] += 1
                td["lsol_sum"] += lsol
            td["pools"][pl] += 1
            if "Raydium" in prod:
                td["raydium"] += 1
            elif "Pump" in prod:
                td["pumpswap"] += 1
            elif "Meteora" in prod or "DAMM" in prod:
                td["meteora"] += 1
            elif "Orca" in prod:
                td["orca"] += 1

    # Heuristic migration counts on interior pool sequences:
    # 1) Heimbach-style multi-wallet same-slot adjacent (different traders, near-matching token amount 0.95..1.05, victim between)
    # 2) Liu-style signer-changing / shared-payer OR split-leg opposite round trip within 0-2 slots
    mw_adj = 0
    liu_shared_payer = 0
    liu_multisplit_2slot = 0

    for pl, evs in pool_swaps.items():
        if len(evs) < 3:
            continue
        evs.sort(key=lambda x: (x[0], x[1]))
        L = len(evs)
        for i in range(L):
            sl_a, txi_a, tr_a, fp_a, tin_a, ain_a, tout_a, aout_a, _ = evs[i]
            if aout_a <= 0:
                continue
            # Scan forward within 2 slots (up to 40 swaps to keep O(N) fast)
            has_vic = False
            matched_mw = False
            matched_sp = False
            matched_split = False
            cum_exit_same_fp = 0
            n_exit_legs = 0
            for j in range(i + 1, min(L, i + 40)):
                sl_c, txi_c, tr_c, fp_c, tin_c, ain_c, tout_c, aout_c, _ = evs[j]
                if sl_c - sl_a > 2:
                    break
                # Same direction by another wallet -> potential victim
                if tin_c == tin_a and tout_c == tout_a and tr_c != tr_a:
                    if j - i <= 5:
                        has_vic = True
                    continue
                # Opposite direction sell
                if tin_c == tout_a and tout_c == tin_a and has_vic:
                    ratio = ain_c / aout_a
                    if sl_c == sl_a and tr_c != tr_a and 0.95 <= ratio <= 1.05 and aout_c > ain_a:
                        if not matched_mw:
                            mw_adj += 1
                            matched_mw = True
                        if fp_c == fp_a and not matched_sp:
                            liu_shared_payer += 1
                            matched_sp = True
                    # Multi-split exit within 2 slots (same wallet or shared fee_payer across >=2 exit legs)
                    if (tr_c == tr_a or fp_c == fp_a) and not matched_split:
                        cum_exit_same_fp += ain_c
                        n_exit_legs += 1
                        if n_exit_legs >= 2 and 0.90 <= (cum_exit_same_fp / aout_a) <= 1.10:
                            liu_multisplit_2slot += 1
                            matched_split = True

    compact_turns = []
    if sample == "confirm":
        for tk, td in turns.items():
            sw = td["swaps"]
            hhi = sum((c / sw) ** 2 for c in td["pools"].values()) if sw > 0 else 0.0
            compact_turns.append((
                tk, sw, td["retail"], td["bot"],
                td["lsol_sum"] / td["sol_cnt"] if td["sol_cnt"] > 0 else float("nan"),
                td["sol_cnt"] / sw if sw > 0 else 0.0,
                len(td["pools"]), hhi,
                td["raydium"] / sw, td["pumpswap"] / sw, td["meteora"] / sw, td["orca"] / sw,
            ))

    return {
        "sample": sample,
        "epoch": epoch,
        "range": rng_name.replace("range=", ""),
        "interior_swaps": n_interior,
        "sep_payer": n_sep_payer,
        "multileg": n_multileg,
        "mw_adj": mw_adj,
        "liu_shared_payer": liu_shared_payer,
        "liu_multisplit_2slot": liu_multisplit_2slot,
        "turns": compact_turns,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm-events", type=Path, required=True)
    ap.add_argument("--early-events", type=Path, default=None)
    ap.add_argument("--panel", type=Path, required=True)
    ap.add_argument("--bam", type=Path, required=True)
    ap.add_argument("--launch-dir", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    st_bam, b0, _ = rq2.load_bam(str(a.bam))

    # Load leader & BAM mapping per (range, turn_idx) from panel_confirm.csv
    turn_meta = {}
    with open(a.panel, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            e = int(r["epoch"])
            if e < b0:
                continue
            l = r["leader"]
            if not l or l == "CONFLICT":
                continue
            d = st_bam.get((l, e))
            if d is None:
                continue
            g = r["range"].replace("range=", "")
            tk = int(r["turn"])
            turn_meta[(g, tk)] = (l, e, d)

    # Load cluster UTC hour bin (0..5 = 4-hour bins) from launch files if provided
    hour_of_range = {}
    if a.launch_dir and a.launch_dir.exists():
        for p in a.launch_dir.glob("*.json.gz"):
            q = json.load(gzip.open(p, "rt"))
            sl = [bt for _, bt, *_ in q["slots"] if bt]
            if sl:
                med_t = sorted(sl)[len(sl) // 2]
                hr = dt.datetime.fromtimestamp(med_t, dt.timezone.utc).hour
                hour_of_range[q["range"].replace("range=", "")] = hr

    jobs = []
    for split in ("dev", "holdout"):
        for p in sorted((a.confirm_events / split).glob("*.parquet")):
            jobs.append(("confirm", str(p)))
    if a.early_events and a.early_events.exists():
        for split in ("dev", "holdout"):
            for p in sorted((a.early_events / split).glob("*.parquet")):
                jobs.append(("early", str(p)))

    print(f"[HPC-4] Scanning {len(jobs)} clusters across {a.workers} workers...", flush=True)

    bal_rows = []
    mig = C.defaultdict(lambda: C.Counter())
    done = 0

    def mig_band(sample: str, e: int) -> str:
        if sample == "early":
            return "early_741-779" if e <= 779 else "early_780-919"
        if e <= 963:
            return "confirm_940-963"
        if e <= 999:
            return "confirm_964-999"
        if e <= 1039:
            return "confirm_1000-1039"
        return "confirm_1040-1084"

    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for res in ex.map(scan_cluster_worker, jobs, chunksize=8):
            done += 1
            if res is None:
                continue
            mb = mig_band(res["sample"], res["epoch"])
            m = mig[mb]
            m["clusters"] += 1
            m["interior_swaps"] += res["interior_swaps"]
            m["sep_payer"] += res["sep_payer"]
            m["multileg"] += res["multileg"]
            m["mw_adj"] += res["mw_adj"]
            m["liu_shared_payer"] += res["liu_shared_payer"]
            m["liu_multisplit_2slot"] += res["liu_multisplit_2slot"]

            if res["sample"] == "confirm":
                g = res["range"]
                hr = hour_of_range.get(g, -1)
                hbin = hr // 4 if hr >= 0 else -1
                for row in res["turns"]:
                    tk = row[0]
                    tm = turn_meta.get((g, tk))
                    if tm is not None:
                        bal_rows.append((tm[0], tm[1], tm[2], hbin) + row[1:])
            if done % 1000 == 0 or done == len(jobs):
                print(f"  progress {done}/{len(jobs)} ({time.time()-t0:.1f}s)", flush=True)

    # Part 1: Expanded Assumption 1 Balance Tests (epoch FE + epoch x 4h-bin FE)
    leaders = np.array([x[0] for x in bal_rows])
    epochs = np.array([x[1] for x in bal_rows], int)
    D = np.array([x[2] for x in bal_rows], float)
    hbins = np.array([x[3] for x in bal_rows], int)
    strata_ep_hr = np.array([f"{e}_{h}" for e, h in zip(epochs, hbins)])

    metrics_spec = [
        ("total_swaps_per_turn", 4),
        ("retail_swaps_per_turn", 5),
        ("bot_swaps_per_turn", 6),
        ("mean_log_sol_size", 7),
        ("sol_side_share", 8),
        ("distinct_pools_per_turn", 9),
        ("pool_hhi", 10),
        ("raydium_share", 11),
        ("pumpswap_share", 12),
        ("meteora_share", 13),
        ("orca_share", 14),
    ]
    bal_out = {"n_matched_post_bam_turns": len(bal_rows), "epoch_fe": {}, "epoch_x_4h_fe": {}}
    for mname, col_idx in metrics_spec:
        y = np.array([x[col_idx] for x in bal_rows], float)
        ok = np.isfinite(y)
        bam_m = ok & (D == 1)
        nbam_m = ok & (D == 0)
        res_ep = cluster_ols_fe(y[ok], D[ok], epochs[ok], leaders[ok])
        res_ep["bam_mean"] = round(float(y[bam_m].mean()), 4)
        res_ep["non_bam_mean"] = round(float(y[nbam_m].mean()), 4)
        bal_out["epoch_fe"][mname] = res_ep
        if (hbins >= 0).any():
            okh = ok & (hbins >= 0)
            bal_out["epoch_x_4h_fe"][mname] = cluster_ols_fe(y[okh], D[okh], strata_ep_hr[okh], leaders[okh])

    # Time-of-day BAM homogeneity across 6 four-hour UTC bins
    tod = {}
    if (hbins >= 0).any():
        cont = []
        for hb in range(6):
            mk = hbins == hb
            b1 = int((D[mk] == 1).sum())
            b0_cnt = int((D[mk] == 0).sum())
            tod[f"utc_{hb*4:02d}_{hb*4+3:02d}"] = {"bam": b1, "non_bam": b0_cnt, "bam_share": round(b1 / max(1, b1 + b0_cnt), 4)}
            cont.append([b1, b0_cnt])
        chi2, p_tod, _, _ = stats.chi2_contingency(cont)
        tod["chi2"] = round(float(chi2), 3)
        tod["p"] = round(float(p_tod), 4)
    bal_out["time_of_day_balance"] = tod

    # Part 2: Migration summary
    mig_out = {}
    for band in sorted(mig.keys()):
        m = mig[band]
        sw = max(1, m["interior_swaps"])
        mig_out[band] = {
            "clusters": m["clusters"],
            "interior_swaps": m["interior_swaps"],
            "sep_payer_pct": round(100.0 * m["sep_payer"] / sw, 2),
            "multileg_pct": round(100.0 * m["multileg"] / sw, 2),
            "mw_adj_count": m["mw_adj"],
            "mw_adj_per_100k": round(1e5 * m["mw_adj"] / sw, 2),
            "liu_shared_payer_count": m["liu_shared_payer"],
            "liu_shared_payer_per_100k": round(1e5 * m["liu_shared_payer"] / sw, 2),
            "liu_multisplit_2slot_count": m["liu_multisplit_2slot"],
            "liu_multisplit_2slot_per_100k": round(1e5 * m["liu_multisplit_2slot"] / sw, 2),
        }

    payload = {
        "version": "hpc4-assump1-migration-v2",
        "runtime_s": round(time.time() - t0, 1),
        "assumption1_expanded_balance": bal_out,
        "early_vs_late_migration": mig_out,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"[HPC-4] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
