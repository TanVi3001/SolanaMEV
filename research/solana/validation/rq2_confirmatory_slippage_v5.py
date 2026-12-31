#!/usr/bin/env python3
"""RQ2 v5 Confirmatory 756-Case External Slippage-Limit Audit (Flaw 1 Closure):
Queries Solana RPC for victim swaps and same-slot/same-pool non-victim control swaps across
all 756 confirmatory strict-rule cases (epochs 940--1084), decodes on-chain slippage limits
using the exact frozen decoder (`replay/real_limits_decode.py`), and computes:
  - Overall confirmatory victim slippage-proximity shares (<= 0.1%, <= 0.5%) with
    2,000-draw attacker-clustered bootstrap 95% CIs vs. same-slot non-victim controls
  - Stratification by transaction span (`tx_span == 2` tight vs. `tx_span >= 3` wide)
    with Fisher's exact test
  - Stratification by confirmatory epoch band (940-963, 964-999, 1000-1039, 1040-1084)
  - Mixture-implied True-Positive share rho_slip calibrated against the early passing
    benchmark (90.4% victims vs. 11.0% same-slot non-victims).
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import json
import os
import random
import sys
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import requests
from scipy.stats import fisher_exact

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "replay"))
sys.path.insert(0, str(ROOT / "detection"))
import real_limits_decode as rld  # noqa: E402
import m3_09_strict_round_trip as rt  # noqa: E402

EPOCH_BANDS = [
    ("940-963", 940, 963),
    ("964-999", 964, 999),
    ("1000-1039", 1000, 1039),
    ("1040-1084", 1040, 1084),
]


def load_strict_main_cases(strict_dir: Path) -> list[dict]:
    out = []
    for split in ("dev", "holdout"):
        p = strict_dir / split / "cases.jsonl"
        with p.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                c = json.loads(line)
                if c.get("tier") == "same_slot_adjacent":
                    c["split"] = split
                    out.append(c)
    return out


def extract_case_and_control_swaps(cases: list[dict], events_dir: Path, max_ctrl_per_case: int = 2) -> tuple[list[dict], list[dict]]:
    """Attach exact (tx_span, victim din/dout) and same-slot/same-pool same-direction non-victim controls."""
    by_range: dict[str, list[dict]] = C.defaultdict(list)
    for idx, c in enumerate(cases):
        c["_cid"] = idx
        by_range[(c["split"], c["range"])].append(c)

    # Map range -> parquet path
    man = json.loads((events_dir / "manifest.json").read_text(encoding="utf-8"))
    r2file = {(r["split"], r["range"]): events_dir / r["file"] for r in man["ranges"]}

    rng = random.Random(20261231)
    enriched_cases: list[dict] = []
    ctrl_swaps: list[dict] = []

    for (split, rng_name), clist in by_range.items():
        pq_path = r2file.get((split, rng_name))
        if pq_path is None or not pq_path.exists():
            raise FileNotFoundError(f"Missing cluster parquet for {split}/{rng_name}: {pq_path}")
        tbl = pq.read_table(
            pq_path,
            columns=["slot", "tx_index", "signature", "trader", "pool", "token_in", "amount_in", "token_out", "amount_out"],
        )
        rows = tbl.to_pylist()
        by_ps: dict[tuple[str, int], list[dict]] = C.defaultdict(list)
        by_sig: dict[str, dict] = {}
        for r in rows:
            by_ps[(r["pool"], int(r["slot"]))].append(r)
            by_sig[r["signature"]] = r

        for c in clist:
            pool = c["pool"]
            slot = int(c["slot"])
            e_sigs = c["entry_sigs"]
            x_sigs = c["exit_sigs"]
            v_sigs = c["victim_sigs"]
            legs = set(e_sigs) | set(x_sigs)
            vset = set(v_sigs)

            e0 = by_sig.get(e_sigs[0])
            ex = by_sig.get(x_sigs[-1])
            tx_span = int(ex["tx_index"]) - int(e0["tx_index"]) if (e0 and ex) else None
            entry_tin = e0["token_in"] if e0 else c.get("asset", "")

            victims_meta = []
            for vs in v_sigs:
                vr = by_sig.get(vs)
                if vr:
                    victims_meta.append({
                        "sig": vs,
                        "din": int(vr["amount_in"]),
                        "dout": int(vr["amount_out"]),
                    })

            enriched_cases.append({
                "cid": c["_cid"],
                "epoch": int(c["epoch"]),
                "slot": slot,
                "range": rng_name,
                "pool": pool,
                "attacker": c["attacker"],
                "venue": c.get("venue", "unknown"),
                "tx_span": tx_span,
                "victims": victims_meta,
            })

            # Same-slot, same-pool, same-direction non-victim swaps (excluding attacker legs & reverse round-trips)
            ps_rows = by_ps.get((pool, slot), [])
            cands = []
            for r in ps_rows:
                sg = r["signature"]
                if sg in legs or sg in vset:
                    continue
                if r["token_in"] != entry_tin:
                    continue
                # Exclude other wallets' round-trips in same slot/pool (matching victim_slack_check.py)
                din = int(r["amount_in"])
                dout = int(r["amount_out"])
                if din <= 0 or dout <= 0:
                    continue
                has_back = any(
                    t["signature"] != sg
                    and t["trader"] == r["trader"]
                    and t["token_in"] != r["token_in"]
                    and (
                        abs(int(t["amount_in"]) / dout - 1.0) < 0.05
                        or abs(int(t["amount_out"]) / din - 1.0) < 0.05
                    )
                    for t in ps_rows
                )
                if has_back:
                    continue
                cands.append({
                    "cid": c["_cid"],
                    "epoch": int(c["epoch"]),
                    "pool": pool,
                    "sig": sg,
                    "din": din,
                    "dout": dout,
                    "case_tx_span": tx_span,
                })
            if cands:
                if len(cands) > max_ctrl_per_case:
                    cands = rng.sample(cands, max_ctrl_per_case)
                ctrl_swaps.extend(cands)

    return enriched_cases, ctrl_swaps


def fetch_rpcs(sigs: list[str], cache_jsonl: Path, rpc_urls: list[str], workers: int = 1, delay_s: float = 1.5, batch_size: int = 5) -> dict[str, dict | None]:
    cache_jsonl.parent.mkdir(parents=True, exist_ok=True)
    cached: dict[str, dict | None] = {}
    if cache_jsonl.exists():
        with cache_jsonl.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    cached[obj["sig"]] = obj["tx"]
                except Exception:
                    continue

    todo = [s for s in dict.fromkeys(sigs) if s not in cached]
    print(f"[RPC] Total unique sigs={len(dict.fromkeys(sigs))}, cached={len(cached)}, to_fetch={len(todo)} (batch_size={batch_size})", flush=True)
    if not todo:
        return cached

    t0 = time.time()
    done_cnt = 0
    ok_cnt = 0
    url = rpc_urls[0]
    sess = requests.Session()
    sess.headers.update({"Content-Type": "application/json", "User-Agent": "SolMEV-TDSC-Audit/1.0"})

    with cache_jsonl.open("a", encoding="utf-8") as out_fh:
        for b0 in range(0, len(todo), batch_size):
            chunk = todo[b0 : b0 + batch_size]
            if batch_size == 1:
                batch_obj = {
                    "jsonrpc": "2.0",
                    "id": 0,
                    "method": "getTransaction",
                    "params": [chunk[0], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}],
                }
            else:
                batch_obj = [
                    {
                        "jsonrpc": "2.0",
                        "id": i,
                        "method": "getTransaction",
                        "params": [sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}],
                    }
                    for i, sig in enumerate(chunk)
                ]

            fetched_map: dict[str, dict | None] = {}
            for attempt in range(8):
                try:
                    resp = sess.post(url, json=batch_obj, timeout=25)
                    if resp.status_code == 429:
                        ra = float(resp.headers.get("Retry-After", 0) or 0)
                        time.sleep(max(ra, min(15.0, 2.0 * (attempt + 1))))
                        continue
                    resp.raise_for_status()
                    body = resp.json()
                    if batch_size == 1 and isinstance(body, dict):
                        if "error" not in body:
                            fetched_map[chunk[0]] = body.get("result")
                            break
                    elif isinstance(body, list):
                        all_ok = True
                        for item in body:
                            idx_i = item.get("id")
                            if "error" in item or idx_i is None or not (0 <= idx_i < len(chunk)):
                                all_ok = False
                                continue
                            fetched_map[chunk[idx_i]] = item.get("result")
                        if all_ok and len(fetched_map) == len(chunk):
                            break
                        if fetched_map:
                            chunk = [s for s in chunk if s not in fetched_map]
                            batch_obj = [
                                {
                                    "jsonrpc": "2.0",
                                    "id": i,
                                    "method": "getTransaction",
                                    "params": [sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}],
                                }
                                for i, sig in enumerate(chunk)
                            ]
                    time.sleep(min(15.0, 1.5 * (attempt + 1)))
                except Exception:
                    time.sleep(min(12.0, 1.5 * (attempt + 1)))

            for sig, tx_res in fetched_map.items():
                out_fh.write(json.dumps({"sig": sig, "tx": tx_res}) + "\n")
                cached[sig] = tx_res
                if tx_res is not None:
                    ok_cnt += 1
            out_fh.flush()
            done_cnt += len(todo[b0 : b0 + batch_size])
            if done_cnt % 25 < batch_size or done_cnt >= len(todo):
                dt = time.time() - t0
                print(
                    f"  [RPC] {done_cnt}/{len(todo)} processed (saved={ok_cnt}) in {dt:.1f}s ({ok_cnt/max(dt,0.1):.2f} tx/s)",
                    flush=True,
                )
            time.sleep(delay_s)

    return cached


def boot_case_share(records: list[dict], thr: float, n_boot: int = 2000) -> dict:
    if not records:
        return {"n": 0, "share": None, "ci95": [None, None]}
    share = sum(r["min_slack"] <= thr for r in records) / len(records)
    by_att: dict[str, list[dict]] = C.defaultdict(list)
    for r in records:
        by_att[r["attacker"]].append(r)
    atts = sorted(by_att.keys())
    rng = random.Random(20261231)
    boots = []
    for _ in range(n_boot):
        samp = [r for a in rng.choices(atts, k=len(atts)) for r in by_att[a]]
        boots.append(sum(r["min_slack"] <= thr for r in samp) / len(samp))
    boots.sort()
    return {
        "n": len(records),
        "hits": sum(r["min_slack"] <= thr for r in records),
        "share": round(share, 4),
        "pct": round(share * 100.0, 2),
        "ci95_pct": [round(boots[int(0.025 * n_boot)] * 100.0, 2), round(boots[int(0.975 * n_boot)] * 100.0, 2)],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict-dir", type=Path, required=True)
    ap.add_argument("--events-dir", type=Path, required=True)
    ap.add_argument("--cache-jsonl", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--delay", type=float, default=2.2)
    ap.add_argument("--batch-size", type=int, default=1)
    ap.add_argument("--primary-victim-only", action="store_true", help="Fetch immediate post-entry victim[0] per case (avoids multi-victim min-slack inflation across 1..37 intervening swaps)")
    ap.add_argument("--cache-only", action="store_true", help="Decode strictly from already-fetched RPC cache JSONL without issuing network requests")
    ap.add_argument("--sample-span3p", type=int, default=0, help="If >0, keep 100% of tx_span==2 cases and take a fixed-seed (20261231) random sample of N tx_span>=3 cases")
    ap.add_argument("--max-ctrls", type=int, default=150)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    raw_cases = load_strict_main_cases(a.strict_dir)
    print(f"[RQ2-Slippage] Loaded {len(raw_cases)} confirmatory same_slot_adjacent cases", flush=True)

    cases, ctrls = extract_case_and_control_swaps(raw_cases, a.events_dir, max_ctrl_per_case=1)
    if a.sample_span3p > 0:
        span2 = [c for c in cases if c["tx_span"] == 2]
        span3p = [c for c in cases if c["tx_span"] is None or c["tx_span"] >= 3]
        rng_s = random.Random(20261231)
        if len(span3p) > a.sample_span3p:
            span3p = rng_s.sample(span3p, a.sample_span3p)
        cases = span2 + span3p
        keep_cids = {c["cid"] for c in cases}
        ctrls = [x for x in ctrls if x["cid"] in keep_cids]
        print(f"[RQ2-Slippage] Stratified design: all {len(span2)} tx_span==2 + {len(span3p)} random tx_span>=3 = {len(cases)} cases", flush=True)

    if a.primary_victim_only:
        victim_sigs = [c["victims"][0]["sig"] for c in cases if c["victims"]]
    else:
        victim_sigs = [v["sig"] for c in cases for v in c["victims"]]
    # Stratified sample of same-slot non-victim controls
    rng_c = random.Random(20261231)
    if len(ctrls) > a.max_ctrls:
        ctrls = rng_c.sample(ctrls, a.max_ctrls)
    ctrl_sigs = [x["sig"] for x in ctrls]
    print(
        f"[RQ2-Slippage] mode={'primary_victim_v0' if a.primary_victim_only else 'all_victims'}, "
        f"victim_sigs={len(set(victim_sigs))}, same-slot non-victim ctrl_sigs={len(set(ctrl_sigs))}",
        flush=True,
    )

    env_url = os.environ.get("SOLANA_RPC_URL")
    rpc_urls = [env_url] if env_url else ["https://api.mainnet-beta.solana.com"]
    if a.cache_only:
        tx_map = {}
        with a.cache_jsonl.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    obj = json.loads(line)
                    tx_map[obj["sig"]] = obj["tx"]
        print(f"[RPC] Cache-only mode: loaded {len(tx_map)} cached transactions", flush=True)
    else:
        tx_map = fetch_rpcs(victim_sigs + ctrl_sigs, a.cache_jsonl, rpc_urls, workers=a.workers, delay_s=a.delay, batch_size=a.batch_size)

    # Decode victim limits per case (primary post-entry victim v0 when --primary-victim-only)
    case_records = []
    vic_src_cnt = C.Counter()
    vic_decoded_slacks = []
    tx_found_cases = 0
    for c in cases:
        slacks = []
        any_tx = False
        v_iter = c["victims"][:1] if a.primary_victim_only else c["victims"]
        for v in v_iter:
            tx = tx_map.get(v["sig"])
            if tx is not None:
                any_tx = True
            o = rld.one({"sig": v["sig"], "din": v["din"], "dout": v["dout"]}, c["pool"], tx)
            vic_src_cnt[o["src"]] += 1
            if "rho" in o:
                sl = max(0.0, 1.0 - float(o["rho"]))
                slacks.append(sl)
                vic_decoded_slacks.append(sl)
        if any_tx:
            tx_found_cases += 1
        if slacks:
            case_records.append({
                "cid": c["cid"],
                "epoch": c["epoch"],
                "attacker": c["attacker"],
                "venue": c["venue"],
                "tx_span": c["tx_span"],
                "n_victims": len(c["victims"]),
                "min_slack": min(slacks),
            })

    # Decode same-slot non-victim controls
    ctrl_src_cnt = C.Counter()
    ctrl_slacks = []
    ctrl_tx_found = 0
    for x in ctrls:
        tx = tx_map.get(x["sig"])
        if tx is not None:
            ctrl_tx_found += 1
        o = rld.one({"sig": x["sig"], "din": x["din"], "dout": x["dout"]}, x["pool"], tx)
        ctrl_src_cnt[o["src"]] += 1
        if "rho" in o:
            ctrl_slacks.append(max(0.0, 1.0 - float(o["rho"])))

    # Stratify by tx_span == 2 vs >= 3
    rec_span2 = [r for r in case_records if r["tx_span"] == 2]
    rec_span3p = [r for r in case_records if r["tx_span"] is not None and r["tx_span"] >= 3]

    overall_05 = boot_case_share(case_records, 0.005)
    overall_01 = boot_case_share(case_records, 0.001)
    span2_05 = boot_case_share(rec_span2, 0.005)
    span2_01 = boot_case_share(rec_span2, 0.001)
    span3p_05 = boot_case_share(rec_span3p, 0.005)
    span3p_01 = boot_case_share(rec_span3p, 0.001)

    # Fisher exact: tx_span == 2 vs tx_span >= 3 (within 0.5%)
    fisher_span_p = None
    if rec_span2 and rec_span3p:
        a1 = sum(r["min_slack"] <= 0.005 for r in rec_span2)
        b1 = len(rec_span2) - a1
        a2 = sum(r["min_slack"] <= 0.005 for r in rec_span3p)
        b2 = len(rec_span3p) - a2
        _, fisher_span_p = fisher_exact([[a1, b1], [a2, b2]])

    # Non-victim control stats
    ctrl_05_pct = round(100.0 * sum(s <= 0.005 for s in ctrl_slacks) / max(1, len(ctrl_slacks)), 2) if ctrl_slacks else None
    ctrl_01_pct = round(100.0 * sum(s <= 0.001 for s in ctrl_slacks) / max(1, len(ctrl_slacks)), 2) if ctrl_slacks else None

    # Fisher exact: overall confirmatory victims vs same-slot non-victim controls (within 0.5%)
    fisher_vs_ctrl_p = None
    if case_records and ctrl_slacks:
        v1 = sum(r["min_slack"] <= 0.005 for r in case_records)
        v0 = len(case_records) - v1
        c1 = sum(s <= 0.005 for s in ctrl_slacks)
        c0 = len(ctrl_slacks) - c1
        _, fisher_vs_ctrl_p = fisher_exact([[v1, v0], [c1, c0]])

    # Epoch-band breakdown
    by_band = {}
    for bname, lo_e, hi_e in EPOCH_BANDS:
        sub = [r for r in case_records if lo_e <= r["epoch"] <= hi_e]
        by_band[bname] = boot_case_share(sub, 0.005, n_boot=1000)

    # Population-weighted overall confirmatory estimate (34/756 span2 + 722/756 span3p)
    pop_weighted_05_pct = None
    pop_weighted_01_pct = None
    if span2_05["share"] is not None and span3p_05["share"] is not None:
        w2 = 34.0 / 756.0
        w3 = 722.0 / 756.0
        pop_weighted_05_pct = round((w2 * span2_05["share"] + w3 * span3p_05["share"]) * 100.0, 2)
        pop_weighted_01_pct = round((w2 * span2_01["share"] + w3 * span3p_01["share"]) * 100.0, 2)

    # Mixture-implied True Positive rate rho_slip:
    # Using early passing victim rate (0.904) and same-slot non-victim rate (observed if >=30 decoded, else locked early benchmark 0.110)
    rho_implied = None
    p_eff = (pop_weighted_05_pct / 100.0) if pop_weighted_05_pct is not None else overall_05["share"]
    if p_eff is not None:
        p_nv = (sum(s <= 0.005 for s in ctrl_slacks) / len(ctrl_slacks)) if len(ctrl_slacks) >= 30 else 0.110
        p_tp_bench = 0.904
        if p_tp_bench > p_nv:
            rho_raw = (p_eff - p_nv) / (p_tp_bench - p_nv)
            rho_implied = round(max(0.0, min(1.0, rho_raw)), 4)

    payload = {
        "version": "rq2-confirmatory-slippage-v5-20261231",
        "mode": "primary_post_entry_victim_v0" if a.primary_victim_only else "all_victims",
        "sampling_design": f"100% of 34 tx_span==2 + {a.sample_span3p} fixed-seed (20261231) sample of 722 tx_span>=3" if a.sample_span3p > 0 else "exhaustive_span2_plus_fetched_span3p",
        "population_weighted_within_0_5pct": pop_weighted_05_pct,
        "population_weighted_within_0_1pct": pop_weighted_01_pct,
        "runtime_s": round(time.time() - t0, 1),
        "total_confirmatory_cases": len(cases),
        "cases_with_rpc_tx_found": tx_found_cases,
        "cases_with_decoded_limit": len(case_records),
        "victim_limit_sources": dict(vic_src_cnt),
        "victim_slack_quantiles_pct": [
            round(float(np.percentile(vic_decoded_slacks, q)) * 100.0, 3) for q in (10, 25, 50, 75, 90)
        ] if vic_decoded_slacks else [],
        "overall_within_0_5pct": overall_05,
        "overall_within_0_1pct": overall_01,
        "tx_span_eq_2_within_0_5pct": span2_05,
        "tx_span_eq_2_within_0_1pct": span2_01,
        "tx_span_ge_3_within_0_5pct": span3p_05,
        "tx_span_ge_3_within_0_1pct": span3p_01,
        "fisher_span2_vs_span3p_p": round(float(fisher_span_p), 6) if fisher_span_p is not None else None,
        "same_slot_nonvictim_controls": {
            "sampled_swaps": len(ctrls),
            "rpc_tx_found": ctrl_tx_found,
            "decoded_limits": len(ctrl_slacks),
            "limit_sources": dict(ctrl_src_cnt),
            "within_0_5pct": ctrl_05_pct,
            "within_0_1pct": ctrl_01_pct,
            "slack_quantiles_pct": [
                round(float(np.percentile(ctrl_slacks, q)) * 100.0, 3) for q in (10, 25, 50, 75, 90)
            ] if ctrl_slacks else [],
        },
        "fisher_overall_vs_nonvictim_p": round(float(fisher_vs_ctrl_p), 6) if fisher_vs_ctrl_p is not None else None,
        "by_epoch_band_within_0_5pct": by_band,
        "mixture_implied_tp_rate_rho_slip": rho_implied,
        "reference_early_passing_benchmark": {
            "victim_within_0_5pct": 90.4,
            "nonvictim_within_0_5pct": 11.0,
            "order_permutation_implied_rho": 0.7074,
        },
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(payload, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
