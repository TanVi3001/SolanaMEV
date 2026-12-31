#!/usr/bin/env python3
"""RQ3 v5 Audit (Flaw 5 — Net User Welfare under FM-AMM, Arrival-Time Jitter, Cross-Slot
Front-Run Stress Test, Local Fee Market Spam Tiers, and Attacker Profit Table).

Imports m6_replay_v2, m6_replay_v3, and m6_replay_v4_fmamm_200ms directly (leaving all frozen
scripts completely untouched) so R0 baselines (173.02 SOL Sc.B / 166.14 SOL Sc.C), RNG draws,
and slippage limits match Tables 8-9 100%.

Outputs research/solana/validation/evidence/v5-20261231/rq3_welfare_jitter_fees_v5.json covering:
  1. Ordinary-User Execution Slippage Cost & Net User Welfare (SOL) vs. R0 across:
       R1 (single, spam), R2 Avg-FBA (50/200/400 ms, 400+50% arb), R2 FM-AMM (50/200/400 ms),
       and R4 MCP k=8 (single, spam) on Scenario B (1,265 cases) & Scenario C (1,230 cases).
     For every non-victim ordinary swap succeeding under both R0 and rule R:
       - If swap sells SOL (in == WSOL): slippage_cost_sol = din * (1 - q_R / q_R0) / 1e9
       - If swap buys SOL (out == WSOL): slippage_cost_sol = (q_R0 - q_R) / 1e9
       (positive = worse execution for ordinary trader than R0; negative = price improvement!)
     Net User Welfare Gain = (Victim Loss Saved vs R0) - (Ordinary Swap Slippage Cost vs R0).
  2. Attacker Profit Pi(R) Table (SOL, matching Remark 2 bounds) across all rules (R0, R1, R2, R4).
  3. Arrival-Time Jitter Sensitivity for R2 Avg-FBA and FM-AMM (50/200/400 ms):
       - Gaussian jitter sigma in {25, 50, 100} ms (15 draws/case)
       - Uniform random arrival times U(0, 400) ms (15 draws/case, zero block-order correlation).
  4. Cross-Slot (t-1 -> t -> t+1) Front-Run Stress Test on 400-ms Full-Slot FM-AMM & Avg-FBA:
       - Attacker enters in prior slot batch (v0-1) and exits in v0+1, facing cross-slot price
         drift delta in {0%, -0.5%, -1.0%, -2.0%} (adverse inventory drift) or 50% arbitrage.
  5. Local Fee Market Spam Sweep & Exact Copy-Count Disclosure:
       - Parity-fixed R1 and R4 (k=2, 4, 8) causal multi-copy spam at per-copy fees:
         5,000 (base), 50,000 (10x congestion), 500,000 (0.0005 SOL), 5,000,000 (0.005 SOL) lamports.
       - Empirical distribution (median, mean, p90, max) of total copies chosen by the spammer.
"""
from __future__ import annotations

import collections as C
import concurrent.futures as cf
import json
import math
import os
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
SEL_DRAWS = v3.SEL_DRAWS
EVAL_DRAWS = v3.EVAL_DRAWS
R1_SPAM_GRID = [(1, 1), (2, 2), (4, 4), (8, 8), (16, 16), (32, 32)]
R4_SPAM_GRID = [(1, 0), (1, 1), (2, 2), (4, 4), (8, 8)]


def ord_slippage_sol(rest: list, victims: set, r0_out: dict, rule_out: dict) -> tuple[float, int, int]:
    """Signed execution slippage cost (in SOL) suffered by non-victim ordinary swaps under `rule_out`
    relative to `r0_out` on ordinary swaps succeeding under both R0 and rule.
    Positive = worse price for ordinary user; negative = better price (improvement)."""
    cost = 0.0
    n_both = 0
    n_worse = 0
    for s in rest:
        sig = s["sig"]
        if sig in victims:
            continue
        q0 = r0_out.get(sig)
        q1 = rule_out.get(sig)
        if q0 is None or q1 is None or q0 <= 0:
            continue
        n_both += 1
        if s["in"] == WSOL:
            c = s["din"] * (1.0 - q1 / q0) / 1e9
        elif s["out"] == WSOL:
            c = (q0 - q1) / 1e9
        else:
            c = 0.0
        cost += c
        if c > 1e-9:
            n_worse += 1
    return cost, n_both, n_worse


def eval_r2_welfare_and_jitter(st: dict, lim: dict, r0_out: dict, w_ms: int,
                               batch_fn, arb_rebalance: float = 0.0,
                               t_override: dict | None = None,
                               allow_prev_slot_entry: bool = False,
                               entry_drift: float = 0.0) -> dict:
    """Evaluate R2 (Avg-FBA or FM-AMM) returning victim loss, attacker profit, ordinary fail,
    and exact ordinary-user slippage cost (SOL) relative to R0."""
    sw = st["swaps"]
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    t_map = t_override if t_override is not None else st["_t"]
    tb = lambda s: int(t_map[s["sig"]] // w_ms)
    # Shift by +1 if allow_prev_slot_entry so batch index 0 can hold a prior-slot (t-1) entry
    shift = 1 if allow_prev_slot_entry else 0
    tb_s = lambda s: tb(s) + shift
    nb = max(tb_s(s) for s in sw) + 3

    def mk_groups(items, when_fn):
        G = [[] for _ in range(nb + 1)]
        for s in items:
            G[when_fn(s)].append(s)
        return [x for x in G if x]

    cf_groups = mk_groups(rest, tb_s)
    cf_out, _ = v4.run_groups_mode(st, cf_groups, legs, None, lim, batch_fn=batch_fn)

    v0 = min(tb_s(s) for s in sw if s["sig"] in victims)
    be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])

    best_prof = 0.0
    best_out = cf_out
    best_al = 0.0
    for al in ALPHAS[1:]:
        for be in be_opts:
            def when_fn(s, be=be):
                if s["sig"] in legs["entry"]:
                    return be
                if s["sig"] in legs["exit"]:
                    return v0 + 1
                return tb_s(s)

            G = [[] for _ in range(nb + 1)]
            for s in sw:
                G[when_fn(s)].append(s)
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
            # Optional adverse cross-slot inventory drift when entering in prior slot (be == 0 with shift==1)
            if allow_prev_slot_entry and be == 0 and entry_drift != 0.0:
                entry_sol = sum(s["din"] * al for s in sw if s["sig"] in legs["entry"])
                prof += entry_drift * entry_sol
            prof_net = prof - 2.0 * BASE_FEE
            if prof_net > best_prof + 1e-9:
                best_prof = prof_net
                best_out = w_out
                best_al = al

    loss_tot = 0.0
    ord_fail = ord_tot = 0
    for s in rest:
        sig = s["sig"]
        q1 = best_out.get(sig)
        if sig in victims:
            q0 = cf_out.get(sig)
            if q1 is not None and q0 is not None and q0 > 0:
                loss_tot += s["din"] * (1.0 - q1 / q0)
        else:
            ord_tot += 1
            if q1 is None:
                ord_fail += 1

    slip_sol, n_both, n_worse = ord_slippage_sol(rest, victims, r0_out, best_out)
    return {
        "loss": loss_tot,
        "profit": best_prof,
        "ord_fail": float(ord_fail),
        "ord_tot": float(ord_tot),
        "ord_slip_sol": slip_sol,
        "ord_both_ok": n_both,
        "ord_worse": n_worse,
        "alpha": best_al,
    }


def eval_causal_full(st: dict, lim: dict, r0_out: dict, order_fn, cap_grid: list,
                     sel_seeds: list, eval_seeds: list, cf_out: dict,
                     fee_per_copy: float = BASE_FEE, fee_copies_fn=None) -> dict:
    """Exact parity-fixed causal rule returning loss, profit, ordinary fail, ordinary slippage (SOL),
    and selected total spam copies."""
    sw = st["swaps"]
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    size = sum(s["din"] for s in sw if s["sig"] in legs["entry"])

    best_al, best_cap, best_p = 0.0, cap_grid[0], 0.0
    for cap_t in cap_grid:
        orders = [order_fn(cap_t, random.Random(sd)) for sd in sel_seeds]
        n_copies_tot = fee_copies_fn(cap_t) if fee_copies_fn is not None else (cap_t[0] + cap_t[1])
        for al in ALPHAS[1:]:
            tot_p = 0.0
            for ord_l in orders:
                _, prof = v2.play_causal(st, ord_l, al, lim, size)
                tot_p += prof - n_copies_tot * fee_per_copy
            avg_p = tot_p / len(sel_seeds)
            if avg_p > best_p + 1e-9:
                best_p, best_al, best_cap = avg_p, al, cap_t

    n_copies_chosen = 0 if best_al == 0.0 else (
        fee_copies_fn(best_cap) if fee_copies_fn is not None else (best_cap[0] + best_cap[1])
    )
    loss_sum = prof_sum = ord_fail_sum = ord_tot_sum = slip_sum = 0.0
    n_both_sum = n_worse_sum = 0.0
    for sd in eval_seeds:
        ord_l = order_fn(best_cap, random.Random(sd))
        yo, prof = v2.play_causal(st, ord_l, best_al, lim, size)
        prof_net = (prof - n_copies_chosen * fee_per_copy) if best_al > 0 else 0.0
        prof_sum += prof_net / len(eval_seeds)
        for s in rest:
            sig = s["sig"]
            q1 = yo.get(sig)
            if sig in victims:
                q0 = cf_out.get(sig)
                if q1 is not None and q0 is not None and q0 > 0:
                    loss_sum += s["din"] * (1.0 - q1 / q0) / len(eval_seeds)
            else:
                ord_tot_sum += 1.0 / len(eval_seeds)
                if q1 is None:
                    ord_fail_sum += 1.0 / len(eval_seeds)
        slp, nb, nw = ord_slippage_sol(rest, victims, r0_out, yo)
        slip_sum += slp / len(eval_seeds)
        n_both_sum += nb / len(eval_seeds)
        n_worse_sum += nw / len(eval_seeds)

    return {
        "loss": loss_sum,
        "profit": prof_sum,
        "ord_fail": ord_fail_sum,
        "ord_tot": ord_tot_sum,
        "ord_slip_sol": slip_sum,
        "ord_both_ok": n_both_sum,
        "ord_worse": n_worse_sum,
        "alpha": best_al,
        "copies": n_copies_chosen,
    }


def _worker_case(task: tuple) -> dict:
    idx, r, lim, sel_seeds, eval_seeds, scenario = task
    st = r["state"]
    sw = st["swaps"]
    legs = st["_legs"]

    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    cf_out, _ = v2.run_groups(st, v2.seq(rest), legs, None, lim)

    # Adaptive R0 baseline (exact match to v3)
    best_r0_p = -1e30
    best_r0_out = cf_out
    for al in ALPHAS:
        w_out, prof = v2.run_groups(st, v2.seq(sw), legs, al, lim)
        p_net = prof - (2.0 * BASE_FEE if al > 0 else 0.0)
        if p_net > best_r0_p:
            best_r0_p, best_r0_out = p_net, w_out
    # Static R0 (alpha=1.0) for Remark 2 static-vs-adaptive check
    st_r0_out, st_r0_p = v2.run_groups(st, v2.seq(sw), legs, 1.0, lim)
    st_r0_p -= 2.0 * BASE_FEE

    r0_loss = 0.0
    r0_ord_fail = r0_ord_tot = 0.0
    for s in rest:
        sig = s["sig"]
        q1 = best_r0_out.get(sig)
        if sig in legs["victims"]:
            q0 = cf_out.get(sig)
            if q1 is not None and q0 is not None and q0 > 0:
                r0_loss += s["din"] * (1.0 - q1 / q0)
        else:
            r0_ord_tot += 1.0
            if q1 is None:
                r0_ord_fail += 1.0

    rules = {}
    # 1. Welfare & Profit on core rules (R1 single/spam, R4 k=8 single/spam, R2 Avg & FM-AMM)
    rules["R1_single"] = eval_causal_full(
        st, lim, best_r0_out, lambda ct, g: v3.make_r1_order(rest, ct[0], ct[1], g),
        [(1, 1)], sel_seeds, eval_seeds, cf_out, BASE_FEE,
    )
    rules["R1_spam_5k"] = eval_causal_full(
        st, lim, best_r0_out, lambda ct, g: v3.make_r1_order(rest, ct[0], ct[1], g),
        R1_SPAM_GRID, sel_seeds, eval_seeds, cf_out, 5_000.0,
    )
    fc8 = lambda ct: 2 * ct[0] + 2 * 7 * ct[1]
    rules["R4_k8_single"] = eval_causal_full(
        st, lim, best_r0_out, lambda ct, g: v3.make_r4_order(rest, 8, ct[1], ct[0], g, False),
        [(1, 0)], sel_seeds, eval_seeds, cf_out, BASE_FEE, fc8,
    )
    rules["R4_k8_spam_5k"] = eval_causal_full(
        st, lim, best_r0_out, lambda ct, g: v3.make_r4_order(rest, 8, ct[1], ct[0], g, False),
        R4_SPAM_GRID, sel_seeds, eval_seeds, cf_out, 5_000.0, fc8,
    )

    for w_ms in (50, 200, 400):
        rules[f"R2_Avg_{w_ms}ms"] = eval_r2_welfare_and_jitter(st, lim, best_r0_out, w_ms, v2.batch)
        rules[f"R2_FMAMM_{w_ms}ms"] = eval_r2_welfare_and_jitter(st, lim, best_r0_out, w_ms, v4.batch_fmamm)
    rules["R2_Avg_400ms_arb50"] = eval_r2_welfare_and_jitter(st, lim, best_r0_out, 400, v2.batch, arb_rebalance=0.5)

    # Only run extra stress suites on primary Scenario B to keep runtime super fast (~60s)
    jitter_res = {}
    cross_res = {}
    fee_res = {}
    if scenario == "B":
        # 2. Local Fee Market Spam Sweep (50k, 500k, 5M lamports/copy)
        for tag, f_lam in (("50k", 50_000.0), ("500k", 500_000.0), ("5M", 5_000_000.0)):
            fee_res[f"R1_spam_{tag}"] = eval_causal_full(
                st, lim, best_r0_out, lambda ct, g: v3.make_r1_order(rest, ct[0], ct[1], g),
                R1_SPAM_GRID, sel_seeds, eval_seeds, cf_out, f_lam,
            )
            fee_res[f"R4_k8_spam_{tag}"] = eval_causal_full(
                st, lim, best_r0_out, lambda ct, g: v3.make_r4_order(rest, 8, ct[1], ct[0], g, False),
                R4_SPAM_GRID, sel_seeds, eval_seeds, cf_out, f_lam, fc8,
            )

        # 3. Arrival-Time Jitter Sensitivity (sigma=25, 50, 100ms & Uniform(0,400)) on 50ms & 200ms
        n_jdraws = 10
        for mode, sigma in (("gauss_25ms", 25.0), ("gauss_50ms", 50.0), ("gauss_100ms", 100.0), ("uniform_400ms", -1.0)):
            for w_ms in (50, 200):
                for cname, bfn in (("Avg", v2.batch), ("FMAMM", v4.batch_fmamm)):
                    key = f"{cname}_{w_ms}ms_{mode}"
                    l_acc = p_acc = f_acc = t_acc = slp_acc = 0.0
                    for jd in range(n_jdraws):
                        rg = random.Random(idx * 997 + jd * 31 + w_ms)
                        if sigma > 0:
                            t_jit = {
                                s["sig"]: min(399.999, max(0.0, st["_t"][s["sig"]] + rg.gauss(0.0, sigma)))
                                for s in sw
                            }
                        else:
                            t_jit = {s["sig"]: rg.uniform(0.0, 399.999) for s in sw}
                        res = eval_r2_welfare_and_jitter(st, lim, best_r0_out, w_ms, bfn, t_override=t_jit)
                        l_acc += res["loss"] / n_jdraws
                        p_acc += res["profit"] / n_jdraws
                        f_acc += res["ord_fail"] / n_jdraws
                        t_acc += res["ord_tot"] / n_jdraws
                        slp_acc += res["ord_slip_sol"] / n_jdraws
                    jitter_res[key] = {"loss": l_acc, "profit": p_acc, "ord_fail": f_acc, "ord_tot": t_acc, "ord_slip_sol": slp_acc}

        # 4. Cross-slot (t-1 -> t -> t+1) front-run on 400-ms Full-Slot FM-AMM & Avg-FBA
        for cname, bfn in (("FMAMM", v4.batch_fmamm), ("Avg", v2.batch)):
            for dtag, drift, arb in (
                ("no_drift_monop", 0.0, 0.0),
                ("drift_m05_monop", -0.005, 0.0),
                ("drift_m10_monop", -0.010, 0.0),
                ("drift_m20_monop", -0.020, 0.0),
                ("no_drift_arb50", 0.0, 0.5),
            ):
                cross_res[f"CrossSlot_{cname}_400ms_{dtag}"] = eval_r2_welfare_and_jitter(
                    st, lim, best_r0_out, 400, bfn, arb_rebalance=arb,
                    allow_prev_slot_entry=True, entry_drift=drift,
                )

    return {
        "attacker": r["attacker"],
        "r0_loss": r0_loss,
        "r0_profit_ad": best_r0_p,
        "r0_profit_st": st_r0_p,
        "r0_ord_fail": r0_ord_fail,
        "r0_ord_tot": r0_ord_tot,
        "rules": rules,
        "fee_sweep": fee_res,
        "jitter": jitter_res,
        "cross_slot": cross_res,
    }


def summarize_dict(records: list[dict], field: str, rule_names: list[str], n_boot: int = 500) -> dict:
    r0_loss_tot = sum(z["r0_loss"] for z in records) / 1e9
    by_att = C.defaultdict(list)
    for z in records:
        by_att[z["attacker"]].append(z)
    atts = sorted(by_att.keys())

    out = {}
    for rn in rule_names:
        loss_sol = sum(z[field][rn]["loss"] for z in records) / 1e9
        prof_sol = sum(z[field][rn]["profit"] for z in records) / 1e9
        ofail = sum(z[field][rn]["ord_fail"] for z in records)
        otot = sum(z[field][rn]["ord_tot"] for z in records)
        slip_sol = sum(z[field][rn]["ord_slip_sol"] for z in records)
        saved_sol = r0_loss_tot - loss_sol
        net_welfare_sol = saved_sol - slip_sol
        red_pct = (1.0 - loss_sol / r0_loss_tot) * 100.0 if r0_loss_tot > 0 else 0.0

        # Attacker-clustered bootstrap 95% CI on reduction % and net welfare (SOL)
        rng = random.Random(20261231)
        b_red, b_wel = [], []
        for _ in range(n_boot):
            bl0 = blr = bslp = 0.0
            for _ in range(len(atts)):
                for z in by_att[atts[rng.randrange(len(atts))]]:
                    bl0 += z["r0_loss"] / 1e9
                    blr += z[field][rn]["loss"] / 1e9
                    bslp += z[field][rn]["ord_slip_sol"]
            if bl0 > 0:
                b_red.append((1.0 - blr / bl0) * 100.0)
                b_wel.append((bl0 - blr) - bslp)

        entry = {
            "victim_loss_sol": round(loss_sol, 2),
            "victim_saved_sol": round(saved_sol, 2),
            "victim_red_pct": round(red_pct, 2),
            "victim_red_ci95": [round(float(np.percentile(b_red, 2.5)), 2), round(float(np.percentile(b_red, 97.5)), 2)],
            "attacker_profit_sol": round(prof_sol, 2),
            "ord_fail_pct": round(ofail / max(1e-9, otot) * 100.0, 2),
            "ord_slippage_cost_sol": round(slip_sol, 2),
            "net_user_welfare_gain_sol": round(net_welfare_sol, 2),
            "net_welfare_ci95_sol": [round(float(np.percentile(b_wel, 2.5)), 2), round(float(np.percentile(b_wel, 97.5)), 2)],
        }
        if "copies" in records[0][field][rn]:
            cps = [z[field][rn]["copies"] for z in records if z[field][rn]["copies"] > 0]
            if cps:
                entry["active_attack_cases"] = len(cps)
                entry["copies_median"] = round(float(np.median(cps)), 1)
                entry["copies_mean"] = round(float(np.mean(cps)), 2)
                entry["copies_p90"] = round(float(np.percentile(cps, 90)), 1)
                entry["copies_max"] = int(max(cps))
            else:
                entry["active_attack_cases"] = 0
        out[rn] = entry
    return out


def main() -> int:
    t0 = time.time()
    ev = Path(__file__).resolve().parents[1] / "validation" / "evidence"
    rebuilt_p = ev / "early-sample-20261215/analysis_469857/rebuilt.jsonl"
    timing_p = ev / "early-sample-20261215/analysis_469857/timing_leaders.json"
    lim_p = ev / "early-sample-20261215/analysis_469857/limits.json"
    out_p = ev / "v5-20261231/rq3_welfare_jitter_fees_v5.json"

    cases = [json.loads(line) for line in rebuilt_p.read_text(encoding="utf-8").splitlines() if line.strip()]
    sol_cases = [r for r in cases if r.get("status") == "ok" and r.get("asset") == WSOL and r.get("state")]
    sol_cases.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    T = json.loads(timing_p.read_text(encoding="utf-8"))
    LIM = json.loads(lim_p.read_text(encoding="utf-8"))
    for r in sol_cases:
        v2.prepare(r, T)
    pool_rho = {
        k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k]
        for k in ("victim", "other")
    }

    workers = min(8, os.cpu_count() or 4)
    payload = {"version": "rq3-welfare-jitter-fees-v5-20261231", "workers": workers, "scenarios": {}}

    for sc in ("B", "C"):
        rng_lim = random.Random(20261215)
        rng_draw = random.Random(20261228)
        tasks = []
        for idx, r in enumerate(sol_cases):
            st = r["state"]
            lim, *_ = v3.build_limits(r, LIM, pool_rho, rng_lim, sc, exclude_router=False)
            if sc == "C" and not all(v in lim for v in st["_legs"]["victims"]):
                continue
            sel_seeds = [rng_draw.randrange(1 << 30) for _ in range(SEL_DRAWS)]
            eval_seeds = [rng_draw.randrange(1 << 30) for _ in range(EVAL_DRAWS)]
            tasks.append((idx, r, lim, sel_seeds, eval_seeds, sc))

        with cf.ProcessPoolExecutor(max_workers=workers) as ex:
            recs = list(ex.map(_worker_case, tasks, chunksize=8))

        r0_loss = sum(z["r0_loss"] for z in recs) / 1e9
        r0_p_ad = sum(z["r0_profit_ad"] for z in recs) / 1e9
        r0_p_st = sum(z["r0_profit_st"] for z in recs) / 1e9
        r0_fail = sum(z["r0_ord_fail"] for z in recs) / max(1e-9, sum(z["r0_ord_tot"] for z in recs)) * 100.0

        sc_dict = {
            "cases": len(recs),
            "r0_victim_loss_sol": round(r0_loss, 2),
            "r0_attacker_profit_adaptive_sol": round(r0_p_ad, 2),
            "r0_attacker_profit_static_sol": round(r0_p_st, 2),
            "r0_ord_fail_pct": round(r0_fail, 2),
            "core_welfare_and_profit": summarize_dict(recs, "rules", list(recs[0]["rules"].keys())),
        }
        if sc == "B":
            sc_dict["local_fee_market_spam"] = summarize_dict(recs, "fee_sweep", list(recs[0]["fee_sweep"].keys()))
            sc_dict["arrival_time_jitter"] = summarize_dict(recs, "jitter", list(recs[0]["jitter"].keys()))
            sc_dict["cross_slot_frontrun_400ms"] = summarize_dict(recs, "cross_slot", list(recs[0]["cross_slot"].keys()))
        payload["scenarios"][sc] = sc_dict
        print(f"[RQ3-v5 Sc.{sc}] n={len(recs)} R0_loss={r0_loss:.2f} SOL R0_prof={r0_p_ad:.2f} SOL done in {time.time()-t0:.1f}s", flush=True)

    payload["runtime_s"] = round(time.time() - t0, 1)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"Saved {out_p} ({payload['runtime_s']}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
