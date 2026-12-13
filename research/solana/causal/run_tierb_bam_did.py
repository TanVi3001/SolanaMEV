#!/usr/bin/env python3
"""M4-02 + M4-05: Real Tier-B BAM Staggered DiD, Pre-trend, Placebo & Order-Flow Balance.

Runs on the 546 finalized 64-slot clusters across the 40 Tier-B epochs (e741..e1072):
  1. Applies Lemma-1 interior trim ([min_slot + 8, max_slot - 8]) per 64-slot cluster.
  2. Resolves true on-chain slot leader (rewardType == 'Fee' pubkey) once per 4-slot turn
     via batched JSON-RPC `getBlock(rewards=True)` with incremental disk caching.
  3. Joins exact ValidatorHistory on-chain BAM adoption status from `validator_epoch_bam.csv.gz`
     (BAM/FireBAM or bam_status=='connected' -> treated; explicit non-BAM client -> control;
      unset/unknown -> excluded from control & treated pools).
  4. Computes Callaway-Sant'Anna style dynamic ATT (`did_bam.csv`), overall post-BAM ATT
     (`e2_bam_est`, `e2_bam_ci`), pre-trend test, in-time placebo test, retail order-flow
     balance test, and leader BAM heatmap (`leader_heat_bam.csv`).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import gzip
import json
import math
import random
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

SOLANA_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOLANA_ROOT / "detection"))
sys.path.insert(0, str(SOLANA_ROOT / "causal"))

from m3_02_cross_slot import M302Config
from pipeline_select import detect_cross_slot_and_evasive, extract_swaps_from_range_dir, pipeline_info
from m4_01_panel import build_leader_epoch_panel, period_label_for_epoch
from m4_02_to_06_estimators import (
    _cluster_wild_bootstrap_ci,
    _mean,
    evaluate_pretrend_and_placebo,
    write_did_bam_csv,
    write_leader_heat_csv,
)

DEFAULT_RPC = "https://api.mainnet-beta.solana.com"
SCRIPT_VERSION = "m4-tierb-bam-did-v1.0.0"


def discover_j1_range_dirs(root: Path) -> list[Path]:
    seen: set[Path] = set()
    out: list[Path] = []
    for tx_p in sorted(root.rglob("transactions.parquet")):
        rdir = tx_p.parent.resolve()
        if ".staging" in rdir.parts or rdir.name.endswith(".tmp"):
            continue
        if tx_p.stat().st_size < 512 or not (rdir / "slots.parquet").exists():
            continue
        if rdir not in seen:
            seen.add(rdir)
            out.append(rdir)
    return out


def _rpc_batch_leaders(
    turn_slots: list[tuple[int, list[int]]],
    rpc_url: str,
) -> dict[int, str]:
    """Resolve leader pubkeys for a small batch of (turn, candidate_slots) tuples."""
    resolved: dict[int, str] = {}
    if not turn_slots:
        return resolved

    # Try first representative present slot of each turn in one JSON-RPC batch
    req_items = []
    id_to_turn: dict[int, int] = {}
    for idx, (turn, cslots) in enumerate(turn_slots):
        id_to_turn[idx] = turn
        req_items.append({
            "jsonrpc": "2.0",
            "id": idx,
            "method": "getBlock",
            "params": [
                cslots[0],
                {
                    "encoding": "json",
                    "transactionDetails": "none",
                    "rewards": True,
                    "maxSupportedTransactionVersion": 1,
                },
            ],
        })

    for attempt in range(4):
        try:
            body = json.dumps(req_items).encode("utf-8")
            req = urllib.request.Request(
                rpc_url,
                data=body,
                headers={"Content-Type": "application/json", "User-Agent": "SolanaMEV-M4-DiD/1.0"},
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if isinstance(payload, list):
                for entry in payload:
                    if not isinstance(entry, dict):
                        continue
                    turn = id_to_turn.get(int(entry.get("id", -1)))
                    res = entry.get("result")
                    if turn is None or not isinstance(res, dict):
                        continue
                    for rw in res.get("rewards") or []:
                        if rw.get("rewardType") == "Fee" and rw.get("pubkey"):
                            resolved[turn] = str(rw["pubkey"])
                            break
            break
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 502, 503, 504) and attempt < 3:
                time.sleep(1.2 * (attempt + 1))
                continue
            break
        except Exception:
            if attempt < 3:
                time.sleep(0.8 * (attempt + 1))
                continue
            break
    return resolved


def resolve_all_turn_leaders(
    turn_to_slots: dict[int, list[int]],
    cache_path: Path,
    *,
    rpc_url: str,
    batch_size: int = 10,
    workers: int = 2,
) -> dict[int, str]:
    cache: dict[int, str] = {}
    if cache_path.exists():
        try:
            raw = json.loads(cache_path.read_text(encoding="utf-8"))
            cache = {int(k): str(v) for k, v in raw.items()}
        except Exception:
            cache = {}

    todo = [(t, s) for t, s in sorted(turn_to_slots.items()) if t not in cache]
    print(f"[M4-DiD] Turns total={len(turn_to_slots)}, cached={len(cache)}, to_fetch={len(todo)}", flush=True)
    if not todo:
        return cache

    batches = [todo[i : i + batch_size] for i in range(0, len(todo), batch_size)]
    done_batches = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_rpc_batch_leaders, b, rpc_url) for b in batches]
        for fut in concurrent.futures.as_completed(futs):
            res = fut.result()
            cache.update(res)
            done_batches += 1
            if done_batches % 25 == 0 or done_batches == len(batches):
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = cache_path.with_suffix(".tmp")
                tmp.write_text(json.dumps({str(k): v for k, v in cache.items()}), encoding="utf-8")
                tmp.replace(cache_path)
                print(
                    f"[M4-DiD] Leader RPC batches {done_batches}/{len(batches)} | resolved={len(cache)}/{len(turn_to_slots)}",
                    flush=True,
                )
    return cache


def load_bam_adoption_map(bam_csv: Path) -> tuple[dict[tuple[str, int], bool | None], dict[str, int | None]]:
    """Load real ValidatorHistory BAM status keyed by (identity_pubkey, epoch)."""
    by_ident_ep: dict[str, dict[int, bool | None]] = defaultdict(dict)
    opener = gzip.open if bam_csv.suffix == ".gz" else open
    with opener(bam_csv, "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ident = (r.get("identity_account_at_snapshot") or "").strip()
            if not ident:
                continue
            ep = int(r["epoch"])
            st = (r.get("bam_status") or "").strip()
            fam = (r.get("client_family") or "").strip()
            if st == "connected" or fam in ("BAM", "FireBAM"):
                val: bool | None = True
            elif st == "not_connected" or fam in ("Agave", "JitoLabs", "Firedancer"):
                val = False
            else:
                val = None
            # Prefer known True/False over None if duplicate rows exist
            prev = by_ident_ep[ident].get(ep)
            if prev is None or val is True:
                by_ident_ep[ident][ep] = val

    flat: dict[tuple[str, int], bool | None] = {}
    first_bam: dict[str, int | None] = {}
    for ident, emap in by_ident_ep.items():
        pos_eps = [ep for ep, v in emap.items() if v is True]
        first_bam[ident] = min(pos_eps) if pos_eps else None
        for ep, v in emap.items():
            flat[(ident, ep)] = v
    return flat, first_bam


def compute_tiered_staggered_did(
    by_leader_epoch: dict[tuple[str, int], float],
    cohort_by_leader: dict[str, int | None],
    *,
    epoch_bin_width: int = 10,
    max_bin: int = 6,
    n_boot: int = 999,
    seed: int = 20261127,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Callaway-Sant'Anna style dynamic & overall ATT for unevenly spaced Tier-B epochs."""
    epochs_present = sorted({ep for _, ep in by_leader_epoch})
    treated_leaders = {l: g for l, g in cohort_by_leader.items() if g is not None}

    rel_clusters: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    post_clusters: dict[str, list[float]] = defaultdict(list)
    pre_treat_vals: list[float] = []

    for leader_i, g in treated_leaders.items():
        # Latest observed pre-treatment epoch for leader_i before g
        pre_eps = [ep for ep in epochs_present if ep < g and (leader_i, ep) in by_leader_epoch]
        if not pre_eps:
            continue
        base_ep = pre_eps[-1]
        y_i_base = by_leader_epoch[(leader_i, base_ep)]
        pre_treat_vals.append(y_i_base)

        for t in epochs_present:
            if (leader_i, t) not in by_leader_epoch:
                continue
            rbin = int(round((t - g) / float(epoch_bin_width)))
            rbin = max(-max_bin, min(max_bin, rbin))
            if t < g and rbin >= 0:
                rbin = -1
            elif t >= g and rbin < 0:
                rbin = 0

            if rbin == -1 and t < g:
                rel_clusters[-1][leader_i].append(0.0)
                continue

            ctrl_diffs: list[float] = []
            for leader_j, g_j in cohort_by_leader.items():
                if g_j is not None and g_j <= max(t, g):
                    continue
                if (leader_j, t) in by_leader_epoch and (leader_j, base_ep) in by_leader_epoch:
                    ctrl_diffs.append(by_leader_epoch[(leader_j, t)] - by_leader_epoch[(leader_j, base_ep)])
            if not ctrl_diffs:
                continue

            did_val = (by_leader_epoch[(leader_i, t)] - y_i_base) - _mean(ctrl_diffs)
            rel_clusters[rbin][leader_i].append(did_val)
            if t >= g:
                post_clusters[leader_i].append(did_val)

    event_rows: list[dict[str, Any]] = []
    for rbin in sorted(rel_clusters):
        if rbin == -1:
            event_rows.append({"rel_epoch": -1, "att": 0.0, "lo": 0.0, "hi": 0.0})
        else:
            att, lo, hi = _cluster_wild_bootstrap_ci(rel_clusters[rbin], n_boot=n_boot, seed=seed + rbin + 100)
            event_rows.append({"rel_epoch": rbin, "att": att, "lo": lo, "hi": hi})

    post_att, post_lo, post_hi = _cluster_wild_bootstrap_ci(post_clusters, n_boot=n_boot, seed=seed + 999)
    summary = {
        "treated_leaders_with_pre_post": len(post_clusters),
        "baseline_pre_mean": round(_mean(pre_treat_vals), 4) if pre_treat_vals else None,
        "post_att": round(post_att, 4),
        "post_ci_lo": round(post_lo, 4),
        "post_ci_hi": round(post_hi, 4),
        "post_ci_half": round(max(abs(post_hi - post_att), abs(post_att - post_lo)), 4),
    }
    return event_rows, summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--j1-root", type=Path, required=True)
    ap.add_argument("--bam-csv", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--leader-cache", type=Path, default=None)
    ap.add_argument("--rpc-url", type=str, default=DEFAULT_RPC)
    ap.add_argument("--batch-size", type=int, default=10)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--lemma1-margin", type=int, default=8)
    args = ap.parse_args()

    t0 = time.time()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "pipeline_info.json").write_text(json.dumps(pipeline_info(), indent=2) + "\n", encoding="utf-8")
    range_dirs = discover_j1_range_dirs(args.j1_root)
    if not range_dirs:
        raise FileNotFoundError(f"No finalized clusters under {args.j1_root}")
    print(f"[M4-DiD] Found {len(range_dirs)} finalized Tier-B clusters", flush=True)

    # Phase 1: Collect interior present slots per 4-slot turn
    turn_to_slots: dict[int, list[int]] = defaultdict(list)
    cluster_bounds: dict[Path, tuple[int, int, int, int]] = {}
    for rdir in range_dirs:
        st = pq.read_table(rdir / "slots.parquet", columns=["epoch", "slot", "block_status"])
        epochs = st["epoch"].to_pylist()
        slots = st["slot"].to_pylist()
        statuses = st["block_status"].to_pylist()
        if not slots:
            continue
        s_min, s_max = min(slots), max(slots)
        lo, hi = s_min + args.lemma1_margin, s_max - args.lemma1_margin
        ep = int(epochs[0])
        present_cnt = 0
        for sl, bstat in zip(slots, statuses):
            if lo <= sl <= hi and bstat == "present":
                present_cnt += 1
                turn_to_slots[sl // 4].append(int(sl))
        cluster_bounds[rdir] = (ep, lo, hi, present_cnt)

    # Phase 2: Resolve true slot leaders via cached getBlock(rewards=True)
    cache_path = args.leader_cache or (args.out_dir / "tierb_turn_leader_cache.json")
    turn_leader = resolve_all_turn_leaders(
        turn_to_slots, cache_path, rpc_url=args.rpc_url, batch_size=args.batch_size, workers=args.workers
    )

    # Phase 3: Extract interior swaps & W=4 sandwiches keyed by (leader_id, epoch)
    agg: dict[tuple[str, int], dict[str, Any]] = {}
    sandwich_wallets: set[str] = set()
    w4_records: list[dict[str, Any]] = []
    all_interior_events = []
    interior_slots_by_le: dict[tuple[str, int], int] = defaultdict(int)

    for turn, slots_list in turn_to_slots.items():
        lid = turn_leader.get(turn)
        if not lid:
            continue
        # Look up epoch cleanly from any slot isn't recorded here, counted in swap loop below

    for idx, rdir in enumerate(range_dirs):
        if rdir not in cluster_bounds:
            continue
        ep, lo, hi, _ = cluster_bounds[rdir]
        # Count interior slots per resolved leader
        st = pq.read_table(rdir / "slots.parquet", columns=["slot", "block_status"])
        for sl, bstat in zip(st["slot"].to_pylist(), st["block_status"].to_pylist()):
            if lo <= sl <= hi and bstat == "present":
                lid = turn_leader.get(sl // 4)
                if lid:
                    interior_slots_by_le[(lid, ep)] += 1

        events, _ = extract_swaps_from_range_dir(rdir)
        for ev in events:
            sl = int(ev.slot)
            if not (lo <= sl <= hi):
                continue
            lid = turn_leader.get(sl // 4)
            if not lid:
                continue
            all_interior_events.append((lid, ep, ev))

        cases_by_w, _ = detect_cross_slot_and_evasive(events, M302Config(windows=(4,)))
        for c in cases_by_w[4]:
            cd = c.to_dict()
            vslot = int(cd["victim_slot"])
            if not (lo <= vslot <= hi):
                continue
            lid = turn_leader.get(vslot // 4)
            if not lid:
                continue
            for wk in ("attacker_frontrun", "attacker_backrun"):
                if cd.get(wk):
                    sandwich_wallets.add(str(cd[wk]))
            cd["_leader_id"] = lid
            w4_records.append(cd)

        if (idx + 1) % 100 == 0 or (idx + 1) == len(range_dirs):
            print(f"[M4-DiD] Extracted {idx + 1}/{len(range_dirs)} clusters", flush=True)

    # Aggregate panel
    bam_map, first_bam_map = load_bam_adoption_map(args.bam_csv)
    for lid, ep, ev in all_interior_events:
        row = agg.setdefault(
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
        trader = str(ev.trader or ev.fee_payer)
        if trader not in sandwich_wallets:
            row["eligible_swaps_retail"] += 1

    for cd in w4_records:
        ep = int(cd.get("epoch", 0))
        lid = str(cd["_leader_id"])
        row = agg.get((lid, ep))
        if not row:
            continue
        vslot = int(cd.get("victim_slot", 0))
        fslot = int(cd.get("frontrun_slot", vslot))
        bslot = int(cd.get("backrun_slot", vslot))
        pat = str(cd.get("pattern", "")).lower()
        if "evasive" in pat or "h2" in pat or "h3" in pat:
            row["sandwiches_evasive"] += 1
        elif fslot == vslot == bslot:
            row["sandwiches_same_slot"] += 1
        else:
            row["sandwiches_cross_slot"] += 1
        row["sandwiches_retail_total"] += 1

    panel = build_leader_epoch_panel(list(agg.values()))

    # Phase 5: M4-02 DiD + M4-05 Diagnostics
    y_all: dict[tuple[str, int], float] = {}
    y_same: dict[tuple[str, int], float] = {}
    y_cross: dict[tuple[str, int], float] = {}
    retail_flow: dict[tuple[str, int], float] = {}
    cohort_by_leader: dict[str, int | None] = {}
    known_bam_rows = 0

    for r in panel:
        if r.bam_connected is None:
            continue
        known_bam_rows += 1
        cohort_by_leader[r.leader_id] = r.first_bam_epoch
        if r.y_all_per_10k is not None:
            y_all[(r.leader_id, r.epoch)] = r.y_all_per_10k
        if r.y_same_per_10k is not None:
            y_same[(r.leader_id, r.epoch)] = r.y_same_per_10k
        if r.y_cross_per_10k is not None:
            y_cross[(r.leader_id, r.epoch)] = r.y_cross_per_10k
        sl_cnt = interior_slots_by_le.get((r.leader_id, r.epoch), 0)
        if sl_cnt > 0:
            retail_flow[(r.leader_id, r.epoch)] = r.eligible_swaps_retail / float(sl_cnt)

    did_rows, did_summary = compute_tiered_staggered_did(y_all, cohort_by_leader)
    _, same_summary = compute_tiered_staggered_did(y_same, cohort_by_leader, n_boot=499)
    _, cross_summary = compute_tiered_staggered_did(y_cross, cohort_by_leader, n_boot=499)
    _, balance_summary = compute_tiered_staggered_did(retail_flow, cohort_by_leader, n_boot=499)

    pretrend = evaluate_pretrend_and_placebo(did_rows)

    # In-time placebo test: restrict to pre-BAM epochs (t < 854) and shift adoption by -60 epochs
    y_pre_only = {(l, ep): y for (l, ep), y in y_all.items() if ep < 854}
    placebo_cohort = {
        l: ((g - 180) if g is not None else None)
        for l, g in cohort_by_leader.items()
    }
    _, placebo_summary = compute_tiered_staggered_did(y_pre_only, placebo_cohort, n_boot=499)

    # Leader BAM heatmap (Top-12 leaders by swap volume & known BAM)
    by_leader_swaps: dict[str, int] = defaultdict(int)
    for r in panel:
        if r.bam_connected is not None:
            by_leader_swaps[r.leader_id] += r.eligible_swaps_all
    top12 = [l for l, _ in sorted(by_leader_swaps.items(), key=lambda kv: -kv[1])[:12]]
    alias = {l: i + 1 for i, l in enumerate(top12)}
    heat_buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
    heat_bam: dict[tuple[int, int], list[bool]] = defaultdict(list)
    for r in panel:
        if r.leader_id not in alias:
            continue
        pnum = int(r.period.lstrip("P"))
        if r.y_all_per_10k is not None:
            heat_buckets[(pnum, alias[r.leader_id])].append(r.y_all_per_10k)
        if r.bam_connected is not None:
            heat_bam[(pnum, alias[r.leader_id])].append(r.bam_connected)
    periods = sorted({int(r.period.lstrip("P")) for r in panel})
    heat_rows = []
    for lnum in range(1, len(top12) + 1):
        for pnum in periods:
            vals = heat_buckets.get((pnum, lnum), [])
            bams = heat_bam.get((pnum, lnum), [])
            heat_rows.append({
                "period": pnum,
                "leader": lnum,
                "rate": round(_mean(vals), 4) if vals else "",
                "bam": (int(sum(bams) >= len(bams) / 2.0) if bams else -1),
            })

    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_did_bam_csv(did_rows, args.out_dir / "did_bam.csv")
    write_leader_heat_csv(heat_rows, args.out_dir / "leader_heat_bam.csv")

    treated_n = sum(1 for g in cohort_by_leader.values() if g is not None)
    report = {
        "script_version": SCRIPT_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "elapsed_seconds": round(time.time() - t0, 2),
        "clusters_processed": len(range_dirs),
        "turns_total": len(turn_to_slots),
        "turns_resolved": sum(1 for t in turn_to_slots if t in turn_leader),
        "panel_rows_total": len(panel),
        "panel_rows_known_bam": known_bam_rows,
        "unique_leaders_known_bam": len(cohort_by_leader),
        "treated_leaders_count": treated_n,
        "treated_share_pct": round(100.0 * treated_n / max(1, len(cohort_by_leader)), 1),
        "m4_02_did_overall": did_summary,
        "m4_02_did_same_slot": same_summary,
        "m4_02_did_cross_slot": cross_summary,
        "m4_02_did_event_rows": did_rows,
        "m4_05_pretrend": pretrend,
        "m4_05_placebo": placebo_summary,
        "m4_05_retail_flow_balance": balance_summary,
    }
    (args.out_dir / "did_bam_m4_summary.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in report.items() if k != "m4_02_did_event_rows"}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
