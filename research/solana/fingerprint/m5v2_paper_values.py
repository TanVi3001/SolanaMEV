#!/usr/bin/env python3
"""Write the M5 numbers quoted in the paper as \\pqdef lines (format of data/values.tex).

Usage: m5v2_paper_values.py <evidence_dir> <build_dir> <out.tex> [--status mock|real]
Reads dualB_std.json, dualB_hard.json, dualB_std_B_scores.npz, t2_botneg.json, t2_importance.json,
build_meta.json from <evidence_dir> and windows.parquet from <build_dir>. Rerun after every rebuild; the text in
drafts/m5_rewrite_*.tex only refers to these keys.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq


def f3(x):
    return f"{x:.3f}"


def ci(c):
    return f"[{c[0]:.3f}, {c[1]:.3f}]"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ev"); ap.add_argument("build"); ap.add_argument("out")
    ap.add_argument("--status", default="mock")
    a = ap.parse_args()
    ev = Path(a.ev)
    J = lambda n: json.loads((ev / n).read_text())
    S, H = J("dualB_std.json"), J("dualB_hard.json")
    BS, BH = S["protocol_B"], H["protocol_B"]
    bot, imp, meta = J("t2_botneg.json"), J("t2_importance.json"), J("build_meta.json")
    z = np.load(ev / "dualB_std_B_scores.npz", allow_pickle=True)
    per_wallet = Counter(dict(zip(z["sets"], z["wallets"])).values())
    w = pq.read_table(Path(a.build) / "windows.parquet",
                      columns=["range", "wallet", "label", "n_main_cases", "n_other_cases", "f_n_swaps"]).to_pandas()
    att = set(w.loc[w.label == "pos", "wallet"])
    tgt = w[w.wallet.isin(att) & (w.n_main_cases == 0) & (w.n_other_cases == 0)]
    ch_s, ch_h = S["n"]["chance_hit1"], H["n"]["chance_hit1"]
    pooled = [BS[k]["hit1"] for k in ("gbdt", "gbdt_ctx", "hybrid")] + [BH[k]["hit1"] for k in ("gbdt", "gbdt_ctx", "hybrid")]
    lo_hi = sorted([BS["gbdt"]["wallet_macro_hit1"], BS["gbdt_ctx"]["wallet_macro_hit1"]])
    v = {
        "fpv_clusters": f"{w.range.nunique():,}",
        "fpv_windows": f"{len(w) / 1e6:.2f}M",
        "fpv_case_windows": f"{meta['pos_windows']:,}",
        "fpv_legsonly_windows": f"{meta['pos_windows_empty_after_mask']:,}",
        "fpv_legsonly_pct": f"{round(100 * meta['pos_windows_empty_after_mask'] / meta['pos_windows'])}",
        "fpv_sets": f"{S['n']['B_sets']:,}",
        "fpv_wallets": f"{S['n']['B_wallets']:,}",
        "fpv_top_wallet_sets": f"{max(per_wallet.values()):,}",
        "fpv_median_swaps": f"{np.median(tgt.f_n_swaps):g}",
        "fpv_chance_std": f3(ch_s), "fpv_chance_hard": f3(ch_h),
        "fpv_chance_pct": f"{round(100 * ch_s)}",
        "fpv_intro_lo_pct": f"{round(100 * lo_hi[0])}", "fpv_intro_hi_pct": f"{round(100 * lo_hi[1])}",
        "fpv_pooled_lo": f"{min(pooled):.2f}", "fpv_pooled_hi": f"{max(pooled):.2f}",
        "fpv_nofee_base": f3(imp["base_hit1"]), "fpv_nofee": f3(imp["drop_group"]["fee"]),
        "fpv_botneg": f3(bot["otherbot"]["disjoint"]["wallet_macro_hit1"]),
        "fpv_botneg_ci": ci(bot["otherbot"]["disjoint"]["ci_wallet_macro"]),
        "fpv_highfee": f3(bot["highfee"]["disjoint"]["wallet_macro_hit1"]),
        "fpv_highfee_ci": ci(bot["highfee"]["disjoint"]["ci_wallet_macro"]),
    }
    for tag, R in (("std", BS), ("hard", BH)):
        for k, name in (("gbdt", "gbdt"), ("gbdt_ctx", "ctx"), ("dual", "dual"), ("pool", "pool"),
                        ("seq", "seq"), ("hybrid", "hybrid"), ("static_mlp", "mlp")):
            v[f"fpv_{name}_{tag}"] = f3(R[k]["wallet_macro_hit1"])
            v[f"fpv_{name}_{tag}_ci"] = ci(R[k]["ci_wallet_macro_hit1"])
    lines = ["% M5 values, written by fingerprint/m5v2_paper_values.py; do not edit by hand"]
    lines += [f"\\pqdef{{{k}}}{{{a.status}}}{{{x}}}" for k, x in v.items()]
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    for k, x in v.items():
        print(k, x)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
