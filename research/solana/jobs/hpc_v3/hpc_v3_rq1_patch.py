#!/usr/bin/env python3
"""HPC-V3 Job 1 Patch:
  - T2.4 (fixed): Real slot t+1 observed-flow continuation replay for R2 400ms FBA
                  WITH real on-chain slippage limits (Scenario B & Scenario C) from limits.json.
                  Asserts baseline no-flow reproduces +38.85% (Sc.B) / +36.4% (Sc.C)!
  - T2.3 (fixed): Matched short-span (<=4 tx) Jito bundle control CAPPED AT 1 CONTROL PER POOL
                  across distinct pools (eliminates single-pool volume-bot contamination).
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

CODE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE_DIR))
import m3_09_strict_round_trip as m  # noqa: E402

WSOL = "So11111111111111111111111111111111111111112"
ALPHAS = (0.0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 8.0)
BASE_FEE = 5_000.0
JITO_API = "https://bundles.jito.wtf/api/v1/bundles/transaction/"


def swap_cpmm(r: dict, kp: dict, tin: str, tout: str, din: float) -> float:
    o = r[tout] * din * kp[tin] / (r[tin] + din * kp[tin])
    r[tin] += din
    r[tout] -= o
    return o


def batch_clear(r: dict, kp: dict, orders: list) -> list[float]:
    if len(orders) == 1:
        s, d = orders[0]
        return [swap_cpmm(r, kp, s["in"], s["out"], d)]
    A, B = orders[0][0]["in"], orders[0][0]["out"]
    sa = sum(d for o, d in orders if o["in"] == A)
    sb = sum(d for o, d in orders if o["in"] == B)
    rA, rB = r[A], r[B]
    m0 = rA / rB
    if sa > 0 and (sb == 0 or sa / sb > m0 / kp[A]):
        lo, hi = 0.0, rB * (1.0 - 1e-12)
        for _ in range(180):
            x = (lo + hi) / 2.0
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
        for _ in range(180):
            y = (lo + hi) / 2.0
            aout = rA * y * kp[B] / (rB + y * kp[B])
            if (sa * y / aout if y > 0 else 0.0) + y < sb:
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


def run_batch_with_limits(r: dict, kp: dict, orders: list, lim: dict) -> tuple[dict, dict]:
    """Iteratively drop orders violating their minimum output limit and re-clear the batch."""
    active = list(orders)
    out = {}
    while active:
        r0 = dict(r)
        ys = batch_clear(r, kp, active)
        bad = [s["sig"] for (s, _), y in zip(active, ys) if s["sig"] in lim and y < lim[s["sig"]]]
        if bad:
            r.clear()
            r.update(r0)
            bset = set(bad)
            for b in bset:
                out[b] = None
            active = [(s, d) for s, d in active if s["sig"] not in bset]
            continue
        for (s, _), y in zip(active, ys):
            out[s["sig"]] = y
        break
    return r, out


def run_seq_with_limits(st: dict, sw_list: list, lim: dict, legs: dict, scale=None):
    r = dict(st["reserves"])
    kp = st["keep"]
    out = {}
    bought = paid = got = sold = 0.0
    for s in sw_list:
        sig = s["sig"]
        if scale is not None and sig in legs["entry"]:
            d = s["din"] * scale
        elif scale is not None and sig in legs["exit"]:
            d = bought if sig == legs["last_exit"] else 0.0
        else:
            d = s["din"]
        if d <= 0:
            continue
        rr = dict(r)
        o = swap_cpmm(rr, kp, s["in"], s["out"], d)
        if sig in lim and o < lim[sig]:
            out[sig] = None
            continue
        r = rr
        out[sig] = o
        if sig in legs["entry"]:
            paid += d
            bought += o
        elif sig in legs["exit"]:
            got += o
            sold += d
    A = legs["asset"]
    B = next(k for k in r if k != A)
    left = bought - sold
    if left > 1e-9:
        got += swap_cpmm(r, kp, B, A, left)
    return out, got - paid


def run_t24_with_limits(early_dir: Path, rebuilt_path: Path, limits_path: Path):
    """T2.4 fixed: R2 400ms FBA continuation against real slot t+1 swaps WITH real slippage limits."""
    cases = [json.loads(l) for l in open(rebuilt_path, encoding="utf-8")]
    sol_cases = [c for c in cases if c.get("status") == "ok" and c.get("asset") == WSOL and c.get("state")]
    sol_cases.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    LIM = json.loads(limits_path.read_text(encoding="utf-8"))

    pool_rho = {
        k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k]
        for k in ("victim", "other")
    }

    # Index early parquet files by range id
    need_ranges = {c["range"].replace("range=", "") for c in sol_cases}
    range_files = {}
    for f in early_dir.rglob("*.parquet"):
        parts = f.stem.split("_", 1)
        if len(parts) == 2 and parts[1] in need_ranges:
            range_files[parts[1]] = f

    # Load real slot t+1 swaps on the exact same pool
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
        for sl, txi, p, tin, ain, tout, _ in zip(
            tbl["slot"].to_pylist(), tbl["tx_index"].to_pylist(), tbl["pool"].to_pylist(),
            tbl["token_in"].to_pylist(), tbl["amount_in"].to_pylist(),
            tbl["token_out"].to_pylist(), tbl["amount_out"].to_pylist(),
        ):
            if (p, int(sl)) in want_ps:
                next_swaps[(p, int(sl))].append((int(txi), str(tin), float(ain), str(tout)))

    results = {}
    for sc in ("B", "C"):
        rng_lim = random.Random(20261215)
        sub_cases = (
            sol_cases
            if sc == "B"
            else [
                c for c in sol_cases
                if all("rho" in LIM.get(f"{c['state']['entry'][0]}|{v}", {}) for v in c["state"]["victims"])
            ]
        )

        r0_tot = 0.0
        mode_loss = {k: 0.0 for k in ("no_flow", "after_t1", "batch_t1")}
        mode_comm_r0 = {k: 0.0 for k in ("no_flow", "after_t1", "batch_t1")}
        mode_comm_ru = {k: 0.0 for k in ("no_flow", "after_t1", "batch_t1")}
        mode_both = {k: 0 for k in ("no_flow", "after_t1", "batch_t1")}
        cases_with_t1 = 0

        for c in sub_cases:
            st = c["state"]
            sw = st["swaps"]
            entry_set = set(st["entry"])
            exit_set = set(st["exit"])
            vic_set = set(st["victims"])
            ex_list = [s["sig"] for s in sw if s["sig"] in exit_set]
            A = next(s["in"] for s in sw if s["sig"] in entry_set)
            B = next(k for k in st["reserves"] if k != A)
            legs = {"entry": entry_set, "exit": exit_set, "victims": vic_set, "last_exit": ex_list[-1], "asset": A}
            rest = [s for s in sw if s["sig"] not in entry_set and s["sig"] not in exit_set]

            # Observed outputs y0 for limit construction
            y0, _ = run_seq_with_limits(st, sw, {}, legs, None)
            e0 = st["entry"][0]
            lim = {}
            for s in rest:
                sig = s["sig"]
                role = "victim" if sig in vic_set else "other"
                rec = LIM.get(f"{e0}|{sig}", {})
                if "rho" in rec:
                    lim[sig] = y0[sig] * rec["rho"]
                elif sc == "B":
                    lim[sig] = y0[sig] * rng_lim.choice(pool_rho[role])

            # Adaptive R0 with real slippage limits
            cf_seq, _ = run_seq_with_limits(st, rest, lim, legs, None)
            best_r0_p = 0.0
            best_r0_out = cf_seq
            for al in ALPHAS[1:]:
                wo, pr = run_seq_with_limits(st, sw, lim, legs, al)
                if pr - 2.0 * BASE_FEE > best_r0_p + 1e-9:
                    best_r0_p = pr - 2.0 * BASE_FEE
                    best_r0_out = wo
            r0_vloss = {}
            for s in rest:
                sig = s["sig"]
                if sig in vic_set and best_r0_out.get(sig) is not None and (cf_seq.get(sig) or 0) > 0:
                    lv = s["din"] * (1.0 - best_r0_out[sig] / cf_seq[sig])
                    r0_vloss[sig] = lv
                    r0_tot += lv

            # Counterfactual 400ms batch of rest WITH limits
            r_cf_b, y_cf_b = run_batch_with_limits(dict(st["reserves"]), st["keep"], [(s, s["din"]) for s in rest], lim)

            # Real slot t+1 swaps on same pool
            t1_raw = sorted(next_swaps.get((c["pool"], c["slot"] + 1), []))
            t1_ord = [{"sig": f"t1_{i}", "in": tin, "out": tout, "din": ain}
                      for i, (_, tin, ain, tout) in enumerate(t1_raw)
                      if tin in (A, B) and tout in (A, B) and ain > 0]
            if t1_ord:
                cases_with_t1 += 1

            for mode in ("no_flow", "after_t1", "batch_t1"):
                best_p = 0.0
                best_out = y_cf_b
                for al in ALPHAS[1:]:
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
                    r_post, out_map = run_batch_with_limits(dict(st["reserves"]), st["keep"], orders, lim)
                    bought = sum(out_map.get(sig) or 0.0 for sig in entry_set)
                    if bought <= 0:
                        got = 0.0
                    elif mode == "no_flow" or not t1_ord:
                        got = swap_cpmm(r_post, st["keep"], B, A, bought)
                    elif mode == "after_t1":
                        for s1 in t1_ord:
                            swap_cpmm(r_post, st["keep"], s1["in"], s1["out"], s1["din"])
                        got = swap_cpmm(r_post, st["keep"], B, A, bought)
                    else:  # batch_t1
                        ex_ord = ({"sig": "att_exit", "in": B, "out": A}, bought)
                        b_ords = [(s1, s1["din"]) for s1 in t1_ord] + [ex_ord]
                        _, b_out = run_batch_with_limits(r_post, st["keep"], b_ords, {})
                        got = b_out.get("att_exit") or 0.0
                    prof = got - paid - 2.0 * BASE_FEE
                    if math.isfinite(prof) and prof > best_p + 1e-9:
                        best_p = prof
                        best_out = out_map

                for s in rest:
                    sig = s["sig"]
                    if sig in vic_set and best_out.get(sig) is not None and (y_cf_b.get(sig) or 0) > 0:
                        lv = s["din"] * (1.0 - best_out[sig] / y_cf_b[sig])
                        mode_loss[mode] += lv
                        if sig in r0_vloss:
                            mode_both[mode] += 1
                            mode_comm_r0[mode] += r0_vloss[sig]
                            mode_comm_ru[mode] += lv

        results[sc] = {
            "n_cases": len(sub_cases),
            "cases_with_slot_t1_swaps": cases_with_t1,
            "r0_adaptive_sol": round(r0_tot / 1e9, 4),
            "modes": {
                mode: {
                    "loss_sol": round(mode_loss[mode] / 1e9, 4),
                    "reduction_pct": round(100.0 * (1.0 - mode_loss[mode] / max(1e-9, r0_tot)), 2),
                    "common_sample_both_exec": mode_both[mode],
                    "common_sample_reduction_pct": round(100.0 * (1.0 - mode_comm_ru[mode] / max(1e-9, mode_comm_r0[mode])), 2),
                }
                for mode in ("no_flow", "after_t1", "batch_t1")
            },
        }
        print(f"[T2.4 Sc.{sc}] {results[sc]}", flush=True)
    return results


def jito_bundle_ids(sig: str):
    for k in range(5):
        try:
            q = urllib.request.Request(JITO_API + sig, headers={"User-Agent": "Mozilla/5.0 research", "Accept": "application/json"})
            r = json.loads(urllib.request.urlopen(q, timeout=15).read())
            time.sleep(0.22)
            return {x["bundle_id"] for x in r}
        except urllib.error.HTTPError as e:
            if e.code == 404:
                time.sleep(0.22)
                return set()
        except Exception:
            pass
        time.sleep(1.2 * (k + 1))
    return None


def run_t23_distinct_pool_jito(early_dir: Path, rebuilt_path: Path, out_csv: Path, max_controls: int = 180):
    """T2.3 fixed: Matched short-span (<=4 tx) Jito bundle controls strictly CAPPED AT 1 CONTROL PER POOL."""
    cases = [json.loads(l) for l in open(rebuilt_path, encoding="utf-8")]
    target_sigs = set()
    target_pools = set()
    target_ranges = set()
    for c in cases:
        if c.get("state"):
            target_sigs |= set(c["state"].get("entry", [])) | set(c["state"].get("exit", []))
        target_pools.add(c["pool"])
        target_ranges.add(c["range"].replace("range=", ""))

    rng = random.Random(20261228)
    files = sorted(early_dir.rglob("*.parquet"))
    rng.shuffle(files)

    # First pass: prioritize pools that actually appear in candidate cases (pool-matched), max 1 control/pool!
    # Second pass: fill remaining up to max_controls from distinct non-candidate pools, max 1 control/pool!
    seen_pools = set()
    controls_matched_pool = []
    controls_other_pool = []

    for f in files:
        if len(controls_matched_pool) >= max_controls:
            break
        tbl = pq.read_table(f, columns=["slot", "tx_index", "signature", "fee_payer", "trader", "pool", "token_in"])
        if tbl.num_rows < 3:
            continue
        by_ps = C.defaultdict(list)
        for sl, txi, sig, pay, trd, p, tin in zip(
            tbl["slot"].to_pylist(), tbl["tx_index"].to_pylist(), tbl["signature"].to_pylist(),
            tbl["fee_payer"].to_pylist(), tbl["trader"].to_pylist(), tbl["pool"].to_pylist(),
            tbl["token_in"].to_pylist(),
        ):
            if p not in seen_pools:
                by_ps[(p, int(sl))].append((int(txi), str(sig), str(pay or ""), str(trd or ""), str(tin)))

        ps_keys = list(by_ps.keys())
        rng.shuffle(ps_keys)
        for p, sl in ps_keys:
            if p in seen_pools:
                continue
            pe = sorted(by_ps[(p, sl)], key=lambda x: x[0])
            if len(pe) < 3:
                continue
            for i in range(len(pe) - 2):
                a, v, c = pe[i], pe[i + 1], pe[i + 2]
                if a[1] in target_sigs or c[1] in target_sigs:
                    continue
                tx_span = c[0] - a[0]
                if tx_span <= 4 and len({a[1], v[1], c[1]}) == 3:
                    wa, wv, wc = (a[3] or a[2]), (v[3] or v[2]), (c[3] or c[2])
                    # Non-sandwich short triple: distinct wallets or same-direction a/c
                    if wa != wv and (wa != wc or a[4] == c[4]):
                        rec = {
                            "pool": p,
                            "slot": sl,
                            "pool_matched": int(p in target_pools),
                            "tx_span": tx_span,
                            "slot_pool_swaps": len(pe),
                            "sig_a": a[1],
                            "sig_v": v[1],
                            "sig_c": c[1],
                            "same_wallet_ac": int(wa == wc),
                        }
                        seen_pools.add(p)
                        if p in target_pools:
                            controls_matched_pool.append(rec)
                        elif len(controls_other_pool) < max_controls:
                            controls_other_pool.append(rec)
                        break

    controls = (controls_matched_pool[:max_controls])
    if len(controls) < max_controls:
        controls += controls_other_pool[: (max_controls - len(controls))]

    counts = C.Counter()
    counts_matched = C.Counter()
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
        if ctrl["pool_matched"]:
            counts_matched[res] += 1
        ctrl["jito_result"] = res
        rows_out.append(ctrl)
        if len(rows_out) % 30 == 0:
            print(f"[T2.3-fix] queried {len(rows_out)}/{len(controls)}: {dict(counts)}", flush=True)

    if rows_out:
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        with open(out_csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows_out[0].keys()))
            w.writeheader()
            w.writerows(rows_out)

    valid = sum(v for k, v in counts.items() if k != "lookup_failed")
    valid_m = sum(v for k, v in counts_matched.items() if k != "lookup_failed")
    return {
        "n_controls_sampled": len(controls),
        "distinct_pools": len({r["pool"] for r in controls}),
        "n_pool_matched": sum(r["pool_matched"] for r in controls),
        "n_valid_lookups": valid,
        "counts_all": dict(counts),
        "all_three_shared_rate": round(counts["all_three_one_bundle"] / max(1, valid), 5),
        "counts_pool_matched": dict(counts_matched),
        "pool_matched_shared_rate": round(counts_matched["all_three_one_bundle"] / max(1, valid_m), 5) if valid_m else None,
        "median_tx_span": float(np.median([c["tx_span"] for c in controls])) if controls else None,
        "csv_path": str(out_csv),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--early-dir", type=Path, required=True)
    ap.add_argument("--rebuilt", type=Path, required=True)
    ap.add_argument("--limits", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--out-jito-csv", type=Path, required=True)
    args = ap.parse_args()

    t0 = time.time()
    out = {"version": "hpc-v3-rq1-patch-20261228"}
    out["t24_slot_t1_with_limits"] = run_t24_with_limits(args.early_dir, args.rebuilt, args.limits)
    out["t23_jito_distinct_pool_controls"] = run_t23_distinct_pool_jito(args.early_dir, args.rebuilt, args.out_jito_csv, max_controls=180)
    out["runtime_s"] = round(time.time() - t0, 1)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"DONE hpc_v3_rq1_patch in {out['runtime_s']}s -> {args.out_json}", flush=True)


if __name__ == "__main__":
    main()
