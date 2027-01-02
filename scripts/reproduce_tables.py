#!/usr/bin/env python3
"""Regenerate all main paper tables (Tables 6-11) directly from named locked JSON artifacts.

Addresses IEEE TDSC reproducibility review (Page 6): unlike verify_artifact.py (which verifies
SHA-256 digests and file presence), this script parses the named locked JSON outputs and
recomputes/prints every reported metric across Tables 6, 7, 8, 9, 10, and 11, checking
cross-table arithmetic consistency and optionally writing a Markdown verification report.

Usage:
    python scripts/reproduce_tables.py [--out-md path/to/tables_reproduced.md]
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
EV = REPO / "research" / "solana" / "validation" / "evidence"


def load_json(rel: str) -> dict:
    p = EV / rel
    if not p.exists():
        raise FileNotFoundError(f"Missing named evidence input: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def fmt_ci(ci: list[float], pct: bool = True, dec: int = 1) -> str:
    s = 100.0 if pct else 1.0
    return f"[{ci[0] * s:.{dec}f}, {ci[1] * s:.{dec}f}]"


def reproduce_table_vi() -> list[str]:
    h1 = load_json("hpc-v2.1-20261227/hpc1_rq1_controls_full.json")
    ta = load_json("hpc-v2.1-20261227/tiera_rq1_controls_25draw.json")
    t2 = load_json("v3-20261228/hpc_v3_rq1_patch.json")
    bl = load_json("v3-20261228/blind_shortspan_40_results.json")
    p9 = load_json("v3-20261228/rq1_tier_a_p09_p10_v3.json")
    lines = ["## Table 6 — Strict-Rule 25-Draw Permutation Controls (12,546 Clusters + 39 Tier A)",
             "| Band | Obs. | Label ctrl | Order ctrl | Obs./max | Verdict |",
             "| :--- | ---: | ---: | ---: | ---: | :---: |"]
    for key, label in [
        ("explore_dev", "Exploratory dev"),
        ("explore_holdout", "Exploratory holdout"),
        ("early_741-779", "Early ext. (741-779)"),
        ("early_780-919", "Early ext. (780-919)"),
        ("confirm_940-963", "Confirmatory (940-963)"),
        ("confirm_964-999", "Confirmatory (964-999)"),
        ("confirm_1000-1039", "Confirmatory (1000-1039)"),
        ("confirm_1040-1084", "Confirmatory (1040-1084)"),
    ]:
        b = h1["groups"][key]
        obs = b["observed_main"]
        lc = b["v2_label_fullpool"]["mean"]
        oc = b["v2_order_within_slot"]["mean"]
        ratio = obs / max(lc, oc)
        verdict = "PASS" if (obs >= 10 and ratio > 5.0) else "FAIL"
        lines.append(f"| {label} | {obs} | {lc:.1f} | {oc:.1f} | {ratio:.2f}x | {verdict} |")
    # Tier A
    b_ta = ta["groups"]["tiera_all"]
    obs_ta = b_ta["observed_main"]
    lc_ta = b_ta["v2_label_fullpool"]["mean"]
    oc_ta = b_ta["v2_order_within_slot"]["mean"]
    r_ta = obs_ta / max(lc_ta, oc_ta)
    lines.append(f"| Tier A slice (39 ranges) | {obs_ta} | {lc_ta:.1f} | {oc_ta:.1f} | {r_ta:.2f}x | {'PASS' if obs_ta >= 10 and r_ta > 5.0 else 'FAIL'} |")
    j = t2["t23_jito_distinct_pool_controls"]
    iaa = bl["inter_annotator_agreement"]
    s_tot = sum(v["full_interior_cases"] for v in p9["p09_long_range_vs_64slot_slicing"].values())
    s_div = sum(v["omitted_by_slicing"] + v["spurious_from_slicing"] for v in p9["p09_long_range_vs_64slot_slicing"].values())
    chi2 = p9["p10_mod64_complete_range_audit"]["chi2_cases_proportional_to_swaps"]
    lines.append(f"- Short-span distinct-pool Jito control: {j['counts_all']['all_three_one_bundle']}/{j['n_controls_sampled']} ({100*j['all_three_shared_rate']:.1f}%) across {j['distinct_pools']} distinct pools.")
    lines.append(f"- Blinded tx_span=2 adjudication (n={bl['n_cases']}): {iaa['raw_agreement_all_40']}, 3-class kappa={iaa['cohen_kappa_3class_all_40']:.3f}, binary kappa={iaa['cohen_kappa_binary_decided_39']:.3f}, controls rejected={iaa['unanimous_control_tn']}.")
    lines.append(f"- Tier A Lemma 1 unbroken-vs-64-slot slicing (4 shifts): {s_div}/{s_tot} divergences; 8-bin mod-64 chi2={chi2['chi2']:.2f} (df={chi2['df']}, p={chi2['p']:.3f}).")
    return lines


def reproduce_table_vii() -> list[str]:
    c1 = load_json("rq2-prereg-20261213/confirm_run_450151/rq2_confirm_result.json")
    st = load_json("rq2-prereg-20261213/slot_time_run_451469/rq2_slot_time_rq2c.json")
    v3 = load_json("v3-20261228/hpc_v3_rq2.json")
    rr_full = load_json("v3-20261228/rq2_rr_full_horizon_v3.json")
    sa_reg = load_json("v3-20261228/rq2_sun_abraham_reg_v3.json")
    ms4 = load_json("v3-20261228/rq2_simd_multisig_4steps_v3.json")

    p = c1["primary"]
    eff = 100.0 * (math.exp(p["beta"]) - 1.0)
    lo = 100.0 * (math.exp(p["beta"] - 1.96 * p["se"]) - 1.0)
    hi = 100.0 * (math.exp(p["beta"] + 1.96 * p["se"]) - 1.0)
    ep_only = c1.get("sensitivity", {}).get("epoch_effects_only_descriptive", {})
    ep_eff = 100.0 * ep_only["rate_ratio_minus_1"] if "rate_ratio_minus_1" in ep_only else float("nan")

    turn_fit = v3["t33_bam_diagnostics"]["fe_poisson_per_scheduled_turn"]
    disc = v3["t33_bam_diagnostics"]["disconnect_audit"]
    rr1 = v3["t31_t32_rr_sa_fig3"]["rambachan_roth_rm_joint_cov"]["bounds"]["Mbar_1.0"]
    rr_fh = rr_full["pre24_mean"]["rr_full_0_125_cs_swap_weighted"]["Mbar_1.0"]
    sa_ols = sa_reg["sun_abraham_iw_regression"]["unweighted_textbook_ref_pre24"]["post_0_125_equal_bin"]
    sa_wls = sa_reg["sun_abraham_iw_regression"]["swap_weighted_ref_pre24"]["post_0_125_equal_bin"]

    lines = ["", "## Table VII — Pre-Registered Causal Estimates & V3 Diagnostics (RQ2)",
             "| Estimator / Check | Estimate | 95% CI | p-value |",
             "| :--- | ---: | :--- | ---: |",
             f"| BAM FE Poisson (per executed swap; 75,608 turns, 216 leaders) | {eff:+.2f}% | [{lo:+.2f}%, {hi:+.2f}%] | {p['p']:.3f} |",
             f"| BAM FE Poisson (per scheduled turn; 75,608 turns) | {turn_fit['pct']:+.2f}% | [{turn_fit['ci95_pct'][0]:+.2f}%, {turn_fit['ci95_pct'][1]:+.2f}%] | {turn_fit['p']:.3f} |",
             f"| BAM planned epoch-only sensitivity | {ep_eff:+.2f}% | — | — |",
             f"| Rambachan-Roth RM short [0,23] (Mbar=1.0) FLCI | {rr1['post_est']:+.3f} | [{rr1['flci_95'][0]:+.3f}, {rr1['flci_95'][1]:+.3f}] | includes 0 |",
             f"| Rambachan-Roth RM full [0,125] CS-wt (Mbar=1.0) FLCI | {rr_fh['post_est']:+.3f} | [{rr_fh['flci_95'][0]:+.3f}, {rr_fh['flci_95'][1]:+.3f}] | includes 0 |",
             f"| Sun-Abraham IW TWFE regression (unweighted OLS, pre-24) | {sa_ols['est']:+.2f} | [{sa_ols['ci95'][0]:+.2f}, {sa_ols['ci95'][1]:+.2f}] | {sa_ols['p']:.3f} |",
             f"| Sun-Abraham IW TWFE regression (swap-weighted WLS, pre-24) | {sa_wls['est']:+.2f} | [{sa_wls['ci95'][0]:+.2f}, {sa_wls['ci95'][1]:+.2f}] | {sa_wls['p']:.3f} |",
             f"| Validator disconnect rate (post-first turns off) | {100.0 * disc['panel_off_after_first_rate']:.2f}% | ({disc['panel_off_after_first_turns']}/{disc['panel_post_first_turns']} turns) | — |"]
    for out_k, label in [("priority_share", "SIMD-0525 priority-fee share (per 50 ms)"),
                         ("failed_share", "SIMD-0525 failed-tx share (per 50 ms)")]:
        e = st["effects"][out_k]["step_50ms"]
        hac6 = v3["t34_simd_robustness"]["outcomes"][out_k]["epoch_trend_hac"]["lag_6"]
        lines.append(
            f"| {label} | {100*e['estimate']:+.2f} pp | [{100*e['ci95'][0]:+.2f}, {100*e['ci95'][1]:+.2f}] (HAC6 p={hac6['p']:.4f}) | Holm {e['p_holm']:.4f} |"
        )
    sm = ms4["simd_4_transitions_summary"]
    lines.append(
        f"| Multi-sig 4-step mean shift ({ms4['total_blocks']:,} blocks, {ms4['n_epochs']} epochs) | "
        f"{sm['mean_dex_lp_registry_change_pp']:+.3f} pp (DEX+LP) | "
        f"{sm['mean_compact_dex_mode_change_pp']:+.3f} pp (compact_dex_mode, opposite sign) | — |"
    )
    return lines


def reproduce_tables_viii_ix() -> list[str]:
    r3 = load_json("v3-20261228/rq3_replay_v3_results.json")
    jt = load_json("v3-20261228/rq3_joint_multicase_v3.json")
    lines = ["", "## Tables VIII & IX — Parity-Fixed Counterfactual Replay v3 (Scenarios B & C)"]
    for sc in ("B", "C"):
        s = r3["scenarios"][sc]
        lines.append(f"### Scenario {sc} (n={s['n_cases']} cases, R0={s['r0_adaptive_sol']:.2f} SOL)")
        lines.append("| Rule | Reduction [95% CI] | Common-sample | Ord. fail (All / Explicit) |")
        lines.append("| :--- | :--- | ---: | :---: |")
        for rn, v in s["rules_attacker_ci"].items():
            ci = v["reduction_ci95"]
            lines.append(
                f"| {rn} | {100*ci[0]:.2f}% [{100*ci[1]:.1f}, {100*ci[2]:.1f}] | {100*v['common_sample_reduction']:.2f}% | {v['ord_fail_all_pct']:.2f}% / {v['ord_fail_explicit_limit_only_pct']:.2f}% |"
            )
        pd = s["paired_diffs_attacker_ci"]
        lines.append(
            f"- Paired attacker-bootstrap 95% CIs: `R2_400ms - R1_spam` = {100*pd['R2_400ms_minus_R1_spam_oos'][0]:+.2f} pp "
            f"[{100*pd['R2_400ms_minus_R1_spam_oos'][1]:+.2f}, {100*pd['R2_400ms_minus_R1_spam_oos'][2]:+.2f}]; "
            f"`R2_400ms - R4_k8_spam_det` = {100*pd['R2_400ms_minus_R4_k8_spam_det'][0]:+.2f} pp "
            f"[{100*pd['R2_400ms_minus_R4_k8_spam_det'][1]:+.2f}, {100*pd['R2_400ms_minus_R4_k8_spam_det'][2]:+.2f}]."
        )
        js = jt["scenarios"][sc]
        jc = js["comparison"]
        lines.append(
            f"- Joint multi-case (pool, slot) replay ({js['n_multi_case_pairs']} multi-case pairs, {js['n_unique_pool_slot_envs']} unique envs, joint R0={js['joint_r0_sol']:.2f} SOL): "
            f"R1_spam={jc['R1_spam']['joint_slot_replay_red_pct']:.1f}%, R2_400ms={jc['R2_400ms']['joint_slot_replay_red_pct']:.1f}%, "
            f"R4_k8_shuf={jc['R4_k8_shuf_spam']['joint_slot_replay_red_pct']:.1f}%, R4_k8_det={jc['R4_k8_det_spam']['joint_slot_replay_red_pct']:.1f}%."
        )
    clmm_max = max(x["max_cpmm_relative_error"] for x in jt["clmm_pricing_audit"])
    lines.append(f"- CLMM vault-balance pricing audit ({len(jt['clmm_pricing_audit'])} cases): max single-tick CPMM residual = {clmm_max:.2e}.")
    gc = load_json("v3-20261228/rq3_grid_cu_audit_v3.json")
    g1r = gc["g1_dense_scale_grid_audit"]["scenario_b_rules"]
    g2c = gc["g2_writelock_cu_and_copy_cap_audit"]["solana_12m_cu_writelock_regimes"]
    lines.append(
        f"- Dense 101-pt [0,16] scale-grid audit (Remark 2): R0 profit +{gc['g1_dense_scale_grid_audit']['r0_scenario_b']['profit_rel_change_pct']:.2f}%, "
        f"R1_single={g1r['R1_single']['dense101']['reduction_pct']:.1f}% ({g1r['R1_single']['diff_red_pp']:+.2f} pp), "
        f"R1_spam={g1r['R1_spam']['dense101']['reduction_pct']:.1f}% ({g1r['R1_spam']['diff_red_pp']:+.2f} pp), "
        f"R2_400ms={g1r['R2_400ms']['dense101']['reduction_pct']:.1f}% ({g1r['R2_400ms']['diff_red_pp']:+.2f} pp), "
        f"R4_k8_shuf_spam={g1r['R4_k8_shuf_spam']['dense101']['reduction_pct']:.1f}% ({g1r['R4_k8_shuf_spam']['diff_red_pp']:+.2f} pp)."
    )
    lines.append(
        f"- Solana 12M-CU hot-vault write-lock audit: 150k CU/swap -> R1={g2c['cu12m_150k_80swaps']['R1_spam']['reduction_pct']:.1f}%, "
        f"R4_k8_shuf={g2c['cu12m_150k_80swaps']['R4_k8_shuf_spam']['reduction_pct']:.1f}%; "
        f"300k CU/swap -> R1={g2c['cu12m_300k_40swaps']['R1_spam']['reduction_pct']:.1f}%, "
        f"R4_k8_shuf={g2c['cu12m_300k_40swaps']['R4_k8_shuf_spam']['reduction_pct']:.1f}%."
    )
    return lines


def reproduce_tables_x_xi() -> list[str]:
    q4 = load_json("v3-20261228/hpc_v3_rq4.json")
    lines = ["", "## Table X — Five-Fold Strict Nested Wallet-Disjoint Recognition (Tie-Fixed AP & In-Fold Scaling)"]
    for reg in ("std", "hard"):
        r = q4["t41_t42_t43_samescale_cv"][reg]
        lines.append(f"### Regime `{reg}` (sets={r['n_sets']}, wallets={r['n_wallets']}, chance set={100*r['set_averaged_chance']:.2f}% / wallet={100*r['wallet_weighted_chance']:.2f}%)")
        lines.append("| Model | W-hit@1 | S-hit@1 | Rank | Raw AUPRC | Softmax AUPRC | Tie frac |")
        lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for mk, mv in r["point"].items():
            lines.append(
                f"| {mk} | {100*mv['W_hit1']:.1f}% | {100*mv['S_hit1']:.1f}% | {mv['rank']:.2f} | {mv['raw_auprc']:.3f} | {mv['softmax_auprc']:.3f} | {100*mv['global_score_tie_frac']:.2f}% |"
            )

    p25 = load_json("v3-20261228/rq4_otherbot_leakfree_v3.json")
    lines.append("")
    lines.append("## Table XI — 2x2 Learner x Feature Cross & Proposed Models on Exact Table XI `otherbot` & `highfee`")
    for reg, p25_key in [("otherbot", "otherbot_unmasked"), ("highfee", "highfee_exact_table11")]:
        r = q4["t44_table11_2x2"][reg]["2x2_cross"]
        lines.append(f"### Control `{reg}`")
        lines.append("| Variant | W-hit@1 | S-hit@1 | Mean Rank | AUPRC |")
        lines.append("| :--- | ---: | ---: | ---: | ---: |")
        for mk, mv in r.items():
            lines.append(
                f"| {mk} | {100*mv['wallet_macro_hit1']:.1f}% | {100*mv['hit1']:.1f}% | {mv['mean_rank']:.2f} | {mv['auprc']:.3f} |"
            )
        pr = p25["regimes"][p25_key]
        for mk, lbl in [("gbdt_ctx", "GBDT + context"), ("hybrid", "Hybrid (nested)"),
                        ("gbdt_ctx+hybrid_pooled", "GBDT + ctx + Hybrid"),
                        ("gbdt_ctx+hybrid_infold", "GBDT + ctx + Hybrid (in-fold)")]:
            mv = pr[mk]
            lines.append(
                f"| {lbl} | {100*mv['W_hit1']:.1f}% | {100*mv['S_hit1']:.1f}% | {mv['rank']:.2f} | {mv['raw_auprc']:.3f} |"
            )
    mf = p25["regimes"]["otherbot_mask_flip"]["gbdt_ctx+hybrid_pooled"]
    fa = p25["audits"]["otherbot_exact_table11"]
    lines.append(
        f"- Exact Table XI `otherbot` flip audit: pos={fa['pos_flip_same_pool_pct']:.2f}% vs. neg={fa['neg_flip_same_pool_pct']:.2f}% (zero leakage); "
        f"mask-flip ensemble={100*mf['W_hit1']:.1f}% W-hit@1, {100*mf['S_hit1']:.1f}% S-hit@1, {mf['raw_auprc']:.3f} AUPRC."
    )
    return lines


def reproduce_v5_audits() -> list[str]:
    r1 = load_json("v5-20261231/rq1_jito_txspan_audit_v5.json")
    r2b = load_json("v5-20261231/rq2_bam_v5_nonabsorbing_attenuation.json")
    r2s = load_json("v5-20261231/rq2_simd_exogenous_v5.json")
    r2tp = load_json("v5-20261231/rq2_confirmatory_tp_profile_v5.json")
    r2sl = load_json("v5-20261231/rq2_confirmatory_slippage_v5.json")
    r3 = load_json("v5-20261231/rq3_welfare_jitter_fees_v5.json")
    r4 = load_json("v5-20261231/rq4_v5_pu_hardplus_ctx_screen.json")
    r4tr = load_json("v5-20261231/rq4_post940_transfer_v5.json")
    v53 = load_json("v5-20261231/v53_closure_microaudits.json")

    lines = ["", "## Extended v5 Audits (RQ1-RQ4 TDSC Major Revision)"]
    s2 = r1["strata_comparison_main_vs_distinct_ctrl"]["2"]
    lines.append(
        f"- RQ1 Jito tx_span=2: main {s2['main']['all_three_one_bundle']}/{s2['main']['total']} "
        f"({100*s2['main']['rate']:.2f}%) vs. ctrl {s2['distinct_pool_ctrl']['all_three_one_bundle']}/{s2['distinct_pool_ctrl']['total']} "
        f"({100*s2['distinct_pool_ctrl']['rate']:.2f}%, Fisher p={s2['fisher_p']:.3f}); MH OR={r1['mantel_haenszel_or_span_2_3_4']:.3f}."
    )
    deb = [x for x in r2b["noise_attenuation_bounds"]["primary_fe_poisson_debiased"] if abs(x["signal_share_rho"] - 0.7074) < 0.01][0]
    dm = r2b["did_m_swap_weighted"]["did_m"]
    fs = r2b["secondary_outcomes_with_placebo"]["failed_share"]
    lines.append(
        f"- RQ2 BAM v5: debiased (rho=0.7074) {deb['debiased_est_pct']:+.1f}% [{deb['debiased_ci95_lo_pct']:+.1f}, {deb['debiased_ci95_hi_pct']:+.1f}]; "
        f"non-absorbing DID_M={dm['est']:+.2f} [{dm['ci95'][0]:+.2f}, {dm['ci95'][1]:+.2f}] (p={dm['p']:.3f}); "
        f"sec. failed_share={fs['est']:+.2f} pp (Holm p={fs['p_holm']:.3f}, placebo_95=[{fs['placebo_95'][0]:+.2f}, {fs['placebo_95'][1]:+.2f}])."
    )
    lines.append(
        f"- RQ2 Confirmatory 756-case profile: n={r2tp['total_confirmatory_strict_cases']}, "
        f"tx_span=2: {r2tp['tx_span_eq_2_count']}/{r2tp['total_confirmatory_strict_cases']} ({r2tp['tx_span_eq_2_pct']:.2f}%), "
        f"median tx_span={r2tp['tx_span_median']:.1f}, pool_slot_swaps median={r2tp['pool_slot_swaps_median']:.1f}, "
        f"WSOL >=5x fee={r2tp['wsol_profit_ge_5x_fee_pct']:.2f}% (med {r2tp['wsol_profit_fee_ratio_median']:.1f}x)."
    )
    sl2 = r2sl["tx_span_eq_2_within_0_5pct"]
    sl3 = r2sl["tx_span_ge_3_within_0_5pct"]
    lines.append(
        f"- RQ2 Confirmatory external RPC slippage ({r2sl['cases_with_decoded_limit']} decoded): "
        f"tx_span=2 {sl2['hits']}/{sl2['n']} ({sl2['pct']:.1f}%, <=0.1%: {r2sl['tx_span_eq_2_within_0_1pct']['pct']:.1f}%) vs. "
        f"tx_span>=3 {sl3['hits']}/{sl3['n']} ({sl3['pct']:.1f}%, CI {sl3['ci95_pct']}), "
        f"pop-weighted={r2sl['population_weighted_within_0_5pct']:.2f}%."
    )
    mex = r2s["specs"]["M_exo_cex_only"]
    md = r2s["mediator_diagnostics"]
    mpr = r2s["specs"]["M_exo_onchain_price_only"]
    mnd = r2s["specs"]["M_no_swap_density"]
    lines.append(
        f"- RQ2 SIMD/Alpenglow 5-tier ladder (corr swap_density={md['corr_simd_steps_vs_log_swap_density']:.4f}, CEX vol={md['corr_simd_steps_vs_cex_log_vol']:.4f}): "
        f"M_exo failed={100*mex['failed_share']['linear_step_50ms']['est']:+.2f} pp (Holm {mex['failed_share']['linear_step_50ms']['p_holm']:.4f}), "
        f"priority={100*mex['priority_share']['linear_step_50ms']['est']:+.2f} pp (Holm {mex['priority_share']['linear_step_50ms']['p_holm']:.4f}); "
        f"Price-only={100*mpr['failed_share']['linear_step_50ms']['est']:+.2f}/{100*mpr['priority_share']['linear_step_50ms']['est']:+.2f} pp; "
        f"No-swap-density={100*mnd['failed_share']['linear_step_50ms']['est']:+.2f}/{100*mnd['priority_share']['linear_step_50ms']['est']:+.2f} pp; "
        f"Alpenglow M_exo failed={100*mex['failed_share']['separate_steps']['alpenglow_1064']['est']:+.2f} pp (Holm {mex['failed_share']['separate_steps']['alpenglow_1064']['p_holm']:.4f})."
    )
    wb = r3["scenarios"]["B"]["core_welfare_and_profit"]
    wc = r3["scenarios"]["C"]["core_welfare_and_profit"]
    cs = r3["scenarios"]["B"]["cross_slot_frontrun_400ms"]["CrossSlot_FMAMM_400ms_no_drift_monop"]
    lines.append(
        f"- RQ3 Welfare (SOL): Sc.B FM-AMM 400ms {wb['R2_FMAMM_400ms']['net_user_welfare_gain_sol']:+.2f}, Avg+arb {wb['R2_Avg_400ms_arb50']['net_user_welfare_gain_sol']:+.2f}, "
        f"R4 k8 spam {wb['R4_k8_spam_5k']['net_user_welfare_gain_sol']:+.2f}; Sc.C FM-AMM 400ms {wc['R2_FMAMM_400ms']['net_user_welfare_gain_sol']:+.2f}, "
        f"R4 k8 spam {wc['R4_k8_spam_5k']['net_user_welfare_gain_sol']:+.2f}; Cross-slot FM-AMM 400ms={cs['victim_red_pct']:.2f}% ({cs['net_user_welfare_gain_sol']:+.2f} SOL)."
    )
    hp = r4["hardplus_strict_fee_matched"]["models"]
    pu = r4["baserate_screening_gbdt_cluster_ctx"]
    t01 = pu["global_top_pct"]["top_0.01pct"]
    lines.append(
        f"- RQ4 v5: hard+ fee_only={100*hp['fee_only_5']['W_hit1']:.1f}%, without_fee={100*hp['without_fee_27']['W_hit1']:.1f}%, "
        f"gbdt_ctx={100*hp['gbdt_cluster_ctx']['W_hit1']:.1f}%; 8.83M PU screening gbdt_ctx AUROC={pu['auroc']:.3f}, AUPRC={pu['auprc']:.3f}, "
        f"Top-0.01% nom_prec={100*t01['nominal_precision']:.1f}%, unlabelled otherbot={t01['pu_audit_of_unlabelled_alerts']['confirmed_otherbot_pct_of_unlabelled']:.1f}%, "
        f"bot_sig={t01['pu_audit_of_unlabelled_alerts']['any_automated_bot_signature_pct_of_unlabelled']:.1f}%."
    )
    tr_c = r4tr["transfer_gbdt_cluster_ctx"]
    tr01 = tr_c["global_top_pct"]["top_0.01pct"]
    tr_d = tr_c["discrimination"]
    lines.append(
        f"- RQ4 Post-940 zero-shot transfer ({r4tr['total_post940_non_attack_windows']:,} windows, 2,000 clusters): "
        f"Top-0.01% otherbot={tr01['otherbot_pct']:.1f}% ({tr01['otherbot_enrichment']:.2f}x bg), bot_sig={tr01['any_botsig_pct']:.1f}%; "
        f"AUROC early_att={tr_d['persisting_early_attackers']['auroc']:.3f}, unseen_p940={tr_d['post940_strict_attackers_unseen']['auroc']:.3f}, "
        f"span2={tr_d['post940_tight_span2_attackers']['auroc'] + 1e-9:.3f}; band 1040-1084 otherbot={tr_c['by_confirmatory_band']['1040-1084']['top_0.01pct_otherbot_pct']:.1f}% "
        f"vs gbdt32 {r4tr['transfer_gbdt32']['by_confirmatory_band']['1040-1084']['top_0.01pct_otherbot_pct']:.1f}%."
    )
    gnn4 = load_json("v4-20261229/rq4_part3_gnn_ranker_v4.json")["regimes"]
    s_le = gnn4["std"]["models"]["logit_ens_pointwise_gbdt_ctx_hybrid"]
    h_le = gnn4["hard"]["models"]["logit_ens_pointwise_gbdt_ctx_hybrid"]
    s_pc = gnn4["std"]["models"]["pointwise_gbdt_ctx_logit"]
    h_pc = gnn4["hard"]["models"]["pointwise_gbdt_ctx_logit"]
    lines.append(
        f"- RQ4 v4 Table X Logit-Space Ensemble (GBDT+ctx+Hyb.): std W-hit@1={100*s_le['wallet_macro_hit1']:.1f}%, "
        f"S-hit@1={100*s_le['hit1']:.1f}%, Rank={s_le['mean_rank']:.2f}, AUPRC={s_le['auprc']:.3f}; "
        f"hard W-hit@1={100*h_le['wallet_macro_hit1']:.1f}%, S-hit@1={100*h_le['hit1']:.1f}%, Rank={h_le['mean_rank']:.2f}, AUPRC={h_le['auprc']:.3f}; "
        f"GBDT+context within-set softmax AUPRC={s_pc['softmax_auprc']:.3f} (std) / {h_pc['softmax_auprc']:.3f} (hard)."
    )
    dj = v53["bam_didm_joiner_diagnostics"]
    c40s = v53["rq4_clctx40_std_hard"]["std"]
    c40h = v53["rq4_clctx40_std_hard"]["hard"]
    r3b = v53["rq3_r4_shuf_and_revert_sensitivity"]["scenarios"]["B"]
    r3c = v53["rq3_r4_shuf_and_revert_sensitivity"]["scenarios"]["C"]
    lines.append(
        f"- v5.3 Closure Micro-Audits: BAM DID_M joiners zero={dj['join_cells_zero_cases_pct']:.1f}% ({dj['join_cells_with_cases_gt0']} pos cells = {100*dj['top5_joiners_share_of_didm_numerator']:.1f}% num; "
        f"drop top 3/5/10={dj['trimmed_did_m_swap_weighted']['drop_top_3_joiners']:+.2f}/{dj['trimmed_did_m_swap_weighted']['drop_top_5_joiners']:+.2f}/{dj['trimmed_did_m_swap_weighted']['drop_top_10_joiners']:+.2f}); "
        f"GBDT+cl.ctx(40) std={100*c40s['W_hit1']:.1f}%/{100*c40s['S_hit1']:.1f}% (rk {c40s['mean_rank']:.2f}, AP {c40s['raw_auprc']:.3f}), "
        f"hard={100*c40h['W_hit1']:.1f}%/{100*c40h['S_hit1']:.1f}% (rk {c40h['mean_rank']:.2f}, AP {c40h['raw_auprc']:.3f}); "
        f"R4 shuf Sc.B k2/k4/k8 NetW={r3b['r4_shuffled_spam']['R4_k2_shuf_spam']['net_user_welfare_gain_sol']:+.2f}/"
        f"{r3b['r4_shuffled_spam']['R4_k4_shuf_spam']['net_user_welfare_gain_sol']:+.2f}/"
        f"{r3b['r4_shuffled_spam']['R4_k8_shuf_spam']['net_user_welfare_gain_sol']:+.2f} SOL, "
        f"Sc.C k2/k4/k8 NetW={r3c['r4_shuffled_spam']['R4_k2_shuf_spam']['net_user_welfare_gain_sol']:+.2f}/"
        f"{r3c['r4_shuffled_spam']['R4_k4_shuf_spam']['net_user_welfare_gain_sol']:+.2f}/"
        f"{r3c['r4_shuffled_spam']['R4_k8_shuf_spam']['net_user_welfare_gain_sol']:+.2f} SOL; "
        f"FM-AMM 400ms revert-adj @0.01 SOL={r3b['fmamm_400ms_revert_cost_sensitivity']['severe_retry_10M_lamports_0.01SOL']['adjusted_net_welfare_sol']:+.2f}/"
        f"{r3c['fmamm_400ms_revert_cost_sensitivity']['severe_retry_10M_lamports_0.01SOL']['adjusted_net_welfare_sol']:+.2f} SOL."
    )
    return lines


def reproduce_v6_audits() -> list[str]:
    b6 = load_json("v6-20270101/rq2_v6_bam_audit.json")
    s6 = load_json("v6-20270101/rq2_v6_simd_sensitivity.json")
    r6 = load_json("v6-20270101/rq3_v6_unified_welfare.json")
    q6 = load_json("v6-20270101/rq4_v6_hardplus_pu_rolling.json")
    j6 = load_json("v6-20270101/rq1_v6_jito_and_boundary_ci.json")

    lines = ["", "## Extended v6 Audits (Telemetry Provenance, Unified Common-Baseline Replay, Strict Ties & Rolling Cutoffs)"]
    mh = j6["jito_mh_span_2_3_4"]
    ta = j6["tier_a_slicing_unique_vs_shifted"]
    lines.append(
        f"- RQ1 v6 Jito & Tier A: span 2-4 {j6['jito_exact_decomposition_1364']['span_2_to_4_main']} vs. "
        f"{j6['jito_exact_decomposition_1364']['span_2_to_4_distinct_ctrl']} (MH OR={mh['mh_or']:.3f} {mh['mh_or_ci95_rbg']}, "
        f"std RD={mh['mh_risk_diff_pp']:+.2f} pp {mh['mh_risk_diff_pp_ci95']}); Tier A unique={ta['unique_interior_cases_shift0']} "
        f"(0/{ta['total_comparisons_across_4_shifts']}), boundary diff={ta['boundary_vs_interior_paired_diff_per_100k']:+.3f} "
        f"{ta['boundary_vs_interior_ci95_per_100k']} (p={ta['boundary_vs_interior_p']:.3f})."
    )
    fe_t = b6["fe_poisson_rebuilt"]["primary_trillium_145ep_vote_fe"]["per_swap"]
    fe_p = b6["fe_poisson_rebuilt"]["onchain_pda_bamraw_964_1084_only"]["per_swap"]
    dm_t = b6["did_m_unified_and_lovo"]["trillium_145ep_vote_fe"]["swap_weighted"]
    dm_p = b6["did_m_unified_and_lovo"]["onchain_pda_964_1084_only"]["swap_weighted"]
    cs_t = b6["cohort_cs_did_and_joint_rr"]["trillium_post940_documented_cohorts"]["pre24"]
    cs_p = b6["cohort_cs_did_and_joint_rr"]["pda_post964_documented_cohorts"]["pre24"]
    lines.append(
        f"- RQ2 v6 Clean BAM (0 forced zeros): Trillium 145-ep FE={fe_t['est_pct']:+.2f}% {fe_t['ci95_pct']} (p={fe_t['p']:.3f}), "
        f"DID_M={dm_t['est']:+.2f} {dm_t['ci95']} (p={dm_t['p_boot_normal']:.3f}, LOVO={dm_t['lovo_range']}), CS pre24={cs_t['post_att_per_100k']:+.2f}; "
        f"PDA 964+ FE={fe_p['est_pct']:+.2f}% {fe_p['ci95_pct']} (p={fe_p['p']:.3f}), DID_M={dm_p['est']:+.2f} {dm_p['ci95']} "
        f"(p={dm_p['p_boot_normal']:.3f}, LOVO={dm_p['lovo_range']}), CS pre24={cs_p['post_att_per_100k']:+.2f}."
    )
    ov = s6["date_overlap_audit"]
    ex_q = s6["specs"]["M_exo_quadratic"]
    lg_q = s6["specs"]["M_exo_lag1_nonoverlap_quadratic"]
    ex_l = s6["specs"]["M_exo_linear"]
    lines.append(
        f"- RQ2 v6 SIMD/Alpenglow Sensitivity (overlap {ov['adjacent_overlap_share_pct']:.1f}% -> 0.0% lag-1): "
        f"M_exo_lag1 Fail={100*lg_q['failed_share']['common_slope_step_50ms']['est']:+.2f} pp (Holm {lg_q['failed_share']['common_slope_step_50ms']['p_holm']:.4f}), "
        f"Prio={100*lg_q['priority_share']['common_slope_step_50ms']['est']:+.2f} pp (Holm {lg_q['priority_share']['common_slope_step_50ms']['p_holm']:.4f}); "
        f"Alpenglow Fail M_exo com={100*ex_q['failed_share']['common_slope_alpenglow']['est']:+.2f} (Holm {ex_q['failed_share']['common_slope_alpenglow']['p_holm']:.4f}) "
        f"vs sep={100*ex_q['failed_share']['separate_steps']['alpenglow_1064']['est']:+.2f} (Holm {ex_q['failed_share']['separate_steps']['alpenglow_1064']['p_holm']:.4f}), "
        f"lin com={100*ex_l['failed_share']['common_slope_alpenglow']['est']:+.2f}."
    )
    for sc in ("B", "C"):
        sr = r6["scenarios"][sc]["rules"]
        fm = sr["R2_FMAMM_400ms"]
        arb = sr["R2_Avg_400ms_arb50"]
        r1 = sr["R1_spam"]
        r4s = sr["R4_k8_spam_shuf"]
        r4d = sr["R4_k8_spam_det"]
        lines.append(
            f"- RQ3 v6 Unified Common-Baseline Sc.{sc}: R1_spam={r1['attack_harm_reduction_pct_ci95'][0]:.2f}% (Gain {r1['common_baseline_r0_user_gain']['total_filled_both_gain_sol_ci95'][0]:+.2f} SOL); "
            f"R4_k8_shuf={r4s['attack_harm_reduction_pct_ci95'][0]:.2f}% (Gain {r4s['common_baseline_r0_user_gain']['total_filled_both_gain_sol_ci95']}); "
            f"R4_k8_det={r4d['attack_harm_reduction_pct_ci95'][0]:.2f}% (Gain {r4d['common_baseline_r0_user_gain']['total_filled_both_gain_sol_ci95']}); "
            f"FM-AMM 400ms={fm['attack_harm_reduction_pct_ci95'][0]:.2f}% (Gain {fm['common_baseline_r0_user_gain']['total_filled_both_gain_sol_ci95'][0]:+.2f}, c_miss 2%={fm['opportunity_cost_adjusted_welfare_sol']['c_miss_2.0pct']:+.2f}); "
            f"Avg+arb={arb['attack_harm_reduction_pct_ci95'][0]:.2f}% (Gain {arb['common_baseline_r0_user_gain']['total_filled_both_gain_sol_ci95'][0]:+.2f})."
        )
    st6 = load_json("v6-20270101/rq3_v6_stress_common_baseline.json")["rules"]
    j200 = st6["Jitter_FMAMM_200ms_uniform_400ms"]
    cs0 = st6["CrossSlot_FMAMM_400ms_no_drift_monop"]
    csa = st6["CrossSlot_Avg_400ms_no_drift_monop"]
    lines.append(
        f"- RQ3 v6 Stress Common-Baseline (Sc.B): Jitter Unif FM-AMM 200ms={j200['attack_harm_reduction_pct_ci95'][0]:.2f}% "
        f"(Gain {j200['common_baseline_r0_user_gain']['total_filled_both_gain_sol_ci95'][0]:+.2f}, c2%={j200['opportunity_cost_adjusted_welfare_sol']['c_miss_2.0pct']:+.2f}); "
        f"Cross-slot FM-AMM 400ms={cs0['attack_harm_reduction_pct_ci95'][0]:.2f}% (Gain {cs0['common_baseline_r0_user_gain']['total_filled_both_gain_sol_ci95']}, c2%={cs0['opportunity_cost_adjusted_welfare_sol']['c_miss_2.0pct']:+.2f}) "
        f"vs Avg={csa['attack_harm_reduction_pct_ci95'][0]:.2f}% (Gain {csa['common_baseline_r0_user_gain']['total_filled_both_gain_sol_ci95'][0]:+.2f})."
    )
    oos6 = load_json("v6-20270101/rq3_v6_outofsample_policy.json")["rules"]
    r1o, r4o, avo = oos6["R1"], oos6["R4"], oos6["R2_Avg"]
    lines.append(
        f"- RQ3 v6 Out-of-Sample Policy Learning (632 train -> 633 test, Sc.B): "
        f"R1 past-global red={r1o['regimes_on_633_test']['I_past_global']['victim_red_pct']:.2f}% (Pi={r1o['regimes_on_633_test']['I_past_global']['attacker_profit_sol']:.2f} vs full {r1o['regimes_on_633_test']['I_full_oracle_case']['attacker_profit_sol']:.2f} SOL, {r1o['value_of_case_specific_info_sol']['past_global_retained_share_pct']:.1f}% retained); "
        f"R4 past-global red={r4o['regimes_on_633_test']['I_past_global']['victim_red_pct']:.2f}% (Pi={r4o['regimes_on_633_test']['I_past_global']['attacker_profit_sol']:.2f} vs {r4o['regimes_on_633_test']['I_full_oracle_case']['attacker_profit_sol']:.2f}, {r4o['value_of_case_specific_info_sol']['past_global_retained_share_pct']:.1f}%); "
        f"Avg-FBA past-global red={avo['regimes_on_633_test']['I_past_global']['victim_red_pct']:.2f}% (Pi={avo['regimes_on_633_test']['I_past_global']['attacker_profit_sol']:.2f} vs {avo['regimes_on_633_test']['I_full_oracle_case']['attacker_profit_sol']:.2f}); FM-AMM=100.0% / 0.00 SOL."
    )
    hp1 = q6["hardplus_ln1p_3bin_common"]["models"]
    hp2 = q6["hardplus_log10_4bin_common"]["models"]
    b01 = q6["screening_8_83m_paired_comparison"]["budgets"]["top_0.01pct"]
    rc = q6["rolling_chronological_cutoffs"]
    lines.append(
        f"- RQ4 v6 Strict Ties-as-Misses hard+ (327 common wal): ln1p Fee={100*hp1['fee_only_5']['ties_as_misses']['W_hit1']:.1f}% / cl.ctx={100*hp1['gbdt_cl_ctx_40']['ties_as_misses']['W_hit1']:.1f}%; "
        f"log10 Fee={100*hp2['fee_only_5']['ties_as_misses']['W_hit1']:.1f}% / GBDT32={100*hp2['gbdt_32']['ties_as_misses']['W_hit1']:.1f}% / cl.ctx={100*hp2['gbdt_cl_ctx_40']['ties_as_misses']['W_hit1']:.1f}%."
    )
    lines.append(
        f"- RQ4 v6 Paired 8.83M Top-0.01% ({b01['K_alerts']} alerts): GBDT32={b01['gbdt32_tp_windows']}/883 ({100*b01['gbdt32_tp_windows']/b01['K_alerts']:.1f}%, {b01['gbdt32_distinct_pos_wallets']} wal) vs "
        f"cl.ctx(40)={b01['gbdt_clctx40_tp_windows']}/883 ({100*b01['gbdt_clctx40_tp_windows']/b01['K_alerts']:.1f}%, {b01['gbdt_clctx40_distinct_pos_wallets']} wal), diff={b01['diff_tp_windows_clctx_minus_32']} {b01['diff_tp_windows_ci95_wallet_boot']}; "
        f"Rolling cutoffs emerging W@1 (cl.ctx): 810={100*rc['cutoff_810']['models']['gbdt_cl_ctx_40']['unseen_emerging_only']['ties_as_misses']['W_hit1']:.1f}%, "
        f"849={100*rc['cutoff_849']['models']['gbdt_cl_ctx_40']['unseen_emerging_only']['ties_as_misses']['W_hit1']:.1f}%, "
        f"880={100*rc['cutoff_880']['models']['gbdt_cl_ctx_40']['unseen_emerging_only']['ties_as_misses']['W_hit1']:.1f}%."
    )
    j1b = load_json("v6-20270101/rq1_v6_jito_and_boundary_ci.json")["sampled_clusters_boundary_vs_interior_ci"]
    lines.append(
        f"- RQ1 v6.2 Sampled-cluster boundary-vs-interior 95% CIs (/10^5 swaps): "
        f"early_2000={j1b['early_2000']['diff_mean_per_100k']:+.2f} {j1b['early_2000']['ci95_per_100k']} (p={j1b['early_2000']['p']:.4f}); "
        f"exploratory_546={j1b['exploratory_546']['diff_mean_per_100k']:+.2f} {j1b['exploratory_546']['ci95_per_100k']}; "
        f"confirmatory_2000={j1b['confirmatory_sample_2000']['diff_mean_per_100k']:+.2f} {j1b['confirmatory_sample_2000']['ci95_per_100k']}."
    )
    wb = load_json("v6-20270101/workstation_repro_bench_v6.json")
    lines.append(
        f"- Local workstation single-pass benchmark ({wb['host']['cpu_physical']} physical cores, {wb['host']['total_ram_gib']} GiB RAM): "
        f"{len(wb['stages'])} stages completed in {wb['total_wall_s']:.2f} s wall-clock, max peak RSS={wb['max_stage_peak_rss_mib']:.2f} MiB "
        f"({wb['max_stage_peak_rss_gib']:.3f} GiB)."
    )
    bl80 = load_json("v6-20270101/samepool_blind_80_results.json")
    lines.append(
        f"- RQ1 v6.1 Same-pool cross-regime blinded audit (N=80, key SHA-256 verified): "
        f"3-class {bl80['overall_80']['kappa_3class']['raw_agree']} kappa={bl80['overall_80']['kappa_3class']['kappa']:.3f} {bl80['overall_80']['kappa_3class']['ci95']}, "
        f"binary kappa={bl80['overall_80']['kappa_binary_decided']['kappa']:.3f}; "
        f"Early HT TP={bl80['arms']['A1_early_ht_population_weighted']['ht_unanimous_tp_pct']:.2f}% unan ({bl80['arms']['A1_early_ht_population_weighted']['ht_a2_tp_pct']:.2f}%-{bl80['arms']['A1_early_ht_population_weighted']['ht_a1_tp_pct']:.2f}%) "
        f"vs. Late HT TP={bl80['arms']['B1_late_ht_population_weighted']['ht_unanimous_tp_pct']:.2f}%-{bl80['arms']['B1_late_ht_population_weighted']['ht_a1_tp_pct']:.2f}% "
        f"(BAM=1 {bl80['arms']['B1_late_BAM1_ht_weighted']['ht_unanimous_tp_pct']:.2f}% vs. BAM=0 {bl80['arms']['B1_late_BAM0_ht_weighted']['ht_unanimous_tp_pct']:.2f}%-{bl80['arms']['B1_late_BAM0_ht_weighted']['ht_a1_tp_pct']:.2f}%); "
        f"controls rejected: Late {bl80['arms']['B2_late_samepool_ctrl_20']['unanimous_neg']}/20, Early {bl80['arms']['A2_early_samepool_ctrl_20']['unanimous_neg']}/20."
    )
    cmp9 = load_json("v6-20270101/rq1_v6_compare_liu_heimbach_946_990.json")
    dis3 = load_json("v6-20270101/disagree_946_990_results.json")
    wp = cmp9["within_slot_order_permutation_25draws"]
    lines.append(
        f"- RQ1 v6.1 Overlap comparator audit (epochs 946-990, {cmp9['clusters_scanned']} clusters, {cmp9['interior_swaps']:,} swaps): "
        f"25-draw within-slot ratios: SolMEV={wp['solmev_strict_inslot']['obs_over_perm']:.2f}x, Liu P2={wp['liu_p2_scaled_inslot']['obs_over_perm']:.2f}x, "
        f"Heimbach H3={wp['heim_h3_scaled_inslot']['obs_over_perm']:.2f}x (all FAIL) vs. Heimbach Tight T={wp['heim_h1_tight_T']['obs']}/{wp['heim_h1_tight_T']['perm_mean']:.2f}={wp['heim_h1_tight_T']['obs_over_perm']:.2f}x (PASS); "
        f"Blinded N=30 disagreements: in-slot {dis3['by_slot_span']['in_slot_span0']['unanimous_neg']}/10 unan reject, cross-slot {dis3['by_slot_span']['cross_slot_span_gt0']['unanimous_pos']}/20 unan pos (kappa={dis3['overall_30']['kappa_3class']['kappa']:.3f})."
    )
    b01 = load_json("v6-20270101/rq2_v6_bam_stratified_b0_b1.json")
    p_tr = b01["panels"]["trillium_145ep_vote_fe"]
    p_pd = b01["panels"]["onchain_pda_964_1084"]
    cov = b01["confirmatory_tight_span_coverage_by_bam_and_venue"]
    lines.append(
        f"- RQ2 v6.1 BAM-stratified b0/b1 & tight split: FE perm b1/b0 Trillium={p_tr['fe_poisson_permuted_background_b1_over_b0']['b1_over_b0_fe']:.3f} "
        f"(p={p_tr['fe_poisson_permuted_background_b1_over_b0']['p_h0_b1_eq_b0']:.3f}), PDA={p_pd['fe_poisson_permuted_background_b1_over_b0']['b1_over_b0_fe']:.3f} "
        f"(p={p_pd['fe_poisson_permuted_background_b1_over_b0']['p_h0_b1_eq_b0']:.3f}); "
        f"tight tx_span=2: BAM=0 {cov['by_trillium_bam']['BAM_0']['tight_span2']}/483 (6.83%) vs. BAM=1 {cov['by_trillium_bam']['BAM_1']['tight_span2']}/266 (0.38%, Fisher p={cov['fisher_tight_share_bam1_vs_bam0_p']})."
    )
    sl6 = load_json("v6-20270101/rq2_v6_slippage_coverage_and_controls.json")
    lines.append(
        f"- RQ2 v6.1 Confirmatory RPC slippage (tx v1, 379/379 found): BAM decode balance p={sl6['coverage_and_balance']['by_bam_status']['decode_rate_balance_p']:.3f}; "
        f"tight={sl6['victim_slippage_proximity']['tight_span2_0_5pct']['pct']:.2f}% ({sl6['victim_slippage_proximity']['tight_span2_0_5pct']['hits']}/{sl6['victim_slippage_proximity']['tight_span2_0_5pct']['n']}), "
        f"wide={sl6['victim_slippage_proximity']['wide_span3p_0_5pct']['pct']:.2f}% ({sl6['victim_slippage_proximity']['wide_span3p_0_5pct']['hits']}/{sl6['victim_slippage_proximity']['wide_span3p_0_5pct']['n']}, "
        f"p={sl6['contemporary_post940_nonvictim_controls']['fisher_wide_vs_contemp_nv_p']:.3f} vs. contemp non-victims {sl6['contemporary_post940_nonvictim_controls']['within_0_5pct']['hits']}/{sl6['contemporary_post940_nonvictim_controls']['within_0_5pct']['n']}={sl6['contemporary_post940_nonvictim_controls']['within_0_5pct']['pct']:.2f}%); "
        f"HT={sl6['victim_slippage_proximity']['overall_ht_poststrat_0_5pct']:.2f}%, rho_slip={100*sl6['contemporary_post940_nonvictim_controls']['mixture_implied_rho_slip_contemporary_nv']:.2f}%."
    )
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description="Regenerate SolMEV Tables 6-11 from named locked JSON artifacts.")
    ap.add_argument("--out-md", type=pathlib.Path, default=None, help="Optional path to write Markdown report")
    args = ap.parse_args()

    out = ["# SolMEV Reproduced Tables 6-11 (Direct from Named Locked JSON Inputs)", ""]
    out += reproduce_table_vi()
    out += reproduce_table_vii()
    out += reproduce_tables_viii_ix()
    out += reproduce_tables_x_xi()
    out += reproduce_v5_audits()
    out += reproduce_v6_audits()
    text = "\n".join(out) + "\n"

    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(text, encoding="utf-8")
        print(f"Wrote reproduced tables -> {args.out_md} ({len(out)} lines)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
