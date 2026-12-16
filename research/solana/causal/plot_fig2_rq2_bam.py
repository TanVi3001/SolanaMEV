#!/usr/bin/env python3
"""Fig. 2 of the paper (RQ2): difference in strict sandwich cases per 1e5 swaps between leaders that join BAM and
never-joining leaders, by epochs relative to joining (6-epoch bins, base = last pre-join epoch of each cohort).

Input: the JSON written once by causal/rq2_confirm_analysis.py (key cohort_event_time_per_100k, plus primary,
primary_bootstrap and pretrend for the annotation). Plotting only: no estimate is computed here.
Usage: plot_fig2_rq2_bam.py <rq2_confirm_out.json> <out_dir> [first_bin, default -24]. Writes fig2_rq2_bam.pdf/.png.
Draw this only after the confirmatory run (pre-registration rq2-prereg-20261213).
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BLUE, INK, MUTED, GRID = "#257de0", "#191919", "#666666", "#e6e6e6"


def main() -> int:
    res = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    prof = res["cohort_event_time_per_100k"]
    # Pre-trend window of the plan is 24 epochs before joining; earlier bins are outside the design (the confirmatory
    # frame starts at epoch 940, 24 epochs before the first BAM epoch) and are not drawn.
    lo = int(sys.argv[3]) if len(sys.argv) > 3 else -24
    pts = sorted((int(k.split("..")[0]), v) for k, v in prof.items() if int(k.split("..")[0]) >= lo)
    x = [k + 2.5 for k, _ in pts]  # bin centre
    y = [v for _, v in pts]
    plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                         "font.size": 8, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED,
                         "ytick.color": MUTED, "pdf.fonttype": 42, "mathtext.fontset": "stix"})
    fig, ax = plt.subplots(figsize=(3.5, 2.2))
    ax.axhline(0, color=MUTED, lw=0.6)
    ax.axvline(0, color=MUTED, lw=0.6, ls=(0, (2, 2)))
    ax.plot(x, y, color=BLUE, lw=2.0, solid_capstyle="round", zorder=2)
    ax.plot(x, y, ls="none", marker="o", ms=4.5, mfc=BLUE, mec="white", mew=1.0, zorder=3)
    p, b = res.get("primary") or {}, (res.get("primary_bootstrap") or {}).get("ci95")
    if p and "beta" in p:
        import math
        eff = 100 * (math.exp(p["beta"]) - 1)
        txt = f"Poisson DiD: {eff:+.1f}%"
        if b:
            txt += f" [{100 * b[0]:+.1f}, {100 * b[1]:+.1f}]"
        ax.text(0.0, 1.03, txt, transform=ax.transAxes, va="bottom", fontsize=7, color=INK)
    ax.set_xlabel("Epochs relative to joining BAM (6-epoch bins)")
    ax.set_ylabel("Cases per $10^5$ swaps,\njoiners minus never-joiners")
    ax.yaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout(pad=0.3)
    out.mkdir(parents=True, exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(out / f"fig2_rq2_bam.{ext}", dpi=300)
    print("written", out / "fig2_rq2_bam.pdf")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
