#!/usr/bin/env python3
"""Generate publication-grade real-data Figures 2, 3, and 4 for Elsevier Computer Networks.

Matches the advisor's draw-paper.sty & pqfig.sty palette while adhering to Elsevier
single-column artwork rules (90 mm width, Arial/DejaVu Sans 7-8 pt typography,
TrueType font embedding, grayscale-safe color + linestyle + marker pairing,
and 600-DPI PNG previews + vector PDFs).

Reads ONLY approved local result JSONL files (zero fabrication, zero extrapolation):
  - research/solana/data/results/step4_causal_real.jsonl  (Fig. 2 & Fig. 3)
  - research/solana/data/results/step5_replay_real.jsonl  (Fig. 4)

Outputs to:
  E:/BlockChain/Slot_by_Slot__Solana_MEV_extracted/demo_elsarticle/figures/
Original paper figures and data/values.tex are never modified.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

# Exact advisor color palette from figures/draw-paper.sty & figures/pqfig.sty
DRAW_INK = "#17324D"
DRAW_SLATE = "#667788"
DRAW_GRID = "#D7DDE5"
DRAW_BLUE = "#0072B2"    # pq a
DRAW_ORANGE = "#D55E00"  # pq b
DRAW_TEAL = "#009E73"    # pq c

MM_TO_IN = 1.0 / 25.4

REPO_ROOT = Path(__file__).resolve().parents[3]
RESULTS_DIR = REPO_ROOT / "research/solana/data/results"
OUT_DIR = REPO_ROOT.parent / "Slot_by_Slot__Solana_MEV_extracted/demo_elsarticle/figures"


def load_jsonl(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        data[str(row["key"])] = str(row["value"])
    return data


def setup_rcparams() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 7.0,
        "axes.labelsize": 7.4,
        "axes.labelcolor": DRAW_INK,
        "axes.edgecolor": DRAW_INK,
        "axes.linewidth": 0.60,
        "xtick.color": DRAW_INK,
        "ytick.color": DRAW_INK,
        "xtick.labelsize": 6.7,
        "ytick.labelsize": 6.7,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.width": 0.58,
        "ytick.major.width": 0.58,
        "xtick.major.size": 2.6,
        "ytick.major.size": 2.6,
        "grid.color": DRAW_GRID,
        "grid.linewidth": 0.40,
        "legend.frameon": False,
        "legend.fontsize": 6.6,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.unicode_minus": True,
    })


def style_axes(ax: plt.Axes, grid_axis: str = "y") -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(DRAW_INK)
    ax.spines["bottom"].set_color(DRAW_INK)
    ax.spines["left"].set_alpha(0.85)
    ax.spines["bottom"].set_alpha(0.85)
    ax.set_axisbelow(True)
    ax.grid(True, axis=grid_axis, color=DRAW_GRID, linewidth=0.40)


def plot_fig2_event(s4: dict[str, str], out_dir: Path) -> None:
    rels = list(range(-6, 7))
    rows = []
    for r in rels:
        prefix = f"f2_m{abs(r)}" if r < 0 else f"f2_p{r}"
        est = float(s4[f"{prefix}_est"])
        ci = float(s4[f"{prefix}_ci"])
        rows.append({"rel": r, "est": est, "ci": ci, "lo": est - ci, "hi": est + ci})

    with (out_dir / "fig2_event_real.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["rel", "est", "ci", "lo", "hi"])
        w.writeheader()
        w.writerows(rows)

    fig, ax = plt.subplots(figsize=(90 * MM_TO_IN, 54 * MM_TO_IN), dpi=600)
    style_axes(ax, grid_axis="y")

    xs = [r["rel"] for r in rows]
    ys = [r["est"] for r in rows]
    errs = [r["ci"] for r in rows]

    # Subtle post-BAM shading
    ax.axvspan(-0.5, 6.6, color=DRAW_BLUE, alpha=0.035, zorder=0)
    ax.axhline(0.0, color=DRAW_SLATE, linestyle="--", linewidth=0.65, zorder=1)
    ax.axvline(-0.5, color=DRAW_SLATE, linestyle=":", linewidth=0.80, zorder=1)

    ax.errorbar(
        xs, ys, yerr=errs,
        fmt="o", color=DRAW_BLUE, mfc=DRAW_BLUE, mec="white", mew=0.35,
        markersize=3.4, elinewidth=0.85, capsize=1.8, capthick=0.70,
        zorder=3,
    )

    ax.text(-3.6, 315, "Pre-BAM", color=DRAW_SLATE, fontsize=6.4, style="italic", ha="center", va="center")
    ax.text(3.0, 315, "Post-BAM", color=DRAW_SLATE, fontsize=6.4, style="italic", ha="center", va="center")
    ax.text(-1.0, -28, "Ref.", color=DRAW_SLATE, fontsize=5.8, ha="center", va="top")

    ax.set_xlim(-6.6, 6.6)
    ax.set_xticks(rels)
    ax.set_ylim(-245, 340)
    ax.set_yticks([-200, -100, 0, 100, 200, 300])
    ax.set_xlabel("Epochs relative to BAM adoption")
    ax.set_ylabel(r"Effect (per $10^4$ swaps)")

    fig.tight_layout(pad=0.35)
    fig.savefig(out_dir / "fig2_event.pdf")
    fig.savefig(out_dir / "fig2_event.png", dpi=600)
    plt.close(fig)


def plot_fig3_dose(s4: dict[str, str], out_dir: Path) -> None:
    ms_list = [400, 350, 300, 250, 200]
    rows = []
    for ms in ms_list:
        rows.append({
            "ms": ms,
            "same": float(s4[f"f3_same_{ms}"]),
            "cross": float(s4[f"f3_cross_{ms}"]),
            "evasive": float(s4[f"f3_evasive_{ms}"]),
        })

    with (out_dir / "fig3_dose_real.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["ms", "same", "cross", "evasive"])
        w.writeheader()
        w.writerows(rows)

    fig, ax = plt.subplots(figsize=(90 * MM_TO_IN, 54 * MM_TO_IN), dpi=600)
    style_axes(ax, grid_axis="y")

    xs = [r["ms"] for r in rows]
    # Grayscale-safe linestyle + marker + color pairing
    ax.plot(xs, [r["same"] for r in rows], color=DRAW_BLUE, linestyle="-", marker="o",
            markersize=4.2, mec="white", mew=0.40, linewidth=1.15, label="Same slot", zorder=3)
    ax.plot(xs, [r["cross"] for r in rows], color=DRAW_ORANGE, linestyle="--", marker="s",
            markersize=4.0, mec="white", mew=0.40, linewidth=1.15, label="Cross slot", zorder=3)
    ax.plot(xs, [r["evasive"] for r in rows], color=DRAW_TEAL, linestyle="-.", marker="^",
            markersize=4.6, mec="white", mew=0.40, linewidth=1.15, label="Evasive", zorder=3)

    ax.set_xlim(415, 185)  # reversed x-axis matching fig3_dose.tex (400 -> 200 ms)
    ax.set_xticks(ms_list)
    ax.set_ylim(0, 62)
    ax.set_yticks([0, 10, 20, 30, 40, 50, 60])
    ax.set_xlabel("Slot time (ms)")
    ax.set_ylabel(r"Sandwiches per $10^4$ swaps")
    ax.legend(
        loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=3,
        handlelength=2.1, columnspacing=1.1, handletextpad=0.45,
    )

    fig.tight_layout(pad=0.35)
    fig.savefig(out_dir / "fig3_dose.pdf")
    fig.savefig(out_dir / "fig3_dose.png", dpi=600)
    plt.close(fig)


def plot_fig4_replay(s5: dict[str, str], out_dir: Path) -> None:
    specs = [
        (1, "R1 random order", "e3_rand"),
        (2, "R3 leader reputation", "e3_rep"),
        (3, r"R4 MCP, $k=2$", "e3_mcp2"),
        (4, r"R4 MCP, $k=4$", "e3_mcp4"),
        (5, r"R4 MCP, $k=8$", "e3_mcp8"),
        (6, "R2 batch, 50 ms", "e3_fba50"),
        (7, "R2 batch, 100 ms", "e3_fba100"),
        (8, "R2 batch, 200 ms", "e3_fba200"),
        (9, "R2 batch, 400 ms", "e3_fba400"),
    ]
    rows = []
    for row_idx, label, key in specs:
        rows.append({
            "row": row_idx,
            "label": label,
            "static": float(s5[f"{key}_static"]),
            "adapt": float(s5[f"{key}_adapt"]),
            "lat": (float(s5[f"{key}_lat"]) if s5[f"{key}_lat"] not in ("", "--", "None") else None),
        })

    with (out_dir / "fig4_rules_real.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["row", "label", "static", "adapt", "lat"])
        w.writeheader()
        w.writerows(rows)

    fig, ax = plt.subplots(figsize=(90 * MM_TO_IN, 68 * MM_TO_IN), dpi=600)
    style_axes(ax, grid_axis="x")

    # Family shading bands covering full x-range [-4, 102]
    ax.add_patch(Rectangle((-4, 2.5), 106, 3.0, facecolor=DRAW_ORANGE, alpha=0.06, edgecolor="none", zorder=0))
    ax.add_patch(Rectangle((-4, 5.5), 106, 4.05, facecolor=DRAW_BLUE, alpha=0.06, edgecolor="none", zorder=0))

    # Subtle baseline at x = 0 so R3 = 0% is clearly anchored and unclipped
    ax.axvline(0.0, color=DRAW_GRID, linewidth=0.60, zorder=1)

    for r in rows:
        y = r["row"]
        lo = min(r["adapt"], r["static"])
        hi = max(r["adapt"], r["static"])
        if hi > lo:
            ax.plot([lo, hi], [y, y], color=DRAW_INK, alpha=0.32, linewidth=2.4, solid_capstyle="round", zorder=2)

    ys = [r["row"] for r in rows]
    adapts = [r["adapt"] for r in rows]
    statics = [r["static"] for r in rows]

    # Plot static as hollow orange ring, adaptive as filled blue dot
    ax.scatter(
        statics, ys, s=28, facecolors="white", edgecolors=DRAW_ORANGE,
        linewidths=1.10, zorder=3, clip_on=False, label="Static attacker",
    )
    ax.scatter(
        adapts, ys, s=13, facecolors=DRAW_BLUE, edgecolors=DRAW_BLUE,
        linewidths=0.50, zorder=4, clip_on=False, label="Adaptive attacker",
    )

    ax.text(
        98.5, 9.15, "Static = Adaptive", color=DRAW_SLATE,
        fontsize=5.8, style="italic", ha="right", va="center", zorder=5,
    )

    ax.set_xlim(-4, 102)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_ylim(9.55, 0.45)  # reversed y-axis matching fig4_replay.tex
    ax.set_yticks(ys)
    ax.set_yticklabels([r["label"] for r in rows])
    ax.set_xlabel("Victim-loss reduction relative to R0 (%)")

    # Thin vertical divider + right column: added latency (ms)
    ax.plot([104, 104], [0.45, 9.55], color=DRAW_GRID, linewidth=0.55, clip_on=False)
    ax.text(113, 0.20, "ms", color=DRAW_INK, fontsize=6.6, fontweight="bold", ha="center", va="bottom", clip_on=False)
    for r in rows:
        ax.text(113, r["row"], (f"{r['lat']:.0f}" if r['lat'] is not None else "\u2013"), color=DRAW_INK, fontsize=6.6, ha="center", va="center", clip_on=False)

    # Legend ordered Adaptive first, Static second matching fig4_replay.tex
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(
        [handles[1], handles[0]], [labels[1], labels[0]],
        loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=2,
        handletextpad=0.35, columnspacing=1.2,
    )

    fig.subplots_adjust(left=0.31, right=0.86, top=0.88, bottom=0.14)
    fig.savefig(out_dir / "fig4_replay.pdf")
    fig.savefig(out_dir / "fig4_replay.png", dpi=600)
    plt.close(fig)


def main() -> int:
    setup_rcparams()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    s4 = load_jsonl(RESULTS_DIR / "step4_causal_real.jsonl")
    s5 = load_jsonl(RESULTS_DIR / "step5_replay_real.jsonl")
    plot_fig2_event(s4, OUT_DIR)
    plot_fig3_dose(s4, OUT_DIR)
    plot_fig4_replay(s5, OUT_DIR)
    print(f"Generated polished Fig 2, Fig 3, Fig 4 PDFs + 600-DPI PNGs + CSVs in: {OUT_DIR.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
