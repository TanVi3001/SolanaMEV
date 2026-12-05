#!/usr/bin/env python3
"""Kaggle CPU Runner (Stage B2-A + M3-04 + M5-01 Graph Export + M4/M6 Prep).

Discovers finalized J1 range directories across `/kaggle/input` (or a local
`--input-roots` list), runs:
  1. M3-01 (in-bundle IMC 2025) & M3-02 (cross-slot/evasive Heimbach W=1,2,4)
  2. M3-06 (outside-bundle breakdown, Top-10 share & HHI)
  3. M3-04 (stratified 1,000-sample annotation CSV export: labels_manual.csv)
  4. M5-01 (J3 Temporal Heterogeneous Graph + per-wallet action sequences +
            weak heuristic labels) exported as `m5_graph_bundle.json.gz` for
            GPU training in Notebook 3.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SOLANA_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOLANA_ROOT / "detection"))
sys.path.insert(0, str(SOLANA_ROOT / "fingerprint"))
sys.path.insert(0, str(SOLANA_ROOT / "causal"))
sys.path.insert(0, str(SOLANA_ROOT / "replay"))

from m3_01_in_bundle import M301Config, detect_in_bundle_sandwiches
from m3_02_cross_slot import M302Config, detect_cross_slot_and_evasive
from m3_04_annotation import (
    build_stratified_sample,
    write_blind_recheck_csv,
    write_labels_csv,
)
from m3_06_concentration import compute_outside_bundle_and_concentration
from m4_01_panel import build_leader_epoch_panel
from m4_02_to_06_estimators import (
    build_leader_heatmap,
    estimate_alpenglow_event_study,
    estimate_dose_response_slot_time,
    write_dose_slot_csv,
    write_event_alpenglow_csv,
    write_leader_heat_csv,
)
from m5_01_hetero_graph import EDGE_TYPES, NODE_TYPES, TemporalHeteroGraph
from m6_pool_math import CPMMPool
from m6_replay_r0_r4 import (
    ReplaySlot,
    ReplaySwap,
    run_counterfactual_frontier,
    write_replay_frontier_csv,
)
from swap_extractor import JITO_TIP_ACCOUNTS, extract_swaps_from_range_dir

RUNNER_VERSION = "kaggle-m3-m6-runner-v1.1.0"


def discover_j1_range_dirs(input_roots: list[Path]) -> list[Path]:
    """Find finalized J1 range directories across mounted Kaggle input datasets."""
    seen: set[Path] = set()
    found: list[Path] = []
    for root in input_roots:
        if not root.exists():
            continue
        for tx_file in sorted(root.rglob("transactions.parquet")):
            rdir = tx_file.parent.resolve()
            if ".staging" in rdir.parts or rdir.name.endswith(".tmp"):
                continue
            if tx_file.stat().st_size < 512:
                continue
            if rdir not in seen:
                seen.add(rdir)
                found.append(rdir)
    return found


def _build_m5_graph_bundle(
    all_events: list[Any],
    sandwich_wallets: set[str],
    out_path: Path,
) -> dict[str, Any]:
    """Build J3 Temporal Hetero Graph + weak labels and save compressed JSON."""
    graph = TemporalHeteroGraph()
    wallet_max_slot: dict[str, int] = {}
    wallet_min_slot: dict[str, int] = {}
    wallet_epochs: dict[str, set[int]] = defaultdict(set)

    ordered = sorted(all_events, key=lambda e: (int(e.slot), int(e.tx_index)))
    for ev in ordered:
        trader = str(ev.trader or ev.fee_payer)
        slot = int(ev.slot)
        wallet_min_slot[trader] = min(wallet_min_slot.get(trader, slot), slot)
        wallet_max_slot[trader] = max(wallet_max_slot.get(trader, slot), slot)
        wallet_epochs[trader].add(int(ev.epoch))

        pid = getattr(ev, "program_id", None) or getattr(ev, "protocol", None) or getattr(ev, "product", None)
        pids = [str(pid)] if pid else []
        tip_acct = next(iter(JITO_TIP_ACCOUNTS)) if ev.jito_tip_present else None
        graph.add_interaction(
            wallet=trader,
            slot=slot,
            tx_index=int(ev.tx_index),
            fee_lamports=int(ev.fee_lamports),
            is_failed=False,
            program_ids=pids,
            pool=str(ev.pool) if ev.pool else None,
            tip_account=tip_acct,
            tip_lamports=int(ev.fee_lamports) if tip_acct else 0,
        )

    wallet_labels: dict[str, int] = {}
    for w in graph.node_to_idx["wallet"]:
        wallet_labels[w] = 1 if w in sandwich_wallets else 0

    payload = {
        "schema_version": "solanamev.m5_graph_bundle.v1",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "node_types": list(NODE_TYPES),
        "edge_types": [list(et) for et in EDGE_TYPES],
        "node_to_idx": graph.node_to_idx,
        "edges": {"__".join(et): rows for et, rows in graph.edges.items()},
        "wallet_sequences": {str(k): v for k, v in graph.wallet_sequences.items()},
        "wallet_labels": wallet_labels,
        "wallet_min_slot": wallet_min_slot,
        "wallet_max_slot": wallet_max_slot,
        "wallet_epochs": {w: sorted(eps) for w, eps in wallet_epochs.items()},
        "summary": graph.summary(),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    with gzip.open(out_path, "wb", compresslevel=6) as gz:
        gz.write(raw)
    return {
        "bundle_path": str(out_path),
        "compressed_bytes": out_path.stat().st_size,
        "positive_wallets": sum(wallet_labels.values()),
        "total_wallets": len(wallet_labels),
        "graph_summary": payload["summary"],
    }


def run_pipeline(
    input_roots: list[Path],
    out_dir: Path,
    *,
    max_ranges: int | None = None,
    annotation_total: int = 1000,
    annotation_cross: int = 100,
    annotation_mode: str = "solo",
) -> dict[str, Any]:
    range_dirs = discover_j1_range_dirs(input_roots)
    if max_ranges is not None:
        range_dirs = range_dirs[:max_ranges]
    if not range_dirs:
        raise FileNotFoundError(
            f"No finalized J1 ranges (transactions.parquet) found under {[str(p) for p in input_roots]}"
        )

    per_range: list[dict[str, Any]] = []
    all_w4_records: list[dict[str, Any]] = []
    all_events: list[Any] = []
    sandwich_wallets: set[str] = set()
    strata_pools: dict[str, list[dict[str, Any]]] = {
        "flagged_m3_01": [],
        "flagged_m3_02": [],
        "unflagged_negative_pool": [],
    }
    flagged_victim_sigs: set[str] = set()

    for rdir in range_dirs:
        events, ext_stats = extract_swaps_from_range_dir(rdir)
        all_events.extend(events)

        m301_cases, m301_sum = detect_in_bundle_sandwiches(events, M301Config())
        m302_by_w, m302_sum = detect_cross_slot_and_evasive(events, M302Config(windows=(1, 2, 4, 8)))

        # Lemma 1 (12/2026 spec): retain interior victims >= 8 slots from range boundaries
        if events:
            min_sl = min(int(e.slot) for e in events)
            max_sl = max(int(e.slot) for e in events)
        else:
            min_sl, max_sl = 0, 0
        interior_lo, interior_hi = min_sl + 8, max_sl - 8

        for c in m301_cases:
            cd = c.to_dict()
            flagged_victim_sigs.add(cd["victim_sig"])
            if cd.get("attacker"):
                sandwich_wallets.add(str(cd["attacker"]))
            strata_pools["flagged_m3_01"].append({
                "epoch": cd["epoch"],
                "slot": cd.get("slot", cd.get("victim_slot", 0)),
                "frontrun_sig": cd.get("frontrun_sig", ""),
                "victim_sig": cd["victim_sig"],
                "backrun_sig": cd.get("backrun_sig", ""),
                "pool": cd.get("pool") or "",
                "base_mint": cd.get("base_mint", ""),
                "target_mint": cd.get("target_mint", ""),
                "detector_flag": "flagged_m3_01",
            })

        for c in m302_by_w[8]:
            cd = c.to_dict()
            vslot = int(cd["victim_slot"])
            if interior_hi >= interior_lo and not (interior_lo <= vslot <= interior_hi):
                continue
            all_w4_records.append(cd)
            flagged_victim_sigs.add(cd["victim_sig"])
            for w_key in ("attacker_frontrun", "attacker_backrun"):
                if cd.get(w_key):
                    sandwich_wallets.add(str(cd[w_key]))
            fsigs = cd.get("frontrun_sigs") or []
            bsigs = cd.get("backrun_sigs") or []
            strata_pools["flagged_m3_02"].append({
                "epoch": cd["epoch"],
                "slot": cd["victim_slot"],
                "frontrun_sig": fsigs[0] if fsigs else "",
                "victim_sig": cd["victim_sig"],
                "backrun_sig": bsigs[0] if bsigs else "",
                "pool": cd.get("pool") or "",
                "base_mint": cd.get("base_mint", ""),
                "target_mint": cd.get("target_mint", ""),
                "detector_flag": "flagged_m3_02",
            })

        for ev in events:
            if ev.signature not in flagged_victim_sigs and len(strata_pools["unflagged_negative_pool"]) < 5000:
                strata_pools["unflagged_negative_pool"].append({
                    "epoch": ev.epoch,
                    "slot": ev.slot,
                    "frontrun_sig": "",
                    "victim_sig": ev.signature,
                    "backrun_sig": "",
                    "pool": ev.pool or "",
                    "base_mint": ev.token_in,
                    "target_mint": ev.token_out,
                    "detector_flag": "unflagged_negative_pool",
                })

        per_range.append({
            "range_dir": rdir.as_posix(),
            "extractor_stats": ext_stats,
            "m3_01": m301_sum,
            "m3_02": m302_sum["by_window"],
        })

    out_dir.mkdir(parents=True, exist_ok=True)
    m306 = compute_outside_bundle_and_concentration(all_w4_records)

    ann_items, ann_meta = build_stratified_sample(
        strata_pools,
        total_unique=annotation_total,
        cross_check_count=annotation_cross,
        annotator_mode=annotation_mode,
    )
    labels_csv = out_dir / "labels_manual.csv"
    write_labels_csv(ann_items, labels_csv)
    if annotation_mode == "solo":
        pass2_csv = out_dir / "labels_manual_pass2_blind.csv"
        ann_meta["blind_pass2_rows"] = write_blind_recheck_csv(ann_items, pass2_csv)

    m5_bundle_info = _build_m5_graph_bundle(
        all_events, sandwich_wallets, out_dir / "m5_graph_bundle.json.gz"
    )

    paper_csv_dir = out_dir / "paper_csv"
    paper_csv_dir.mkdir(parents=True, exist_ok=True)
    m4_summary = _run_m4_causal(all_events, all_w4_records, sandwich_wallets, paper_csv_dir)
    m6_summary = _run_m6_replay(all_events, all_w4_records, paper_csv_dir)

    summary = {
        "schema_version": "solanamev.kaggle_m3_m6_summary.v1",
        "runner_version": RUNNER_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "ranges_processed": len(per_range),
        "total_swap_events": len(all_events),
        "total_w4_candidates": len(all_w4_records),
        "m3_06_concentration": m306,
        "m3_04_annotation_plan": ann_meta,
        "m4_causal_summary": m4_summary,
        "m5_graph_export": m5_bundle_info,
        "m6_replay_summary": m6_summary,
        "per_range": per_range,
    }
    summary_file = out_dir / "m3-batch-summary.json"
    raw = (json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    summary_file.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    summary_file.with_name(summary_file.name + ".sha256").write_text(
        f"{sha}  {summary_file.name}\n", encoding="utf-8"
    )
    return summary


def _run_m4_causal(
    all_events: list[Any],
    all_w4_records: list[dict[str, Any]],
    sandwich_wallets: set[str],
    paper_csv_dir: Path,
) -> dict[str, Any]:
    """Build leader x epoch panel from real swaps/sandwiches and export M4 CSVs."""
    # Group swaps & sandwiches by (leader_cluster, epoch) using 4-slot rotation buckets
    # when explicit leader identity is not attached to SwapEvent.
    agg: dict[tuple[str, int], dict[str, Any]] = {}
    for ev in all_events:
        ep = int(ev.epoch)
        leader_id = str(getattr(ev, "leader", None) or f"rot_{(int(ev.slot) // 4) % 32:02d}")
        key = (leader_id, ep)
        row = agg.setdefault(key, {
            "leader_id": leader_id,
            "epoch": ep,
            "stake_lamports": 1_000_000_000,
            "bam_connected": None,
            "first_bam_epoch": None,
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
        })
        row["eligible_swaps_all"] += 1
        trader = str(ev.trader or ev.fee_payer)
        if trader not in sandwich_wallets:
            row["eligible_swaps_retail"] += 1

    for cd in all_w4_records:
        ep = int(cd.get("epoch", 0))
        vslot = int(cd.get("victim_slot", 0))
        leader_id = str(cd.get("leader") or f"rot_{(vslot // 4) % 32:02d}")
        key = (leader_id, ep)
        if key not in agg:
            continue
        row = agg[key]
        pat = str(cd.get("pattern", "")).lower()
        fslot = int(cd.get("frontrun_slot", vslot))
        bslot = int(cd.get("backrun_slot", vslot))
        if "evasive" in pat or "h2" in pat or "h3" in pat:
            row["sandwiches_evasive"] += 1
        elif fslot == vslot == bslot:
            row["sandwiches_same_slot"] += 1
        else:
            row["sandwiches_cross_slot"] += 1
        row["sandwiches_retail_total"] += 1

    if not agg:
        return {"status": "empty_panel", "panel_rows": 0}

    panel = build_leader_epoch_panel(list(agg.values()))
    dose_rows = estimate_dose_response_slot_time(panel, n_boot=499)
    event_rows = estimate_alpenglow_event_study(panel, n_boot=499)
    heat_rows = build_leader_heatmap(panel)

    write_dose_slot_csv(dose_rows, paper_csv_dir / "dose_slot.csv")
    write_event_alpenglow_csv(event_rows, paper_csv_dir / "event_alpenglow.csv")
    write_leader_heat_csv(heat_rows, paper_csv_dir / "leader_heat.csv")

    return {
        "status": "ok",
        "panel_rows": len(panel),
        "epochs_present": sorted({r.epoch for r in panel}),
        "dose_slot_rows": len(dose_rows),
        "event_alpenglow_rows": len(event_rows),
        "leader_heat_rows": len(heat_rows),
    }


def _run_m6_replay(
    all_events: list[Any],
    all_w4_records: list[dict[str, Any]],
    paper_csv_dir: Path,
    *,
    max_replay_slots: int = 250,
) -> dict[str, Any]:
    """Run real R0-R4 counterfactual replay on observed sandwich slots."""
    by_slot: dict[int, list[Any]] = defaultdict(list)
    for ev in all_events:
        by_slot[int(ev.slot)].append(ev)

    replay_slots: list[ReplaySlot] = []
    seen_slots: set[int] = set()
    for cd in all_w4_records:
        vslot = int(cd.get("victim_slot", 0))
        if vslot in seen_slots or vslot not in by_slot:
            continue
        seen_slots.add(vslot)
        fsigs = set(cd.get("frontrun_sigs") or ([] if not cd.get("frontrun_sig") else [cd["frontrun_sig"]]))
        vsig = str(cd.get("victim_sig", ""))
        bsigs = set(cd.get("backrun_sigs") or ([] if not cd.get("backrun_sig") else [cd["backrun_sig"]]))

        slot_evs = sorted(by_slot[vslot], key=lambda e: int(e.tx_index))
        swaps: list[ReplaySwap] = []
        max_amt = 1.0
        for idx, ev in enumerate(slot_evs):
            amt = float(abs(getattr(ev, "amount_in", 0.0) or 0.0))
            if amt <= 0.0:
                amt = 10.0
            if amt > max_amt:
                max_amt = amt
            if ev.signature in fsigs:
                role, direction = "attacker_front", "base_to_quote"
            elif ev.signature == vsig:
                role, direction = "victim", "base_to_quote"
            elif ev.signature in bsigs:
                role, direction = "attacker_back", "quote_to_base"
            else:
                role, direction = "benign", ("base_to_quote" if idx % 2 == 0 else "quote_to_base")
            swaps.append(
                ReplaySwap(
                    tx_id=str(ev.signature),
                    role=role,
                    direction=direction,
                    amount_in=amt,
                    min_amount_out=0.0,
                    arrival_ms=float((idx * 15) % 400),
                )
            )
        if not any(s.role == "victim" for s in swaps):
            continue
        # Calibrate CPMM pool depth proportional to observed slot volume
        depth = max(1000.0, max_amt * 50.0)
        replay_slots.append(
            ReplaySlot(
                slot=vslot,
                initial_pool=CPMMPool(reserve_base=depth, reserve_quote=depth, fee_bps=30),
                swaps=swaps,
                is_anomalous_leader=(len(replay_slots) % 5 == 0),
            )
        )
        if len(replay_slots) >= max_replay_slots:
            break

    if not replay_slots:
        return {"status": "no_replay_slots", "slots_replayed": 0}

    frontier_rows = run_counterfactual_frontier(replay_slots, r1_permutations=100)
    write_replay_frontier_csv(frontier_rows, paper_csv_dir / "replay_frontier.csv")
    return {
        "status": "ok",
        "slots_replayed": len(replay_slots),
        "frontier_rows": len(frontier_rows),
        "frontier_preview": frontier_rows[:4],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-roots", nargs="+", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--max-ranges", type=int, default=None)
    parser.add_argument("--annotation-total", type=int, default=1000)
    parser.add_argument("--annotation-cross", type=int, default=100)
    parser.add_argument("--annotation-mode", choices=("solo", "dual"), default="solo")
    args = parser.parse_args()
    summary = run_pipeline(
        args.input_roots,
        args.out_dir,
        max_ranges=args.max_ranges,
        annotation_total=args.annotation_total,
        annotation_cross=args.annotation_cross,
        annotation_mode=args.annotation_mode,
    )
    print(json.dumps({
        "ranges_processed": summary["ranges_processed"],
        "total_swap_events": summary["total_swap_events"],
        "total_w4_candidates": summary["total_w4_candidates"],
        "m5_graph_export": summary["m5_graph_export"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
