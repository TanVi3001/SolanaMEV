#!/usr/bin/env python3
"""RQ3 v6 Common-Baseline Stress Audit (Arrival-Time Jitter & Cross-Slot Front-Running):

Recomputes the arrival-time jitter (sigma in {25, 50, 100} ms and Uniform(0, 400 ms) on
50 ms / 200 ms FBA) and cross-slot front-running (t-1 -> t -> t+1 on 400 ms FBA) stress
tests strictly under the EXACT v6 unified common-baseline filled-both user gain and
opportunity-cost (c_miss) accounting of `m6_replay_v6_unified_welfare.py` (Scenario B,
all 1,265 rebuilt SOL cases), removing every residual v5 legacy-metric welfare figure
from Section 6.4 and Supplemental Table S-IV.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m6_replay_v2 as v2  # noqa: E402
import m6_replay_v3 as v3  # noqa: E402
import m6_replay_v4_fmamm_200ms as v4  # noqa: E402
import m6_replay_v6_unified_welfare as u6  # noqa: E402

ALPHAS = v2.ALPHAS
BASE_FEE = v3.BASE_FEE
N_JDRAWS = 10


def eval_r2_common_baseline(
    st: dict,
    lim: dict,
    r0_out: dict,
    cf_seq_out: dict,
    w_ms: int,
    batch_fn,
    *,
    arb_rebalance: float = 0.0,
    t_override: dict | None = None,
    allow_prev_slot_entry: bool = False,
    entry_drift: float = 0.0,
    weight: float = 1.0,
    acc: dict | None = None,
) -> dict:
    if acc is None:
        acc = u6.empty_acc()
    sw = st["swaps"]
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
    t_map = t_override if t_override is not None else st["_t"]
    shift = 1 if allow_prev_slot_entry else 0
    tb_s = lambda s: int(t_map[s["sig"]] // w_ms) + shift
    nb = max(tb_s(s) for s in sw) + 3

    def mk_groups(items, when_fn):
        G = [[] for _ in range(nb + 1)]
        for s in items:
            G[when_fn(s)].append(s)
        return [x for x in G if x]

    cf_groups = mk_groups(rest, tb_s)
    cf_rule_out, _ = v4.run_groups_mode(st, cf_groups, legs, None, lim, batch_fn=batch_fn)

    v0 = min(tb_s(s) for s in sw if s["sig"] in victims)
    be_opts = [v0] + ([v0 - 1] if v0 > 0 else [])

    best_prof = 0.0
    best_out = cf_rule_out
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
            if allow_prev_slot_entry and be == 0 and entry_drift != 0.0:
                entry_sol = sum(s["din"] * al for s in sw if s["sig"] in legs["entry"])
                prof += entry_drift * entry_sol
            prof_net = prof - 2.0 * BASE_FEE
            if prof_net > best_prof + 1e-9:
                best_prof = prof_net
                best_out = w_out

    acc["profit_sol"] += weight * (best_prof / 1e9)
    u6.accumulate_draw_metrics(rest, victims, lim, r0_out, cf_seq_out, cf_rule_out, best_out, weight, acc)
    return acc


def _worker(task: tuple) -> dict:
    idx, r, lim = task
    st = r["state"]
    sw = st["swaps"]
    legs = st["_legs"]
    victims = legs["victims"]
    rest = [s for s in sw if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]

    cf_seq_out, _ = v2.run_groups(st, v2.seq(rest), legs, None, lim)

    # Exact adaptive R0 baseline matching m6_replay_v6_unified_welfare.py
    best_r0_p = -1e30
    best_r0_out = cf_seq_out
    for al in ALPHAS:
        w_out, prof = v2.run_groups(st, v2.seq(sw), legs, al, lim)
        p_net = prof - (2.0 * BASE_FEE if al > 0 else 0.0)
        if p_net > best_r0_p:
            best_r0_p, best_r0_out = p_net, w_out

    r0_acc = u6.empty_acc()
    r0_acc["profit_sol"] = max(0.0, best_r0_p) / 1e9
    u6.accumulate_draw_metrics(rest, victims, lim, best_r0_out, cf_seq_out, cf_seq_out, best_r0_out, 1.0, r0_acc)

    rules: dict[str, dict] = {"R0_adaptive": r0_acc}

    # 1. Arrival-time jitter on 50ms & 200ms FBA (10 independent draws per case)
    for mode, sigma in (("gauss_25ms", 25.0), ("gauss_50ms", 50.0), ("gauss_100ms", 100.0), ("uniform_400ms", -1.0)):
        for w_ms in (50, 200):
            for cname, bfn in (("FMAMM", v4.batch_fmamm), ("Avg", v2.batch)):
                acc = u6.empty_acc()
                for jd in range(N_JDRAWS):
                    rg = random.Random(idx * 997 + jd * 31 + w_ms)
                    if sigma > 0:
                        t_jit = {s["sig"]: min(399.999, max(0.0, st["_t"][s["sig"]] + rg.gauss(0.0, sigma))) for s in sw}
                    else:
                        t_jit = {s["sig"]: rg.uniform(0.0, 399.999) for s in sw}
                    eval_r2_common_baseline(
                        st, lim, best_r0_out, cf_seq_out, w_ms, bfn,
                        t_override=t_jit, weight=1.0 / N_JDRAWS, acc=acc,
                    )
                rules[f"Jitter_{cname}_{w_ms}ms_{mode}"] = acc

    # 2. Cross-slot (t-1 -> t -> t+1) front-running on 400ms FBA
    for cname, bfn in (("FMAMM", v4.batch_fmamm), ("Avg", v2.batch)):
        for dtag, drift, arb in (
            ("no_drift_monop", 0.0, 0.0),
            ("drift_m05_monop", -0.005, 0.0),
            ("drift_m10_monop", -0.010, 0.0),
            ("drift_m20_monop", -0.020, 0.0),
            ("no_drift_arb50", 0.0, 0.5),
        ):
            rules[f"CrossSlot_{cname}_400ms_{dtag}"] = eval_r2_common_baseline(
                st, lim, best_r0_out, cf_seq_out, 400, bfn,
                arb_rebalance=arb, allow_prev_slot_entry=True, entry_drift=drift,
            )

    return {"attacker": r["attacker"], "rules": rules}


def main() -> int:
    t0 = time.time()
    repo = Path(__file__).resolve().parents[3]
    ev = repo / "research" / "solana" / "validation" / "evidence" / "early-sample-20261215" / "analysis_469857"
    out_p = repo / "research" / "solana" / "validation" / "evidence" / "v6-20270101" / "rq3_v6_stress_common_baseline.json"

    cases = [json.loads(l) for l in (ev / "rebuilt.jsonl").open("r", encoding="utf-8") if l.strip()]
    cases = [r for r in cases if r.get("status") == "ok" and r.get("asset") == v2.WSOL and r.get("state")]
    cases.sort(key=lambda r: (r["epoch"], r["slot"], r["pool"]))
    timing = json.loads((ev / "timing_leaders.json").read_text(encoding="utf-8"))
    lim_all = json.loads((ev / "limits.json").read_text(encoding="utf-8"))
    for r in cases:
        v2.prepare(r, timing)
    pool_rho = {k: [o["rho"] for o in lim_all.values() if "rho" in o and o["role"] == k] for k in ("victim", "other")}

    rng_lim = random.Random(20261215)
    tasks = []
    for idx, r in enumerate(cases):
        lim_b, _, _, _ = v3.build_limits(r, lim_all, pool_rho, rng_lim, "B")
        tasks.append((idx, r, lim_b))

    print(f"[RQ3-v6-Stress] Running jitter & cross-slot common-baseline on {len(tasks)} Sc.B SOL cases...", flush=True)
    recs = []
    with cf.ProcessPoolExecutor(max_workers=6) as ex:
        for i, res in enumerate(ex.map(_worker, tasks, chunksize=32), 1):
            recs.append(res)
            if i % 300 == 0 or i == len(tasks):
                print(f"  {i}/{len(tasks)} done in {time.time()-t0:.1f}s", flush=True)

    import collections as C
    rnames = list(recs[0]["rules"].keys())
    by_att = C.defaultdict(list)
    for z in recs:
        by_att[z["attacker"]].append(z)
    r0_harm_tot = sum(z["rules"]["R0_adaptive"]["inc_attack_harm_sol"] for z in recs)
    r0_ord_fail_tot = sum(z["rules"]["R0_adaptive"]["ord_fail"] for z in recs)

    summary = {}
    for rn in rnames:
        harm_tot = sum(z["rules"][rn]["inc_attack_harm_sol"] for z in recs)
        comm_harm = sum(z["rules"][rn]["comm_inc_harm_sol"] for z in recs)
        comm_r0 = sum(z["rules"][rn]["comm_r0_harm_sol"] for z in recs)
        prof_tot = sum(z["rules"][rn]["profit_sol"] for z in recs)
        v_gain = sum(z["rules"][rn]["v_gain_both_sol"] for z in recs)
        o_gain = sum(z["rules"][rn]["o_gain_both_sol"] for z in recs)
        tot_gain_both = v_gain + o_gain
        v_both = sum(z["rules"][rn]["v_both"] for z in recs)
        v_lost = sum(z["rules"][rn]["v_r0_only"] for z in recs)
        v_new = sum(z["rules"][rn]["v_rule_only"] for z in recs)
        v_neither = sum(z["rules"][rn]["v_neither"] for z in recs)
        v_vol_lost = sum(z["rules"][rn]["v_vol_lost_sol"] for z in recs)
        v_vol_new = sum(z["rules"][rn]["v_vol_gained_sol"] for z in recs)
        o_both = sum(z["rules"][rn]["o_both"] for z in recs)
        o_lost = sum(z["rules"][rn]["o_r0_only"] for z in recs)
        o_new = sum(z["rules"][rn]["o_rule_only"] for z in recs)
        o_neither = sum(z["rules"][rn]["o_neither"] for z in recs)
        o_vol_lost = sum(z["rules"][rn]["o_vol_lost_sol"] for z in recs)
        o_vol_new = sum(z["rules"][rn]["o_vol_gained_sol"] for z in recs)
        ord_fail = sum(z["rules"][rn]["ord_fail"] for z in recs)
        ord_tot = sum(z["rules"][rn]["ord_tot"] for z in recs)
        ord_fail_lim = sum(z["rules"][rn]["ord_fail_lim"] for z in recs)
        ord_tot_lim = sum(z["rules"][rn]["ord_tot_lim"] for z in recs)

        red_ci = u6.boot_ci_att(by_att, lambda Z, rn=rn: 100.0 * (1.0 - sum(z["rules"][rn]["inc_attack_harm_sol"] for z in Z) / sum(z["rules"]["R0_adaptive"]["inc_attack_harm_sol"] for z in Z)), n_boot=500)
        gain_ci = u6.boot_ci_att(by_att, lambda Z, rn=rn: sum(z["rules"][rn]["v_gain_both_sol"] + z["rules"][rn]["o_gain_both_sol"] for z in Z), n_boot=500)
        leg_ci = u6.boot_ci_att(by_att, lambda Z, rn=rn: sum((z["rules"]["R0_adaptive"]["inc_attack_harm_sol"] - z["rules"][rn]["inc_attack_harm_sol"]) + z["rules"][rn]["o_gain_both_sol"] for z in Z), n_boot=500)

        net_vol_lost_tot = (v_vol_lost - v_vol_new) + (o_vol_lost - o_vol_new)
        opp_grid = {f"c_miss_{c:.1f}pct": round(tot_gain_both - (c / 100.0) * net_vol_lost_tot, 2) for c in (0.0, 0.5, 1.0, 2.0, 5.0)}

        summary[rn] = {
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
                "legacy_harm_saved_plus_ord_gain_ci95": [round(x, 2) for x in leg_ci],
            },
            "victim_execution_transitions": {
                "both_exec": round(v_both, 1),
                "r0_only_lost_fills": round(v_lost, 1),
                "rule_only_newly_filled": round(v_new, 1),
                "neither_exec": round(v_neither, 1),
                "lost_fill_vol_sol": round(v_vol_lost, 2),
                "newly_filled_vol_sol": round(v_vol_new, 2),
            },
            "net_lost_fill_volume_all_users_sol": round(net_vol_lost_tot, 2),
            "opportunity_cost_adjusted_welfare_sol": opp_grid,
        }

    payload = {
        "version": "m6-replay-v6-stress-common-baseline-20270101",
        "scenario": "B",
        "n_cases": len(recs),
        "r0_adaptive_harm_sol": round(r0_harm_tot, 2),
        "runtime_s": round(time.time() - t0, 1),
        "rules": summary,
    }
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print("\n=== JITTER FM-AMM (Common-Baseline Filled-Both Gain & c_miss=2%) ===", flush=True)
    for k, v in summary.items():
        if k.startswith("Jitter_FMAMM_") or k.startswith("CrossSlot_"):
            red = v["attack_harm_reduction_pct_ci95"][0]
            gb = v["common_baseline_r0_user_gain"]["total_filled_both_gain_sol_ci95"]
            cm2 = v["opportunity_cost_adjusted_welfare_sol"]["c_miss_2.0pct"]
            leg = v["common_baseline_r0_user_gain"]["legacy_harm_saved_plus_ord_gain_ci95"][0]
            print(f"  {k:36s}: red={red:6.2f}% | common_gain={gb[0]:+7.2f} [{gb[1]:+.1f}, {gb[2]:+.1f}] | c_miss2%={cm2:+7.2f} | legacy={leg:+7.2f}")
    print(f"DONE in {payload['runtime_s']}s -> {out_p}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
