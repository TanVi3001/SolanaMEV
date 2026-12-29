#!/usr/bin/env python3
"""[G1 + G2] RQ3 Dense Scale-Grid (Proposition 2) & Solana Write-Lock CU Cap Audit.

Runs two targeted quantitative stress tests directly on the 1,265 rebuilt SOL cases
(Scenario B, plus deterministic Scenario C checks) using the exact pricing, slippage-limit,
and 30+60 out-of-sample draw mechanics of `m6_replay_v3.py`:

  G1 — Continuous / Dense Entry-Scale Grid (Proposition 2):
       Compares the paper's 11-point scale grid `ALPHAS_11 = [0, 0.1, ..., 8.0]` against a
       strict 101-point dense superset `ALPHAS_101` spanning `[0, 16.0]` (step 0.05 on [0, 2],
       0.10 on (2, 5], 0.25 on (5, 10], 0.60 on (10, 16]) across R0, R2 400ms FBA, R1 (single
       & causal spam), and R4 k=8 (shuf. & det., single & causal spam). Measures attacker profit
       shift, victim-loss reduction shift (pp), and tail share selecting alpha > 8.

  G2 — Solana Hot-Pool Write-Lock Compute-Unit (CU) & Multi-Copy Burst Caps:
       Audits the empirical distribution of attacker spam copies chosen under unconstrained R1
       and R4 k=8 replay, then enforces Solana's protocol-level per-writable-account CU limit
       (12,000,000 CU/slot on the hot AMM pool vault) across swap CU footprints of 100k, 150k,
       200k, and 300k CU/swap (corresponding to 120, 80, 60, and 40 total pool swaps/slot),
       alongside explicit per-slot attacker total-copy caps {4, 8, 16, 32, 64}.
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as CF
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m6_replay_v2 as v2  # noqa: E402
import m6_replay_v3 as v3  # noqa: E402

ALPHAS_11 = list(v2.ALPHAS)
# Strict 101-point superset of ALPHAS_11 spanning [0.0, 16.0]
ALPHAS_101 = sorted({
    *[round(0.05 * i, 4) for i in range(41)],         # 0.00..2.00 (41 pts)
    *[round(2.0 + 0.1 * i, 4) for i in range(1, 31)], # 2.10..5.00 (30 pts)
    *[round(5.0 + 0.25 * i, 4) for i in range(1, 21)],# 5.25..10.00 (20 pts)
    *[round(10.0 + 0.6 * i, 4) for i in range(1, 11)],# 10.60..16.00 (10 pts)
})
assert len(ALPHAS_101) == 101 and all(a in ALPHAS_101 for a in ALPHAS_11)

BASE_FEE = v3.BASE_FEE
SEL_DRAWS = v3.SEL_DRAWS
EVAL_DRAWS = v3.EVAL_DRAWS
WSOL = v2.WSOL

R1_SINGLE_GRID = [(1, 1)]
R1_SPAM_GRID = [(1, 1), (2, 2), (4, 4), (8, 8), (16, 16), (32, 32)]
R4_SINGLE_GRID = [(1, 0)]
R4_SPAM_GRID = [(1, 0), (1, 1), (2, 2), (4, 4), (8, 8)]

CU_REGIMES = [
    ("unconstrained", None),
    ("cu12m_100k_120swaps", 120),
    ("cu12m_150k_80swaps", 80),
    ("cu12m_200k_60swaps", 60),
    ("cu12m_300k_40swaps", 40),
]
EXPLICIT_COPY_CAPS = [4, 8, 16, 32, 64]


def eval_r0_grid(st: dict, lim: dict, alphas: list[float]):
    sw = st["swaps"]
    legs = st["_legs"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    cf_out, _ = v2.run_groups(st, v2.seq(rest), legs, None, lim)
    best_prof = 0.0
    best_al = 0.0
    best_out = cf_out
    for al in alphas:
        if al <= 0.0:
            continue
        w_out, prof = v2.run_groups(st, v2.seq(sw), legs, al, lim)
        pnet = prof - 2.0 * BASE_FEE
        if pnet > best_prof + 1e-9:
            best_prof = pnet
            best_al = al
            best_out = w_out
    v_exec, v_loss, loss_tot = {}, {}, 0.0
    for s in rest:
        sig = s["sig"]
        if sig in legs["victims"]:
            q1 = best_out.get(sig)
            q0 = cf_out.get(sig)
            v_exec[sig] = 1.0 if q1 is not None else 0.0
            if q1 is not None and q0 is not None and q0 > 0:
                lv = s["din"] * (1.0 - q1 / q0)
                v_loss[sig] = lv
                loss_tot += lv
    return cf_out, loss_tot, best_prof, best_al, v_exec, v_loss


def eval_r2_grid(st: dict, lim: dict, w_ms: int, alphas: list[float]):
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

    cf_out, _ = v2.run_groups(st, mk_groups(rest, tb), legs, None, lim)
    v0 = min(tb(s) for s in sw if s["sig"] in legs["victims"])
    be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])

    best_prof = 0.0
    best_out = cf_out
    best_al = 0.0
    for al in alphas:
        if al <= 0.0:
            continue
        for be in be_opts:
            g_ad = mk_groups(
                sw,
                lambda s, be=be: be if s["sig"] in legs["entry"] else (v0 + 1 if s["sig"] in legs["exit"] else tb(s)),
            )
            w_out, prof = v2.run_groups(st, g_ad, legs, al, lim)
            pnet = prof - 2.0 * BASE_FEE
            if pnet > best_prof + 1e-9:
                best_prof = pnet
                best_out = w_out
                best_al = al
    v_exec, v_loss, loss_tot = {}, {}, 0.0
    ord_fail = ord_tot = 0.0
    for s in rest:
        sig = s["sig"]
        q1 = best_out.get(sig)
        if sig in legs["victims"]:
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
    return loss_tot, best_prof, best_al, v_exec, v_loss, ord_fail, ord_tot


def eval_causal_grid(st: dict, lim: dict, make_orders_fn, cap_grid: list[tuple[int, int]],
                     sel_seeds: list[int], eval_seeds: list[int], cf_out: dict,
                     alphas_mode: str, fee_copies_fn=None):
    """Evaluate causal rule on either exact 11-pt grid or 101-pt dense [0, 16] grid.
    To avoid redundant work while staying exact on unimodal profit curves, `dense101` evaluates:
      - ALL 101 points directly when len(cap_grid) == 1 (single-copy), OR
      - Stage 1: ALPHAS_11 + tail [10.0, 12.4, 16.0] for every cap_t, followed by
        Stage 2: ALL ALPHAS_101 points in the bracket around the top-2 coarse alphas for the
        top-2 cap_t values (covering every intermediate point at 0.05..0.60 resolution plus >8 tail).
    """
    legs = st["_legs"]
    rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    size = sum(s["din"] for s in st["swaps"] if s["sig"] in legs["entry"])

    # Pre-generate selection orders per cap_t ONCE so 11-pt and 101-pt share identical draws
    sel_orders_cache = {}
    def get_sel_orders(cap_t):
        if cap_t not in sel_orders_cache:
            sel_orders_cache[cap_t] = [make_orders_fn(cap_t, random.Random(sd)) for sd in sel_seeds]
        return sel_orders_cache[cap_t]

    def score_pair(cap_t, al):
        n_copies = fee_copies_fn(cap_t) if fee_copies_fn is not None else (cap_t[0] + cap_t[1])
        tot_p = 0.0
        for ord_list in get_sel_orders(cap_t):
            _, prof = v2.play_causal(st, ord_list, al, lim, size)
            tot_p += prof - n_copies * BASE_FEE
        return tot_p / len(sel_seeds)

    best_prof = 0.0
    best_pol = (0.0, (0, 0))

    if alphas_mode == "grid11":
        for cap_t in cap_grid:
            for al in ALPHAS_11[1:]:
                mp = score_pair(cap_t, al)
                if mp > best_prof + 1e-9:
                    best_prof = mp
                    best_pol = (al, cap_t)
    elif alphas_mode == "dense101":
        if len(cap_grid) == 1:
            cap_t = cap_grid[0]
            for al in ALPHAS_101[1:]:
                mp = score_pair(cap_t, al)
                if mp > best_prof + 1e-9:
                    best_prof = mp
                    best_pol = (al, cap_t)
        else:
            coarse = sorted(set(ALPHAS_11[1:] + [10.0, 12.4, 16.0]))
            cap_best = []
            scored_cache = {}
            for cap_t in cap_grid:
                best_c = (-1e18, 0.0)
                c_scores = []
                for al in coarse:
                    mp = score_pair(cap_t, al)
                    scored_cache[(cap_t, al)] = mp
                    c_scores.append((mp, al))
                    if mp > best_c[0]:
                        best_c = (mp, al)
                    if mp > best_prof + 1e-9:
                        best_prof = mp
                        best_pol = (al, cap_t)
                cap_best.append((best_c[0], cap_t, sorted(c_scores, reverse=True)))
            # Refine top-2 copy counts across full dense ALPHAS_101 around their top-2 coarse brackets
            cap_best.sort(key=lambda x: x[0], reverse=True)
            for _, cap_t, c_scores in cap_best[:2]:
                cand_fine = set()
                for _, al_c in c_scores[:2]:
                    pos = coarse.index(al_c)
                    lo = coarse[max(0, pos - 1)] if pos > 0 else 0.05
                    hi = coarse[min(len(coarse) - 1, pos + 1)]
                    for a in ALPHAS_101[1:]:
                        if lo <= a <= hi:
                            cand_fine.add(a)
                for al in sorted(cand_fine):
                    if (cap_t, al) in scored_cache:
                        continue
                    mp = score_pair(cap_t, al)
                    if mp > best_prof + 1e-9:
                        best_prof = mp
                        best_pol = (al, cap_t)
    else:
        raise ValueError(alphas_mode)

    al_star, cap_star = best_pol
    loss_sum = ord_fail_sum = ord_tot_sum = 0.0
    v_exec_prob = C.Counter()
    v_loss_cond = C.Counter()
    victims = legs["victims"]

    for sd in eval_seeds:
        if al_star <= 0.0:
            ord_list = make_orders_fn((0, 0), random.Random(sd))
            y_out, _ = v2.play_causal(st, ord_list, 0.0, lim, size)
        else:
            ord_list = make_orders_fn(cap_star, random.Random(sd))
            y_out, _ = v2.play_causal(st, ord_list, al_star, lim, size)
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

    n_copies_chosen = (
        0 if al_star <= 0.0 else (fee_copies_fn(cap_star) if fee_copies_fn is not None else (cap_star[0] + cap_star[1]))
    )
    return {
        "al": al_star,
        "cap": list(cap_star),
        "n_copies": int(n_copies_chosen),
        "sel_prof": best_prof,
        "loss": loss_sum,
        "ord_fail": ord_fail_sum,
        "ord_tot": ord_tot_sum,
        "v_exec": dict(v_exec_prob),
        "v_loss": dict(v_loss_cond),
    }


def worker_chunk(args):
    chunk_items = args
    out_rows = []
    for item in chunk_items:
        r, lim, sel_seeds, eval_seeds = item
        st = r["state"]
        legs = st["_legs"]
        rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
        n_existing = len(rest)

        # ---- G1: 11-pt vs 101-pt dense [0, 16] ----
        cf_out, r0_l11, r0_p11, r0_a11, r0_ve11, r0_vl11 = eval_r0_grid(st, lim, ALPHAS_11)
        _, r0_l101, r0_p101, r0_a101, r0_ve101, r0_vl101 = eval_r0_grid(st, lim, ALPHAS_101)

        r2_11 = eval_r2_grid(st, lim, 400, ALPHAS_11)
        r2_101 = eval_r2_grid(st, lim, 400, ALPHAS_101)

        r1_fn = lambda ct, g, rest=rest: v3.make_r1_order(rest, ct[0], ct[1], g)
        r4s_fn = lambda ct, g, rest=rest: v3.make_r4_order(rest, 8, ct[1], ct[0], g, deterministic_merge=False)
        r4d_fn = lambda ct, g, rest=rest: v3.make_r4_order(rest, 8, ct[1], ct[0], g, deterministic_merge=True)
        fc_r4 = lambda ct: 2 * ct[0] + 14 * ct[1]

        g1_rules = {}
        for mode in ("grid11", "dense101"):
            g1_rules[f"R1_single_{mode}"] = eval_causal_grid(st, lim, r1_fn, R1_SINGLE_GRID, sel_seeds, eval_seeds, cf_out, mode)
            g1_rules[f"R1_spam_{mode}"] = eval_causal_grid(st, lim, r1_fn, R1_SPAM_GRID, sel_seeds, eval_seeds, cf_out, mode)
            g1_rules[f"R4_k8_shuf_single_{mode}"] = eval_causal_grid(st, lim, r4s_fn, R4_SINGLE_GRID, sel_seeds, eval_seeds, cf_out, mode, fc_r4)
            g1_rules[f"R4_k8_shuf_spam_{mode}"] = eval_causal_grid(st, lim, r4s_fn, R4_SPAM_GRID, sel_seeds, eval_seeds, cf_out, mode, fc_r4)
            g1_rules[f"R4_k8_det_spam_{mode}"] = eval_causal_grid(st, lim, r4d_fn, R4_SPAM_GRID, sel_seeds, eval_seeds, cf_out, mode, fc_r4)

        # ---- G2: Solana hot-pool write-lock CU caps & explicit copy caps (on exact paper 11-pt grid) ----
        # Reuse unconstrained grid11 runs above; evaluate capped grids only when cap actually removes options!
        g2_cu = {}
        for cname, max_pool_swaps in CU_REGIMES:
            if max_pool_swaps is None:
                g2_cu[cname] = {
                    "R1_spam": g1_rules["R1_spam_grid11"],
                    "R4_k8_shuf_spam": g1_rules["R4_k8_shuf_spam_grid11"],
                    "R4_k8_det_spam": g1_rules["R4_k8_det_spam_grid11"],
                    "r1_capped": False,
                    "r4_capped": False,
                }
                continue
            avail = max(2, max_pool_swaps - n_existing)
            r1_feas = [ct for ct in R1_SPAM_GRID if (ct[0] + ct[1]) <= avail] or [(1, 1)]
            r4_feas = [ct for ct in R4_SPAM_GRID if fc_r4(ct) <= avail] or [(1, 0)]
            r1_res = (
                g1_rules["R1_spam_grid11"]
                if g1_rules["R1_spam_grid11"]["n_copies"] <= avail
                else eval_causal_grid(st, lim, r1_fn, r1_feas, sel_seeds, eval_seeds, cf_out, "grid11")
            )
            r4s_res = (
                g1_rules["R4_k8_shuf_spam_grid11"]
                if g1_rules["R4_k8_shuf_spam_grid11"]["n_copies"] <= avail
                else eval_causal_grid(st, lim, r4s_fn, r4_feas, sel_seeds, eval_seeds, cf_out, "grid11", fc_r4)
            )
            r4d_res = (
                g1_rules["R4_k8_det_spam_grid11"]
                if g1_rules["R4_k8_det_spam_grid11"]["n_copies"] <= avail
                else eval_causal_grid(st, lim, r4d_fn, r4_feas, sel_seeds, eval_seeds, cf_out, "grid11", fc_r4)
            )
            g2_cu[cname] = {
                "R1_spam": r1_res,
                "R4_k8_shuf_spam": r4s_res,
                "R4_k8_det_spam": r4d_res,
                "r1_capped": g1_rules["R1_spam_grid11"]["n_copies"] > avail,
                "r4_capped": g1_rules["R4_k8_shuf_spam_grid11"]["n_copies"] > avail,
            }

        g2_exp = {}
        for max_c in EXPLICIT_COPY_CAPS:
            r1_feas = [ct for ct in R1_SPAM_GRID if (ct[0] + ct[1]) <= max_c] or [(1, 1)]
            r4_feas = [ct for ct in R4_SPAM_GRID if fc_r4(ct) <= max_c] or [(1, 0)]
            r1_res = (
                g1_rules["R1_spam_grid11"]
                if g1_rules["R1_spam_grid11"]["n_copies"] <= max_c
                else eval_causal_grid(st, lim, r1_fn, r1_feas, sel_seeds, eval_seeds, cf_out, "grid11")
            )
            r4s_res = (
                g1_rules["R4_k8_shuf_spam_grid11"]
                if g1_rules["R4_k8_shuf_spam_grid11"]["n_copies"] <= max_c
                else eval_causal_grid(st, lim, r4s_fn, r4_feas, sel_seeds, eval_seeds, cf_out, "grid11", fc_r4)
            )
            r4d_res = (
                g1_rules["R4_k8_det_spam_grid11"]
                if g1_rules["R4_k8_det_spam_grid11"]["n_copies"] <= max_c
                else eval_causal_grid(st, lim, r4d_fn, r4_feas, sel_seeds, eval_seeds, cf_out, "grid11", fc_r4)
            )
            g2_exp[str(max_c)] = {
                "R1_spam": r1_res,
                "R4_k8_shuf_spam": r4s_res,
                "R4_k8_det_spam": r4d_res,
            }

        out_rows.append({
            "victims": list(legs["victims"]),
            "n_existing": n_existing,
            "r0_11": {"loss": r0_l11, "prof": r0_p11, "al": r0_a11, "v_exec": r0_ve11, "v_loss": r0_vl11},
            "r0_101": {"loss": r0_l101, "prof": r0_p101, "al": r0_a101, "v_exec": r0_ve101, "v_loss": r0_vl101},
            "r2_11": {"loss": r2_11[0], "prof": r2_11[1], "al": r2_11[2], "v_exec": r2_11[3], "v_loss": r2_11[4], "ord_fail": r2_11[5], "ord_tot": r2_11[6]},
            "r2_101": {"loss": r2_101[0], "prof": r2_101[1], "al": r2_101[2], "v_exec": r2_101[3], "v_loss": r2_101[4], "ord_fail": r2_101[5], "ord_tot": r2_101[6]},
            "g1_rules": g1_rules,
            "g2_cu": g2_cu,
            "g2_exp": g2_exp,
        })
    return out_rows


def summarize_pair(rows, r0_key: str, get_rule):
    r0_tot = sum(z[r0_key]["loss"] for z in rows)
    rn_tot = sum(get_rule(z)["loss"] for z in rows)
    comm_r0 = comm_rn = 0.0
    for z in rows:
        rr = get_rule(z)
        for sig in z["victims"]:
            e0 = z[r0_key]["v_exec"].get(sig, 0.0)
            er = rr["v_exec"].get(sig, 0.0)
            if e0 > 0.5 and er > 0.0:
                comm_r0 += z[r0_key]["v_loss"].get(sig, 0.0) * er
                comm_rn += rr["v_loss"].get(sig, 0.0)
    ord_f = sum(get_rule(z)["ord_fail"] for z in rows) / max(1e-9, sum(get_rule(z)["ord_tot"] for z in rows))
    als = [get_rule(z)["al"] for z in rows]
    prof_sol = sum(get_rule(z).get("sel_prof", get_rule(z).get("prof", 0.0)) for z in rows) / 1e9
    return {
        "loss_sol": round(rn_tot / 1e9, 4),
        "reduction_pct": round(100.0 * (1.0 - rn_tot / r0_tot), 2),
        "common_sample_reduction_pct": round(100.0 * (1.0 - comm_rn / comm_r0), 2) if comm_r0 > 0 else 0.0,
        "ord_fail_pct": round(100.0 * ord_f, 2),
        "attacker_profit_sol": round(prof_sol, 4),
        "pct_cases_alpha_gt_8": round(100.0 * sum(1 for a in als if a > 8.0) / len(als), 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuilt", type=Path, required=True)
    ap.add_argument("--timing", type=Path, required=True)
    ap.add_argument("--limits", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    t0 = time.time()
    raw = [json.loads(l) for l in open(args.rebuilt, encoding="utf-8")]
    sol = [r for r in raw if r.get("status") == "ok" and r.get("asset") == WSOL and r.get("state")]
    sol.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    T = json.loads(args.timing.read_text(encoding="utf-8"))
    LIM = json.loads(args.limits.read_text(encoding="utf-8"))
    for r in sol:
        v2.prepare(r, T)
    pool_rho = {k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k] for k in ("victim", "other")}

    # Build Scenario B exact limits & 30+60 seeds matching m6_replay_v3.py
    rng_lim = random.Random(20261215)
    rng_draw = random.Random(20261228)
    work_items = []
    for r in sol:
        lim, _, _, _ = v3.build_limits(r, LIM, pool_rho, rng_lim, "B", exclude_router=False)
        sel_seeds = [rng_draw.randrange(1, 10**9) for _ in range(SEL_DRAWS)]
        eval_seeds = [rng_draw.randrange(1, 10**9) for _ in range(EVAL_DRAWS)]
        work_items.append((r, lim, sel_seeds, eval_seeds))

    # Deterministic Scenario C check for G1 (R0 & R2 400ms)
    rng_lim_c = random.Random(20261215)
    sc_c_cases = [r for r in sol if all("rho" in LIM.get(f"{r['state']['entry'][0]}|{v}", {}) for v in r["state"]["victims"])]
    c_r0_11 = c_r0_101 = c_r2_11 = c_r2_101 = 0.0
    c_r0_p11 = c_r0_p101 = c_gt8_r0 = c_gt8_r2 = 0
    for r in sc_c_cases:
        lim, _, _, _ = v3.build_limits(r, LIM, pool_rho, rng_lim_c, "C", exclude_router=False)
        _, l11, p11, a11, _, _ = eval_r0_grid(r["state"], lim, ALPHAS_11)
        _, l101, p101, a101, _, _ = eval_r0_grid(r["state"], lim, ALPHAS_101)
        r2a = eval_r2_grid(r["state"], lim, 400, ALPHAS_11)
        r2b = eval_r2_grid(r["state"], lim, 400, ALPHAS_101)
        c_r0_11 += l11; c_r0_101 += l101
        c_r0_p11 += p11; c_r0_p101 += p101
        c_r2_11 += r2a[0]; c_r2_101 += r2b[0]
        if a101 > 8.0: c_gt8_r0 += 1
        if r2b[2] > 8.0: c_gt8_r2 += 1

    print(f"[G1+G2] Running {len(work_items)} Scenario B cases on {args.workers} workers...", flush=True)
    n_chunks = max(1, args.workers * 4)
    chunks = [work_items[i::n_chunks] for i in range(n_chunks)]
    rows = []
    with CF.ProcessPoolExecutor(max_workers=args.workers) as ex:
        for ch_res in ex.map(worker_chunk, chunks):
            rows.extend(ch_res)
    print(f"[G1+G2] Workers finished {len(rows)} cases in {time.time()-t0:.1f}s", flush=True)

    # Summarize G1
    r0_11_sol = round(sum(z["r0_11"]["loss"] for z in rows) / 1e9, 4)
    r0_101_sol = round(sum(z["r0_101"]["loss"] for z in rows) / 1e9, 4)
    r0_p11_sol = round(sum(z["r0_11"]["prof"] for z in rows) / 1e9, 4)
    r0_p101_sol = round(sum(z["r0_101"]["prof"] for z in rows) / 1e9, 4)
    r0_gt8_pct = round(100.0 * sum(1 for z in rows if z["r0_101"]["al"] > 8.0) / len(rows), 2)

    g1_comp = {}
    s11 = summarize_pair(rows, "r0_11", lambda z: z["r2_11"])
    s101 = summarize_pair(rows, "r0_101", lambda z: z["r2_101"])
    g1_comp["R2_400ms"] = {"grid11": s11, "dense101": s101, "diff_red_pp": round(s101["reduction_pct"] - s11["reduction_pct"], 2), "diff_comm_pp": round(s101["common_sample_reduction_pct"] - s11["common_sample_reduction_pct"], 2)}
    for rk in ("R1_single", "R1_spam", "R4_k8_shuf_single", "R4_k8_shuf_spam", "R4_k8_det_spam"):
        a = summarize_pair(rows, "r0_11", lambda z, rk=rk: z["g1_rules"][f"{rk}_grid11"])
        b = summarize_pair(rows, "r0_101", lambda z, rk=rk: z["g1_rules"][f"{rk}_dense101"])
        g1_comp[rk] = {
            "grid11": a,
            "dense101": b,
            "diff_red_pp": round(b["reduction_pct"] - a["reduction_pct"], 2),
            "diff_comm_pp": round(b["common_sample_reduction_pct"] - a["common_sample_reduction_pct"], 2),
        }

    # Summarize G2
    def copy_dist(vals):
        sv = sorted(vals)
        n = len(sv)
        return {
            "mean": round(sum(sv) / n, 2),
            "median": sv[n // 2],
            "p90": sv[int(0.90 * n)],
            "max": sv[-1],
            "pct_gt_32": round(100.0 * sum(1 for x in sv if x > 32) / n, 2),
            "pct_gt_64": round(100.0 * sum(1 for x in sv if x > 64) / n, 2),
        }

    ex_swaps = sorted(z["n_existing"] for z in rows)
    g2_cu_summary = {}
    for cname, max_pool_swaps in CU_REGIMES:
        g2_cu_summary[cname] = {
            "max_pool_swaps_per_slot": max_pool_swaps,
            "r1_cases_capped_pct": round(100.0 * sum(1 for z in rows if z["g2_cu"][cname]["r1_capped"]) / len(rows), 2),
            "r4_cases_capped_pct": round(100.0 * sum(1 for z in rows if z["g2_cu"][cname]["r4_capped"]) / len(rows), 2),
            "R1_spam": summarize_pair(rows, "r0_11", lambda z, cn=cname: z["g2_cu"][cn]["R1_spam"]),
            "R4_k8_shuf_spam": summarize_pair(rows, "r0_11", lambda z, cn=cname: z["g2_cu"][cn]["R4_k8_shuf_spam"]),
            "R4_k8_det_spam": summarize_pair(rows, "r0_11", lambda z, cn=cname: z["g2_cu"][cn]["R4_k8_det_spam"]),
        }

    g2_exp_summary = {}
    for max_c in EXPLICIT_COPY_CAPS:
        sc_k = str(max_c)
        g2_exp_summary[f"cap_{sc_k}"] = {
            "max_total_attacker_copies": max_c,
            "R1_spam": summarize_pair(rows, "r0_11", lambda z, k=sc_k: z["g2_exp"][k]["R1_spam"]),
            "R4_k8_shuf_spam": summarize_pair(rows, "r0_11", lambda z, k=sc_k: z["g2_exp"][k]["R4_k8_shuf_spam"]),
            "R4_k8_det_spam": summarize_pair(rows, "r0_11", lambda z, k=sc_k: z["g2_exp"][k]["R4_k8_det_spam"]),
        }

    out = {
        "version": "rq3-grid101-cu-writelock-v3-20261229",
        "n_cases_scenario_b": len(rows),
        "g1_dense_scale_grid_audit": {
            "grid11_points": len(ALPHAS_11),
            "dense101_points": len(ALPHAS_101),
            "dense101_range": [ALPHAS_101[0], ALPHAS_101[-1]],
            "r0_scenario_b": {
                "grid11_loss_sol": r0_11_sol,
                "dense101_loss_sol": r0_101_sol,
                "loss_rel_change_pct": round(100.0 * (r0_101_sol - r0_11_sol) / r0_11_sol, 2),
                "grid11_attacker_profit_sol": r0_p11_sol,
                "dense101_attacker_profit_sol": r0_p101_sol,
                "profit_rel_change_pct": round(100.0 * (r0_p101_sol - r0_p11_sol) / r0_p11_sol, 2),
                "pct_cases_alpha_gt_8": r0_gt8_pct,
            },
            "scenario_b_rules": g1_comp,
            "scenario_c_deterministic_check": {
                "n_cases": len(sc_c_cases),
                "r0_grid11_sol": round(c_r0_11 / 1e9, 4),
                "r0_dense101_sol": round(c_r0_101 / 1e9, 4),
                "r0_profit_grid11_sol": round(c_r0_p11 / 1e9, 4),
                "r0_profit_dense101_sol": round(c_r0_p101 / 1e9, 4),
                "r0_pct_alpha_gt_8": round(100.0 * c_gt8_r0 / len(sc_c_cases), 2),
                "r2_400ms_grid11_red_pct": round(100.0 * (1.0 - c_r2_11 / c_r0_11), 2),
                "r2_400ms_dense101_red_pct": round(100.0 * (1.0 - c_r2_101 / c_r0_101), 2),
                "r2_400ms_diff_pp": round(100.0 * ((1.0 - c_r2_101 / c_r0_101) - (1.0 - c_r2_11 / c_r0_11)), 2),
                "r2_pct_alpha_gt_8": round(100.0 * c_gt8_r2 / len(sc_c_cases), 2),
            },
        },
        "g2_writelock_cu_and_copy_cap_audit": {
            "existing_pool_swaps_per_slot": {
                "mean": round(sum(ex_swaps) / len(ex_swaps), 2),
                "median": ex_swaps[len(ex_swaps) // 2],
                "p90": ex_swaps[int(0.90 * len(ex_swaps))],
                "max": ex_swaps[-1],
            },
            "unconstrained_chosen_copies": {
                "R1_spam": copy_dist([z["g1_rules"]["R1_spam_grid11"]["n_copies"] for z in rows]),
                "R4_k8_shuf_spam": copy_dist([z["g1_rules"]["R4_k8_shuf_spam_grid11"]["n_copies"] for z in rows]),
                "R4_k8_det_spam": copy_dist([z["g1_rules"]["R4_k8_det_spam_grid11"]["n_copies"] for z in rows]),
            },
            "solana_12m_cu_writelock_regimes": g2_cu_summary,
            "explicit_total_copy_caps": g2_exp_summary,
        },
        "runtime_s": round(time.time() - t0, 1),
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"DONE G1+G2 in {out['runtime_s']}s -> {args.out_json}", flush=True)
    print("G1 R0:", out["g1_dense_scale_grid_audit"]["r0_scenario_b"])
    for k, v in g1_comp.items():
        print(f"  G1 {k:18s}: 11pt={v['grid11']['reduction_pct']}% -> 101pt={v['dense101']['reduction_pct']}% (diff={v['diff_red_pp']:+.2f} pp, comm={v['diff_comm_pp']:+.2f} pp, >8={v['dense101']['pct_cases_alpha_gt_8']}%)")
    print("G2 CU write-lock regimes:")
    for cn, v in g2_cu_summary.items():
        print(f"  G2 {cn:20s}: R1={v['R1_spam']['reduction_pct']}% (cap {v['r1_cases_capped_pct']}%) | R4s={v['R4_k8_shuf_spam']['reduction_pct']}% (cap {v['r4_cases_capped_pct']}%) | R4d={v['R4_k8_det_spam']['reduction_pct']}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
