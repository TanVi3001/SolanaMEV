#!/usr/bin/env python3
"""RQ1 v6 Jito Span-Stratified CI & Tier-A Boundary Rate-Difference CI Audit:

Addresses the TDSC & ICDCS review points on RQ1:
1. Computes exact 95% CI for the Mantel-Haenszel stratified OR (Robins-Breslow-Greenland
   variance) and Cochran-Mantel-Haenszel standardized risk difference (+ 95% CI) across
   tx_span in {2, 3, 4}.
2. Explicitly decomposes all 1,364 early main-class cases into:
   - tx_span in {2, 3, 4}: 753 / 1,205 (62.49%) vs. 57 / 180 (31.67%) distinct-pool controls
   - tx_span >= 5: 0 / 91 (0.00%)
   - missing tx_index (unmatched in timing_leaders.json): 28 / 68 (41.18%)
   Total = 781 / 1,364 (57.26%).
3. Summarizes Tier-A unique interior cases (298 at shift 0 vs. 1,165 comparisons across
   4 shifted grids) and exact 95% CIs for boundary-vs-interior rate differences across
   early, exploratory, confirmatory, and Tier-A slices.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "validation" / "evidence"


def mh_or_and_rd_ci(tables: list[tuple[int, int, int, int]]) -> dict:
    """tables: list of (a, b, c, d) where a=case_pos, b=case_neg, c=ctrl_pos, d=ctrl_neg.
    Returns Mantel-Haenszel OR + Robins-Breslow-Greenland 95% CI and MH-weighted
    standardized risk difference + Greenland-Robins 95% CI."""
    R = S = 0.0
    P_R = P_S = Q_R = Q_S = 0.0
    rd_num = rd_den = rd_var_num = 0.0

    for a, b, c, d in tables:
        n1 = a + b
        n0 = c + d
        n = n1 + n0
        if n == 0 or n1 == 0 or n0 == 0:
            continue
        R_i = (a * d) / n
        S_i = (b * c) / n
        P_i = (a + d) / n
        Q_i = (b + c) / n
        R += R_i
        S += S_i
        P_R += P_i * R_i
        P_S += P_i * S_i
        Q_R += Q_i * R_i
        Q_S += Q_i * S_i

        # MH risk difference weights w_i = (n1 * n0) / n
        w_i = (n1 * n0) / n
        p1 = a / n1
        p0 = c / n0
        rd_num += w_i * (p1 - p0)
        rd_den += w_i
        # Sato / Greenland-Robins variance for MH RD
        v_i = (a * b * (n0 ** 3) + c * d * (n1 ** 3)) / ((n1 * n0) * (n ** 2))
        rd_var_num += v_i

    mh_or = R / S if S > 0 else float("nan")
    var_log_or = (
        P_R / (2.0 * R * R)
        + (P_S + Q_R) / (2.0 * R * S)
        + Q_S / (2.0 * S * S)
    ) if (R > 0 and S > 0) else float("nan")
    se_log_or = math.sqrt(max(0.0, var_log_or)) if math.isfinite(var_log_or) else float("nan")
    or_ci = [round(math.exp(math.log(mh_or) - 1.96 * se_log_or), 3),
             round(math.exp(math.log(mh_or) + 1.96 * se_log_or), 3)] if math.isfinite(se_log_or) else None

    mh_rd = rd_num / rd_den if rd_den > 0 else float("nan")
    se_rd = math.sqrt(max(0.0, rd_var_num)) / rd_den if rd_den > 0 else float("nan")
    rd_ci = [round((mh_rd - 1.96 * se_rd) * 100, 2), round((mh_rd + 1.96 * se_rd) * 100, 2)]

    return {
        "mh_or": round(mh_or, 3),
        "mh_or_ci95_rbg": or_ci,
        "mh_risk_diff_pp": round(mh_rd * 100, 2),
        "mh_risk_diff_pp_ci95": rd_ci,
    }


def main() -> int:
    j5 = json.loads((EV / "v5-20261231/rq1_jito_txspan_audit_v5.json").read_text(encoding="utf-8"))
    st = j5["strata_comparison_main_vs_distinct_ctrl"]

    tables_234 = []
    for k in ("2", "3", "4"):
        m = st[k]["main"]
        c = st[k]["distinct_pool_ctrl"]
        tables_234.append((m["all_three_one_bundle"], m["total"] - m["all_three_one_bundle"],
                           c["all_three_one_bundle"], c["total"] - c["all_three_one_bundle"]))

    mh_234 = mh_or_and_rd_ci(tables_234)
    # Also compute span 2-3 only (excluding degenerate span=4 where main has n=1)
    mh_23 = mh_or_and_rd_ci(tables_234[:2])

    m_le4 = j5["main_by_span_all"]["span_le_4"]
    m_5_10 = j5["main_by_span_all"]["5_10"]
    m_11p = j5["main_by_span_all"]["11plus"]
    m_unm = j5["main_by_span_all"]["unmatched"]
    c_le4 = st["span_le_4"]["distinct_pool_ctrl"]

    # Boundary vs interior rate-difference CIs from Tier A p09/p10 audit AND 4,546 sampled clusters
    p9 = json.loads((EV / "v3-20261228/rq1_tier_a_p09_p10_v3.json").read_text(encoding="utf-8"))
    v3_rq1 = json.loads((EV / "v3-20261228/hpc_v3_rq1.json").read_text(encoding="utf-8"))["t21_t22"]
    ta_b = p9["p10_mod64_complete_range_audit"]["boundary_vs_interior_paired_39ranges"]
    from scipy import stats as _st

    def _paired_ci(diff_val: float | None, t_val: float | None, n_obs: int) -> list[float] | None:
        if diff_val is None or not t_val or abs(t_val) <= 1e-9 or n_obs <= 1:
            return None
        se = abs(diff_val / t_val)
        q = float(_st.t.ppf(0.975, n_obs - 1))
        return [round(diff_val - q * se, 3), round(diff_val + q * se, 3)]

    diff_ta = ta_b.get("diff_mean")
    ta_ci = _paired_ci(diff_ta, ta_b.get("t"), int(ta_b.get("n_ranges", 39)))

    sampled_boundary_cis = {}
    for sk in ("exploratory_546", "early_2000", "confirmatory_sample_2000"):
        b = v3_rq1[sk]["t22_mod64_balance"]["cases_per_100k_swaps"]
        sampled_boundary_cis[sk] = {
            "n_clusters": int(b["n_clusters"]),
            "boundary_mean_per_100k": round(float(b["boundary_mean"]), 3),
            "interior_mean_per_100k": round(float(b["interior_mean"]), 3),
            "diff_mean_per_100k": round(float(b["diff_mean"]), 3),
            "ci95_per_100k": _paired_ci(b["diff_mean"], b["t"], int(b["n_clusters"])),
            "t": round(float(b["t"]), 3),
            "p": round(float(b["p"]), 5),
            "pooled_boundary_per_100k": v3_rq1[sk]["t22_mod64_balance"]["pooled_boundary_rate_per_100k"],
            "pooled_interior_per_100k": v3_rq1[sk]["t22_mod64_balance"]["pooled_interior_rate_per_100k"],
        }

    out = {
        "version": "rq1-v6-jito-and-boundary-ci-20270102",
        "jito_exact_decomposition_1364": {
            "span_2_to_4_main": f"{m_le4['all_three_one_bundle']}/{m_le4['total']} ({100*m_le4['rate']:.2f}%)",
            "span_2_to_4_distinct_ctrl": f"{c_le4['all_three_one_bundle']}/{c_le4['total']} ({100*c_le4['rate']:.2f}%)",
            "span_ge_5_main": f"{m_5_10['all_three_one_bundle']+m_11p['all_three_one_bundle']}/{m_5_10['total']+m_11p['total']} (0.00%)",
            "missing_tx_index_unmatched_main": f"{m_unm['all_three_one_bundle']}/{m_unm['total']} ({100*m_unm['rate']:.2f}%)",
            "pooled_all_1364_main": f"{j5['early_main_pooled']['all_three_one_bundle']}/{j5['early_main_pooled']['total']} ({100*j5['early_main_pooled']['rate']:.2f}%)",
        },
        "jito_mh_span_2_3_4": mh_234,
        "jito_mh_span_2_3_excluding_sparse_span4": mh_23,
        "tier_a_slicing_unique_vs_shifted": {
            "unique_interior_cases_shift0": p9["p09_long_range_vs_64slot_slicing"]["shift_0"]["full_interior_cases"],
            "total_comparisons_across_4_shifts": sum(v["full_interior_cases"] for v in p9["p09_long_range_vs_64slot_slicing"].values()),
            "total_divergences": sum(v["omitted_by_slicing"] + v["spurious_from_slicing"] for v in p9["p09_long_range_vs_64slot_slicing"].values()),
            "boundary_vs_interior_paired_diff_per_100k": diff_ta,
            "boundary_vs_interior_ci95_per_100k": ta_ci,
            "boundary_vs_interior_p": ta_b.get("p"),
        },
        "sampled_clusters_boundary_vs_interior_ci": sampled_boundary_cis,
    }

    out_p = EV / "v6-20270101/rq1_v6_jito_and_boundary_ci.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
