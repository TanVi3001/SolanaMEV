#!/usr/bin/env python3
"""RQ3 v6 Out-of-Sample Policy-Learning Audit (Remark 2 Information-Value Test):

Directly addresses IEEE TDSC Reviewer #1's Remark 2 critique:
  "Specify what the searcher knows when selecting a policy for each historical case,
   including whether the other swaps and victim limits are already known. Fresh ordering
   draws address randomness conditional on that case. A policy fitted on earlier cases
   and evaluated on later ones would test the value of this information."

Chronologically splits all 1,265 rebuilt SOL cases (Scenario B) into:
  - Train split: first 632 earlier cases
  - Test split : last  633 later cases

Evaluates FOUR nested searcher information regimes on the EXACT SAME 633 chronological
test cases (identical 60 independent evaluation draws, 5,000-lamport/copy fee):
  1. I_full (Remark 2 benchmark): per-case optimization on 30 selection draws knowing slot
     order flow, pool reserves, and victim limits (conservative worst-case stress test).
  2. I_past_obs (train-fitted observable policy): (alpha*, m*) fitted strictly on the 632
     training cases within pre-slot observable strata (pool SOL reserve tercile x observed
     entry-to-reserve impact tercile), applied with ZERO per-case tuning to the 633 test cases.
  3. I_past_global (train-fitted single global policy): ONE single constant (alpha*, m*)
     maximizing total training profit on the 632 earlier cases, applied blindly to all 633
     test cases (including an abstention check: only attack if training stratum E[profit] > 0).
  4. I_static (non-adaptive): fixed alpha=1.0, single copy (m=1).

Measures exact Value of Case-Specific Information:
  Delta_Pi_info = Pi(I_full) - Pi(I_past_obs) and Pi(I_full) - Pi(I_past_global),
  alongside attacker-clustered 95% CIs on victim-loss reduction (%) and attacker profit (SOL)
  for R1 spam, R4 MCP k=8 (shuf.) spam, R2 Avg-FBA 400 ms, and R2 FM-AMM 400 ms.
"""
from __future__ import annotations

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
import m6_replay_v6_unified_welfare as u6  # noqa: E402

ALPHAS = v2.ALPHAS
WSOL = v2.WSOL
BASE_FEE = v3.BASE_FEE
SEL_DRAWS = v3.SEL_DRAWS
EVAL_DRAWS = v3.EVAL_DRAWS
R1_GRID = [(1, 1), (2, 2), (4, 4), (8, 8), (16, 16), (32, 32)]
R4_GRID = [(1, 0), (1, 1), (2, 2), (4, 4), (8, 8)]


def _pre_slot_features(r: dict) -> tuple[float, float]:
    """Observable pre-slot features known BEFORE seeing victim limits or other swaps in slot:
    (1) pre-slot SOL reserve in pool (SOL), (2) observed entry size / pre-slot SOL reserve."""
    st = r["state"]
    res_sol = float(st["reserves"].get(WSOL, 1.0)) / 1e9
    legs = st["_legs"]
    ent_sol = sum(float(s["din"]) for s in st["swaps"] if s["sig"] in legs["entry"]) / 1e9
    impact = ent_sol / max(1e-6, res_sol)
    return res_sol, impact


def _worker_grid_eval(task: tuple) -> dict:
    """Compute expected profit & victim loss across EVERY (alpha, cap) policy on 1 case.

    For train cases: evaluates on `sel_seeds` (30 draws) to fit past policies.
    For test cases : evaluates BOTH `sel_seeds` (for I_full oracle selection) AND `eval_seeds`
                     (60 independent draws for out-of-sample evaluation of ALL 4 regimes!).
    """
    idx, is_test, r, lim, sel_seeds, eval_seeds = task
    st = r["state"]
    sw = st["swaps"]
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    size = sum(s["din"] for s in sw if s["sig"] in legs["entry"])

    cf_seq, _ = v2.run_groups(st, v2.seq(rest), legs, None, lim)

    # Adaptive R0 baseline on this case
    best_r0_p = -1e30
    best_r0_out = cf_seq
    for al in ALPHAS:
        w_out, prof = v2.run_groups(st, v2.seq(sw), legs, al, lim)
        pn = prof - (2.0 * BASE_FEE if al > 0 else 0.0)
        if pn > best_r0_p:
            best_r0_p, best_r0_out = pn, w_out

    def calc_vloss(yo: dict, ref_cf: dict) -> float:
        tot = 0.0
        for s in rest:
            sig = s["sig"]
            if sig in victims:
                q1 = yo.get(sig)
                q0 = ref_cf.get(sig)
                if q1 is not None and q0 is not None and q0 > 0:
                    tot += float(s["din"]) * (1.0 - q1 / q0) / 1e9
        return tot

    r0_loss = calc_vloss(best_r0_out, cf_seq)

    def eval_rule_grid(rule_kind: str, cap_grid: list[tuple[int, int]]):
        # Pre-generate orders once per (cap, draw)
        sel_prof: dict[tuple, float] = {}
        ev_prof: dict[tuple, float] = {}
        ev_loss: dict[tuple, float] = {}

        # Always include abstention policy (0.0, (0, 0))
        sel_prof[(0.0, (0, 0))] = 0.0
        if is_test:
            ev_prof[(0.0, (0, 0))] = 0.0
            ev_loss[(0.0, (0, 0))] = 0.0

        for cap in cap_grid:
            if rule_kind == "R1":
                n_copies = cap[0] + cap[1]
                s_ords = [v3.make_r1_order(rest, cap[0], cap[1], random.Random(sd)) for sd in sel_seeds]
                e_ords = [v3.make_r1_order(rest, cap[0], cap[1], random.Random(sd)) for sd in eval_seeds] if is_test else []
            else:
                n_copies = 2 * cap[0] + 2 * 7 * cap[1]
                s_ords = [v3.make_r4_order(rest, 8, cap[1], cap[0], random.Random(sd), deterministic_merge=False) for sd in sel_seeds]
                e_ords = [v3.make_r4_order(rest, 8, cap[1], cap[0], random.Random(sd), deterministic_merge=False) for sd in eval_seeds] if is_test else []

            for al in ALPHAS[1:]:
                sp = 0.0
                for o in s_ords:
                    _, pr = v2.play_causal(st, o, al, lim, size)
                    sp += (pr - n_copies * BASE_FEE) / 1e9
                sel_prof[(al, cap)] = sp / len(sel_seeds)

                if is_test:
                    ep = el = 0.0
                    for o in e_ords:
                        yo, pr = v2.play_causal(st, o, al, lim, size)
                        ep += (pr - n_copies * BASE_FEE) / 1e9
                        el += calc_vloss(yo, cf_seq)
                    ev_prof[(al, cap)] = ep / len(eval_seeds)
                    ev_loss[(al, cap)] = el / len(eval_seeds)

        return sel_prof, ev_prof, ev_loss

    r1_sel, r1_evp, r1_evl = eval_rule_grid("R1", R1_GRID)
    r4_sel, r4_evp, r4_evl = eval_rule_grid("R4", R4_GRID)

    # R2 Avg-FBA 400ms & FM-AMM 400ms across ALPHAS
    def eval_r2_grid(bfn):
        cf_r2, _ = v4.run_groups_mode(st, [rest], legs, None, lim, batch_fn=bfn)
        g_ad = [
            [s for s in sw if s["sig"] not in legs["exit"]],
            [s for s in sw if s["sig"] in legs["exit"]],
        ]
        prof_map = {0.0: 0.0}
        loss_map = {0.0: 0.0}
        for al in ALPHAS[1:]:
            yo, pr = v4.run_groups_mode(st, g_ad, legs, al, lim, batch_fn=bfn)
            prof_map[al] = (pr - 2.0 * BASE_FEE) / 1e9
            loss_map[al] = calc_vloss(yo, cf_r2)
        return prof_map, loss_map

    avg_p, avg_l = eval_r2_grid(v2.batch)
    fm_p, fm_l = eval_r2_grid(v4.batch_fmamm)

    res_sol, impact = _pre_slot_features(r)
    return {
        "idx": idx,
        "is_test": is_test,
        "attacker": r["attacker"],
        "epoch": r["epoch"],
        "r0_loss": r0_loss,
        "r0_prof": max(0.0, best_r0_p) / 1e9,
        "res_sol": res_sol,
        "impact": impact,
        "R1": (r1_sel, r1_evp, r1_evl),
        "R4": (r4_sel, r4_evp, r4_evl),
        "R2_Avg": (avg_p, avg_l),
        "R2_FMAMM": (fm_p, fm_l),
    }


def boot_metrics(test_recs: list[dict], loss_list: list[float], prof_list: list[float], n_boot: int = 1000) -> dict:
    r0_tot = sum(z["r0_loss"] for z in test_recs)
    loss_tot = sum(loss_list)
    prof_tot = sum(prof_list)
    red_pt = 100.0 * (1.0 - loss_tot / max(1e-9, r0_tot))

    by_att = C.defaultdict(list)
    for z, lo, pr in zip(test_recs, loss_list, prof_list):
        by_att[z["attacker"]].append((z["r0_loss"], lo, pr))
    atts = sorted(by_att.keys())
    rng = random.Random(20270105)
    b_red, b_prof = [], []
    for _ in range(n_boot):
        s0 = sl = sp = 0.0
        for a in rng.choices(atts, k=len(atts)):
            for r0i, li, pi in by_att[a]:
                s0 += r0i; sl += li; sp += pi
        if s0 > 0:
            b_red.append(100.0 * (1.0 - sl / s0))
            b_prof.append(sp)
    b_red.sort(); b_prof.sort()
    return {
        "victim_loss_sol": round(loss_tot, 2),
        "victim_red_pct": round(red_pt, 2),
        "victim_red_ci95": [round(b_red[int(0.025 * len(b_red))], 2), round(b_red[int(0.975 * len(b_red))], 2)],
        "attacker_profit_sol": round(prof_tot, 2),
        "attacker_profit_ci95": [round(b_prof[int(0.025 * len(b_prof))], 2), round(b_prof[int(0.975 * len(b_prof))], 2)],
    }


def main() -> int:
    import argparse
    t0 = time.time()
    repo = Path(__file__).resolve().parents[3]
    ev = repo / "research" / "solana" / "validation" / "evidence" / "early-sample-20261215" / "analysis_469857"
    default_out = repo / "research" / "solana" / "validation" / "evidence" / "v6-20270101" / "rq3_v6_outofsample_policy.json"
    ap = argparse.ArgumentParser(description="Out-of-sample past-to-future RQ3 policy learning audit.")
    ap.add_argument("--out", type=Path, default=default_out)
    args = ap.parse_args()
    out_p = args.out

    cases = [json.loads(l) for l in (ev / "rebuilt.jsonl").open("r", encoding="utf-8") if l.strip()]
    cases = [r for r in cases if r.get("status") == "ok" and r.get("asset") == WSOL and r.get("state")]
    cases.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    T = json.loads((ev / "timing_leaders.json").read_text(encoding="utf-8"))
    LIM = json.loads((ev / "limits.json").read_text(encoding="utf-8"))
    for r in cases:
        v2.prepare(r, T)
    pool_rho = {k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k] for k in ("victim", "other")}

    split_idx = len(cases) // 2  # 632 train, 633 test
    rng_lim = random.Random(20261215)
    rng_draw = random.Random(20261228)
    tasks = []
    for idx, r in enumerate(cases):
        lim_b, _, _, _ = v3.build_limits(r, LIM, pool_rho, rng_lim, "B")
        sel_seeds = [rng_draw.randrange(1 << 30) for _ in range(SEL_DRAWS)]
        eval_seeds = [rng_draw.randrange(1 << 30) for _ in range(EVAL_DRAWS)]
        tasks.append((idx, idx >= split_idx, r, lim_b, sel_seeds, eval_seeds))

    print(f"[RQ3-OOS-Policy] Evaluating {split_idx} train / {len(cases)-split_idx} test cases across 4 info regimes...", flush=True)
    recs = []
    with cf.ProcessPoolExecutor(max_workers=6) as ex:
        for i, res in enumerate(ex.map(_worker_grid_eval, tasks, chunksize=24), 1):
            recs.append(res)
            if i % 300 == 0 or i == len(tasks):
                print(f"  {i}/{len(tasks)} done in {time.time()-t0:.1f}s", flush=True)

    train_recs = [z for z in recs if not z["is_test"]]
    test_recs = [z for z in recs if z["is_test"]]

    # Pre-slot observable bin boundaries learned STRICTLY on training set (3x3 = 9 strata)
    res_q = np.quantile([z["res_sol"] for z in train_recs], [1 / 3, 2 / 3])
    imp_q = np.quantile([z["impact"] for z in train_recs], [1 / 3, 2 / 3])

    def obs_bin(z: dict) -> tuple[int, int]:
        b0 = 0 if z["res_sol"] <= res_q[0] else (1 if z["res_sol"] <= res_q[1] else 2)
        b1 = 0 if z["impact"] <= imp_q[0] else (1 if z["impact"] <= imp_q[1] else 2)
        return (b0, b1)

    results = {}
    for rk in ("R1", "R4"):
        all_pols = list(train_recs[0][rk][0].keys())
        # 1. Past-fitted global policy (maximizing total training profit)
        glob_scores = {p: sum(z[rk][0][p] for z in train_recs) for p in all_pols}
        best_glob = max(all_pols, key=lambda p: glob_scores[p])

        # 2. Past-fitted observable-stratum policy (per pre-slot reserve x impact bin)
        by_bin = C.defaultdict(list)
        for z in train_recs:
            by_bin[obs_bin(z)].append(z)
        bin_pol = {}
        for bk, blst in by_bin.items():
            bs = {p: sum(z[rk][0][p] for z in blst) for p in all_pols}
            bin_pol[bk] = max(all_pols, key=lambda p: bs[p])

        # Static policy (alpha=1.0, single copy)
        static_pol = (1.0, (1, 1)) if rk == "R1" else (1.0, (1, 0))

        # Evaluate ALL 4 regimes on identical 633 test cases!
        reg_eval = {}
        for rname in ("I_full_oracle_case", "I_past_obs_stratum", "I_past_global", "I_static_single"):
            ll, pp = [], []
            for z in test_recs:
                sel_m, evp_m, evl_m = z[rk]
                if rname == "I_full_oracle_case":
                    pol = max(all_pols, key=lambda p: sel_m[p])
                elif rname == "I_past_obs_stratum":
                    pol = bin_pol.get(obs_bin(z), best_glob)
                elif rname == "I_past_global":
                    pol = best_glob
                else:
                    pol = static_pol
                ll.append(evl_m[pol])
                pp.append(evp_m[pol])
            reg_eval[rname] = boot_metrics(test_recs, ll, pp)

        pi_full = reg_eval["I_full_oracle_case"]["attacker_profit_sol"]
        pi_obs = reg_eval["I_past_obs_stratum"]["attacker_profit_sol"]
        pi_glob = reg_eval["I_past_global"]["attacker_profit_sol"]
        results[rk] = {
            "train_best_global_policy": {"alpha": best_glob[0], "copies": list(best_glob[1])},
            "train_obs_stratum_policies": {f"r{k[0]}_i{k[1]}": {"alpha": v[0], "copies": list(v[1])} for k, v in sorted(bin_pol.items())},
            "regimes_on_633_test": reg_eval,
            "value_of_case_specific_info_sol": {
                "full_minus_past_obs": round(pi_full - pi_obs, 2),
                "full_minus_past_global": round(pi_full - pi_glob, 2),
                "past_obs_retained_share_pct": round(100.0 * pi_obs / max(1e-9, pi_full), 1),
                "past_global_retained_share_pct": round(100.0 * pi_glob / max(1e-9, pi_full), 1),
            },
        }

    # R2 Avg-FBA 400ms & R2 FM-AMM 400ms across the same 4 info regimes
    for rk in ("R2_Avg", "R2_FMAMM"):
        all_als = list(train_recs[0][rk][0].keys())
        glob_al = max(all_als, key=lambda a: sum(z[rk][0][a] for z in train_recs))
        by_bin = C.defaultdict(list)
        for z in train_recs:
            by_bin[obs_bin(z)].append(z)
        bin_al = {bk: max(all_als, key=lambda a: sum(z[rk][0][a] for z in blst)) for bk, blst in by_bin.items()}

        reg_eval = {}
        for rname in ("I_full_oracle_case", "I_past_obs_stratum", "I_past_global", "I_static_a1"):
            ll, pp = [], []
            for z in test_recs:
                pm, lm = z[rk]
                if rname == "I_full_oracle_case":
                    al = max(all_als, key=lambda a: pm[a])
                elif rname == "I_past_obs_stratum":
                    al = bin_al.get(obs_bin(z), glob_al)
                elif rname == "I_past_global":
                    al = glob_al
                else:
                    al = 1.0
                ll.append(lm[al])
                pp.append(pm[al])
            reg_eval[rname] = boot_metrics(test_recs, ll, pp)

        pi_full = reg_eval["I_full_oracle_case"]["attacker_profit_sol"]
        pi_obs = reg_eval["I_past_obs_stratum"]["attacker_profit_sol"]
        pi_glob = reg_eval["I_past_global"]["attacker_profit_sol"]
        results[rk] = {
            "train_best_global_alpha": glob_al,
            "regimes_on_633_test": reg_eval,
            "value_of_case_specific_info_sol": {
                "full_minus_past_obs": round(pi_full - pi_obs, 2),
                "full_minus_past_global": round(pi_full - pi_glob, 2),
            },
        }

    payload = {
        "version": "m6-replay-v6-outofsample-policy-20270101",
        "scenario": "B",
        "train_n": len(train_recs),
        "test_n": len(test_recs),
        "train_epochs": [int(train_recs[0]["epoch"]), int(train_recs[-1]["epoch"])],
        "test_epochs": [int(test_recs[0]["epoch"]), int(test_recs[-1]["epoch"])],
        "test_r0_adaptive_harm_sol": round(sum(z["r0_loss"] for z in test_recs), 2),
        "test_r0_adaptive_profit_sol": round(sum(z["r0_prof"] for z in test_recs), 2),
        "runtime_s": round(time.time() - t0, 1),
        "rules": results,
    }
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print("\n=== OUT-OF-SAMPLE POLICY LEARNING (632 Train -> 633 Test, Sc.B) ===", flush=True)
    for rk in ("R1", "R4", "R2_Avg", "R2_FMAMM"):
        print(f"\n[{rk}] info_val={results[rk]['value_of_case_specific_info_sol']}")
        for rn, mv in results[rk]["regimes_on_633_test"].items():
            print(f"  {rn:22s}: red={mv['victim_red_pct']:6.2f}% {mv['victim_red_ci95']} | Pi={mv['attacker_profit_sol']:7.2f} SOL {mv['attacker_profit_ci95']}")
    print(f"\nDONE in {payload['runtime_s']}s -> {out_p}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
