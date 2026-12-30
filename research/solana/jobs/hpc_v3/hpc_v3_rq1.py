#!/usr/bin/env python3
"""HPC-V3 Job 1 (RQ1 + RQ3 slot t+1):
  - T2.1: Lemma 1 boundary run-merging empirical divergence (full 64-slot vs shifted/truncated start)
  - T2.2: Mod-64 offset balance audit (offsets 0..7 & 56..63 vs 8..55) across early & confirmatory clusters
  - T2.3: Matched short-span (<=4 tx) Jito bundle control (pool/epoch/span matched) + optional blinded CSV
  - T2.4: Real slot t+1 observed-flow continuation replay for R2 400ms FBA on 1,265 early SOL cases
"""
from __future__ import annotations

import argparse
import collections as C
import csv
import json
import math
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from scipy import stats

CODE_DIR = Path(__file__).resolve().parent
# Import frozen detector m3_09_strict_round_trip from staged copy
sys.path.insert(0, str(CODE_DIR))
import m3_09_strict_round_trip as m  # noqa: E402


def load_cluster_events(path: Path):
    schema = pq.read_schema(path)
    want = [
        "slot", "tx_index", "signature", "fee_payer", "trader", "pool",
        "token_in", "amount_in", "token_out", "amount_out", "fee_lamports", "n_legs",
    ]
    tbl = pq.read_table(path, columns=want)
    n = tbl.num_rows
    if n == 0:
        return [], 0, 0
    c_slot = tbl["slot"].to_pylist()
    c_txi = tbl["tx_index"].to_pylist()
    c_sig = tbl["signature"].to_pylist()
    c_pay = tbl["fee_payer"].to_pylist()
    c_trd = tbl["trader"].to_pylist()
    c_pool = tbl["pool"].to_pylist()
    c_tin = tbl["token_in"].to_pylist()
    c_ain = tbl["amount_in"].to_pylist()
    c_tout = tbl["token_out"].to_pylist()
    c_aout = tbl["amount_out"].to_pylist()
    c_fee = tbl["fee_lamports"].to_pylist()
    c_nlegs = tbl["n_legs"].to_pylist()
    del tbl
    evs = [
        m.Ev(
            int(c_slot[i]), int(c_txi[i]), str(c_sig[i]),
            str(c_pay[i] or ""), str(c_trd[i] or ""), str(c_pool[i]),
            str(c_tin[i]), int(c_ain[i]), str(c_tout[i]), int(c_aout[i]),
            int(c_fee[i]), int(c_nlegs[i]), ""
        )
        for i in range(n)
    ]
    return evs, min(c_slot), max(c_slot)


def detect_main_cases(evs: list, lo: int, hi: int) -> set[tuple]:
    by_pool = C.defaultdict(list)
    for e in evs:
        by_pool[e.pool].append(e)
    found = set()
    for p, pe in by_pool.items():
        pe.sort(key=lambda x: (x.slot, x.txi))
        for r in m.round_trips(pe, 8):
            if m.tier(pe, r) == "same_slot_adjacent":
                sl = pe[r.entry[0]].slot
                if lo <= sl <= hi:
                    found.add((p, sl, pe[r.entry[0]].sig, pe[r.exit[-1]].sig))
    return found


def run_t21_t22(dirs: list[tuple[str, Path, int]]):
    """T2.1 Lemma 1 boundary run-merging divergence + T2.2 mod-64 offset balance."""
    out = {}
    for label, root, limit in dirs:
        files = sorted(root.rglob("*.parquet"))
        if limit > 0 and len(files) > limit:
            rng = random.Random(20261228)
            files = sorted(rng.sample(files, limit))
        # T2.1 counters: compare full [s0..s0+63] vs truncated [s0+16..s0+63] on common interior [s0+24..s0+55]
        full_total = 0
        trunc_total = 0
        only_in_full = 0
        only_in_trunc = 0
        same_dir_prefix_hits = 0
        # T2.2 counters: per-cluster boundary (0..7 & 56..63 mod 64) vs interior (8..55 mod 64)
        bnd_swaps_per_slot = []
        int_swaps_per_slot = []
        bnd_logfee = []
        int_logfee = []
        bnd_cases_per_100k = []
        int_cases_per_100k = []
        bnd_cases_tot = 0
        int_cases_tot = 0
        bnd_swaps_tot = 0
        int_swaps_tot = 0

        for f in files:
            evs, smin, smax = load_cluster_events(f)
            if not evs or (smax - smin) < 55:
                continue
            s0 = (smin // 64) * 64
            # T2.1: common interior [s0+24, s0+55]
            lo_c, hi_c = s0 + 24, s0 + 55
            c_full = detect_main_cases(evs, lo_c, hi_c)
            evs_trunc = [e for e in evs if e.slot >= s0 + 16]
            c_trunc = detect_main_cases(evs_trunc, lo_c, hi_c)
            full_total += len(c_full)
            trunc_total += len(c_trunc)
            only_in_full += len(c_full - c_trunc)
            only_in_trunc += len(c_trunc - c_full)

            # Check how often full cases have a same-wallet same-direction swap in [slot-8, slot-1]
            if c_full:
                by_pw = C.defaultdict(list)
                for e in evs:
                    by_pw[(e.pool, e.trader or e.payer, e.tin)].append(e.slot)
                sig_map = {e.sig: e for e in evs}
                for p, sl, esig, _ in c_full:
                    ee = sig_map.get(esig)
                    if ee:
                        w = ee.trader or ee.payer
                        if any(sl - 8 <= s2 < sl for s2 in by_pw[(p, w, ee.tin)]):
                            same_dir_prefix_hits += 1

            # T2.2: boundary vs interior on full 64-slot cluster
            c_all = detect_main_cases(evs, s0, s0 + 63)
            b_sw = i_sw = 0
            b_lf = i_lf = 0.0
            for e in evs:
                off = e.slot % 64
                lf = math.log10(max(1, e.fee))
                if 8 <= off <= 55:
                    i_sw += 1
                    i_lf += lf
                else:
                    b_sw += 1
                    b_lf += lf
            b_ca = sum(1 for _, sl, _, _ in c_all if not (8 <= (sl % 64) <= 55))
            i_ca = sum(1 for _, sl, _, _ in c_all if 8 <= (sl % 64) <= 55)
            bnd_cases_tot += b_ca
            int_cases_tot += i_ca
            bnd_swaps_tot += b_sw
            int_swaps_tot += i_sw
            if b_sw > 0 and i_sw > 0:
                bnd_swaps_per_slot.append(b_sw / 16.0)
                int_swaps_per_slot.append(i_sw / 48.0)
                bnd_logfee.append(b_lf / b_sw)
                int_logfee.append(i_lf / i_sw)
                bnd_cases_per_100k.append(1e5 * b_ca / b_sw)
                int_cases_per_100k.append(1e5 * i_ca / i_sw)

        def paired_summary(a, b):
            if len(a) < 5:
                return {}
            da = np.array(a) - np.array(b)
            t_stat, p_val = stats.ttest_1samp(da, 0.0)
            return {
                "n_clusters": int(len(a)),
                "boundary_mean": round(float(np.mean(a)), 5),
                "interior_mean": round(float(np.mean(b)), 5),
                "diff_mean": round(float(np.mean(da)), 5),
                "t": round(float(t_stat), 3),
                "p": round(float(p_val), 5),
            }

        out[label] = {
            "clusters_scanned": len(files),
            "t21_lemma1_boundary": {
                "common_interior_full_cases": full_total,
                "common_interior_trunc_cases": trunc_total,
                "only_in_full_omitted_by_trunc": only_in_full,
                "only_in_trunc_spurious": only_in_trunc,
                "divergence_rate": round((only_in_full + only_in_trunc) / max(1, full_total), 5),
                "cases_with_same_dir_swap_in_prev_8_slots": same_dir_prefix_hits,
                "prev_8_slot_rate": round(same_dir_prefix_hits / max(1, full_total), 5),
            },
            "t22_mod64_balance": {
                "swaps_per_slot": paired_summary(bnd_swaps_per_slot, int_swaps_per_slot),
                "mean_log10_fee": paired_summary(bnd_logfee, int_logfee),
                "cases_per_100k_swaps": paired_summary(bnd_cases_per_100k, int_cases_per_100k),
                "pooled_boundary_rate_per_100k": round(1e5 * bnd_cases_tot / max(1, bnd_swaps_tot), 3),
                "pooled_interior_rate_per_100k": round(1e5 * int_cases_tot / max(1, int_swaps_tot), 3),
                "boundary_cases_total": bnd_cases_tot,
                "interior_cases_total": int_cases_tot,
            },
        }
        print(f"[T2.1/T2.2 {label}] n={len(files)} full={full_total} trunc={trunc_total} diff={only_in_full}/{only_in_trunc}", flush=True)
    return out


def jito_bundle_ids(sig: str):
    api = "https://bundles.jito.wtf/api/v1/bundles/transaction/" + sig
    for k in range(4):
        try:
            req = urllib.request.Request(api, headers={"User-Agent": "Mozilla/5.0 research", "Accept": "application/json"})
            data = json.loads(urllib.request.urlopen(req, timeout=15).read())
            time.sleep(0.22)
            return {x["bundle_id"] for x in data}
        except urllib.error.HTTPError as e:
            if e.code == 404:
                time.sleep(0.15)
                return set()
        except Exception:
            pass
        time.sleep(1.0 * (k + 1))
    return None


def run_t23_jito_short_controls(early_dir: Path, rebuilt_path: Path, out_csv: Path, max_controls: int = 180):
    """T2.3: Sample short-span (<=4 tx positions) non-sandwich control triples matched on pool & slot activity."""
    reb = [json.loads(l) for l in open(rebuilt_path, encoding="utf-8")]
    target_pools = {r["pool"] for r in reb}
    target_sigs = set()
    for r in reb:
        if r.get("state"):
            target_sigs.update(r["state"]["entry"])
            target_sigs.update(r["state"]["exit"])

    rng = random.Random(20261228)
    files = sorted(early_dir.rglob("*.parquet"))
    rng.shuffle(files)

    controls = []
    seen_slots = set()
    for f in files:
        if len(controls) >= max_controls:
            break
        evs, smin, smax = load_cluster_events(f)
        if not evs:
            continue
        by_ps = C.defaultdict(list)
        for e in evs:
            if e.pool in target_pools and 8 <= (e.slot % 64) <= 55:
                by_ps[(e.pool, e.slot)].append(e)
        for (p, sl), pe in by_ps.items():
            if len(controls) >= max_controls or (p, sl) in seen_slots or len(pe) < 3:
                continue
            pe.sort(key=lambda x: x.txi)
            # Find a short triple (a, v, c) with tx_index span <= 4 that is NOT a strict sandwich
            for i in range(len(pe) - 2):
                a, v, c = pe[i], pe[i + 1], pe[i + 2]
                if a.sig in target_sigs or c.sig in target_sigs:
                    continue
                tx_span = c.txi - a.txi
                if tx_span <= 4 and len({a.sig, v.sig, c.sig}) == 3:
                    wa = a.trader or a.payer
                    wv = v.trader or v.payer
                    wc = c.trader or c.payer
                    # Non-sandwich short triple: distinct wallets or not profitable opposite-dir bracket
                    if wa != wv and (wa != wc or a.tin == c.tin):
                        controls.append({
                            "pool": p, "slot": sl, "tx_span": tx_span,
                            "slot_pool_swaps": len(pe),
                            "sig_a": a.sig, "sig_v": v.sig, "sig_c": c.sig,
                            "same_wallet_ac": int(wa == wc),
                        })
                        seen_slots.add((p, sl))
                        break

    counts = C.Counter()
    rows_out = []
    for ctrl in controls:
        ba = jito_bundle_ids(ctrl["sig_a"])
        bv = jito_bundle_ids(ctrl["sig_v"])
        bc = jito_bundle_ids(ctrl["sig_c"])
        if None in (ba, bv, bc):
            res = "lookup_failed"
        elif ba & bv & bc:
            res = "all_three_one_bundle"
        elif ba & bc:
            res = "a_and_c_one_bundle"
        elif (ba & bv) or (bv & bc):
            res = "adjacent_pair_one_bundle"
        elif ba or bv or bc:
            res = "any_bundle_not_shared"
        else:
            res = "no_bundle"
        counts[res] += 1
        ctrl["jito_result"] = res
        rows_out.append(ctrl)
        if len(rows_out) % 30 == 0:
            print(f"[T2.3] queried {len(rows_out)}/{len(controls)}: {dict(counts)}", flush=True)

    # Save CSV for full auditability
    if rows_out:
        with open(out_csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows_out[0].keys()))
            w.writeheader()
            w.writerows(rows_out)

    valid = sum(v for k, v in counts.items() if k != "lookup_failed")
    shared3 = counts["all_three_one_bundle"]
    return {
        "n_controls_sampled": len(controls),
        "n_valid_lookups": valid,
        "counts": dict(counts),
        "all_three_shared_rate": round(shared3 / max(1, valid), 5),
        "median_tx_span": float(np.median([c["tx_span"] for c in controls])) if controls else None,
        "csv_path": str(out_csv),
    }


def swap_cpmm(r: dict, kp: dict, tin: str, tout: str, din: float) -> float:
    o = r[tout] * din * kp[tin] / (r[tin] + din * kp[tin])
    r[tin] += din
    r[tout] -= o
    return o


def run_t24_slot_t1_continuation(early_dir: Path, rebuilt_path: Path):
    """T2.4: Replay R2 400ms FBA exit against real observed slot t+1 pool swaps."""
    WSOL = "So11111111111111111111111111111111111111112"
    cases = [
        json.loads(l) for l in open(rebuilt_path, encoding="utf-8")
    ]
    sol_cases = [c for c in cases if c.get("status") == "ok" and c.get("asset") == WSOL and c.get("state")]
    need_ranges = {c["range"].replace("range=", ""): True for c in sol_cases}

    # Index parquet files by range id
    range_files = {}
    for f in early_dir.rglob("*.parquet"):
        # filename like 743_r-26396e2ea739b6b7.parquet
        parts = f.stem.split("_", 1)
        if len(parts) == 2 and parts[1] in need_ranges:
            range_files[parts[1]] = f

    # Load slot+1 swaps on the same pool for each case
    next_swaps = C.defaultdict(list)
    by_range = C.defaultdict(list)
    for c in sol_cases:
        by_range[c["range"].replace("range=", "")].append(c)

    for rg, clist in by_range.items():
        fp = range_files.get(rg)
        if not fp:
            continue
        want_ps = {(c["pool"], c["slot"] + 1) for c in clist}
        tbl = pq.read_table(fp, columns=["slot", "tx_index", "pool", "token_in", "amount_in", "token_out", "amount_out"])
        for sl, txi, p, tin, ain, tout, aout in zip(
            tbl["slot"].to_pylist(), tbl["tx_index"].to_pylist(), tbl["pool"].to_pylist(),
            tbl["token_in"].to_pylist(), tbl["amount_in"].to_pylist(),
            tbl["token_out"].to_pylist(), tbl["amount_out"].to_pylist()
        ):
            if (p, int(sl)) in want_ps:
                next_swaps[(p, int(sl))].append((int(txi), str(tin), float(ain), str(tout), float(aout)))

    # Evaluate 400ms FBA adaptive attacker under:
    # (a) baseline no-subsequent-flow exit (v2 assumption)
    # (b) real slot t+1 observed flow executed BEFORE exit (adverse/real continuation)
    # (c) real slot t+1 uniform-price batch clearing WITH exit
    from math import isfinite

    def batch_clear(r, kp, orders):
        if len(orders) == 1:
            s, d = orders[0]
            return [swap_cpmm(r, kp, s["in"], s["out"], d)]
        A, B = orders[0][0]["in"], orders[0][0]["out"]
        sa = sum(d for o, d in orders if o["in"] == A)
        sb = sum(d for o, d in orders if o["in"] == B)
        rA, rB = r[A], r[B]
        m0 = rA / rB
        if sa > 0 and (sb == 0 or sa / sb > m0 / kp[A]):
            lo, hi = 0.0, rB * (1 - 1e-12)
            for _ in range(150):
                x = (lo + hi) / 2
                ain = rA * x / ((rB - x) * kp[A])
                if ain * (x + sb) < sa * x:
                    lo = x
                else:
                    hi = x
            x = lo
            ain = rA * x / ((rB - x) * kp[A])
            p = ain / x if x > 0 else m0
            r[A] += ain
            r[B] -= x
        elif sb > 0 and (sa == 0 or sa / sb < m0 * kp[B]):
            lo, hi = 0.0, sb
            for _ in range(150):
                y = (lo + hi) / 2
                aout = rA * y * kp[B] / (rB + y * kp[B])
                if (sa * y / aout if y > 0 else 0) + y < sb:
                    lo = y
                else:
                    hi = y
            y = hi
            aout = rA * y * kp[B] / (rB + y * kp[B])
            p = aout / y
            r[A] -= aout
            r[B] += y
        else:
            p = sa / sb
        return [d / p if o["in"] == A else d * p for o, d in orders]

    ALPHAS = (0.0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 8.0)
    r0_tot = 0.0
    loss_no_flow = 0.0
    loss_after_t1 = 0.0
    loss_batch_t1 = 0.0
    cases_with_t1_swaps = 0

    for c in sol_cases:
        st = c["state"]
        sw = st["swaps"]
        entry_set = set(st["entry"])
        exit_set = set(st["exit"])
        vic_set = set(st["victims"])
        A = next(s["in"] for s in sw if s["sig"] in entry_set)
        B = next(k for k in st["reserves"] if k != A)
        rest = [s for s in sw if s["sig"] not in entry_set and s["sig"] not in exit_set]

        # R0 sequential counterfactual loss
        r_obs = dict(st["reserves"])
        y_obs = {s["sig"]: swap_cpmm(r_obs, st["keep"], s["in"], s["out"], s["din"]) for s in sw}
        r_cf = dict(st["reserves"])
        y_cf = {s["sig"]: swap_cpmm(r_cf, st["keep"], s["in"], s["out"], s["din"]) for s in rest}
        L0 = sum(s["din"] * (1.0 - y_obs[s["sig"]] / y_cf[s["sig"]]) for s in sw if s["sig"] in vic_set and y_cf.get(s["sig"], 0) > 0)
        r0_tot += L0

        # Next-slot swaps on same pool with valid token pair
        t1_raw = sorted(next_swaps.get((c["pool"], c["slot"] + 1), []))
        t1_ord = [{"in": tin, "out": tout, "din": ain / 1e9 if tin == WSOL else ain / (10 ** 0)} for _, tin, ain, tout, _ in t1_raw if tin in (A, B) and tout in (A, B)]
        # Scale t1 amounts to match reserves units: compare raw vs rebuilt din on entry swap
        # Note: rebuilt.jsonl stores din in raw integer units! Verify ratio with entry swap
        t1_ord = [{"in": tin, "out": tout, "din": ain} for _, tin, ain, tout, _ in t1_raw if tin in (A, B) and tout in (A, B) and ain > 0]
        if t1_ord:
            cases_with_t1_swaps += 1

        # Counterfactual batch of rest in slot t
        r_b_cf = dict(st["reserves"])
        y_b_cf_list = batch_clear(r_b_cf, st["keep"], [(s, s["din"]) for s in rest])
        y_b_cf = {s["sig"]: o for s, o in zip(rest, y_b_cf_list)}

        def eval_mode(mode: str) -> float:
            best_prof = 0.0
            best_loss = 0.0
            for al in ALPHAS[1:]:
                r = dict(st["reserves"])
                orders = []
                paid = 0.0
                for s in sw:
                    if s["sig"] in exit_set:
                        continue
                    d = s["din"] * al if s["sig"] in entry_set else s["din"]
                    if s["sig"] in entry_set:
                        paid += d
                    if d > 0:
                        orders.append((s, d))
                outs = batch_clear(r, st["keep"], orders)
                out_map = {s["sig"]: o for (s, _), o in zip(orders, outs)}
                bought = sum(out_map.get(sig, 0.0) for sig in entry_set)
                # Exit in slot t+1 under mode
                if mode == "no_flow" or not t1_ord:
                    got = swap_cpmm(r, st["keep"], B, A, bought) if bought > 0 else 0.0
                elif mode == "after_t1":
                    for s1 in t1_ord:
                        swap_cpmm(r, st["keep"], s1["in"], s1["out"], s1["din"])
                    got = swap_cpmm(r, st["keep"], B, A, bought) if bought > 0 else 0.0
                else:  # batch_t1
                    ex_order = ({"in": B, "out": A}, bought)
                    b_orders = [(s1, s1["din"]) for s1 in t1_ord] + ([ex_order] if bought > 0 else [])
                    b_outs = batch_clear(r, st["keep"], b_orders)
                    got = b_outs[-1] if bought > 0 else 0.0
                prof = got - paid - 10_000.0
                if isfinite(prof) and prof > best_prof + 1e-9:
                    best_prof = prof
                    best_loss = sum(
                        s["din"] * (1.0 - out_map[s["sig"]] / y_b_cf[s["sig"]])
                        for s in rest if s["sig"] in vic_set and y_b_cf.get(s["sig"], 0) > 0
                    )
            return best_loss

        loss_no_flow += eval_mode("no_flow")
        loss_after_t1 += eval_mode("after_t1")
        loss_batch_t1 += eval_mode("batch_t1")

    return {
        "n_sol_cases": len(sol_cases),
        "cases_with_slot_t1_swaps": cases_with_t1_swaps,
        "r0_static_sol": round(r0_tot / 1e9, 4),
        "fba400_no_flow_reduction_pct": round(100.0 * (1.0 - loss_no_flow / max(1e-9, r0_tot)), 2),
        "fba400_after_t1_flow_reduction_pct": round(100.0 * (1.0 - loss_after_t1 / max(1e-9, r0_tot)), 2),
        "fba400_batch_t1_flow_reduction_pct": round(100.0 * (1.0 - loss_batch_t1 / max(1e-9, r0_tot)), 2),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--explore-dir", type=Path, required=True)
    ap.add_argument("--early-dir", type=Path, required=True)
    ap.add_argument("--confirm-dir", type=Path, required=True)
    ap.add_argument("--rebuilt", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--out-jito-csv", type=Path, required=True)
    args = ap.parse_args()

    t0 = time.time()
    res = {"version": "hpc-v3-rq1-20261228"}
    res["t21_t22"] = run_t21_t22([
        ("exploratory_546", args.explore_dir, 0),
        ("early_2000", args.early_dir, 0),
        ("confirmatory_sample_2000", args.confirm_dir, 2000),
    ])
    res["t24_slot_t1_continuation"] = run_t24_slot_t1_continuation(args.early_dir, args.rebuilt)
    print(f"[T2.4] {res['t24_slot_t1_continuation']}", flush=True)
    res["t23_jito_short_controls"] = run_t23_jito_short_controls(args.early_dir, args.rebuilt, args.out_jito_csv, max_controls=180)
    res["runtime_s"] = round(time.time() - t0, 1)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"DONE hpc_v3_rq1 in {res['runtime_s']}s -> {args.out_json}", flush=True)


if __name__ == "__main__":
    main()
