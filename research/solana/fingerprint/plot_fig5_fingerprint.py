#!/usr/bin/env python3
"""Fig. 5 of the paper: recognising sandwich-attacker wallets in clusters where they do not attack (T2),
evaluated on wallets never seen in training (5 folds grouped by wallet), wallet-macro hit@1 with 95% intervals.

Input: validation/evidence/m5-v2-20261214/dualB_std.json, dualB_hard.json. Output: fig5_fingerprint.pdf/.png there.
Colours: reference palette slots 1-2 as in Fig. 4; the two negative sets also differ by marker shape, and the
values are in the evidence README, so identity is not carried by colour alone.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "validation/evidence/m5-v2-20261214"
S = json.loads((EV / "dualB_std.json").read_text())["protocol_B"]
Hd = json.loads((EV / "dualB_hard.json").read_text())["protocol_B"]
ROWS = [("GBDT, window features", "gbdt"), ("GBDT + swap/pool context", "gbdt_ctx"),
        ("Sequence branch", "seq"), ("Pool branch", "pool"), ("Dual (sequence + pool)", "dual"),
        ("Hybrid (dual + window feat.)", "hybrid")]
BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
CHANCE = {"std": 0.048, "hard": 0.082}

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "font.size": 8, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED,
                     "ytick.color": INK, "pdf.fonttype": 42, "mathtext.fontset": "stix"})
fig, ax = plt.subplots(figsize=(3.5, 2.35))
for i, (lab, k) in enumerate(ROWS):
    y = len(ROWS) - 1 - i
    for res, col, mk, fill, dy, name in ((S, BLUE, "o", BLUE, 0.13, "Activity-matched negatives"),
                                         (Hd, ORANGE, "D", "white", -0.13, "Activity- and fee-matched negatives")):
        v, (lo, hi) = res[k]["wallet_macro_hit1"], res[k]["ci_wallet_macro_hit1"]
        ax.plot([lo, hi], [y + dy, y + dy], color=col, lw=1.0, solid_capstyle="round", zorder=2)
        ax.plot([v], [y + dy], marker=mk, ms=4.5 if mk == "o" else 4.2, mfc=fill, mec=col, mew=1.0, ls="none",
                zorder=3, label=name if i == 0 else None)
for c, col in ((CHANCE["std"], BLUE), (CHANCE["hard"], ORANGE)):
    ax.axvline(c, color=col, lw=0.6, ls=(0, (2, 2)), zorder=1)
ax.text(CHANCE["hard"] + 0.01, len(ROWS) - 0.55, "chance", color=MUTED, fontsize=7, va="center")
ax.set_yticks(range(len(ROWS)))
ax.set_yticklabels([r[0] for r in ROWS][::-1])
ax.set_xlim(0, 1)
ax.set_ylim(-0.6, len(ROWS) - 0.4)
ax.set_xlabel("Share of attacker wallets ranked first")
ax.xaxis.grid(True, color=GRID, lw=0.6)
ax.set_axisbelow(True)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
ax.tick_params(axis="y", length=0)
ax.legend(loc="lower center", bbox_to_anchor=(0.42, 1.0), ncol=1, frameon=False, fontsize=7, handletextpad=0.4)
fig.tight_layout(pad=0.3)
for ext in ("pdf", "png"):
    fig.savefig(EV / f"fig5_fingerprint.{ext}", dpi=300)
print("written", EV / "fig5_fingerprint.pdf")
