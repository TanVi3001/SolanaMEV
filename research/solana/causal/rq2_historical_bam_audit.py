#!/usr/bin/env python3
"""Historical Per-Epoch BAM Resolution Audit (2026-12-27).

Resolves the 14.7% unknown-BAM confirmatory cases (111 / 756 cases; 16,726 turns) caused by
post-sample validator identity rotations in the point-in-time vote-account snapshot
(pipeline/bam_status_for_leaders.py), using historical per-epoch validator snapshots from the
public Trillium API (https://api.trillium.so/validator_rewards/{epoch}) for epochs 964..1084.

Reports:
1. Exact decomposition of the 16,726 unknown-BAM turns (unmatched rotated/closed identities vs.
   matched identities lacking ValidatorHistory entries).
2. Cross-validation agreement between Trillium per-epoch `is_bam` and on-chain Jito
   ValidatorHistory PDA (`leader_epoch_bam_rq2c.csv.gz`) on all overlapping (leader, epoch) pairs.
3. Recovery rate of the 16,726 unknown turns and 111 unknown cases (both via Trillium `is_bam`
   and via historical `identity -> vote_account` join into on-chain ValidatorHistory PDA).
4. Re-estimation of the pre-registered fixed-effects Poisson model (leader/vote-account FE +
   epoch FE + log-swaps offset + 4-lead pre-trend test + 999 validator-clustered bootstraps)
   as a post-extraction historical-snapshot sensitivity check (preserving the frozen primary).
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
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "causal"))
import rq2_confirm_analysis as rq2  # noqa: E402


def fetch_trillium_epoch(epoch: int, cache_dir: Path) -> tuple[int, list[dict]]:
    cf_path = cache_dir / f"trillium_epoch_{epoch}.json"
    if cf_path.exists():
        return epoch, json.loads(cf_path.read_text(encoding="utf-8"))
    url = f"https://api.trillium.so/validator_rewards/{epoch}"
    last_err = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "solmev-research-audit/1.0"})
            raw = urllib.request.urlopen(req, timeout=30).read()
            data = json.loads(raw)
            if isinstance(data, list) and data:
                # Store only lightweight needed fields to keep cache small
                slim = [
                    {
                        "identity_pubkey": d.get("identity_pubkey") or d.get("node_pubkey") or "",
                        "vote_account_pubkey": d.get("vote_account_pubkey") or "",
                        "is_bam": d.get("is_bam"),
                        "bam_node_connection": d.get("bam_node_connection"),
                        "client_type": d.get("client_type"),
                    }
                    for d in data
                ]
                cf_path.write_text(json.dumps(slim), encoding="utf-8")
                return epoch, slim
        except Exception as e:
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed epoch {epoch}: {last_err}")


def leader_bootstrap_poisson(rows, n_boot: int = 999, seed: int = 20261227):
    by_l = C.defaultdict(list)
    for r in rows:
        by_l[r[0]].append(r)
    leaders = sorted(by_l)
    rng = random.Random(seed)
    ests = []
    for _ in range(n_boot):
        draw = rng.choices(leaders, k=len(leaders))
        boot_rows = []
        for idx, l_orig in enumerate(draw):
            l_new = f"b{idx}"
            for _, e, d, s, y in by_l[l_orig]:
                boot_rows.append((l_new, e, d, s, y))
        res = rq2.primary(boot_rows)
        if res is not None:
            ests.append(res["rate_ratio_minus_1"])
    ests.sort()
    if not ests:
        return None
    return [
        round(ests[int(0.025 * len(ests))], 4),
        round(ests[int(0.975 * len(ests))], 4),
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path, required=True)
    ap.add_argument("--bam", type=Path, required=True)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--boot", type=int, default=999)
    a = ap.parse_args()

    t0 = time.time()
    a.cache.mkdir(parents=True, exist_ok=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)

    # 1. Load on-chain Jito ValidatorHistory PDA CSV (by identity_at_snapshot AND by vote_account)
    onchain_id_bam = {}
    onchain_vote_bam = {}
    onchain_id_to_vote = {}
    with gzip.open(a.bam, "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lid = r["identity_account_at_snapshot"]
            va = r["vote_account"]
            ep = int(r["epoch"])
            st = r["bam_status"]
            if st in ("connected", "not_connected"):
                val = int(st == "connected")
                onchain_id_bam[(lid, ep)] = val
                onchain_vote_bam[(va, ep)] = val
                onchain_id_to_vote[lid] = va

    # 2. Fetch Trillium per-epoch validator snapshots for epochs 940..1084 (145 epochs)
    epochs = list(range(940, 1085))
    tril_id_bam = {}       # (identity, epoch) -> 0/1
    tril_id_vote = {}      # (identity, epoch) -> vote_account
    fetched = 0
    failed_eps = []
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_trillium_epoch, ep, a.cache): ep for ep in epochs}
        for fut in cf.as_completed(futs):
            ep = futs[fut]
            try:
                _, rows = fut.result()
                fetched += 1
                for d in rows:
                    lid = d["identity_pubkey"]
                    va = d["vote_account_pubkey"]
                    ib = d["is_bam"]
                    if lid and va:
                        tril_id_vote[(lid, ep)] = va
                    if lid and ib is not None:
                        tril_id_bam[(lid, ep)] = int(bool(ib))
            except Exception as e:
                failed_eps.append((ep, str(e)))
    print(f"Fetched {fetched}/{len(epochs)} Trillium epochs in {time.time()-t0:.1f}s (failed={len(failed_eps)})", flush=True)

    # 3. Cross-validate Trillium is_bam vs On-Chain ValidatorHistory PDA on overlapping post-964 turns
    overlap = agree = disagree_tril1_pda0 = disagree_tril0_pda1 = 0
    # Also check recovery counts across panel_confirm.csv
    panel_rows = list(csv.DictReader(open(a.panel, encoding="utf-8")))

    orig_st, b0, orig_first = rq2.load_bam(a.bam)
    orig_rows, orig_drop = rq2.build([a.panel], orig_st, b0)

    # Build two resolved BAM mappings:
    # (A) Hybrid: on-chain PDA primary -> fallback to on-chain PDA via historical vote_account -> fallback to Trillium is_bam
    # (B) Pure historical vote_account -> on-chain PDA only (strictly on-chain BAM status, only identity->vote from Trillium)
    # (C) Pure Trillium is_bam for all post-964 turns
    # Also map unit ID to canonical vote_account (for continuous FE across identity rotations)
    rec_stats = C.Counter()
    rec_cases = C.Counter()

    rows_hybrid_id = []
    rows_hybrid_vote = []
    rows_onchain_histva = []
    rows_trillium_only = []
    first_hybrid_id = {}
    first_hybrid_vote = {}
    drop_hybrid = C.Counter()
    drop_onchain_histva = C.Counter()

    for r in panel_rows:
        lid = r["leader"]
        ep = int(r["epoch"])
        sw = int(r["swaps"])
        cs = int(r["cases"])
        if not lid or lid == "CONFLICT":
            drop_hybrid["no_or_conflicting_leader"] += 1
            continue
        if sw <= 0:
            drop_hybrid["no_swaps"] += 1
            continue

        # Canonical vote account for continuous validator FE
        va = tril_id_vote.get((lid, ep)) or onchain_id_to_vote.get(lid) or lid

        if ep < b0:
            d_h = 0
            d_o = 0
            d_t = 0
        else:
            pda_direct = orig_st.get((lid, ep))
            tril_val = tril_id_bam.get((lid, ep))
            va_hist = tril_id_vote.get((lid, ep))
            pda_via_va = onchain_vote_bam.get((va_hist, ep)) if va_hist else None

            if pda_direct is not None and tril_val is not None:
                overlap += 1
                if pda_direct == tril_val:
                    agree += 1
                elif tril_val == 1 and pda_direct == 0:
                    disagree_tril1_pda0 += 1
                else:
                    disagree_tril0_pda1 += 1

            # Track resolution of previously-unknown turns
            if pda_direct is None:
                if pda_via_va is not None:
                    rec_stats["recovered_via_onchain_pda_hist_va"] += 1
                    rec_cases["recovered_via_onchain_pda_hist_va"] += cs
                elif tril_val is not None:
                    rec_stats["recovered_via_trillium_is_bam_only"] += 1
                    rec_cases["recovered_via_trillium_is_bam_only"] += cs
                else:
                    rec_stats["still_unknown"] += 1
                    rec_cases["still_unknown"] += cs

            # Hybrid (on-chain direct -> on-chain via historical va -> Trillium is_bam)
            d_h = pda_direct if pda_direct is not None else (pda_via_va if pda_via_va is not None else tril_val)
            # On-chain PDA only (direct or via historical va)
            d_o = pda_direct if pda_direct is not None else pda_via_va
            # Pure Trillium
            d_t = tril_val

        if d_h is not None:
            rows_hybrid_id.append((lid, ep, d_h, sw, cs))
            rows_hybrid_vote.append((va, ep, d_h, sw, cs))
            if d_h == 1:
                if lid not in first_hybrid_id or ep < first_hybrid_id[lid]:
                    first_hybrid_id[lid] = ep
                if va not in first_hybrid_vote or ep < first_hybrid_vote[va]:
                    first_hybrid_vote[va] = ep
        else:
            drop_hybrid["still_unknown"] += 1

        if d_o is not None:
            rows_onchain_histva.append((va, ep, d_o, sw, cs))
        else:
            drop_onchain_histva["still_unknown"] += 1

        if d_t is not None:
            rows_trillium_only.append((va, ep, d_t, sw, cs))

    res_orig = rq2.primary(orig_rows)
    res_hyb_id = rq2.primary(rows_hybrid_id)
    res_hyb_vote = rq2.primary(rows_hybrid_vote)
    res_onchain_va = rq2.primary(rows_onchain_histva)
    res_tril_only = rq2.primary(rows_trillium_only)

    lead_hyb_id = rq2.lead_test(rows_hybrid_id, first_hybrid_id)
    lead_hyb_vote = rq2.lead_test(rows_hybrid_vote, first_hybrid_vote)

    print("Running 999 leader-clustered bootstraps on resolved full panel...", flush=True)
    boot_hyb_id = leader_bootstrap_poisson(rows_hybrid_id, n_boot=a.boot)
    boot_hyb_vote = leader_bootstrap_poisson(rows_hybrid_vote, n_boot=a.boot)

    out = {
        "version": "rq2-historical-bam-audit-v2.1",
        "runtime_s": round(time.time() - t0, 1),
        "trillium_epochs_fetched": fetched,
        "trillium_epochs_failed": failed_eps,
        "cross_validation_trillium_vs_onchain_pda": {
            "overlapping_post964_turns": overlap,
            "exact_agreement_turns": agree,
            "agreement_pct": round(100.0 * agree / max(1, overlap), 3),
            "tril1_pda0_turns": disagree_tril1_pda0,
            "tril0_pda1_turns": disagree_tril0_pda1,
        },
        "unknown_bam_recovery": {
            "original_unknown_turns": int(orig_drop["bam_unknown"]),
            "original_unknown_cases": 756 - int(res_orig["cases_used"]),
            "recovered_via_onchain_pda_hist_va_turns": int(rec_stats["recovered_via_onchain_pda_hist_va"]),
            "recovered_via_onchain_pda_hist_va_cases": int(rec_cases["recovered_via_onchain_pda_hist_va"]),
            "recovered_via_trillium_is_bam_only_turns": int(rec_stats["recovered_via_trillium_is_bam_only"]),
            "recovered_via_trillium_is_bam_only_cases": int(rec_cases["recovered_via_trillium_is_bam_only"]),
            "still_unknown_turns": int(rec_stats["still_unknown"]),
            "still_unknown_cases": int(rec_cases["still_unknown"]),
            "total_cases_recovered_pct": round(100.0 * (756 - int(rec_cases["still_unknown"])) / 756.0, 2),
        },
        "fe_poisson_comparisons": {
            "original_preregistered": res_orig,
            "resolved_hybrid_identity_fe": res_hyb_id | {"boot999_ci95": boot_hyb_id, "lead_test": lead_hyb_id},
            "resolved_hybrid_vote_account_fe": res_hyb_vote | {"boot999_ci95": boot_hyb_vote, "lead_test": lead_hyb_vote},
            "resolved_onchain_pda_via_hist_va_only": res_onchain_va,
            "resolved_trillium_is_bam_only": res_tril_only,
        },
    }
    a.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
