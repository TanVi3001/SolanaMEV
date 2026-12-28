#!/usr/bin/env python3
"""Render all four publication-grade IEEE TDSC vector charts:
  - Crisp sans-serif typography (Arial / Helvetica) in pure black (#000000) for sharp legibility at 1-column print width
  - Colorblind-safe Okabe-Ito palette (#0072B2 solid blue vs. #FDE3CE pastel orange + #D55E00 '///' hatch)
  - Full zero-anchored x/y axes with explicit units and clear 95% CIs
"""
import argparse
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
OUT_PAPER_FIGS = REPO / "paper" / "figures"
OUT_FIGS = OUT_PAPER_FIGS
OUT_PREVIEW = None

# Okabe-Ito colorblind-safe high-contrast palette (B&W safe via solid vs. pastel+hatch)
BLUE = "#0072B2"
VERM = "#D55E00"
VERM_FILL = "#FDE3CE"
LIGHT_BLUE = "#D6E8F5"
BLACK = "#000000"
GRID = "#DFDFDF"

def set_ieee_sans_style():
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 8.2,
        "axes.titlesize": 8.0,
        "axes.labelsize": 8.4,
        "axes.labelweight": "medium",
        "xtick.labelsize": 7.6,
        "ytick.labelsize": 7.8,
        "legend.fontsize": 7.5,
        "axes.edgecolor": BLACK,
        "axes.linewidth": 0.9,
        "axes.labelcolor": BLACK,
        "xtick.color": BLACK,
        "ytick.color": BLACK,
        "xtick.major.width": 0.85,
        "ytick.major.width": 0.85,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.unicode_minus": True,
        "mathtext.fontset": "dejavusans",
        "hatch.linewidth": 0.75,
    })

def render_fig3_bam():
    """Fig. 3: IEEE TDSC 1-column (3.5 in, 8 pt) full-horizon BAM cohort event study (-144 to +125 epochs):
      (a) Zoomed view [-4.0, +6.2] with clipped 95% CI and explicit truncation markers,
      (b) Companion full unclipped 95% CI [-22.0, +10.5] with uniform y-ticks (-20, -10, 0, 10),
      (c) Contributing cohort counts (n_cohorts) edge-aligned on [kb, kb+6) bins.
    """
    src_v3 = ROOT / "validation/evidence/v3-20261228/hpc_v3_rq2.json"
    v3 = json.loads(src_v3.read_text(encoding="utf-8"))

    bins = v3["t31_t32_rr_sa_fig3"]["fig3_full_unclipped_bins"]
    kb = np.array([b["kb"] for b in bins], dtype=float)
    x = kb + 3.0  # exact geometric center of each 6-epoch bin [kb, kb + 6)
    y_cs = np.array([b["cs_est"] for b in bins], dtype=float)
    lo_cs = np.array([b["cs_ci95"][0] for b in bins], dtype=float)
    hi_cs = np.array([b["cs_ci95"][1] for b in bins], dtype=float)
    y_sa = np.array([b["sa_est"] for b in bins], dtype=float)
    n_coh = np.array([b["n_cohorts"] for b in bins], dtype=int)

    # Strict IEEE Transactions 1-column typography: 3.5 in width, >= 8 pt labels/ticks, >= 0.5 pt strokes
    set_ieee_sans_style()
    plt.rcParams.update({
        "font.size": 8.0,
        "axes.labelsize": 8.0,
        "axes.titlesize": 8.0,
        "xtick.labelsize": 7.8,
        "ytick.labelsize": 7.8,
        "legend.fontsize": 7.4,
        "axes.linewidth": 0.70,
        "xtick.major.width": 0.65,
        "ytick.major.width": 0.65,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "xtick.direction": "in",
        "ytick.direction": "in",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.unicode_minus": True,
    })

    fig, (ax1, ax2, ax3) = plt.subplots(
        3, 1, figsize=(3.50, 4.45), sharex=True,
        gridspec_kw={"height_ratios": [2.25, 1.25, 0.95], "hspace": 0.36},
    )

    def style_ieee_panel(ax, title_str):
        ax.set_title(title_str, loc="left", pad=4.0, fontsize=8.0, fontweight="bold", color=BLACK)
        ax.yaxis.grid(True, color="#D8D8D8", lw=0.50, ls=":")
        ax.set_axisbelow(True)
        ax.spines["top"].set_color("#BDBDBD")
        ax.spines["right"].set_color("#BDBDBD")
        ax.spines["top"].set_linewidth(0.55)
        ax.spines["right"].set_linewidth(0.55)
        ax.spines["left"].set_color(BLACK)
        ax.spines["bottom"].set_color(BLACK)
        ax.tick_params(top=False, right=False, pad=3.0)

    # Panel (a): Zoomed main view with strict clip_on=True and clean visual hierarchy
    y_lo_z, y_hi_z = -4.0, 6.2
    h_ref = ax1.axvspan(-24, 0, color="#EDEDED", alpha=0.90, zorder=0, label=r"$[g-24,\,g-1]$ ref.")
    h_ci = ax1.fill_between(
        x, np.clip(lo_cs, y_lo_z, y_hi_z), np.clip(hi_cs, y_lo_z, y_hi_z),
        color=BLUE, alpha=0.20, lw=0, zorder=1, clip_on=True, label="95% boot CI",
    )
    ax1.axhline(0, color="#222222", lw=0.65, zorder=2)
    ax1.axvline(0, color=BLACK, lw=0.90, ls="--", zorder=2)
    (h_sa,) = ax1.plot(
        x, y_sa, color=VERM, lw=1.05, ls="--", dashes=(3.4, 1.8), marker="^", ms=2.8,
        markevery=2, mfc="white", mec=VERM, mew=0.75, alpha=0.95, zorder=3, label="Sun–Abraham IW",
    )
    (h_cs,) = ax1.plot(
        x, y_cs, color=BLUE, lw=1.35, ls="-", marker="o", ms=2.1, mfc=BLUE,
        mec="white", mew=0.35, zorder=4, label="CS-DiD",
    )

    trunc_lo = lo_cs < y_lo_z
    h_tr = None
    if np.any(trunc_lo):
        h_tr = ax1.scatter(
            x[trunc_lo], np.full(np.sum(trunc_lo), y_lo_z + 0.30),
            marker="v", s=12, color=BLUE, linewidths=0.2, zorder=5, label=r"CI $< -4$ (see b)",
        )

    style_ieee_panel(ax1, "(a) Zoomed view")
    ax1.text(4.0, 5.70, "BAM adoption", fontsize=7.5, color=BLACK, fontweight="bold", ha="left", va="top")
    ax1.set_ylim(y_lo_z, y_hi_z)
    ax1.set_yticks([-4, -2, 0, 2, 4, 6])

    # Panel (b): Companion full unclipped range with uniform ticks (-20, -10, 0, 10)
    ax2.axvspan(-24, 0, color="#EDEDED", alpha=0.90, zorder=0)
    ax2.fill_between(x, lo_cs, hi_cs, color=BLUE, alpha=0.23, lw=0, zorder=1, clip_on=True)
    ax2.axhline(0, color="#222222", lw=0.65, zorder=2)
    ax2.axvline(0, color=BLACK, lw=0.90, ls="--", zorder=2)
    ax2.plot(x, y_cs, color=BLUE, lw=1.10, zorder=3)
    style_ieee_panel(ax2, "(b) Full 95% CI range")
    y_min_full = min(-22.0, float(np.floor(lo_cs.min() - 1.5)))
    ax2.set_ylim(y_min_full, 10.8)
    ax2.set_yticks([-20, -10, 0, 10])

    # Panel (c): Number of contributing cohorts per [kb, kb+6) bin, edge-aligned
    ax3.axvspan(-24, 0, color="#EDEDED", alpha=0.90, zorder=0)
    ax3.axvline(0, color=BLACK, lw=0.90, ls="--", zorder=2)
    ax3.bar(kb + 0.35, n_coh, width=5.3, align="edge", color="#C9CFD5", edgecolor="#484E54", lw=0.50, zorder=3)
    style_ieee_panel(ax3, "(c) Contributing cohorts per bin")
    ax3.set_xlabel("Epochs relative to BAM adoption (6-epoch bins)", fontsize=8.0, labelpad=4)
    ax3.set_xlim(-148, 129)
    ax3.set_xticks([-144, -108, -72, -36, 0, 36, 72, 108])
    ax3.set_ylim(0, 56)
    ax3.set_yticks([0, 25, 50])

    # Exact canvas layout keeping final width at 3.50 in
    fig.subplots_adjust(left=0.175, right=0.985, top=0.855, bottom=0.105)

    # Mathematically identical x-coordinate for both Y-axis labels
    p1 = ax1.get_position()
    p2 = ax2.get_position()
    p3 = ax3.get_position()
    y_mid_ab = 0.5 * (p1.y1 + p2.y0)
    y_mid_c = 0.5 * (p3.y1 + p3.y0)
    fig.text(0.032, y_mid_ab, r"Case-rate gap (per $10^5$ swaps)",
             rotation="vertical", va="center", ha="center", fontsize=8.0, color=BLACK)
    fig.text(0.032, y_mid_c, "Cohorts",
             rotation="vertical", va="center", ha="center", fontsize=8.0, color=BLACK)

    # Single unified 2-row legend flush-left with panel (a) title, auto column widths (zero overlap)
    leg_handles = [h_cs, h_sa, h_ref, h_ci] + ([h_tr] if h_tr is not None else [])
    ax1.legend(
        handles=leg_handles,
        loc="lower left", bbox_to_anchor=(-0.01, 1.12), ncol=3,
        frameon=False, borderaxespad=0.0,
        fontsize=6.9, handlelength=1.35, columnspacing=0.90, labelspacing=0.40, handletextpad=0.32,
    )

    OUT_PAPER_FIGS.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PAPER_FIGS / "fig3_rq2_bam.pdf", bbox_inches="tight", pad_inches=0.05)
    if OUT_FIGS is not None and OUT_FIGS != OUT_PAPER_FIGS:
        OUT_FIGS.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_FIGS / "fig3_rq2_bam.pdf", bbox_inches="tight", pad_inches=0.05)
    if OUT_PREVIEW is not None:
        OUT_PREVIEW.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_PREVIEW / "fig3_rq2_bam.png", dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print(f"OK {OUT_PAPER_FIGS / 'fig3_rq2_bam.pdf'} (IEEE TDSC 3.5in 8pt 3-panel; {int(np.sum(trunc_lo))} clipped bins marked)")

def render_fig4_slot_time():
    """Fig. 4: Grouped vertical bar chart for SIMD-0525 50-ms steps vs. Alpenglow (pp, 95% CI)."""
    src_json = ROOT / "validation/evidence/rq2-prereg-20261213/slot_time_run_451469/rq2_slot_time_rq2c.json"
    eff = json.loads(src_json.read_text())["effects"]
    keys = ["priority_share", "failed_share", "launch_s0", "launch_1s"]
    labels = ["Priority-fee\nshare", "Failed-tx\nshare", "Launch-slot\nbuy", "Launch 1-s\nbuy"]

    s_est = [100 * eff[k]["step_50ms"]["estimate"] for k in keys]
    s_lo = [s_est[i] - 100 * eff[k]["step_50ms"]["ci95"][0] for i, k in enumerate(keys)]
    s_hi = [100 * eff[k]["step_50ms"]["ci95"][1] - s_est[i] for i, k in enumerate(keys)]
    s_sig = [(eff[k]["step_50ms"]["p_holm"] <= 0.05 and not eff[k]["step_50ms"]["placebo"]["inside"]) for k in keys]

    a_est = [100 * eff[k]["alpenglow"]["estimate"] for k in keys]
    a_lo = [a_est[i] - 100 * eff[k]["alpenglow"]["ci95"][0] for i, k in enumerate(keys)]
    a_hi = [100 * eff[k]["alpenglow"]["ci95"][1] - a_est[i] for i, k in enumerate(keys)]

    x = np.arange(len(keys))
    w = 0.35

    set_ieee_sans_style()
    fig, ax = plt.subplots(figsize=(3.5, 2.6))
    ax.axhline(0, color=BLACK, lw=0.9, zorder=2)

    ax.bar(x - w / 2, s_est, width=w, color=BLUE, edgecolor=BLACK, lw=0.7,
           yerr=[s_lo, s_hi], capsize=2.6, error_kw={"elinewidth": 1.0, "ecolor": BLACK},
           label="SIMD-0525 (per 50 ms)", zorder=3)
    ax.bar(x + w / 2, a_est, width=w, color=VERM_FILL, edgecolor=VERM, lw=0.95, hatch="///",
           yerr=[a_lo, a_hi], capsize=2.6, error_kw={"elinewidth": 1.0, "ecolor": VERM},
           label="Alpenglow (descriptive)", zorder=3)

    for i, sig in enumerate(s_sig):
        if sig:
            y_pos = s_est[i] - s_lo[i] - 0.55
            ax.text(x[i] - w / 2, y_pos, f"{s_est[i]:+.2f}*", ha="center", va="top",
                    fontsize=7.3, fontweight="bold", color=BLUE)

    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_xlabel("Protocol-upgrade outcome (8,000 clusters)")
    ax.set_ylabel("Outcome change (percentage points)")
    ax.set_ylim(-12.4, 11.4)
    ax.yaxis.grid(True, color=GRID, lw=0.65)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower center", frameon=False, ncol=2,
              bbox_to_anchor=(0.48, 1.02), handlelength=1.4, columnspacing=0.9)
    fig.tight_layout(pad=0.4)
    if OUT_FIGS is not None:
        OUT_FIGS.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_FIGS / "fig4_slot_time.pdf")
    if OUT_PREVIEW is not None:
        OUT_PREVIEW.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_PREVIEW / "fig4_slot_time.png", dpi=300)
    plt.close(fig)
    print("OK fig4_slot_time.pdf")

def render_fig5_replay():
    """Fig. 5: Grouped vertical bar chart (RQ3 replay: real slippage vs. multi-copy spam, y from 0 to 105%)."""
    ev = ROOT / "validation/evidence/early-sample-20261215/analysis_469857"
    rl = json.loads((ev / "real_limits.json").read_text())["B"]
    sp = json.loads((ev / "spam_attacker.json").read_text())
    sp_keys = list(sp.keys())

    def find_sp(target, prefix):
        if target in sp:
            return sp[target]
        for k in sp_keys:
            if k.startswith(prefix) and ("cop" in k or "all" in k or "split" in k):
                return sp[k]
        raise KeyError(target)

    items = [
        ("R1\nRand.",  "R1",      "R1 copies"),
        ("R2\n50 ms",  "R2_w50",  "R2_w50 split"),
        ("R2\n100 ms", "R2_w100", "R2_w100 split"),
        ("R2\n400 ms", "R2_w400", "R2_w400 split"),
        ("MCP\nk=2",   "R4_k2",   "R4_k2 all"),
        ("MCP\nk=4",   "R4_k4",   "R4_k4 all"),
        ("MCP\nk=8",   "R4_k8",   "R4_k8 all"),
    ]
    labels = [it[0] for it in items]
    rl_v = [100 * rl[rk]["reduction_adaptive"][0] for _, rk, _ in items]
    sp_v = [max(0.0, 100 * find_sp(sk, rk)["reduction"][0]) for _, rk, sk in items]

    x = np.arange(len(items))
    w = 0.37

    set_ieee_sans_style()
    fig, ax = plt.subplots(figsize=(3.5, 2.65))
    ax.bar(x - w / 2, rl_v, width=w, color=BLUE, edgecolor=BLACK, lw=0.7,
           label="Real slippage limits", zorder=3)
    ax.bar(x + w / 2, sp_v, width=w, color=VERM_FILL, edgecolor=VERM, lw=0.95, hatch="///",
           label="Multi-copy spam", zorder=3)

    for i in range(len(items)):
        ax.text(x[i] - w / 2, rl_v[i] + 1.8, f"{rl_v[i]:.1f}", ha="center", va="bottom",
                fontsize=5.8, color=BLUE, fontweight="bold")
        ax.text(x[i] + w / 2, sp_v[i] + 1.8, f"{sp_v[i]:.1f}", ha="center", va="bottom",
                fontsize=5.8, color=VERM, fontweight="bold")

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7.2)
    ax.set_xlabel("Ordering mitigation rule (1,265 rebuilt SOL cases)")
    ax.set_ylabel("Adaptive loss reduction vs. R0 (%)")
    ax.set_ylim(0, 108)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.yaxis.grid(True, color=GRID, lw=0.65)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower center", bbox_to_anchor=(0.48, 1.02), ncol=2, frameon=False,
              handlelength=1.4, columnspacing=0.9)
    fig.tight_layout(pad=0.4)
    if OUT_FIGS is not None:
        OUT_FIGS.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_FIGS / "fig5_replay.pdf")
    if OUT_PREVIEW is not None:
        OUT_PREVIEW.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_PREVIEW / "fig5_replay.png", dpi=300)
    plt.close(fig)
    print("OK fig5_replay.pdf")

def render_fig6_fingerprint():
    """Fig. 6: Grouped vertical bar chart (RQ4 wallet recognition, crisp Arial, 2x2 external legend)."""
    ev = ROOT / "validation/evidence/early-sample-20261215/m5_pooled_469189/out"
    S = json.loads((ev / "dualB_std.json").read_text())["protocol_B"]
    Hd = json.loads((ev / "dualB_hard.json").read_text())["protocol_B"]

    items = [
        ("Pool",       "pool"),
        ("Seq.",       "seq"),
        ("Dual",       "dual"),
        ("MLP",        "static_mlp"),
        ("GBDT",       "gbdt"),
        ("GBDT\n+ctx", "gbdt_ctx"),
        ("Hybrid\n(ours)", "hybrid"),
    ]
    labels = [it[0] for it in items]
    s_v = [100 * S[k]["wallet_macro_hit1"] for _, k in items]
    s_lo = [s_v[i] - 100 * S[k]["ci_wallet_macro_hit1"][0] for i, (_, k) in enumerate(items)]
    s_hi = [100 * S[k]["ci_wallet_macro_hit1"][1] - s_v[i] for i, (_, k) in enumerate(items)]

    h_v = [100 * Hd[k]["wallet_macro_hit1"] for _, k in items]
    h_lo = [h_v[i] - 100 * Hd[k]["ci_wallet_macro_hit1"][0] for i, (_, k) in enumerate(items)]
    h_hi = [100 * Hd[k]["ci_wallet_macro_hit1"][1] - h_v[i] for i, (_, k) in enumerate(items)]

    x = np.arange(len(items))
    w = 0.37

    set_ieee_sans_style()
    fig, ax = plt.subplots(figsize=(3.5, 2.75))
    ax.axvspan(len(items) - 1.48, len(items) - 0.52, ymin=0.0, ymax=1.0, color="#ECF3FA", zorder=0)

    b1 = ax.bar(x - w / 2, s_v, width=w, color=BLUE, edgecolor=BLACK, lw=0.7,
                yerr=[s_lo, s_hi], capsize=2.1, error_kw={"elinewidth": 0.95, "ecolor": BLACK},
                label="Activity-matched (std)", zorder=3)
    b2 = ax.bar(x + w / 2, h_v, width=w, color=VERM_FILL, edgecolor=VERM, lw=0.95, hatch="///",
                yerr=[h_lo, h_hi], capsize=2.1, error_kw={"elinewidth": 0.95, "ecolor": VERM},
                label="Fee-matched (hard)", zorder=3)

    l1 = ax.axhline(4.8, color=BLUE, lw=1.1, ls=":", zorder=4, label="Chance std (4.8%)")
    l2 = ax.axhline(7.5, color=VERM, lw=1.1, ls="-.", zorder=4, label="Chance hard (7.5%)")

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7.2)
    ax.get_xticklabels()[-1].set_fontweight("bold")
    ax.set_xlabel("Recognition model (330 unseen attacker wallets)")
    ax.set_ylabel("Wallet-macro hit@1 (%)")
    ax.set_ylim(0, 100)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.yaxis.grid(True, color=GRID, lw=0.65)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(handles=[b1, b2, l1, l2], loc="lower center", bbox_to_anchor=(0.48, 1.02),
              ncol=2, frameon=False, fontsize=7.1, handlelength=1.5, columnspacing=0.85, labelspacing=0.35)
    fig.tight_layout(pad=0.4)
    if OUT_FIGS is not None:
        OUT_FIGS.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_FIGS / "fig6_fingerprint.pdf")
    if OUT_PREVIEW is not None:
        OUT_PREVIEW.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_PREVIEW / "fig6_fingerprint.png", dpi=300)
    plt.close(fig)
    print("OK fig6_fingerprint.pdf")


def main() -> int:
    global OUT_PAPER_FIGS, OUT_FIGS, OUT_PREVIEW
    ap = argparse.ArgumentParser(description="Regenerate Figure 3 (and optional auxiliary charts) from locked JSON evidence.")
    ap.add_argument("--out-dir", type=Path, default=REPO / "paper" / "figures", help="Output directory for fig3_rq2_bam.pdf (default: paper/figures)")
    ap.add_argument("--all-charts", action="store_true", help="Also render optional auxiliary charts (fig4..fig6)")
    ap.add_argument("--preview-dir", type=Path, default=None, help="Optional directory to also export 300-DPI PNG previews")
    args = ap.parse_args()
    OUT_PAPER_FIGS = args.out_dir
    OUT_FIGS = args.out_dir
    OUT_PREVIEW = args.preview_dir
    render_fig3_bam()
    if args.all_charts:
        render_fig4_slot_time()
        render_fig5_replay()
        render_fig6_fingerprint()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
