#!/usr/bin/env python3
"""RQ3 Part-3 Audit (R3-06): FM-AMM Marginal-Price Clearing [17], Competitive Exit,
200-ms SIMD-0525 Slot Coupling, Ordinary-Swap Failure Decomposition, and CPMM Share.

Preserves all frozen v1/v2/v3 replay scripts completely unmodified while importing v2/v3
helpers directly to guarantee 100% identical R0 baselines, RNG seeds, and slippage limits.

Evaluates on all 1,265 rebuilt SOL cases (Scenario B primary & Scenario C complete-case):
  1. Average-price CPMM batching (v2.batch) vs. true Canidio & Fritsch (AFT 2023) [17]
     FM-AMM marginal-price uniform clearing across w in {50, 100, 200, 400} ms.
  2. Exit-competition ablation on 400-ms FBA (Average-price & FM-AMM):
       - monopoly_exit: attacker exits alone in empty batch v0+1 (v3 baseline)
       - half_arb_exit: external arbitrage rebalances 50% of excess price impact in v0+1
       - full_arb_exit: external arbitrage fully restores pre-slot spot price before exit
  3. 200-ms SIMD-0525 slot-duration experiment (directly connecting RQ2 SIMD-0525 <-> RQ3):
       - Regime A (compressed 200-ms slot): arrival times halved (t' = t/2), comparing
         50/100/200-ms FBA (where 200-ms is full-slot FBA!).
       - Regime B (split into two independent 200-ms sub-slots): swaps partitioned at
         t = 200 ms into early half [0, 200) and late half [200, 400), replaying the
         victim's 200-ms sub-slot under R1, R2 (50/100/200ms), and R4 MCP (k=2,4,8)
         under both single-copy and causal multi-copy spam!
  4. Ordinary-swap failure decomposition:
       - alpha=0 (pure reordering without attacker) vs. single-copy adaptive vs. causal spam.
  5. Exact venue/CPMM breakdown across all reconstructed early strict cases.

Usage:
    py -3.12 research/solana/replay/m6_replay_v4_fmamm_200ms.py \
      research/solana/validation/evidence/early-sample-20261215/analysis_469857/rebuilt.jsonl \
      research/solana/validation/evidence/early-sample-20261215/analysis_469857/timing_leaders.json \
      research/solana/validation/evidence/early-sample-20261215/analysis_469857/limits.json \
      research/solana/validation/evidence/v4-20261229/rq3_fmamm_200ms_faildecomp_v4.json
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m6_replay_v2 as v2  # noqa: E402
import m6_replay_v3 as v3  # noqa: E402

ALPHAS = v2.ALPHAS
WSOL = v2.WSOL
BASE_FEE = v3.BASE_FEE
SEL_DRAWS = v3.SEL_DRAWS
EVAL_DRAWS = v3.EVAL_DRAWS


def batch_fmamm(r: dict, kp: dict, orders: list) -> list[float]:
    """Canidio & Fritsch (AFT 2023) [17] FM-AMM marginal-price uniform clearing.

    For a constant-product invariant V(r_A, r_B) = r_A * r_B with LP fee-keep factors
    (k_A, k_B), all orders in the batch clear at a single uniform price p (units of A per B)
    equal to the post-trade fee-adjusted marginal price of the pool:
      - Net buy of B (sa/sb > r_A / (k_A * r_B)):
            p = (r_A + 2 * k_A * sa) / (k_A * (r_B + 2 * sb))
            x = sa / p - sb  (net B leaving pool),  dA = p * x = sa - p * sb  (net A entering)
            Check: (r_A + k_A * dA) / (r_B - x) == k_A * p  (exact marginal price!)
      - Net sell of B (sa/sb < k_B * r_A / r_B):
            p = k_B * (r_A + 2 * sa) / (r_B + 2 * k_B * sb)
            y = sb - sa / p  (net B entering pool), dA = p * y = p * sb - sa  (net A leaving)
            Check: (r_A - dA) / (r_B + k_B * y) == p / k_B  (exact marginal price!)
      - Inside the no-trade fee band:
            orders cross peer-to-peer at p = sa / sb, reserves unchanged.

    Note: Even a single-order batch executes at FM-AMM marginal clearing price (not CPMM
    average price), faithfully following [17] where every batch maximizes the AMM invariant
    at its clearing price!
    """
    A = orders[0][0]["in"]
    B = orders[0][0]["out"]
    sa = sum(d for o, d in orders if o["in"] == A)
    sb = sum(d for o, d in orders if o["in"] == B)
    rA, rB = r[A], r[B]
    kA, kB = kp[A], kp[B]
    m = rA / rB

    if sa > 0.0 and (sb == 0.0 or sa / sb > m / kA):
        p = (rA + 2.0 * kA * sa) / (kA * (rB + 2.0 * sb))
        x = sa / p - sb
        dA = p * x
        # Reserves receive full dA (LP retains fee + FM-AMM surplus); rB decreases by x
        r[A] = rA + dA
        r[B] = max(1e-12, rB - x)
    elif sb > 0.0 and (sa == 0.0 or sa / sb < m * kB):
        p = kB * (rA + 2.0 * sa) / (rB + 2.0 * kB * sb)
        y = sb - sa / p
        dA = p * y
        r[A] = max(1e-12, rA - dA)
        r[B] = rB + y
    else:
        p = sa / sb if sb > 0.0 else m

    return [d / p if o["in"] == A else d * p for o, d in orders]


def run_groups_mode(st: dict, groups: list, legs: dict, scale=None, limit=None,
                    batch_fn=v2.batch, arb_rebalance_before_exit: float = 0.0,
                    exit_group_idx: int | None = None):
    """Execute groups of swaps with selectable batch clearing rule (v2.batch or batch_fmamm)
    and optional external arbitrage mean-reversion before the exit batch."""
    r = dict(st["reserves"])
    r0_spot = None
    A_ref = legs["asset"]
    B_ref = next(k for k in r if k != A_ref)
    r0_spot = r[A_ref] / r[B_ref]

    kp = st["keep"]
    out = {}
    bought = paid = got = sold = 0.0
    for gi, g in enumerate(groups):
        if (arb_rebalance_before_exit > 0.0 and exit_group_idx is not None
                and gi == exit_group_idx):
            # External arbitrageur trades pool reserves fraction `arb_rebalance_before_exit`
            # back toward pre-slot spot price r0_spot along the constant-product curve k = rA * rB
            cur_spot = r[A_ref] / r[B_ref]
            if cur_spot > r0_spot:
                target_spot = r0_spot + (1.0 - arb_rebalance_before_exit) * (cur_spot - r0_spot)
                k_prod = r[A_ref] * r[B_ref]
                r[A_ref] = math.sqrt(k_prod * target_spot)
                r[B_ref] = math.sqrt(k_prod / target_spot)

        while True:
            ords = []
            for s in g:
                sig = s["sig"]
                if sig in out and out[sig] is None:
                    continue
                if scale is not None and sig in legs["entry"]:
                    d = s["din"] * scale if scale > 0 else 0.0
                elif scale is not None and sig in legs["exit"]:
                    d = bought if (scale > 0 and sig == legs["last_exit"]) else 0.0
                else:
                    d = s["din"]
                if d > 0:
                    ords.append((s, d))
            if not ords:
                break
            r_try = dict(r)
            outs = batch_fn(r_try, kp, ords)
            bad = [
                s["sig"] for (s, _), o in zip(ords, outs)
                if limit and s["sig"] in limit and o < limit[s["sig"]]
            ]
            if bad:
                for b_sig in bad:
                    out[b_sig] = None
                continue
            r = r_try
            for (s, d), o in zip(ords, outs):
                sig = s["sig"]
                out[sig] = o
                if sig in legs["entry"]:
                    paid += d
                    bought += o
                elif sig in legs["exit"]:
                    sold += d
                    got += o
            break

    # Liquidate any unsold inventory at final spot price (matching v2.run_groups)
    left = bought - sold
    if scale is not None and scale > 0 and left > 1e-9:
        got += v2.swap(r, kp, {"in": B_ref, "out": A_ref}, left)

    return out, (got - paid)


def eval_r2_custom(st: dict, lim: dict, w_ms: int, batch_fn=v2.batch,
                   time_scale: float = 1.0, arb_rebalance: float = 0.0):
    """Evaluate R2 FBA under selectable clearing rule, slot time_scale, and exit arbitrage."""
    sw = st["swaps"]
    legs = st["_legs"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    tb = lambda s: int((st["_t"][s["sig"]] * time_scale) // w_ms)
    nb = max(tb(s) for s in sw) + 3

    def mk_groups(items, when_fn):
        G = [[] for _ in range(nb + 1)]
        for s in items:
            G[when_fn(s)].append(s)
        return [x for x in G if x]

    cf_groups = mk_groups(rest, tb)
    cf_out, _ = run_groups_mode(st, cf_groups, legs, None, lim, batch_fn=batch_fn)

    v0 = min(tb(s) for s in sw if s["sig"] in legs["victims"])
    be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])

    best_prof = 0.0
    best_out = cf_out
    best_al = 0.0
    best_be = v0
    for al in ALPHAS[1:]:
        for be in be_opts:
            def when_fn(s, be=be):
                if s["sig"] in legs["entry"]:
                    return be
                if s["sig"] in legs["exit"]:
                    return v0 + 1
                return tb(s)

            # Track which non-empty group index corresponds to batch v0+1 for arb rebalance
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

            w_out, prof = run_groups_mode(
                st, g_ad, legs, al, lim, batch_fn=batch_fn,
                arb_rebalance_before_exit=arb_rebalance, exit_group_idx=ex_gi,
            )
            prof_net = prof - 2.0 * BASE_FEE
            if prof_net > best_prof + 1e-9:
                best_prof = prof_net
                best_out = w_out
                best_al = al
                best_be = be

    victims = legs["victims"]
    v_exec = {}
    v_loss = {}
    loss_tot = 0.0
    ord_fail = ord_tot = ord_fail_lim = ord_tot_lim = 0.0
    cf_ord_fail = cf_ord_fail_lim = 0.0

    for s in rest:
        sig = s["sig"]
        q1 = best_out.get(sig)
        q0_ord = cf_out.get(sig)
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
            if q0_ord is None:
                cf_ord_fail += 1.0
            if sig in lim:
                ord_tot_lim += 1.0
                if q1 is None:
                    ord_fail_lim += 1.0
                if q0_ord is None:
                    cf_ord_fail_lim += 1.0

    return {
        "policy": [best_al, best_be],
        "loss": loss_tot,
        "profit": best_prof,
        "ord_fail": ord_fail,
        "ord_fail_alpha0": cf_ord_fail,
        "ord_tot": ord_tot,
        "ord_fail_lim": ord_fail_lim,
        "ord_fail_lim_alpha0": cf_ord_fail_lim,
        "ord_tot_lim": ord_tot_lim,
        "v_exec_prob": v_exec,
        "v_loss": v_loss,
    }


def eval_alpha0_causal(st: dict, lim: dict, make_orders_fn, eval_seeds: list[int]):
    """Pure reordering ordinary-swap failure rate with NO attacker (alpha = 0)."""
    legs = st["_legs"]
    rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    victims = legs["victims"]
    size = sum(s["din"] for s in st["swaps"] if s["sig"] in legs["entry"])
    ord_fail = ord_tot = ord_fail_lim = ord_tot_lim = 0.0
    for sd in eval_seeds:
        ord_list = make_orders_fn((0, 0), random.Random(sd))
        y_out, _ = v2.play_causal(st, ord_list, 0.0, lim, size)
        for s in rest:
            sig = s["sig"]
            if sig in victims:
                continue
            ord_tot += 1.0 / len(eval_seeds)
            if y_out.get(sig) is None:
                ord_fail += 1.0 / len(eval_seeds)
            if sig in lim:
                ord_tot_lim += 1.0 / len(eval_seeds)
                if y_out.get(sig) is None:
                    ord_fail_lim += 1.0 / len(eval_seeds)
    return {
        "ord_fail_alpha0": ord_fail,
        "ord_tot": ord_tot,
        "ord_fail_lim_alpha0": ord_fail_lim,
        "ord_tot_lim": ord_tot_lim,
    }


def make_200ms_subslot_state(r: dict) -> dict | None:
    """Split a 400-ms slot at t = 200 ms into two independent 200-ms sub-slots and return
    the sub-slot state containing the first victim (with pre-subslot reserves propagated
    exactly from any earlier non-attacker swaps in [0, 200) if victim is in [200, 400))."""
    st = r["state"]
    legs = st["_legs"]
    sw = st["swaps"]
    t_map = st["_t"]
    v_times = [t_map[s["sig"]] for s in sw if s["sig"] in legs["victims"]]
    if not v_times:
        return None
    v_half = 0 if min(v_times) < 200.0 else 1

    # Propagate reserves through earlier half [0, 200) if victim is in second half
    r_sub = dict(st["reserves"])
    kp = st["keep"]
    if v_half == 1:
        for s in sw:
            sig = s["sig"]
            if sig in legs["entry"] or sig in legs["exit"]:
                continue
            if t_map[sig] < 200.0:
                v2.swap(r_sub, kp, s, s["din"])

    # Keep attacker entry/exit legs + swaps belonging to v_half
    sub_swaps = []
    sub_t = {}
    for s in sw:
        sig = s["sig"]
        if sig in legs["entry"] or sig in legs["exit"]:
            sub_swaps.append(s)
            sub_t[sig] = max(0.0, min(199.999, t_map[sig] - (200.0 if v_half == 1 else 0.0)))
        else:
            h = 0 if t_map[sig] < 200.0 else 1
            if h == v_half:
                sub_swaps.append(s)
                sub_t[sig] = t_map[sig] - (200.0 if v_half == 1 else 0.0)

    sub_victims = {s["sig"] for s in sub_swaps if s["sig"] in legs["victims"]}
    if not sub_victims:
        return None

    return {
        "reserves": r_sub,
        "keep": kp,
        "swaps": sub_swaps,
        "entry": st["entry"],
        "exit": st["exit"],
        "victims": list(sub_victims),
        "_legs": {
            "entry": legs["entry"],
            "exit": legs["exit"],
            "victims": sub_victims,
            "last_exit": legs["last_exit"],
            "asset": legs["asset"],
        },
        "_t": sub_t,
        "_y0": st["_y0"],
    }


R1_SINGLE_GRID = [(1, 1)]
R1_SPAM_GRID = [(1, 1), (2, 2), (4, 4), (8, 8), (16, 16), (32, 32)]
R4_SINGLE_GRID = [(1, 0)]
R4_SPAM_GRID = [(1, 0), (1, 1), (2, 2), (4, 4), (8, 8)]


def _eval_one_case_worker(args):
    r, lim, sel_seeds, eval_seeds, sc = args
    st = r["state"]
    r0_out, r0_cf, r0_prof, r0_al = v3.eval_r0_adaptive(st, lim)
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]

    r0_v_exec = {}
    r0_v_loss = {}
    r0_loss = 0.0
    for s in rest:
        sig = s["sig"]
        if sig in victims:
            q1 = r0_out.get(sig)
            q0 = r0_cf.get(sig)
            r0_v_exec[sig] = 1.0 if q1 is not None else 0.0
            if q1 is not None and q0 is not None and q0 > 0:
                lv = s["din"] * (1.0 - q1 / q0)
                r0_v_loss[sig] = lv
                r0_loss += lv

    rules = {}
    for w_ms in (50, 100, 200, 400):
        rules[f"R2_avg_{w_ms}ms"] = eval_r2_custom(st, lim, w_ms, batch_fn=v2.batch)
        rules[f"R2_fmamm_{w_ms}ms"] = eval_r2_custom(st, lim, w_ms, batch_fn=batch_fmamm)

    for tag, arb_frac in (("half_arb", 0.5), ("full_arb", 1.0)):
        rules[f"R2_avg_400ms_{tag}"] = eval_r2_custom(st, lim, 400, batch_fn=v2.batch, arb_rebalance=arb_frac)
        rules[f"R2_fmamm_400ms_{tag}"] = eval_r2_custom(st, lim, 400, batch_fn=batch_fmamm, arb_rebalance=arb_frac)

    for w_ms in (50, 100, 200):
        rules[f"R2_avg_200slot_{w_ms}ms"] = eval_r2_custom(st, lim, w_ms, batch_fn=v2.batch, time_scale=0.5)
        rules[f"R2_fmamm_200slot_{w_ms}ms"] = eval_r2_custom(st, lim, w_ms, batch_fn=batch_fmamm, time_scale=0.5)

    r1_mk = lambda cap, g, rest=rest: v3.make_r1_order(rest, cap[0], cap[1], g)
    r1_a0 = eval_alpha0_causal(st, lim, r1_mk, eval_seeds)
    r1_single = v3.eval_causal_rule(st, lim, r1_mk, R1_SINGLE_GRID, sel_seeds, eval_seeds, r0_cf)
    r1_spam = v3.eval_causal_rule(st, lim, r1_mk, R1_SPAM_GRID, sel_seeds, eval_seeds, r0_cf)

    r4_mk = lambda cap, g, rest=rest: v3.make_r4_order(rest, 8, cap[1], cap[0], g, deterministic_merge=False)
    r4_fee = lambda cap: 2 * cap[0] + 2 * 7 * cap[1]
    r4_a0 = eval_alpha0_causal(st, lim, r4_mk, eval_seeds)
    r4_single = v3.eval_causal_rule(st, lim, r4_mk, R4_SINGLE_GRID, sel_seeds, eval_seeds, r0_cf, fee_copies_fn=r4_fee)
    r4_spam = v3.eval_causal_rule(st, lim, r4_mk, R4_SPAM_GRID, sel_seeds, eval_seeds, r0_cf, fee_copies_fn=r4_fee)

    rules["R1_single"] = r1_single
    rules["R1_spam"] = r1_spam
    rules["R4_k8_single"] = r4_single
    rules["R4_k8_spam"] = r4_spam

    rec_main = {
        "attacker": r["attacker"],
        "slot": r["slot"],
        "r0_loss": r0_loss,
        "r0_v_exec": r0_v_exec,
        "r0_v_loss": r0_v_loss,
        "victims": list(victims),
        "rules": rules,
    }
    fd_local = {
        "R1_random": (r1_a0["ord_fail_alpha0"], r1_single["ord_fail"], r1_spam["ord_fail"], r1_single["ord_tot"],
                      r1_a0["ord_fail_lim_alpha0"], r1_single["ord_fail_lim"], r1_spam["ord_fail_lim"], r1_single["ord_tot_lim"]),
        "R4_k8_shuf": (r4_a0["ord_fail_alpha0"], r4_single["ord_fail"], r4_spam["ord_fail"], r4_single["ord_tot"],
                       r4_a0["ord_fail_lim_alpha0"], r4_single["ord_fail_lim"], r4_spam["ord_fail_lim"], r4_single["ord_tot_lim"]),
    }
    for rn in ("R2_avg_400ms", "R2_fmamm_400ms", "R2_avg_50ms", "R2_fmamm_50ms"):
        rd = rules[rn]
        fd_local[rn] = (rd["ord_fail_alpha0"], rd["ord_fail"], rd["ord_fail"], rd["ord_tot"],
                        rd["ord_fail_lim_alpha0"], rd["ord_fail_lim"], rd["ord_fail_lim"], rd["ord_tot_lim"])

    rec_200 = None
    if sc == "B":
        st200 = make_200ms_subslot_state(r)
        if st200 is not None:
            r0_200_out, r0_200_cf, _, _ = v3.eval_r0_adaptive(st200, lim)
            legs2 = st200["_legs"]
            v200 = legs2["victims"]
            rest2 = [s for s in st200["swaps"] if s["sig"] not in legs2["entry"] and s["sig"] not in legs2["exit"]]
            r0_200_exec = {}
            r0_200_vloss = {}
            r0_200_loss = 0.0
            for s in rest2:
                sig = s["sig"]
                if sig in v200:
                    q1 = r0_200_out.get(sig)
                    q0 = r0_200_cf.get(sig)
                    r0_200_exec[sig] = 1.0 if q1 is not None else 0.0
                    if q1 is not None and q0 is not None and q0 > 0:
                        lv = s["din"] * (1.0 - q1 / q0)
                        r0_200_vloss[sig] = lv
                        r0_200_loss += lv

            sub_rules = {}
            for w_ms in (50, 100, 200):
                sub_rules[f"R2_avg_{w_ms}ms"] = eval_r2_custom(st200, lim, w_ms, batch_fn=v2.batch)
                sub_rules[f"R2_fmamm_{w_ms}ms"] = eval_r2_custom(st200, lim, w_ms, batch_fn=batch_fmamm)

            r1_2_mk = lambda cap, g, rest2=rest2: v3.make_r1_order(rest2, cap[0], cap[1], g)
            r4_2_mk = lambda cap, g, rest2=rest2: v3.make_r4_order(rest2, 8, cap[1], cap[0], g, deterministic_merge=False)
            sub_rules["R1_single"] = v3.eval_causal_rule(st200, lim, r1_2_mk, R1_SINGLE_GRID, sel_seeds, eval_seeds, r0_200_cf)
            sub_rules["R1_spam"] = v3.eval_causal_rule(st200, lim, r1_2_mk, R1_SPAM_GRID, sel_seeds, eval_seeds, r0_200_cf)
            sub_rules["R4_k8_single"] = v3.eval_causal_rule(st200, lim, r4_2_mk, R4_SINGLE_GRID, sel_seeds, eval_seeds, r0_200_cf, fee_copies_fn=r4_fee)
            sub_rules["R4_k8_spam"] = v3.eval_causal_rule(st200, lim, r4_2_mk, R4_SPAM_GRID, sel_seeds, eval_seeds, r0_200_cf, fee_copies_fn=r4_fee)

            rec_200 = {
                "attacker": r["attacker"],
                "slot": r["slot"],
                "r0_loss": r0_200_loss,
                "r0_v_exec": r0_200_exec,
                "r0_v_loss": r0_200_vloss,
                "victims": list(v200),
                "rules": sub_rules,
            }
    return rec_main, fd_local, rec_200


def main():
    rebuilt_p, timing_p, lim_p, out_p = [Path(a) for a in sys.argv[1:5]]
    out_p.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    raw_cases = [json.loads(l) for l in open(rebuilt_p, encoding="utf-8")]
    venue_all = C.Counter(str(r.get("venue", "unknown")) for r in raw_cases)
    status_all = C.Counter(str(r.get("status", "unknown")) for r in raw_cases)
    clmm_raw = [r for r in raw_cases if "clmm" in str(r.get("venue", "")).lower()]
    dlmm_raw = [r for r in raw_cases if "dlmm" in str(r.get("venue", "")).lower()]
    cpmm_bc_raw = len(raw_cases) - len(clmm_raw) - len(dlmm_raw)

    sol_cases = [r for r in raw_cases if r.get("status") == "ok" and r.get("asset") == WSOL and r.get("state")]
    sol_cases.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    T = json.loads(timing_p.read_text(encoding="utf-8"))
    LIM = json.loads(lim_p.read_text(encoding="utf-8"))

    for r in sol_cases:
        v2.prepare(r, T)

    pool_rho = {
        k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k]
        for k in ("victim", "other")
    }

    n_workers = min(8, os.cpu_count() or 4)
    res = {
        "version": "m6-replay-v4-fmamm-200ms-20261229",
        "early_venue_audit": {
            "total_early_strict_cases": len(raw_cases),
            "status_counts": dict(status_all),
            "venue_counts": dict(venue_all),
            "clmm_count": len(clmm_raw),
            "dlmm_count": len(dlmm_raw),
            "cpmm_or_bonding_curve_count": cpmm_bc_raw,
            "cpmm_or_bonding_curve_pct": round(100.0 * cpmm_bc_raw / len(raw_cases), 2),
            "sol_rebuilt_cases": len(sol_cases),
        },
        "scenarios": {},
    }

    for sc in ("B", "C"):
        rng_lim = random.Random(20261215)
        rng_draw = random.Random(20261228)
        tasks = []
        for r in sol_cases:
            st = r["state"]
            lim, _, _, _ = v3.build_limits(r, LIM, pool_rho, rng_lim, sc, exclude_router=False)
            if sc == "C" and not all(v in lim for v in st["_legs"]["victims"]):
                continue
            sel_seeds = [rng_draw.randrange(1 << 30) for _ in range(SEL_DRAWS)]
            eval_seeds = [rng_draw.randrange(1 << 30) for _ in range(EVAL_DRAWS)]
            tasks.append((r, lim, sel_seeds, eval_seeds, sc))

        records_main = []
        records_200ms = []
        fail_decomp = C.defaultdict(lambda: {"a0": 0.0, "single": 0.0, "spam": 0.0, "tot": 0.0,
                                             "a0_lim": 0.0, "single_lim": 0.0, "spam_lim": 0.0, "tot_lim": 0.0})

        with cf.ProcessPoolExecutor(max_workers=n_workers) as ex:
            for rec_main, fd_local, rec_200 in ex.map(_eval_one_case_worker, tasks, chunksize=16):
                records_main.append(rec_main)
                if rec_200 is not None:
                    records_200ms.append(rec_200)
                for rn, vals in fd_local.items():
                    fd = fail_decomp[rn]
                    fd["a0"] += vals[0]
                    fd["single"] += vals[1]
                    fd["spam"] += vals[2]
                    fd["tot"] += vals[3]
                    fd["a0_lim"] += vals[4]
                    fd["single_lim"] += vals[5]
                    fd["spam_lim"] += vals[6]
                    fd["tot_lim"] += vals[7]

        rule_names = list(records_main[0]["rules"].keys())
        summ_main = v3.summarize_suite(records_main, rule_names, cluster_key="attacker")

        # Paired bootstrap CIs: FM-AMM 400ms vs Avg 400ms, and FM-AMM 400ms vs R1/R4 spam
        by_att = C.defaultdict(list)
        for rec in records_main:
            by_att[rec["attacker"]].append(rec)
        paired = {}
        for a, b in (
            ("R2_fmamm_400ms", "R2_avg_400ms"),
            ("R2_fmamm_400ms", "R1_spam"),
            ("R2_fmamm_400ms", "R4_k8_spam"),
            ("R2_fmamm_50ms", "R2_avg_50ms"),
            ("R2_fmamm_200ms", "R2_avg_200ms"),
        ):
            paired[f"{a}_minus_{b}"] = v3.boot_ci_clustered(
                by_att,
                lambda Z, a=a, b=b: (
                    (1.0 - sum(z["rules"][a]["loss"] for z in Z) / sum(z["r0_loss"] for z in Z))
                    - (1.0 - sum(z["rules"][b]["loss"] for z in Z) / sum(z["r0_loss"] for z in Z))
                ),
            )

        fd_summary = {}
        for rname, fd in fail_decomp.items():
            tot = max(1e-9, fd["tot"])
            tot_l = max(1e-9, fd["tot_lim"])
            fd_summary[rname] = {
                "alpha0_reordering_only_pct": round(100.0 * fd["a0"] / tot, 2),
                "single_copy_adaptive_pct": round(100.0 * fd["single"] / tot, 2),
                "causal_spam_pct": round(100.0 * fd["spam"] / tot, 2),
                "delta_attacker_single_pp": round(100.0 * (fd["single"] - fd["a0"]) / tot, 2),
                "delta_attacker_spam_pp": round(100.0 * (fd["spam"] - fd["a0"]) / tot, 2),
                "explicit_limit_alpha0_pct": round(100.0 * fd["a0_lim"] / tot_l, 2),
                "explicit_limit_single_pct": round(100.0 * fd["single_lim"] / tot_l, 2),
                "explicit_limit_spam_pct": round(100.0 * fd["spam_lim"] / tot_l, 2),
            }

        sc_out = {
            "cases": len(records_main),
            "r0_adaptive_loss_sol": round(sum(z["r0_loss"] for z in records_main) / 1e9, 4),
            "rules": summ_main,
            "paired_diff_ci95": paired,
            "ordinary_failure_decomposition": fd_summary,
        }
        if sc == "B" and records_200ms:
            sub_names = list(records_200ms[0]["rules"].keys())
            sc_out["split_200ms_subslot"] = {
                "cases": len(records_200ms),
                "r0_adaptive_loss_sol": round(sum(z["r0_loss"] for z in records_200ms) / 1e9, 4),
                "rules": v3.summarize_suite(records_200ms, sub_names, cluster_key="attacker"),
            }
        res["scenarios"][sc] = sc_out
        print(f"Scenario {sc} complete in {time.time() - t0:.1f}s", flush=True)

    res["elapsed_s"] = round(time.time() - t0, 1)
    out_p.write_bytes((json.dumps(res, indent=2) + "\n").encode("utf-8"))
    print(f"Wrote {out_p} in {res['elapsed_s']}s")


if __name__ == "__main__":
    main()
