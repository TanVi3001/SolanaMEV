#!/usr/bin/env python3
"""Local RQ3 Sensitivity Audit v2.1 (REV-02 & REV-10):
1. R2 FBA Arrival-Time Sensitivity across 1,265 rebuilt SOL cases (Scenario B, real limits):
   - Linear baseline: t_i = 400 * tx_index / (max_tx_index + 1) (exact match to Table VIII)
   - Jittered arrivals (+/-25 ms and +/-50 ms uniform arrival jitter, 30 draws)
   - Front-loaded bursty arrivals: t_i = 400 * (tx_index / (max_tx_index + 1))**1.5
2. Complete Scenario C (1,230 complete-case SOL sandwiches):
   - Causal multi-copy spam (5,000 lamports/copy, exact same play_causal & copy grid as Scenario B)
   - R3 leader penalty static & adaptive evasion with 95% attacker-bootstrap CIs on Scenario C.
"""

from __future__ import annotations

import argparse
import collections as C
import json
import math
import random
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "research" / "solana" / "replay"))
import m6_replay_v2 as v2  # noqa: E402


def build_lim(st: dict, LIM: dict, pool: dict, rng: random.Random, impute: bool) -> dict:
    legs = st["_legs"]
    att = legs["entry"] | legs["exit"]
    V = legs["victims"]
    y0 = st["_y0"]
    lim = {}
    for s in st["swaps"]:
        s_sig = s["sig"]
        if s_sig in att:
            continue
        o = LIM.get(f"{st['entry'][0]}|{s_sig}", {})
        role = "victim" if s_sig in V else "other"
        rho = o.get("rho")
        if rho is None and impute:
            rho = rng.choice(pool[role])
        if rho is not None:
            lim[s_sig] = rho * y0[s_sig] * (1.0 - 1e-9)
    return lim


def build_r2_from_tmap(st: dict, w: int, tmap: dict[str, float]):
    sw = st["swaps"]
    legs = st["_legs"]
    isleg = lambda s: s["sig"] in legs["entry"] or s["sig"] in legs["exit"]
    rest = [s for s in sw if not isleg(s)]
    tb = lambda s: int(max(0.0, tmap[s["sig"]]) // w)
    nb = max(tb(s) for s in sw) + 3

    def groups(items, when):
        G = [[] for _ in range(nb + 1)]
        for s in items:
            G[when(s)].append(s)
        return [x for x in G if x]

    v0 = min(tb(s) for s in sw if s["sig"] in legs["victims"])
    be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])
    adapt_plans = [
        groups(
            sw,
            lambda s, be=be: be if s["sig"] in legs["entry"] else (v0 + 1 if s["sig"] in legs["exit"] else tb(s)),
        )
        for be in be_opts
    ]
    return groups(sw, tb), groups(rest, tb), adapt_plans


def eval_r2_arrival_modes(R_cases: list, T: dict, LIM: dict) -> dict:
    pool = {
        k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k]
        for k in ("victim", "other")
    }
    rng = random.Random(20261215)
    prepped = []
    for r in R_cases:
        st = v2.prepare(r, T)
        lim = build_lim(st, LIM, pool, rng, impute=True)
        prepped.append((r, st, lim))

    # Unified R0 adaptive loss on exact same Scenario B limits (net of 2*base fee)
    r0_by_case = []
    for r, st, lim in prepped:
        legs = st["_legs"]
        p0 = v2.build_rules(st, allow_prev_batch_fba=True)["R0"](random.Random(0))
        f_out, _ = v2.run_groups(st, p0[1], legs, None, lim)
        best_p, best_l = 0.0, 0.0
        for al in v2.ALPHAS[1:]:
            w_out, prof = v2.run_groups(st, p0[2], legs, al, lim)
            net_p = prof - 2 * v2.BASE_FEE_LAMPORTS
            if net_p > best_p + 1e-9:
                best_p = net_p
                best_l = v2.counterfactual_loss(st, w_out, f_out)
        r0_by_case.append(best_l)

    modes = [
        ("linear_uniform", 0.0, 1.0, 1),
        ("jitter_25ms", 25.0, 1.0, 30),
        ("jitter_50ms", 50.0, 1.0, 30),
        ("bursty_frontloaded_p1.5", 0.0, 1.5, 1),
    ]
    out = {"r0_loss_sol": round(sum(r0_by_case) / 1e9, 4), "modes": {}}
    for mname, jitter, power, draws in modes:
        res_mode = {}
        for w in (50, 100, 200, 400):
            case_rows = []
            for idx, (r, st, lim) in enumerate(prepped):
                legs = st["_legs"]
                sw = st["swaps"]
                ord_sigs = [s["sig"] for s in sw if not (s["sig"] in legs["entry"] or s["sig"] in legs["exit"])]
                g_m = random.Random(f"{mname}:{w}:{idx}")
                draw_plans = []
                for _ in range(draws):
                    tmap = {}
                    for s in sw:
                        u = st["_t"][s["sig"]] / 400.0
                        t_ms = 400.0 * (u ** power)
                        if jitter > 0:
                            t_ms = min(399.999, max(0.0, t_ms + g_m.uniform(-jitter, jitter)))
                        tmap[s["sig"]] = t_ms
                    draw_plans.append(build_r2_from_tmap(st, w, tmap))

                base_outs = []
                fail_noatk = 0.0
                for p in draw_plans:
                    f_out, _ = v2.run_groups(st, p[1], legs, None, lim)
                    base_outs.append(f_out)
                    fail_noatk += sum(f_out.get(sig) is None for sig in ord_sigs)

                best_p, best_l, best_fail = 0.0, 0.0, fail_noatk / draws
                max_eb = max(len(p[2]) for p in draw_plans)
                for al in v2.ALPHAS[1:]:
                    for eb_idx in range(max_eb):
                        tp = tl = tf = 0.0
                        for p, f_out in zip(draw_plans, base_outs):
                            cand_idx = min(eb_idx, len(p[2]) - 1)
                            w_out, prof = v2.run_groups(st, p[2][cand_idx], legs, al, lim)
                            tp += prof - 2 * v2.BASE_FEE_LAMPORTS
                            tl += v2.counterfactual_loss(st, w_out, f_out)
                            tf += sum(w_out.get(sig) is None for sig in ord_sigs)
                        if tp / draws > best_p + 1e-9:
                            best_p = tp / draws
                            best_l = tl / draws
                            best_fail = tf / draws
                case_rows.append((r["attacker"], r0_by_case[idx], best_l, best_fail, len(ord_sigs)))

            by_att = C.defaultdict(list)
            for row in case_rows:
                by_att[row[0]].append(row)
            atts = sorted(by_att.keys())
            red_ci = v2.bootstrap_ci(atts, by_att, lambda Z: 1.0 - sum(z[2] for z in Z) / sum(z[1] for z in Z))
            fail_ci = v2.bootstrap_ci(atts, by_att, lambda Z: sum(z[3] for z in Z) / sum(z[4] for z in Z))
            res_mode[f"R2_w{w}"] = {
                "loss_sol": round(sum(x[2] for x in case_rows) / 1e9, 4),
                "reduction_ci95": red_ci,
                "fail_all_ci95": fail_ci,
            }
            print(f"  [{mname:23s}] R2_w{w:3d}: red={100*red_ci[0]:5.1f}% [{100*red_ci[1]:4.1f},{100*red_ci[2]:4.1f}] fail={100*fail_ci[0]:5.2f}%", flush=True)
        out["modes"][mname] = res_mode
    return out


def eval_scenario_c_spam_and_r3(R_cases: list, T: dict, LIM: dict) -> dict:
    """Compute Scenario C (1,230 complete-case) causal spam + R3 static & adaptive 95% CIs."""
    kept_r = [
        r for r in R_cases
        if all("rho" in LIM.get(f"{r['state']['entry'][0]}|{v}", {}) for v in r["state"]["victims"])
    ]
    rng = random.Random(20261215)
    fee_lamports = v2.BASE_FEE_LAMPORTS
    rows_spam = C.defaultdict(list)
    r0_stat_rows = []
    by_leader = C.defaultdict(list)

    for r in kept_r:
        st = v2.prepare(r, T)
        legs = st["_legs"]
        att = legs["entry"] | legs["exit"]
        sw_ord = [s for s in st["swaps"] if s["sig"] not in att]
        ord_sigs = [s["sig"] for s in sw_ord]
        size = sum(s["din"] for s in st["swaps"] if s["sig"] in legs["entry"])
        y0 = st["_y0"]
        V = legs["victims"]
        A_tok = legs["asset"]
        B_tok = next(k_tok for k_tok in st["reserves"] if k_tok != A_tok)

        lim = {}
        for s_sig in ord_sigs:
            o = LIM.get(f"{st['entry'][0]}|{s_sig}", {})
            rho = o.get("rho")
            if rho is not None:
                lim[s_sig] = rho * y0[s_sig] * (1.0 - 1e-9)

        # R0 static for R3
        p0 = v2.build_rules(st, allow_prev_batch_fba=True)["R0"](random.Random(0))
        w_st, _ = v2.run_groups(st, p0[0], legs, None, None)
        f_st, _ = v2.run_groups(st, p0[1], legs, None, None)
        L0_st = v2.counterfactual_loss(st, w_st, f_st)
        e_sig = r["state"]["entry"][0]
        r0_stat_rows.append((r["attacker"], e_sig, L0_st))
        by_leader[T["cases"][e_sig]["leader"]].append((L0_st, e_sig))

        # R0 adaptive on Scenario C limits
        f0, _ = v2.run_groups(st, p0[1], legs, None, lim)
        best0 = (0.0, 0.0, sum(f0.get(s_sig) is None for s_sig in ord_sigs), 0.0)
        for al in v2.ALPHAS[1:]:
            w0, prof = v2.run_groups(st, p0[2], legs, al, lim)
            np0 = prof - 2 * fee_lamports
            if np0 > best0[0] + 1e-9:
                best0 = (np0, v2.counterfactual_loss(st, w0, f0), sum(w0.get(s_sig) is None for s_sig in ord_sigs), al)
        rows_spam["R0"].append({"a": r["attacker"], "n": len(ord_sigs), "loss": best0[1], "profit": best0[0], "fail_all": best0[2]})

        def eval_causal_spam(plans_by_opt, fresh_fn):
            top = None
            for opt, P in plans_by_opt.items():
                for al in v2.ALPHAS[1:]:
                    pr_sum = 0.0
                    for p_ord, _, copies in P:
                        _, g_prof = v2.play_causal(st, p_ord, al, lim, size)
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
                y_base, _ = v2.play_causal(st, b_ord, 0.0, lim, size)
                if on:
                    w_out, g_prof = v2.play_causal(st, p_ord, al, lim, size)
                    tot_l += v2.counterfactual_loss(st, w_out, y_base)
                    tot_p += g_prof - fee_lamports * copies
                    tot_f += sum(w_out.get(s_sig) is None for s_sig in ord_sigs)
                else:
                    tot_f += sum(y_base.get(s_sig) is None for s_sig in ord_sigs)
            return {"a": r["attacker"], "n": len(ord_sigs), "loss": tot_l / n_p, "profit": tot_p / n_p, "fail_all": tot_f / n_p}

        # R1 causal spam
        def make_r1(n_copy):
            out_p = []
            for _ in range(v2.DRAWS_REAL):
                o = sw_ord + ["E"] * n_copy + ["X"] * n_copy
                o = rng.sample(o, len(o))
                out_p.append((o, [s for s in o if s not in ("E", "X")], 2 * n_copy))
            return out_p

        rows_spam["R1"].append(eval_causal_spam({nc: make_r1(nc) for nc in (1, 2, 4, 8, 16, 32)}, make_r1))

        # R4 causal spam
        for k in (2, 4, 8):
            def make_r4(n_copy, k=k):
                out_p = []
                for _ in range(v2.DRAWS_REAL):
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
                            x = x[: vi[0]] + ["E"] + x[vi[0] : vi[-1] + 1] + ["X"] + x[vi[-1] + 1 :] if vi else ["E"] + x + ["X"]
                        else:
                            for z in ["E"] * n_copy + ["X"] * n_copy:
                                x.insert(rng.randrange(len(x) + 1), z)
                            copies += 2 * n_copy
                        full.append(x)
                    od = rng.sample(range(k), k)
                    o = [s for j in od for s in full[j]]
                    out_p.append((o, [s for s in o if s not in ("E", "X")], copies))
                return out_p

            rows_spam[f"R4_k{k}"].append(eval_causal_spam({nc: make_r4(nc) for nc in (0, 1, 2, 4, 8)}, make_r4))

        # R2 split-exit causal spam
        for w in (50, 100, 200, 400):
            tb = lambda s, w=w: int(st["_t"][s["sig"]] // w)
            v0 = min(tb(s) for s in sw_ord if s["sig"] in V)
            nb = max(max(tb(s) for s in sw_ord), v0) + 6

            def run_r2_split(al_val, q_split, b_entry):
                rr = dict(st["reserves"])
                y = {}
                paid = got = have = part = 0.0
                for b_idx in range(nb):
                    g = [(s, s["din"]) for s in sw_ord if tb(s) == b_idx]
                    if al_val > 0 and b_idx == b_entry:
                        g.append(({"sig": "E", "in": A_tok, "out": B_tok}, size * al_val))
                    if al_val > 0 and v0 < b_idx <= v0 + q_split and part > 0:
                        g.append(({"sig": "X", "in": B_tok, "out": A_tok}, part))
                    while g:
                        r0 = dict(rr)
                        o = v2.batch(rr, st["keep"], g)
                        bad = [s["sig"] for (s, _), z in zip(g, o) if z < lim.get(s["sig"], 0.0)]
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
                    got += v2.swap(rr, st["keep"], {"in": B_tok, "out": A_tok}, have)
                return y, got - paid

            y_base, _ = run_r2_split(0.0, 1, v0)
            be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])
            best_r2 = (0.0, 0.0, sum(y_base.get(s_sig) is None for s_sig in ord_sigs))
            for be in be_opts:
                for q_split in (1, 2, 4):
                    for al in v2.ALPHAS[1:]:
                        y_w, prof = run_r2_split(al, q_split, be)
                        net_p = prof - fee_lamports * (1 + q_split)
                        if net_p > best_r2[0] + 1e-9:
                            best_r2 = (net_p, v2.counterfactual_loss(st, y_w, y_base), sum(y_w.get(s_sig) is None for s_sig in ord_sigs))
            rows_spam[f"R2_w{w}"].append({"a": r["attacker"], "n": len(ord_sigs), "loss": best_r2[1], "profit": best_r2[0], "fail_all": best_r2[2]})

    attackers = sorted({r["attacker"] for r in kept_r})
    r0_list = rows_spam["R0"]
    spam_summary = {"cases": len(kept_r), "attackers": len(attackers), "rules": {}}
    for name, xs in rows_spam.items():
        by_att = C.defaultdict(list)
        for x, b in zip(xs, r0_list):
            by_att[x["a"]].append((x, b))
        red_ci = v2.bootstrap_ci(attackers, by_att, lambda Z: 1.0 - sum(x["loss"] for x, _ in Z) / sum(b["loss"] for _, b in Z))
        fail_ci = v2.bootstrap_ci(attackers, by_att, lambda Z: sum(x["fail_all"] for x, _ in Z) / sum(x["n"] for x, _ in Z))
        spam_summary["rules"][name] = {
            "loss_sol": round(sum(x["loss"] for x in xs) / 1e9, 4),
            "reduction_ci95": red_ci,
            "fail_all_ci95": fail_ci,
        }
        print(f"  [Scenario C spam] {name:8s}: red={100*red_ci[0]:5.1f}% [{100*red_ci[1]:4.1f},{100*red_ci[2]:4.1f}] fail={100*fail_ci[0]:5.2f}%", flush=True)

    # R3 on Scenario C
    L_map = T["leaders"]
    nl = len(L_map)
    rate = sum(v[1] for v in L_map.values()) / sum(v[0] for v in L_map.values())
    thr = 0.05 / nl

    def tail(mu: float, c: int) -> float:
        return 1.0 - sum(math.exp(-mu) * (mu**i) / math.factorial(i) for i in range(c))

    flag = {l for l, (n, c) in L_map.items() if c > 0 and tail(rate * n, c) < thr}
    cap = {l: max(c for c in range(L_map[l][1] + 1) if c == 0 or tail(rate * L_map[l][0], c) >= thr) for l in flag}
    kept_evade = set()
    for l, xs in by_leader.items():
        xs.sort(reverse=True)
        kept_evade |= {e for _, e in (xs if l not in flag else xs[: cap[l]])}
    r3_rows = [(a, L0, 0.0 if T["cases"][e]["leader"] in flag else L0, L0 if e in kept_evade else 0.0) for a, e, L0 in r0_stat_rows]
    by_att3 = C.defaultdict(list)
    for row in r3_rows:
        by_att3[row[0]].append(row)
    r3_c = {
        "cases": len(kept_r),
        "r3_static_reduction_ci95": v2.bootstrap_ci(attackers, by_att3, lambda Z: 1.0 - sum(z[2] for z in Z) / sum(z[1] for z in Z)),
        "r3_adaptive_evasion_reduction_ci95": v2.bootstrap_ci(attackers, by_att3, lambda Z: 1.0 - sum(z[3] for z in Z) / sum(z[1] for z in Z)),
    }
    print(f"  [Scenario C R3] static={r3_c['r3_static_reduction_ci95']} adaptive={r3_c['r3_adaptive_evasion_reduction_ci95']}", flush=True)
    return {"scenario_C_causal_spam": spam_summary, "scenario_C_r3": r3_c}


def main() -> int:
    ap = argparse.ArgumentParser(description="RQ3 R2 FBA arrival-time perturbation and complete Scenario C causal spam sensitivity audit.")
    ap.add_argument("--evidence-dir", type=Path, default=REPO / "research/solana/validation/evidence/early-sample-20261215/analysis_469857", help="Directory containing rebuilt.jsonl, timing_leaders.json, limits.json")
    ap.add_argument("--out", type=Path, default=REPO / "research/solana/validation/evidence/rq3-v2-20261227/rq3_v2_sensitivity.json", help="Output JSON path")
    args = ap.parse_args()
    t0 = time.time()
    ev = args.evidence_dir
    out_path = args.out

    R_cases = [json.loads(ln) for ln in (ev / "rebuilt.jsonl").open(encoding="utf-8") if ln.strip()]
    R_cases = [r for r in R_cases if r["status"] == "ok" and r["asset"] == v2.WSOL]
    T = json.loads((ev / "timing_leaders.json").read_text(encoding="utf-8"))
    LIM = json.loads((ev / "limits.json").read_text(encoding="utf-8"))

    print(f"[RQ3 Sens] Running R2 FBA arrival-time sensitivity on {len(R_cases)} SOL cases...", flush=True)
    r2_sens = eval_r2_arrival_modes(R_cases, T, LIM)
    print(f"[RQ3 Sens] Running complete Scenario C causal spam + R3...", flush=True)
    sc_c = eval_scenario_c_spam_and_r3(R_cases, T, LIM)

    payload = {
        "version": "rq3-v2.1-sensitivity",
        "r2_arrival_time_sensitivity": r2_sens,
        **sc_c,
        "runtime_s": round(time.time() - t0, 1),
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"[RQ3 Sens] Saved {out_path} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
