#!/usr/bin/env python3
"""[P23] Joint Multi-Case (pool, slot) Replay & 2-CLMM Residual Audit (RQ3).

Replays all 56 multi-case (pool, slot) pairs (131 co-occurring cases out of 1,265 SOL cases;
75 excess cases beyond 1,190 unique (pool, slot) environments, covering 1,486 distinct victim
signatures) JOINTLY inside a single shared pool state:
  - Counterfactual q0_joint removes ALL co-occurring attackers in the (pool, slot) simultaneously.
  - Every distinct victim signature is evaluated ONCE (zero victim double-counting).
  - Under R0, R1 (single & causal spam), R2 400ms FBA, and R4 k=8 (shuf. & det., single & spam),
    all co-occurring attackers execute concurrently against the SAME shared AMM pool reserves.

Also compares against the 1,134 singleton (pool, slot) environments to report the complete
1,190-environment joint-slot replay metrics across Scenario B and Scenario C, and explicitly
documents the vault-balance CPMM pricing residuals of the 2 CLMM cases (< 8.25e-5).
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m6_replay_v2 as v2  # noqa: E402
import m6_replay_v3 as v3  # noqa: E402

WSOL = v2.WSOL
BASE_FEE = 5_000.0
EVAL_DRAWS = 30  # independent evaluation draws for joint replay


def play_joint_causal(st: dict, order: list, attackers: dict[int, dict], lim: dict):
    """Execute a joint causal order containing rest swaps and tagged copies ('E', cid) / ('X', cid),
    using exact `v2.swap` pool mechanics identical to `m6_replay_v2.play_causal`."""
    r = dict(st["reserves"])
    kp = st["keep"]
    A = st["_legs"]["asset"]
    B = next(k for k in r if k != A)
    cstate = {
        cid: {
            "al": info["al"],
            "size": info["size"],
            "done": False,
            "have": 0.0,
            "r_after_entry": 0.0,
        }
        for cid, info in attackers.items()
    }
    out = {}

    for item in order:
        if isinstance(item, tuple):
            kind, cid = item
            cs = cstate[cid]
            if cs["al"] <= 0.0:
                continue
            if kind == "E" and not cs["done"]:
                din = cs["size"] * cs["al"]
                if din > 0:
                    cs["have"] = v2.swap(r, kp, {"in": A, "out": B}, din)
                    cs["r_after_entry"] = r[B]
                    cs["done"] = True
            elif kind == "X" and cs["done"] and cs["have"] > 0.0:
                if r[B] < cs["r_after_entry"] * (1.0 - 1e-9):
                    v2.swap(r, kp, {"in": B, "out": A}, cs["have"])
                    cs["have"] = 0.0
        else:
            s = item
            q = dict(r)
            o = v2.swap(q, kp, s, s["din"])
            if s["sig"] in lim and o < lim[s["sig"]]:
                out[s["sig"]] = None
            else:
                r = q
                out[s["sig"]] = o

    # End-of-slot liquidation matching v2.play_causal
    for cid, cs in cstate.items():
        if cs["have"] > 0.0:
            v2.swap(r, kp, {"in": B, "out": A}, cs["have"])
            cs["have"] = 0.0

    return out


def play_joint_fba400(st: dict, attackers: dict[int, dict], lim: dict):
    """Joint full-slot 400ms uniform-price FBA with all co-occurring attackers simultaneously."""
    sw = st["swaps"]
    A = st["_legs"]["asset"]
    B = next(k for k in st["reserves"] if k != A)
    all_ent = {sig for info in attackers.values() for sig in info["entry_sigs"]}
    all_ext = {sig for info in attackers.values() for sig in info["exit_sigs"]}
    rest = [s for s in sw if s["sig"] not in all_ent and s["sig"] not in all_ext]

    merged_swaps = list(rest)
    ent_sigs = set()
    ext_sigs = set()
    for cid, info in attackers.items():
        if info["al"] > 0.0 and info["size"] > 0.0:
            esig = f"__JENT_{cid}"
            xsig = f"__JEXT_{cid}"
            ent_sigs.add(esig)
            ext_sigs.add(xsig)
            merged_swaps.append({"sig": esig, "in": A, "out": B, "din": info["size"] * info["al"]})
            merged_swaps.append({"sig": xsig, "in": B, "out": A, "din": 0.0})
    fake_legs = {"entry": ent_sigs, "exit": ext_sigs, "victims": set(), "asset": A, "last_exit": max(ext_sigs) if ext_sigs else None}
    batch1 = [s for s in merged_swaps if s["sig"] not in ext_sigs]
    batch2 = [s for s in merged_swaps if s["sig"] in ext_sigs]
    groups = [g for g in (batch1, batch2) if g]
    out, _ = v2.run_groups(st, groups, fake_legs, 1.0, lim)
    return out


def eval_joint_r0(st: dict, attackers: dict[int, dict], lim: dict):
    """Joint R0 adaptive: execute observed slot sequence with each co-occurring attacker scaled by its al_r0."""
    sw = st["swaps"]
    r = dict(st["reserves"])
    kp = st["keep"]
    A = st["_legs"]["asset"]
    B = next(k for k in r if k != A)
    ent_map = {}
    ext_map = {}
    for cid, info in attackers.items():
        for sig in info["entry_sigs"]:
            ent_map[sig] = cid
        for sig in info["exit_sigs"]:
            ext_map[sig] = cid

    held = C.defaultdict(float)
    out = {}
    for s in sw:
        sig = s["sig"]
        if sig in ent_map:
            cid = ent_map[sig]
            al = attackers[cid]["al"]
            if al <= 0.0:
                continue
            din = s["din"] * al
            held[cid] += v2.swap(r, kp, {"in": A, "out": B}, din)
        elif sig in ext_map:
            cid = ext_map[sig]
            tok = held[cid]
            if tok <= 0.0:
                continue
            v2.swap(r, kp, {"in": B, "out": A}, tok)
            held[cid] = 0.0
        else:
            q = dict(r)
            o = v2.swap(q, kp, s, s["din"])
            if sig in lim and o < lim[sig]:
                out[sig] = None
            else:
                r = q
                out[sig] = o
    for cid, tok in list(held.items()):
        if tok > 0.0:
            v2.swap(r, kp, {"in": B, "out": A}, tok)
    return out


def run_scenario(sol_cases: list[dict], LIM: dict, pool_lim: dict, sc: str, v3_res: dict):
    """Run exact joint-slot replay across all 1,190 (or 1,159 in Sc C) unique (pool, slot) pairs."""
    rng = random.Random(20261228 if sc == "B" else 20261229)

    # Filter cases matching m6_replay_v3 Scenario B / C exactly
    valid_cases = []
    case_limits = {}
    for idx, r in enumerate(sol_cases):
        st = r["state"]
        lim, has_rt, _, _ = v3.build_limits(r, LIM, pool_lim, rng, sc, exclude_router=False)
        if sc == "C":
            if any(v not in lim for v in st["_legs"]["victims"]):
                continue
        valid_cases.append((idx, r))
        case_limits[idx] = lim

    # Group valid cases by (pool, slot)
    by_ps = C.defaultdict(list)
    for idx, r in valid_cases:
        by_ps[(r["pool"], r["slot"])].append((idx, r))

    # First run individual case policy selection (exact same policies as v3) for each case
    # so we know each attacker's chosen (al, cap_t) under R0, R1_s, R1_sp, R2_400, R4_8s_s, R4_8s_sp, R4_8d_sp
    sel_seeds = [1000 + d for d in range(15)]
    eval_seeds = [2000 + d for d in range(EVAL_DRAWS)]

    case_pols = {}
    isolated_r0_loss = 0.0
    isolated_losses = C.defaultdict(float)

    for idx, r in valid_cases:
        st = r["state"]
        lim = case_limits[idx]
        legs = st["_legs"]
        rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
        r0_out, cf_out, _, al_r0 = v3.eval_r0_adaptive(st, lim)

        # Compute isolated R0 loss
        for s in rest:
            sig = s["sig"]
            if sig in legs["victims"]:
                q0, q1 = cf_out.get(sig), r0_out.get(sig)
                if q0 and q1 and q0 > 0:
                    isolated_r0_loss += s["din"] * (1.0 - q1 / q0)

        # Pick per-case policies on sel_seeds
        mk_r1 = lambda cap_t, g, rest=rest: v3.make_r1_order(rest, cap_t[0], cap_t[1], g)
        r1_s = v3.eval_causal_rule(st, lim, mk_r1, [(1, 1)], sel_seeds, eval_seeds, cf_out)
        r1_sp = v3.eval_causal_rule(st, lim, mk_r1, [(1, 1), (2, 2), (4, 4), (8, 8), (16, 16), (32, 32)], sel_seeds, eval_seeds, cf_out)
        r2_400 = v3.eval_r2_fba(st, lim, 400)

        mk_r4s = lambda cap_t, g, rest=rest: v3.make_r4_order(rest, 8, cap_t[1], cap_t[0], g, deterministic_merge=False)
        mk_r4d = lambda cap_t, g, rest=rest: v3.make_r4_order(rest, 8, cap_t[1], cap_t[0], g, deterministic_merge=True)
        fee_r4 = lambda cap_t: 2 * cap_t[0] + 2 * 7 * cap_t[1]
        r4_grid = [(1, 0), (1, 1), (2, 2), (4, 4), (8, 8)]
        r4s_s = v3.eval_causal_rule(st, lim, mk_r4s, [(1, 0)], sel_seeds, eval_seeds, cf_out, fee_copies_fn=fee_r4)
        r4s_sp = v3.eval_causal_rule(st, lim, mk_r4s, r4_grid, sel_seeds, eval_seeds, cf_out, fee_copies_fn=fee_r4)
        r4d_sp = v3.eval_causal_rule(st, lim, mk_r4d, r4_grid, sel_seeds, eval_seeds, cf_out, fee_copies_fn=fee_r4)

        isolated_losses["R1_single"] += r1_s["loss"]
        isolated_losses["R1_spam"] += r1_sp["loss"]
        isolated_losses["R2_400ms"] += r2_400["loss"]
        isolated_losses["R4_k8_shuf_single"] += r4s_s["loss"]
        isolated_losses["R4_k8_shuf_spam"] += r4s_sp["loss"]
        isolated_losses["R4_k8_det_spam"] += r4d_sp["loss"]

        case_pols[idx] = {
            "R0": (al_r0, [0, 0]),
            "R1_single": tuple(r1_s["policy"]),
            "R1_spam": tuple(r1_sp["policy"]),
            "R2_400ms": (r2_400["policy"][0], [0, 0]),
            "R4_k8_shuf_single": tuple(r4s_s["policy"]),
            "R4_k8_shuf_spam": tuple(r4s_sp["policy"]),
            "R4_k8_det_spam": tuple(r4d_sp["policy"]),
        }

    # Now evaluate ALL unique (pool, slot) pairs JOINTLY (singletons + 56 multi-case pairs simultaneously!)
    joint_r0_loss = 0.0
    joint_losses = C.defaultdict(float)
    multi_r0_loss = 0.0
    multi_losses = C.defaultdict(float)
    multi_iso_r0 = 0.0
    n_multi_pairs = 0
    n_multi_cases = 0
    distinct_victims_all = set()

    for ps_key, grp in sorted(by_ps.items()):
        is_multi = len(grp) > 1
        if is_multi:
            n_multi_pairs += 1
            n_multi_cases += len(grp)

        # Shared pool state from first case in (pool, slot) (identical reserves/keep/swaps!)
        st0 = grp[0][1]["state"]
        # Merge limits across all cases in this (pool, slot)
        lim_joint = {}
        for idx, _ in grp:
            lim_joint.update(case_limits[idx])

        all_ent = set()
        all_ext = set()
        all_vic = set()
        for idx, r in grp:
            legs = r["state"]["_legs"]
            all_ent |= legs["entry"]
            all_ext |= legs["exit"]
            all_vic |= legs["victims"]
        # Exclude any sig that is an attacker leg in another co-occurring case from victim evaluation
        pure_vic = all_vic - all_ent - all_ext
        distinct_victims_all |= pure_vic
        rest_joint = [s for s in st0["swaps"] if s["sig"] not in all_ent and s["sig"] not in all_ext]

        # True joint counterfactual q0 removing ALL co-occurring attackers simultaneously
        cf_out, _ = v2.run_groups(st0, v2.seq(rest_joint), {"entry": set(), "exit": set(), "victims": set(), "asset": st0["_legs"]["asset"]}, None, lim_joint)

        def build_att_dict(rule_name: str):
            d = {}
            for idx, r in grp:
                legs = r["state"]["_legs"]
                sz = sum(s["din"] for s in r["state"]["swaps"] if s["sig"] in legs["entry"])
                al, cap = case_pols[idx][rule_name]
                d[idx] = {
                    "al": al,
                    "cap": cap,
                    "size": sz,
                    "entry_sigs": legs["entry"],
                    "exit_sigs": legs["exit"],
                }
            return d

        def calc_vloss(y_out: dict) -> float:
            lv = 0.0
            for s in rest_joint:
                sig = s["sig"]
                if sig in pure_vic:
                    q0, q1 = cf_out.get(sig), y_out.get(sig)
                    if q0 and q1 and q0 > 0:
                        lv += s["din"] * (1.0 - q1 / q0)
            return lv

        # Joint R0
        r0_out = eval_joint_r0(st0, build_att_dict("R0"), lim_joint)
        lv_r0 = calc_vloss(r0_out)
        joint_r0_loss += lv_r0
        if is_multi:
            multi_r0_loss += lv_r0

        # Joint R2 400ms
        r2_out = play_joint_fba400(st0, build_att_dict("R2_400ms"), lim_joint)
        lv_r2 = calc_vloss(r2_out)
        joint_losses["R2_400ms"] += lv_r2
        if is_multi:
            multi_losses["R2_400ms"] += lv_r2

        # Joint R1 single & spam
        for rname in ("R1_single", "R1_spam"):
            atts = build_att_dict(rname)
            tot = 0.0
            for sd in eval_seeds:
                g = random.Random(sd)
                items = list(rest_joint)
                for cid, info in atts.items():
                    if info["al"] > 0.0:
                        ne, nx = info["cap"]
                        items.extend([("E", cid)] * ne + [("X", cid)] * nx)
                g.shuffle(items)
                tot += calc_vloss(play_joint_causal(st0, items, atts, lim_joint))
            lv = tot / len(eval_seeds)
            joint_losses[rname] += lv
            if is_multi:
                multi_losses[rname] += lv

        # Joint R4 k=8 shuffled & deterministic
        for rname, det in (("R4_k8_shuf_single", False), ("R4_k8_shuf_spam", False), ("R4_k8_det_spam", True)):
            atts = build_att_dict(rname)
            tot = 0.0
            for sd in eval_seeds:
                g = random.Random(sd)
                lanes = [[] for _ in range(8)]
                for s in rest_joint:
                    lanes[g.randrange(8)].append(s)
                for cid, info in atts.items():
                    if info["al"] > 0.0:
                        c_att, c_other = info["cap"]
                        a_lane = g.randrange(8)
                        for j in range(8):
                            nc = c_att if j == a_lane else c_other
                            if nc > 0:
                                lanes[j].extend([("E", cid)] * nc + [("X", cid)] * nc)
                for j in range(8):
                    g.shuffle(lanes[j])
                l_ord = list(range(8))
                if not det:
                    g.shuffle(l_ord)
                items = [it for j in l_ord for it in lanes[j]]
                tot += calc_vloss(play_joint_causal(st0, items, atts, lim_joint))
            lv = tot / len(eval_seeds)
            joint_losses[rname] += lv
            if is_multi:
                multi_losses[rname] += lv

    def pct_red(loss, base):
        return round(100.0 * (1.0 - loss / base), 2) if base > 0 else 0.0

    rules = ("R1_single", "R1_spam", "R2_400ms", "R4_k8_shuf_single", "R4_k8_shuf_spam", "R4_k8_det_spam")
    comp = {}
    for rn in rules:
        iso_r = pct_red(isolated_losses[rn], isolated_r0_loss)
        jnt_r = pct_red(joint_losses[rn], joint_r0_loss)
        comp[rn] = {
            "isolated_case_sum_red_pct": iso_r,
            "joint_slot_replay_red_pct": jnt_r,
            "diff_joint_minus_isolated_pp": round(jnt_r - iso_r, 2),
            "multi_case_subset_joint_red_pct": pct_red(multi_losses[rn], multi_r0_loss),
        }

    return {
        "n_cases_isolated": len(valid_cases),
        "n_unique_pool_slot_envs": len(by_ps),
        "n_multi_case_pairs": n_multi_pairs,
        "n_cases_in_multi_pairs": n_multi_cases,
        "n_distinct_victims_evaluated": len(distinct_victims_all),
        "isolated_r0_sol": round(isolated_r0_loss / 1e9, 4),
        "joint_r0_sol": round(joint_r0_loss / 1e9, 4),
        "multi_case_subset_joint_r0_sol": round(multi_r0_loss / 1e9, 4),
        "comparison": comp,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuilt", type=Path, required=True)
    ap.add_argument("--timing", type=Path, required=True)
    ap.add_argument("--limits", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    args = ap.parse_args()

    t0 = time.time()
    raw = [json.loads(l) for l in open(args.rebuilt, encoding="utf-8")]
    T = json.loads(args.timing.read_text(encoding="utf-8"))
    LIM = json.loads(args.limits.read_text(encoding="utf-8"))
    pool_lim = {
        k: [o["rho"] for o in LIM.values() if "rho" in o and o["role"] == k]
        for k in ("victim", "other")
    }
    sol = []
    clmm_audit = []
    for r in raw:
        if r.get("status") != "ok" or r.get("asset") != WSOL or not r.get("state"):
            continue
        v2.prepare(r, T)
        sol.append(r)
        if "CLMM" in str(r.get("venue", "")):
            clmm_audit.append({
                "slot": r["slot"],
                "pool": r["pool"],
                "venue": r["venue"],
                "pool_swaps": r["pool_swaps"],
                "heldout_swaps": r["heldout_swaps"],
                "max_cpmm_relative_error": r["max_error"],
                "keep": r["keep"],
            })

    print(f"[P23 Joint Replay] Loaded {len(sol)} SOL cases, {len(clmm_audit)} CLMM cases", flush=True)

    sc_b = run_scenario(sol, LIM, pool_lim, "B", {})
    print(f"[Scenario B] iso_r0={sc_b['isolated_r0_sol']} SOL vs joint_r0={sc_b['joint_r0_sol']} SOL", flush=True)
    for k, v in sc_b["comparison"].items():
        print(f"  {k}: iso={v['isolated_case_sum_red_pct']}% | joint={v['joint_slot_replay_red_pct']}% (diff={v['diff_joint_minus_isolated_pp']:+.2f} pp)", flush=True)

    sc_c = run_scenario(sol, LIM, pool_lim, "C", {})
    print(f"[Scenario C] iso_r0={sc_c['isolated_r0_sol']} SOL vs joint_r0={sc_c['joint_r0_sol']} SOL", flush=True)
    for k, v in sc_c["comparison"].items():
        print(f"  {k}: iso={v['isolated_case_sum_red_pct']}% | joint={v['joint_slot_replay_red_pct']}% (diff={v['diff_joint_minus_isolated_pp']:+.2f} pp)", flush=True)

    res = {
        "version": "rq3-joint-multicase-v3-20261229",
        "clmm_pricing_audit": clmm_audit,
        "scenarios": {"B": sc_b, "C": sc_c},
        "runtime_s": round(time.time() - t0, 1),
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"DONE P23 in {res['runtime_s']}s -> {args.out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
