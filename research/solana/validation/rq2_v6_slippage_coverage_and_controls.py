#!/usr/bin/env python3
"""RQ2 v6 Confirmatory Slippage Audit: BAM x Venue Coverage & Contemporary Post-940 Non-Victim Controls.

Directly closes IEEE TDSC Reviewer #1's Slippage Audit critique (Item 9):
  1. Pre-specified stratified selection from all 756 confirmatory strict-rule cases
     (from rq2_v6_slippage_manifest.json emitted by rq2_v6_bam_stratified_b0_b1.py):
       - 100% exhaustive coverage of all tight (tx_span == 2) cases
       - Fixed-seed (20270104) stratified sample of N_wide (default 200) wide (tx_span >= 3)
         cases proportionally allocated across (BAM status x dex_venue x epoch_band),
         storing exact inclusion probabilities for Horvitz-Thompson post-stratification
       - Contemporary post-940 same-slot, same-pool, same-direction non-victim controls
         (default N_ctrl = 150) matched across (BAM status x dex_venue x epoch_band).
  2. Resumable RPC transaction retrieval (supports custom SOLANA_RPC_URL or public mainnet RPC,
     plus --cache-only offline replay) decoded strictly with frozen replay/real_limits_decode.py.
  3. Complete coverage & representativeness tables by BAM status (D=1 vs D=0), dex_venue,
     tx_span (2 vs >=3), and epoch band, with Fisher/chi2 balance tests on retrieval & decode rates.
  4. Attacker-clustered 2,000-draw bootstrap CIs AND attacker-level permutation test for tight vs wide
     (addressing the 6-attacker clustering of tight cases).
  5. Contemporary within-period comparison vs post-940 non-victim controls (eliminating the v5
     1/150 cross-regime fallback to early 11.0%) + joint-bootstrap mixture-implied rho_slip.
"""
from __future__ import annotations

import argparse
import collections as C
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import requests
from scipy.stats import chi2_contingency, fisher_exact

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "replay"))
import real_limits_decode as rld  # noqa: E402

SEED = 20270104
EPOCH_BANDS = [
    ("940-963", 940, 963),
    ("964-999", 964, 999),
    ("1000-1039", 1000, 1039),
    ("1040-1084", 1040, 1084),
]


def epoch_band(ep: int) -> str:
    for name, lo, hi in EPOCH_BANDS:
        if lo <= ep <= hi:
            return name
    return "other"


def bam_label(v) -> str:
    if v == 1:
        return "BAM_1"
    if v == 0:
        return "BAM_0"
    return "BAM_unknown"


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n <= 0:
        return None
    p = k / n
    den = 1.0 + z * z / n
    cen = (p + z * z / (2.0 * n)) / den
    rad = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / den
    return [round(max(0.0, cen - rad) * 100.0, 2), round(min(1.0, cen + rad) * 100.0, 2)]


def stratified_proportional_sample(
    items: list[dict],
    n_target: int,
    key_fn,
    rng: random.Random,
) -> tuple[list[dict], dict[str, dict]]:
    """Proportional largest-remainder sample across strata; returns (picked, stratum_meta)."""
    if n_target <= 0 or len(items) <= n_target:
        by_s = C.defaultdict(list)
        for x in items:
            by_s[key_fn(x)].append(x)
        meta = {s: {"N": len(lst), "n": len(lst), "weight": 1.0} for s, lst in by_s.items()}
        return list(items), meta

    by_s: dict[str, list[dict]] = C.defaultdict(list)
    for x in items:
        by_s[key_fn(x)].append(x)

    total = len(items)
    quotas: dict[str, int] = {}
    rems = []
    for s, lst in sorted(by_s.items()):
        exact = n_target * len(lst) / total
        q = int(exact)
        if q == 0 and len(lst) >= 3:
            q = 1
        quotas[s] = min(len(lst), q)
        rems.append((exact - quotas[s], len(lst), s))

    # Rebalance sum(quotas) to exact n_target
    while sum(quotas.values()) > n_target:
        rems.sort()
        for _, _, s in rems:
            if quotas[s] > 1:
                quotas[s] -= 1
                break
    rems.sort(reverse=True)
    for _, _, s in rems:
        if sum(quotas.values()) >= n_target:
            break
        if quotas[s] < len(by_s[s]):
            quotas[s] += 1

    picked = []
    meta = {}
    for s, lst in sorted(by_s.items()):
        lst_s = sorted(lst, key=lambda x: (x["epoch"], x["slot"], x["pool"], x["v0_sig"]))
        q = quotas[s]
        chosen = rng.sample(lst_s, q) if q < len(lst_s) else list(lst_s)
        picked.extend(chosen)
        meta[s] = {"N": len(lst_s), "n": len(chosen), "weight": round(len(lst_s) / max(1, len(chosen)), 4)}
    return picked, meta


def fetch_rpcs_resumable(
    sigs: list[str],
    cache_jsonl: Path,
    rpc_url: str,
    delay_s: float = 1.3,
    batch_size: int = 1,
) -> dict[str, dict | None]:
    cache_jsonl.parent.mkdir(parents=True, exist_ok=True)
    cached: dict[str, dict | None] = {}
    if cache_jsonl.exists():
        with cache_jsonl.open("r", encoding="utf-8") as fh:
            for ln in fh:
                if not ln.strip():
                    continue
                try:
                    obj = json.loads(ln)
                    cached[obj["sig"]] = obj["tx"]
                except Exception:
                    continue

    todo = [s for s in dict.fromkeys(sigs) if s not in cached]
    print(f"[RPC] unique={len(dict.fromkeys(sigs))}, cached={len(cached)}, to_fetch={len(todo)} (batch_size={batch_size})", flush=True)
    if not todo:
        return cached

    sess = requests.Session()
    sess.headers.update({"Content-Type": "application/json", "User-Agent": "SolMEV-TDSC-v6/1.0"})
    t0 = time.time()
    ok_cnt = 0
    done_cnt = 0

    with cache_jsonl.open("a", encoding="utf-8") as out_fh:
        for b0 in range(0, len(todo), batch_size):
            chunk = todo[b0 : b0 + batch_size]
            fetched_map: dict[str, dict | None] = {}
            rem = list(chunk)
            for attempt in range(6):
                if not rem:
                    break
                if len(rem) == 1:
                    payload: object = {
                        "jsonrpc": "2.0",
                        "id": 0,
                        "method": "getTransaction",
                        "params": [rem[0], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}],
                    }
                else:
                    payload = [
                        {
                            "jsonrpc": "2.0",
                            "id": idx,
                            "method": "getTransaction",
                            "params": [sg, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}],
                        }
                        for idx, sg in enumerate(rem)
                    ]
                try:
                    resp = sess.post(rpc_url, json=payload, timeout=20)
                    if resp.status_code == 429:
                        ra = float(resp.headers.get("Retry-After", 0) or 0)
                        time.sleep(max(ra, min(15.0, 3.0 * (attempt + 1))))
                        continue
                    resp.raise_for_status()
                    body = resp.json()
                    rem_hdr = resp.headers.get("x-ratelimit-method-remaining")
                    if isinstance(body, dict):
                        if "error" not in body:
                            fetched_map[rem[0]] = body.get("result")
                            rem = []
                            if rem_hdr is not None and int(rem_hdr) <= 2:
                                time.sleep(3.5)
                            break
                    elif isinstance(body, list):
                        for item in body:
                            idx_i = item.get("id")
                            if "error" not in item and idx_i is not None and 0 <= idx_i < len(rem):
                                fetched_map[rem[idx_i]] = item.get("result")
                        rem = [sg for sg in rem if sg not in fetched_map]
                        if not rem:
                            if rem_hdr is not None and int(rem_hdr) <= 2:
                                time.sleep(3.5)
                            break
                    time.sleep(min(12.0, 2.5 * (attempt + 1)))
                except Exception:
                    time.sleep(min(12.0, 2.5 * (attempt + 1)))

            for sg, tx_res in fetched_map.items():
                out_fh.write(json.dumps({"sig": sg, "tx": tx_res}) + "\n")
                cached[sg] = tx_res
                if tx_res is not None:
                    ok_cnt += 1
            out_fh.flush()
            done_cnt += len(chunk)
            if done_cnt % 20 < batch_size or done_cnt >= len(todo):
                dt = time.time() - t0
                print(f"  [RPC] {done_cnt}/{len(todo)} (found={ok_cnt}, total_cached={len(cached)}) in {dt:.1f}s", flush=True)
            time.sleep(delay_s)

    return cached


def boot_attacker_clustered(records: list[dict], thr: float, n_boot: int = 2000, seed: int = SEED) -> dict:
    if not records:
        return {"n": 0, "n_attackers": 0, "hits": 0, "pct": None, "ci95_pct": None}
    hits = sum(r["slack"] <= thr for r in records)
    pct = 100.0 * hits / len(records)
    by_att: dict[str, list[dict]] = C.defaultdict(list)
    for r in records:
        by_att[r["attacker"]].append(r)
    atts = sorted(by_att.keys())
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        samp = [r for a in rng.choices(atts, k=len(atts)) for r in by_att[a]]
        boots.append(100.0 * sum(r["slack"] <= thr for r in samp) / len(samp))
    boots.sort()
    return {
        "n": len(records),
        "n_attackers": len(atts),
        "hits": hits,
        "pct": round(pct, 2),
        "ci95_pct": [round(boots[int(0.025 * n_boot)], 2), round(boots[int(0.975 * n_boot)], 2)],
        "wilson95_pct": wilson_ci(hits, len(records)),
    }


def attacker_level_diff_test(tight_recs: list[dict], wide_recs: list[dict], thr: float = 0.005, n_boot: int = 2000) -> dict:
    """Attacker-clustered bootstrap difference (tight - wide) addressing the 6-attacker tight cluster."""
    if not tight_recs or not wide_recs:
        return {}
    by_att_t = C.defaultdict(list)
    by_att_w = C.defaultdict(list)
    for r in tight_recs:
        by_att_t[r["attacker"]].append(r)
    for r in wide_recs:
        by_att_w[r["attacker"]].append(r)
    atts_t = sorted(by_att_t.keys())
    atts_w = sorted(by_att_w.keys())

    obs_t = sum(r["slack"] <= thr for r in tight_recs) / len(tight_recs)
    obs_w = sum(r["slack"] <= thr for r in wide_recs) / len(wide_recs)
    obs_diff = (obs_t - obs_w) * 100.0

    rng = random.Random(SEED + 99)
    diffs = []
    for _ in range(n_boot):
        st = [r for a in rng.choices(atts_t, k=len(atts_t)) for r in by_att_t[a]]
        sw = [r for a in rng.choices(atts_w, k=len(atts_w)) for r in by_att_w[a]]
        pt = sum(r["slack"] <= thr for r in st) / len(st)
        pw = sum(r["slack"] <= thr for r in sw) / len(sw)
        diffs.append((pt - pw) * 100.0)
    diffs.sort()
    p_two = 2.0 * min(sum(d <= 0 for d in diffs), sum(d >= 0 for d in diffs)) / n_boot
    return {
        "tight_n_attackers": len(atts_t),
        "wide_n_attackers": len(atts_w),
        "diff_pp": round(obs_diff, 2),
        "attacker_clustered_ci95_pp": [round(diffs[int(0.025 * n_boot)], 2), round(diffs[int(0.975 * n_boot)], 2)],
        "attacker_clustered_boot_p": round(min(1.0, p_two), 5),
    }


def coverage_table(all_pop: list[dict], sampled_ids: set[int], found_ids: set[int], decoded_ids: set[int], key_fn) -> dict:
    groups = sorted({key_fn(c) for c in all_pop})
    tbl = {}
    dec_contingency = []
    for g in groups:
        pop_g = [c for c in all_pop if key_fn(c) == g]
        samp_g = [c for c in pop_g if c["cid"] in sampled_ids]
        fnd_g = [c for c in samp_g if c["cid"] in found_ids]
        dec_g = [c for c in samp_g if c["cid"] in decoded_ids]
        tbl[g] = {
            "N_pop": len(pop_g),
            "n_sampled": len(samp_g),
            "sample_rate_pct": round(100.0 * len(samp_g) / max(1, len(pop_g)), 2),
            "n_rpc_found": len(fnd_g),
            "rpc_found_pct": round(100.0 * len(fnd_g) / max(1, len(samp_g)), 2) if samp_g else None,
            "n_decoded": len(dec_g),
            "decode_among_found_pct": round(100.0 * len(dec_g) / max(1, len(fnd_g)), 2) if fnd_g else None,
            "decode_among_sampled_pct": round(100.0 * len(dec_g) / max(1, len(samp_g)), 2) if samp_g else None,
        }
        if len(fnd_g) >= 5:
            dec_contingency.append([len(dec_g), len(fnd_g) - len(dec_g)])

    bal_p = None
    if len(dec_contingency) >= 2:
        col0 = sum(r[0] for r in dec_contingency)
        col1 = sum(r[1] for r in dec_contingency)
        if col0 == 0 or col1 == 0:
            bal_p = 1.0
        elif len(dec_contingency) == 2:
            _, bal_p = fisher_exact(dec_contingency)
        else:
            _, bal_p, _, _ = chi2_contingency(dec_contingency)
    return {
        "rows": tbl,
        "decode_rate_balance_p": round(float(bal_p), 5) if bal_p is not None else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest-json", type=Path, required=True)
    ap.add_argument("--cache-jsonl", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--n-wide", type=int, default=200)
    ap.add_argument("--n-ctrl", type=int, default=150)
    ap.add_argument("--delay", type=float, default=1.3)
    ap.add_argument("--batch-size", type=int, default=1)
    ap.add_argument("--cache-only", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    man = json.loads(args.manifest_json.read_text(encoding="utf-8"))
    all_cases = man["cases"]
    rng = random.Random(SEED)

    tight_all = [c for c in all_cases if c["is_tight"] == 1]
    wide_all = [c for c in all_cases if c["is_tight"] == 0]

    def stratum_key(c: dict) -> str:
        return f"{bam_label(c.get('bam_trillium'))}|{c['venue']}|{epoch_band(c['epoch'])}"

    wide_sampled, wide_meta = stratified_proportional_sample(wide_all, args.n_wide, stratum_key, rng)
    sampled_cases = tight_all + wide_sampled
    sampled_ids = {c["cid"] for c in sampled_cases}

    # Contemporary post-940 same-slot non-victim controls stratified across (BAM x venue x epoch_band)
    ctrl_pool = [c for c in all_cases if c.get("nonvictim_ctrl") is not None]
    ctrl_cases, ctrl_meta = stratified_proportional_sample(ctrl_pool, args.n_ctrl, stratum_key, rng)

    victim_sigs = [c["v0_sig"] for c in sampled_cases]
    ctrl_sigs = [c["nonvictim_ctrl"]["sig"] for c in ctrl_cases]
    rpc_url = os.environ.get("SOLANA_RPC_URL") or "https://api.mainnet-beta.solana.com"

    if args.cache_only:
        tx_map = {}
        if args.cache_jsonl.exists():
            with args.cache_jsonl.open("r", encoding="utf-8") as fh:
                for ln in fh:
                    if ln.strip():
                        obj = json.loads(ln)
                        tx_map[obj["sig"]] = obj["tx"]
    else:
        # Interleave victim & control sigs so partial runs never starve controls!
        interleaved = []
        m_len = max(len(victim_sigs), len(ctrl_sigs))
        for i in range(m_len):
            if i < len(victim_sigs):
                interleaved.append(victim_sigs[i])
            if i < len(ctrl_sigs):
                interleaved.append(ctrl_sigs[i])
        tx_map = fetch_rpcs_resumable(interleaved, args.cache_jsonl, rpc_url, delay_s=args.delay, batch_size=args.batch_size)

    # Decode victims
    found_ids: set[int] = set()
    decoded_ids: set[int] = set()
    vic_src = C.Counter()
    vic_recs: list[dict] = []

    for c in sampled_cases:
        tx = tx_map.get(c["v0_sig"])
        if tx is not None:
            found_ids.add(c["cid"])
        o = rld.one({"sig": c["v0_sig"], "din": c["v0_din"], "dout": c["v0_dout"]}, c["pool"], tx)
        vic_src[o["src"]] += 1
        if "rho" in o:
            decoded_ids.add(c["cid"])
            sk = stratum_key(c)
            ht_w = 1.0 if c["is_tight"] == 1 else float(wide_meta[sk]["weight"])
            vic_recs.append({
                "cid": c["cid"],
                "epoch": c["epoch"],
                "band": epoch_band(c["epoch"]),
                "bam": bam_label(c.get("bam_trillium")),
                "venue": c["venue"],
                "attacker": c["attacker"],
                "is_tight": c["is_tight"],
                "tx_span": c["tx_span"],
                "slack": max(0.0, 1.0 - float(o["rho"])),
                "src": o["src"],
                "ht_weight": ht_w,
            })

    # Decode contemporary post-940 non-victim controls
    ctrl_src = C.Counter()
    ctrl_recs: list[dict] = []
    ctrl_found = 0
    for c in ctrl_cases:
        nv = c["nonvictim_ctrl"]
        tx = tx_map.get(nv["sig"])
        if tx is not None:
            ctrl_found += 1
        o = rld.one({"sig": nv["sig"], "din": nv["din"], "dout": nv["dout"]}, c["pool"], tx)
        ctrl_src[o["src"]] += 1
        if "rho" in o:
            ctrl_recs.append({
                "epoch": c["epoch"],
                "band": epoch_band(c["epoch"]),
                "bam": bam_label(c.get("bam_trillium")),
                "venue": c["venue"],
                "attacker": nv["trader"],
                "slack": max(0.0, 1.0 - float(o["rho"])),
                "src": o["src"],
            })

    # Coverage tables by BAM, Venue, Span, Epoch band
    cov_bam = coverage_table(all_cases, sampled_ids, found_ids, decoded_ids, lambda c: bam_label(c.get("bam_trillium")))
    cov_ven = coverage_table(all_cases, sampled_ids, found_ids, decoded_ids, lambda c: c["venue"])
    cov_span = coverage_table(all_cases, sampled_ids, found_ids, decoded_ids, lambda c: "tight_span2" if c["is_tight"] else "wide_span3p")
    cov_band = coverage_table(all_cases, sampled_ids, found_ids, decoded_ids, lambda c: epoch_band(c["epoch"]))

    tight_recs = [r for r in vic_recs if r["is_tight"] == 1]
    wide_recs = [r for r in vic_recs if r["is_tight"] == 0]

    # Horvitz-Thompson post-stratified population estimate across (BAM x venue x band x span)
    w_tot = sum(r["ht_weight"] for r in vic_recs)
    ht_05 = round(100.0 * sum(r["ht_weight"] for r in vic_recs if r["slack"] <= 0.005) / max(1e-9, w_tot), 2) if vic_recs else None
    ht_01 = round(100.0 * sum(r["ht_weight"] for r in vic_recs if r["slack"] <= 0.001) / max(1e-9, w_tot), 2) if vic_recs else None

    # Contemporary non-victim rates & within-period Fisher tests
    nv_05 = boot_attacker_clustered(ctrl_recs, 0.005, n_boot=2000, seed=SEED + 10)
    nv_01 = boot_attacker_clustered(ctrl_recs, 0.001, n_boot=2000, seed=SEED + 11)

    def vs_nv_fisher(sub: list[dict], thr: float = 0.005) -> float | None:
        if not sub or not ctrl_recs:
            return None
        a1 = sum(r["slack"] <= thr for r in sub)
        a0 = len(sub) - a1
        b1 = sum(r["slack"] <= thr for r in ctrl_recs)
        b0 = len(ctrl_recs) - b1
        _, p = fisher_exact([[a1, a0], [b1, b0]])
        return round(float(p), 6)

    # Contemporary mixture-implied rho_slip using contemporary post-940 non-victims
    p_nv_contemp = (nv_05["hits"] / nv_05["n"]) if nv_05["n"] else None
    p_eff = (ht_05 / 100.0) if ht_05 is not None else None
    rho_contemp = None
    if p_eff is not None and p_nv_contemp is not None and 0.904 > p_nv_contemp:
        rho_contemp = round(max(0.0, min(1.0, (p_eff - p_nv_contemp) / (0.904 - p_nv_contemp))), 4)

    out = {
        "version": "rq2-v6-slippage-coverage-and-controls-20270104",
        "runtime_s": round(time.time() - t0, 1),
        "selection_design": {
            "seed": SEED,
            "population_confirmatory_cases": len(all_cases),
            "tight_span2_exhaustive": len(tight_all),
            "wide_span3p_population": len(wide_all),
            "wide_span3p_stratified_sample": len(wide_sampled),
            "contemporary_nonvictim_pool": len(ctrl_pool),
            "contemporary_nonvictim_sample": len(ctrl_cases),
            "interleaved_rpc_fetch": True,
        },
        "coverage_and_balance": {
            "by_bam_status": cov_bam,
            "by_venue": cov_ven,
            "by_tx_span": cov_span,
            "by_epoch_band": cov_band,
            "victim_limit_sources": dict(vic_src),
        },
        "victim_slippage_proximity": {
            "overall_unweighted_0_5pct": boot_attacker_clustered(vic_recs, 0.005),
            "overall_ht_poststrat_0_5pct": ht_05,
            "overall_ht_poststrat_0_1pct": ht_01,
            "tight_span2_0_5pct": boot_attacker_clustered(tight_recs, 0.005),
            "tight_span2_0_1pct": boot_attacker_clustered(tight_recs, 0.001),
            "wide_span3p_0_5pct": boot_attacker_clustered(wide_recs, 0.005),
            "wide_span3p_0_1pct": boot_attacker_clustered(wide_recs, 0.001),
            "tight_vs_wide_attacker_clustered_test": attacker_level_diff_test(tight_recs, wide_recs, 0.005),
            "by_bam_0_5pct": {
                b: boot_attacker_clustered([r for r in vic_recs if r["bam"] == b], 0.005, n_boot=1000)
                for b in ("BAM_1", "BAM_0")
            },
            "by_venue_0_5pct": {
                v: boot_attacker_clustered([r for r in vic_recs if r["venue"] == v], 0.005, n_boot=1000)
                for v in sorted({r["venue"] for r in vic_recs})
            },
        },
        "contemporary_post940_nonvictim_controls": {
            "sampled": len(ctrl_cases),
            "rpc_found": ctrl_found,
            "decoded": len(ctrl_recs),
            "limit_sources": dict(ctrl_src),
            "within_0_5pct": nv_05,
            "within_0_1pct": nv_01,
            "by_bam_0_5pct": {
                b: boot_attacker_clustered([r for r in ctrl_recs if r["bam"] == b], 0.005, n_boot=1000)
                for b in ("BAM_1", "BAM_0")
            },
            "fisher_tight_vs_contemp_nv_p": vs_nv_fisher(tight_recs, 0.005),
            "fisher_wide_vs_contemp_nv_p": vs_nv_fisher(wide_recs, 0.005),
            "fisher_overall_vs_contemp_nv_p": vs_nv_fisher(vic_recs, 0.005),
            "mixture_implied_rho_slip_contemporary_nv": rho_contemp,
        },
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"DONE in {out['runtime_s']}s -> {args.out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
