#!/usr/bin/env python3
"""Unified RQ3 Counterfactual Replay v2 (2026-12-27 revision).

Fixes all methodological issues identified in peer review while preserving frozen v1 scripts:
1. Counterfactual victim-loss valuation (REV-01):
       Loss = sum_{v in victims} d_in * (1 - q_1 / q_0)
   valuing missing tokens (q_0 - q_1) at the unmanipulated counterfactual price (d_in / q_0),
   naturally bounded above by d_in (no single 1 SOL swap can exceed 1 SOL loss).
2. Unified experimental footing (REV-02):
   - Single strategy grid ALPHAS = (0, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 5, 8)
   - Single RNG & Scenario B slippage-limit draw shared across Real-limits and Spam
   - Unified per-copy fee accounting (5,000 lamports base; + 50,000 lamports congestion check)
   - Causal on-chain state check in play_causal(): entry executes on first copy without peeking
     ahead at future swaps; exit executes only if pool target-token reserve r[B] has dropped
     below post-entry reserve r_after_entry (proving a same-direction buy actually occurred).
   - R2 FBA adaptive attacker can also attempt front-running in batch max(0, v0 - 1).
3. Full uncertainty & robustness reporting:
   - 1,000 attacker-clustered bootstrap 95% CIs for both victim-loss reduction and ordinary-swap
     failure rate across all rules.
   - Scenario B (imputed unread limits) and Scenario C (complete-case) sensitivity.
   - Outlier-trimmed sensitivity (excluding top-1 and top-5 R0 cases).

Usage:
    python m6_replay_v2.py rebuilt.jsonl timing_leaders.json limits.json out_dir/
"""

from __future__ import annotations

import collections as C
import json
import math
import random
import sys
import time
from pathlib import Path

WSOL = "So11111111111111111111111111111111111111112"
ALPHAS = (0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 8.0)
DRAWS_STATIC = 100
DRAWS_REAL = 60
BASE_FEE_LAMPORTS = 5_000
CONGESTION_FEE_LAMPORTS = 50_000


def swap(r: dict, kp: dict, s: dict, din: float) -> float:
    o = r[s["out"]] * din * kp[s["in"]] / (r[s["in"]] + din * kp[s["in"]])
    r[s["in"]] += din
    r[s["out"]] -= o
    return o


def batch(r: dict, kp: dict, orders: list) -> list[float]:
    """Uniform-price clearing of orders [(order, din)] on a constant-product pool."""
    if len(orders) == 1:
        return [swap(r, kp, orders[0][0], orders[0][1])]
    A = orders[0][0]["in"]
    B = orders[0][0]["out"]
    sa = sum(d for o, d in orders if o["in"] == A)
    sb = sum(d for o, d in orders if o["in"] == B)
    rA, rB = r[A], r[B]

    def ain(x: float) -> float:
        return rA * x / ((rB - x) * kp[A])

    def aout(y: float) -> float:
        return rA * y * kp[B] / (rB + y * kp[B])

    m = rA / rB
    if sa > 0 and (sb == 0 or sa / sb > m / kp[A]):
        lo, hi = 0.0, rB * (1 - 1e-12)
        for _ in range(200):
            x = (lo + hi) / 2
            if ain(x) * (x + sb) < sa * x:
                lo = x
            else:
                hi = x
        x = lo
        p = ain(x) / x if x > 0 else m
        r[A] += ain(x)
        r[B] -= x
    elif sb > 0 and (sa == 0 or sa / sb < m * kp[B]):
        lo, hi = 0.0, sb
        for _ in range(200):
            y = (lo + hi) / 2
            if (sa * y / aout(y) if y > 0 else 0) + y < sb:
                lo = y
            else:
                hi = y
        y = hi
        p = aout(y) / y
        r[A] -= aout(y)
        r[B] += y
    else:
        p = sa / sb
    return [d / p if o["in"] == A else d * p for o, d in orders]


def counterfactual_loss(st: dict, out_with: dict, out_without: dict) -> float:
    """Counterfactual SOL loss: sum_{v in victims} d_in * (1 - q_1 / q_0)."""
    L = 0.0
    victims = st["_legs"]["victims"]
    for s in st["swaps"]:
        sig = s["sig"]
        if sig in victims:
            q1 = out_with.get(sig)
            q0 = out_without.get(sig)
            if q1 is not None and q0 is not None and q0 > 0:
                loss_v = s["din"] * (1.0 - q1 / q0)
                assert loss_v <= s["din"] + 1e-6, f"Loss {loss_v} exceeded d_in {s['din']}"
                L += loss_v
    return L


def run_groups(st: dict, groups: list, legs: dict, scale=None, limit=None):
    """Execute groups of swaps sequentially or as uniform-price batches."""
    r = dict(st["reserves"])
    kp = st["keep"]
    out = {}
    bought = paid = got = sold = 0.0
    for g in groups:
        while True:
            orders = []
            for s in g:
                if s["sig"] in out and out[s["sig"]] is None:
                    continue
                if scale is not None and s["sig"] in legs["entry"]:
                    d = s["din"] * scale
                elif scale is not None and s["sig"] in legs["exit"]:
                    d = bought if s["sig"] == legs["last_exit"] else 0.0
                else:
                    d = s["din"]
                if d > 0:
                    orders.append((s, d))
            if not orders:
                break
            r0 = dict(r)
            y = batch(r, kp, orders) if len(orders) > 1 else None
            if y is None:
                s, d = orders[0]
                rr = dict(r)
                o = swap(rr, kp, s, d)
                if limit and s["sig"] in limit and o < limit[s["sig"]]:
                    out[s["sig"]] = None
                    break
                r.update(rr)
                y = [o]
            bad = [
                s["sig"]
                for (s, _), o in zip(orders, y)
                if limit and s["sig"] in limit and o < limit[s["sig"]]
            ]
            if bad:
                r.clear()
                r.update(r0)
                out.update({b: None for b in bad})
                continue
            for (s, d), o in zip(orders, y):
                out[s["sig"]] = o
                if s["sig"] in legs["entry"]:
                    paid += d
                    bought += o
                elif s["sig"] in legs["exit"]:
                    got += o
                    sold += d
            break
    A = legs["asset"]
    B = next(k for k in r if k != A)
    left = bought - sold
    if left > 1e-9:
        got += swap(r, kp, {"in": B, "out": A}, left)
    return out, got - paid


def play_causal(st: dict, order: list, al: float, lim: dict, size: float):
    """Causal on-chain execution for multi-copy state-checking attacker.

    - Entry copy ('E'): executes on the FIRST 'E' encountered (cannot see future swaps).
      Records post-entry target-token reserve r_after_entry = r[B].
    - Exit copy ('X'): executes ONLY if entry has executed (done and have > 0) AND
      current pool reserve r[B] < r_after_entry * (1 - 1e-9), meaning a same-direction
      buy actually moved the pool after entry.
    - Any leftover inventory at end of slot is unwound into the pool.
    """
    r = dict(st["reserves"])
    kp = st["keep"]
    L = st["_legs"]
    A = L["asset"]
    B = next(k for k in r if k != A)
    y = {}
    have = paid = got = 0.0
    done = False
    r_after_entry = 0.0
    for s in order:
        if s == "E":
            if al > 0 and not done:
                paid = size * al
                have = swap(r, kp, {"in": A, "out": B}, paid)
                r_after_entry = r[B]
                done = True
        elif s == "X":
            if done and have > 0 and r[B] < r_after_entry * (1.0 - 1e-9):
                got += swap(r, kp, {"in": B, "out": A}, have)
                have = 0.0
        else:
            q = dict(r)
            o = swap(q, kp, s, s["din"])
            if s["sig"] in lim and o < lim[s["sig"]]:
                y[s["sig"]] = None
            else:
                r = q
                y[s["sig"]] = o
    if have > 0:
        got += swap(r, kp, {"in": B, "out": A}, have)
    return y, got - paid


def seq(sw: list) -> list:
    return [[s] for s in sw]


def prepare(r: dict, T: dict) -> dict:
    st = r["state"]
    legs = {
        "entry": set(st["entry"]),
        "exit": set(st["exit"]),
        "victims": set(st["victims"]),
    }
    ex = [s["sig"] for s in st["swaps"] if s["sig"] in legs["exit"]]
    legs["last_exit"] = ex[-1]
    legs["asset"] = next(s["in"] for s in st["swaps"] if s["sig"] in legs["entry"])
    st["_legs"] = legs
    y0, _ = run_groups(st, seq(st["swaps"]), legs)
    st["_y0"] = y0
    st["_limit_zero"] = {k: y0[k] * (1.0 - 1e-9) for k in legs["victims"]}
    t = T["cases"][st["entry"][0]]
    n = t["max_tx_index"] + 1
    st["_t"] = {s["sig"]: 400.0 * t["tx_index"][s["sig"]] / n for s in st["swaps"]}
    return st


def build_rules(st: dict, allow_prev_batch_fba: bool = True) -> dict:
    sw = st["swaps"]
    legs = st["_legs"]
    isleg = lambda s: s["sig"] in legs["entry"] or s["sig"] in legs["exit"]
    rest = [s for s in sw if not isleg(s)]

    R = {
        "R0": lambda g: (seq(sw), seq(rest), seq(sw)),
        "R1": lambda g: (
            lambda q: (seq(q), seq([s for s in q if not isleg(s)]), seq(q))
        )(g.sample(sw, len(sw))),
    }
    for w in (50, 100, 200, 400):

        def r2(g, w=w):
            tb = lambda s: int(st["_t"][s["sig"]] // w)
            nb = max(tb(s) for s in sw) + 3

            def groups(items, when):
                G = [[] for _ in range(nb + 1)]
                for s in items:
                    G[when(s)].append(s)
                return [x for x in G if x]

            v0 = min(tb(s) for s in sw if s["sig"] in legs["victims"])
            # Single-copy adaptive: test entry in v0 (same batch) or v0-1 (front-run batch)
            be_opts = [v0]
            if allow_prev_batch_fba and v0 > 0:
                be_opts.append(v0 - 1)
            adapt_plans = [
                groups(
                    sw,
                    lambda s, be=be: be
                    if s["sig"] in legs["entry"]
                    else v0 + 1
                    if s["sig"] in legs["exit"]
                    else tb(s),
                )
                for be in be_opts
            ]
            return groups(sw, tb), groups(rest, tb), adapt_plans

        R[f"R2_w{w}"] = r2

    for k in (2, 4, 8):

        def r4(g, k=k):
            lane = {s["sig"]: g.randrange(k) for s in rest}
            a = g.randrange(k)
            order = list(range(k))
            g.shuffle(order)
            for s in sw:
                if isleg(s):
                    lane[s["sig"]] = a
            merge = lambda items: [s for j in order for s in items if lane[s["sig"]] == j]
            hit = any(lane[s["sig"]] == a for s in sw if s["sig"] in legs["victims"])
            adapt = seq(merge(sw)) if hit else seq(merge(rest))
            return seq(merge(sw)), seq(merge(rest)), adapt

        R[f"R4_k{k}"] = r4
    return R


def bootstrap_ci(attackers: list, by_att: dict, fn, n_boot: int = 1000, seed: int = 1) -> list[float]:
    allx = [z for a in attackers for z in by_att[a]]
    point = fn(allx)
    g = random.Random(seed)
    vals = []
    for _ in range(n_boot):
        sample = [z for a in g.choices(attackers, k=len(attackers)) for z in by_att[a]]
        try:
            vals.append(fn(sample))
        except ZeroDivisionError:
            pass
    vals.sort()
    lo = vals[int(0.025 * len(vals))]
    hi = vals[int(0.975 * len(vals)) - 1]
    return [round(point, 4), round(lo, 4), round(hi, 4)]


def run_static_and_zero_tol(R_cases: list, T: dict) -> dict:
    """Part 1: Static & zero-tolerance adaptive replay (R0-R4 + R3 leader penalty)."""
    rng = random.Random(20261213)
    rows = []
    for r in R_cases:
        st = prepare(r, T)
        legs = st["_legs"]
        res = {}
        for name, make in build_rules(st, allow_prev_batch_fba=True).items():
            draws = 1 if name.startswith(("R0", "R2")) else DRAWS_STATIC
            plans = [make(random.Random(rng.random())) for _ in range(draws)]
            # Static
            stat_L = 0.0
            for p in plans:
                w, _ = run_groups(st, p[0], legs, None, None)
                f, _ = run_groups(st, p[1], legs, None, None)
                stat_L += counterfactual_loss(st, w, f)
            stat_L /= draws

            # Zero-tolerance adaptive
            best = (0.0, 0.0, 0.0)  # (profit, alpha, loss)
            for al in ALPHAS[1:]:
                if name.startswith("R2"):
                    # plans[0][2] is a list of candidate entry-batch group lists
                    for g_adapt in plans[0][2]:
                        w, prof = run_groups(st, g_adapt, legs, al, st["_limit_zero"])
                        f, _ = run_groups(st, plans[0][1], legs, al, st["_limit_zero"])
                        if prof > best[0] + 1e-9:
                            best = (prof, al, counterfactual_loss(st, w, f))
                else:
                    tot_p = tot_l = 0.0
                    for p in plans:
                        w, prof = run_groups(st, p[2], legs, al, st["_limit_zero"])
                        f, _ = run_groups(st, p[1], legs, al, st["_limit_zero"])
                        tot_p += prof
                        tot_l += counterfactual_loss(st, w, f)
                    mp = tot_p / draws
                    if mp > best[0] + 1e-9:
                        best = (mp, al, tot_l / draws)
            res[name] = {
                "static_loss": stat_L,
                "adaptive_loss": best[2],
                "adaptive_profit": best[0],
                "adaptive_alpha": best[1],
            }
        rows.append((r, res))

    # R3 leader penalty
    L_map = T["leaders"]
    nl = len(L_map)
    rate = sum(v[1] for v in L_map.values()) / sum(v[0] for v in L_map.values())
    thr = 0.05 / nl

    def tail(mu: float, c: int) -> float:
        return 1.0 - sum(math.exp(-mu) * (mu**i) / math.factorial(i) for i in range(c))

    flag = {l for l, (n, c) in L_map.items() if c > 0 and tail(rate * n, c) < thr}
    cap = {
        l: max(c for c in range(L_map[l][1] + 1) if c == 0 or tail(rate * L_map[l][0], c) >= thr)
        for l in flag
    }
    by_leader = C.defaultdict(list)
    for r, res in rows:
        e = r["state"]["entry"][0]
        by_leader[T["cases"][e]["leader"]].append((res["R0"]["static_loss"], e))
    kept = set()
    for l, xs in by_leader.items():
        xs.sort(reverse=True)
        kept |= {e for _, e in (xs if l not in flag else xs[: cap[l]])}
    for r, res in rows:
        e = r["state"]["entry"][0]
        b = res["R0"]["static_loss"]
        fl = T["cases"][e]["leader"] in flag
        res["R3"] = {"static_loss": 0.0 if fl else b, "adaptive_loss": b if e in kept else 0.0}

    names = list(rows[0][1].keys())
    att = C.defaultdict(list)
    for x in rows:
        att[x[0]["attacker"]].append(x)
    attackers = sorted(att.keys())

    # Outlier check: sort by R0 static_loss
    r0_losses = sorted(
        ((x[1]["R0"]["static_loss"] / 1e9, x[0]["slot"], x[0]["attacker"]) for x in rows),
        reverse=True,
    )
    out_rules = {}
    for n in names:
        o = {}
        for kind in ("static", "adaptive"):
            tot = sum(x[1][n][f"{kind}_loss"] for x in rows)
            ci = bootstrap_ci(
                attackers,
                att,
                lambda Z, n=n, kind=kind: 1.0
                - sum(x[1][n][f"{kind}_loss"] for x in Z)
                / sum(x[1]["R0"]["static_loss"] for x in Z),
            )
            o[f"{kind}_loss_sol"] = round(tot / 1e9, 4)
            o[f"{kind}_reduction_ci95"] = ci
        # Trimmed sensitivity (drop top-1 and top-5 R0 static cases)
        ranked = sorted(rows, key=lambda x: x[1]["R0"]["static_loss"], reverse=True)
        for trim_k in (1, 5):
            sub = ranked[trim_k:]
            base_sub = sum(x[1]["R0"]["static_loss"] for x in sub)
            o[f"static_red_drop_top{trim_k}"] = round(
                1.0 - sum(x[1][n]["static_loss"] for x in sub) / base_sub, 4
            )
        out_rules[n] = o

    return {
        "sol_cases": len(rows),
        "attackers": len(attackers),
        "r0_observed_loss_sol": round(sum(x[1]["R0"]["static_loss"] for x in rows) / 1e9, 4),
        "top5_r0_static_losses_sol": [
            {"loss_sol": round(v, 4), "slot": sl, "attacker": a[:10]} for v, sl, a in r0_losses[:5]
        ],
        "r3_flagged_leaders": len(flag),
        "r3_leaders": nl,
        "rules": out_rules,
    }


def run_unified_real_limits_and_spam(
    R_cases: list, T: dict, LIM: dict, fee_lamports: int = BASE_FEE_LAMPORTS
) -> dict:
    """Part 2: Unified Real-Limits (Scenario B & C) and Causal Multi-Copy Spam on same R0 footing."""
    pool = {
        k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k]
        for k in ("victim", "other")
    }
    results = {}

    for sc in ("B", "C"):
        R = (
            R_cases
            if sc == "B"
            else [
                r
                for r in R_cases
                if all(
                    "rho" in LIM.get(f"{r['state']['entry'][0]}|{v}", {})
                    for v in r["state"]["victims"]
                )
            ]
        )
        rng = random.Random(20261215)
        rows_real = C.defaultdict(list)
        rows_spam = C.defaultdict(list) if sc == "B" else None

        for r in R:
            st = prepare(r, T)
            legs = st["_legs"]
            att = legs["entry"] | legs["exit"]
            sw_ord = [s for s in st["swaps"] if s["sig"] not in att]
            ord_sigs = [s["sig"] for s in sw_ord]
            size = sum(s["din"] for s in st["swaps"] if s["sig"] in legs["entry"])
            y0 = st["_y0"]
            V = legs["victims"]

            # Single shared slippage-limit draw per case (guarantees identical R0 footing!)
            lim = {}
            known = set()
            for s_sig in ord_sigs:
                o = LIM.get(f"{st['entry'][0]}|{s_sig}", {})
                role = "victim" if s_sig in V else "other"
                rho = o.get("rho")
                if rho is not None:
                    known.add(s_sig)
                elif sc == "B":
                    rho = rng.choice(pool[role])
                if rho is not None:
                    lim[s_sig] = rho * y0[s_sig] * (1.0 - 1e-9)

            # ---- (A) Single-copy Real-Limits Replay (R0, R1, R2, R4) ----
            for name, make in build_rules(st, allow_prev_batch_fba=True).items():
                n = 1 if name.startswith(("R0", "R2")) else DRAWS_REAL
                plans = [make(random.Random(rng.random())) for _ in range(n)]

                # None (no attacker)
                f_none = C.Counter()
                base_outs = []
                for p in plans:
                    b_out, _ = run_groups(st, p[1], legs, None, lim)
                    base_outs.append(b_out)
                    for s_sig in ord_sigs:
                        if b_out.get(s_sig) is None:
                            f_none["all"] += 1
                            if s_sig in known:
                                f_none["known"] += 1
                none_fail = {k: v / n for k, v in f_none.items()}

                # Adaptive single-copy (net of 2*fee_lamports for entry+exit, unified with spam!)
                best = (0.0, 0.0, none_fail, 0.0)  # (net_profit, loss, fail_dict, alpha)
                for al in ALPHAS[1:]:
                    if name.startswith("R2"):
                        for g_adapt in plans[0][2]:
                            w, prof = run_groups(st, g_adapt, legs, al, lim)
                            net_p = prof - 2 * fee_lamports
                            if net_p > best[0] + 1e-9:
                                f_c = C.Counter()
                                for s_sig in ord_sigs:
                                    if w.get(s_sig) is None:
                                        f_c["all"] += 1
                                        if s_sig in known:
                                            f_c["known"] += 1
                                best = (
                                    net_p,
                                    counterfactual_loss(st, w, base_outs[0]),
                                    dict(f_c),
                                    al,
                                )
                    else:
                        tot_p = tot_l = 0.0
                        f_c = C.Counter()
                        for p, b_out in zip(plans, base_outs):
                            w, prof = run_groups(st, p[2], legs, al, lim)
                            tot_p += prof - 2 * fee_lamports
                            tot_l += counterfactual_loss(st, w, b_out)
                            for s_sig in ord_sigs:
                                if w.get(s_sig) is None:
                                    f_c["all"] += 1
                                    if s_sig in known:
                                        f_c["known"] += 1
                        mp = tot_p / n
                        if mp > best[0] + 1e-9:
                            best = (mp, tot_l / n, {k: v / n for k, v in f_c.items()}, al)

                rows_real[name].append(
                    {
                        "a": r["attacker"],
                        "slot": r["slot"],
                        "n": len(ord_sigs),
                        "known": len(known),
                        "loss": best[1],
                        "profit": best[0],
                        "fail_all": best[2].get("all", 0.0),
                        "fail_known": best[2].get("known", 0.0),
                        "alpha": best[3],
                    }
                )

            # ---- (B) Causal Multi-Copy Spam Replay (Scenario B, exact same lim & ALPHAS & DRAWS_REAL) ----
            if sc == "B":
                # Helper for causal sequential spam evaluation with fresh out-of-sample draws
                def eval_causal_spam(plans_by_opt, fresh_fn):
                    top = None
                    for opt, P in plans_by_opt.items():
                        for al in ALPHAS[1:]:
                            pr_sum = 0.0
                            for p_ord, _, copies in P:
                                _, g_prof = play_causal(st, p_ord, al, lim, size)
                                pr_sum += g_prof - fee_lamports * copies
                            mp = pr_sum / len(P)
                            if top is None or mp > top[0]:
                                top = (mp, opt, al)
                    on = top is not None and top[0] > 0.0
                    opt, al = (top[1], top[2]) if on else (None, 0.0)
                    P_eval = fresh_fn(opt) if on else next(iter(plans_by_opt.values()))
                    n_p = len(P_eval)
                    tot_l = tot_p = tot_f = 0.0
                    for p_ord, b_ord, copies in P_eval:
                        y_base, _ = play_causal(st, b_ord, 0.0, lim, size)
                        if on:
                            w_out, g_prof = play_causal(st, p_ord, al, lim, size)
                            tot_l += counterfactual_loss(st, w_out, y_base)
                            tot_p += g_prof - fee_lamports * copies
                            tot_f += sum(w_out.get(s_sig) is None for s_sig in ord_sigs)
                        else:
                            tot_f += sum(y_base.get(s_sig) is None for s_sig in ord_sigs)
                    return {
                        "a": r["attacker"],
                        "slot": r["slot"],
                        "n": len(ord_sigs),
                        "loss": tot_l / n_p,
                        "profit": tot_p / n_p,
                        "fail_all": tot_f / n_p,
                        "opt": opt,
                        "alpha": al,
                    }

                # R0 baseline for spam = exact same R0 adaptive row from rows_real["R0"][-1]
                r0_row = rows_real["R0"][-1]
                rows_spam["R0"].append(
                    {
                        "a": r0_row["a"],
                        "slot": r0_row["slot"],
                        "n": r0_row["n"],
                        "loss": r0_row["loss"],
                        "profit": r0_row["profit"],
                        "fail_all": r0_row["fail_all"],
                        "opt": 0 if r0_row["alpha"] > 0 else None,
                        "alpha": r0_row["alpha"],
                    }
                )

                # R1 causal multi-copy spam
                def make_r1(n_copy):
                    out_p = []
                    for _ in range(DRAWS_REAL):
                        o = sw_ord + ["E"] * n_copy + ["X"] * n_copy
                        o = rng.sample(o, len(o))
                        out_p.append((o, [s for s in o if s not in ("E", "X")], 2 * n_copy))
                    return out_p

                rows_spam["R1"].append(
                    eval_causal_spam({nc: make_r1(nc) for nc in (1, 2, 4, 8, 16, 32)}, make_r1)
                )

                # R4_k causal multi-copy spam
                for k in (2, 4, 8):

                    def make_r4(n_copy, k=k):
                        out_p = []
                        for _ in range(DRAWS_REAL):
                            lanes = [[] for _ in range(k)]
                            a_lane = rng.randrange(k)
                            for s in sw_ord:
                                lanes[rng.randrange(k)].append(s)
                            full = []
                            copies = 2
                            for j in range(k):
                                x = list(lanes[j])
                                vi = [i for i, s in enumerate(x) if s["sig"] in V]
                                if j == a_lane:
                                    x = (
                                        x[: vi[0]] + ["E"] + x[vi[0] : vi[-1] + 1] + ["X"] + x[vi[-1] + 1 :]
                                        if vi
                                        else ["E"] + x + ["X"]
                                    )
                                else:
                                    for z in ["E"] * n_copy + ["X"] * n_copy:
                                        x.insert(rng.randrange(len(x) + 1), z)
                                    copies += 2 * n_copy
                                full.append(x)
                            od = rng.sample(range(k), k)
                            o = [s for j in od for s in full[j]]
                            out_p.append((o, [s for s in o if s not in ("E", "X")], copies))
                        return out_p

                    rows_spam[f"R4_k{k}"].append(
                        eval_causal_spam({nc: make_r4(nc) for nc in (0, 1, 2, 4, 8)}, make_r4)
                    )

                # R2_w FBA split-exit + front-run batch v0-1 spam
                A_tok = legs["asset"]
                B_tok = next(k_tok for k_tok in st["reserves"] if k_tok != A_tok)
                for w in (50, 100, 200, 400):
                    tb = lambda s, w=w: int(st["_t"][s["sig"]] // w)
                    v0 = min(tb(s) for s in sw_ord if s["sig"] in V)
                    nb = max(max(tb(s) for s in sw_ord), v0) + 6

                    def run_r2_split(al: float, q_split: int, be: int):
                        rr = dict(st["reserves"])
                        y = {}
                        have = paid = got = part = 0.0
                        for b_idx in range(nb):
                            g = [(s, s["din"]) for s in sw_ord if tb(s) == b_idx]
                            if al > 0 and b_idx == be:
                                g.append(({"sig": "E", "in": A_tok, "out": B_tok}, size * al))
                            if al > 0 and v0 < b_idx <= v0 + q_split and part > 0:
                                g.append(({"sig": "X", "in": B_tok, "out": A_tok}, part))
                            while g:
                                r0 = dict(rr)
                                o = batch(rr, st["keep"], g)
                                bad = [
                                    s["sig"]
                                    for (s, _), z in zip(g, o)
                                    if z < lim.get(s["sig"], 0.0)
                                ]
                                if not bad:
                                    break
                                rr.clear()
                                rr.update(r0)
                                y.update({z_sig: None for z_sig in bad})
                                g = [z for z in g if z[0]["sig"] not in bad]
                            else:
                                o = []
                            for (s, d), z in zip(g, o):
                                if s["sig"] == "E":
                                    paid = d
                                    have = z
                                    part = have / q_split
                                elif s["sig"] == "X":
                                    got += z
                                    have -= d
                                else:
                                    y[s["sig"]] = z
                        if have > 1e-9:
                            got += swap(rr, st["keep"], {"in": B_tok, "out": A_tok}, have)
                        return y, got - paid

                    y_base, _ = run_r2_split(0.0, 1, v0)
                    be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])
                    best_r2 = (0.0, 0.0, sum(y_base.get(s_sig) is None for s_sig in ord_sigs), None, 0.0)
                    for be in be_opts:
                        for q_split in (1, 2, 4):
                            for al in ALPHAS[1:]:
                                y_w, prof = run_r2_split(al, q_split, be)
                                net_p = prof - fee_lamports * (1 + q_split)
                                if net_p > best_r2[0] + 1e-9:
                                    best_r2 = (
                                        net_p,
                                        counterfactual_loss(st, y_w, y_base),
                                        sum(y_w.get(s_sig) is None for s_sig in ord_sigs),
                                        f"be={be},q={q_split}",
                                        al,
                                    )
                    rows_spam[f"R2_w{w}"].append(
                        {
                            "a": r["attacker"],
                            "slot": r["slot"],
                            "n": len(ord_sigs),
                            "loss": best_r2[1],
                            "profit": best_r2[0],
                            "fail_all": best_r2[2],
                            "opt": best_r2[3],
                            "alpha": best_r2[4],
                        }
                    )

        # Summarize Scenario sc
        attackers = sorted({r["attacker"] for r in R})

        def summarize(rows_dict):
            summary = {}
            r0_list = rows_dict["R0"]
            top5 = sorted(((x["loss"] / 1e9, x["slot"], x["a"][:10]) for x in r0_list), reverse=True)[:5]
            summary["_top5_R0_losses_sol"] = [
                {"loss_sol": round(v, 4), "slot": sl, "attacker": a} for v, sl, a in top5
            ]
            for name, xs in rows_dict.items():
                by_att = C.defaultdict(list)
                for x, b in zip(xs, r0_list):
                    by_att[x["a"]].append((x, b))
                red_ci = bootstrap_ci(
                    attackers,
                    by_att,
                    lambda Z: 1.0 - sum(x["loss"] for x, _ in Z) / sum(b["loss"] for _, b in Z),
                )
                fail_ci = bootstrap_ci(
                    attackers,
                    by_att,
                    lambda Z: sum(x["fail_all"] for x, _ in Z) / sum(x["n"] for x, _ in Z),
                )
                # Outlier-trimmed reduction (drop top-1 and top-5 R0 cases)
                paired = sorted(zip(xs, r0_list), key=lambda z: z[1]["loss"], reverse=True)
                trim = {}
                for k_drop in (1, 5):
                    sub = paired[k_drop:]
                    trim[f"red_drop_top{k_drop}"] = round(
                        1.0 - sum(x["loss"] for x, _ in sub) / sum(b["loss"] for _, b in sub), 4
                    )
                summary[name] = {
                    "loss_sol": round(sum(x["loss"] for x in xs) / 1e9, 4),
                    "profit_sol": round(sum(x["profit"] for x in xs) / 1e9, 4),
                    "reduction_ci95": red_ci,
                    "fail_all_ci95": fail_ci,
                    "no_trade": sum(x["alpha"] == 0 for x in xs),
                    **trim,
                }
            return summary

        results[f"scenario_{sc}_real_limits"] = {
            "cases": len(R),
            "attackers": len(attackers),
            "ordinary_swaps": sum(x["n"] for x in rows_real["R0"]),
            "known_limit_swaps": sum(x["known"] for x in rows_real["R0"]),
            "rules": summarize(rows_real),
        }
        if sc == "B":
            results["scenario_B_causal_spam"] = {
                "cases": len(R),
                "attackers": len(attackers),
                "fee_lamports_per_copy": fee_lamports,
                "rules": summarize(rows_spam),
            }
    return results


def main() -> None:
    t0 = time.time()
    rebuilt_path = Path(sys.argv[1])
    timing_path = Path(sys.argv[2])
    limits_path = Path(sys.argv[3])
    out_dir = Path(sys.argv[4])
    out_dir.mkdir(parents=True, exist_ok=True)

    T = json.loads(timing_path.read_text(encoding="utf-8"))
    LIM = json.loads(limits_path.read_text(encoding="utf-8"))
    R_cases = [
        json.loads(line)
        for line in rebuilt_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    R_cases = [r for r in R_cases if r["status"] == "ok" and r["asset"] == WSOL]

    print(f"Loaded {len(R_cases)} SOL cases. Running Part 1 (static & zero-tol)...", flush=True)
    part1 = run_static_and_zero_tol(R_cases, T)
    print(f"Part 1 done in {time.time() - t0:.1f}s. R0 static loss = {part1['r0_observed_loss_sol']} SOL", flush=True)

    t1 = time.time()
    print(f"Running Part 2 (unified Real-Limits B/C + Causal Spam, fee={BASE_FEE_LAMPORTS})...", flush=True)
    part2_base = run_unified_real_limits_and_spam(R_cases, T, LIM, fee_lamports=BASE_FEE_LAMPORTS)
    print(f"Part 2 (base fee) done in {time.time() - t1:.1f}s.", flush=True)

    t2 = time.time()
    print(f"Running Part 3 (congestion fee sensitivity, fee={CONGESTION_FEE_LAMPORTS})...", flush=True)
    part2_cong = run_unified_real_limits_and_spam(R_cases, T, LIM, fee_lamports=CONGESTION_FEE_LAMPORTS)
    print(f"Part 3 (congestion fee) done in {time.time() - t2:.1f}s.", flush=True)

    full_out = {
        "version": "rq3-v2-20261227",
        "loss_formula": "d_in * (1 - q_1 / q_0)",
        "alphas": list(ALPHAS),
        "draws_static": DRAWS_STATIC,
        "draws_real_and_spam": DRAWS_REAL,
        "runtime_s": round(time.time() - t0, 1),
        "static_and_zero_tol": part1,
        "unified_base_fee_5000": part2_base,
        "unified_congestion_fee_50000": {
            "scenario_B_causal_spam": part2_cong["scenario_B_causal_spam"]
        },
    }
    out_file = out_dir / "rq3_replay_v2_results.json"
    out_file.write_text(json.dumps(full_out, indent=2), encoding="utf-8")
    print(f"Saved {out_file} (total {full_out['runtime_s']}s)")


if __name__ == "__main__":
    main()
