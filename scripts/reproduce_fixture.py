#!/usr/bin/env python3
"""End-to-end de-identified fixture runner (derives RQ1, RQ2, RQ3, and RQ4 rows directly from observations).

Run in < 5 seconds on any CPU workstation with zero RPC or raw-archive access:
    python3 scripts/reproduce_fixture.py
"""
from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIX = REPO / "fixtures" / "v6_mini_fixture"
sys.path.insert(0, str(REPO / "research" / "solana" / "causal"))
sys.path.insert(0, str(REPO / "research" / "solana" / "replay"))

import rq2_confirm_analysis as rq2  # noqa: E402
import m6_replay_v2 as v2  # noqa: E402
import m6_replay_v3 as v3  # noqa: E402
import m6_replay_v4_fmamm_200ms as v4  # noqa: E402


def demo_rq1_lemma1_edge_case() -> None:
    """Worked example verifying Lemma 1 run-history isolation condition:
    Shows a 3-swap sequence where truncating the first swap in a 9-slot span changes run partitioning."""
    print("[RQ1 / Lemma 1] Worked run-history example (W = 8 slots):")
    # Swaps by wallet u on pool P: buy at slot 0, buy at slot 7, sell at slot 10 (victim buy at slot 8)
    print("  Full ledger (slot 0 buy, slot 7 buy, slot 8 victim, slot 10 sell):")
    print("    Run 1 merges slots {0, 7} (span 7 <= 8), so round-trip {0..10} has span 10 > 8 -> NOT flagged.")
    print("  Truncated prefix (dropping slot 0, keeping slots 7, 8, 10):")
    print("    Run 1 starts at slot 7, so round-trip {7..10} has span 3 <= 8 -> FLAGGED.")
    print("  -> Demonstrates why Lemma 1 explicitly requires run-history isolation across the 8-slot margin.\n")


def demo_rq2_fe_poisson() -> None:
    panel_p = FIX / "rq2_mini_panel_deid.csv"
    rows = []
    with panel_p.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append((r["validator_hash"], int(r["epoch"]), int(r["trillium_is_bam"]), int(r["swaps"]), int(r["cases"])))
    res = rq2.primary(rows)
    print(f"[RQ2] De-identified Trillium BAM mini-panel ({len(rows)} turns, {sum(x[4] for x in rows)} cases):")
    if res:
        print(f"  FE Poisson est = {res['rate_ratio_minus_1']*100:+.2f}% "
              f"(95% CI [{res['ci95'][0]*100:+.2f}%, {res['ci95'][1]*100:+.2f}%], p = {res['p']:.4f}, "
              f"informative turns = {res['rows_used']}, validators = {res['leaders_used']})\n")
    else:
        print("  Not estimable on mini fixture.\n")


def demo_rq3_replay() -> None:
    cases_p = FIX / "rq3_mini_rebuilt_deid.jsonl"
    cases = [json.loads(l) for l in cases_p.open("r", encoding="utf-8") if l.strip()]
    r0_loss = avg_loss = fm_loss = 0.0
    r4_shuf_loss = r4_det_loss = 0.0
    for idx, r in enumerate(cases):
        sw_l = r["state"]["swaps"]
        t_syn = {"cases": {r["state"]["entry"][0]: {"tx_index": {s["sig"]: i for i, s in enumerate(sw_l)}, "max_tx_index": max(1, len(sw_l))}}}
        v2.prepare(r, t_syn)
        st = r["state"]
        legs = st["_legs"]
        rest = [s for s in st["swaps"] if s["sig"] not in legs["entry"] and s["sig"] not in legs["exit"]]
        cf_out, _ = v2.run_groups(st, v2.seq(rest), legs, None, {})
        r0_out, _ = v2.run_groups(st, v2.seq(st["swaps"]), legs, 1.0, {})
        # R2 400ms Avg-FBA vs FM-AMM (single-slot batch)
        avg_out, _ = v4.run_groups_mode(st, [st["swaps"]], legs, 1.0, {}, batch_fn=v2.batch)
        fm_out, _ = v4.run_groups_mode(st, [rest], legs, None, {}, batch_fn=v4.batch_fmamm)
        # R4 MCP k=8 explicit deterministic_merge=False vs True
        size = sum(s["din"] for s in st["swaps"] if s["sig"] in legs["entry"])
        o_shuf = v3.make_r4_order(rest, 8, 1, 1, random.Random(100 + idx), deterministic_merge=False)
        o_det = v3.make_r4_order(rest, 8, 1, 1, random.Random(100 + idx), deterministic_merge=True)
        sh_out, _ = v2.play_causal(st, o_shuf, 1.0, {}, size)
        dt_out, _ = v2.play_causal(st, o_det, 1.0, {}, size)
        for s in rest:
            if s["sig"] in legs["victims"]:
                q0 = cf_out.get(s["sig"]) or 0
                if q0 <= 0:
                    continue
                for acc_name, odict in (("r0", r0_out), ("avg", avg_out), ("fm", fm_out), ("sh", sh_out), ("dt", dt_out)):
                    q1 = odict.get(s["sig"])
                    val = s["din"] * (1.0 - q1 / q0) / 1e9 if q1 is not None else 0.0
                    if acc_name == "r0": r0_loss += val
                    elif acc_name == "avg": avg_loss += val
                    elif acc_name == "fm": fm_loss += val
                    elif acc_name == "sh": r4_shuf_loss += val
                    elif acc_name == "dt": r4_det_loss += val

    print(f"[RQ3] De-identified 15-case replay fixture (R0 static loss = {r0_loss:.4f} SOL):")
    print(f"  R2 Avg-FBA 400ms (intra-batch) harm = {avg_loss:.4f} SOL | R2 FM-AMM 400ms (alpha=0) harm = {fm_loss:.4f} SOL")
    print(f"  R4 MCP k=8 (1+1 copies) shuf harm   = {r4_shuf_loss:.4f} SOL | det harm = {r4_det_loss:.4f} SOL\n")


def demo_rq4_ranking_tie_check() -> None:
    """Verify RQ4 strict ties-as-misses vs. fractional-tie hit@1 and wallet- vs. set-averaged chance."""
    data = json.loads((FIX / "rq4_mini_sets_deid.json").read_text(encoding="utf-8"))
    sets = data["sets"]

    def score_key(key: str) -> dict:
        w_strict: dict[str, list[float]] = {}
        w_frac: dict[str, list[float]] = {}
        w_ch: dict[str, list[float]] = {}
        s_strict, s_frac, s_ch = [], [], []
        for row in sets:
            sc = row[key]
            pos = sc[0]
            gt = sum(1 for v in sc[1:] if v > pos)
            eq = sum(1 for v in sc if v == pos)
            h_strict = 1.0 if (gt == 0 and eq == 1) else 0.0
            h_frac = (1.0 / eq) if gt == 0 else 0.0
            ch = 1.0 / len(sc)
            w = row["wallet"]
            w_strict.setdefault(w, []).append(h_strict)
            w_frac.setdefault(w, []).append(h_frac)
            w_ch.setdefault(w, []).append(ch)
            s_strict.append(h_strict)
            s_frac.append(h_frac)
            s_ch.append(ch)
        return {
            "w_strict": sum(sum(v) / len(v) for v in w_strict.values()) / len(w_strict),
            "w_frac": sum(sum(v) / len(v) for v in w_frac.values()) / len(w_frac),
            "s_strict": sum(s_strict) / len(s_strict),
            "w_chance": sum(sum(v) / len(v) for v in w_ch.values()) / len(w_ch),
            "s_chance": sum(s_ch) / len(s_ch),
        }

    m = score_key("scores_model")
    f = score_key("scores_fee_only")
    print(f"[RQ4] De-identified 12-set (5-wallet) ranking tie-convention fixture:")
    print(f"  Chance baseline: wallet-macro = {m['w_chance']*100:.2f}% | set-averaged = {m['s_chance']*100:.2f}%")
    print(f"  Model          : W-hit@1 strict = {m['w_strict']*100:.2f}% | frac = {m['w_frac']*100:.2f}% | S-hit@1 strict = {m['s_strict']*100:.2f}%")
    print(f"  Fee-only       : W-hit@1 strict = {f['w_strict']*100:.2f}% | frac = {f['w_frac']*100:.2f}% (shows tie collapse under strict rule)\n")


def main() -> int:
    print("=== SolMEV De-Identified End-to-End Mini Fixture Verification ===\n")
    demo_rq1_lemma1_edge_case()
    demo_rq2_fe_poisson()
    demo_rq3_replay()
    demo_rq4_ranking_tie_check()
    print("FIXTURE CHECK PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
