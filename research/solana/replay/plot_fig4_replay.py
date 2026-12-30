#!/usr/bin/env python3
"""Fig. 4 of the paper: victim-loss reduction of R1-R4 against R0, static vs adaptive attacker (tolerance 0).

Input: validation/evidence/strict-rule-20261212/replay_r0_r4.json. Output: fig4_replay.pdf/.png next to it.
Colours: reference palette slots 1-2 (validated; orange is below 3:1 on white, so values are also in Table tab:replay
and the two series differ by marker shape).
"""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]; EV = ROOT / "validation/evidence/strict-rule-20261212"
R = json.loads((EV / "replay_r0_r4.json").read_text())["rules"]
ROWS = [("R1 random order", "R1"), ("R2 batch, 50 ms", "R2_w50"), ("R2 batch, 100 ms", "R2_w100"),
        ("R2 batch, 200 ms", "R2_w200"), ("R2 batch, 400 ms", "R2_w400"), ("R3 leader penalty", "R3"),
        ("R4, $k=2$", "R4_k2"), ("R4, $k=4$", "R4_k4"), ("R4, $k=8$", "R4_k8")]
BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "font.size": 8, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": INK,
                     "pdf.fonttype": 42, "mathtext.fontset": "stix"})
fig, ax = plt.subplots(figsize=(3.5, 2.75))
for i, (lab, k) in enumerate(ROWS):
    y = len(ROWS) - 1 - i; r = R[k]
    s, a = 100 * r["static_reduction"], 100 * r["adaptive_reduction"]
    ax.plot([s, a], [y, y], color="#b3b3b3", lw=1.0, zorder=1)
    for v, ci, col, mk, fill, dy in ((s, r["static_reduction_ci95_by_attacker"], ORANGE, "D", "white", 0.13),
                                     (a, r["adaptive_reduction_ci95_by_attacker"], BLUE, "o", BLUE, -0.13)):
        ax.plot([100 * ci[0], 100 * ci[1]], [y + dy, y + dy], color=col, lw=1.2, solid_capstyle="round", zorder=2)
        ax.plot([v], [y + dy], marker=mk, ms=4.6, mfc=fill, mec=col, mew=1.2, ls="none", zorder=3)
for y in (len(ROWS) - 1.5, len(ROWS) - 5.5, len(ROWS) - 6.5):
    ax.axhline(y, color=GRID, lw=0.8, zorder=0)
ax.set_yticks(range(len(ROWS))); ax.set_yticklabels([l for l, _ in ROWS][::-1])
ax.set_xlim(0, 100); ax.set_ylim(-0.6, len(ROWS) - 0.4)
ax.set_xlabel("Reduction of victim loss against R0 (%)")
ax.xaxis.grid(True, color=GRID, lw=0.6); ax.set_axisbelow(True)
for sp in ("top", "right", "left"): ax.spines[sp].set_visible(False)
ax.tick_params(axis="y", length=0)
h = [plt.Line2D([], [], marker="D", ms=4.6, mfc="white", mec=ORANGE, mew=1.2, color=ORANGE, lw=1.2, label="Static attacker"),
     plt.Line2D([], [], marker="o", ms=4.6, mfc=BLUE, mec=BLUE, color=BLUE, lw=1.2, label="Adaptive attacker")]
ax.legend(handles=h, loc="lower center", bbox_to_anchor=(0.42, 1.0), ncol=2, frameon=False, handlelength=1.6, columnspacing=1.2)
fig.tight_layout(pad=0.3)
for ext in ("pdf", "png"):
    fig.savefig(EV / f"fig4_replay.{ext}", dpi=300)
print("written", EV / "fig4_replay.pdf")
