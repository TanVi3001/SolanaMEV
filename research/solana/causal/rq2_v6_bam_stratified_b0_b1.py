#!/usr/bin/env python3
"""RQ2 v6 BAM-Stratified Background (b0 vs b1) & 3D Calibration-Uncertainty Audit.

Directly closes IEEE TDSC Reviewer #1's RQ2 Measurement-Error & Calibration critique:
  1. Runs 25-draw true within-slot order permutation (Eq. 1) across all 10,000 confirmatory
     clusters (/datastore/dungtrt/solanamev_rq2c/events), retaining per-turn observed and
     permuted counts aligned identically to the FE Poisson turn panels.
  2. Estimates additive background rates b0 (D=0) and b1 (D=1), untreated/treated signal
     shares (rho0, rho1), and b1/b0 separately on:
       (a) Primary 145-epoch Trillium is_bam (vote_account FE, zero forced zeros)
       (b) Strictly observable on-chain PDA bam_raw (epochs 964-1084 ONLY)
       (c) Legacy locked rq2_confirm_analysis.py panel (75,608 informative turns, 645 cases)
     reporting BOTH full-panel, exact informative-FE-subpanel, epoch-stratified MH-weighted,
     and direct FE-Poisson-on-permuted-background b1/b0 estimates!
  3. Runs a joint 499-draw validator-clustered bootstrap (co-resampling permutation draw d_m
     in {0..24}) to propagate BOTH FE estimation uncertainty AND (rho0, b1/b0) calibration
     uncertainty into the 95% CIs across differential detection sensitivity delta = gamma1/gamma0
     in {0.80, 0.90, 1.00, 1.10} and 3D grid (rho0, b1/b0, gamma1/gamma0).
  4. Cross-tabulates all 756 confirmatory cases & tight tx_span==2 share by BAM status & venue.
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import csv
import gzip
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from scipy.stats import fisher_exact

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
sys.path.insert(0, str(ROOT / "causal"))
import m3_09_strict_round_trip as rt  # noqa: E402
import rq2_confirm_analysis as rq2  # noqa: E402

SEED = 20270103


def _scan_cluster_perm(args_tuple: tuple[str, int]) -> dict:
    path_str, n_perm = args_tuple
    p = Path(path_str)
    schema = pq.read_schema(p)
    want = [
        "slot", "tx_index", "signature", "fee_payer", "trader", "pool",
        "token_in", "amount_in", "token_out", "amount_out", "fee_lamports", "n_legs",
    ]
    proto_col = "product" if "product" in schema.names else ("protocol" if "protocol" in schema.names else None)
    if proto_col:
        want.append(proto_col)
    tbl = pq.read_table(p, columns=want)
    n = tbl.num_rows
    if n == 0:
        return {"obs_turn": {}, "perm_turn": {}, "cases_meta": []}

    md = tbl.schema.metadata or {}
    cols = tbl.to_pydict()
    slots = cols["slot"]
    smin, smax = min(slots), max(slots)
    lo = int(md[b"lo"]) if b"lo" in md else (smin + 8)
    hi = int(md[b"hi"]) if b"hi" in md else (smax - 8)
    epoch = int(md[b"epoch"].decode()) if b"epoch" in md else int(p.name.split("_")[0])

    txis = cols["tx_index"]
    sigs = cols["signature"]
    payers = cols["fee_payer"]
    traders = cols["trader"]
    pools = cols["pool"]
    tins = cols["token_in"]
    ains = cols["amount_in"]
    touts = cols["token_out"]
    aouts = cols["amount_out"]
    fees = cols["fee_lamports"]
    nlegs = cols["n_legs"]
    venues = cols[proto_col] if proto_col else [""] * n

    by_pool: dict[str, list[rt.Ev]] = C.defaultdict(list)
    for i in range(n):
        by_pool[str(pools[i] or "")].append(
            rt.Ev(
                slot=int(slots[i]),
                txi=int(txis[i]),
                sig=str(sigs[i]),
                payer=str(payers[i] or ""),
                trader=str(traders[i] or ""),
                pool=str(pools[i] or ""),
                tin=str(tins[i] or ""),
                ain=int(ains[i] or 0),
                tout=str(touts[i] or ""),
                aout=int(aouts[i] or 0),
                fee=int(fees[i] or 0),
                nlegs=int(nlegs[i] or 1),
                venue=str(venues[i] or "unknown"),
            )
        )

    rng = random.Random((epoch * 1_000_003 + hash(p.name) + SEED) & 0x7FFFFFFF)
    obs_turn: C.Counter = C.Counter()
    perm_turn: dict[int, list[int]] = {}
    cases_meta: list[dict] = []

    for pool, evs in by_pool.items():
        if len(evs) < 3:
            continue
        evs.sort(key=lambda e: (e.slot, e.txi))
        slot_counts = C.Counter(e.slot for e in evs)

        # Observed strict main-class cases + same-slot/same-pool/same-dir non-victim candidate
        strict_sigs_pool: set[str] = set()
        cases_in_pool: list[tuple] = []
        for r in rt.round_trips(evs, max_span=8):
            if rt.tier(evs, r) != "same_slot_adjacent":
                continue
            v_slot = evs[r.victims[0]].slot
            if not (lo <= v_slot <= hi):
                continue
            tk = v_slot // 4
            obs_turn[tk] += 1
            for idx_s in r.entry + r.victims + r.exit:
                strict_sigs_pool.add(evs[idx_s].sig)
            e0 = evs[r.entry[0]]
            v0 = evs[r.victims[0]]
            ex = evs[r.exit[-1]]
            cases_in_pool.append((v_slot, tk, e0, v0, ex, r))

        if cases_in_pool:
            by_sl_ev: dict[int, list[rt.Ev]] = C.defaultdict(list)
            for e in evs:
                by_sl_ev[e.slot].append(e)
            for v_slot, tk, e0, v0, ex, r in cases_in_pool:
                # Pick up to 1 same-slot, same-pool, same-direction non-victim swap (excluding round trips)
                sevs = by_sl_ev[v_slot]
                nv_pick = None
                for cand in sevs:
                    if cand.sig in strict_sigs_pool or cand.tin != e0.tin or cand.ain <= 0 or cand.aout <= 0:
                        continue
                    has_back = any(
                        t.sig != cand.sig
                        and (t.trader or t.payer) == (cand.trader or cand.payer)
                        and t.tin != cand.tin
                        and (abs(t.ain / cand.aout - 1.0) < 0.05 or abs(t.aout / cand.ain - 1.0) < 0.05)
                        for t in sevs
                    )
                    if not has_back:
                        nv_pick = {
                            "sig": cand.sig,
                            "din": int(cand.ain),
                            "dout": int(cand.aout),
                            "trader": cand.trader or cand.payer,
                        }
                        break
                cases_meta.append({
                    "epoch": epoch,
                    "slot": int(v_slot),
                    "turn": int(tk),
                    "pool": pool,
                    "venue": e0.venue,
                    "attacker": r.wallet,
                    "tx_span": int(ex.txi - e0.txi),
                    "is_tight": int((ex.txi - e0.txi) == 2),
                    "slot_pool_swaps": int(slot_counts[v_slot]),
                    "v0_sig": v0.sig,
                    "v0_din": int(v0.ain),
                    "v0_dout": int(v0.aout),
                    "nonvictim_ctrl": nv_pick,
                })

        # True within-slot order permutation (n_perm draws) on interior slots with >=3 swaps
        hot_slots = [sl for sl, cnt in slot_counts.items() if cnt >= 3 and lo <= sl <= hi]
        if not hot_slots:
            continue
        by_sl = {sl: [e for e in evs if e.slot == sl] for sl in hot_slots}
        for sl, sevs in by_sl.items():
            tk = sl // 4
            txis_orig = [e.txi for e in sevs]
            idxs = list(range(len(sevs)))
            for d in range(n_perm):
                rng.shuffle(idxs)
                pevs = [
                    rt.Ev(
                        slot=sevs[j].slot,
                        txi=txis_orig[pos],
                        sig=sevs[j].sig,
                        payer=sevs[j].payer,
                        trader=sevs[j].trader,
                        pool=sevs[j].pool,
                        tin=sevs[j].tin,
                        ain=sevs[j].ain,
                        tout=sevs[j].tout,
                        aout=sevs[j].aout,
                        fee=sevs[j].fee,
                        nlegs=sevs[j].nlegs,
                        venue=sevs[j].venue,
                    )
                    for pos, j in enumerate(idxs)
                ]
                hits = 0
                for r in rt.round_trips(pevs, max_span=0):
                    if rt.tier(pevs, r) == "same_slot_adjacent":
                        hits += 1
                if hits:
                    arr = perm_turn.get(tk)
                    if arr is None:
                        arr = [0] * n_perm
                        perm_turn[tk] = arr
                    arr[d] += hits

    return {
        "obs_turn": dict(obs_turn),
        "perm_turn": perm_turn,
        "cases_meta": cases_meta,
    }


def load_pda_and_trillium(bam_gz: Path, tril_json: Path) -> tuple[dict, dict]:
    pda_raw: dict[tuple[str, int], int] = {}
    id_to_va: dict[str, str] = {}
    with gzip.open(bam_gz, "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ep = int(r["epoch"])
            if not (940 <= ep <= 1084):
                continue
            lid = r["identity_account_at_snapshot"]
            va = r["vote_account"]
            st = r["bam_status"]
            id_to_va[lid] = va
            if st in ("connected", "not_connected"):
                pda_raw[(lid, ep)] = 1 if st == "connected" else 0

    raw = json.loads(tril_json.read_text(encoding="utf-8"))
    tril_bam: dict[tuple[str, int], int] = {}
    tril_va: dict[tuple[str, int], str] = {}
    for ep_s, recs in raw.items():
        ep = int(ep_s)
        for x in recs:
            lid = x.get("identity_pubkey")
            va = x.get("vote_account_pubkey")
            if not lid:
                continue
            if va:
                tril_va[(lid, ep)] = va
            ib = x.get("is_bam")
            if ib is True:
                tril_bam[(lid, ep)] = 1
            elif ib is False:
                tril_bam[(lid, ep)] = 0

    return {"bam_raw": pda_raw, "id_to_va": id_to_va}, {"is_bam": tril_bam, "id_va": tril_va}


def _informative_mask(rows: list[tuple]) -> list[tuple]:
    """Keep exact FE Poisson informative rows (unit sum y > 0 and epoch sum y > 0)."""
    u_sum: C.Counter = C.Counter()
    e_sum: C.Counter = C.Counter()
    for u, ep, d, sw, y, _ in rows:
        u_sum[u] += y
        e_sum[ep] += y
    return [r for r in rows if u_sum[r[0]] > 0 and e_sum[r[1]] > 0 and r[3] > 0]


def _fe_poisson_beta_only(rows: list[tuple], it: int = 80) -> float | None:
    """Exact sufficient-statistic FE Poisson point estimator (aggregates by (unit, epoch, D), 50x faster for bootstrap)."""
    agg: dict[tuple, list[float]] = {}
    for u, ep, d, sw, y in rows:
        k = (u, ep, d)
        cur = agg.get(k)
        if cur is None:
            agg[k] = [float(sw), float(y)]
        else:
            cur[0] += float(sw)
            cur[1] += float(y)
    if not agg:
        return None
    Ls: dict = {}
    Es: dict = {}
    n = len(agg)
    li = np.empty(n, dtype=np.int32)
    ei = np.empty(n, dtype=np.int32)
    x = np.empty(n, dtype=np.float64)
    sw_arr = np.empty(n, dtype=np.float64)
    y = np.empty(n, dtype=np.float64)
    for i, ((u, ep, d), (s_sum, y_sum)) in enumerate(agg.items()):
        li[i] = Ls.setdefault(u, len(Ls))
        ei[i] = Es.setdefault(ep, len(Es))
        x[i] = float(d)
        sw_arr[i] = s_sum
        y[i] = y_sum
    nL, nE = len(Ls), len(Es)
    keepL = np.bincount(li, y, nL) > 0
    keepE = np.bincount(ei, y, nE) > 0
    m = keepL[li] & keepE[ei]
    li, ei, y, off, x = li[m], ei[m], y[m], np.log(sw_arr[m]), x[m]
    if y.sum() == 0 or x.std() == 0:
        return None
    a = np.zeros(nL, dtype=np.float64)
    b = np.zeros(nE, dtype=np.float64)
    beta = 0.0
    for _ in range(it):
        xb = x * beta
        a = np.log(np.maximum(np.bincount(li, y, nL), 1e-300) / np.maximum(np.bincount(li, np.exp(off + b[ei] + xb), nL), 1e-300))
        b = np.log(np.maximum(np.bincount(ei, y, nE), 1e-300) / np.maximum(np.bincount(ei, np.exp(off + a[li] + xb), nE), 1e-300))
        mu = np.exp(off + a[li] + b[ei] + xb)
        g = float(np.dot(x, y - mu))
        h = float(np.dot(x * x, mu))
        if h <= 1e-12:
            return None
        step = max(-1.0, min(1.0, g / (h + 1e-10)))
        beta += step
        if abs(step) < 1e-7:
            break
    return math.exp(beta) - 1.0


def _delta_true(delta_obs: float, rho0: float, kappa: float, delta_det: float) -> float:
    """Exact algebraic inversion with differential background kappa=b1/b0 & detection delta=gamma1/gamma0."""
    return ((1.0 + delta_obs) - kappa * (1.0 - rho0)) / (delta_det * rho0) - 1.0


def analyze_panel(
    name: str,
    rows: list[tuple],
    n_perm: int,
    n_boot: int,
    seed: int,
) -> dict:
    """rows: list of (unit, epoch, D, swaps, obs_cases, perm_vec_len_n_perm_or_None)."""
    if not rows:
        return {"ok": False}

    # Base FE Poisson on observed counts
    fe_rows = [(u, ep, d, sw, y) for u, ep, d, sw, y, _ in rows]
    fe_obs = rq2.primary(fe_rows)
    if not fe_obs:
        return {"ok": False}

    # Direct FE Poisson on permuted background mean (estimates exact within-FE b1/b0!)
    fe_perm_rows = [
        (u, ep, d, sw, (sum(pv) / n_perm) if pv is not None else 0.0)
        for u, ep, d, sw, _, pv in rows
    ]
    fe_perm = rq2.primary(fe_perm_rows)

    inf_rows = _informative_mask(rows)

    def summarize_rates(sub: list[tuple]) -> dict:
        sw0 = sum(r[3] for r in sub if r[2] == 0)
        sw1 = sum(r[3] for r in sub if r[2] == 1)
        y0 = sum(r[4] for r in sub if r[2] == 0)
        y1 = sum(r[4] for r in sub if r[2] == 1)
        p0_draws = [0.0] * n_perm
        p1_draws = [0.0] * n_perm
        # Epoch-stratified MH-weighted background b0 vs b1
        ep_sw = C.defaultdict(lambda: [0.0, 0.0])
        ep_pm = C.defaultdict(lambda: [0.0, 0.0])
        for _, ep, d, sw, _, pv in sub:
            ep_sw[ep][d] += sw
            if pv is not None:
                pm = sum(pv) / n_perm
                ep_pm[ep][d] += pm
                target = p1_draws if d == 1 else p0_draws
                for k in range(n_perm):
                    target[k] += pv[k]

        p0_m = sum(p0_draws) / n_perm
        p1_m = sum(p1_draws) / n_perm
        r0 = 1e5 * y0 / max(1, sw0)
        r1 = 1e5 * y1 / max(1, sw1)
        b0 = 1e5 * p0_m / max(1, sw0)
        b1 = 1e5 * p1_m / max(1, sw1)
        kappa_raw = (b1 / b0) if b0 > 0 else float("nan")
        rho0 = max(0.0, min(1.0, 1.0 - b0 / r0)) if r0 > 0 else float("nan")
        rho1 = max(0.0, min(1.0, 1.0 - b1 / r1)) if r1 > 0 else float("nan")

        # MH epoch-matched b0 and b1 (controls for epoch mix differences between D=0 and D=1!)
        num0 = num1 = den = 0.0
        for ep, (s0e, s1e) in ep_sw.items():
            if s0e > 0 and s1e > 0:
                w = (s0e * s1e) / (s0e + s1e)
                num0 += w * (1e5 * ep_pm[ep][0] / s0e)
                num1 += w * (1e5 * ep_pm[ep][1] / s1e)
                den += w
        b0_mh = (num0 / den) if den > 0 else float("nan")
        b1_mh = (num1 / den) if den > 0 else float("nan")
        kappa_mh = (b1_mh / b0_mh) if (math.isfinite(b0_mh) and b0_mh > 0) else float("nan")

        return {
            "n_turns": len(sub),
            "swaps_D0": int(sw0),
            "swaps_D1": int(sw1),
            "obs_D0": int(y0),
            "obs_D1": int(y1),
            "perm_mean_D0": round(p0_m, 2),
            "perm_mean_D1": round(p1_m, 2),
            "r0_per_100k": round(r0, 4),
            "r1_per_100k": round(r1, 4),
            "b0_per_100k": round(b0, 4),
            "b1_per_100k": round(b1, 4),
            "b1_over_b0_raw": round(kappa_raw, 4) if math.isfinite(kappa_raw) else None,
            "b0_mh_epoch_matched_per_100k": round(b0_mh, 4) if math.isfinite(b0_mh) else None,
            "b1_mh_epoch_matched_per_100k": round(b1_mh, 4) if math.isfinite(b1_mh) else None,
            "b1_over_b0_mh_epoch_matched": round(kappa_mh, 4) if math.isfinite(kappa_mh) else None,
            "rho0_implied_perm": round(rho0, 4) if math.isfinite(rho0) else None,
            "rho1_implied_perm": round(rho1, 4) if math.isfinite(rho1) else None,
            "obs_over_perm_D0": round(y0 / p0_m, 3) if p0_m > 0 else None,
            "obs_over_perm_D1": round(y1 / p1_m, 3) if p1_m > 0 else None,
        }

    full_rates = summarize_rates(rows)
    inf_rates = summarize_rates(inf_rows)

    # Joint validator-clustered bootstrap (propagating BOTH FE estimation & (rho0, b1/b0) calibration uncertainty!)
    by_unit: dict[str, list[tuple]] = C.defaultdict(list)
    for r in rows:
        by_unit[r[0]].append(r)
    units = sorted(by_unit.keys())
    rng = random.Random(seed)

    boot_delta_obs: list[float] = []
    boot_b1_b0_raw: list[float] = []
    boot_b1_b0_mh: list[float] = []
    boot_rho0: list[float] = []
    boot_rho1: list[float] = []
    boot_emp_true: dict[str, list[float]] = {f"delta_{d:.2f}": [] for d in (0.80, 0.90, 1.00, 1.10)}

    for b_i in range(n_boot):
        sampled_u = rng.choices(units, k=len(units))
        d_draw = rng.randrange(n_perm)
        b_fe_rows = []
        sw0 = sw1 = y0 = y1 = p0 = p1 = 0.0
        ep_sw = C.defaultdict(lambda: [0.0, 0.0])
        ep_pm = C.defaultdict(lambda: [0.0, 0.0])

        for new_idx, u in enumerate(sampled_u):
            uid = f"u{new_idx}"
            for _, ep, d, sw, y, pv in by_unit[u]:
                b_fe_rows.append((uid, ep, d, sw, y))
                pv_d = float(pv[d_draw]) if pv is not None else 0.0
                if d == 0:
                    sw0 += sw; y0 += y; p0 += pv_d
                else:
                    sw1 += sw; y1 += y; p1 += pv_d
                ep_sw[ep][d] += sw
                ep_pm[ep][d] += pv_d

        d_obs_b = _fe_poisson_beta_only(b_fe_rows)
        if d_obs_b is None:
            continue
        boot_delta_obs.append(d_obs_b)

        if sw0 > 0 and sw1 > 0 and p0 > 0 and y0 > 0:
            r0_b = 1e5 * y0 / sw0
            r1_b = 1e5 * y1 / sw1
            b0_b = 1e5 * p0 / sw0
            b1_b = 1e5 * p1 / sw1
            kap_raw_b = b1_b / b0_b
            rho0_b = max(0.02, min(1.0, 1.0 - b0_b / r0_b))
            rho1_b = max(0.0, min(1.0, 1.0 - b1_b / r1_b)) if r1_b > 0 else float("nan")
            boot_b1_b0_raw.append(kap_raw_b)
            boot_rho0.append(rho0_b)
            if math.isfinite(rho1_b):
                boot_rho1.append(rho1_b)

            # MH epoch-matched kappa on bootstrap draw
            n0 = n1 = dn = 0.0
            for ep, (s0e, s1e) in ep_sw.items():
                if s0e > 0 and s1e > 0:
                    w = (s0e * s1e) / (s0e + s1e)
                    n0 += w * (1e5 * ep_pm[ep][0] / s0e)
                    n1 += w * (1e5 * ep_pm[ep][1] / s1e)
                    dn += w
            kap_mh_b = (n1 / n0) if (dn > 0 and n0 > 0) else kap_raw_b
            boot_b1_b0_mh.append(kap_mh_b)

            for dd in (0.80, 0.90, 1.00, 1.10):
                dt = _delta_true(d_obs_b, rho0_b, kap_mh_b, dd)
                boot_emp_true[f"delta_{dd:.2f}"].append(dt)

    def pct_ci(arr: list[float], scale: float = 1.0) -> list[float] | None:
        if len(arr) < 10:
            return None
        return [round(float(np.percentile(arr, 2.5)) * scale, 4), round(float(np.percentile(arr, 97.5)) * scale, 4)]

    # 3D sensitivity grid using bootstrap draws of delta_obs (and point estimate)
    d_obs_pt = float(fe_obs["rate_ratio_minus_1"])
    emp_rho0 = inf_rates["rho0_implied_perm"] or full_rates["rho0_implied_perm"] or 0.7074
    emp_kap = (
        round(fe_perm["rate_ratio_minus_1"] + 1.0, 4)
        if fe_perm else (inf_rates["b1_over_b0_mh_epoch_matched"] or 1.0)
    )
    rho_grid = sorted({0.05, 0.15, 0.30, 0.50, round(emp_rho0, 4)})
    kap_grid = sorted({0.85, 1.00, round(emp_kap, 4), 1.15})
    det_grid = [0.80, 0.90, 1.00, 1.10]

    grid_3d = []
    for rho0_v in rho_grid:
        for kap_v in kap_grid:
            for det_v in det_grid:
                pt = _delta_true(d_obs_pt, rho0_v, kap_v, det_v) * 100.0
                if boot_delta_obs:
                    bvals = [_delta_true(db, rho0_v, kap_v, det_v) * 100.0 for db in boot_delta_obs]
                    ci = [round(float(np.percentile(bvals, 2.5)), 2), round(float(np.percentile(bvals, 97.5)), 2)]
                else:
                    ci = [
                        round(_delta_true(fe_obs["ci95"][0], rho0_v, kap_v, det_v) * 100.0, 2),
                        round(_delta_true(fe_obs["ci95"][1], rho0_v, kap_v, det_v) * 100.0, 2),
                    ]
                grid_3d.append({
                    "rho0": rho0_v,
                    "b1_over_b0": kap_v,
                    "gamma1_over_gamma0": det_v,
                    "est_true_pct": round(pt, 2),
                    "ci95_pct": ci,
                })

    # Calibration-uncertainty-propagated empirical rows
    emp_cal_propagated = {}
    for dd in (0.80, 0.90, 1.00, 1.10):
        k = f"delta_{dd:.2f}"
        pt = _delta_true(d_obs_pt, emp_rho0, emp_kap, dd) * 100.0
        emp_cal_propagated[k] = {
            "rho0_pt": emp_rho0,
            "b1_over_b0_pt": emp_kap,
            "gamma1_over_gamma0": dd,
            "est_true_pct": round(pt, 2),
            "joint_boot_ci95_pct": pct_ci(boot_emp_true[k], scale=100.0),
        }

    return {
        "ok": True,
        "panel_name": name,
        "fe_poisson_observed": {
            "est_pct": round(d_obs_pt * 100.0, 2),
            "ci95_cr1_pct": [round(fe_obs["ci95"][0] * 100.0, 2), round(fe_obs["ci95"][1] * 100.0, 2)],
            "ci95_boot_pct": pct_ci(boot_delta_obs, scale=100.0),
            "p_cr1": round(float(fe_obs["p"]), 4),
            "informative_turns": int(fe_obs["rows_used"]),
            "leaders_used": int(fe_obs["leaders_used"]),
        },
        "fe_poisson_permuted_background_b1_over_b0": {
            "b1_over_b0_fe": round(float(fe_perm["rate_ratio_minus_1"]) + 1.0, 4) if fe_perm else None,
            "rel_diff_pct": round(float(fe_perm["rate_ratio_minus_1"]) * 100.0, 2) if fe_perm else None,
            "ci95_b1_over_b0": [
                round(float(fe_perm["ci95"][0]) + 1.0, 4),
                round(float(fe_perm["ci95"][1]) + 1.0, 4),
            ] if fe_perm else None,
            "p_h0_b1_eq_b0": round(float(fe_perm["p"]), 4) if fe_perm else None,
        },
        "full_panel_rates": full_rates,
        "informative_fe_subpanel_rates": inf_rates,
        "joint_bootstrap_calibration_uncertainty": {
            "n_boot_ok": len(boot_delta_obs),
            "b1_over_b0_raw_ci95": pct_ci(boot_b1_b0_raw),
            "b1_over_b0_mh_ci95": pct_ci(boot_b1_b0_mh),
            "rho0_implied_ci95": pct_ci(boot_rho0),
            "rho1_implied_ci95": pct_ci(boot_rho1),
            "empirical_true_effect_with_calibration_uncertainty": emp_cal_propagated,
        },
        "sensitivity_grid_3d": grid_3d,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm-events", type=Path, required=True)
    ap.add_argument("--panel-confirm", type=Path, required=True)
    ap.add_argument("--trillium-json", type=Path, required=True)
    ap.add_argument("--pda-bam-gz", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--slippage-manifest-out", type=Path, default=None)
    ap.add_argument("--n-perm", type=int, default=25)
    ap.add_argument("--n-boot", type=int, default=499)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    t0 = time.time()
    parquets = sorted(args.confirm_events.rglob("*.parquet"))
    if not parquets:
        raise FileNotFoundError(f"No parquets under {args.confirm_events}")

    print(f"[1/4] Scanning {len(parquets)} confirmatory clusters ({args.n_perm} within-slot perms, {args.workers} workers)...", flush=True)
    obs_by_turn: C.Counter = C.Counter()
    perm_by_turn: dict[int, list[int]] = {}
    cases_meta: list[dict] = []

    tasks = [(str(p), args.n_perm) for p in parquets]
    with cf.ProcessPoolExecutor(max_workers=args.workers) as ex:
        for i, res in enumerate(ex.map(_scan_cluster_perm, tasks, chunksize=32), 1):
            obs_by_turn.update(res["obs_turn"])
            for tk, vec in res["perm_turn"].items():
                cur = perm_by_turn.get(tk)
                if cur is None:
                    perm_by_turn[tk] = list(vec)
                else:
                    for k in range(args.n_perm):
                        cur[k] += vec[k]
            cases_meta.extend(res["cases_meta"])
            if i % 1000 == 0 or i == len(parquets):
                tot_pm = sum(sum(v) for v in perm_by_turn.values()) / args.n_perm
                print(f"  {i}/{len(parquets)} in {time.time()-t0:.1f}s | obs={sum(obs_by_turn.values())} perm_mean={tot_pm:.1f}", flush=True)

    print("[2/4] Loading panel_confirm + Trillium 145-ep + PDA telemetry...", flush=True)
    pda, tril = load_pda_and_trillium(args.pda_bam_gz, args.trillium_json)
    orig_st, orig_b0, _ = rq2.load_bam(args.pda_bam_gz)

    rows_tril_va = []
    rows_pda_964 = []
    rows_legacy = []
    turn_to_bam: dict[int, dict] = {}

    with args.panel_confirm.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ep = int(r["epoch"])
            tk = int(r["turn"])
            lid = r["leader"]
            sw = int(r["swaps"])
            cs = int(r["cases"])
            if not lid or lid == "CONFLICT" or sw <= 0:
                continue
            pv = perm_by_turn.get(tk)
            va = tril["id_va"].get((lid, ep)) or pda["id_to_va"].get(lid) or lid

            t_ib = tril["is_bam"].get((lid, ep))
            p_raw = pda["bam_raw"].get((lid, ep)) if ep >= 964 else None
            turn_to_bam[tk] = {"tril": t_ib, "pda964": p_raw}

            if t_ib is not None:
                rows_tril_va.append((va, ep, t_ib, sw, cs, pv))
            if p_raw is not None:
                rows_pda_964.append((lid, ep, p_raw, sw, cs, pv))

            # Exact legacy forced-zero mapping from rq2_confirm_analysis.py
            if ep < orig_b0:
                d_l = 0
            elif (lid, ep) in orig_st:
                d_l = orig_st[(lid, ep)]
            else:
                d_l = None
            if d_l is not None:
                rows_legacy.append((lid, ep, d_l, sw, cs, pv))

    print("[3/4] Running BAM-stratified b0/b1 + joint calibration-uncertainty bootstrap...", flush=True)
    res_tril = analyze_panel("trillium_145ep_vote_fe", rows_tril_va, args.n_perm, args.n_boot, SEED + 1)
    res_pda = analyze_panel("onchain_pda_964_1084", rows_pda_964, args.n_perm, args.n_boot, SEED + 2)
    res_leg = analyze_panel("legacy_locked_panel", rows_legacy, args.n_perm, args.n_boot, SEED + 3)

    print("[4/4] Cross-tabulating 756 confirmatory cases & tight tx_span==2 share by BAM & venue...", flush=True)
    cov_bam = C.defaultdict(lambda: C.Counter())
    cov_ven = C.defaultdict(lambda: C.Counter())
    cov_bv = C.defaultdict(lambda: C.Counter())
    for cm in cases_meta:
        bi = turn_to_bam.get(cm["turn"], {})
        tb = bi.get("tril")
        b_lbl = "BAM_1" if tb == 1 else ("BAM_0" if tb == 0 else "BAM_unknown")
        ven = cm["venue"]
        tight_k = "tight_span2" if cm["is_tight"] else "wide_span3p"
        cov_bam[b_lbl][tight_k] += 1
        cov_ven[ven][tight_k] += 1
        cov_bv[f"{b_lbl}|{ven}"][tight_k] += 1

    t1 = cov_bam["BAM_1"]["tight_span2"]
    w1 = cov_bam["BAM_1"]["wide_span3p"]
    t0 = cov_bam["BAM_0"]["tight_span2"]
    w0 = cov_bam["BAM_0"]["wide_span3p"]
    _, p_tight_bam = fisher_exact([[t1, w1], [t0, w0]]) if (t1 + w1 > 0 and t0 + w0 > 0) else (None, None)

    out = {
        "version": "rq2-v6-bam-stratified-b0-b1-20270103",
        "runtime_s": round(time.time() - t0, 1),
        "n_clusters_scanned": len(parquets),
        "n_perm_draws": args.n_perm,
        "n_boot_draws": args.n_boot,
        "total_obs_cases_scanned": int(sum(obs_by_turn.values())),
        "total_perm_mean_all_10k": round(sum(sum(v) for v in perm_by_turn.values()) / args.n_perm, 2),
        "panels": {
            "trillium_145ep_vote_fe": res_tril,
            "onchain_pda_964_1084": res_pda,
            "legacy_locked_panel": res_leg,
        },
        "confirmatory_tight_span_coverage_by_bam_and_venue": {
            "by_trillium_bam": {k: dict(v) for k, v in cov_bam.items()},
            "by_venue": {k: dict(v) for k, v in cov_ven.items()},
            "by_bam_x_venue": {k: dict(v) for k, v in cov_bv.items()},
            "fisher_tight_share_bam1_vs_bam0_p": round(float(p_tight_bam), 5) if p_tight_bam is not None else None,
        },
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    if args.slippage_manifest_out is not None:
        manifest_cases = []
        for idx, cm in enumerate(sorted(cases_meta, key=lambda x: (x["epoch"], x["slot"], x["pool"], x["v0_sig"]))):
            bi = turn_to_bam.get(cm["turn"], {})
            rec = dict(cm)
            rec["cid"] = idx
            rec["bam_trillium"] = bi.get("tril")
            rec["bam_pda964"] = bi.get("pda964")
            manifest_cases.append(rec)
        args.slippage_manifest_out.parent.mkdir(parents=True, exist_ok=True)
        args.slippage_manifest_out.write_text(
            json.dumps({"version": "rq2-v6-slippage-manifest-20270104", "n_cases": len(manifest_cases), "cases": manifest_cases}, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote slippage manifest ({len(manifest_cases)} cases) -> {args.slippage_manifest_out}", flush=True)

    print(f"DONE in {out['runtime_s']}s -> {args.out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
