#!/usr/bin/env python3
"""RQ1 v5 Audit (Flaw 3 — Simpson's Paradox Stratification):
Stratifies Jito single-bundle alignment by exact tx_span (exit_tx_index - entry_tx_index)
across early main-class sandwiches (n=1,296 matched with exact tx_index in timing_leaders.json,
out of 1,364 early strict-rule cases) vs. 180 short-span distinct-pool non-sandwich controls
(hpc_v3_jito_short_controls_v2.csv).

Computes exact stratum-by-stratum rates (tx_span = 2, 3, 4, 5+), Fisher exact p-values,
and Mantel-Haenszel stratified odds ratio across tx_span in {2, 3, 4} so the paper reports
the Simpson's Paradox transparently without hiding tx_span=2 confounding.
"""
from __future__ import annotations

import collections as C
import csv
import json
import math
import time
from pathlib import Path
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "validation" / "evidence"


def main() -> int:
    t0 = time.time()
    jito = json.loads((EV / "early-sample-20261215/analysis_469857/jito.json").read_text(encoding="utf-8"))
    tl = json.loads((EV / "early-sample-20261215/analysis_469857/timing_leaders.json").read_text(encoding="utf-8"))
    cases_tl = tl["cases"]

    # Map early main-class (same_slot_adjacent) Jito rows to exact tx_span
    adj_rows = [r for r in jito["rows"] if r["tier"] == "same_slot_adjacent"]
    dist_rows = [r for r in jito["rows"] if r["tier"] == "same_slot_distant"]

    main_by_span = C.defaultdict(lambda: C.Counter())
    matched = 0
    unmatched = 0
    for r in adj_rows:
        ent, ex, res = r["entry"], r["exit"], r["result"]
        info = cases_tl.get(ent)
        if info and ent in info["tx_index"] and ex in info["tx_index"]:
            sp = int(info["tx_index"][ex]) - int(info["tx_index"][ent])
            bucket = str(sp) if sp <= 4 else ("5_10" if sp <= 10 else "11plus")
            main_by_span[bucket][res] += 1
            main_by_span["all_matched"][res] += 1
            if sp <= 4:
                main_by_span["span_le_4"][res] += 1
            matched += 1
        else:
            main_by_span["unmatched"][res] += 1
            unmatched += 1

    # Load 180 distinct-pool short-span controls
    ctrl_by_span = C.defaultdict(lambda: C.Counter())
    with open(EV / "v3-20261228/hpc_v3_jito_short_controls_v2.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            sp = int(r["tx_span"])
            res = r["jito_result"]
            ctrl_by_span[str(sp)][res] += 1
            ctrl_by_span["span_le_4"][res] += 1

    def summarize(cnt: C.Counter) -> dict:
        tot = sum(cnt.values())
        sh = cnt["all_three_one_bundle"]
        nb = cnt["no_bundle"]
        return {
            "total": tot,
            "all_three_one_bundle": sh,
            "rate": round(sh / tot, 4) if tot else None,
            "no_bundle": nb,
            "other": tot - sh - nb,
        }

    strata = {}
    mh_num = 0.0
    mh_den = 0.0
    for sp_k in ("2", "3", "4", "span_le_4"):
        m = summarize(main_by_span[sp_k])
        c = summarize(ctrl_by_span[sp_k])
        a, b = m["all_three_one_bundle"], m["total"] - m["all_three_one_bundle"]
        cc, d = c["all_three_one_bundle"], c["total"] - c["all_three_one_bundle"]
        odds, p_fish = stats.fisher_exact([[a, b], [cc, d]])
        strata[sp_k] = {
            "main": m,
            "distinct_pool_ctrl": c,
            "diff_pp": round((m["rate"] - c["rate"]) * 100, 2) if (m["rate"] is not None and c["rate"] is not None) else None,
            "odds_ratio": round(float(odds), 3) if math.isfinite(odds) else "inf",
            "fisher_p": round(float(p_fish), 6),
        }
        if sp_k in ("2", "3", "4"):
            n_tot = a + b + cc + d
            if n_tot > 0:
                mh_num += (a * d) / n_tot
                mh_den += (b * cc) / n_tot

    mh_or = round(mh_num / mh_den, 3) if mh_den > 0 else None

    # Also report exact pooled rates for all 1,364 main & 383 distant
    adj_all = C.Counter(r["result"] for r in adj_rows)
    dist_all = C.Counter(r["result"] for r in dist_rows)

    out = {
        "version": "rq1-jito-txspan-audit-v5-20261231",
        "runtime_s": round(time.time() - t0, 2),
        "early_main_total": len(adj_rows),
        "early_main_matched_tx_index": matched,
        "early_main_unmatched_tx_index": unmatched,
        "early_main_pooled": summarize(adj_all),
        "early_distant_pooled": summarize(dist_all),
        "main_by_span_all": {k: summarize(main_by_span[k]) for k in ("2", "3", "4", "5_10", "11plus", "span_le_4", "all_matched", "unmatched")},
        "strata_comparison_main_vs_distinct_ctrl": strata,
        "mantel_haenszel_or_span_2_3_4": mh_or,
    }
    out_p = EV / "v5-20261231/rq1_jito_txspan_audit_v5.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes((json.dumps(out, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
