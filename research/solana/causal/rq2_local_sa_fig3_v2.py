#!/usr/bin/env python3
"""Local RQ2 Audit v2.1 (REV-05/06/11):
1. Sun & Abraham (2021) [28] Interaction-Weighted (IW) staggered event-study estimator
   on the FULL 10,000 confirmatory clusters (103,066 known-BAM turns, 851 leaders),
   with 999 validator-clustered bootstraps (both canonical g-1 and multi-epoch [g-24, g-1]).
2. Per-bin 95% validator-clustered bootstrap CIs for every 6-epoch event-time bin
   (-144..+125) of Callaway-Sant'Anna [27] so Fig. 3 displays full 95% CI bands.
"""

from __future__ import annotations

import argparse
import collections as C
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
from scipy import stats

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "research" / "solana" / "causal"))
import rq2_confirm_analysis as rq2  # noqa: E402


def compute_cs_and_sa(rows: list, first_bam: dict, baseline_mode: str = "pre24_mean"):
    """Compute both Callaway-Sant'Anna (swap-weighted) and Sun-Abraham IW (cohort-share-weighted
    at each relative-time bin) estimators on the same cohort-epoch panel."""
    per = 1e5
    ctrl_num = C.defaultdict(float)
    ctrl_den = C.defaultdict(float)
    coh_num = C.defaultdict(float)
    coh_den = C.defaultdict(float)
    for row in rows:
        l, e, d, sw, ca = row[:5]
        g = first_bam.get(l)
        if g is None:
            ctrl_num[e] += ca
            ctrl_den[e] += sw
        else:
            coh_num[(g, e)] += ca
            coh_den[(g, e)] += sw

    ctrl_rate = {e: ctrl_num[e] / ctrl_den[e] for e in ctrl_den if ctrl_den[e] > 0}
    cohorts = sorted({g for g, _ in coh_den})

    # Per (cohort g, 6-epoch bin kb) cell estimates delta_{g, kb} and weights w_{g, kb}
    cell_num = C.defaultdict(float)
    cell_den = C.defaultdict(float)
    # Cohort total swaps (for cohort-share weighting in Sun-Abraham IW)
    coh_total_w = C.defaultdict(float)
    for (g, e), w in coh_den.items():
        coh_total_w[g] += w

    post_cs_num = post_cs_den = 0.0
    pre_cs_num = pre_cs_den = 0.0

    for g in cohorts:
        es = sorted(e for g2, e in coh_den if g2 == g and e in ctrl_rate)
        pre_es = [e for e in es if e < g]
        if not pre_es:
            continue
        if baseline_mode == "canonical_g_minus_1":
            b_es = [pre_es[-1]]
        else:
            b_es = [e for e in pre_es if g - 24 <= e < g] or [pre_es[-1]]
        base_g = sum(coh_num[(g, e)] for e in b_es) / sum(coh_den[(g, e)] for e in b_es)
        base_c = sum(ctrl_num[e] for e in b_es) / sum(ctrl_den[e] for e in b_es)
        base_diff = base_g - base_c

        for e in es:
            w = coh_den[(g, e)]
            att_ge = (coh_num[(g, e)] / w - ctrl_rate[e]) - base_diff
            kb = ((e - g) // 6) * 6
            cell_num[(g, kb)] += att_ge * w
            cell_den[(g, kb)] += w
            if e >= g:
                post_cs_num += att_ge * w
                post_cs_den += w
            else:
                pre_cs_num += att_ge * w
                pre_cs_den += w

    # Group cells by relative-time bin kb
    by_bin = C.defaultdict(list)
    for (g, kb), w in cell_den.items():
        if w > 0:
            by_bin[kb].append((g, cell_num[(g, kb)] / w, w, coh_total_w[g]))

    cs_bins = {}
    sa_bins = {}
    sa_post_vals = []
    sa_pre_vals = []
    for kb, items in sorted(by_bin.items()):
        # CS bin: swap-weighted within bin
        w_sum = sum(w for _, _, w, _ in items)
        cs_val = (sum(att * w for _, att, w, _ in items) / w_sum) * per
        cs_bins[kb] = cs_val
        # Sun & Abraham IW bin: weighted by cohort sample share Pr(G=g | G in bin kb)
        cw_sum = sum(cw for _, _, _, cw in items)
        sa_val = (sum(att * cw for _, att, _, cw in items) / cw_sum) * per
        sa_bins[kb] = sa_val
        if kb >= 0:
            sa_post_vals.append(sa_val)
        elif -24 <= kb < 0:
            sa_pre_vals.append(sa_val)

    cs_post = (post_cs_num / post_cs_den) * per if post_cs_den > 0 else None
    sa_post_iw = float(np.mean(sa_post_vals)) if sa_post_vals else None
    sa_pre24_iw = float(np.mean(sa_pre_vals)) if sa_pre_vals else None
    return cs_post, cs_bins, sa_post_iw, sa_pre24_iw, sa_bins


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute Sun-Abraham IW & Callaway-Sant'Anna 95% bootstrap CIs for Fig. 3.")
    ap.add_argument("--panel", type=Path, default=REPO / "research/solana/data/rq2c/panel_confirm.csv", help="Path to confirmatory turn panel CSV (panel_confirm.csv)")
    ap.add_argument("--bam", type=Path, default=REPO / "research/solana/data/rq2c/leader_epoch_bam_rq2c.csv.gz", help="Path to leader_epoch_bam_rq2c.csv.gz")
    ap.add_argument("--out", type=Path, default=REPO / "research/solana/validation/evidence/wave2-v2-20261227/rq2_sa_fig3_ci_v2.json", help="Output JSON path")
    ap.add_argument("--n-boot", type=int, default=999, help="Validator-clustered bootstrap replicates (default: 999)")
    args = ap.parse_args()

    t0 = time.time()
    panel_path = args.panel
    bam_path = args.bam
    out_path = args.out
    if not panel_path.exists() or not bam_path.exists():
        raise FileNotFoundError(
            f"Missing confirmatory panel inputs ({panel_path}, {bam_path}). "
            "Pass --panel and --bam pointing to panel_confirm.csv and leader_epoch_bam_rq2c.csv.gz."
        )

    st, b0, first_bam = rq2.load_bam(str(bam_path))
    rows, _ = rq2.build([str(panel_path)], st, b0)
    by_leader = C.defaultdict(list)
    for row in rows:
        by_leader[row[0]].append(row)
    leaders = sorted(by_leader.keys())

    N_BOOT = args.n_boot
    res = {"n_boot": N_BOOT, "leaders": len(leaders), "turns": len(rows), "modes": {}}

    for mode in ("pre24_mean", "canonical_g_minus_1"):
        cs_post, cs_bins, sa_post, sa_pre24, sa_bins = compute_cs_and_sa(rows, first_bam, mode)
        rng = random.Random(20261227)
        boot_cs_post = []
        boot_sa_post = []
        boot_sa_pre = []
        boot_cs_bins = C.defaultdict(list)
        boot_sa_bins = C.defaultdict(list)

        for _ in range(N_BOOT):
            draw_l = rng.choices(leaders, k=len(leaders))
            s_rows = []
            s_first = {}
            for idx_l, l in enumerate(draw_l):
                ln = f"{l}#{idx_l}"
                if l in first_bam:
                    s_first[ln] = first_bam[l]
                for r_item in by_leader[l]:
                    s_rows.append((ln, r_item[1], r_item[2], r_item[3], r_item[4]))
            b_csp, b_csb, b_sap, b_sapr, b_sab = compute_cs_and_sa(s_rows, s_first, mode)
            if b_csp is not None:
                boot_cs_post.append(b_csp)
            if b_sap is not None:
                boot_sa_post.append(b_sap)
            if b_sapr is not None:
                boot_sa_pre.append(b_sapr)
            for kb, v in b_csb.items():
                boot_cs_bins[kb].append(v)
            for kb, v in b_sab.items():
                boot_sa_bins[kb].append(v)

        def summ_ci(pt, arr):
            a = sorted(arr)
            se = float(np.std(a, ddof=1))
            pv = float(2 * stats.norm.sf(abs(pt / se))) if se > 0 else 1.0
            return {
                "est": round(pt, 4),
                "se": round(se, 4),
                "ci95": [round(a[int(0.025 * len(a))], 4), round(a[int(0.975 * len(a)) - 1], 4)],
                "p": round(pv, 4),
            }

        cs_bin_ci = {}
        sa_bin_ci = {}
        for kb in sorted(cs_bins.keys()):
            key = f"{kb}..{kb+5}"
            arr = sorted(boot_cs_bins[kb])
            cs_bin_ci[key] = {
                "est": round(cs_bins[kb], 3),
                "ci95": [round(arr[int(0.025 * len(arr))], 3), round(arr[int(0.975 * len(arr)) - 1], 3)],
            }
            arr2 = sorted(boot_sa_bins[kb])
            sa_bin_ci[key] = {
                "est": round(sa_bins[kb], 3),
                "ci95": [round(arr2[int(0.025 * len(arr2))], 3), round(arr2[int(0.975 * len(arr2)) - 1], 3)],
            }

        res["modes"][mode] = {
            "cs_post_att_per_100k": summ_ci(cs_post, boot_cs_post),
            "sun_abraham_iw_post_att_per_100k": summ_ci(sa_post, boot_sa_post),
            "sun_abraham_iw_pre24_mean_per_100k": summ_ci(sa_pre24, boot_sa_pre),
            "cs_event_time_bins_ci95": cs_bin_ci,
            "sa_event_time_bins_ci95": sa_bin_ci,
        }
        print(f"[{mode}] CS post: {res['modes'][mode]['cs_post_att_per_100k']}", flush=True)
        print(f"[{mode}] SA IW post: {res['modes'][mode]['sun_abraham_iw_post_att_per_100k']}", flush=True)

    res["runtime_s"] = round(time.time() - t0, 1)
    out_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {out_path} in {res['runtime_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
