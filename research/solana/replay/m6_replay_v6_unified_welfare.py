#!/usr/bin/env python3
"""RQ3 v6 Unified Counterfactual Replay & Common-Benchmark Welfare Audit:

Resolves EVERY RQ3 critique from the IEEE TDSC & ICDCS reviews in ONE single unified run
(exact same RNG seeds, exact same 30 selection + 60 independent evaluation draws across ALL
rules, so every column of Tables 8-9 and Fig. 6 reconciles identically to the decimal):

1. Fixes the `make_r4_order(..., deterministic_merge=...)` label-swap bug using explicit
   named keyword arguments (`deterministic_merge=False` for shuffled, `True` for deterministic)
   and reports paired `(det - shuf)` difference CIs (verifying Monte Carlo equivalence under
   uniform exchangeable lane assignment).
2. Common Economic Reference for ALL users (victims + ordinary swaps) against the SAME
   adaptive observed-order baseline R0_ad (plus historical alpha=1 R0_hist reported alongside):
   - Separates EACH rule's:
     (a) `incremental_attack_harm_sol`: victim loss under rule R with adaptive attacker vs.
         rule R with alpha=0 (attacker-free under R; = 0.00 SOL for FM-AMM 400 ms).
     (b) `common_baseline_user_gain_sol`: signed execution value gain (SOL) vs. R0_ad on all
         swaps filled under BOTH R and R0_ad, decomposed into `victim_gain_both_sol` and
         `ordinary_gain_both_sol` (identical benchmark across R1, R2 Avg, R2 FM-AMM, and R4!).
     (c) Complete execution transitions for BOTH victims and ordinary swaps:
         `both_exec`, `r0_only_exec` (lost fills), `rule_only_exec` (newly filled), `neither_exec`,
         with BOTH order counts AND SOL-equivalent input volumes (`vol_lost_sol`, `vol_gained_sol`).
     (d) Opportunity-cost-adjusted Total User Welfare across c_miss in {0%, 0.5%, 1%, 2%, 5%}
         of net lost-fill SOL volume (lost minus newly filled), plus explicit revert-fee sensitivity
         (5k, 100k, 1M, 10M lamports per extra revert).
3. Unified Attacker Profit Pi(R) (SOL), Victim-Loss Reduction (all-case and common-sample),
   Ordinary-Swap Failure Rate (both all-ordinary and explicit-limit-only, reconciling exact R0
   denominators), and 1,000-draw attacker-clustered bootstrap 95% CIs for every metric.
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m6_replay_v2 as v2  # noqa: E402
import m6_replay_v3 as v3  # noqa: E402
import m6_replay_v4_fmamm_200ms as v4  # noqa: E402

ALPHAS = v2.ALPHAS
WSOL = v2.WSOL
BASE_FEE = v3.BASE_FEE
SEL_DRAWS = v3.SEL_DRAWS    # 30
EVAL_DRAWS = v3.EVAL_DRAWS  # 60
R1_SINGLE_GRID = [(1, 1)]
R1_SPAM_GRID = [(1, 1), (2, 2), (4, 4), (8, 8), (16, 16), (32, 32)]
R4_SINGLE_GRID = [(1, 0)]
R4_SPAM_GRID = [(1, 0), (1, 1), (2, 2), (4, 4), (8, 8)]


def swap_sol_equiv_in(s: dict, r0_out: dict, cf_out: dict) -> float:
    """SOL-equivalent notional value of swap `s` (in SOL) for opportunity-cost accounting."""
    if s["in"] == WSOL:
        return float(s["din"]) / 1e9
    if s["out"] == WSOL:
        q = r0_out.get(s["sig"]) or cf_out.get(s["sig"]) or s.get("dout") or 0.0
        return float(q) / 1e9
    return 0.0


def swap_value_gain_vs_ref(s: dict, q_rule: float, q_r0: float, q_cf: float | None) -> float:
    """Signed execution gain (in SOL) of receiving `q_rule` instead of `q_r0` for swap `s`,
    valued linearly at the common attacker-free sequential price P_cf = din / q_cf.
    Exact identity: din*(1 - q_r0/q_cf) - din*(1 - q_rule/q_cf) = din*(q_rule - q_r0)/q_cf.
    Positive = user receives MORE output (better execution under rule than under R0_ad)."""
    if s["in"] == WSOL:
        denom = q_cf if (q_cf is not None and q_cf > 0) else q_r0
        if denom <= 0:
            return 0.0
        return float(s["din"]) * (q_rule - q_r0) / denom / 1e9
    if s["out"] == WSOL:
        return float(q_rule - q_r0) / 1e9
    return 0.0


def accumulate_draw_metrics(
    rest: list[dict],
    victims: set[str],
    lim: dict,
    r0_out: dict,
    cf_seq_out: dict,
    cf_rule_out: dict,
    rule_out: dict,
    weight: float,
    acc: dict,
) -> None:
    """Accumulate all unified common-benchmark metrics for a single execution draw."""
    for s in rest:
        sig = s["sig"]
        is_v = sig in victims
        q_r0 = r0_out.get(sig)
        q_rn = rule_out.get(sig)
        q_cfr = cf_rule_out.get(sig)
        e0 = 1.0 if (q_r0 is not None and q_r0 > 0) else 0.0
        er = 1.0 if (q_rn is not None and q_rn > 0) else 0.0
        sol_vol = swap_sol_equiv_in(s, r0_out, cf_seq_out)

        if is_v:
            # 1. Incremental attack harm under rule R (vs. attacker-free under rule R)
            if er > 0 and q_cfr is not None and q_cfr > 0:
                harm_sol = float(s["din"]) * (1.0 - q_rn / q_cfr) / 1e9
                acc["inc_attack_harm_sol"] += weight * harm_sol
                if e0 > 0:
                    acc["comm_inc_harm_sol"] += weight * harm_sol
                    # Also track R0 harm on exact same filled-both victims
                    q_cfs = cf_seq_out.get(sig)
                    if q_cfs is not None and q_cfs > 0:
                        acc["comm_r0_harm_sol"] += weight * float(s["din"]) * (1.0 - q_r0 / q_cfs) / 1e9

            # 2. Execution transitions vs. common baseline R0_ad
            q_cfs = cf_seq_out.get(sig)
            if e0 > 0 and er > 0:
                acc["v_both"] += weight
                acc["v_gain_both_sol"] += weight * swap_value_gain_vs_ref(s, q_rn, q_r0, q_cfs)
            elif e0 > 0 and er == 0:
                acc["v_r0_only"] += weight
                acc["v_vol_lost_sol"] += weight * sol_vol
            elif e0 == 0 and er > 0:
                acc["v_rule_only"] += weight
                acc["v_vol_gained_sol"] += weight * sol_vol
            else:
                acc["v_neither"] += weight
        else:
            acc["ord_tot"] += weight
            if er == 0:
                acc["ord_fail"] += weight
            if sig in lim:
                acc["ord_tot_lim"] += weight
                if er == 0:
                    acc["ord_fail_lim"] += weight

            q_cfs = cf_seq_out.get(sig)
            if e0 > 0 and er > 0:
                acc["o_both"] += weight
                acc["o_gain_both_sol"] += weight * swap_value_gain_vs_ref(s, q_rn, q_r0, q_cfs)
            elif e0 > 0 and er == 0:
                acc["o_r0_only"] += weight
                acc["o_vol_lost_sol"] += weight * sol_vol
            elif e0 == 0 and er > 0:
                acc["o_rule_only"] += weight
                acc["o_vol_gained_sol"] += weight * sol_vol
            else:
                acc["o_neither"] += weight


def empty_acc() -> dict:
    return {
        "inc_attack_harm_sol": 0.0,
        "comm_inc_harm_sol": 0.0,
        "comm_r0_harm_sol": 0.0,
        "profit_sol": 0.0,
        "v_both": 0.0, "v_r0_only": 0.0, "v_rule_only": 0.0, "v_neither": 0.0,
        "v_gain_both_sol": 0.0, "v_vol_lost_sol": 0.0, "v_vol_gained_sol": 0.0,
        "o_both": 0.0, "o_r0_only": 0.0, "o_rule_only": 0.0, "o_neither": 0.0,
        "o_gain_both_sol": 0.0, "o_vol_lost_sol": 0.0, "o_vol_gained_sol": 0.0,
        "ord_tot": 0.0, "ord_fail": 0.0, "ord_tot_lim": 0.0, "ord_fail_lim": 0.0,
        "copies": 0, "alpha": 0.0,
    }


def eval_r2_unified(st: dict, lim: dict, r0_out: dict, cf_seq_out: dict, w_ms: int, batch_fn, arb_rebalance: float = 0.0) -> dict:
    sw = st["swaps"]
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    t_map = st["_t"]
    tb = lambda s: int(t_map[s["sig"]] // w_ms)
    nb = max(tb(s) for s in sw) + 3

    G_cf = [[] for _ in range(nb + 1)]
    for s in rest:
        G_cf[tb(s)].append(s)
    cf_rule_out, _ = v4.run_groups_mode(st, [x for x in G_cf if x], legs, None, lim, batch_fn=batch_fn)

    v0 = min(tb(s) for s in sw if s["sig"] in victims)
    be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])

    best_prof = 0.0
    best_out = cf_rule_out
    best_al = 0.0
    for al in ALPHAS[1:]:
        for be in be_opts:
            G = [[] for _ in range(nb + 1)]
            for s in sw:
                if s["sig"] in legs["entry"]:
                    b = be
                elif s["sig"] in legs["exit"]:
                    b = v0 + 1
                else:
                    b = tb(s)
                G[b].append(s)
            g_ad = []
            ex_gi = None
            for b_idx, grp in enumerate(G):
                if grp:
                    if b_idx == v0 + 1:
                        ex_gi = len(g_ad)
                    g_ad.append(grp)
            w_out, prof = v4.run_groups_mode(
                st, g_ad, legs, al, lim, batch_fn=batch_fn,
                arb_rebalance_before_exit=arb_rebalance, exit_group_idx=ex_gi,
            )
            p_net = prof - 2.0 * BASE_FEE
            if p_net > best_prof + 1e-9:
                best_prof = p_net
                best_out = w_out
                best_al = al

    acc = empty_acc()
    acc["profit_sol"] = best_prof / 1e9
    acc["alpha"] = best_al
    accumulate_draw_metrics(rest, victims, lim, r0_out, cf_seq_out, cf_rule_out, best_out, 1.0, acc)
    return acc


def eval_causal_unified(
    st: dict, lim: dict, r0_out: dict, cf_seq_out: dict,
    order_fn, cap_grid: list, sel_seeds: list[int], eval_seeds: list[int],
    fee_copies_fn=None,
) -> dict:
    sw = st["swaps"]
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    size = sum(s["din"] for s in sw if s["sig"] in legs["entry"])

    best_al, best_cap, best_p = 0.0, cap_grid[0], 0.0
    for cap_t in cap_grid:
        orders = [order_fn(cap_t, random.Random(sd)) for sd in sel_seeds]
        n_c = fee_copies_fn(cap_t) if fee_copies_fn is not None else (cap_t[0] + cap_t[1])
        for al in ALPHAS[1:]:
            tot_p = 0.0
            for ol in orders:
                _, prof = v2.play_causal(st, ol, al, lim, size)
                tot_p += prof - n_c * BASE_FEE
            mp = tot_p / len(sel_seeds)
            if mp > best_p + 1e-9:
                best_p, best_al, best_cap = mp, al, cap_t

    n_chosen = 0 if best_al == 0.0 else (fee_copies_fn(best_cap) if fee_copies_fn is not None else (best_cap[0] + best_cap[1]))
    acc = empty_acc()
    acc["copies"] = n_chosen
    acc["alpha"] = best_al
    w = 1.0 / len(eval_seeds)
    for sd in eval_seeds:
        ol = order_fn(best_cap if best_al > 0 else (0, 0), random.Random(sd))
        yo, prof = v2.play_causal(st, ol, best_al, lim, size)
        p_net = (prof - n_chosen * BASE_FEE) if best_al > 0 else 0.0
        acc["profit_sol"] += w * (p_net / 1e9)
        accumulate_draw_metrics(rest, victims, lim, r0_out, cf_seq_out, cf_seq_out, yo, w, acc)
    return acc


def _worker_case(task: tuple) -> dict:
    idx, r, lim, sel_seeds, eval_seeds = task
    st = r["state"]
    sw = st["swaps"]
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    cf_seq_out, _ = v2.run_groups(st, v2.seq(rest), legs, None, lim)

    # Adaptive R0 baseline (exact same 11-point grid)
    best_r0_p = -1e30
    best_r0_out = cf_seq_out
    best_r0_al = 0.0
    for al in ALPHAS:
        w_out, prof = v2.run_groups(st, v2.seq(sw), legs, al, lim)
        p_net = prof - (2.0 * BASE_FEE if al > 0 else 0.0)
        if p_net > best_r0_p:
            best_r0_p, best_r0_out, best_r0_al = p_net, w_out, al

    # Historical R0 (alpha=1.0)
    hist_r0_out, hist_r0_p = v2.run_groups(st, v2.seq(sw), legs, 1.0, lim)
    hist_r0_p -= 2.0 * BASE_FEE

    acc_r0 = empty_acc()
    acc_r0["profit_sol"] = best_r0_p / 1e9
    acc_r0["alpha"] = best_r0_al
    accumulate_draw_metrics(rest, victims, lim, best_r0_out, cf_seq_out, cf_seq_out, best_r0_out, 1.0, acc_r0)

    acc_r0_hist = empty_acc()
    acc_r0_hist["profit_sol"] = hist_r0_p / 1e9
    acc_r0_hist["alpha"] = 1.0
    accumulate_draw_metrics(rest, victims, lim, best_r0_out, cf_seq_out, cf_seq_out, hist_r0_out, 1.0, acc_r0_hist)

    rules = {
        "R0_adaptive": acc_r0,
        "R0_historical_a1": acc_r0_hist,
        "R1_single": eval_causal_unified(
            st, lim, best_r0_out, cf_seq_out,
            lambda ct, g: v3.make_r1_order(rest, ct[0], ct[1], g),
            R1_SINGLE_GRID, sel_seeds, eval_seeds,
        ),
        "R1_spam": eval_causal_unified(
            st, lim, best_r0_out, cf_seq_out,
            lambda ct, g: v3.make_r1_order(rest, ct[0], ct[1], g),
            R1_SPAM_GRID, sel_seeds, eval_seeds,
        ),
    }

    # Explicit named keyword argument `deterministic_merge=...` for ALL R4 MCP variants (fixes v5/v5.3 swap bug!)
    for k in (2, 4, 8):
        fck = lambda ct, k=k: 2 * ct[0] + 2 * (k - 1) * ct[1]
        for det_flag, tag in ((False, "shuf"), (True, "det")):
            rules[f"R4_k{k}_single_{tag}"] = eval_causal_unified(
                st, lim, best_r0_out, cf_seq_out,
                lambda ct, g, k=k, df=det_flag: v3.make_r4_order(rest, k, ct[1], ct[0], g, deterministic_merge=df),
                R4_SINGLE_GRID, sel_seeds, eval_seeds, fck,
            )
            rules[f"R4_k{k}_spam_{tag}"] = eval_causal_unified(
                st, lim, best_r0_out, cf_seq_out,
                lambda ct, g, k=k, df=det_flag: v3.make_r4_order(rest, k, ct[1], ct[0], g, deterministic_merge=df),
                R4_SPAM_GRID, sel_seeds, eval_seeds, fck,
            )

    for w_ms in (50, 200, 400):
        rules[f"R2_Avg_{w_ms}ms"] = eval_r2_unified(st, lim, best_r0_out, cf_seq_out, w_ms, v2.batch)
        rules[f"R2_FMAMM_{w_ms}ms"] = eval_r2_unified(st, lim, best_r0_out, cf_seq_out, w_ms, v4.batch_fmamm)
    rules["R2_Avg_400ms_arb50"] = eval_r2_unified(st, lim, best_r0_out, cf_seq_out, 400, v2.batch, arb_rebalance=0.5)

    return {"idx": idx, "attacker": r["attacker"], "slot": r["slot"], "rules": rules}


def boot_ci_att(by_att: dict, fn, n_boot: int = 1000, seed: int = 20270101) -> list[float]:
    rng = random.Random(seed)
    ks = sorted(by_att)
    all_recs = [z for k in ks for z in by_att[k]]
    pt = fn(all_recs)
    vals = []
    for _ in range(n_boot):
        smp = [z for k in rng.choices(ks, k=len(ks)) for z in by_att[k]]
        try:
            v = fn(smp)
            if math.isfinite(v):
                vals.append(v)
        except ZeroDivisionError:
            pass
    vals.sort()
    return [round(pt, 4), round(vals[int(0.025 * len(vals))], 4), round(vals[int(0.975 * len(vals)) - 1], 4)]


def summarize_scenario(records: list[dict], rule_names: list[str]) -> dict:
    by_att = C.defaultdict(list)
    for rec in records:
        by_att[rec["attacker"]].append(rec)

    r0_harm_tot = sum(z["rules"]["R0_adaptive"]["inc_attack_harm_sol"] for z in records)
    r0_ord_fail_tot = sum(z["rules"]["R0_adaptive"]["ord_fail"] for z in records)
    r0_ord_tot = sum(z["rules"]["R0_adaptive"]["ord_tot"] for z in records)

    out_rules = {}
    for rn in rule_names:
        harm_tot = sum(z["rules"][rn]["inc_attack_harm_sol"] for z in records)
        comm_harm = sum(z["rules"][rn]["comm_inc_harm_sol"] for z in records)
        comm_r0 = sum(z["rules"][rn]["comm_r0_harm_sol"] for z in records)
        prof_tot = sum(z["rules"][rn]["profit_sol"] for z in records)

        v_gain = sum(z["rules"][rn]["v_gain_both_sol"] for z in records)
        o_gain = sum(z["rules"][rn]["o_gain_both_sol"] for z in records)
        tot_gain_both = v_gain + o_gain

        v_both = sum(z["rules"][rn]["v_both"] for z in records)
        v_lost = sum(z["rules"][rn]["v_r0_only"] for z in records)
        v_new = sum(z["rules"][rn]["v_rule_only"] for z in records)
        v_neither = sum(z["rules"][rn]["v_neither"] for z in records)
        v_vol_lost = sum(z["rules"][rn]["v_vol_lost_sol"] for z in records)
        v_vol_new = sum(z["rules"][rn]["v_vol_gained_sol"] for z in records)

        o_both = sum(z["rules"][rn]["o_both"] for z in records)
        o_lost = sum(z["rules"][rn]["o_r0_only"] for z in records)
        o_new = sum(z["rules"][rn]["o_rule_only"] for z in records)
        o_neither = sum(z["rules"][rn]["o_neither"] for z in records)
        o_vol_lost = sum(z["rules"][rn]["o_vol_lost_sol"] for z in records)
        o_vol_new = sum(z["rules"][rn]["o_vol_gained_sol"] for z in records)

        ord_fail = sum(z["rules"][rn]["ord_fail"] for z in records)
        ord_tot = sum(z["rules"][rn]["ord_tot"] for z in records)
        ord_fail_lim = sum(z["rules"][rn]["ord_fail_lim"] for z in records)
        ord_tot_lim = sum(z["rules"][rn]["ord_tot_lim"] for z in records)
        extra_ord_reverts = max(0.0, ord_fail - r0_ord_fail_tot)

        # Common-baseline filled-both user gain CI
        red_ci = boot_ci_att(by_att, lambda Z, rn=rn: 100.0 * (1.0 - sum(z["rules"][rn]["inc_attack_harm_sol"] for z in Z) / sum(z["rules"]["R0_adaptive"]["inc_attack_harm_sol"] for z in Z)))
        gain_ci = boot_ci_att(by_att, lambda Z, rn=rn: sum(z["rules"][rn]["v_gain_both_sol"] + z["rules"][rn]["o_gain_both_sol"] for z in Z))
        # Also compute legacy-definition welfare (= attack harm saved + o_gain_both) for exact provenance comparison
        leg_welf_ci = boot_ci_att(by_att, lambda Z, rn=rn: sum((z["rules"]["R0_adaptive"]["inc_attack_harm_sol"] - z["rules"][rn]["inc_attack_harm_sol"]) + z["rules"][rn]["o_gain_both_sol"] for z in Z))

        # Opportunity-cost adjusted total user welfare on common baseline R0_ad
        net_vol_lost_tot = (v_vol_lost - v_vol_new) + (o_vol_lost - o_vol_new)
        opp_cost_grid = {}
        for c_pct in (0.0, 0.5, 1.0, 2.0, 5.0):
            adj = tot_gain_both - (c_pct / 100.0) * net_vol_lost_tot
            opp_cost_grid[f"c_miss_{c_pct:.1f}pct"] = round(adj, 2)

        # Explicit revert-fee deduction sensitivity (on extra ordinary + extra victim reverts)
        net_extra_reverts_all = max(0.0, (v_lost - v_new) + (o_lost - o_new))
        rev_fee_grid = {
            "5k_lamports": round(tot_gain_both - net_extra_reverts_all * 5e-6, 2),
            "100k_lamports": round(tot_gain_both - net_extra_reverts_all * 1e-4, 2),
            "1M_lamports": round(tot_gain_both - net_extra_reverts_all * 1e-3, 2),
            "10M_lamports_0.01SOL": round(tot_gain_both - net_extra_reverts_all * 1e-2, 2),
        }

        out_rules[rn] = {
            "incremental_attack_harm_sol": round(harm_tot, 4),
            "attack_harm_reduction_pct_ci95": [round(x, 2) for x in red_ci],
            "common_sample_attack_harm_reduction_pct": round(100.0 * (1.0 - comm_harm / max(1e-9, comm_r0)), 2),
            "attacker_profit_sol": round(prof_tot, 2),
            "ord_fail_all_pct": round(100.0 * ord_fail / max(1e-9, ord_tot), 2),
            "ord_fail_explicit_limit_pct": round(100.0 * ord_fail_lim / max(1e-9, ord_tot_lim), 2),
            "common_baseline_r0_user_gain": {
                "victim_filled_both_gain_sol": round(v_gain, 2),
                "ordinary_filled_both_gain_sol": round(o_gain, 2),
                "total_filled_both_gain_sol_ci95": [round(x, 2) for x in gain_ci],
                "legacy_harm_saved_plus_ord_gain_ci95": [round(x, 2) for x in leg_welf_ci],
            },
            "victim_execution_transitions": {
                "both_exec": round(v_both, 1),
                "r0_only_lost_fills": round(v_lost, 1),
                "rule_only_newly_filled": round(v_new, 1),
                "neither_exec": round(v_neither, 1),
                "victim_fill_rate_pct": round(100.0 * (v_both + v_new) / max(1e-9, v_both + v_lost + v_new + v_neither), 2),
                "lost_fill_vol_sol": round(v_vol_lost, 2),
                "newly_filled_vol_sol": round(v_vol_new, 2),
            },
            "ordinary_execution_transitions": {
                "both_exec": round(o_both, 1),
                "r0_only_lost_fills": round(o_lost, 1),
                "rule_only_newly_filled": round(o_new, 1),
                "neither_exec": round(o_neither, 1),
                "extra_reverts_vs_r0": round(extra_ord_reverts, 1),
                "lost_fill_vol_sol": round(o_vol_lost, 2),
                "newly_filled_vol_sol": round(o_vol_new, 2),
            },
            "net_lost_fill_volume_all_users_sol": round(net_vol_lost_tot, 2),
            "opportunity_cost_adjusted_welfare_sol": opp_cost_grid,
            "revert_fee_adjusted_welfare_sol": rev_fee_grid,
        }

    # Paired check: R4_k8_spam_det minus R4_k8_spam_shuf (verifying exchangeability under uniform lanes)
    paired_r4 = {}
    for k in (2, 4, 8):
        sk, dk = f"R4_k{k}_spam_shuf", f"R4_k{k}_spam_det"
        d_red = boot_ci_att(by_att, lambda Z, sk=sk, dk=dk: 100.0 * (
            (1.0 - sum(z["rules"][dk]["inc_attack_harm_sol"] for z in Z) / sum(z["rules"]["R0_adaptive"]["inc_attack_harm_sol"] for z in Z))
            - (1.0 - sum(z["rules"][sk]["inc_attack_harm_sol"] for z in Z) / sum(z["rules"]["R0_adaptive"]["inc_attack_harm_sol"] for z in Z))
        ))
        d_gain = boot_ci_att(by_att, lambda Z, sk=sk, dk=dk: sum(
            (z["rules"][dk]["v_gain_both_sol"] + z["rules"][dk]["o_gain_both_sol"])
            - (z["rules"][sk]["v_gain_both_sol"] + z["rules"][sk]["o_gain_both_sol"])
            for z in Z
        ))
        paired_r4[f"k{k}_det_minus_shuf"] = {"red_diff_pp_ci95": [round(x, 2) for x in d_red], "gain_diff_sol_ci95": [round(x, 2) for x in d_gain]}

    return {
        "n_cases": len(records),
        "r0_adaptive_harm_sol": round(r0_harm_tot, 2),
        "r0_ord_swaps_total": round(r0_ord_tot, 1),
        "r0_ord_fail_all_pct": round(100.0 * r0_ord_fail_tot / max(1e-9, r0_ord_tot), 2),
        "rules": out_rules,
        "paired_r4_det_minus_shuf": paired_r4,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--analysis-dir", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    rebuilt_p = a.analysis_dir / "rebuilt.jsonl"
    timing_p = a.analysis_dir / "timing_leaders.json"
    lim_p = a.analysis_dir / "limits.json"

    raw_cases = [json.loads(l) for l in open(rebuilt_p, encoding="utf-8")]
    sol_cases = [r for r in raw_cases if r.get("status") == "ok" and r.get("asset") == WSOL and r.get("state")]
    sol_cases.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    T = json.loads(timing_p.read_text(encoding="utf-8"))
    LIM = json.loads(lim_p.read_text(encoding="utf-8"))
    for r in sol_cases:
        v2.prepare(r, T)

    pool_rho = {k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k] for k in ("victim", "other")}

    all_v_sigs = [v for r in sol_cases for v in r["state"]["victims"]]
    out = {
        "version": "m6-replay-v6-unified-welfare-20270101",
        "draws": {"selection_draws": SEL_DRAWS, "evaluation_draws": EVAL_DRAWS},
        "dataset_counts": {
            "sol_cases": len(sol_cases),
            "distinct_pool_slot_pairs": len({(r["pool"], r["slot"]) for r in sol_cases}),
            "victim_observations": len(all_v_sigs),
            "distinct_victim_sigs": len(set(all_v_sigs)),
        },
        "scenarios": {},
    }

    rule_names = [
        "R0_adaptive", "R0_historical_a1",
        "R1_single", "R1_spam",
        "R2_Avg_50ms", "R2_Avg_200ms", "R2_Avg_400ms", "R2_Avg_400ms_arb50",
        "R2_FMAMM_50ms", "R2_FMAMM_200ms", "R2_FMAMM_400ms",
        "R4_k2_single_shuf", "R4_k2_spam_shuf", "R4_k2_single_det", "R4_k2_spam_det",
        "R4_k4_single_shuf", "R4_k4_spam_shuf", "R4_k4_single_det", "R4_k4_spam_det",
        "R4_k8_single_shuf", "R4_k8_spam_shuf", "R4_k8_single_det", "R4_k8_spam_det",
    ]

    for sc in ("B", "C"):
        rng_lim = random.Random(20261215)
        rng_draw = random.Random(20261228)
        sub_cases = (
            sol_cases if sc == "B" else [
                r for r in sol_cases
                if all("rho" in LIM.get(f"{r['state']['entry'][0]}|{v}", {}) for v in r["state"]["victims"])
            ]
        )
        tasks = []
        for idx, r in enumerate(sub_cases):
            lim, _, _, _ = v3.build_limits(r, LIM, pool_rho, rng_lim, sc)
            sel_seeds = [rng_draw.randrange(1 << 30) for _ in range(SEL_DRAWS)]
            eval_seeds = [rng_draw.randrange(1 << 30) for _ in range(EVAL_DRAWS)]
            tasks.append((idx, r, lim, sel_seeds, eval_seeds))

        with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
            records = list(ex.map(_worker_case, tasks, chunksize=8))

        sc_sum = summarize_scenario(records, rule_names)
        out["scenarios"][sc] = sc_sum
        print(f"\n=== Scenario {sc} (n={sc_sum['n_cases']}, R0={sc_sum['r0_adaptive_harm_sol']} SOL, R0_fail={sc_sum['r0_ord_fail_all_pct']}%) ===", flush=True)
        for rn in ("R1_spam", "R2_Avg_400ms", "R2_Avg_400ms_arb50", "R2_FMAMM_400ms", "R4_k2_spam_shuf", "R4_k8_spam_shuf", "R4_k8_spam_det"):
            rv = sc_sum["rules"][rn]
            cg = rv["common_baseline_r0_user_gain"]
            vt = rv["victim_execution_transitions"]
            oc = rv["opportunity_cost_adjusted_welfare_sol"]
            print(
                f"  {rn:20s} | red={rv['attack_harm_reduction_pct_ci95'][0]:6.2f}% | Pi={rv['attacker_profit_sol']:6.2f} "
                f"| fail={rv['ord_fail_all_pct']:5.2f}/{rv['ord_fail_explicit_limit_pct']:5.2f}% "
                f"| GainBoth={cg['total_filled_both_gain_sol_ci95'][0]:+7.2f} {cg['total_filled_both_gain_sol_ci95'][1:]} "
                f"(V={cg['victim_filled_both_gain_sol']:+.1f}, O={cg['ordinary_filled_both_gain_sol']:+.1f}) "
                f"| vLost={vt['r0_only_lost_fills']:.0f} ({vt['lost_fill_vol_sol']:.0f}S) "
                f"| c1%={oc['c_miss_1.0pct']:+.1f}, c2%={oc['c_miss_2.0pct']:+.1f}",
                flush=True,
            )

    out["runtime_s"] = round(time.time() - t0, 1)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"\nALL DONE -> {a.out} in {out['runtime_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
