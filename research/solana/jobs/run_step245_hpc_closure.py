#!/usr/bin/env python3
"""Unified single-pass closure runner on HPC-UIT for Step 4, Step 5, and Step 2.

Reads the 546 finalized Tier-B clusters under `/home/dungtrt/solanamev/data/derived/j1_ranges`,
cached real leader schedules (`tierb_turn_leader_cache.json`), real ValidatorHistory BAM status
(`validator_epoch_bam.csv.gz`), and Jito Explorer cache (`jito_bundle_cache.json`), and emits:
  - `step4_causal_closure.json` (joint 12x12 BAM event-study cov + RR M_bar, same-epoch TVD mix
    balance, wall-clock hourly SIMD-0525 dose-response /50ms)
  - `step5_replay_closure.json` + `replay_frontier_real.csv` (R0 vault-reserve reconstruction +
    counterfactual mitigation frontier R0..R4 on R0-verified CPMM sandwich slots)
  - `step2_e1_closure.json` (deduplicated W=8 interior detection breakdown, same/cross/evasive
    exact partition, case-level outside-bundle share, real leader share, HHI, and priced loss)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import json
import math
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

SOLANA_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOLANA_ROOT / "detection"))
sys.path.insert(0, str(SOLANA_ROOT / "causal"))
sys.path.insert(0, str(SOLANA_ROOT / "replay"))

from m3_02_cross_slot import M302Config
from pipeline_select import detect_cross_slot_and_evasive, extract_swaps_from_range_dir, pipeline_info
from m3_06_concentration import _UnionFind
from m4_01_panel import build_leader_epoch_panel, slot_time_ms_for_epoch
from m4_02_to_06_estimators import (
    _mean,
    audit_relative_magnitude_inputs,
    compute_within_epoch_flow_balance,
    estimate_wall_clock_dose_response,
)
from m6_pool_math import CPMMPool
from m6_replay_r0_r4 import (
    ReplaySlot,
    ReplaySwap,
    _execute_fba_batch,
    _execute_sequence,
    write_replay_frontier_csv,
)
from run_tierb_bam_did import discover_j1_range_dirs, load_bam_adoption_map

CLOSURE_VERSION = "step245-hpc-closure-v1.2.0"  # v1.2.0: replay losses in USD, not raw token units
WSOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
Z_95 = 1.959963984540054


def _parse_vault_pre_reserves(
    pre_json: str | None,
    post_json: str | None,
    input_mint: str,
    output_mint: str,
    gross_in: int,
    gross_out: int,
) -> tuple[float, float, float] | None:
    """Reconstruct (pre_reserve_in, pre_reserve_out, implied_fee_bps) from pool owner vaults."""
    if not pre_json or not post_json or gross_in <= 0 or gross_out <= 0:
        return None
    try:
        pre_rows = json.loads(pre_json)
        post_rows = json.loads(post_json)
    except Exception:
        return None
    if not pre_rows or not post_rows:
        return None

    accts: dict[int, dict[str, Any]] = {}
    for row in pre_rows:
        idx = row.get("accountIndex")
        if idx is None:
            continue
        amt = int((row.get("uiTokenAmount") or {}).get("amount") or 0)
        accts[int(idx)] = {
            "owner": row.get("owner") or "",
            "mint": row.get("mint") or "",
            "pre": amt,
            "post": 0,
        }
    for row in post_rows:
        idx = row.get("accountIndex")
        if idx is None:
            continue
        ii = int(idx)
        amt = int((row.get("uiTokenAmount") or {}).get("amount") or 0)
        if ii in accts:
            accts[ii]["post"] = amt
        else:
            accts[ii] = {
                "owner": row.get("owner") or "",
                "mint": row.get("mint") or "",
                "pre": 0,
                "post": amt,
            }

    by_owner: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for info in accts.values():
        if info["owner"]:
            by_owner[str(info["owner"])].append(info)

    for owner_accts in by_owner.values():
        in_cands = [
            a for a in owner_accts
            if a["mint"] == input_mint and (a["post"] - a["pre"]) > 0
        ]
        out_cands = [
            a for a in owner_accts
            if a["mint"] == output_mint and (a["pre"] - a["post"]) > 0
        ]
        if not in_cands or not out_cands:
            continue
        # Pick vault accounts closest to swap gross amounts
        best_in = min(in_cands, key=lambda a: abs((a["post"] - a["pre"]) - gross_in))
        best_out = min(out_cands, key=lambda a: abs((a["pre"] - a["post"]) - gross_out))
        d_in = best_in["post"] - best_in["pre"]
        d_out = best_out["pre"] - best_out["post"]
        r_in = float(best_in["pre"])
        r_out = float(best_out["pre"])
        if d_in <= 0 or d_out <= 0 or r_in <= 0 or r_out <= d_out:
            continue
        if not (0.75 * gross_in <= d_in <= 1.25 * gross_in):
            continue
        if not (0.75 * gross_out <= d_out <= 1.25 * gross_out):
            continue
        eff = (r_in * float(d_out)) / (float(d_in) * (r_out - float(d_out)))
        fee_bps = (1.0 - eff) * 10_000.0
        if 0.0 <= fee_bps <= 500.0:
            return r_in, r_out, fee_bps
    return None


def _compute_joint_did_covariance(
    y_all: dict[tuple[str, int], float],
    cohort_by_leader: dict[str, int | None],
    did_rows: list[dict[str, Any]],
    *,
    epoch_bin_width: int = 10,
    max_bin: int = 6,
    n_boot: int = 999,
    seed: int = 20261207,
) -> dict[str, Any]:
    """Build 12x12 joint wild-bootstrap covariance & Rambachan-Roth relative-magnitude sensitivity."""
    epochs_present = sorted({ep for _, ep in y_all})
    treated_leaders = {l: g for l, g in cohort_by_leader.items() if g is not None}

    rel_clusters: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    all_leaders_in_es: set[str] = set()
    for leader_i, g in treated_leaders.items():
        pre_eps = [ep for ep in epochs_present if ep < g and (leader_i, ep) in y_all]
        if not pre_eps:
            continue
        base_ep = pre_eps[-1]
        y_i_base = y_all[(leader_i, base_ep)]
        for t in epochs_present:
            if (leader_i, t) not in y_all:
                continue
            rbin = int(round((t - g) / float(epoch_bin_width)))
            rbin = max(-max_bin, min(max_bin, rbin))
            if t < g and rbin >= 0:
                rbin = -1
            elif t >= g and rbin < 0:
                rbin = 0
            if rbin == -1 and t < g:
                continue
            ctrl_diffs: list[float] = []
            for leader_j, g_j in cohort_by_leader.items():
                if g_j is not None and g_j <= max(t, g):
                    continue
                if (leader_j, t) in y_all and (leader_j, base_ep) in y_all:
                    ctrl_diffs.append(y_all[(leader_j, t)] - y_all[(leader_j, base_ep)])
            if not ctrl_diffs:
                continue
            did_val = (y_all[(leader_i, t)] - y_i_base) - _mean(ctrl_diffs)
            rel_clusters[rbin][leader_i].append(did_val)
            all_leaders_in_es.add(leader_i)

    nonref_rows = [r for r in did_rows if int(r["rel_epoch"]) != -1]
    bins = [int(r["rel_epoch"]) for r in nonref_rows]
    point_ests = {k: _mean([_mean(v) for v in rel_clusters[k].values()]) if rel_clusters[k] else float(r["att"]) for k, r in zip(bins, nonref_rows)}

    # Joint Rademacher wild cluster bootstrap draws sharing leader sign across all 12 event-time bins
    rng = random.Random(seed)
    leaders_sorted = sorted(all_leaders_in_es)
    leader_bin_means: dict[int, list[tuple[str, float]]] = {}
    for k in bins:
        leader_bin_means[k] = [(l, _mean(vals)) for l, vals in rel_clusters[k].items()]

    draws: dict[int, list[float]] = {k: [] for k in bins}
    for _ in range(n_boot):
        signs = {l: (1.0 if rng.random() < 0.5 else -1.0) for l in leaders_sorted}
        for k in bins:
            entries = leader_bin_means[k]
            mu_k = point_ests[k]
            if not entries:
                draws[k].append(0.0)
            else:
                draws[k].append(mu_k + _mean([mu_k + signs[l] * (val - mu_k) - mu_k for l, val in entries]))

    m = len(bins)
    cov = [[0.0] * m for _ in range(m)]
    means_draw = {k: _mean(draws[k]) for k in bins}
    for i, ki in enumerate(bins):
        for j in range(i, m):
            kj = bins[j]
            c = sum((draws[ki][b] - means_draw[ki]) * (draws[kj][b] - means_draw[kj]) for b in range(n_boot)) / float(max(1, n_boot - 1))
            cov[i][j] = c
            cov[j][i] = c

    audit = audit_relative_magnitude_inputs(nonref_rows, cov)

    # Rambachan-Roth Delta^RM(M_bar) breakdown for post-average theta = (1/7)*sum_{k=0..6} tau_k
    pre_bins = [k for k in bins if k < -1]
    post_bins = [k for k in bins if k >= 0]
    max_pre_dev = max((abs(float(r["att"])) for r in nonref_rows if int(r["rel_epoch"]) in pre_bins), default=0.0)
    post_idx = [bins.index(k) for k in post_bins]
    post_est = _mean([float(r["att"]) for r in nonref_rows if int(r["rel_epoch"]) in post_bins])
    n_post = max(1, len(post_idx))
    w_post = 1.0 / n_post
    var_post = sum(cov[i][j] * w_post * w_post for i in post_idx for j in post_idx)
    se_post = math.sqrt(max(0.0, var_post))
    avg_horizon_steps = _mean([float(k + 1) for k in post_bins]) if post_bins else 1.0
    mbar_post_avg = max(0.0, (abs(post_est) - Z_95 * se_post) / max(1e-9, max_pre_dev * avg_horizon_steps))

    # Also compute breakdown specifically for rel=+2 (the single post bin with CI excluding zero)
    mbar_rel2 = 0.0
    if 2 in bins:
        idx2 = bins.index(2)
        est2 = next(float(r["att"]) for r in nonref_rows if int(r["rel_epoch"]) == 2)
        se2 = math.sqrt(max(0.0, cov[idx2][idx2]))
        mbar_rel2 = max(0.0, (abs(est2) - Z_95 * se2) / max(1e-9, max_pre_dev * 3.0))

    # Overall ATT breakdown across the 95% CI [post_lo, post_hi] from summary (already covers zero -> 0.0)
    return {
        "covariance_audit": audit,
        "event_bins": bins,
        "covariance_matrix": [[round(v, 6) for v in row] for row in cov],
        "max_pre_deviation_abs": round(max_pre_dev, 4),
        "post_avg_att": round(post_est, 4),
        "post_avg_se": round(se_post, 4),
        "post_avg_ci95": [round(post_est - Z_95 * se_post, 4), round(post_est + Z_95 * se_post, 4)],
        "mbar_post_avg": round(mbar_post_avg, 4),
        "mbar_rel_p2": round(mbar_rel2, 4),
        "mbar_overall_did": 0.0,
    }


from m6_adaptive_bounds import evaluate_r1_adaptive as _evaluate_r1_adaptive
from m6_adaptive_bounds import evaluate_r3_adaptive as _evaluate_r3_adaptive
from m6_mcp_replay import MCP_REPLAY_VERSION, evaluate_mcp_slot
from m6_usd_units import UNITS_VERSION, slot_in_micro_usd


def _evaluate_r2_adaptive(
    s: ReplaySlot,
    w_ms: int,
    slot_ms: float,
) -> tuple[float, int, int]:
    """Adaptive attacker under R2 FBA shifts legs to b-1 and b+1 batches around victim."""
    buckets: dict[int, list[ReplaySwap]] = defaultdict(list)
    frontruns: list[ReplaySwap] = []
    backruns: list[ReplaySwap] = []
    victim_batches: list[int] = []
    for sw in s.swaps:
        b = int(sw.arrival_ms // w_ms)
        if sw.role == "attacker_front":
            frontruns.append(sw)
        elif sw.role == "attacker_back":
            backruns.append(sw)
        else:
            if sw.role == "victim":
                victim_batches.append(b)
            buckets[b].append(sw)

    if not victim_batches:
        return 0.0, 0, len(s.swaps)

    v_min_b = min(victim_batches)
    v_max_b = max(victim_batches)
    max_b = max(0, int((slot_ms - 1e-6) // w_ms))
    for sw in frontruns:
        orig_b = int(sw.arrival_ms // w_ms)
        target_b = max(0, min(orig_b, v_min_b - 1))
        buckets[target_b].append(sw)
    for sw in backruns:
        orig_b = int(sw.arrival_ms // w_ms)
        target_b = min(max_b, max(orig_b, v_max_b + 1))
        buckets[target_b].append(sw)

    sim_pool = s.initial_pool.clone()
    clean_pool = s.initial_pool.clone()
    total_loss = 0.0
    total_fail = 0
    total_swaps = 0
    for b in sorted(buckets):
        loss, fail, tot = _execute_fba_batch(sim_pool, clean_pool, buckets[b])
        total_loss += loss
        total_fail += fail
        total_swaps += tot
    return total_loss, total_fail, total_swaps


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--j1-root", type=Path, required=True)
    ap.add_argument("--leader-cache", type=Path, required=True)
    ap.add_argument("--bam-csv", type=Path, required=True)
    ap.add_argument("--jito-cache", type=Path, required=True)
    ap.add_argument("--did-csv", type=Path, required=True)
    ap.add_argument("--did-summary", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--lemma1-margin", type=int, default=8)
    args = ap.parse_args()

    t_start = time.monotonic()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "pipeline_info.json").write_text(json.dumps(pipeline_info(), indent=2) + "\n", encoding="utf-8")

    range_dirs = discover_j1_range_dirs(args.j1_root)
    print(f"[CLOSURE] Found {len(range_dirs)} finalized Tier-B ranges", flush=True)

    leader_cache_raw = json.loads(args.leader_cache.read_text(encoding="utf-8"))
    turn_leader: dict[int, str] = {int(k): str(v) for k, v in leader_cache_raw.items()}
    bam_map, first_bam_map = load_bam_adoption_map(args.bam_csv)

    jito_tx_map: dict[str, str | None] = {}
    if args.jito_cache.exists():
        jito_tx_map = json.loads(args.jito_cache.read_text(encoding="utf-8")).get("tx_to_bundle", {})

    # Aggregators across all 546 clusters
    total_interior_slots = 0
    leader_slot_counts: Counter[str] = Counter()
    leader_ep_agg: dict[tuple[str, int], dict[str, Any]] = {}
    leader_ep_slots: dict[tuple[str, int], int] = defaultdict(int)
    leader_ep_token_counts: dict[tuple[str, int], Counter[str]] = defaultdict(Counter)
    leader_ep_pool_counts: dict[tuple[str, int], Counter[str]] = defaultdict(Counter)

    # Hourly aggregator for SIMD-0525 wall-clock dose-response
    hourly_swaps_total: Counter[int] = Counter()
    hourly_wsol_usdc_prices: dict[int, list[float]] = defaultdict(list)
    hourly_log_sizes: dict[int, list[float]] = defaultdict(list)
    hourly_val_cells: dict[tuple[str, int, int], dict[str, Any]] = {}

    # Epoch median WSOL/USDC USD price (USDC raw * 1e-6 per WSOL lamport * 1e-9 -> USDC per SOL)
    epoch_sol_prices: dict[int, list[float]] = defaultdict(list)

    # Step 2 deduplicated W=8 cases across all 546 Tier-B clusters
    dedup_w8_cases: dict[tuple[int, int, str, str], dict[str, Any]] = {}

    # Step 5 R0 candidate pool-slots
    r0_decoded_slots_checked = 0
    r0_decoded_slots_passed = 0
    r0_sandwich_slots: list[ReplaySlot] = []
    r0_sandwich_meta: list[dict[str, Any]] = []

    sandwich_wallets: set[str] = set()
    cfg_w48 = M302Config(windows=(4, 8))

    for idx, rdir in enumerate(range_dirs):
        st = pq.read_table(rdir / "slots.parquet", columns=["epoch", "slot", "block_status", "block_time_unix", "transaction_count"])
        ep_col = st["epoch"].to_pylist()
        sl_col = st["slot"].to_pylist()
        bs_col = st["block_status"].to_pylist()
        bt_col = st["block_time_unix"].to_pylist()
        tc_col = st["transaction_count"].to_pylist()
        if not sl_col:
            continue
        s_min, s_max = min(sl_col), max(sl_col)
        lo, hi = s_min + args.lemma1_margin, s_max - args.lemma1_margin
        ep = int(ep_col[0])
        slot_ms = slot_time_ms_for_epoch(ep)

        slot_time_map: dict[int, int] = {}
        slot_txcount_map: dict[int, int] = {}
        present_interior_slots: set[int] = set()
        for sl, bs, bt, tc in zip(sl_col, bs_col, bt_col, tc_col):
            sli = int(sl)
            if lo <= sli <= hi and bs == "present":
                present_interior_slots.add(sli)
                total_interior_slots += 1
                lid = turn_leader.get(sli // 4)
                if lid:
                    leader_slot_counts[lid] += 1
                    leader_ep_slots[(lid, ep)] += 1
                if bt is not None:
                    slot_time_map[sli] = int(bt)
                slot_txcount_map[sli] = int(tc or 100)

        events, _ = extract_swaps_from_range_dir(rdir)
        interior_events = [ev for ev in events if lo <= int(ev.slot) <= hi]
        cases_by_w, _ = detect_cross_slot_and_evasive(interior_events, cfg_w48)

        # W=8 cases across Tier-B for Step 2, Step 4 panel, and Replay role tagging
        w8_interior_cases = [c for c in cases_by_w[8] if lo <= int(c.victim_slot) <= hi]
        w4_interior_cases = [c for c in cases_by_w[4] if lo <= int(c.victim_slot) <= hi]

        # Collect sandwich wallets from W=4 (matching run_tierb_bam_did.py) and index W=8 cases
        for c in w4_interior_cases:
            if c.attacker_frontrun:
                sandwich_wallets.add(str(c.attacker_frontrun))
            if c.attacker_backrun:
                sandwich_wallets.add(str(c.attacker_backrun))

        slot_pool_roles: dict[tuple[int, str], dict[str, str]] = defaultdict(dict)
        for c in w8_interior_cases:
            cd = c.to_dict()
            vslot = int(cd["victim_slot"])
            pool_id = str(cd.get("pool") or "")
            vsig = str(cd.get("victim_sig") or "")
            lid = turn_leader.get(vslot // 4)
            dedup_key = (ep, vslot, pool_id, vsig or str(cd.get("victim") or ""))
            if dedup_key not in dedup_w8_cases:
                cd["_leader_id"] = lid
                dedup_w8_cases[dedup_key] = cd
            if pool_id:
                slot_pool_roles[(vslot, pool_id)][vsig] = "victim"
                for fs in cd.get("frontrun_sigs") or []:
                    slot_pool_roles[(vslot, pool_id)][str(fs)] = "attacker_front"
                for bs in cd.get("backrun_sigs") or []:
                    slot_pool_roles[(vslot, pool_id)][str(bs)] = "attacker_back"

        # Leader-epoch panel & hourly panel accumulation
        sig_to_swap_meta: dict[str, dict[str, Any]] = {}
        for ev in interior_events:
            sli = int(ev.slot)
            lid = turn_leader.get(sli // 4)
            if not lid:
                continue
            trader = str(ev.trader or ev.fee_payer)
            is_retail = trader not in sandwich_wallets

            row = leader_ep_agg.setdefault(
                (lid, ep),
                {
                    "leader_id": lid,
                    "epoch": ep,
                    "stake_lamports": 1_000_000_000,
                    "bam_connected": bam_map.get((lid, ep)),
                    "first_bam_epoch": first_bam_map.get(lid),
                    "eligible_swaps_all": 0,
                    "eligible_swaps_retail": 0,
                    "sandwiches_same_slot": 0,
                    "sandwiches_cross_slot": 0,
                    "sandwiches_evasive": 0,
                    "sandwiches_retail_total": 0,
                    "snipe_first_slot_pct": None,
                    "log_volume": 0.0,
                    "sol_volatility": 0.0,
                    "new_launchpad_tokens": 0,
                },
            )
            row["eligible_swaps_all"] += 1
            if is_retail:
                row["eligible_swaps_retail"] += 1
                leader_ep_token_counts[(lid, ep)][str(ev.token_in)] += 1
                leader_ep_token_counts[(lid, ep)][str(ev.token_out)] += 1
                leader_ep_pool_counts[(lid, ep)][str(ev.pool or "unknown")] += 1

            # Record epoch WSOL/USDC price & hourly metrics
            bt = ev.block_time_unix or slot_time_map.get(sli)
            if bt is not None:
                h_unix = (int(bt) // 3600) * 3600
                hourly_swaps_total[h_unix] += 1
                if ev.amount_in > 0:
                    hourly_log_sizes[h_unix].append(math.log1p(float(ev.amount_in)))
                if {ev.token_in, ev.token_out} == {WSOL_MINT, USDC_MINT} and ev.amount_in > 0 and ev.amount_out > 0:
                    if ev.token_in == WSOL_MINT:
                        px = (ev.amount_out / 1e6) / (ev.amount_in / 1e9)
                    else:
                        px = (ev.amount_in / 1e6) / (ev.amount_out / 1e9)
                    if 10.0 <= px <= 1000.0:
                        hourly_wsol_usdc_prices[h_unix].append(math.log(px))
                        epoch_sol_prices[ep].append(px)
                hcell = hourly_val_cells.setdefault(
                    (lid, ep, h_unix),
                    {
                        "timestamp_unix": h_unix,
                        "validator_id": lid,
                        "slot_ms": slot_ms,
                        "swaps": 0,
                        "same": 0,
                        "cross": 0,
                    },
                )
                hcell["swaps"] += 1

        for c in w4_interior_cases:
            cd = c.to_dict()
            vslot = int(cd["victim_slot"])
            lid = turn_leader.get(vslot // 4)
            if not lid or (lid, ep) not in leader_ep_agg:
                continue
            row = leader_ep_agg[(lid, ep)]
            pat = str(cd.get("pattern") or "").lower()
            vslot_c = int(cd.get("victim_slot") or 0)
            fslot_c = int(cd.get("frontrun_slot") or vslot_c)
            bslot_c = int(cd.get("backrun_slot") or vslot_c)
            if "evasive" in pat or "h3" in pat:
                row["sandwiches_evasive"] += 1
            elif fslot_c == vslot_c == bslot_c:
                row["sandwiches_same_slot"] += 1
            else:
                row["sandwiches_cross_slot"] += 1
            row["sandwiches_retail_total"] += 1

            bt = slot_time_map.get(vslot)
            if bt is not None:
                h_unix = (int(bt) // 3600) * 3600
                hcell = hourly_val_cells.get((lid, ep, h_unix))
                if hcell is not None:
                    if fslot_c == vslot_c == bslot_c and "h3" not in pat:
                        hcell["same"] += 1
                    else:
                        hcell["cross"] += 1

        # Step 5: Read decoded CPMM swaps in this range for real R0 vault reconstruction
        sw_tbl = pq.read_table(
            rdir / "swaps.parquet",
            columns=[
                "slot",
                "tx_index",
                "signature",
                "pool",
                "input_mint",
                "output_mint",
                "input_amount_raw",
                "output_amount_raw",
                "minimum_output_amount_raw",
                "decode_status",
            ],
        ).to_pylist()
        dec_swaps = [
            r for r in sw_tbl
            if r.get("decode_status") == "decoded"
            and lo <= int(r["slot"]) <= hi
            and int(r.get("input_amount_raw") or 0) > 0
            and int(r.get("output_amount_raw") or 0) > 0
            and r.get("pool")
        ]
        if dec_swaps:
            dec_sigs = {str(r["signature"]) for r in dec_swaps}
            tx_tbl = pq.read_table(
                rdir / "transactions.parquet",
                columns=["signature", "transaction_status", "pre_token_balances_json", "post_token_balances_json"],
            ).to_pylist()
            tx_bal_by_sig = {
                str(r["signature"]): r
                for r in tx_tbl
                if str(r["signature"]) in dec_sigs and r.get("transaction_status") == "success"
            }
            by_pool_slot: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
            for r in dec_swaps:
                if str(r["signature"]) in tx_bal_by_sig:
                    by_pool_slot[(int(r["slot"]), str(r["pool"]))].append(r)

            for (sli, pool_id), pool_swaps in by_pool_slot.items():
                pool_swaps.sort(key=lambda r: int(r["tx_index"]))
                first_sw = pool_swaps[0]
                trow = tx_bal_by_sig[str(first_sw["signature"])]
                parsed = _parse_vault_pre_reserves(
                    trow.get("pre_token_balances_json"),
                    trow.get("post_token_balances_json"),
                    str(first_sw["input_mint"]),
                    str(first_sw["output_mint"]),
                    int(first_sw["input_amount_raw"]),
                    int(first_sw["output_amount_raw"]),
                )
                if parsed is None:
                    continue
                r0_decoded_slots_checked += 1
                r_in_0, r_out_0, fee_bps_0 = parsed
                mint_a, mint_b = sorted((str(first_sw["input_mint"]), str(first_sw["output_mint"])))
                if str(first_sw["input_mint"]) == mint_a:
                    init_pool = CPMMPool(reserve_base=r_in_0, reserve_quote=r_out_0, fee_bps=fee_bps_0)
                else:
                    init_pool = CPMMPool(reserve_base=r_out_0, reserve_quote=r_in_0, fee_bps=fee_bps_0)

                # Validate R0 across all decoded swaps on this (slot, pool)
                sim = init_pool.clone()
                rel_errs: list[float] = []
                tc_slot = max(len(pool_swaps), slot_txcount_map.get(sli, 100))
                replay_swaps: list[ReplaySwap] = []
                role_map = slot_pool_roles.get((sli, pool_id), {})
                for sw_idx, r in enumerate(pool_swaps):
                    sig = str(r["signature"])
                    direction = "base_to_quote" if str(r["input_mint"]) == mint_a else "quote_to_base"
                    amt_in = float(r["input_amount_raw"])
                    obs_out = float(r["output_amount_raw"])
                    min_out = float(r.get("minimum_output_amount_raw") or 0.0)
                    # Enforce valid CPMM output check against actual observed swap sequence
                    ok, rep_out, _ = sim.swap(direction, amt_in, 0.0)
                    if not ok or rep_out <= 0:
                        rel_errs.append(1.0)
                        break
                    rel_errs.append(abs(rep_out - obs_out) / obs_out)
                    role = role_map.get(sig, "benign")
                    arrival_ms = (float(r["tx_index"]) / float(tc_slot)) * float(slot_ms)
                    replay_swaps.append(
                        ReplaySwap(
                            tx_id=f"{sli}_{sw_idx}_{sig[:12]}",
                            role=role,
                            direction=direction,
                            amount_in=amt_in,
                            min_amount_out=min_out,
                            arrival_ms=arrival_ms,
                        )
                    )

                if len(rel_errs) == len(pool_swaps) and max(rel_errs) <= 0.002:
                    r0_decoded_slots_passed += 1
                    has_victim = any(sw.role == "victim" for sw in replay_swaps)
                    has_att = any(sw.role in ("attacker_front", "attacker_back") for sw in replay_swaps)
                    if has_victim and has_att:
                        lid = turn_leader.get(sli // 4)
                        r0_sandwich_slots.append(ReplaySlot(slot=sli, initial_pool=init_pool, swaps=replay_swaps))
                        r0_sandwich_meta.append(
                            {
                                "epoch": ep,
                                "slot": sli,
                                "pool": pool_id,
                                "slot_ms": slot_ms,
                                "leader_id": lid,
                                "base_mint": mint_a,
                                "quote_mint": mint_b,
                            }
                        )

        if (idx + 1) % 100 == 0 or (idx + 1) == len(range_dirs):
            print(
                f"[CLOSURE] {idx + 1}/{len(range_dirs)} ranges | w8_cases={len(dedup_w8_cases)} "
                f"| R0_pass={r0_decoded_slots_passed}/{r0_decoded_slots_checked} (sw_slots={len(r0_sandwich_slots)})",
                flush=True,
            )

    # =========================================================================
    # STEP 4 CLOSURE: Joint 12x12 BAM covariance + M_bar, Balance TVD, Wall-Clock Dose
    # =========================================================================
    panel = build_leader_epoch_panel(list(leader_ep_agg.values()))
    y_all: dict[tuple[str, int], float] = {}
    cohort_by_leader: dict[str, int | None] = {}
    balance_rows: list[dict[str, Any]] = []
    for r in panel:
        if r.bam_connected is None:
            continue
        cohort_by_leader[r.leader_id] = r.first_bam_epoch
        if r.y_all_per_10k is not None:
            y_all[(r.leader_id, r.epoch)] = r.y_all_per_10k
        sl_cnt = leader_ep_slots.get((r.leader_id, r.epoch), 0)
        if sl_cnt > 0:
            balance_rows.append(
                {
                    "epoch": r.epoch,
                    "bam_connected": r.bam_connected,
                    "retail_swaps_per_slot": r.eligible_swaps_retail / float(sl_cnt),
                    "token_counts": dict(leader_ep_token_counts.get((r.leader_id, r.epoch), {})),
                    "pool_counts": dict(leader_ep_pool_counts.get((r.leader_id, r.epoch), {})),
                }
            )

    did_rows: list[dict[str, Any]] = []
    with args.did_csv.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            did_rows.append(
                {
                    "rel_epoch": int(float(row["rel_epoch"])),
                    "att": float(row["att"]),
                    "lo": float(row["lo"]),
                    "hi": float(row["hi"]),
                }
            )

    mbar_res = _compute_joint_did_covariance(y_all, cohort_by_leader, did_rows)
    # The breakdown value 0.0 only holds when the overall DiD interval already covers zero.
    def _find(d: Any, key: str) -> Any:
        if isinstance(d, dict):
            if key in d:
                return d[key]
            return next((x for x in (_find(v, key) for v in d.values()) if x is not None), None)
        return None

    did_sum = json.loads(args.did_summary.read_text(encoding="utf-8"))
    ci_lo, ci_hi = _find(did_sum, "post_ci_lo"), _find(did_sum, "post_ci_hi")
    if ci_lo is None or ci_hi is None or not ci_lo <= 0.0 <= ci_hi:
        mbar_res["mbar_overall_did"] = None
    balance_res = compute_within_epoch_flow_balance(balance_rows)

    hourly_rows: list[dict[str, Any]] = []
    for (lid, ep, h_unix), hc in sorted(hourly_val_cells.items()):
        if hc["swaps"] < 5:
            continue
        pxs = hourly_wsol_usdc_prices.get(h_unix, [])
        if len(pxs) >= 2:
            vol = statistics.pstdev(pxs)
        else:
            szs = hourly_log_sizes.get(h_unix, [])
            vol = statistics.pstdev(szs) if len(szs) >= 2 else 0.0
        scale = 10_000.0 / float(hc["swaps"])
        hourly_rows.append(
            {
                "timestamp_unix": h_unix,
                "validator_id": lid,
                "slot_ms": hc["slot_ms"],
                "log_volume_per_hour": math.log1p(float(hourly_swaps_total[h_unix])),
                "sol_volatility_per_hour": vol,
                "same_per_10k": hc["same"] * scale,
                "cross_per_10k": hc["cross"] * scale,
                "snipe_first_slot_pct": None,
                "tip_share_pct": None,
            }
        )
    dose_wall_res = estimate_wall_clock_dose_response(hourly_rows, n_boot=999, seed=20261207)

    step4_out = {
        "closure_version": CLOSURE_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "rambachan_roth": mbar_res,
        "within_epoch_balance": balance_res,
        "wall_clock_dose_response": dose_wall_res,
        "hourly_panel_rows": len(hourly_rows),
        "elapsed_seconds": round(time.monotonic() - t_start, 2),
    }
    (args.out_dir / "step4_causal_closure.json").write_text(json.dumps(step4_out, indent=2) + "\n", encoding="utf-8")

    # =========================================================================
    # STEP 5 CLOSURE: Real R0-Verified Counterfactual Replay Frontier
    # =========================================================================
    # Real empirical validator flow shares from all resolved turns across 546 clusters
    total_leader_slots = sum(leader_slot_counts.values())
    leader_shares = [cnt / float(total_leader_slots) for _, cnt in leader_slot_counts.most_common()] if total_leader_slots > 0 else []

    # Empirical leader sandwich rates for R3 reputation penalty
    leader_total_swaps: Counter[str] = Counter()
    leader_total_sandwiches: Counter[str] = Counter()
    for (lid, _), r in leader_ep_agg.items():
        leader_total_swaps[lid] += int(r["eligible_swaps_all"])
        leader_total_sandwiches[lid] += int(r["sandwiches_same_slot"] + r["sandwiches_cross_slot"] + r["sandwiches_evasive"])
    leader_rates = {
        lid: (leader_total_sandwiches[lid] / float(leader_total_swaps[lid]))
        for lid in leader_total_swaps
        if leader_total_swaps[lid] >= 50
    }
    sorted_rates = sorted(leader_rates.values())
    p90_rate = sorted_rates[int(0.90 * len(sorted_rates))] if sorted_rates else 1.0
    anomalous_leaders = {lid for lid, rt in leader_rates.items() if rt >= p90_rate}

    replay_rows: list[dict[str, Any]] = []
    r0_victim_losses_usd: list[float] = []
    # Losses are summed over pools below, so every slot is first expressed in micro-USD.
    n_sandwich_slots_all = len(r0_sandwich_slots)
    slot_r0_losses: list[float] = []
    priced: list[tuple[ReplaySlot, dict[str, Any]]] = []
    for s, meta in zip(r0_sandwich_slots, r0_sandwich_meta):
        pxs = epoch_sol_prices.get(meta["epoch"])
        u = slot_in_micro_usd(s, meta["base_mint"], meta["quote_mint"], statistics.median(pxs) if pxs else None)
        if u is not None:
            priced.append((u, meta))
    r0_sandwich_slots = [x[0] for x in priced]
    r0_sandwich_meta = [x[1] for x in priced]
    if r0_sandwich_slots:
        t_rep = time.monotonic()
        r0_loss = 0.0
        r0_fail = 0
        r0_tot = 0
        for s, meta in zip(r0_sandwich_slots, r0_sandwich_meta):
            loss, fail, tot = _execute_sequence(s.initial_pool, s.swaps)
            r0_loss += loss
            r0_fail += fail
            r0_tot += tot
            slot_r0_losses.append(loss)
            if loss > 0:
                r0_victim_losses_usd.append(loss / 1e6)

        def _red(loss_v: float) -> float | None:
            return round((1.0 - loss_v / r0_loss) * 100.0, 2) if r0_loss > 0 else None

        def _fail(f: int, tot: int) -> float | None:
            return round((f / tot) * 100.0, 2) if tot > 0 else None

        replay_rows.append(
            {
                "rule": "R0",
                "param": "observed",
                "latency_ms": 0.0,
                "loss_red_static": 0.0,
                "loss_red_adaptive": 0.0,
                "fail_rate_pct": _fail(r0_fail, r0_tot),
            }
        )

        # R1: 100 random permutations per slot (static + cross-slot adaptive)
        rng = random.Random(20261207)
        rng_ad = random.Random(20261208)
        # v1.1.0: the adaptive attacker best-responds per slot, i.e. keeps the
        # observed strategy in a slot when spreading legs would extract less.
        n_sl = len(r0_sandwich_slots)
        r1_st_slot = [0.0] * n_sl
        r1_ad_slot = [0.0] * n_sl
        r1_fails = 0
        r1_tots = 0
        for _ in range(100):
            for si, s in enumerate(r0_sandwich_slots):
                perm = list(s.swaps)
                rng.shuffle(perm)
                l_st, f_st, tot_st = _execute_sequence(s.initial_pool, perm)
                r1_st_slot[si] += l_st / 100.0
                r1_fails += f_st
                r1_tots += tot_st
                l_ad, _, _ = _evaluate_r1_adaptive(s, rng_ad)
                r1_ad_slot[si] += l_ad / 100.0
        r1_st_red = _red(sum(r1_st_slot))
        r1_ad_red = _red(sum(max(a, b) for a, b in zip(r1_st_slot, r1_ad_slot)))
        replay_rows.append(
            {
                "rule": "R1",
                "param": "perm100",
                "latency_ms": 0.0,
                "loss_red_static": r1_st_red,
                "loss_red_adaptive": r1_ad_red,
                "fail_rate_pct": _fail(r1_fails, r1_tots),
            }
        )

        # R3: Real leader reputation down-weight on anomalous top-decile leaders (measured directly from slot_r0_losses)
        anom_loss = sum(l for l, m in zip(slot_r0_losses, r0_sandwich_meta) if m.get("leader_id") in anomalous_leaders)
        total_leader_swaps = sum(leader_total_swaps.values())
        anom_swap_share = (
            sum(leader_total_swaps[lid] for lid in anomalous_leaders) / float(total_leader_swaps)
            if total_leader_swaps > 0
            else 0.0
        )
        if r0_loss > 0:
            r3_st = round((0.5 * anom_loss / r0_loss) * 100.0, 2)
        else:
            r3_st = None
        r3_ad = _evaluate_r3_adaptive(r3_st, anom_swap_share)
        replay_rows.append(
            {
                "rule": "R3",
                "param": "top10pct_leader_50pct_downweight",
                "latency_ms": 0.0 if r3_st is not None else None,
                "loss_red_static": r3_st,
                "loss_red_adaptive": r3_ad,
                "fail_rate_pct": _fail(r0_fail, r0_tot) if r3_st is not None else None,
            }
        )

        # R2: FBA uniform-price clearing at w = 50, 100, 200, 400 ms (latency = w/2)
        for w_ms in (50, 100, 200, 400):
            r2_st_loss = 0.0
            r2_st_fail = 0
            r2_st_tot = 0
            r2_ad_loss = 0.0
            for s, meta in zip(r0_sandwich_slots, r0_sandwich_meta):
                buckets: dict[int, list[ReplaySwap]] = defaultdict(list)
                for sw in s.swaps:
                    buckets[int(sw.arrival_ms // w_ms)].append(sw)
                sim_p = s.initial_pool.clone()
                cln_p = s.initial_pool.clone()
                slot_st_loss = 0.0
                for b in sorted(buckets):
                    ls, fl, tt = _execute_fba_batch(sim_p, cln_p, buckets[b])
                    slot_st_loss += ls
                    r2_st_fail += fl
                    r2_st_tot += tt
                r2_st_loss += slot_st_loss
                lad, _, _ = _evaluate_r2_adaptive(s, w_ms, float(meta["slot_ms"]))
                # Per-slot best response of the adaptive attacker (v1.1.0).
                r2_ad_loss += max(slot_st_loss, lad)
            st_red = _red(r2_st_loss)
            ad_red = _red(r2_ad_loss)
            replay_rows.append(
                {
                    "rule": "R2",
                    "param": f"w{w_ms}",
                    "latency_ms": float(w_ms) / 2.0,
                    "loss_red_static": st_red,
                    "loss_red_adaptive": ad_red,
                    "fail_rate_pct": _fail(r2_st_fail, r2_st_tot),
                }
            )

        # R4: multiple concurrent proposers, replayed on every R0-verified slot
        # (replay/m6_mcp_replay.py). Weights are the empirical slot shares of the
        # top-k leaders; 100 routing draws per slot; latency is not modelled.
        for k in (2, 4, 8):
            top_shares = leader_shares[:k]
            s_sum = sum(top_shares)
            if len(top_shares) < k or s_sum <= 0:
                continue
            weights = [sh / s_sum for sh in top_shares]
            rng_mcp = random.Random(20261211 + k)
            r4_st_loss = 0.0
            r4_ad_loss = 0.0
            r4_fail = 0
            r4_tot = 0
            for s in r0_sandwich_slots:
                res = evaluate_mcp_slot(s, weights, rng_mcp, draws=100)
                r4_st_loss += res["loss_static"]
                r4_ad_loss += res["loss_adaptive"]
                r4_fail += int(res["fail"])
                r4_tot += int(res["total"])
            replay_rows.append(
                {
                    "rule": "R4",
                    "param": f"k{k}",
                    "latency_ms": None,
                    "loss_red_static": _red(r4_st_loss),
                    "loss_red_adaptive": _red(r4_ad_loss),
                    "fail_rate_pct": _fail(r4_fail, r4_tot),
                    "weights": [round(w, 6) for w in weights],
                    "replay_version": MCP_REPLAY_VERSION,
                }
            )

        write_replay_frontier_csv(replay_rows, args.out_dir / "replay_frontier_real.csv")
        replay_elapsed_s = time.monotonic() - t_rep
    else:
        replay_elapsed_s = 0.0

    step5_out = {
        "closure_version": CLOSURE_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "total_interior_slots": total_interior_slots,
        "r0_decoded_pool_slots_checked": r0_decoded_slots_checked,
        "r0_decoded_pool_slots_passed_02pct": r0_decoded_slots_passed,
        "r0_pass_rate_pct": round((r0_decoded_slots_passed / r0_decoded_slots_checked) * 100.0, 2) if r0_decoded_slots_checked else 0.0,
        "r0_verified_sandwich_slots": n_sandwich_slots_all,
        "r0_sandwich_slots_priced": len(r0_sandwich_slots),
        "loss_unit": "USD at each pool's price before the slot",
        "loss_units_version": UNITS_VERSION,
        "slot_losses_usd": [
            {"epoch": m["epoch"], "slot": m["slot"], "pool": m["pool"], "loss_usd": round(x / 1e6, 6)}
            for x, m in zip(slot_r0_losses, r0_sandwich_meta)
        ],
        "e3_slots_millions": round(r0_decoded_slots_passed / 1_000_000.0, 4),
        "r0_sandwich_slots_total_interior_millions": round(total_interior_slots / 1_000_000.0, 4),
        "r0_victim_loss_observed_usd": round(sum(r0_victim_losses_usd), 2),
        "r0_victim_loss_usd_cases": len(r0_victim_losses_usd),
        "replay_frontier_rows": replay_rows,
        "replay_elapsed_seconds": round(replay_elapsed_s, 2),
        "cost_replay_h": round(replay_elapsed_s / 3600.0, 4),
    }
    (args.out_dir / "step5_replay_closure.json").write_text(json.dumps(step5_out, indent=2) + "\n", encoding="utf-8")

    # =========================================================================
    # STEP 2 CLOSURE: Deduplicated W=8 interior detection stats across 546 clusters
    # =========================================================================
    same_cnt = cross_cnt = evasive_cnt = 0
    in_bnd_cnt = out_bnd_cnt = unk_bnd_cnt = 0
    uf = _UnionFind()
    case_records_for_conc: list[dict[str, Any]] = []
    case_leader_counts: Counter[str] = Counter()

    for cd in dedup_w8_cases.values():
        pat = str(cd.get("pattern") or "").lower()
        vslot_c = int(cd.get("victim_slot") or 0)
        fslot_c = int(cd.get("frontrun_slot") or vslot_c)
        bslot_c = int(cd.get("backrun_slot") or vslot_c)
        if "evasive" in pat or "h3" in pat:
            evasive_cnt += 1
        elif fslot_c == vslot_c == bslot_c:
            same_cnt += 1
        else:
            cross_cnt += 1

        vsig = str(cd.get("victim_sig") or "")
        if vsig and vsig in jito_tx_map:
            if jito_tx_map[vsig]:
                in_bnd_cnt += 1
            else:
                out_bnd_cnt += 1
        else:
            unk_bnd_cnt += 1

        wf = str(cd.get("attacker_frontrun") or "")
        wb = str(cd.get("attacker_backrun") or wf)
        if wf:
            uf.find(wf)
            if wb:
                uf.union(wf, wb)
            case_records_for_conc.append({"wf": wf, "wb": wb})
        if cd.get("_leader_id"):
            case_leader_counts[str(cd["_leader_id"])] += 1

    total_w8 = len(dedup_w8_cases)
    known_bnd = in_bnd_cnt + out_bnd_cnt
    linked_counts: Counter[str] = Counter(uf.find(r["wf"]) for r in case_records_for_conc)
    total_conc = sum(linked_counts.values())
    ranked_conc = linked_counts.most_common()
    shares_conc = [c / float(total_conc) for _, c in ranked_conc] if total_conc > 0 else []
    hhi_unit = sum(s * s for s in shares_conc)
    top5_op_pct = sum(shares_conc[:5]) * 100.0 if shares_conc else None

    total_led_cases = sum(case_leader_counts.values())
    top1_leader_pct = (case_leader_counts.most_common(1)[0][1] / float(total_led_cases) * 100.0) if total_led_cases > 0 else None

    step2_out = {
        "closure_version": CLOSURE_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "tierb_w8_dedup_cases": total_w8,
        "partition_exact": {
            "same_count": same_cnt,
            "cross_count": cross_cnt,
            "evasive_count": evasive_cnt,
            "e1_share_same_pct": round(same_cnt / float(total_w8) * 100.0, 2) if total_w8 else None,
            "e1_share_cross_pct": round(cross_cnt / float(total_w8) * 100.0, 2) if total_w8 else None,
            "e1_share_evasive_pct": round(evasive_cnt / float(total_w8) * 100.0, 2) if total_w8 else None,
        },
        "case_level_jito_bundle": {
            "confirmed_in_bundle": in_bnd_cnt,
            "confirmed_out_of_bundle": out_bnd_cnt,
            "unknown": unk_bnd_cnt,
            "known_denominator": known_bnd,
            "e1_outside_bundle_pct": round(out_bnd_cnt / float(known_bnd) * 100.0, 2) if known_bnd > 0 else None,
        },
        "concentration_linked_entity": {
            "cases": total_conc,
            "unique_entities": len(ranked_conc),
            "e1_hhi_op": round(hhi_unit, 4),
            "e1_top5_op_pct": round(top5_op_pct, 2) if top5_op_pct is not None else None,
        },
        "leader_concentration": {
            "resolved_cases": total_led_cases,
            "unique_leaders": len(case_leader_counts),
            "e1_leader_top_pct": round(top1_leader_pct, 2) if top1_leader_pct is not None else None,
        },
        "total_elapsed_seconds": round(time.monotonic() - t_start, 2),
    }
    (args.out_dir / "step2_e1_closure.json").write_text(json.dumps(step2_out, indent=2) + "\n", encoding="utf-8")
    print(f"[CLOSURE] DONE in {time.monotonic() - t_start:.1f}s -> {args.out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
