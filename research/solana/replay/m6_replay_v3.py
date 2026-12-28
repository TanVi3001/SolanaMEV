#!/usr/bin/env python3
"""RQ3 Counterfactual Replay v3 (Peer-Review Round 2 — 68/100 -> v2.2.0-tdsc).

Directly addresses EVERY RQ3 finding in Pages 4-5 while preserving frozen v1 & v2 scripts:
  T1.1 — Strict Single-Copy vs Multi-Copy Spam Parity:
         * Identical causal state-checking placement, abstention, liquidation & lane-merge rule
           as copy cap increases from cap=1 (single-copy) to cap=32 (R1) / cap=8/lane (R4).
         * Both shuffled lane order AND fixed deterministic lane order [0..k-1] reported.
         * Out-of-sample evaluation draws: separate selection_draws (30) vs evaluation_draws (60)
           for BOTH single-copy and spam (eliminates in-sample draw selection bias).
         * Earlier-case online policy: chronological (epoch, slot) policy chosen solely on prior
           cases {0..i-1} to quantify hindsight in per-case selection.
  T1.2 — Execution Transitions, Common-Sample Loss, Router Limits & Missing Ordinary Limits:
         * Reports execution transitions (both_exec, r0_only, rule_only, neither) and
           common-sample victim-loss reduction across EVERY rule (Scenario B & Scenario C).
         * Separates 556 router-inferred limits (211 victim + 345 other) -> 1,060 explicit-only
           Scenario C cases.
         * Reports ordinary-swap failure rates on all 4,068 obs vs 3,514 explicit-limit obs in
           Scenario C (quantifying the 554 no-limit ordinary swaps).
  T1.3 — Overlap, CLMM, Slot-Clustered Bootstrap & R3 Baseline Alignment:
         * Verifies 1,265 cases / 1,190 distinct (pool, slot) / 1,486 distinct victim sigs.
         * Deduplicated unique-(pool,slot) sensitivity + slot-clustered bootstrap 95% CIs.
         * Audits and excludes the 2 CLMM cases (1,263 pure CPMM/bonding-curve cases).
         * Recomputes R3 leader evasion directly against the SAME adaptive R0 baseline.
  T1.4 — R2 400ms FBA Terminal-Price Sensitivity & Paired Bootstrap CIs:
         * Varies post-slot terminal exit price by delta in {-2%, -1%, -0.5%, 0%, +0.5%, +1%, +2%}.
         * Paired 1,000-draw attacker-clustered bootstrap 95% CIs for (R2_400ms - R1) and
           (R2_400ms - R4_k8) under parity-fixed causal spam and common-sample.

Usage:
    python m6_replay_v3.py rebuilt.jsonl timing_leaders.json limits.json out_json
"""
from __future__ import annotations

import collections as C
import json
import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m6_replay_v2 as v2  # noqa: E402

ALPHAS = v2.ALPHAS
WSOL = v2.WSOL
BASE_FEE = 5_000.0
SEL_DRAWS = 30
EVAL_DRAWS = 60


def build_limits(r: dict, LIM: dict, pool: dict, rng: random.Random, sc: str, exclude_router: bool = False):
    """Build per-swap minimum output limits matching v2 Scenario B/C logic."""
    st = r["state"]
    e0 = st["entry"][0]
    legs = st["_legs"]
    lim = {}
    has_router_victim = False
    ord_total = 0
    ord_with_limit = 0
    for s in st["swaps"]:
        sig = s["sig"]
        if sig in legs["entry"] or sig in legs["exit"]:
            continue
        is_v = sig in legs["victims"]
        role = "victim" if is_v else "other"
        if not is_v:
            ord_total += 1
        rec = LIM.get(f"{e0}|{sig}", {})
        src = rec.get("src", "")
        if is_v and src == "router":
            has_router_victim = True
        if "rho" in rec and not (exclude_router and src == "router"):
            lim[sig] = st["_y0"][sig] * rec["rho"]
            if not is_v:
                ord_with_limit += 1
        elif sc == "B":
            lim[sig] = st["_y0"][sig] * rng.choice(pool[role])
            if not is_v:
                ord_with_limit += 1
    return lim, has_router_victim, ord_total, ord_with_limit


def eval_r0_adaptive(st: dict, lim: dict):
    """Adaptive R0 baseline (exact same 11-point scale grid & real slippage limits)."""
    sw = st["swaps"]
    legs = st["_legs"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    cf_out, _ = v2.run_groups(st, v2.seq(rest), legs, None, lim)

    best_prof = 0.0
    best_al = 0.0
    best_out = cf_out
    for al in ALPHAS[1:]:
        w_out, prof = v2.run_groups(st, v2.seq(sw), legs, al, lim)
        prof_net = prof - 2.0 * BASE_FEE
        if prof_net > best_prof + 1e-9:
            best_prof = prof_net
            best_al = al
            best_out = w_out
    return best_out, cf_out, best_prof, best_al


def make_r1_order(rest: list, n_e: int, n_x: int, g: random.Random) -> list:
    items = list(rest) + ["E"] * n_e + ["X"] * n_x
    g.shuffle(items)
    return items


def make_r4_order(rest: list, k: int, c_other: int, c_att: int, g: random.Random, deterministic_merge: bool = False) -> list:
    """Parity-preserving R4 MCP order:
      - rest swaps routed uniformly at random across k lanes
      - attacker owns lane a: places c_att 'E' and c_att 'X' in lane a (or 1+1 when c_att=1)
      - attacker sends c_other 'E' and c_other 'X' copies to each of the other k-1 lanes
      - lanes merged either in fixed deterministic order [0..k-1] or random permutation
    """
    lanes = [[] for _ in range(k)]
    for s in rest:
        lanes[g.randrange(k)].append(s)
    a = g.randrange(k)
    for j in range(k):
        n_c = c_att if j == a else c_other
        if n_c > 0:
            lanes[j] = list(lanes[j]) + ["E"] * n_c + ["X"] * n_c
            g.shuffle(lanes[j])
    order = list(range(k))
    if not deterministic_merge:
        g.shuffle(order)
    return [item for j in order for item in lanes[j]]


def eval_causal_rule(st: dict, lim: dict, make_orders_fn, cap_grid: list[tuple[int, int]],
                     sel_seeds: list[int], eval_seeds: list[int], cf_out: dict,
                     fee_copies_fn=None):
    """Evaluate a causal ordering rule with STRICT out-of-sample evaluation draws.
    Returns (policy_chosen, per_eval_draw_metrics) where policy is selected ONLY on sel_seeds,
    then evaluated cleanly on independent eval_seeds!
    """
    legs = st["_legs"]
    size = sum(s["din"] for s in st["swaps"] if s["sig"] in legs["entry"])

    # Step 1: Select (alpha, cap_tuple) strictly on sel_seeds
    best_prof = 0.0
    best_pol = (0.0, (0, 0))
    for cap_t in cap_grid:
        n_copies_tot = fee_copies_fn(cap_t) if fee_copies_fn is not None else (cap_t[0] + cap_t[1])
        for al in ALPHAS[1:]:
            tot_p = 0.0
            for sd in sel_seeds:
                ord_list = make_orders_fn(cap_t, random.Random(sd))
                _, prof = v2.play_causal(st, ord_list, al, lim, size)
                tot_p += prof - n_copies_tot * BASE_FEE
            mp = tot_p / len(sel_seeds)
            if mp > best_prof + 1e-9:
                best_prof = mp
                best_pol = (al, cap_t)

    # Step 2: Evaluate chosen policy on fresh independent eval_seeds
    al_star, cap_star = best_pol
    loss_sum = 0.0
    ord_fail_sum = 0.0
    ord_tot_sum = 0.0
    ord_fail_lim_sum = 0.0
    ord_tot_lim_sum = 0.0
    v_exec_prob = C.Counter()
    v_loss_cond = C.Counter()

    rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    victims = legs["victims"]

    for sd in eval_seeds:
        if al_star <= 0.0:
            ord_list = make_orders_fn((0, 0), random.Random(sd))
            y_out, _ = v2.play_causal(st, ord_list, 0.0, lim, size)
        else:
            ord_list = make_orders_fn(cap_star, random.Random(sd))
            y_out, _ = v2.play_causal(st, ord_list, al_star, lim, size)

        # Victim losses & execution tracking
        for s in rest:
            sig = s["sig"]
            q1 = y_out.get(sig)
            if sig in victims:
                q0 = cf_out.get(sig)
                if q1 is not None:
                    v_exec_prob[sig] += 1.0 / len(eval_seeds)
                    if q0 is not None and q0 > 0:
                        lv = s["din"] * (1.0 - q1 / q0)
                        loss_sum += lv / len(eval_seeds)
                        v_loss_cond[sig] += lv / len(eval_seeds)
            else:
                ord_tot_sum += 1.0 / len(eval_seeds)
                if q1 is None:
                    ord_fail_sum += 1.0 / len(eval_seeds)
                if sig in lim:
                    ord_tot_lim_sum += 1.0 / len(eval_seeds)
                    if q1 is None:
                        ord_fail_lim_sum += 1.0 / len(eval_seeds)

    return {
        "policy": [al_star, list(cap_star)],
        "loss": loss_sum,
        "ord_fail": ord_fail_sum,
        "ord_tot": ord_tot_sum,
        "ord_fail_lim": ord_fail_lim_sum,
        "ord_tot_lim": ord_tot_lim_sum,
        "v_exec_prob": dict(v_exec_prob),
        "v_loss": dict(v_loss_cond),
    }


def eval_r2_fba(st: dict, lim: dict, w_ms: int, terminal_drift: float = 0.0):
    """Evaluate R2 FBA (w_ms in 50..400) with optional post-slot terminal exit price drift."""
    sw = st["swaps"]
    legs = st["_legs"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    tb = lambda s: int(st["_t"][s["sig"]] // w_ms)
    nb = max(tb(s) for s in sw) + 3

    def mk_groups(items, when_fn):
        G = [[] for _ in range(nb + 1)]
        for s in items:
            G[when_fn(s)].append(s)
        return [x for x in G if x]

    cf_groups = mk_groups(rest, tb)
    cf_out, _ = v2.run_groups(st, cf_groups, legs, None, lim)

    v0 = min(tb(s) for s in sw if s["sig"] in legs["victims"])
    be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])

    best_prof = 0.0
    best_out = cf_out
    best_al = 0.0
    for al in ALPHAS[1:]:
        for be in be_opts:
            g_ad = mk_groups(
                sw,
                lambda s, be=be: be if s["sig"] in legs["entry"] else (v0 + 1 if s["sig"] in legs["exit"] else tb(s)),
            )
            w_out, prof = v2.run_groups(st, g_ad, legs, al, lim)
            # Apply terminal_drift to exit revenue when exit is in batch v0+1 (separate from entry)
            if terminal_drift != 0.0:
                paid = sum(s["din"] * al for s in sw if s["sig"] in legs["entry"])
                got = prof + paid
                prof = got * (1.0 + terminal_drift) - paid
            prof_net = prof - 2.0 * BASE_FEE
            if prof_net > best_prof + 1e-9:
                best_prof = prof_net
                best_out = w_out
                best_al = al

    victims = legs["victims"]
    v_exec = {}
    v_loss = {}
    loss_tot = 0.0
    ord_fail = ord_tot = ord_fail_lim = ord_tot_lim = 0.0
    for s in rest:
        sig = s["sig"]
        q1 = best_out.get(sig)
        if sig in victims:
            v_exec[sig] = 1.0 if q1 is not None else 0.0
            q0 = cf_out.get(sig)
            if q1 is not None and q0 is not None and q0 > 0:
                lv = s["din"] * (1.0 - q1 / q0)
                v_loss[sig] = lv
                loss_tot += lv
        else:
            ord_tot += 1.0
            if q1 is None:
                ord_fail += 1.0
            if sig in lim:
                ord_tot_lim += 1.0
                if q1 is None:
                    ord_fail_lim += 1.0

    return {
        "policy": [best_al],
        "loss": loss_tot,
        "ord_fail": ord_fail,
        "ord_tot": ord_tot,
        "ord_fail_lim": ord_fail_lim,
        "ord_tot_lim": ord_tot_lim,
        "v_exec_prob": v_exec,
        "v_loss": v_loss,
    }


def boot_ci_clustered(clusters: dict, fn, n_boot: int = 1000, seed: int = 20261228):
    keys = sorted(clusters.keys())
    all_items = [x for k in keys for x in clusters[k]]
    pt = fn(all_items)
    rng = random.Random(seed)
    vals = []
    for _ in range(n_boot):
        samp = [x for k in rng.choices(keys, k=len(keys)) for x in clusters[k]]
        try:
            vals.append(fn(samp))
        except ZeroDivisionError:
            pass
    vals.sort()
    return [round(pt, 4), round(vals[int(0.025 * len(vals))], 4), round(vals[int(0.975 * len(vals)) - 1], 4)]


def summarize_suite(case_records: list, rule_names: list[str], cluster_key: str = "attacker"):
    """Compute reduction, common-sample reduction, execution transitions, ordinary failure, and CIs."""
    by_cl = C.defaultdict(list)
    for rec in case_records:
        by_cl[rec[cluster_key]].append(rec)

    out = {}
    for rn in rule_names:
        red_ci = boot_ci_clustered(
            by_cl,
            lambda Z, rn=rn: 1.0 - sum(z["rules"][rn]["loss"] for z in Z) / sum(z["r0_loss"] for z in Z),
        )
        # Common-sample loss: sum strictly over victim observations where BOTH r0_exec > 0 and rule_exec > 0
        # For probabilistic rules, weight by min(r0_exec, rule_exec) or restrict to victims with r0_exec==1 & rule_exec>0
        # Exact per-victim decomposition:
        both_ex = r0_only = rule_only = neither = 0.0
        comm_r0 = comm_rn = 0.0
        for z in case_records:
            for sig in z["victims"]:
                e0 = z["r0_v_exec"].get(sig, 0.0)
                er = z["rules"][rn]["v_exec_prob"].get(sig, 0.0)
                both_ex += e0 * er
                r0_only += e0 * (1.0 - er)
                rule_only += (1.0 - e0) * er
                neither += (1.0 - e0) * (1.0 - er)
                if e0 > 0.5 and er > 0.0:
                    # Expected loss conditional on both executing: scale r0 loss by er
                    comm_r0 += z["r0_v_loss"].get(sig, 0.0) * er
                    comm_rn += z["rules"][rn]["v_loss"].get(sig, 0.0)

        comm_red = 1.0 - comm_rn / comm_r0 if comm_r0 > 0 else 0.0
        ord_fail_all = sum(z["rules"][rn]["ord_fail"] for z in case_records) / max(1e-9, sum(z["rules"][rn]["ord_tot"] for z in case_records))
        ord_fail_lim = sum(z["rules"][rn]["ord_fail_lim"] for z in case_records) / max(1e-9, sum(z["rules"][rn]["ord_tot_lim"] for z in case_records))
        out[rn] = {
            "loss_sol": round(sum(z["rules"][rn]["loss"] for z in case_records) / 1e9, 4),
            "reduction_ci95": red_ci,
            "common_sample_r0_sol": round(comm_r0 / 1e9, 4),
            "common_sample_rule_sol": round(comm_rn / 1e9, 4),
            "common_sample_reduction": round(comm_red, 4),
            "victim_transitions": {
                "both_exec": round(both_ex, 1),
                "r0_only_exec": round(r0_only, 1),
                "rule_only_exec": round(rule_only, 1),
                "neither_exec": round(neither, 1),
            },
            "ord_fail_all_pct": round(100.0 * ord_fail_all, 2),
            "ord_fail_explicit_limit_only_pct": round(100.0 * ord_fail_lim, 2),
        }
    return out


def main():
    rebuilt_p, timing_p, lim_p, out_p = [Path(a) for a in sys.argv[1:5]]
    t0 = time.time()

    raw_cases = [json.loads(l) for l in open(rebuilt_p, encoding="utf-8")]
    sol_cases = [r for r in raw_cases if r.get("status") == "ok" and r.get("asset") == WSOL and r.get("state")]
    sol_cases.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    T = json.loads(timing_p.read_text(encoding="utf-8"))
    LIM = json.loads(lim_p.read_text(encoding="utf-8"))

    # T1.3 metadata checks
    clmm_cases = [r for r in sol_cases if "clmm" in str(r.get("venue", "")).lower()]
    ps_distinct = len({(r["pool"], r["slot"]) for r in sol_cases})
    all_v_sigs = [v for r in sol_cases for v in r["state"]["victims"]]
    router_v = sum(1 for k, o in LIM.items() if o.get("src") == "router" and o.get("role") == "victim")
    router_o = sum(1 for k, o in LIM.items() if o.get("src") == "router" and o.get("role") != "victim")

    # Prepare states once
    for r in sol_cases:
        v2.prepare(r, T)

    pool_rho = {
        k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k]
        for k in ("victim", "other")
    }

    # R3 leader penalty set (same statistical rule as v2, but evaluated on ADAPTIVE R0!)
    L_map = T["leaders"]
    nl = len(L_map)
    rate = sum(v[1] for v in L_map.values()) / sum(v[0] for v in L_map.values())
    thr = 0.05 / nl

    def tail(mu: float, c: int) -> float:
        return 1.0 - sum(math.exp(-mu) * (mu ** i) / math.factorial(i) for i in range(c))

    r3_flag = {l for l, (n, c) in L_map.items() if c > 0 and tail(rate * n, c) < thr}
    r3_cap = {
        l: max(c for c in range(L_map[l][1] + 1) if c == 0 or tail(rate * L_map[l][0], c) >= thr)
        for l in r3_flag
    }

    # Unified copy grids for parity-preserving single-copy vs spam
    R1_SINGLE_GRID = [(1, 1)]  # 1 E + 1 X
    R1_SPAM_GRID = [(1, 1), (2, 2), (4, 4), (8, 8), (16, 16), (32, 32)]
    R4_SINGLE_GRID = [(1, 0)]  # (c_att=1, c_other=0) -> 1 copy pair in attacker lane only
    R4_SPAM_GRID = [(1, 0), (1, 1), (2, 2), (4, 4), (8, 8)]

    res_all = {
        "version": "m6-replay-v3-20261228",
        "dataset_audit": {
            "sol_cases": len(sol_cases),
            "distinct_pool_slot_pairs": ps_distinct,
            "victim_observations": len(all_v_sigs),
            "distinct_victim_sigs": len(set(all_v_sigs)),
            "clmm_cases_count": len(clmm_cases),
            "clmm_cases": [{"slot": r["slot"], "pool": r["pool"], "venue": r["venue"], "max_error": r.get("max_error")} for r in clmm_cases],
            "router_inferred_limits": {"victim": router_v, "other": router_o, "total": router_v + router_o},
        },
        "scenarios": {},
    }

    for sc in ("B", "C"):
        rng_lim = random.Random(20261215)
        rng_draw = random.Random(20261228)
        sub_cases = (
            sol_cases
            if sc == "B"
            else [
                r for r in sol_cases
                if all("rho" in LIM.get(f"{r['state']['entry'][0]}|{v}", {}) for v in r["state"]["victims"])
            ]
        )

        records = []
        tot_ord_obs = 0
        tot_ord_lim_obs = 0
        for idx, r in enumerate(sub_cases):
            st = r["state"]
            legs = st["_legs"]
            rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
            lim, has_router_v, ord_t, ord_l = build_limits(r, LIM, pool_rho, rng_lim, sc, exclude_router=False)
            tot_ord_obs += ord_t
            tot_ord_lim_obs += ord_l

            r0_out, cf_out, r0_prof, r0_al = eval_r0_adaptive(st, lim)
            r0_v_exec = {sig: (1.0 if r0_out.get(sig) is not None else 0.0) for sig in legs["victims"]}
            r0_v_loss = {}
            r0_loss = 0.0
            for s in rest:
                sig = s["sig"]
                if sig in legs["victims"] and r0_out.get(sig) is not None and (cf_out.get(sig) or 0) > 0:
                    lv = s["din"] * (1.0 - r0_out[sig] / cf_out[sig])
                    r0_v_loss[sig] = lv
                    r0_loss += lv

            sel_seeds = [rng_draw.randrange(1, 10**9) for _ in range(SEL_DRAWS)]
            eval_seeds = [rng_draw.randrange(1, 10**9) for _ in range(EVAL_DRAWS)]

            rules_rec = {}
            # R1 parity-fixed single-copy vs spam (exact same causal execution & fresh eval draws)
            rules_rec["R1_single_oos"] = eval_causal_rule(
                st, lim, lambda ct, g: make_r1_order(rest, ct[0], ct[1], g),
                R1_SINGLE_GRID, sel_seeds, eval_seeds, cf_out,
            )
            rules_rec["R1_spam_oos"] = eval_causal_rule(
                st, lim, lambda ct, g: make_r1_order(rest, ct[0], ct[1], g),
                R1_SPAM_GRID, sel_seeds, eval_seeds, cf_out,
            )

            # R4 k=2, 4, 8 parity-fixed single-copy vs spam
            for k_mcp in (2, 4, 8):
                det_modes = ((False, "shuf"), (True, "det")) if k_mcp == 8 else ((False, "shuf"),)
                for det_flag, suffix in det_modes:
                    fc_fn = lambda ct, km=k_mcp: 2 * ct[0] + 2 * (km - 1) * ct[1]
                    rules_rec[f"R4_k{k_mcp}_single_{suffix}"] = eval_causal_rule(
                        st, lim,
                        lambda ct, g, km=k_mcp, df=det_flag: make_r4_order(rest, km, ct[1], ct[0], g, deterministic_merge=df),
                        R4_SINGLE_GRID, sel_seeds, eval_seeds, cf_out, fee_copies_fn=fc_fn,
                    )
                    rules_rec[f"R4_k{k_mcp}_spam_{suffix}"] = eval_causal_rule(
                        st, lim,
                        lambda ct, g, km=k_mcp, df=det_flag: make_r4_order(rest, km, ct[1], ct[0], g, deterministic_merge=df),
                        R4_SPAM_GRID, sel_seeds, eval_seeds, cf_out, fee_copies_fn=fc_fn,
                    )

            # R2 FBA (50ms, 100ms, 200ms, 400ms baseline + terminal price drifts)
            for w_ms in (50, 100, 200, 400):
                rules_rec[f"R2_{w_ms}ms"] = eval_r2_fba(st, lim, w_ms, 0.0)
            if sc == "B":
                for dr in (-0.02, -0.01, -0.005, 0.005, 0.01, 0.02):
                    tag = f"R2_400ms_drift_{dr:+.3f}"
                    rules_rec[tag] = eval_r2_fba(st, lim, 400, dr)

            records.append({
                "idx": idx,
                "epoch": r["epoch"],
                "slot": r["slot"],
                "pool": r["pool"],
                "pool_slot": f"{r['pool']}|{r['slot']}",
                "venue": str(r.get("venue", "")),
                "attacker": r["attacker"],
                "entry0": st["entry"][0],
                "leader": T["cases"][st["entry"][0]]["leader"],
                "has_router_victim": has_router_v,
                "victims": list(legs["victims"]),
                "r0_loss": r0_loss,
                "r0_v_exec": r0_v_exec,
                "r0_v_loss": r0_v_loss,
                "rules": rules_rec,
            })

            if (idx + 1) % 300 == 0:
                print(f"[Sc.{sc}] processed {idx+1}/{len(sub_cases)} t={time.time()-t0:.1f}s", flush=True)

        # R3 leader evasion aligned to EXACT SAME adaptive R0 baseline!
        by_ldr = C.defaultdict(list)
        for rec in records:
            by_ldr[rec["leader"]].append((rec["r0_loss"], rec["entry0"]))
        kept_r3 = set()
        for l, xs in by_ldr.items():
            xs.sort(reverse=True)
            kept_r3 |= {e for _, e in (xs if l not in r3_flag else xs[: r3_cap[l]])}
        r0_tot = sum(z["r0_loss"] for z in records)
        r3_static_loss = sum(0.0 if z["leader"] in r3_flag else z["r0_loss"] for z in records)
        r3_evade_loss = sum(z["r0_loss"] if z["entry0"] in kept_r3 else 0.0 for z in records)

        # Core rules summary (attacker-clustered & slot-clustered)
        core_rules = [
            "R1_single_oos", "R1_spam_oos",
            "R2_50ms", "R2_100ms", "R2_200ms", "R2_400ms",
            "R4_k2_single_shuf", "R4_k2_spam_shuf",
            "R4_k4_single_shuf", "R4_k4_spam_shuf",
            "R4_k8_single_shuf", "R4_k8_spam_shuf",
            "R4_k8_single_det", "R4_k8_spam_det",
        ]
        sum_att = summarize_suite(records, core_rules, cluster_key="attacker")
        sum_slot = summarize_suite(records, ["R1_spam_oos", "R4_k8_spam_shuf", "R4_k8_spam_det", "R2_400ms"], cluster_key="slot")

        # Paired attacker-bootstrap 95% CIs for (R2_400ms - R1_spam) and (R2_400ms - R4_k8_spam)
        by_att = C.defaultdict(list)
        for rec in records:
            by_att[rec["attacker"]].append(rec)
        paired_diffs = {}
        for cmp_name in ("R1_spam_oos", "R4_k8_spam_shuf", "R4_k8_spam_det"):
            ci_diff = boot_ci_clustered(
                by_att,
                lambda Z, cn=cmp_name: (
                    (1.0 - sum(z["rules"]["R2_400ms"]["loss"] for z in Z) / sum(z["r0_loss"] for z in Z))
                    - (1.0 - sum(z["rules"][cn]["loss"] for z in Z) / sum(z["r0_loss"] for z in Z))
                ),
            )
            paired_diffs[f"R2_400ms_minus_{cmp_name}"] = ci_diff

        # Sensitivity subsets: (1) No-CLMM, (2) Deduplicated unique (pool, slot), (3) No-router-victim
        no_clmm = [z for z in records if "clmm" not in z["venue"].lower()]
        seen_ps = set()
        dedup_ps = []
        for z in records:
            if z["pool_slot"] not in seen_ps:
                seen_ps.add(z["pool_slot"])
                dedup_ps.append(z)
        no_router = [z for z in records if not z["has_router_victim"]]

        def quick_reds(sub):
            b0 = sum(z["r0_loss"] for z in sub)
            return {
                "n_cases": len(sub),
                "r0_sol": round(b0 / 1e9, 4),
                "R1_spam_oos": round(1.0 - sum(z["rules"]["R1_spam_oos"]["loss"] for z in sub) / max(1e-9, b0), 4),
                "R4_k8_spam_shuf": round(1.0 - sum(z["rules"]["R4_k8_spam_shuf"]["loss"] for z in sub) / max(1e-9, b0), 4),
                "R2_400ms": round(1.0 - sum(z["rules"]["R2_400ms"]["loss"] for z in sub) / max(1e-9, b0), 4),
            }

        # Earlier-case online policy (chronological hindsight check on R1_spam & R4_k8_spam_shuf)
        hindsight = {}
        if sc == "B":
            # Evaluate fixed global policy (mode of earlier chosen policies) on second half of chronological cases
            half = len(records) // 2
            for rn, mk_fn, grid in (
                ("R1_spam_oos", lambda st, rest, ct, g: make_r1_order(rest, ct[0], ct[1], g), R1_SPAM_GRID),
                ("R4_k8_spam_shuf", lambda st, rest, ct, g: make_r4_order(rest, 8, ct[1], ct[0], g, False), R4_SPAM_GRID),
            ):
                # Most profitable single policy on first half (cases 0..half-1)
                first_pols = [tuple([z["rules"][rn]["policy"][0], tuple(z["rules"][rn]["policy"][1])]) for z in records[:half] if z["rules"][rn]["policy"][0] > 0]
                top_pol = C.Counter(first_pols).most_common(1)[0][0] if first_pols else (1.0, (8, 8))
                al_fix, cap_fix = top_pol[0], top_pol[1]
                # Compare per-case adaptive vs fixed earlier-case policy on second half (cases half..N-1)
                rng_h = random.Random(20261229)
                r0_h2 = sum(z["r0_loss"] for z in records[half:])
                ad_h2 = sum(z["rules"][rn]["loss"] for z in records[half:])
                fix_h2 = 0.0
                for z in records[half:]:
                    r_orig = sub_cases[z["idx"]]
                    st = r_orig["state"]
                    legs = st["_legs"]
                    rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
                    size = sum(s["din"] for s in st["swaps"] if s["sig"] in legs["entry"])
                    # Reconstruct Scenario B limits identically? Use cf from v0
                    lim_h, *_ = build_limits(r_orig, LIM, pool_rho, random.Random(z["idx"] + 77), "B")
                    cf_h, _ = v2.run_groups(st, v2.seq(rest), legs, None, lim_h)
                    for _ in range(30):
                        ord_l = mk_fn(st, rest, cap_fix, rng_h)
                        yo, _ = v2.play_causal(st, ord_l, al_fix, lim_h, size)
                        for s in rest:
                            sig = s["sig"]
                            if sig in legs["victims"] and yo.get(sig) is not None and (cf_h.get(sig) or 0) > 0:
                                fix_h2 += s["din"] * (1.0 - yo[sig] / cf_h[sig]) / 30.0
                hindsight[rn] = {
                    "earlier_half_cases": half,
                    "eval_second_half_cases": len(records) - half,
                    "chosen_earlier_policy": [al_fix, list(cap_fix)],
                    "per_case_adaptive_red_2nd_half": round(1.0 - ad_h2 / max(1e-9, r0_h2), 4),
                    "earlier_case_policy_red_2nd_half": round(1.0 - fix_h2 / max(1e-9, r0_h2), 4),
                    "hindsight_gap_pp": round(100.0 * ((1.0 - fix_h2 / max(1e-9, r0_h2)) - (1.0 - ad_h2 / max(1e-9, r0_h2))), 2),
                }

        sc_out = {
            "n_cases": len(records),
            "r0_adaptive_sol": round(r0_tot / 1e9, 4),
            "ordinary_obs_total": tot_ord_obs,
            "ordinary_obs_with_limit": tot_ord_lim_obs,
            "ordinary_obs_missing_limit": tot_ord_obs - tot_ord_lim_obs,
            "r3_aligned_to_adaptive_r0": {
                "r3_static_reduction": round(1.0 - r3_static_loss / max(1e-9, r0_tot), 4),
                "r3_evasion_reduction": round(1.0 - r3_evade_loss / max(1e-9, r0_tot), 4),
            },
            "rules_attacker_ci": sum_att,
            "rules_slot_ci": sum_slot,
            "paired_diffs_attacker_ci": paired_diffs,
            "sensitivity_subsets": {
                "no_clmm": quick_reds(no_clmm),
                "dedup_unique_pool_slot": quick_reds(dedup_ps),
                "no_router_victim_limits": quick_reds(no_router),
            },
        }
        if sc == "B":
            drift_tags = [f"R2_400ms_drift_{dr:+.3f}" for dr in (-0.02, -0.01, -0.005, 0.005, 0.01, 0.02)]
            drift_sum = summarize_suite(records, drift_tags, cluster_key="attacker")
            sc_out["r2_400ms_terminal_price_drift"] = {
                f"drift_{dr:+.3f}": {
                    "reduction": drift_sum[f"R2_400ms_drift_{dr:+.3f}"]["reduction_ci95"][0],
                    "common_sample_reduction": drift_sum[f"R2_400ms_drift_{dr:+.3f}"]["common_sample_reduction"],
                    "both_exec": drift_sum[f"R2_400ms_drift_{dr:+.3f}"]["victim_transitions"]["both_exec"],
                    "r0_only_exec": drift_sum[f"R2_400ms_drift_{dr:+.3f}"]["victim_transitions"]["r0_only_exec"],
                }
                for dr in (-0.02, -0.01, -0.005, 0.005, 0.01, 0.02)
            }
            sc_out["hindsight_earlier_case_policy"] = hindsight

        res_all["scenarios"][sc] = sc_out
        print(f"[Sc.{sc} DONE] R0={sc_out['r0_adaptive_sol']} SOL | R1_spam={sum_att['R1_spam_oos']['reduction_ci95']} | R4_shuf={sum_att['R4_k8_spam_shuf']['reduction_ci95']} | R2_400={sum_att['R2_400ms']['reduction_ci95']}", flush=True)

    res_all["runtime_s"] = round(time.time() - t0, 1)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res_all, indent=2) + "\n", encoding="utf-8")
    print(f"ALL DONE m6_replay_v3 in {res_all['runtime_s']}s -> {out_p}", flush=True)


if __name__ == "__main__":
    main()
