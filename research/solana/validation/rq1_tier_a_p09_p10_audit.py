#!/usr/bin/env python3
"""P09 + P10 Audit on all 39 complete multi-thousand-slot Tier A ranges (20.61M swaps):
  - P09 (Lemma 1 on longer ranges):
      Compare frozen m3_09_strict_round_trip.py detections on each COMPLETE unbroken
      Tier A range vs. slicing the exact same range into epoch-aligned 64-slot clusters
      (evaluating on the exact same interior slots mod 64 in [8, 55]).
      Also tests shifted 64-slot slicing (shift in {0, 8, 16, 32}).
  - P10 (Alternative mod-64 offsets on complete ranges):
      Evaluate 4 shifted 64-slot interior grids (shift = 0, 8, 16, 32; where shift=32
      places offsets 0..7 and 56..63 dead-center inside the interior) AND an 8-bin
      mod-64 uniformity audit ([0..7], [8..15], ..., [56..63]) across swaps/slot,
      mean log10(fee), and strict-rule cases per 10^5 swaps on unbroken Tier A ranges.

Frozen detector detection/m3_09_strict_round_trip.py is imported read-only and NEVER modified.
"""
from __future__ import annotations

import argparse
import collections as C
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from scipy import stats

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "research" / "solana" / "detection"))
import m3_09_strict_round_trip as m  # noqa: E402

TIER_A_FILES = [
    # dev (22 files)
    ("dev", "1taHElqt_2j8Ljg5Rc_-_T8K1hJ3ZaNcZ", "1019_r-37f91fa4f2189836.parquet"),
    ("dev", "1NSDu3MoyA71k53o9o_z9-rRfR1PGxLZS", "1019_r-6c5bd39914d5c444.parquet"),
    ("dev", "1Xuue1jwPGn_T-LOf8DmqQTaLlOnf9KJP", "1019_r-9223877ee701db5b.parquet"),
    ("dev", "1etGKIEL7s8ikP1x_P12cKO-ZogJF2VsF", "1019_r-d4f4f4b43b5110ba.parquet"),
    ("dev", "1L-69jGjOW2Goq4weJZLE60wOGfpjzuhh", "1020_r-1a881d4974349f03.parquet"),
    ("dev", "1Z2zXL-CBTyUhAQZ0ftt8Ra2Xe4kSQZIE", "1020_r-1ffb12fb9e583f80.parquet"),
    ("dev", "1h7xbFeyoZWIp6SbZtEI5RTe2Ptmv9oWQ", "1023_r-494e3157eada9a6e.parquet"),
    ("dev", "1avkOXdR5a25bjdulmONuBcY5oxZGOrAs", "1023_r-9e4514cce97c0bb2.parquet"),
    ("dev", "1_TSOSJbd5cUDZmrnmfLS08sCQ59HPFcE", "1024_r-fcd4810b938f3326.parquet"),
    ("dev", "1cB7Tf8jxLal9sXp02wG9j8Lk4uy_PpuO", "1036_r-4dd0c527110e2ab9.parquet"),
    ("dev", "1D9Edp97dJarSIyHdEFC_LTfLklCirYkv", "1036_r-b9145ce22b9bacc2.parquet"),
    ("dev", "1YYRuxTqDv5UMKMLOwG14sUzInVN3u1Xu", "1037_r-40e7bb43a9c59601.parquet"),
    ("dev", "1gMiCcuZ5qt2U9yOnKA_zfDUoWAjMRNhK", "1052_r-461717e04418df35.parquet"),
    ("dev", "1sJj-l_-9nx8N-X6301UwRu68W-aL4-Rj", "1052_r-9b77c98245a513ae.parquet"),
    ("dev", "1y2kgscbfreUTyIFCXL84ssIlPX3Z6Uvw", "1053_r-3d77e892db771d76.parquet"),
    ("dev", "1cbeHw6EwwJ1QN9qYiLUBWspkBm5L-BMp", "1053_r-a728fde6a3be75f6.parquet"),
    ("dev", "1nfad44Z7jghuDBfTFHnq3FyZnQRa0c-6", "1063_r-10aaf9c21113128d.parquet"),
    ("dev", "1HUOSWFyTE0fJanEBKbx28hopInxCZv4M", "1063_r-2be24220cf9d9c23.parquet"),
    ("dev", "14cbCPp3CdcsY4y5wjtM9gHUqYnK8eDmv", "1063_r-31fa1f370d226b67.parquet"),
    ("dev", "1kAnHb0L5DlJ1RIOSb8TChXkKERCurt0L", "1064_r-6427119392f24cd9.parquet"),
    ("dev", "1zZGutLrfKGL4czZFq48OpN4hsfBoWJgW", "1064_r-658ced80e13bb3c6.parquet"),
    ("dev", "1Y5EHrGr5zCKZt8w7p-gq3xaSTC2OwMPO", "1064_r-ad498aa4282e12c9.parquet"),
    # holdout (17 files)
    ("holdout", "1gDMoTDrNp84aBV5leBRo_C4Wb8ByYEw2", "1020_r-6509c3cd17488f62.parquet"),
    ("holdout", "1Chlk6RIqXkD78sdZRpG2sDlBGvwnBPGG", "1023_r-6d92fcfd4908a506.parquet"),
    ("holdout", "1poCwrRLwzAm8aVH8_m3yW_Rm4TVhTrJw", "1023_r-9fb1debe39ab5164.parquet"),
    ("holdout", "1VqxG9iEanIZaH2eoYktraVC7fE5Ju-FP", "1024_r-2448ad85e94c6fc8.parquet"),
    ("holdout", "174JD6uWkiSiKHkd_czLyhY9PuL697gdB", "1024_r-46b6f5dc87d2493e.parquet"),
    ("holdout", "1cQu8RVvE-_cC5bA9jEj4V3R4JyOpnELg", "1024_r-4b5ca1cf02a72aa0.parquet"),
    ("holdout", "1Q-mwsWUxIQWjXSEOCFiCipUMepC7EDhe", "1036_r-660aa3eb6529c6d0.parquet"),
    ("holdout", "10CFzIT1rprLQ3N0he92erlana54RxYc9", "1036_r-7197e73bc7401e99.parquet"),
    ("holdout", "1ck69Jped7eEZjKQRwwyRN2E1ldyTKHT4", "1037_r-2752cbd638b87987.parquet"),
    ("holdout", "1IVeHGPttTMf84yELmMoHb--fhEdOEnXG", "1037_r-9041600f417f4fc1.parquet"),
    ("holdout", "1I6sl_udVzJFuE7w5hBGF562ty-EMAIdW", "1037_r-d838169fad6d03ac.parquet"),
    ("holdout", "1NkzalHULDPFLVQJsZDbIw-89YwXWgr-s", "1052_r-21cb77b4ff82547e.parquet"),
    ("holdout", "1SOtonT9gRQlhqiO1p3MlqyikXv2sbtGj", "1052_r-63685b6bf2802df0.parquet"),
    ("holdout", "11IRKrJOmo2bSm2bfLDjK60tq3sliSESR", "1053_r-f27f9e79e1c7b49d.parquet"),
    ("holdout", "1yk4PJXQPh_2ner5HgMVTElFBycYYAJhl", "1053_r-fc2380adb6e1ace9.parquet"),
    ("holdout", "1VqdpTlFUNYXaVNzL0aOf5AAoBClXQgAc", "1063_r-30c3e357f19b17f3.parquet"),
    ("holdout", "1YzOlc3O9kkVcP6CWI6TOle_MRy7QVJcZ", "1064_r-e724558be9787b4d.parquet"),
]


def download_file(file_id: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 1000:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(5):
        r = subprocess.run(
            ["gdrive", "readonly", "download", file_id, "--out", str(dest)],
            capture_output=True, text=True,
        )
        if r.returncode == 0 and dest.exists() and dest.stat().st_size > 1000:
            return
        wait = 10 * (attempt + 1)
        print(f"  [retry {attempt+1}] {dest.name}: {r.stderr.strip()[:120]} (sleep {wait}s)", flush=True)
        time.sleep(wait)
    raise RuntimeError(f"Failed to download {dest.name} ({file_id})")


def load_events(path: Path):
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


def detect_in_events(evs: list) -> set[tuple]:
    by_pool = C.defaultdict(list)
    for e in evs:
        by_pool[e.pool].append(e)
    found = set()
    for p, pe in by_pool.items():
        pe.sort(key=lambda x: (x.slot, x.txi))
        for r in m.round_trips(pe, 8):
            if m.tier(pe, r) == "same_slot_adjacent":
                sl = pe[r.entry[0]].slot
                found.add((p, sl, pe[r.entry[0]].sig, pe[r.exit[-1]].sig))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--delete-after", action="store_true", help="Delete each downloaded parquet after scanning")
    args = ap.parse_args()

    t0 = time.time()
    SHIFTS = (0, 8, 16, 32)

    # P09 counters per shift
    p09 = {
        sh: {
            "clusters_64": 0,
            "full_interior_cases": 0,
            "sliced_interior_cases": 0,
            "omitted_by_slicing": 0,
            "spurious_from_slicing": 0,
            "divergent_examples": [],
        }
        for sh in SHIFTS
    }

    # P10 counters: 8 bins of mod 64 (each 8 slots wide) across complete unbroken ranges
    # Plus per-range paired comparison of shifted 64-slot interior rates
    bin_swaps = np.zeros(8, dtype=np.int64)
    bin_slots = [set() for _ in range(8)]
    bin_logfee_sum = np.zeros(8, dtype=np.float64)
    bin_cases = np.zeros(8, dtype=np.int64)

    range_shift_rates = {sh: [] for sh in SHIFTS}
    range_shift_swaps_per_slot = {sh: [] for sh in SHIFTS}
    range_shift_logfee = {sh: [] for sh in SHIFTS}
    range_bin_rates = [[] for _ in range(8)]  # per-range rate per 100k in each of 8 bins
    range_bnd_vs_int_rate = []  # (bnd_rate, int_rate) per range on complete unbroken detection

    total_swaps = 0
    total_slots = 0
    total_full_cases = 0
    range_lengths = []

    for idx, (split, fid, fname) in enumerate(TIER_A_FILES, 1):
        local_p = args.cache_dir / fname
        download_file(fid, local_p)
        evs, smin, smax = load_events(local_p)
        n_ev = len(evs)
        total_swaps += n_ev
        span = smax - smin + 1
        range_lengths.append(span)

        # Full unbroken detection across the entire multi-thousand-slot range (excluding only outer 8 slots of the range itself)
        full_all = detect_in_events(evs)
        inner_lo, inner_hi = smin + 8, smax - 8
        full_inner = {c for c in full_all if inner_lo <= c[1] <= inner_hi}
        total_full_cases += len(full_inner)

        # Group events by slot for fast slicing & mod-64 stats
        by_slot = C.defaultdict(list)
        r_bin_sw = np.zeros(8, dtype=np.int64)
        r_bin_lf = np.zeros(8, dtype=np.float64)
        r_bin_sl = [set() for _ in range(8)]
        for e in evs:
            if inner_lo <= e.slot <= inner_hi:
                b = (e.slot % 64) // 8
                r_bin_sw[b] += 1
                r_bin_lf[b] += math.log10(max(1, e.fee))
                r_bin_sl[b].add(e.slot)
            by_slot[e.slot].append(e)

        r_bin_ca = np.zeros(8, dtype=np.int64)
        for c in full_inner:
            b = (c[1] % 64) // 8
            r_bin_ca[b] += 1

        bin_swaps += r_bin_sw
        bin_logfee_sum += r_bin_lf
        bin_cases += r_bin_ca
        for b in range(8):
            bin_slots[b].update(r_bin_sl[b])
            if r_bin_sw[b] > 0:
                range_bin_rates[b].append(1e5 * r_bin_ca[b] / r_bin_sw[b])
        total_slots += sum(len(s) for s in r_bin_sl)

        # Boundary (bins 0 & 7: 0..7, 56..63) vs Interior (bins 1..6: 8..55) on COMPLETE unbroken detection
        b_sw = int(r_bin_sw[0] + r_bin_sw[7])
        i_sw = int(r_bin_sw[1:7].sum())
        b_ca = int(r_bin_ca[0] + r_bin_ca[7])
        i_ca = int(r_bin_ca[1:7].sum())
        if b_sw > 0 and i_sw > 0:
            range_bnd_vs_int_rate.append((1e5 * b_ca / b_sw, 1e5 * i_ca / i_sw))

        # P09 + P10: slice range into shifted 64-slot blocks for sh in (0, 8, 16, 32)
        for sh in SHIFTS:
            # Find first complete 64-slot block [origin, origin+63] fully inside [smin, smax]
            first_k = math.ceil((smin - sh) / 64)
            last_k = math.floor((smax - 63 - sh) / 64)
            sh_sw = 0
            sh_lf = 0.0
            sh_sl = 0
            sh_ca = 0
            for k in range(first_k, last_k + 1):
                orig = k * 64 + sh
                c_lo, c_hi = orig, orig + 63
                i_lo, i_hi = orig + 8, orig + 55
                # Must lie inside [inner_lo, inner_hi] so full_all has full preceding context (>=8 slots before orig)
                if orig < inner_lo:
                    continue
                p09[sh]["clusters_64"] += 1
                sub_evs = []
                for sl in range(c_lo, c_hi + 1):
                    lst = by_slot.get(sl)
                    if lst:
                        sub_evs.extend(lst)
                        if i_lo <= sl <= i_hi:
                            sh_sl += 1
                            sh_sw += len(lst)
                            for e in lst:
                                sh_lf += math.log10(max(1, e.fee))
                full_set = {c for c in full_all if i_lo <= c[1] <= i_hi}
                sliced_all = detect_in_events(sub_evs)
                sliced_set = {c for c in sliced_all if i_lo <= c[1] <= i_hi}
                p09[sh]["full_interior_cases"] += len(full_set)
                p09[sh]["sliced_interior_cases"] += len(sliced_set)
                sh_ca += len(full_set)
                om = full_set - sliced_set
                sp = sliced_set - full_set
                p09[sh]["omitted_by_slicing"] += len(om)
                p09[sh]["spurious_from_slicing"] += len(sp)
                for c in list(om)[:3]:
                    if len(p09[sh]["divergent_examples"]) < 10:
                        p09[sh]["divergent_examples"].append({"type": "omitted", "file": fname, "slot": c[1], "pool": c[0][:16]})
                for c in list(sp)[:3]:
                    if len(p09[sh]["divergent_examples"]) < 10:
                        p09[sh]["divergent_examples"].append({"type": "spurious", "file": fname, "slot": c[1], "pool": c[0][:16]})
            if sh_sw > 0 and sh_sl > 0:
                range_shift_rates[sh].append(1e5 * sh_ca / sh_sw)
                range_shift_swaps_per_slot[sh].append(sh_sw / sh_sl)
                range_shift_logfee[sh].append(sh_lf / sh_sw)

        if args.delete_after:
            local_p.unlink(missing_ok=True)
        print(
            f"[{idx:02d}/39] {fname} span={span} sw={n_ev:,} full_inner={len(full_inner)} | "
            f"sh0_full={p09[0]['full_interior_cases']} om={p09[0]['omitted_by_slicing']} sp={p09[0]['spurious_from_slicing']}",
            flush=True,
        )

    # Summarize P09
    p09_summary = {}
    for sh in SHIFTS:
        d = p09[sh]
        tot = max(1, d["full_interior_cases"])
        d["divergence_rate"] = round((d["omitted_by_slicing"] + d["spurious_from_slicing"]) / tot, 6)
        p09_summary[f"shift_{sh}"] = d

    # Summarize P10 8-bin uniformity
    bins_summary = []
    for b in range(8):
        n_sl = len(bin_slots[b])
        sw = int(bin_swaps[b])
        ca = int(bin_cases[b])
        bins_summary.append({
            "bin": f"{b*8}..{b*8+7}",
            "mod64_group": "boundary" if b in (0, 7) else "interior",
            "n_slots": n_sl,
            "swaps": sw,
            "swaps_per_slot": round(sw / max(1, n_sl), 3),
            "mean_log10_fee": round(float(bin_logfee_sum[b] / max(1, sw)), 5),
            "strict_cases": ca,
            "rate_per_100k_swaps": round(1e5 * ca / max(1, sw), 3),
        })

    # Chi-square test of strict cases across 8 mod-64 bins proportional to swap volume
    exp_cases = bin_cases.sum() * (bin_swaps / bin_swaps.sum())
    chi2_cases, p_chi2_cases = stats.chisquare(bin_cases, f_exp=exp_cases)

    # Paired t-test across 39 ranges: boundary (0..7 & 56..63) vs interior (8..55) on unbroken detection
    arr_bi = np.array(range_bnd_vs_int_rate)
    t_bi, p_bi = stats.ttest_1samp(arr_bi[:, 0] - arr_bi[:, 1], 0.0)

    # Paired comparison of shifted 64-slot interior grids (shift 8, 16, 32 vs shift 0) across 39 ranges
    shift_comp = {}
    r0_arr = np.array(range_shift_rates[0])
    s0_arr = np.array(range_shift_swaps_per_slot[0])
    f0_arr = np.array(range_shift_logfee[0])
    for sh in SHIFTS:
        r_arr = np.array(range_shift_rates[sh])
        s_arr = np.array(range_shift_swaps_per_slot[sh])
        f_arr = np.array(range_shift_logfee[sh])
        entry = {
            "n_ranges": int(len(r_arr)),
            "mean_rate_per_100k": round(float(r_arr.mean()), 4),
            "mean_swaps_per_slot": round(float(s_arr.mean()), 3),
            "mean_log10_fee": round(float(f_arr.mean()), 5),
        }
        if sh != 0 and len(r_arr) == len(r0_arr):
            _, p_r = stats.ttest_1samp(r_arr - r0_arr, 0.0)
            _, p_s = stats.ttest_1samp(s_arr - s0_arr, 0.0)
            _, p_f = stats.ttest_1samp(f_arr - f0_arr, 0.0)
            entry["diff_vs_shift0_rate"] = round(float((r_arr - r0_arr).mean()), 4)
            entry["p_vs_shift0_rate"] = round(float(p_r), 5)
            entry["p_vs_shift0_swaps_per_slot"] = round(float(p_s), 5)
            entry["p_vs_shift0_logfee"] = round(float(p_f), 5)
        shift_comp[f"shift_{sh}"] = entry

    out = {
        "version": "rq1-tier-a-p09-p10-v3-20261229",
        "n_ranges": len(TIER_A_FILES),
        "total_swaps": int(total_swaps),
        "total_inner_slots": int(total_slots),
        "median_range_span_slots": float(np.median(range_lengths)),
        "min_max_range_span_slots": [int(min(range_lengths)), int(max(range_lengths))],
        "total_unbroken_inner_cases": int(total_full_cases),
        "p09_long_range_vs_64slot_slicing": p09_summary,
        "p10_mod64_complete_range_audit": {
            "eight_bins_mod64": bins_summary,
            "chi2_cases_proportional_to_swaps": {
                "chi2": round(float(chi2_cases), 4),
                "df": 7,
                "p": round(float(p_chi2_cases), 5),
            },
            "boundary_vs_interior_paired_39ranges": {
                "n_ranges": int(len(arr_bi)),
                "boundary_mean_per_100k": round(float(arr_bi[:, 0].mean()), 4),
                "interior_mean_per_100k": round(float(arr_bi[:, 1].mean()), 4),
                "diff_mean": round(float((arr_bi[:, 0] - arr_bi[:, 1]).mean()), 4),
                "t": round(float(t_bi), 4),
                "p": round(float(p_bi), 5),
                "pooled_boundary_per_100k": round(1e5 * float(bin_cases[0] + bin_cases[7]) / float(bin_swaps[0] + bin_swaps[7]), 4),
                "pooled_interior_per_100k": round(1e5 * float(bin_cases[1:7].sum()) / float(bin_swaps[1:7].sum()), 4),
            },
            "shifted_64slot_grids": shift_comp,
        },
        "runtime_s": round(time.time() - t0, 1),
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("\n=== DONE P09/P10 TIER A AUDIT ===", flush=True)
    print(json.dumps({
        "p09_shift0": p09_summary["shift_0"],
        "p10_chi2": out["p10_mod64_complete_range_audit"]["chi2_cases_proportional_to_swaps"],
        "p10_bnd_vs_int": out["p10_mod64_complete_range_audit"]["boundary_vs_interior_paired_39ranges"],
        "p10_shifts": shift_comp,
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()
