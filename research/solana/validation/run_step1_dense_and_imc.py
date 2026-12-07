#!/usr/bin/env python3
"""Complete Step 1/2 validation checks on real HPC data:
1. `e0_dense_gap`: 2% vs 10%+ dense sample comparison on epoch 1064 (60,000 decoded slots).
2. `e0_imc_repro`: Gerzon et al. (ACM IMC 2025) reconciliation across all 109 Tier-B 2025 clusters
   (epochs 741..797) enriched with live historical Jito Explorer bundle API (`bundles.jito.wtf`).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

VAL_DIR = Path(__file__).resolve().parent
SOLANA_ROOT = VAL_DIR.parent
sys.path.insert(0, str(SOLANA_ROOT / "detection"))

from m3_01_in_bundle import HEURISTIC_VERSION as M301_VER, M301Config, detect_in_bundle_sandwiches
from m3_02_cross_slot import M302Config, detect_cross_slot_and_evasive
from m3_03_imc2025_baseline import ObservedWindowRun, reconcile_against_imc2025
from swap_extractor import EXTRACTOR_VERSION, extract_swaps_from_range_dir

JITO_TX_URL = "https://bundles.jito.wtf/api/v1/bundles/transaction/{sig}"
JITO_BUNDLE_URL = "https://bundles.jito.wtf/api/v1/bundles/bundle/{bundle_id}"
EPOCHS_PER_SLOTS = 432_000
IMC_2025_EPOCHS = (741, 744, 746, 752, 775, 777, 790, 797)


def _write_json_with_sha256(path: Path, payload: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    path.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{sha}  {path.name}\n", encoding="utf-8")
    return sha


def _fetch_json_with_backoff(url: str, max_retries: int = 4, timeout: float = 8.0) -> tuple[int | None, Any]:
    delay = 0.25
    for attempt in range(max_retries):
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "SolanaMEV-M303/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return 404, None
            if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                time.sleep(delay)
                delay = min(4.0, delay * 2.0)
                continue
            return exc.code, None
        except Exception:
            if attempt + 1 < max_retries:
                time.sleep(delay)
                delay = min(4.0, delay * 2.0)
                continue
            return None, None
    return None, None


def run_dense_gap_validation(
    dense_epoch1064_dir: Path,
    nb2_summary_path: Path | None,
    out_dir: Path,
    *,
    lemma1_margin: int = 8,
    n_draws: int = 200,
    seed: int = 20261127,
) -> dict[str, Any]:
    t0 = time.time()
    range_dirs = sorted(
        p for p in dense_epoch1064_dir.glob("range=*")
        if p.is_dir() and (p / "transactions.parquet").is_file()
    )
    if not range_dirs:
        raise FileNotFoundError(f"No dense range directories found under {dense_epoch1064_dir}")

    cluster_stats: list[dict[str, Any]] = []
    chunk_summaries: list[dict[str, Any]] = []
    total_interior_slots = 0
    total_interior_swaps = 0
    total_w4 = 0
    total_w8 = 0
    total_m301 = 0

    for rdir in range_dirs:
        events, ext_stats = extract_swaps_from_range_dir(rdir)
        if not events:
            continue
        min_sl = min(int(e.slot) for e in events)
        max_sl = max(int(e.slot) for e in events)
        ilo, ihi = min_sl + lemma1_margin, max_sl - lemma1_margin

        m301_cases, _ = detect_in_bundle_sandwiches(events, M301Config())
        m302_by_w, _ = detect_cross_slot_and_evasive(events, M302Config(windows=(4, 8)))

        # Group interior events and victims into non-overlapping 64-slot virtual clusters
        ev_by_bin: dict[int, int] = defaultdict(int)
        slots_by_bin: dict[int, set[int]] = defaultdict(set)
        w4_by_bin: dict[int, int] = defaultdict(int)
        w8_by_bin: dict[int, int] = defaultdict(int)
        m301_by_bin: dict[int, int] = defaultdict(int)

        for ev in events:
            sl = int(ev.slot)
            if ilo <= sl <= ihi:
                b = (sl - ilo) // 64
                ev_by_bin[b] += 1
                slots_by_bin[b].add(sl)

        for c in m301_cases:
            sl = int(c.slot)
            if ilo <= sl <= ihi:
                m301_by_bin[(sl - ilo) // 64] += 1
        for c in m302_by_w[4]:
            sl = int(c.victim_slot)
            if ilo <= sl <= ihi:
                w4_by_bin[(sl - ilo) // 64] += 1
        for c in m302_by_w[8]:
            sl = int(c.victim_slot)
            if ilo <= sl <= ihi:
                w8_by_bin[(sl - ilo) // 64] += 1

        c_swaps = sum(ev_by_bin.values())
        c_w4 = sum(w4_by_bin.values())
        c_w8 = sum(w8_by_bin.values())
        c_m301 = sum(m301_by_bin.values())
        c_slots = max(0, ihi - ilo + 1)

        total_interior_slots += c_slots
        total_interior_swaps += c_swaps
        total_w4 += c_w4
        total_w8 += c_w8
        total_m301 += c_m301

        chunk_summaries.append({
            "range": rdir.name,
            "slot_start_interior": ilo,
            "slot_end_interior": ihi,
            "interior_slots": c_slots,
            "interior_swaps": c_swaps,
            "w4_cases": c_w4,
            "w8_cases": c_w8,
            "m301_cases": c_m301,
            "w4_rate_per_10k": round(c_w4 / c_swaps * 10_000.0, 4) if c_swaps else 0.0,
        })

        for b in sorted(ev_by_bin):
            cluster_stats.append({
                "range": rdir.name,
                "bin": b,
                "swaps": ev_by_bin[b],
                "active_slots": len(slots_by_bin[b]),
                "w4": w4_by_bin[b],
                "w8": w8_by_bin[b],
                "m301": m301_by_bin[b],
            })
        print(f"[DenseGap] {rdir.name}: slots={c_slots}, swaps={c_swaps}, w4={c_w4} ({c_w4/max(1,c_swaps)*1e4:.2f}/10k)", flush=True)

    # Exact 10% dense sample = 43,200 slots = 675 clusters of 64 slots
    n_10pct_clusters = min(len(cluster_stats), 675)
    dense10 = cluster_stats[:n_10pct_clusters]
    d10_swaps = sum(x["swaps"] for x in dense10)
    d10_w4 = sum(x["w4"] for x in dense10)
    d10_w8 = sum(x["w8"] for x in dense10)
    rate_10_w4 = d10_w4 / d10_swaps * 10_000.0 if d10_swaps else 0.0
    rate_10_w8 = d10_w8 / d10_swaps * 10_000.0 if d10_swaps else 0.0
    rate_all_w4 = total_w4 / total_interior_swaps * 10_000.0 if total_interior_swaps else 0.0
    rate_all_w8 = total_w8 / total_interior_swaps * 10_000.0 if total_interior_swaps else 0.0

    # Paired 2% sub-samples (135 clusters = 8,640 slots) drawn inside dense10
    rng = random.Random(seed)
    n_2pct_clusters = min(len(dense10), 135)
    draw_rates_w4: list[float] = []
    draw_rates_w8: list[float] = []
    rel_gaps_w4: list[float] = []
    rel_gaps_w8: list[float] = []

    for _ in range(n_draws):
        sub = rng.sample(dense10, n_2pct_clusters)
        s_swaps = sum(x["swaps"] for x in sub)
        if s_swaps <= 0:
            continue
        r4 = sum(x["w4"] for x in sub) / s_swaps * 10_000.0
        r8 = sum(x["w8"] for x in sub) / s_swaps * 10_000.0
        draw_rates_w4.append(r4)
        draw_rates_w8.append(r8)
        if rate_10_w4 > 0:
            rel_gaps_w4.append(abs(r4 - rate_10_w4) / rate_10_w4 * 100.0)
        if rate_10_w8 > 0:
            rel_gaps_w8.append(abs(r8 - rate_10_w8) / rate_10_w8 * 100.0)

    # Also compare directly against nb2_v6 sparse epoch=1064 Tier-A sample if provided
    nb2_1064_cmp: dict[str, Any] | None = None
    if nb2_summary_path and nb2_summary_path.is_file():
        nb2 = json.loads(nb2_summary_path.read_text(encoding="utf-8"))
        e1064_rows = [r for r in nb2.get("per_range", []) if "epoch=1064/" in r.get("range_dir", "")]
        if e1064_rows:
            s_swaps = sum(
                r["extractor_stats"]["swaps_from_decoded"] + r["extractor_stats"]["swaps_from_token_delta"]
                for r in e1064_rows
            )
            s_slots = sum(r["m3_01"]["slots_scanned"] for r in e1064_rows)
            s_w4 = sum(r["m3_02"]["W=4"]["total"] for r in e1064_rows)
            s_rate_w4 = s_w4 / s_swaps * 10_000.0 if s_swaps else 0.0
            nb2_1064_cmp = {
                "clusters": len(e1064_rows),
                "slots_scanned": s_slots,
                "epoch_fraction_pct": round(s_slots / EPOCHS_PER_SLOTS * 100.0, 2),
                "swaps": s_swaps,
                "w4_cases": s_w4,
                "w4_rate_per_10k": round(s_rate_w4, 4),
                "abs_rel_diff_vs_dense10_pct": round(abs(s_rate_w4 - rate_10_w4) / rate_10_w4 * 100.0, 2) if rate_10_w4 else None,
            }

    rel_gaps_sorted = sorted(rel_gaps_w4)
    summary = {
        "schema_version": "solanamev.step1.dense_gap.v1",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "elapsed_seconds": round(time.time() - t0, 2),
        "epoch": 1064,
        "scope_note": (
            "Measured directly on 6 contiguous 10,000-slot decoded chunks of Tier-A epoch 1064 "
            "(slots 459,848,000..459,907,999; 13.89% of epoch) using identical Lemma-1 interior filtering "
            "and M3-02 (W=4, W=8) detectors."
        ),
        "full_dense_window": {
            "chunks_processed": len(chunk_summaries),
            "virtual_64slot_clusters": len(cluster_stats),
            "interior_slots": total_interior_slots,
            "epoch_fraction_pct": round(total_interior_slots / EPOCHS_PER_SLOTS * 100.0, 2),
            "interior_swaps": total_interior_swaps,
            "w4_cases": total_w4,
            "w8_cases": total_w8,
            "m301_cases": total_m301,
            "w4_rate_per_10k": round(rate_all_w4, 4),
            "w8_rate_per_10k": round(rate_all_w8, 4),
        },
        "dense_10pct_reference": {
            "clusters_64slot": n_10pct_clusters,
            "slots_target": n_10pct_clusters * 64,
            "epoch_fraction_pct": round((n_10pct_clusters * 64) / EPOCHS_PER_SLOTS * 100.0, 2),
            "swaps": d10_swaps,
            "w4_cases": d10_w4,
            "w8_cases": d10_w8,
            "w4_rate_per_10k": round(rate_10_w4, 4),
            "w8_rate_per_10k": round(rate_10_w8, 4),
        },
        "paired_2pct_subsampling_inside_10pct": {
            "n_draws": len(draw_rates_w4),
            "clusters_per_draw": n_2pct_clusters,
            "slots_per_draw": n_2pct_clusters * 64,
            "mean_2pct_w4_rate_per_10k": round(statistics.mean(draw_rates_w4), 4) if draw_rates_w4 else None,
            "std_2pct_w4_rate_per_10k": round(statistics.stdev(draw_rates_w4), 4) if len(draw_rates_w4) > 1 else None,
            "e0_dense_gap_mean_abs_rel_pct_w4": round(statistics.mean(rel_gaps_w4), 2) if rel_gaps_w4 else None,
            "e0_dense_gap_p95_abs_rel_pct_w4": round(rel_gaps_sorted[int(0.95 * len(rel_gaps_sorted))], 2) if rel_gaps_sorted else None,
            "e0_dense_gap_mean_abs_rel_pct_w8": round(statistics.mean(rel_gaps_w8), 2) if rel_gaps_w8 else None,
        },
        "nb2_v6_sparse_e1064_comparison": nb2_1064_cmp,
        "chunk_summaries": chunk_summaries,
    }
    _write_json_with_sha256(out_dir / "dense_gap_epoch1064.json", summary)
    return summary


def run_imc2025_jito_reconciliation(
    tierb_root: Path,
    out_dir: Path,
    *,
    workers: int = 4,
    cache_path: Path | None = None,
) -> dict[str, Any]:
    t0 = time.time()
    range_dirs: list[Path] = []
    for ep in IMC_2025_EPOCHS:
        range_dirs.extend(sorted(
            p.parent for p in tierb_root.rglob(f"epoch={ep}/range=*/transactions.parquet")
        ))
    range_dirs = sorted(set(range_dirs))
    if not range_dirs:
        raise FileNotFoundError(f"No Tier-B 2025 ranges found under {tierb_root}")

    # Pass 1: Extract swaps & identify candidate same-slot signatures to enrich with Jito bundle API
    per_range_events: dict[Path, list[Any]] = {}
    sigs_to_query: set[str] = set()
    slots_scanned_total = 0
    swaps_total = 0
    epochs_seen: set[int] = set()

    for rd in range_dirs:
        m = re.search(r"epoch=(\d+)", str(rd))
        if m:
            epochs_seen.add(int(m.group(1)))
        events, _ = extract_swaps_from_range_dir(rd)
        per_range_events[rd] = events
        swaps_total += len(events)
        slots_scanned_total += len({int(e.slot) for e in events})

        # Same-slot M3-02 W=1 victims + tight gap=1 same-slot triplet victims (bundle lookup on victim returns whole bundle)
        by_w, _ = detect_cross_slot_and_evasive(events, M302Config(windows=(1,)))
        for c in by_w[1]:
            if c.frontrun_slot == c.victim_slot == c.backrun_slot:
                sigs_to_query.add(c.victim_sig)

        by_slot: dict[int, list[Any]] = defaultdict(list)
        for ev in events:
            by_slot[int(ev.slot)].append(ev)
        for slot_evs in by_slot.values():
            slot_evs.sort(key=lambda e: int(e.tx_index))
            for i in range(len(slot_evs)):
                a = slot_evs[i]
                for j in range(i + 1, len(slot_evs)):
                    v = slot_evs[j]
                    if v.tx_index - a.tx_index > 1:
                        break
                    if v.token_in != a.token_in or v.token_out != a.token_out:
                        continue
                    for k in range(j + 1, len(slot_evs)):
                        b = slot_evs[k]
                        if b.tx_index - v.tx_index > 1:
                            break
                        if b.token_in == a.token_out and b.token_out == a.token_in:
                            sigs_to_query.add(v.signature)

    print(
        f"[IMC-2025] Ranges={len(range_dirs)}, slots={slots_scanned_total}, swaps={swaps_total}, "
        f"unique_candidate_sigs_to_query={len(sigs_to_query)}",
        flush=True,
    )

    cpath = cache_path or (out_dir / "jito_bundle_cache.json")
    cache: dict[str, Any] = {"tx_to_bundle": {}, "bundles": {}}
    if cpath.is_file():
        try:
            cache = json.loads(cpath.read_text(encoding="utf-8"))
            cache.setdefault("tx_to_bundle", {})
            cache.setdefault("bundles", {})
        except Exception:
            cache = {"tx_to_bundle": {}, "bundles": {}}

    lock = threading.Lock()
    todo_sigs = [s for s in sorted(sigs_to_query) if s not in cache["tx_to_bundle"]]
    print(f"[IMC-2025] Cached sigs={len(cache['tx_to_bundle'])}, fetching={len(todo_sigs)} via bundles.jito.wtf", flush=True)

    def _lookup_sig(sig: str) -> tuple[str, str | None, int | None]:
        status, payload = _fetch_json_with_backoff(JITO_TX_URL.format(sig=sig))
        bid = None
        if status == 200 and isinstance(payload, list) and payload:
            bid = payload[0].get("bundle_id") or payload[0].get("bundleId")
        return sig, bid, status

    # Write atomic cache every 100 lookups so resume is lossless
    def _save_cache() -> None:
        tmp = cpath.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache), encoding="utf-8")
        tmp.replace(cpath)

    if todo_sigs:
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_lookup_sig, s) for s in todo_sigs]
            for fut in as_completed(futs):
                sig, bid, st = fut.result()
                with lock:
                    if st is not None:
                        cache["tx_to_bundle"][sig] = bid  # None if 404 (not in a Jito bundle)
                    done += 1
                    if done % 100 == 0 or done == len(todo_sigs):
                        _save_cache()
                        print(f"[IMC-2025] Jito tx lookups {done}/{len(todo_sigs)}", flush=True)

    todo_bundles = sorted({
        bid for sig, bid in cache["tx_to_bundle"].items()
        if bid and bid not in cache["bundles"]
    })
    print(f"[IMC-2025] Fetching {len(todo_bundles)} unique bundle details", flush=True)

    def _lookup_bundle(bid: str) -> tuple[str, dict[str, Any] | None]:
        status, payload = _fetch_json_with_backoff(JITO_BUNDLE_URL.format(bundle_id=bid))
        if status == 200 and isinstance(payload, list) and payload:
            return bid, payload[0]
        return bid, None

    if todo_bundles:
        done_b = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_lookup_bundle, b) for b in todo_bundles]
            for fut in as_completed(futs):
                bid, rec = fut.result()
                with lock:
                    if rec is not None:
                        cache["bundles"][bid] = rec
                    done_b += 1
                    if done_b % 100 == 0 or done_b == len(todo_bundles):
                        _save_cache()
                        print(f"[IMC-2025] Jito bundle details {done_b}/{len(todo_bundles)}", flush=True)

    # Build canonical bundle_map: sig -> (bundle_id, bundle_index, bundle_len)
    bundle_map: dict[str, tuple[str, int, int]] = {}
    len3_bundles = 0
    for bid, rec in cache["bundles"].items():
        tx_sigs = rec.get("txSignatures") or []
        blen = len(tx_sigs)
        if blen == 3:
            len3_bundles += 1
        for idx, s in enumerate(tx_sigs):
            bundle_map[s] = (bid, idx, blen)

    # Pass 2: Evaluate M3-01 strict Jito bundle vs ledger proxy across all 109 ranges
    m301_strict_cands = 0
    m301_strict_ambig = 0
    m301_confirmed_len3 = 0
    m301_unrestricted_cases = 0
    m302_same_slot_in_bundle = 0
    jito_len3_avb_sandwiches: set[str] = set()
    detected_len3_bundles: set[str] = set()
    w1_detected_len3_bundles: set[str] = set()

    for rd in range_dirs:
        events, _ = extract_swaps_from_range_dir(rd, bundle_map=bundle_map)
        strict_cases, s_strict = detect_in_bundle_sandwiches(events, M301Config(require_bundle_metadata=True))
        m301_strict_cands += s_strict["candidate_count"]
        m301_strict_ambig += s_strict["ambiguous_count"]
        m301_confirmed_len3 += s_strict["confirmed_bundle_cases"]
        for c in strict_cases:
            bid = bundle_map.get(c.victim_sig, (None,))[0]
            if bid:
                detected_len3_bundles.add(bid)

        unres_cases, _ = detect_in_bundle_sandwiches(events, M301Config(require_bundle_metadata=False))
        m301_unrestricted_cases += len(unres_cases)

        by_w, _ = detect_cross_slot_and_evasive(events, M302Config(windows=(1,)))
        for c in by_w[1]:
            if c.frontrun_slot == c.victim_slot == c.backrun_slot:
                b_v = bundle_map.get(c.victim_sig)
                if b_v and b_v[2] == 3:
                    m302_same_slot_in_bundle += 1
                    w1_detected_len3_bundles.add(b_v[0])

        # Identify ALL confirmed length-3 Jito bundles in sampled slots whose txs form A-V-B swap cycle
        by_bid: dict[str, list[Any]] = defaultdict(list)
        for ev in events:
            if ev.bundle_id and ev.bundle_len == 3:
                by_bid[ev.bundle_id].append(ev)
        for bid, bevs in by_bid.items():
            ordered = sorted(bevs, key=lambda e: int(e.bundle_index if e.bundle_index is not None else e.tx_index))
            for i in range(len(ordered)):
                ei = ordered[i]
                ent_i = {ei.trader, ei.fee_payer} - {""}
                for j in range(i + 1, len(ordered)):
                    ej = ordered[j]
                    if ej.signature == ei.signature:
                        continue
                    if ej.token_in != ei.token_in or ej.token_out != ei.token_out:
                        continue
                    ent_j = {ej.trader, ej.fee_payer} - {""}
                    if ent_i & ent_j:
                        continue
                    for k in range(j + 1, len(ordered)):
                        ek = ordered[k]
                        if ek.signature in (ei.signature, ej.signature):
                            continue
                        ent_k = {ek.trader, ek.fee_payer} - {""}
                        if ent_j & ent_k:
                            continue
                        if ek.token_in == ei.token_out and ek.token_out == ei.token_in:
                            jito_len3_avb_sandwiches.add(bid)

    reconcile = reconcile_against_imc2025(
        ObservedWindowRun(
            run_label="tierb_109_clusters_feb_jun_2025_with_jito_api",
            slots_observed=slots_scanned_total,
            epochs_covered=sorted(epochs_seen),
            has_jito_bundle_api_metadata=len(bundle_map) > 0,
            m3_01_in_bundle_candidates=m301_confirmed_len3,
            m3_01_ledger_proxy_ambiguous=m301_unrestricted_cases,
            m3_02_w4_candidates=0,
        )
    )

    n_jito_avb = len(jito_len3_avb_sandwiches)
    union_recovered = detected_len3_bundles | w1_detected_len3_bundles
    jito_hits_tx = sum(1 for v in cache["tx_to_bundle"].values() if v is not None)
    summary = {
        "schema_version": "solanamev.step1.imc2025_repro.v1",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "elapsed_seconds": round(time.time() - t0, 2),
        "extractor_version": EXTRACTOR_VERSION,
        "m3_01_version": M301_VER,
        "tierb_2025_scope": {
            "clusters": len(range_dirs),
            "epochs": sorted(epochs_seen),
            "slots_scanned": slots_scanned_total,
            "swaps_extracted": swaps_total,
        },
        "jito_explorer_api_coverage": {
            "candidate_sigs_queried": len(sigs_to_query),
            "sigs_resolved_by_api": sum(1 for s in sigs_to_query if s in cache["tx_to_bundle"]),
            "sigs_in_jito_bundle": jito_hits_tx,
            "unique_jito_bundles_fetched": len(cache["bundles"]),
            "jito_length3_bundles_fetched": len3_bundles,
        },
        "imc2025_reproduction_metrics": {
            "confirmed_jito_len3_avb_bundles": n_jito_avb,
            "m301_strict_confirmed_bundles": len(detected_len3_bundles),
            "m302_w1_sameslot_in_len3_bundles": len(w1_detected_len3_bundles),
            "detector_union_recovered_len3_bundles": len(union_recovered),
            "e0_imc_repro_m301_pct": round(len(detected_len3_bundles) / n_jito_avb * 100.0, 2) if n_jito_avb else None,
            "e0_imc_repro_union_pct": round(len(union_recovered) / n_jito_avb * 100.0, 2) if n_jito_avb else None,
            "m301_strict_candidate_rows": m301_strict_cands,
            "m301_strict_ambiguous_rows": m301_strict_ambig,
            "m301_unrestricted_rows": m301_unrestricted_cases,
            "m302_same_slot_in_bundle_rows": m302_same_slot_in_bundle,
        },
        "reconcile_against_imc2025": reconcile,
    }
    _write_json_with_sha256(out_dir / "imc2025_tierb_jito_reconciliation.json", summary)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--dense-epoch1064-dir",
        type=Path,
        default=Path("/datastore/dungtrt/solanamev-data/derived/j1_ranges/plan=8b502f0f5a4091237e53bfc103405ce348ca5e6d4a9e4779be8706a082d9acb7/stratum=tier-a-alpenglow-post/epoch=1064"),
    )
    ap.add_argument("--tierb-root", type=Path, default=Path("/home/dungtrt/solanamev/data/derived/j1_ranges"))
    ap.add_argument("--nb2-summary", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", choices=("all", "dense", "imc"), default="all")
    args = ap.parse_args()

    out: dict[str, Any] = {}
    if args.only in ("all", "dense") and args.dense_epoch1064_dir.is_dir():
        out["dense_gap"] = run_dense_gap_validation(args.dense_epoch1064_dir, args.nb2_summary, args.out_dir)
    if args.only in ("all", "imc") and args.tierb_root.is_dir():
        out["imc2025"] = run_imc2025_jito_reconciliation(args.tierb_root, args.out_dir, workers=args.workers)

    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
