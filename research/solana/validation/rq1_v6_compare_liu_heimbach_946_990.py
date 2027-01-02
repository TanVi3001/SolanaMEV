#!/usr/bin/env python3
"""Head-to-Head Detector Comparison on Epochs 946-990 (3,284 Confirmatory Clusters):
SolMEV Strict Rule vs. Liu et al. [8] (arXiv:2612.13805v2) vs. Heimbach et al. [7] (arXiv:2609.28115v1).

Directly closes IEEE TDSC Reviewer #1's Baselines & Novelty critique on the 45-epoch overlap
(epochs 946-990, 3,284 64-slot clusters, 17.44M interior swaps):
  1. Faithful implementation of Liu et al. [8] Phase-1 Shape (HS1-HS3: w=8 slots, t=100 tx gap,
     eps=10%, multi-split, same-signer or shared-fee-payer) & Phase-2 Intent Recognition
     (cluster-scaled n_min=2 for 0.811% slot sampling fraction + win_rate >= 0.85 + median_FG <= 75,
     plus full sensitivity ladder n_min in {1, 2, 3, 5, 100} so sparse clusters do NOT handicap Liu).
  2. Faithful implementation of Heimbach et al. [7] H1 Structural (Solana App. B: span <= 8 slots,
     Tight T / Within-block Wide W / Cross-block Wide C, aggregate exit 0.99..1.01, dust >= 0.01 SOL,
     victim >= 1% of front & worse execution price) & H3 Bot Filter (cluster-scaled count >= 2,
     profit_rate >= 0.60, density >= 0.25, plus sensitivity ladder {1, 2, 5, 100}).
  3. Exact pairwise & 3-way agreement matrix (victim-level and bracket-level Jaccard/recall).
  4. Explicit loss decomposition separating decoding/multi-leg scope, wallet restriction
     (shared fee-payer vs same trader), adjacency/cross-slot span, and ratio/profitability gates.
  5. Within-slot 25-draw order-permutation chance-control gate (Eq. 1) evaluated identically across
     SolMEV, Liu in-slot (P1 & P2-scaled), and Heimbach in-slot (T, W, H3-scaled).
  6. Pre-committed SHA-256 blinded disagreement sample (N=30, seed=20270102) for independent review.
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import hashlib
import json
import math
import random
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
import m3_09_strict_round_trip as rt  # noqa: E402

SEED = 20270102
WSOL = rt.WSOL
DUST_SOL_LAMPORTS = 10_000_000  # 0.01 SOL (Heimbach App. B)


def _short_pool(pool: str) -> str:
    if len(pool) <= 22:
        return pool
    if pool.startswith("auth:"):
        parts = pool.split(":")
        if len(parts) >= 3:
            mints = parts[2].split("/")
            return f"auth:{parts[1][:6]}:{mints[0][:6]}/{mints[1][:6] if len(mints) > 1 else ''}"
    return f"{pool[:8]}...{pool[-6:]}"


def _entity_key(e: rt.Ev) -> str:
    """Link same-trader swaps; if trader != fee_payer, keep trader primary & track fee_payer link."""
    return e.trader or e.payer


def _detect_liu_pool(
    evs: list[rt.Ev],
    lo: int,
    hi: int,
    slot_max_txi: dict[int, int],
    w_slots: int = 8,
    t_gap: int = 100,
    eps: float = 0.10,
) -> list[dict]:
    """Liu et al. [8] Phase-1 Shape Detection (HS1-HS3) on one pool's sorted swaps.

    Links T_F and T_B via HS3(i) common trader OR HS3(ii) shared fee_payer.
    Note: HS3(iii) standalone non-swap SPL bridge transfers are outside swap-parquet scope.
    """
    n = len(evs)
    if n < 3:
        return []

    # Build entity-linked runs per (key, direction) where key is trader OR fee_payer.
    # To avoid double-counting when trader == fee_payer, we first link by trader (HS3-i),
    # then separately check signer-changing shared-payer brackets (HS3-ii) where trader differs.
    out: list[dict] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for link_mode in ("same_trader", "shared_payer"):
        by_ent: dict[str, list[int]] = C.defaultdict(list)
        for i, e in enumerate(evs):
            k = (e.trader or e.payer) if link_mode == "same_trader" else e.payer
            if k:
                by_ent[k].append(i)

        for ent, idxs in by_ent.items():
            if len(idxs) < 2:
                continue
            # Form multi-split runs (consecutive swaps in same direction within w_slots & t_gap)
            runs: list[list[int]] = []
            for idx in idxs:
                e = evs[idx]
                if runs:
                    prev = evs[runs[-1][-1]]
                    first = evs[runs[-1][0]]
                    pos_diff = (e.txi - prev.txi) if e.slot == prev.slot else (
                        (e.slot - prev.slot) * 500 + (e.txi - prev.txi)
                    )
                    if e.tin == prev.tin and (e.slot - first.slot) <= w_slots and pos_diff <= t_gap:
                        runs[-1].append(idx)
                        continue
                runs.append([idx])

            # Match each front run to next opposite-direction back run within w_slots
            for k in range(len(runs) - 1):
                a = runs[k]
                b = runs[k + 1]
                e_a0, e_al = evs[a[0]], evs[a[-1]]
                e_b0, e_bl = evs[b[0]], evs[b[-1]]
                if e_a0.tin == e_b0.tin:
                    continue
                span = e_bl.slot - e_a0.slot
                if span > w_slots:
                    continue
                # In shared_payer mode, only keep genuinely signer-changing pairs (HS3-ii)
                traders_ab = {evs[i].trader or evs[i].payer for i in a + b}
                if link_mode == "shared_payer" and len(traders_ab) <= 1:
                    continue
                payers_ab = {evs[i].payer for i in a + b}
                # Intervening victims strictly between T_F and T_B in same direction as T_F
                vics = [
                    j for j in range(a[-1] + 1, b[0])
                    if evs[j].tin == e_a0.tin
                    and (evs[j].trader or evs[j].payer) not in traders_ab
                    and evs[j].payer not in payers_ab
                ]
                if not vics:
                    continue
                v0 = evs[vics[0]]
                if not (lo <= v0.slot <= hi):
                    continue

                bought = sum(evs[i].aout for i in a)
                sold = sum(evs[i].ain for i in b)
                mx = max(bought, sold)
                if mx <= 0:
                    continue
                mismatch = abs(bought - sold) / mx
                if mismatch >= eps:
                    continue

                dedup_k = (e_a0.sig, v0.sig, e_bl.sig)
                if dedup_k in seen_keys:
                    continue
                seen_keys.add(dedup_k)

                xin = sum(evs[i].ain for i in a)
                xout = sum(evs[i].aout for i in b)
                gross_profit = xout - xin
                fees = sum({evs[i].sig: evs[i].fee for i in a + b}.values())
                net_p = gross_profit - (fees if e_a0.tin == WSOL else 0)

                # Liu Sec. 5.2 Frontrun Gap FG
                if v0.slot == e_al.slot:
                    fg = v0.txi - e_al.txi
                else:
                    fg = sum(slot_max_txi.get(s, 500) for s in range(e_al.slot, v0.slot)) + v0.txi - e_al.txi

                ent_id = f"P:{e_a0.payer}" if link_mode == "shared_payer" else f"T:{ent}"
                ratio = sold / bought if bought > 0 else 0.0
                out.append({
                    "pool": e_a0.pool,
                    "venue": e_a0.venue,
                    "entity": ent_id,
                    "link_mode": link_mode,
                    "signer_changing": int(len(traders_ab) > 1),
                    "multi_split": int(len(a) + len(b) > 2),
                    "span_slots": span,
                    "in_block": int(span == 0),
                    "same_leader_cb": int(span > 0 and (e_a0.slot // 4) == (e_bl.slot // 4)),
                    "fg": int(max(1, fg)),
                    "victim_gap_sameslot": (v0.txi - e_al.txi) if v0.slot == e_al.slot else None,
                    "tx_span": (e_bl.txi - e_a0.txi) if span == 0 else None,
                    "slot": v0.slot,
                    "sig_a": e_a0.sig,
                    "sig_v": v0.sig,
                    "sig_c": e_bl.sig,
                    "victim_sigs": [evs[j].sig for j in vics],
                    "profitable_gross": int(gross_profit > 0),
                    "profitable_net": int(net_p > 0),
                    "ratio": round(ratio, 6),
                    "has_multileg": int(any(evs[i].nlegs > 1 for i in a + b)),
                    "leg_sigs": [evs[i].sig for i in a + b],
                })
    return out


def _detect_heimbach_pool(
    evs: list[rt.Ev],
    lo: int,
    hi: int,
    max_span_slots: int = 8,
) -> list[dict]:
    """Heimbach et al. [7] H1 Structural Detector (Solana App. B rules) on one pool's sorted swaps.

    Solana App. B specifics:
      - Window: up to 2 leader rotations earlier (span <= 8 slots inside our 64-slot cluster).
      - Dust: ignore SOL-paying fronts < 0.01 SOL (10,000,000 lamports).
      - Amount match: back legs (each >= 0.5 * A_{f,out} or aggregate) summing to [0.99, 1.01] * A_{f,out}.
      - Victims: distinct wallet, same direction, strictly between front & first back leg,
        size >= 1% of front leg's input, executing at strictly worse price than front leg.
      - Types: T (same slot & tx_span==2), W (same slot & tx_span>=3), C (1 <= span <= 8).
      - Nested dedup: credit inner pair per (bot, victim).
    """
    n = len(evs)
    if n < 3:
        return []

    raw_cands: list[dict] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for link_mode in ("same_trader", "shared_payer"):
        by_ent: dict[str, list[int]] = C.defaultdict(list)
        for i, e in enumerate(evs):
            k = (e.trader or e.payer) if link_mode == "same_trader" else e.payer
            if k:
                by_ent[k].append(i)

        for ent, idxs in by_ent.items():
            if len(idxs) < 2:
                continue
            L = len(idxs)
            for p_i in range(L - 1):
                fi = idxs[p_i]
                f = evs[fi]
                if f.aout <= 0 or f.ain <= 0:
                    continue
                if f.tin == WSOL and f.ain < DUST_SOL_LAMPORTS:
                    continue

                # Accumulate opposite-direction back legs within max_span_slots
                back_idxs: list[int] = []
                cum_bin = 0
                for p_j in range(p_i + 1, L):
                    bi = idxs[p_j]
                    b = evs[bi]
                    if b.slot - f.slot > max_span_slots:
                        break
                    if b.tin == f.tin:
                        # Another front leg by same bot; stop extending this front to respect inner nesting
                        break
                    # Check relaxed per-leg or cumulative exit reaching 99%..101%
                    if not back_idxs and b.ain < 0.5 * f.aout:
                        # Allow staged multi-tx back-run if subsequent legs reach 99%
                        pass
                    back_idxs.append(bi)
                    cum_bin += b.ain
                    ratio = cum_bin / f.aout
                    if 0.99 <= ratio <= 1.01:
                        break
                    if ratio > 1.01:
                        back_idxs = []
                        break

                if not back_idxs:
                    continue
                ratio = cum_bin / f.aout
                if not (0.99 <= ratio <= 1.01):
                    continue

                first_bi = back_idxs[0]
                last_bi = back_idxs[-1]
                b_first = evs[first_bi]
                b_last = evs[last_bi]

                traders_fb = {f.trader or f.payer} | {evs[k].trader or evs[k].payer for k in back_idxs}
                if link_mode == "shared_payer" and len(traders_fb) <= 1:
                    continue
                payers_fb = {f.payer} | {evs[k].payer for k in back_idxs}

                # Solana App. B victim filter: strictly between front & FIRST back leg,
                # size >= 1% of front leg, strictly worse execution price (v.aout/v.ain < f.aout/f.ain)
                vics = []
                for j in range(fi + 1, first_bi):
                    v = evs[j]
                    if v.tin != f.tin or v.ain <= 0 or v.aout <= 0:
                        continue
                    if (v.trader or v.payer) in traders_fb or v.payer in payers_fb:
                        continue
                    if v.ain * 100 < f.ain:  # < 1% of front size
                        continue
                    if v.aout * f.ain >= f.aout * v.ain:  # not strictly worse price than front
                        continue
                    vics.append(j)
                if not vics:
                    continue

                v0 = evs[vics[0]]
                if not (lo <= v0.slot <= hi):
                    continue

                dedup_k = (f.sig, v0.sig, b_last.sig)
                if dedup_k in seen_keys:
                    continue
                seen_keys.add(dedup_k)

                span = b_last.slot - f.slot
                if span == 0:
                    tx_sp = b_last.txi - f.txi
                    htype = "T" if (tx_sp == 2 and len(back_idxs) == 1) else "W"
                else:
                    tx_sp = None
                    htype = "C"

                xout = sum(evs[k].aout for k in back_idxs)
                fees = sum({evs[k].sig: evs[k].fee for k in [fi] + back_idxs}.values())
                gross_profit = xout - f.ain
                net_p = gross_profit - (fees if f.tin == WSOL else 0)
                ent_id = f"P:{f.payer}" if link_mode == "shared_payer" else f"T:{ent}"

                raw_cands.append({
                    "pool": f.pool,
                    "venue": f.venue,
                    "entity": ent_id,
                    "link_mode": link_mode,
                    "signer_changing": int(len(traders_fb) > 1),
                    "htype": htype,
                    "span_slots": span,
                    "tx_span": tx_sp,
                    "victim_gap_sameslot": (v0.txi - f.txi) if v0.slot == f.slot else None,
                    "slot": v0.slot,
                    "sig_a": f.sig,
                    "sig_v": v0.sig,
                    "sig_c": b_last.sig,
                    "victim_sigs": [evs[j].sig for j in vics],
                    "profitable_gross": int(gross_profit > 0),
                    "profitable_net": int(net_p > 0),
                    "ratio": round(ratio, 6),
                    "has_multileg": int(f.nlegs > 1 or any(evs[k].nlegs > 1 for k in back_idxs)),
                    "leg_sigs": [f.sig] + [evs[k].sig for k in back_idxs],
                    "_inner_span": last_bi - fi,
                })

    # Nested dedup per (entity, victim_sig): keep tightest inner bracket
    best_by_ev: dict[tuple[str, str], dict] = {}
    for c in raw_cands:
        key = (c["entity"], c["sig_v"])
        prev = best_by_ev.get(key)
        if prev is None or c["_inner_span"] < prev["_inner_span"]:
            best_by_ev[key] = c

    out = []
    for c in best_by_ev.values():
        c.pop("_inner_span", None)
        out.append(c)
    return out


def _scan_cluster_946_990(args_tuple: tuple[str, int]) -> dict:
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
        return {}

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

    slot_max_txi: dict[int, int] = C.defaultdict(int)
    by_pool: dict[str, list[rt.Ev]] = C.defaultdict(list)
    ent_total_swaps: C.Counter = C.Counter()
    interior_swaps = 0

    for i in range(n):
        sl = int(slots[i])
        txi = int(txis[i])
        if txi > slot_max_txi[sl]:
            slot_max_txi[sl] = txi
        ev = rt.Ev(
            slot=sl,
            txi=txi,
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
        by_pool[ev.pool].append(ev)
        if lo <= sl <= hi:
            interior_swaps += 1
            t_ent = ev.trader or ev.payer
            if t_ent:
                ent_total_swaps[f"T:{t_ent}"] += 1
            if ev.payer:
                ent_total_swaps[f"P:{ev.payer}"] += 1

    solmev_cases: list[dict] = []
    solmev_other_tiers: C.Counter = C.Counter()
    liu_cases: list[dict] = []
    heim_cases: list[dict] = []

    # Permutation counters (n_perm draws of within-slot order permutation per pool)
    rng = random.Random((epoch * 1_000_003 + hash(p.name)) & 0x7FFFFFFF)
    perm_solmev = [0] * n_perm
    perm_liu_inslot = [0] * n_perm
    perm_liu_inslot_by_ent: list[C.Counter] = [C.Counter() for _ in range(n_perm)]
    perm_heim_T = [0] * n_perm
    perm_heim_W = [0] * n_perm
    perm_heim_inslot_by_ent: list[C.Counter] = [C.Counter() for _ in range(n_perm)]

    for pool, evs in by_pool.items():
        if len(evs) < 3:
            continue
        evs.sort(key=lambda e: (e.slot, e.txi))
        slot_counts = C.Counter(e.slot for e in evs)

        # 1. SolMEV strict rule
        for r in rt.round_trips(evs, max_span=8):
            t = rt.tier(evs, r)
            if not t:
                continue
            v_slot = evs[r.victims[0]].slot
            if not (lo <= v_slot <= hi):
                continue
            if t == "same_slot_adjacent":
                e0, v0, ex = evs[r.entry[0]], evs[r.victims[0]], evs[r.exit[-1]]
                solmev_cases.append({
                    "epoch": epoch,
                    "slot": v_slot,
                    "pool": pool,
                    "venue": e0.venue,
                    "entity": f"T:{r.wallet}",
                    "tx_span": ex.txi - e0.txi,
                    "slot_pool_swaps": int(slot_counts[v_slot]),
                    "sig_a": e0.sig,
                    "sig_v": v0.sig,
                    "sig_c": ex.sig,
                    "victim_sigs": [evs[j].sig for j in r.victims],
                    "ratio": round(float(r.ratio), 6),
                    "net_profit_raw": int(rt.net_profit(evs, r)),
                    "front_ain": int(e0.ain),
                    "is_wsol": int(e0.tin == WSOL),
                })
            else:
                solmev_other_tiers[t] += 1

        # 2. Liu Phase-1 Shape
        lc = _detect_liu_pool(evs, lo, hi, slot_max_txi)
        for x in lc:
            x["epoch"] = epoch
            x["slot_pool_swaps"] = int(slot_counts[x["slot"]])
        liu_cases.extend(lc)

        # 3. Heimbach H1 Structural
        hc = _detect_heimbach_pool(evs, lo, hi)
        for x in hc:
            x["epoch"] = epoch
            x["slot_pool_swaps"] = int(slot_counts[x["slot"]])
        heim_cases.extend(hc)

        # 4. Within-slot order permutation (Eq. 1) for in-slot rules (only pools with >=3 swaps in >=1 interior slot)
        hot_slots = [sl for sl, cnt in slot_counts.items() if cnt >= 3 and lo <= sl <= hi]
        if hot_slots and n_perm > 0:
            # Group events strictly by interior hot slots for exact within-slot permutation
            slot_ev_lists = {sl: [e for e in evs if e.slot == sl] for sl in hot_slots}
            for d in range(n_perm):
                for sl, sevs in slot_ev_lists.items():
                    # Permute transaction order within slot sl preserving realized tx_index positions!
                    txis_orig = [e.txi for e in sevs]
                    perm_idx = list(range(len(sevs)))
                    rng.shuffle(perm_idx)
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
                        for pos, j in enumerate(perm_idx)
                    ]
                    # SolMEV strict on permuted slot
                    for r in rt.round_trips(pevs, max_span=0):
                        if rt.tier(pevs, r) == "same_slot_adjacent":
                            perm_solmev[d] += 1
                    # Liu in-slot (w_slots=0) on permuted slot
                    pl = _detect_liu_pool(pevs, sl, sl, slot_max_txi, w_slots=0)
                    perm_liu_inslot[d] += len(pl)
                    for x in pl:
                        perm_liu_inslot_by_ent[d][x["entity"]] += 1
                    # Heimbach in-slot (max_span_slots=0) on permuted slot
                    ph = _detect_heimbach_pool(pevs, sl, sl, max_span_slots=0)
                    for x in ph:
                        if x["htype"] == "T":
                            perm_heim_T[d] += 1
                        else:
                            perm_heim_W[d] += 1
                        perm_heim_inslot_by_ent[d][x["entity"]] += 1

    return {
        "epoch": epoch,
        "interior_swaps": interior_swaps,
        "solmev": solmev_cases,
        "solmev_other_tiers": dict(solmev_other_tiers),
        "liu": liu_cases,
        "heim": heim_cases,
        "ent_total_swaps": dict(ent_total_swaps),
        "perm_solmev": perm_solmev,
        "perm_liu_inslot": perm_liu_inslot,
        "perm_liu_inslot_by_ent": [dict(c) for c in perm_liu_inslot_by_ent],
        "perm_heim_T": perm_heim_T,
        "perm_heim_W": perm_heim_W,
        "perm_heim_inslot_by_ent": [dict(c) for c in perm_heim_inslot_by_ent],
    }


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _perm_summary(obs: int, draws: list[int]) -> dict:
    vals = sorted(float(x) for x in draws)
    n = len(vals)
    mean = sum(vals) / n if n else 0.0
    sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    ratio = round(obs / mean, 3) if mean > 0 else None
    ci_lo = _quantile(vals, 0.025)
    ci_hi = _quantile(vals, 0.975)
    return {
        "obs": int(obs),
        "perm_mean": round(mean, 2),
        "perm_sd": round(sd, 2),
        "perm_ci95": [round(ci_lo, 2), round(ci_hi, 2)],
        "obs_over_perm": ratio,
        "passes_5x_gate": bool(ratio is not None and ratio >= 5.0),
    }


def _decompose_missed_by_solmev(cands: list[dict], solmev_vkeys: set[tuple[str, str]]) -> dict:
    """Waterfall decomposition explaining why comparator detections are not flagged by SolMEV."""
    counts = C.Counter()
    for c in cands:
        if any((c["pool"], vs) in solmev_vkeys for vs in c["victim_sigs"]):
            counts["matched_solmev"] += 1
            continue
        if c["span_slots"] > 0:
            counts["1_cross_slot_span_gt_0"] += 1
        elif c.get("signer_changing"):
            counts["2_wallet_restriction_shared_payer"] += 1
        elif c.get("has_multileg"):
            counts["3_decoding_multileg_nlegs_gt_1"] += 1
        elif c.get("victim_gap_sameslot") is None or c["victim_gap_sameslot"] > rt.MAX_VICTIM_GAP:
            counts["4_adjacency_rule_gap_gt_5"] += 1
        elif not (rt.RATIO_MIN <= c["ratio"] <= rt.RATIO_MAX):
            counts["5_ratio_outside_0.95_1.00"] += 1
        elif not c["profitable_net"]:
            counts["6_non_positive_net_profit_after_fees"] += 1
        else:
            counts["7_other_run_merge_or_ordering"] += 1
    return dict(counts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm-events", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--ep-min", type=int, default=946)
    ap.add_argument("--ep-max", type=int, default=990)
    ap.add_argument("--n-perm", type=int, default=25)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()

    t0 = time.time()
    all_pq = sorted(args.confirm_events.rglob("*.parquet"))
    overlap_pq = []
    for f in all_pq:
        head = f.name.split("_")[0]
        if head.isdigit() and args.ep_min <= int(head) <= args.ep_max:
            overlap_pq.append(f)
    if not overlap_pq:
        raise FileNotFoundError(f"No parquets in epochs {args.ep_min}-{args.ep_max} under {args.confirm_events}")

    print(f"[1/4] Scanning {len(overlap_pq)} clusters (epochs {args.ep_min}-{args.ep_max}) with {args.workers} workers, {args.n_perm} perms...", flush=True)

    solmev_all: list[dict] = []
    solmev_other_tiers: C.Counter = C.Counter()
    liu_all: list[dict] = []
    heim_all: list[dict] = []
    ent_total_swaps: C.Counter = C.Counter()
    tot_interior_swaps = 0

    perm_solmev = [0] * args.n_perm
    perm_liu_inslot = [0] * args.n_perm
    perm_liu_inslot_by_ent: list[C.Counter] = [C.Counter() for _ in range(args.n_perm)]
    perm_heim_T = [0] * args.n_perm
    perm_heim_W = [0] * args.n_perm
    perm_heim_inslot_by_ent: list[C.Counter] = [C.Counter() for _ in range(args.n_perm)]

    tasks = [(str(f), args.n_perm) for f in overlap_pq]
    with cf.ProcessPoolExecutor(max_workers=args.workers) as ex:
        for i, res in enumerate(ex.map(_scan_cluster_946_990, tasks, chunksize=16), 1):
            if not res:
                continue
            tot_interior_swaps += res["interior_swaps"]
            solmev_all.extend(res["solmev"])
            solmev_other_tiers.update(res["solmev_other_tiers"])
            liu_all.extend(res["liu"])
            heim_all.extend(res["heim"])
            ent_total_swaps.update(res["ent_total_swaps"])
            for d in range(args.n_perm):
                perm_solmev[d] += res["perm_solmev"][d]
                perm_liu_inslot[d] += res["perm_liu_inslot"][d]
                perm_liu_inslot_by_ent[d].update(res["perm_liu_inslot_by_ent"][d])
                perm_heim_T[d] += res["perm_heim_T"][d]
                perm_heim_W[d] += res["perm_heim_W"][d]
                perm_heim_inslot_by_ent[d].update(res["perm_heim_inslot_by_ent"][d])
            if i % 500 == 0 or i == len(overlap_pq):
                print(
                    f"  {i}/{len(overlap_pq)} in {time.time()-t0:.1f}s | "
                    f"solmev={len(solmev_all)} liu_p1={len(liu_all)} heim_h1={len(heim_all)}",
                    flush=True,
                )

    print("[2/4] Applying Liu Phase-2 (cluster-scaled) & Heimbach H3 (cluster-scaled) filters...", flush=True)
    # Liu entity stats across 946-990
    liu_by_ent: dict[str, list[dict]] = C.defaultdict(list)
    for c in liu_all:
        liu_by_ent[c["entity"]].append(c)

    liu_ent_stats: dict[str, dict] = {}
    for ent, lst in liu_by_ent.items():
        wr = sum(x["profitable_gross"] for x in lst) / len(lst)
        med_fg = float(statistics.median(x["fg"] for x in lst))
        liu_ent_stats[ent] = {"n": len(lst), "win_rate": wr, "median_fg": med_fg}

    # Sampling fraction on 946-990: (len(overlap_pq) * 48) / (45 * 432_000)
    sampling_frac = (len(overlap_pq) * 48.0) / ((args.ep_max - args.ep_min + 1) * 432_000.0)
    liu_nmin_scaled = max(2, round(100 * sampling_frac))

    def filter_liu(n_min: int, w_min: float = 0.85, fg_max: float = 75.0) -> tuple[set[str], list[dict]]:
        ents = {e for e, st in liu_ent_stats.items() if st["n"] >= n_min and st["win_rate"] >= w_min and st["median_fg"] <= fg_max}
        return ents, [c for c in liu_all if c["entity"] in ents]

    liu_p2_ents, liu_p2_cases = filter_liu(liu_nmin_scaled)
    liu_sensitivity = {}
    for nm in (1, 2, 3, 5, 10, 100):
        es, cs = filter_liu(nm)
        liu_sensitivity[f"n_min_{nm}"] = {"entities": len(es), "cases": len(cs), "in_block": sum(x["in_block"] for x in cs)}

    # Heimbach H3 entity stats across 946-990
    heim_by_ent: dict[str, list[dict]] = C.defaultdict(list)
    for c in heim_all:
        heim_by_ent[c["entity"]].append(c)

    heim_ent_stats: dict[str, dict] = {}
    for ent, lst in heim_by_ent.items():
        pr = sum(x["profitable_gross"] for x in lst) / len(lst)
        leg_sigs = set()
        for x in lst:
            leg_sigs.update(x["leg_sigs"])
        tot_sw = max(len(leg_sigs), ent_total_swaps.get(ent, len(leg_sigs)))
        dens = len(leg_sigs) / tot_sw
        heim_ent_stats[ent] = {"n": len(lst), "profit_rate": pr, "density": dens, "tot_swaps": tot_sw}

    heim_nmin_scaled = max(2, round(100 * sampling_frac))

    def filter_heim(n_min: int, pr_min: float = 0.60, dens_min: float = 0.25) -> tuple[set[str], list[dict]]:
        ents = {e for e, st in heim_ent_stats.items() if st["n"] >= n_min and st["profit_rate"] >= pr_min and st["density"] >= dens_min}
        return ents, [c for c in heim_all if c["entity"] in ents]

    heim_h3_ents, heim_h3_cases = filter_heim(heim_nmin_scaled)
    heim_sensitivity = {}
    for nm in (1, 2, 5, 10, 100):
        es, cs = filter_heim(nm)
        heim_sensitivity[f"n_min_{nm}"] = {
            "entities": len(es),
            "cases": len(cs),
            "T": sum(x["htype"] == "T" for x in cs),
            "W": sum(x["htype"] == "W" for x in cs),
            "C": sum(x["htype"] == "C" for x in cs),
        }

    # Victim-level sets (pool, victim_sig) for exact cross-detector agreement
    def vkey_set(cases: list[dict]) -> set[tuple[str, str]]:
        s = set()
        for c in cases:
            for vs in c["victim_sigs"]:
                s.add((c["pool"], vs))
        return s

    S_v = vkey_set(solmev_all)
    LP1_v = vkey_set(liu_all)
    LP2_v = vkey_set(liu_p2_cases)
    HH1_v = vkey_set(heim_all)
    HH3_v = vkey_set(heim_h3_cases)

    def pair_overlap(a: set, b: set) -> dict:
        inter = len(a & b)
        union = len(a | b)
        return {
            "n_a": len(a),
            "n_b": len(b),
            "intersection": inter,
            "jaccard": round(inter / union, 4) if union else 0.0,
            "a_in_b_pct": round(100.0 * inter / len(a), 2) if a else 0.0,
            "b_in_a_pct": round(100.0 * inter / len(b), 2) if b else 0.0,
        }

    # Decompose why SolMEV cases are missed by Liu-P2 and Heimbach-H3
    sol_missed_liu_p2 = C.Counter()
    for c in solmev_all:
        if any((c["pool"], vs) in LP2_v for vs in c["victim_sigs"]):
            sol_missed_liu_p2["matched_liu_p2"] += 1
        elif any((c["pool"], vs) in LP1_v for vs in c["victim_sigs"]):
            st = liu_ent_stats.get(c["entity"], {})
            if st.get("n", 0) < liu_nmin_scaled:
                sol_missed_liu_p2["filtered_by_n_min_scaled"] += 1
            elif st.get("win_rate", 0.0) < 0.85:
                sol_missed_liu_p2["filtered_by_win_rate_lt_0.85"] += 1
            else:
                sol_missed_liu_p2["filtered_by_median_fg_gt_75"] += 1
        else:
            sol_missed_liu_p2["missed_by_liu_p1_shape"] += 1

    sol_missed_heim_h3 = C.Counter()
    for c in solmev_all:
        if any((c["pool"], vs) in HH3_v for vs in c["victim_sigs"]):
            sol_missed_heim_h3["matched_heim_h3"] += 1
        elif any((c["pool"], vs) in HH1_v for vs in c["victim_sigs"]):
            st = heim_ent_stats.get(c["entity"], {})
            if st.get("n", 0) < heim_nmin_scaled:
                sol_missed_heim_h3["filtered_by_n_min_scaled"] += 1
            elif st.get("profit_rate", 0.0) < 0.60:
                sol_missed_heim_h3["filtered_by_profit_rate_lt_0.60"] += 1
            else:
                sol_missed_heim_h3["filtered_by_density_lt_0.25"] += 1
        else:
            if c["is_wsol"] and c["front_ain"] < DUST_SOL_LAMPORTS:
                sol_missed_heim_h3["missed_h1_dust_lt_0.01_SOL"] += 1
            elif c["ratio"] < 0.99:
                sol_missed_heim_h3["missed_h1_ratio_0.95_to_0.99"] += 1
            else:
                sol_missed_heim_h3["missed_h1_victim_1pct_or_price_or_multientry"] += 1

    # Permutation summaries across all 3 detectors (in-slot)
    print("[3/4] Summarizing 25-draw within-slot order-permutation gates across all 3 detectors...", flush=True)
    perm_liu_p2_draws = [sum(cnt for ent, cnt in dmap.items() if ent in liu_p2_ents) for dmap in perm_liu_inslot_by_ent]
    perm_heim_h3_draws = [sum(cnt for ent, cnt in dmap.items() if ent in heim_h3_ents) for dmap in perm_heim_inslot_by_ent]

    perm_results = {
        "solmev_strict_inslot": _perm_summary(len(solmev_all), perm_solmev),
        "liu_p1_shape_inslot": _perm_summary(sum(x["in_block"] for x in liu_all), perm_liu_inslot),
        "liu_p2_scaled_inslot": _perm_summary(sum(x["in_block"] for x in liu_p2_cases), perm_liu_p2_draws),
        "heim_h1_tight_T": _perm_summary(sum(x["htype"] == "T" for x in heim_all), perm_heim_T),
        "heim_h1_wide_W": _perm_summary(sum(x["htype"] == "W" for x in heim_all), perm_heim_W),
        "heim_h1_inslot_TW": _perm_summary(
            sum(x["htype"] in ("T", "W") for x in heim_all),
            [t + w for t, w in zip(perm_heim_T, perm_heim_W)],
        ),
        "heim_h3_scaled_inslot": _perm_summary(
            sum(x["htype"] in ("T", "W") for x in heim_h3_cases),
            perm_heim_h3_draws,
        ),
    }

    # [4/4] Blinded Disagreement Sample (N=30: 10 SolMEV-only, 10 Liu-P2-only, 10 Heim-H3-only)
    print("[4/4] Building pre-committed SHA-256 blinded disagreement sample (N=30)...", flush=True)
    rng = random.Random(args.seed)

    def pick_unique(pool_list: list[dict], n_want: int, tag: str, used_ps: set[tuple[str, int]]) -> list[dict]:
        cands = [c for c in pool_list if (c["pool"], c["slot"]) not in used_ps]
        cands.sort(key=lambda x: (x["epoch"], x["slot"], x["pool"], x["sig_a"]))
        rng.shuffle(cands)
        out = []
        for c in cands:
            if len(out) >= n_want:
                break
            ps = (c["pool"], c["slot"])
            if ps in used_ps:
                continue
            used_ps.add(ps)
            rec = dict(c)
            rec["disagreement_arm"] = tag
            out.append(rec)
        return out

    sol_only_pool = [c for c in solmev_all if not any((c["pool"], vs) in LP2_v and (c["pool"], vs) in HH3_v for vs in c["victim_sigs"])]
    liu_only_pool = [c for c in liu_p2_cases if not any((c["pool"], vs) in S_v for vs in c["victim_sigs"])]
    heim_only_pool = [c for c in heim_h3_cases if not any((c["pool"], vs) in S_v for vs in c["victim_sigs"])]

    used_ps: set[tuple[str, int]] = set()
    d_sol = pick_unique(sol_only_pool, 10, "solmev_not_both_comparators", used_ps)
    d_liu = pick_unique(liu_only_pool, 10, "liu_p2_not_solmev", used_ps)
    d_heim = pick_unique(heim_only_pool, 10, "heimbach_h3_not_solmev", used_ps)
    dis_items = d_sol + d_liu + d_heim
    rng.shuffle(dis_items)

    dis_key = {}
    dis_blind = []
    for idx, item in enumerate(dis_items, 1):
        did = f"DIS_{idx:02d}"
        dis_key[did] = item
        dis_blind.append({
            "blind_id": did,
            "dex_venue": item["venue"],
            "pool_short": _short_pool(item["pool"]),
            "span_slots": int(item.get("span_slots", 0)),
            "tx_span": item.get("tx_span"),
            "slot_pool_swaps": int(item["slot_pool_swaps"]),
            "solscan_tx1": f"https://solscan.io/tx/{item['sig_a']}",
            "solscan_tx2_mid": f"https://solscan.io/tx/{item['sig_v']}",
            "solscan_tx3": f"https://solscan.io/tx/{item['sig_c']}",
        })

    args.out_dir.mkdir(parents=True, exist_ok=True)
    dis_key_bytes = (json.dumps({"version": "disagree-946-990-v6-20270102", "seed": args.seed, "items": dis_key}, indent=2, sort_keys=True) + "\n").encode("utf-8")
    dis_sha = hashlib.sha256(dis_key_bytes).hexdigest()
    (args.out_dir / "disagree_946_990_key.json").write_bytes(dis_key_bytes)
    (args.out_dir / "disagree_946_990_key.sha256").write_text(f"{dis_sha}  disagree_946_990_key.json\n", encoding="utf-8")
    (args.out_dir / "disagree_946_990_blinded.json").write_text(
        json.dumps({"version": "disagree-946-990-v6-20270102", "seed": args.seed, "key_sha256_precommit": dis_sha, "n_total": len(dis_blind), "rows": dis_blind}, indent=2) + "\n",
        encoding="utf-8",
    )

    summary = {
        "version": "rq1-v6-compare-liu-heimbach-946-990-20270102",
        "runtime_s": round(time.time() - t0, 1),
        "overlap_epochs": [args.ep_min, args.ep_max],
        "clusters_scanned": len(overlap_pq),
        "interior_swaps": tot_interior_swaps,
        "slot_sampling_fraction": round(sampling_frac, 6),
        "cluster_scaled_n_min": {"liu_nmin_scaled": liu_nmin_scaled, "heim_nmin_scaled": heim_nmin_scaled},
        "detector_totals": {
            "solmev_strict_main": len(solmev_all),
            "solmev_other_tiers": dict(solmev_other_tiers),
            "liu_p1_shape": {
                "total": len(liu_all),
                "in_block": sum(x["in_block"] for x in liu_all),
                "cross_block": sum(1 - x["in_block"] for x in liu_all),
                "signer_changing_shared_payer": sum(x["signer_changing"] for x in liu_all),
                "multi_split": sum(x["multi_split"] for x in liu_all),
                "profitable_gross_pct": round(100.0 * sum(x["profitable_gross"] for x in liu_all) / max(1, len(liu_all)), 2),
                "unique_entities": len(liu_by_ent),
            },
            "liu_p2_cluster_scaled": {
                "entities": len(liu_p2_ents),
                "total": len(liu_p2_cases),
                "in_block": sum(x["in_block"] for x in liu_p2_cases),
                "cross_block": sum(1 - x["in_block"] for x in liu_p2_cases),
                "signer_changing_shared_payer": sum(x["signer_changing"] for x in liu_p2_cases),
                "multi_split": sum(x["multi_split"] for x in liu_p2_cases),
            },
            "liu_n_min_sensitivity": liu_sensitivity,
            "heimbach_h1_structural": {
                "total": len(heim_all),
                "T_tight": sum(x["htype"] == "T" for x in heim_all),
                "W_within_block_wide": sum(x["htype"] == "W" for x in heim_all),
                "C_cross_block_wide": sum(x["htype"] == "C" for x in heim_all),
                "T_W_C_pct": [
                    round(100.0 * sum(x["htype"] == t for x in heim_all) / max(1, len(heim_all)), 2)
                    for t in ("T", "W", "C")
                ],
                "signer_changing_shared_payer": sum(x["signer_changing"] for x in heim_all),
                "unique_entities": len(heim_by_ent),
            },
            "heimbach_h3_cluster_scaled": {
                "entities": len(heim_h3_ents),
                "total": len(heim_h3_cases),
                "T_tight": sum(x["htype"] == "T" for x in heim_h3_cases),
                "W_within_block_wide": sum(x["htype"] == "W" for x in heim_h3_cases),
                "C_cross_block_wide": sum(x["htype"] == "C" for x in heim_h3_cases),
                "T_W_C_pct": [
                    round(100.0 * sum(x["htype"] == t for x in heim_h3_cases) / max(1, len(heim_h3_cases)), 2)
                    for t in ("T", "W", "C")
                ],
            },
            "heimbach_n_min_sensitivity": heim_sensitivity,
        },
        "victim_level_agreement": {
            "solmev_vs_liu_p1": pair_overlap(S_v, LP1_v),
            "solmev_vs_liu_p2_scaled": pair_overlap(S_v, LP2_v),
            "solmev_vs_heim_h1": pair_overlap(S_v, HH1_v),
            "solmev_vs_heim_h3_scaled": pair_overlap(S_v, HH3_v),
            "liu_p2_vs_heim_h3_scaled": pair_overlap(LP2_v, HH3_v),
            "all_three_intersection": len(S_v & LP2_v & HH3_v),
        },
        "loss_decomposition": {
            "liu_p2_missed_by_solmev": _decompose_missed_by_solmev(liu_p2_cases, S_v),
            "heim_h3_missed_by_solmev": _decompose_missed_by_solmev(heim_h3_cases, S_v),
            "solmev_missed_by_liu_p2": dict(sol_missed_liu_p2),
            "solmev_missed_by_heim_h3": dict(sol_missed_heim_h3),
            "unmodeled_decoding_scope_note": (
                "Swap parquets cover SPL-vault AMMs (PumpSwap, Raydium v4/CPMM/CLMM, Meteora DAMM v2/DLMM, "
                "LaunchLab, DBC). Native-SOL Pump.fun bonding curves, Lifinity/SolFi oracle pools, and "
                "standalone non-swap SPL token bridge transfers (Liu HS3-iii / Heimbach evasive transfer) "
                "lie outside swap-parquet decoding scope."
            ),
        },
        "within_slot_order_permutation_25draws": perm_results,
        "blinded_disagreement_export": {
            "n_total": len(dis_blind),
            "arms": dict(C.Counter(x["disagreement_arm"] for x in dis_items)),
            "key_sha256_precommit": dis_sha,
        },
    }

    out_json = args.out_dir / "rq1_v6_compare_liu_heimbach_946_990.json"
    out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"DONE in {summary['runtime_s']}s -> {out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
