#!/usr/bin/env python3
"""Build N=80 Same-Pool Blinded Human Audit across Early (741-919) & Confirmatory (940-1084).

Addresses IEEE TDSC Reviewer #1's Construct Validity & BAM Calibration critique:
  - 4 balanced arms (N = 80 total, seed = 20270101):
      A1 (20): Early (epochs 741-919) strict-rule main-class positives (tight + wide)
      A2 (20): Early same-pool matched controls (1-to-1 matched to A1 on venue,
               slot_pool_swaps activity bin, and tx_span bin; prioritizing same-wallet
               non-strict same-pool round trips)
      B1 (20): Late confirmatory (epochs 940-1084) strict-rule main-class positives,
               strictly balanced 10 BAM (D=1) vs. 10 non-BAM (D=0) under clean 145-epoch
               Trillium is_bam, stratified into tight (tx_span=2) and wide (tx_span>=3)
      B2 (20): Late confirmatory same-pool matched controls, strictly balanced
               10 BAM (D=1) vs. 10 non-BAM (D=0) and 1-to-1 matched to B1 on BAM status,
               venue, slot_pool_swaps activity bin, and tx_span bin.
  - Strict blinding: outputs a completely de-identified blinded JSON (NO epoch, NO slot,
    NO era, NO BAM status, NO leader, NO detector label, NO Jito/slippage flags) alongside
    a SHA-256 pre-committed secret key JSON.

Runs CPU-only via Slurm on HPC-UIT over:
  /datastore/dungtrt/solanamev_early/events
  /datastore/dungtrt/solanamev_rq2c/events
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import csv
import gzip
import hashlib
import json
import random
import sys
import time
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "detection"))
import m3_09_strict_round_trip as rt  # noqa: E402

SEED = 20270101

ACT_BINS = [
    ("3-4", 3, 4),
    ("5-8", 5, 8),
    ("9-16", 9, 16),
    ("17-32", 17, 32),
    ("33+", 33, 10**9),
]

SPAN_BINS = [
    ("2", 2, 2),
    ("3-4", 3, 4),
    ("5-20", 5, 20),
    ("21-100", 21, 100),
    ("101+", 101, 10**9),
]


def act_bin_idx(n: int) -> int:
    for i, (_, lo, hi) in enumerate(ACT_BINS):
        if lo <= n <= hi:
            return i
    return 0


def span_bin_idx(sp: int) -> int:
    for i, (_, lo, hi) in enumerate(SPAN_BINS):
        if lo <= sp <= hi:
            return i
    return len(SPAN_BINS) - 1


def short_pool(pool: str) -> str:
    if len(pool) <= 22:
        return pool
    if pool.startswith("auth:"):
        parts = pool.split(":")
        if len(parts) >= 3:
            auth = parts[1][:6]
            pair = parts[2]
            mints = pair.split("/")
            m0 = mints[0][:6] if mints else ""
            m1 = mints[1][:6] if len(mints) > 1 else ""
            return f"auth:{auth}:{m0}/{m1}"
    return f"{pool[:8]}...{pool[-6:]}"


def norm_venue(v: str) -> str:
    s = (v or "").strip()
    if not s:
        return "unknown"
    return s


# Global read-only worker lookup maps (populated in worker initializer for late era)
_G_TURN_BAM: dict[int, dict] = {}


def _init_worker(turn_bam: dict[int, dict]) -> None:
    global _G_TURN_BAM
    _G_TURN_BAM = turn_bam


def _scan_one_parquet(args_tuple: tuple[str, str, int]) -> dict:
    path_str, era, max_ctrl_per_cluster = args_tuple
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
        return {"pos": [], "ctrl_t1": [], "ctrl_t2": []}

    md = tbl.schema.metadata or {}
    cols = tbl.to_pydict()
    slots = cols["slot"]
    smin, smax = min(slots), max(slots)
    lo = int(md[b"lo"]) if b"lo" in md else (smin + 8)
    hi = int(md[b"hi"]) if b"hi" in md else (smax - 8)
    if b"epoch" in md:
        epoch = int(md[b"epoch"].decode())
    else:
        head = p.name.split("_")[0]
        epoch = int(head) if head.isdigit() else (smin // 432000)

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
                venue=norm_venue(str(venues[i] or "")),
            )
        )

    rng = random.Random(hash((era, p.name, SEED)) & 0x7FFFFFFF)
    pos_list: list[dict] = []
    ctrl_t1_all: list[dict] = []
    ctrl_t2_all: list[dict] = []

    for pool, evs in by_pool.items():
        if len(evs) < 3:
            continue
        evs.sort(key=lambda e: (e.slot, e.txi))
        slot_counts = C.Counter(e.slot for e in evs)
        rts = rt.round_trips(evs, max_span=8)

        strict_sigs: set[str] = set()
        strict_slots: set[int] = set()
        nonstrict_rts: list[tuple[rt.RoundTrip, str]] = []

        for r in rts:
            t = rt.tier(evs, r)
            if t == "same_slot_adjacent":
                v_slot = evs[r.victims[0]].slot
                if not (lo <= v_slot <= hi):
                    continue
                e0 = evs[r.entry[0]]
                v0 = evs[r.victims[0]]
                ex = evs[r.exit[-1]]
                if len({e0.sig, v0.sig, ex.sig}) != 3:
                    continue
                for idx in r.entry + r.victims + r.exit:
                    strict_sigs.add(evs[idx].sig)
                strict_slots.add(v_slot)
                turn = v_slot // 4
                binfo = _G_TURN_BAM.get(turn, {}) if era == "late" else {}
                sp = ex.txi - e0.txi
                if sp < 2:
                    continue
                pos_list.append({
                    "era": era,
                    "is_strict_positive": 1,
                    "control_tier": 0,
                    "control_subtype": "strict_same_slot_adjacent",
                    "epoch": epoch,
                    "slot": v_slot,
                    "turn": turn,
                    "leader": binfo.get("leader"),
                    "bam_trillium": binfo.get("bam_trillium"),
                    "bam_trillium_bnc": binfo.get("bam_trillium_bnc"),
                    "bam_pda_raw": binfo.get("bam_pda_raw"),
                    "bam_pda_cf": binfo.get("bam_pda_cf"),
                    "pool": pool,
                    "dex_venue": e0.venue,
                    "attacker": r.wallet,
                    "tx_span": sp,
                    "slot_pool_swaps": int(slot_counts[v_slot]),
                    "sig_a": e0.sig,
                    "sig_v": v0.sig,
                    "sig_c": ex.sig,
                    "victim_gap": rt.victim_gap(evs, r),
                    "n_victims": len(r.victims),
                    "ratio": round(float(r.ratio), 6),
                    "net_profit_raw": int(rt.net_profit(evs, r)),
                    "is_wsol": int(e0.tin == rt.WSOL),
                    "entry_nlegs": int(e0.nlegs),
                    "exit_nlegs": int(ex.nlegs),
                })
            elif r.span == 0:
                sl = evs[r.entry[0]].slot
                if not (lo <= sl <= hi):
                    continue
                # Classify same-wallet non-strict same-slot same-pool round trip
                if t == "same_slot_distant":
                    sub = "rt_same_slot_distant"
                elif r.victims and not all(evs[i].nlegs == 1 for i in r.entry + r.exit):
                    sub = "rt_multileg_arb"
                elif r.victims:
                    sub = "rt_partial_or_unprofitable"
                elif r.opposite:
                    sub = "rt_opposite_mid"
                else:
                    continue
                nonstrict_rts.append((r, sub))

        # Tier 1 controls: same-wallet non-strict same-pool same-slot round trips
        seen_t1_slots: set[int] = set()
        for r, sub in nonstrict_rts:
            e0 = evs[r.entry[0]]
            ex = evs[r.exit[-1]]
            mid_idx = r.victims[0] if r.victims else (r.opposite[0] if r.opposite else None)
            if mid_idx is None:
                continue
            mid = evs[mid_idx]
            sl = e0.slot
            if sl in strict_slots or sl in seen_t1_slots:
                continue
            if e0.sig in strict_sigs or mid.sig in strict_sigs or ex.sig in strict_sigs:
                continue
            if len({e0.sig, mid.sig, ex.sig}) != 3:
                continue
            sp = ex.txi - e0.txi
            if sp < 2:
                continue
            turn = sl // 4
            binfo = _G_TURN_BAM.get(turn, {}) if era == "late" else {}
            if era == "late" and binfo.get("bam_trillium") not in (0, 1):
                continue
            seen_t1_slots.add(sl)
            ctrl_t1_all.append({
                "era": era,
                "is_strict_positive": 0,
                "control_tier": 1,
                "control_subtype": sub,
                "epoch": epoch,
                "slot": sl,
                "turn": turn,
                "leader": binfo.get("leader"),
                "bam_trillium": binfo.get("bam_trillium"),
                "bam_trillium_bnc": binfo.get("bam_trillium_bnc"),
                "bam_pda_raw": binfo.get("bam_pda_raw"),
                "bam_pda_cf": binfo.get("bam_pda_cf"),
                "pool": pool,
                "dex_venue": e0.venue,
                "attacker": r.wallet,
                "tx_span": sp,
                "slot_pool_swaps": int(slot_counts[sl]),
                "sig_a": e0.sig,
                "sig_v": mid.sig,
                "sig_c": ex.sig,
                "victim_gap": (mid.txi - evs[r.entry[-1]].txi),
                "n_victims": len(r.victims),
                "ratio": round(float(r.ratio), 6),
                "net_profit_raw": int(rt.net_profit(evs, r)),
                "is_wsol": int(e0.tin == rt.WSOL),
                "entry_nlegs": int(e0.nlegs),
                "exit_nlegs": int(ex.nlegs),
            })

        # Tier 2 fallback controls: same-pool same-slot opposite-dir bracket (diff wallets)
        # Only gather a compact diverse set (prioritizing tight tx_span==2)
        by_slot: dict[int, list[rt.Ev]] = C.defaultdict(list)
        for e in evs:
            if lo <= e.slot <= hi and e.slot not in strict_slots and e.slot not in seen_t1_slots:
                by_slot[e.slot].append(e)
        for sl, sevs in by_slot.items():
            if len(sevs) < 3:
                continue
            turn = sl // 4
            binfo = _G_TURN_BAM.get(turn, {}) if era == "late" else {}
            if era == "late" and binfo.get("bam_trillium") not in (0, 1):
                continue
            # Check tight tx_span==2 first, then 1 general opposite-dir triple
            found_tight = False
            for i in range(len(sevs) - 2):
                a, v, c = sevs[i], sevs[i + 1], sevs[i + 2]
                sp = c.txi - a.txi
                if sp < 2:
                    continue
                if a.tin == v.tin and c.tin != a.tin and len({a.sig, v.sig, c.sig}) == 3:
                    wa = a.trader or a.payer
                    wv = v.trader or v.payer
                    wc = c.trader or c.payer
                    if wa != wv and wc != wv and wa != wc:
                        if sp == 2 or not found_tight:
                            ctrl_t2_all.append({
                                "era": era,
                                "is_strict_positive": 0,
                                "control_tier": 2,
                                "control_subtype": "same_pool_opp_dir_diff_wallet",
                                "epoch": epoch,
                                "slot": sl,
                                "turn": turn,
                                "leader": binfo.get("leader"),
                                "bam_trillium": binfo.get("bam_trillium"),
                                "bam_trillium_bnc": binfo.get("bam_trillium_bnc"),
                                "bam_pda_raw": binfo.get("bam_pda_raw"),
                                "bam_pda_cf": binfo.get("bam_pda_cf"),
                                "pool": pool,
                                "dex_venue": a.venue,
                                "attacker": wa,
                                "tx_span": sp,
                                "slot_pool_swaps": int(slot_counts[sl]),
                                "sig_a": a.sig,
                                "sig_v": v.sig,
                                "sig_c": c.sig,
                                "victim_gap": v.txi - a.txi,
                                "n_victims": 1,
                                "ratio": None,
                                "net_profit_raw": None,
                                "is_wsol": int(a.tin == rt.WSOL),
                                "entry_nlegs": int(a.nlegs),
                                "exit_nlegs": int(c.nlegs),
                            })
                            if sp == 2:
                                found_tight = True
                                break
                            break

    # Cap controls returned per cluster while preserving all tight (tx_span==2) Tier-1s!
    if len(ctrl_t1_all) > max_ctrl_per_cluster:
        tight_t1 = [x for x in ctrl_t1_all if x["tx_span"] == 2]
        wide_t1 = [x for x in ctrl_t1_all if x["tx_span"] > 2]
        rng.shuffle(wide_t1)
        keep_w = max(0, max_ctrl_per_cluster - len(tight_t1))
        ctrl_t1_all = tight_t1[:max_ctrl_per_cluster] + wide_t1[:keep_w]

    if len(ctrl_t2_all) > max_ctrl_per_cluster:
        tight_t2 = [x for x in ctrl_t2_all if x["tx_span"] == 2]
        wide_t2 = [x for x in ctrl_t2_all if x["tx_span"] > 2]
        rng.shuffle(tight_t2)
        rng.shuffle(wide_t2)
        k_t = min(len(tight_t2), max(2, max_ctrl_per_cluster // 2))
        ctrl_t2_all = tight_t2[:k_t] + wide_t2[: (max_ctrl_per_cluster - k_t)]

    return {"pos": pos_list, "ctrl_t1": ctrl_t1_all, "ctrl_t2": ctrl_t2_all}


def load_late_turn_bam(panel_csv: Path, trillium_json: Path, pda_bam_gz: Path) -> dict[int, dict]:
    """Build exact turn -> {leader, bam_trillium, bam_trillium_bnc, bam_pda_raw, bam_pda_cf} map."""
    tril_raw = json.loads(trillium_json.read_text(encoding="utf-8"))
    tril_bam: dict[tuple[str, int], int] = {}
    tril_bnc: dict[tuple[str, int], int] = {}
    for ep_s, recs in tril_raw.items():
        ep = int(ep_s)
        for x in recs:
            lid = x.get("identity_pubkey")
            ib = x.get("is_bam")
            if lid and ib is not None:
                tril_bam[(lid, ep)] = 1 if ib else 0
                bnc = x.get("bam_node_connection")
                tril_bnc[(lid, ep)] = 1 if (bnc is not None and str(bnc).strip() != "") else 0

    pda_raw: dict[tuple[str, int], int] = {}
    pda_cf: dict[tuple[str, int], int] = {}
    with gzip.open(pda_bam_gz, "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ep = int(r["epoch"])
            lid = r["identity_account_at_snapshot"]
            st = r["bam_status"]
            cf_v = r.get("client_family", "")
            if st in ("connected", "not_connected"):
                pda_raw[(lid, ep)] = 1 if st == "connected" else 0
            if cf_v:
                pda_cf[(lid, ep)] = 1 if cf_v in ("BAM", "FireBAM") else 0

    turn_map: dict[int, dict] = {}
    with panel_csv.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ep = int(r["epoch"])
            tk = int(r["turn"])
            lid = r["leader"]
            turn_map[tk] = {
                "leader": lid,
                "bam_trillium": tril_bam.get((lid, ep)),
                "bam_trillium_bnc": tril_bnc.get((lid, ep)),
                "bam_pda_raw": pda_raw.get((lid, ep)),
                "bam_pda_cf": pda_cf.get((lid, ep)),
            }
    return turn_map


def sample_diverse_positives(
    cands: list[dict],
    n_target: int,
    rng: random.Random,
    max_per_attacker: int = 2,
    used_ps: set[tuple[str, int]] | None = None,
) -> list[dict]:
    """Venue-stratified, attacker-diverse, unique-(pool,slot) sample without replacement."""
    used_ps = set() if used_ps is None else set(used_ps)
    pool = [c for c in cands if (c["pool"], c["slot"]) not in used_ps]
    if len(pool) <= n_target:
        out = []
        seen_ps = set(used_ps)
        for c in pool:
            if (c["pool"], c["slot"]) not in seen_ps:
                seen_ps.add((c["pool"], c["slot"]))
                out.append(c)
        return out

    # Proportional venue quotas (largest remainder, guaranteeing >=1 for venues with >=5% share)
    by_v: dict[str, list[dict]] = C.defaultdict(list)
    for c in pool:
        by_v[c["dex_venue"]].append(c)
    for v in by_v:
        by_v[v].sort(key=lambda x: (x["epoch"], x["slot"], x["pool"], x["sig_a"]))
        rng.shuffle(by_v[v])

    total = len(pool)
    quotas: dict[str, int] = {}
    rems = []
    for v, lst in sorted(by_v.items()):
        exact = n_target * len(lst) / total
        q = int(exact)
        quotas[v] = q
        rems.append((exact - q, len(lst), v))
    rems.sort(reverse=True)
    rem_left = n_target - sum(quotas.values())
    for _, _, v in rems[:rem_left]:
        quotas[v] += 1

    picked: list[dict] = []
    att_cnt: C.Counter = C.Counter()
    picked_sigs: set[str] = set()

    # Pass 1: honor venue quotas + attacker cap
    for v, q in sorted(quotas.items()):
        if q <= 0:
            continue
        got = 0
        for c in by_v[v]:
            if got >= q:
                break
            ps = (c["pool"], c["slot"])
            if ps in used_ps or c["sig_a"] in picked_sigs:
                continue
            if att_cnt[c["attacker"]] >= max_per_attacker:
                continue
            picked.append(c)
            used_ps.add(ps)
            picked_sigs.add(c["sig_a"])
            att_cnt[c["attacker"]] += 1
            got += 1

    # Pass 2: fill any shortfall relaxing attacker cap gradually, respecting venue first
    if len(picked) < n_target:
        for cap in (max_per_attacker + 1, max_per_attacker + 3, 10**9):
            if len(picked) >= n_target:
                break
            all_rem = [c for c in pool if (c["pool"], c["slot"]) not in used_ps and c["sig_a"] not in picked_sigs]
            rng.shuffle(all_rem)
            for c in all_rem:
                if len(picked) >= n_target:
                    break
                if att_cnt[c["attacker"]] >= cap:
                    continue
                picked.append(c)
                used_ps.add((c["pool"], c["slot"]))
                picked_sigs.add(c["sig_a"])
                att_cnt[c["attacker"]] += 1

    return picked


def match_controls_1to1(
    positives: list[dict],
    ctrl_t1: list[dict],
    ctrl_t2: list[dict],
    rng: random.Random,
    require_bam_match: bool,
    used_ps: set[tuple[str, int]],
) -> list[dict]:
    """1-to-1 same-pool matched controls matched on (BAM if late), venue, tx_span bin, activity bin.

    Prioritizes hard Tier-1 same-wallet non-strict same-pool round trips whenever available
    within exact venue + exact span bin + activity distance <= 1; falls back cleanly to Tier-2
    same-pool opposite-direction controls rather than violating venue or span matching.
    """
    all_ctrls = list(ctrl_t1) + list(ctrl_t2)
    # Index controls by (bam_key, venue) and (bam_key, None) for fast search
    by_bv: dict[tuple[int | None, str], list[dict]] = C.defaultdict(list)
    by_b: dict[int | None, list[dict]] = C.defaultdict(list)
    for c in all_ctrls:
        bk = c["bam_trillium"] if require_bam_match else None
        c["_rand"] = rng.random()
        by_bv[(bk, c["dex_venue"])].append(c)
        by_b[bk].append(c)

    used_ctrl_sigs: set[str] = set()
    used_ctrl_wallets: C.Counter = C.Counter()
    matched: list[dict] = []

    for idx, pos in enumerate(positives):
        bk = pos["bam_trillium"] if require_bam_match else None
        p_ven = pos["dex_venue"]
        p_spb = span_bin_idx(pos["tx_span"])
        p_actb = act_bin_idx(pos["slot_pool_swaps"])
        p_tight = 1 if pos["tx_span"] == 2 else 0

        cand_pool = by_bv.get((bk, p_ven), [])
        if not cand_pool:
            cand_pool = by_b.get(bk, [])

        best = None
        best_key = None

        for pool_try in (cand_pool, by_b.get(bk, [])):
            for c in pool_try:
                ps = (c["pool"], c["slot"])
                if ps in used_ps:
                    continue
                if c["sig_a"] in used_ctrl_sigs or c["sig_c"] in used_ctrl_sigs:
                    continue
                ven_miss = 0 if c["dex_venue"] == p_ven else 1
                c_tight = 1 if c["tx_span"] == 2 else 0
                tight_miss = 0 if c_tight == p_tight else 1
                sp_dist = abs(span_bin_idx(c["tx_span"]) - p_spb)
                act_dist = abs(act_bin_idx(c["slot_pool_swaps"]) - p_actb)
                # Prefer Tier-1 (same-wallet round trip) strongly whenever tight_miss==0 & ven_miss==0 & sp_dist==0
                tier_pen = 0 if c["control_tier"] == 1 else 1
                # Prefer diverse wallets and exact same pool if available
                w_pen = 1 if used_ctrl_wallets[c["attacker"]] >= 2 else 0
                same_pool_pen = 0 if c["pool"] == pos["pool"] else 1
                span_exact_diff = abs(c["tx_span"] - pos["tx_span"])
                key = (
                    ven_miss,
                    tight_miss,
                    sp_dist,
                    tier_pen if act_dist <= 1 else (tier_pen + 2),
                    act_dist,
                    w_pen,
                    same_pool_pen,
                    span_exact_diff,
                    c["_rand"],
                )
                if best_key is None or key < best_key:
                    best_key = key
                    best = c
            if best is not None and best_key[0] == 0 and best_key[1] == 0 and best_key[2] == 0:
                break

        if best is None:
            raise RuntimeError(f"Could not find matched control for positive #{idx}: {pos}")

        rec = {k: v for k, v in best.items() if not k.startswith("_")}
        rec["matched_to_pos_sig_a"] = pos["sig_a"]
        rec["match_exact_venue"] = int(rec["dex_venue"] == pos["dex_venue"])
        rec["match_exact_span_bin"] = int(span_bin_idx(rec["tx_span"]) == p_spb)
        rec["match_exact_act_bin"] = int(act_bin_idx(rec["slot_pool_swaps"]) == p_actb)
        rec["match_act_bin_dist"] = abs(act_bin_idx(rec["slot_pool_swaps"]) - p_actb)
        rec["match_exact_bam"] = int(rec["bam_trillium"] == pos["bam_trillium"]) if require_bam_match else None
        used_ps.add((rec["pool"], rec["slot"]))
        used_ctrl_sigs.add(rec["sig_a"])
        used_ctrl_sigs.add(rec["sig_c"])
        used_ctrl_wallets[rec["attacker"]] += 1
        matched.append(rec)

    return matched


def scan_era(
    events_dir: Path,
    era: str,
    workers: int,
    turn_bam: dict[int, dict],
    max_ctrl_per_cluster: int,
) -> tuple[list[dict], list[dict], list[dict]]:
    parquets = sorted(events_dir.rglob("*.parquet"))
    if not parquets:
        raise FileNotFoundError(f"No parquets found under {events_dir}")
    t0 = time.time()
    print(f"[{era}] Scanning {len(parquets)} cluster parquets with {workers} workers...", flush=True)

    pos_all: list[dict] = []
    t1_all: list[dict] = []
    t2_all: list[dict] = []
    tasks = [(str(p), era, max_ctrl_per_cluster) for p in parquets]

    with cf.ProcessPoolExecutor(
        max_workers=workers,
        initializer=_init_worker,
        initargs=(turn_bam if era == "late" else {},),
    ) as ex:
        for i, res in enumerate(ex.map(_scan_one_parquet, tasks, chunksize=16), 1):
            pos_all.extend(res["pos"])
            t1_all.extend(res["ctrl_t1"])
            t2_all.extend(res["ctrl_t2"])
            if i % 1000 == 0 or i == len(parquets):
                print(
                    f"  [{era}] {i}/{len(parquets)} done in {time.time()-t0:.1f}s | "
                    f"pos={len(pos_all)} ctrl_t1={len(t1_all)} ctrl_t2={len(t2_all)}",
                    flush=True,
                )
    return pos_all, t1_all, t2_all


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--early-events", type=Path, required=True)
    ap.add_argument("--confirm-events", type=Path, required=True)
    ap.add_argument("--panel-confirm", type=Path, required=True)
    ap.add_argument("--trillium-json", type=Path, required=True)
    ap.add_argument("--pda-bam-gz", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()

    t0 = time.time()
    rng = random.Random(args.seed)

    print("[1/4] Loading late confirmatory turn->leader->BAM telemetry (Trillium 145-ep + PDA)...", flush=True)
    turn_bam = load_late_turn_bam(args.panel_confirm, args.trillium_json, args.pda_bam_gz)
    print(f"  Loaded {len(turn_bam)} confirmatory turns.", flush=True)

    print("[2/4] Scanning Early (741-919) and Late Confirmatory (940-1084) clusters...", flush=True)
    early_pos, early_t1, early_t2 = scan_era(args.early_events, "early", args.workers, {}, max_ctrl_per_cluster=12)
    late_pos, late_t1, late_t2 = scan_era(args.confirm_events, "late", args.workers, turn_bam, max_ctrl_per_cluster=6)

    # Population diagnostics before sampling
    early_tight = [c for c in early_pos if c["tx_span"] == 2]
    early_wide = [c for c in early_pos if c["tx_span"] >= 3]

    late_known_bam = [c for c in late_pos if c["bam_trillium"] in (0, 1)]
    late_b1_tight = [c for c in late_known_bam if c["bam_trillium"] == 1 and c["tx_span"] == 2]
    late_b1_wide = [c for c in late_known_bam if c["bam_trillium"] == 1 and c["tx_span"] >= 3]
    late_b0_tight = [c for c in late_known_bam if c["bam_trillium"] == 0 and c["tx_span"] == 2]
    late_b0_wide = [c for c in late_known_bam if c["bam_trillium"] == 0 and c["tx_span"] >= 3]

    pop_stats = {
        "early_total_strict": len(early_pos),
        "early_tight_span2": len(early_tight),
        "early_wide_span3p": len(early_wide),
        "early_venues": dict(C.Counter(c["dex_venue"] for c in early_pos)),
        "late_total_strict": len(late_pos),
        "late_known_trillium_bam": len(late_known_bam),
        "late_bam1_tight_span2": len(late_b1_tight),
        "late_bam1_wide_span3p": len(late_b1_wide),
        "late_bam0_tight_span2": len(late_b0_tight),
        "late_bam0_wide_span3p": len(late_b0_wide),
        "late_venues": dict(C.Counter(c["dex_venue"] for c in late_known_bam)),
        "early_ctrl_t1_pool": len(early_t1),
        "early_ctrl_t2_pool": len(early_t2),
        "late_ctrl_t1_pool": len(late_t1),
        "late_ctrl_t2_pool": len(late_t2),
    }
    print("[Population]", json.dumps(pop_stats, indent=2), flush=True)

    # [3/4] Stratified Sampling (20 + 20 + 20 + 20 = 80)
    print("[3/4] Drawing stratified N=80 arms (A1=20, A2=20, B1=20 [10 BAM+10 non-BAM], B2=20 [10+10])...", flush=True)
    used_ps: set[tuple[str, int]] = set()

    # Arm A1 (20 Early strict): 12 tight (tx_span=2) + 8 wide (tx_span>=3)
    n_e_tight = min(12, len(early_tight))
    n_e_wide = 20 - n_e_tight
    a1_tight = sample_diverse_positives(early_tight, n_e_tight, rng, max_per_attacker=2, used_ps=used_ps)
    for c in a1_tight:
        c["arm"] = "A1_early_strict"
        c["stratum"] = "early_tight_span2"
        c["stratum_pop_N"] = len(early_tight)
        c["stratum_sample_n"] = len(a1_tight)
        c["ht_weight"] = round(len(early_tight) / max(1, len(a1_tight)), 4)
        used_ps.add((c["pool"], c["slot"]))

    a1_wide = sample_diverse_positives(early_wide, n_e_wide, rng, max_per_attacker=2, used_ps=used_ps)
    for c in a1_wide:
        c["arm"] = "A1_early_strict"
        c["stratum"] = "early_wide_span3p"
        c["stratum_pop_N"] = len(early_wide)
        c["stratum_sample_n"] = len(a1_wide)
        c["ht_weight"] = round(len(early_wide) / max(1, len(a1_wide)), 4)
        used_ps.add((c["pool"], c["slot"]))
    arm_a1 = a1_tight + a1_wide

    # Arm B1 (20 Late strict): 10 BAM (D=1) + 10 non-BAM (D=0), each up to 5 tight + remaining wide
    b1_bam1_t = sample_diverse_positives(late_b1_tight, min(5, len(late_b1_tight)), rng, max_per_attacker=2, used_ps=used_ps)
    for c in b1_bam1_t:
        c["arm"] = "B1_late_strict"
        c["stratum"] = "late_bam1_tight_span2"
        c["stratum_pop_N"] = len(late_b1_tight)
        c["stratum_sample_n"] = len(b1_bam1_t)
        c["ht_weight"] = round(len(late_b1_tight) / max(1, len(b1_bam1_t)), 4)
        used_ps.add((c["pool"], c["slot"]))

    b1_bam1_w = sample_diverse_positives(late_b1_wide, 10 - len(b1_bam1_t), rng, max_per_attacker=2, used_ps=used_ps)
    for c in b1_bam1_w:
        c["arm"] = "B1_late_strict"
        c["stratum"] = "late_bam1_wide_span3p"
        c["stratum_pop_N"] = len(late_b1_wide)
        c["stratum_sample_n"] = len(b1_bam1_w)
        c["ht_weight"] = round(len(late_b1_wide) / max(1, len(b1_bam1_w)), 4)
        used_ps.add((c["pool"], c["slot"]))

    b1_bam0_t = sample_diverse_positives(late_b0_tight, min(5, len(late_b0_tight)), rng, max_per_attacker=2, used_ps=used_ps)
    for c in b1_bam0_t:
        c["arm"] = "B1_late_strict"
        c["stratum"] = "late_bam0_tight_span2"
        c["stratum_pop_N"] = len(late_b0_tight)
        c["stratum_sample_n"] = len(b1_bam0_t)
        c["ht_weight"] = round(len(late_b0_tight) / max(1, len(b1_bam0_t)), 4)
        used_ps.add((c["pool"], c["slot"]))

    b1_bam0_w = sample_diverse_positives(late_b0_wide, 10 - len(b1_bam0_t), rng, max_per_attacker=2, used_ps=used_ps)
    for c in b1_bam0_w:
        c["arm"] = "B1_late_strict"
        c["stratum"] = "late_bam0_wide_span3p"
        c["stratum_pop_N"] = len(late_b0_wide)
        c["stratum_sample_n"] = len(b1_bam0_w)
        c["ht_weight"] = round(len(late_b0_wide) / max(1, len(b1_bam0_w)), 4)
        used_ps.add((c["pool"], c["slot"]))

    arm_b1 = b1_bam1_t + b1_bam1_w + b1_bam0_t + b1_bam0_w

    # Arm A2 (20 Early same-pool matched controls)
    arm_a2 = match_controls_1to1(arm_a1, early_t1, early_t2, rng, require_bam_match=False, used_ps=used_ps)
    for c in arm_a2:
        c["arm"] = "A2_early_samepool_ctrl"
        c["stratum"] = "early_ctrl_tight" if c["tx_span"] == 2 else "early_ctrl_wide"
        c["stratum_pop_N"] = None
        c["stratum_sample_n"] = None
        c["ht_weight"] = 1.0

    # Arm B2 (20 Late same-pool matched controls, 10 BAM + 10 non-BAM)
    arm_b2 = match_controls_1to1(arm_b1, late_t1, late_t2, rng, require_bam_match=True, used_ps=used_ps)
    for c in arm_b2:
        c["arm"] = "B2_late_samepool_ctrl"
        c["stratum"] = f"late_bam{c['bam_trillium']}_ctrl_{'tight' if c['tx_span'] == 2 else 'wide'}"
        c["stratum_pop_N"] = None
        c["stratum_sample_n"] = None
        c["ht_weight"] = 1.0

    all_80 = arm_a1 + arm_a2 + arm_b1 + arm_b2
    assert len(all_80) == 80, f"Expected 80 items, got {len(all_80)}"

    # Shuffle all 80 items together with fixed seed so era, arm, and BAM are completely randomized
    rng.shuffle(all_80)

    key_items: dict[str, dict] = {}
    blinded_rows: list[dict] = []
    for i, item in enumerate(all_80, 1):
        bid = f"SPB_{i:02d}"
        key_items[bid] = item
        blinded_rows.append({
            "blind_id": bid,
            "dex_venue": item["dex_venue"],
            "pool_short": short_pool(item["pool"]),
            "tx_span": int(item["tx_span"]),
            "slot_pool_swaps": int(item["slot_pool_swaps"]),
            "solscan_tx1": f"https://solscan.io/tx/{item['sig_a']}",
            "solscan_tx2_mid": f"https://solscan.io/tx/{item['sig_v']}",
            "solscan_tx3": f"https://solscan.io/tx/{item['sig_c']}",
        })

    # Compute balance & match quality diagnostics
    arm_counts = dict(C.Counter(x["arm"] for x in all_80))
    stratum_counts = dict(C.Counter(x["stratum"] for x in all_80))
    ctrl_subtypes = {
        "early_A2": dict(C.Counter(x["control_subtype"] for x in arm_a2)),
        "late_B2": dict(C.Counter(x["control_subtype"] for x in arm_b2)),
    }
    match_quality = {
        "A2_exact_venue": sum(x["match_exact_venue"] for x in arm_a2),
        "A2_exact_span_bin": sum(x["match_exact_span_bin"] for x in arm_a2),
        "A2_exact_act_bin": sum(x["match_exact_act_bin"] for x in arm_a2),
        "A2_tier1_same_wallet_rt": sum(1 for x in arm_a2 if x["control_tier"] == 1),
        "B2_exact_bam": sum(x["match_exact_bam"] for x in arm_b2),
        "B2_exact_venue": sum(x["match_exact_venue"] for x in arm_b2),
        "B2_exact_span_bin": sum(x["match_exact_span_bin"] for x in arm_b2),
        "B2_exact_act_bin": sum(x["match_exact_act_bin"] for x in arm_b2),
        "B2_tier1_same_wallet_rt": sum(1 for x in arm_b2 if x["control_tier"] == 1),
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    key_obj = {
        "version": "samepool-blind-80-v6-20270101",
        "seed": args.seed,
        "n_total": 80,
        "arm_counts": arm_counts,
        "stratum_counts": stratum_counts,
        "population_stats": pop_stats,
        "control_subtypes": ctrl_subtypes,
        "match_quality": match_quality,
        "items": key_items,
    }
    key_bytes = (json.dumps(key_obj, indent=2, sort_keys=True) + "\n").encode("utf-8")
    key_sha256 = hashlib.sha256(key_bytes).hexdigest()

    key_path = args.out_dir / "samepool_blind_80_key.json"
    sha_path = args.out_dir / "samepool_blind_80_key.sha256"
    blind_path = args.out_dir / "samepool_blind_80_blinded.json"
    summary_path = args.out_dir / "samepool_blind_80_summary.json"

    key_path.write_bytes(key_bytes)
    sha_path.write_text(f"{key_sha256}  samepool_blind_80_key.json\n", encoding="utf-8")

    blind_obj = {
        "version": "samepool-blind-80-v6-20270101",
        "seed": args.seed,
        "n_total": 80,
        "key_sha256_precommit": key_sha256,
        "rows": blinded_rows,
    }
    blind_path.write_text(json.dumps(blind_obj, indent=2) + "\n", encoding="utf-8")

    summary_obj = {
        "version": "samepool-blind-80-v6-20270101",
        "runtime_s": round(time.time() - t0, 1),
        "seed": args.seed,
        "key_sha256_precommit": key_sha256,
        "arm_counts": arm_counts,
        "stratum_counts": stratum_counts,
        "population_stats": pop_stats,
        "control_subtypes": ctrl_subtypes,
        "match_quality": match_quality,
    }
    summary_path.write_text(json.dumps(summary_obj, indent=2) + "\n", encoding="utf-8")

    print(f"[4/4] DONE in {summary_obj['runtime_s']}s | key SHA-256 = {key_sha256}", flush=True)
    print("[Match Quality]", json.dumps(match_quality, indent=2), flush=True)
    print("[Control Subtypes]", json.dumps(ctrl_subtypes, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
