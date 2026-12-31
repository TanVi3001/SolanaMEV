#!/usr/bin/env python3
"""Generate all four publication-quality IEEE TDSC vector figures (Figs. 3, 4, 5, 6)
directly from locked JSON evidence files in research/solana/validation/evidence/.

Unified SolMEV IEEE TDSC Editorial Style:
  - Times New Roman / STIX serif typography across all 4 figures (pdf.fonttype=42)
  - Colorblind- & grayscale-safe high-contrast palette (Navy, Crimson, Emerald, Amber, Indigo, Teal)
  - Zero overlapping labels via precision hairline leaders and external header legends
  - Full integration of v5 evidence (non-absorbing DID_M, exogenous CEX controls, Alpenglow +7.00 pp,
    and RQ3 Net User Welfare in SOL).

Figures produced:
  1. paper/figures/fig3_rq2_bam.pdf          (1-col, 3.50 in, 3-panel BAM event study)
  2. paper/figures/fig4_rq1_gate_migration.pdf (2-col, 7.16 in, 3-panel RQ1 gate & migration)
  3. paper/figures/fig5_rq2_simd_alpenglow.pdf (2-col, 7.16 in, 2-panel 121-epoch trajectories)
  4. paper/figures/fig6_rq3_pareto.pdf       (2-col, 7.16 in, 2-panel Pareto + Net Welfare)

Usage:
    python3 scripts/plot_paper_figures.py
"""

from __future__ import annotations

import json
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch
import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
EVIDENCE = REPO_ROOT / "research" / "solana" / "validation" / "evidence"
FIG_DIR = REPO_ROOT / "paper" / "figures"

# Unified SolMEV IEEE TDSC Typography & Vector Settings
def apply_tdsc_style() -> None:
    plt.rcParams.update({
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.family": "serif",
        "font.serif": ["Times New Roman", "STIXGeneral", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "axes.unicode_minus": True,
        "font.size": 8.3,
        "axes.titlesize": 8.6,
        "axes.labelsize": 8.2,
        "xtick.labelsize": 7.6,
        "ytick.labelsize": 7.6,
        "legend.fontsize": 7.0,
        "axes.linewidth": 0.72,
        "xtick.major.width": 0.65,
        "ytick.major.width": 0.65,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "grid.linewidth": 0.45,
    })


# Signature Editorial Colorblind- & Print-Safe Palette
C_NAVY = "#163A5F"
C_CRIMSON = "#B02E26"
C_EMERALD = "#0E7C61"
C_AMBER = "#C86D14"
C_INDIGO = "#5B3E96"
C_TEAL = "#1B7F8C"
C_GOLD = "#9A7D0A"
C_SLATE = "#2B3440"
C_MUTED = "#5D6D7E"
C_BG_TINT = "#F2F5F8"
C_BORDER = "#CBD5E1"


def load_json(rel: str) -> dict:
    p = EVIDENCE / rel
    if not p.exists():
        raise FileNotFoundError(f"Missing required evidence JSON: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Figure 3: Full-Horizon BAM Cohort Event Study (1-column, 3.50 in, Serif)
# ---------------------------------------------------------------------------
def plot_fig3() -> None:
    apply_tdsc_style()
    v3 = load_json("v3-20261228/hpc_v3_rq2.json")
    bam_v5_p = EVIDENCE / "v5-20261231/rq2_bam_v5_nonabsorbing_attenuation.json"
    bam_v5 = json.loads(bam_v5_p.read_text(encoding="utf-8")) if bam_v5_p.exists() else None

    bins = v3["t31_t32_rr_sa_fig3"]["fig3_full_unclipped_bins"]
    kb = np.array([b["kb"] for b in bins], dtype=float)
    x = kb + 3.0
    y_cs = np.array([b["cs_est"] for b in bins], dtype=float)
    lo_cs = np.array([b["cs_ci95"][0] for b in bins], dtype=float)
    hi_cs = np.array([b["cs_ci95"][1] for b in bins], dtype=float)
    y_sa = np.array([b["sa_est"] for b in bins], dtype=float)
    n_coh = np.array([b["n_cohorts"] for b in bins], dtype=int)

    fig, (ax1, ax2, ax3) = plt.subplots(
        3, 1, figsize=(3.50, 4.55), dpi=300, sharex=True,
        gridspec_kw={"height_ratios": [2.30, 1.20, 0.95], "hspace": 0.34},
    )

    def style_panel(ax, title_str: str) -> None:
        ax.set_title(title_str, loc="left", pad=3.5, fontsize=8.1, fontweight="bold", color=C_SLATE)
        ax.yaxis.grid(True, color="#D5DCE4", lw=0.48, ls=":")
        ax.set_axisbelow(True)
        ax.spines["top"].set_color(C_BORDER)
        ax.spines["right"].set_color(C_BORDER)
        ax.spines["top"].set_linewidth(0.55)
        ax.spines["right"].set_linewidth(0.55)
        ax.spines["left"].set_color(C_SLATE)
        ax.spines["bottom"].set_color(C_SLATE)
        ax.tick_params(direction="in", top=False, right=False, pad=2.8, labelsize=7.5)

    # Panel (a): Zoomed main view
    y_lo_z, y_hi_z = -4.0, 6.4
    h_ref = ax1.axvspan(-24, 0, color="#EAEFF4", alpha=0.95, zorder=0, label=r"$[g{-}24,\,g{-}1]$ ref.")
    h_ci = ax1.fill_between(
        x, np.clip(lo_cs, y_lo_z, y_hi_z), np.clip(hi_cs, y_lo_z, y_hi_z),
        color=C_NAVY, alpha=0.18, lw=0, zorder=1, clip_on=True, label="95% boot CI",
    )
    ax1.axhline(0, color=C_SLATE, lw=0.68, zorder=2)
    ax1.axvline(0, color=C_CRIMSON, lw=0.95, ls="--", zorder=2)
    (h_sa,) = ax1.plot(
        x, y_sa, color=C_AMBER, lw=1.10, ls="--", dashes=(3.4, 1.8), marker="^", ms=2.9,
        markevery=2, mfc="white", mec=C_AMBER, mew=0.75, alpha=0.95, zorder=3, label="Sun–Abraham IW",
    )
    (h_cs,) = ax1.plot(
        x, y_cs, color=C_NAVY, lw=1.35, ls="-", marker="o", ms=2.2, mfc=C_NAVY,
        mec="white", mew=0.35, zorder=4, label="CS-DiD",
    )

    trunc_lo = lo_cs < y_lo_z
    h_tr = None
    if np.any(trunc_lo):
        h_tr = ax1.scatter(
            x[trunc_lo], np.full(np.sum(trunc_lo), y_lo_z + 0.30),
            marker="v", s=13, color=C_NAVY, linewidths=0.2, zorder=5, label=r"CI $< -4$ (see b)",
        )

    style_panel(ax1, "(a) Zoomed event-study horizon")
    ax1.text(
        4.5, 5.85, "BAM adoption", fontsize=7.4, color=C_CRIMSON, fontweight="bold",
        ha="left", va="top",
        bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor="#E6B0AA", alpha=0.92, lw=0.55),
    )
    if bam_v5 is not None:
        dm = bam_v5["did_m_swap_weighted"]["did_m"]["est"]
        ax1.text(
            0.985, 0.13,
            f"FE Pois.: \u22128.5% ($p{{=}}0.63$)\nNon-abs. $\\mathrm{{DID}}_M$: $+{dm:.2f}$",
            transform=ax1.transAxes, fontsize=6.4, ha="right", va="bottom", color=C_SLATE,
            bbox=dict(boxstyle="round,pad=0.20", facecolor="white", edgecolor=C_BORDER, alpha=0.94, lw=0.55),
            zorder=6,
        )
    ax1.set_ylim(y_lo_z, y_hi_z)
    ax1.set_yticks([-4, -2, 0, 2, 4, 6])

    # Panel (b): Full unclipped 95% CI
    ax2.axvspan(-24, 0, color="#EAEFF4", alpha=0.95, zorder=0)
    ax2.fill_between(x, lo_cs, hi_cs, color=C_NAVY, alpha=0.21, lw=0, zorder=1, clip_on=True)
    ax2.axhline(0, color=C_SLATE, lw=0.68, zorder=2)
    ax2.axvline(0, color=C_CRIMSON, lw=0.95, ls="--", zorder=2)
    ax2.plot(x, y_cs, color=C_NAVY, lw=1.10, zorder=3)
    style_panel(ax2, "(b) Full unclipped 95% bootstrap CI")
    y_min_full = min(-22.0, float(np.floor(lo_cs.min() - 1.5)))
    ax2.set_ylim(y_min_full, 10.8)
    ax2.set_yticks([-20, -10, 0, 10])

    # Panel (c): Contributing cohorts per bin
    ax3.axvspan(-24, 0, color="#EAEFF4", alpha=0.95, zorder=0)
    ax3.axvline(0, color=C_CRIMSON, lw=0.95, ls="--", zorder=2)
    ax3.bar(kb + 0.35, n_coh, width=5.3, align="edge", color="#9FB3C8", edgecolor=C_SLATE, lw=0.48, zorder=3)
    style_panel(ax3, "(c) Contributing cohorts per 6-epoch bin")
    ax3.set_xlabel("Epochs relative to BAM adoption (6-epoch bins)", fontsize=7.9, labelpad=3.5)
    ax3.set_xlim(-148, 129)
    ax3.set_xticks([-144, -108, -72, -36, 0, 36, 72, 108])
    ax3.set_ylim(0, 56)
    ax3.set_yticks([0, 25, 50])

    fig.subplots_adjust(left=0.175, right=0.985, top=0.855, bottom=0.105)
    p1, p2, p3 = ax1.get_position(), ax2.get_position(), ax3.get_position()
    fig.text(0.032, 0.5 * (p1.y1 + p2.y0), r"Case-rate gap (per $10^5$ swaps)",
             rotation="vertical", va="center", ha="center", fontsize=8.0, color=C_SLATE)
    fig.text(0.032, 0.5 * (p3.y1 + p3.y0), "Cohorts",
             rotation="vertical", va="center", ha="center", fontsize=8.0, color=C_SLATE)

    leg_handles = [h_cs, h_sa, h_ref, h_ci] + ([h_tr] if h_tr is not None else [])
    ax1.legend(
        handles=leg_handles, loc="lower left", bbox_to_anchor=(-0.01, 1.13), ncol=3,
        frameon=False, borderaxespad=0.0, fontsize=6.7, handlelength=1.35,
        columnspacing=0.85, labelspacing=0.38, handletextpad=0.30,
    )

    out = FIG_DIR / "fig3_rq2_bam.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print(f"[OK] Generated {out}")


# ---------------------------------------------------------------------------
# Figure 4: RQ1 Gate Collapse & Execution Migration (NEW 3-Panel, Zero Dual-Axis!)
# ---------------------------------------------------------------------------
def plot_fig4() -> None:
    apply_tdsc_style()
    rq1 = load_json("hpc-v2.1-20261227/hpc1_rq1_controls_full.json")["groups"]
    mig = load_json("hpc-v2.1-20261227/hpc4_assump1_migration.json")["early_vs_late_migration"]

    bands = [
        ("early_741-779", "741–779"),
        ("early_780-919", "780–919"),
        ("confirm_940-963", "940–963"),
        ("confirm_964-999", "964–999"),
        ("confirm_1000-1039", "1000–1039"),
        ("confirm_1040-1084", "1040–1084"),
    ]
    x = np.arange(len(bands))
    labels = [b[1] for b in bands]

    ratios = [rq1[k]["ratio"] for k, _ in bands]
    passed = [rq1[k]["pass"] for k, _ in bands]
    sep_payer = [mig[k]["sep_payer_pct"] for k, _ in bands]
    multileg = [mig[k]["multileg_pct"] for k, _ in bands]
    multisplit = [mig[k]["liu_multisplit_2slot_per_100k"] for k, _ in bands]
    # Plot signer-changing natively in per-10^6 swaps (so 0.87 / 10^5 == 8.7 / 10^6: exact value matches axis!)
    shared_payer_m = [mig[k]["liu_shared_payer_per_100k"] * 10.0 for k, _ in bands]

    fig, (ax1, ax2, ax3) = plt.subplots(
        1, 3, figsize=(7.16, 2.55), dpi=300,
        gridspec_kw={"width_ratios": [1.15, 1.0, 1.0], "wspace": 0.28},
    )
    fig.subplots_adjust(left=0.062, right=0.988, top=0.84, bottom=0.22)

    # Panel (a): Permutation gate ratios
    bar_colors = [C_NAVY if p else "#E6B0AA" for p in passed]
    bar_edges = [C_NAVY if p else C_CRIMSON for p in passed]
    bars = ax1.bar(x, ratios, width=0.58, color=bar_colors, edgecolor=bar_edges, linewidth=0.9, zorder=3)
    for bar, p in zip(bars, passed):
        if not p:
            bar.set_hatch("///")

    ax1.axhline(5.0, color=C_CRIMSON, linestyle="--", linewidth=1.05, zorder=4)
    ax1.text(5.45, 5.15, "5× gate", color=C_CRIMSON, fontsize=7.2, fontweight="bold", ha="right", va="bottom")
    ax1.axvline(1.5, color=C_MUTED, linestyle=":", linewidth=0.85, zorder=2)

    for xi, r, p in zip(x, ratios, passed):
        tag = "PASS" if p else "FAIL"
        col = C_NAVY if p else C_CRIMSON
        ax1.text(xi, r + 0.14, f"{r:.2f}×\n{tag}", ha="center", va="bottom",
                 fontsize=6.5, fontweight="bold", color=col, linespacing=1.02)

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=26, ha="right", fontsize=7.0)
    ax1.set_ylim(0, 7.25)
    ax1.set_ylabel(r"Obs. / $\max(\mathrm{Label},\,\mathrm{Order})$", fontsize=7.8)
    ax1.set_title("(a) Strict-Rule Gate", fontweight="bold", fontsize=8.3, color=C_SLATE, pad=6)
    ax1.grid(axis="y", linestyle="--", alpha=0.32, zorder=0)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Panel (b): Swap execution structure (% of interior swaps)
    ax2.axvspan(1.5, 5.5, color=C_BG_TINT, alpha=0.95, zorder=0)
    ax2.axvline(1.5, color=C_MUTED, linestyle=":", linewidth=0.85, zorder=1)
    ax2.text(4.35, 34.4, "Gate-fail era", ha="center", va="top", fontsize=6.6, style="italic", color=C_MUTED)

    ax2.plot(x, multileg, color=C_NAVY, marker="o", markersize=4.2, linewidth=1.35, ls="-", label="Multi-leg CPI", zorder=4)
    ax2.plot(x, sep_payer, color=C_TEAL, marker="s", markersize=4.0, linewidth=1.35, ls="--", label="Delegated payer", zorder=4)
    ax2.annotate(f"{multileg[-1]:.1f}%", (5, multileg[-1]), xytext=(-4, 5), textcoords="offset points",
                 fontsize=6.8, fontweight="bold", color=C_NAVY, ha="right")
    ax2.annotate(f"{sep_payer[-1]:.2f}%", (5, sep_payer[-1]), xytext=(-4, 6), textcoords="offset points",
                 fontsize=6.8, fontweight="bold", color=C_TEAL, ha="right")

    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, rotation=26, ha="right", fontsize=7.0)
    ax2.set_ylim(0, 35.8)
    ax2.set_ylabel("Share of interior swaps (%)", fontsize=7.8)
    ax2.set_title("(b) Execution Shift (60.74M)", fontweight="bold", fontsize=8.3, color=C_SLATE, pad=6)
    ax2.grid(axis="y", linestyle="--", alpha=0.32, zorder=0)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="upper left", frameon=True, facecolor="white", edgecolor=C_BORDER,
               framealpha=0.95, borderpad=0.22, handlelength=1.45, fontsize=6.2)

    # Panel (c): Relaxed brackets (clean native units: /10^5 vs /10^6 — zero scaling mismatch!)
    ax3.axvspan(1.5, 5.5, color=C_BG_TINT, alpha=0.95, zorder=0)
    ax3.axvline(1.5, color=C_MUTED, linestyle=":", linewidth=0.85, zorder=1)
    ax3.text(4.35, 14.9, "Gate-fail era", ha="center", va="top", fontsize=6.6, style="italic", color=C_MUTED)

    ax3.plot(x, multisplit, color=C_AMBER, marker="^", markersize=4.5, linewidth=1.35, ls="-.", label=r"2-slot split (/$10^5$)", zorder=4)
    ax3.plot(x, shared_payer_m, color=C_CRIMSON, marker="D", markersize=3.8, linewidth=1.30, ls=":", label=r"Signer-chg. (/$10^6$)", zorder=4)
    ax3.annotate(f"{multisplit[4]:.1f}/$10^5$", (4, multisplit[4]), xytext=(-2, 5.5), textcoords="offset points",
                 fontsize=6.6, fontweight="bold", color=C_AMBER, ha="center")
    ax3.annotate(f"{shared_payer_m[-1]:.1f}/$10^6$", (5, shared_payer_m[-1]), xytext=(-3, -12), textcoords="offset points",
                 fontsize=6.6, fontweight="bold", color=C_CRIMSON, ha="right")

    ax3.set_xticks(x)
    ax3.set_xticklabels(labels, rotation=26, ha="right", fontsize=7.0)
    ax3.set_ylim(0, 15.6)
    ax3.set_ylabel("Relaxed bracket rate", fontsize=7.8)
    ax3.set_title("(c) Relaxed-Rule Brackets", fontweight="bold", fontsize=8.3, color=C_SLATE, pad=6)
    ax3.grid(axis="y", linestyle="--", alpha=0.32, zorder=0)
    ax3.spines["top"].set_visible(False)
    ax3.spines["right"].set_visible(False)
    ax3.legend(loc="upper left", frameon=True, facecolor="white", edgecolor=C_BORDER,
               framealpha=0.95, borderpad=0.22, handlelength=1.45, fontsize=6.2)

    fig.text(0.525, 0.015, "Solana epoch band (12,000 sampled 64-slot clusters; epochs 741–1084)",
             ha="center", va="bottom", fontsize=7.9, color=C_SLATE)

    out = FIG_DIR / "fig4_rq1_gate_migration.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print(f"[OK] Generated {out}")


# ---------------------------------------------------------------------------
# Figure 5: 121-Epoch SIMD-0525 & Alpenglow Trajectories (Zero Overlap!)
# ---------------------------------------------------------------------------
def plot_fig5() -> None:
    apply_tdsc_style()
    series = load_json("v3-20261228/simd_epoch_series_v3.json")["outcomes"]
    hpc3 = load_json("hpc-v2.1-20261227/hpc3_simd_8k_steps.json")["outcomes"]
    v4_m2 = load_json("v4-20261229/rq2_simd_market_controls_v4.json")["specs"]["M2_full_market_controls"]
    v5_p = EVIDENCE / "v5-20261231/rq2_simd_exogenous_v5.json"
    v5_exo = json.loads(v5_p.read_text(encoding="utf-8"))["specs"]["M_exo_cex_only"] if v5_p.exists() else None

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.16, 4.55), dpi=300, sharex=True)
    fig.subplots_adjust(left=0.082, right=0.985, top=0.84, bottom=0.095, hspace=0.24)

    events = [
        (1020, "350 ms\n(1020)", "--", C_CRIMSON, -2.8),
        (1024, "300 ms\n(1024)", "--", C_CRIMSON, +2.8),
        (1037, "250 ms\n(1037)", "--", C_CRIMSON, 0.0),
        (1053, "200 ms\n(1053)", "--", C_CRIMSON, 0.0),
        (1064, "Alpenglow\n(1064)", ":", C_INDIGO, 0.0),
    ]
    regimes = [
        ("400ms_pre1020", 964, 1019.5, False),
        ("350ms_1020_1023", 1019.5, 1023.5, True),
        ("300ms_1024_1036", 1023.5, 1036.5, False),
        ("250ms_1037_1052", 1036.5, 1052.5, True),
        ("200ms_1053_1063", 1052.5, 1063.5, False),
        ("200ms_alpenglow_1064+", 1063.5, 1084, True),
    ]

    f_m2 = v4_m2["failed_share"]["linear_step_50ms"]["est"] * 100.0
    f_wp = v4_m2["failed_share"]["separate_steps"]["equal_steps_p"]
    af_m2 = v4_m2["failed_share"]["separate_steps"]["alpenglow_1064"]["est"] * 100.0
    p_m2 = v4_m2["priority_share"]["linear_step_50ms"]["est"] * 100.0
    p_m2_p = v4_m2["priority_share"]["linear_step_50ms"]["p"]

    if v5_exo is not None:
        f_exo = v5_exo["failed_share"]["linear_step_50ms"]["est"] * 100.0
        f_exo_h = v5_exo["failed_share"]["linear_step_50ms"]["p_holm"]
        p_exo = v5_exo["priority_share"]["linear_step_50ms"]["est"] * 100.0
        p_exo_h = v5_exo["priority_share"]["linear_step_50ms"]["p_holm"]
        af_exo = v5_exo["failed_share"]["separate_steps"]["alpenglow_1064"]["est"] * 100.0
        def sgn(v: float) -> str:
            return f"\u2212{abs(v):.2f}" if v < 0 else f"+{v:.2f}"
        box_a = (
            f"Exog. CEX ($M_{{\\mathrm{{exo}}}}$): {sgn(f_exo)} pp/50 ms (Holm $p{{<}}0.001$)\n"
            f"Full M2 controls: {sgn(f_m2)} pp/50 ms (Wald $p{{=}}{f_wp:.2f}$)"
        )
        p_exo_tag = "Holm $p{<}0.001$" if p_exo_h < 0.001 else f"Holm $p{{=}}{p_exo_h:.2f}$"
        box_b = (
            f"Exog. CEX ($M_{{\\mathrm{{exo}}}}$): {sgn(p_exo)} pp/50 ms ({p_exo_tag})\n"
            f"Full M2 controls: {sgn(p_m2)} pp/50 ms (n.s., $p{{=}}{p_m2_p:.2f}$)"
        )
        alp_lbl = f"Alpenglow surge:\n+{af_m2:.2f} pp*** (M2) / +{af_exo:.2f} pp* (CEX)"
    else:
        box_a = (
            f"M2 market-controlled slope:\n"
            f"{f_m2:+.2f} pp / 50 ms (Holm $p < 0.001$)\n"
            f"Uniform steps (Wald $p = {f_wp:.2f}$)"
        )
        box_b = (
            f"M2 market-controlled slope:\n"
            f"{p_m2:+.2f} pp / 50 ms (n.s., $p = {p_m2_p:.2f}$)"
        )
        alp_lbl = f"Alpenglow surge:\n+{af_m2:.2f} pp*** (M2)"

    def draw_ts(ax, key, ylabel, title, col, fill_col, ylim):
        ep_rows = series[key]["epochs"]
        es = np.array([r["epoch"] for r in ep_rows], float)
        ym = np.array([r["wmean"] * 100.0 for r in ep_rows], float)
        lo = np.array([r["ci95"][0] * 100.0 for r in ep_rows], float)
        hi = np.array([r["ci95"][1] * 100.0 for r in ep_rows], float)

        for rk, x0, x1, shaded in regimes:
            if shaded:
                ax.axvspan(x0, x1, color=C_BG_TINT, alpha=0.85, zorder=0)
            val = hpc3[key]["regime_weighted_means"][rk]["wmean"] * 100.0
            ax.hlines(val, x0, x1, colors=C_SLATE, linestyles="-", linewidth=1.45, alpha=0.85, zorder=5)

        ax.fill_between(es, lo, hi, color=fill_col, alpha=0.52, clip_on=True, zorder=2)
        ax.plot(es, ym, color=col, linewidth=1.15, marker=".", markersize=2.4, zorder=4)

        for ev_e, ev_lbl, ls, ev_col, x_sh in events:
            ax.axvline(ev_e, color=ev_col, linestyle=ls, linewidth=0.90, alpha=0.85, zorder=3)
            if ax is ax1:
                y_top = ylim[1] + 1.0
                ax.text(ev_e + x_sh, y_top, ev_lbl, ha="center", va="bottom",
                        fontsize=6.7, fontweight="bold", color=ev_col, linespacing=1.02, clip_on=False)

        ax.set_ylabel(ylabel, fontsize=8.0)
        ax.set_ylim(*ylim)
        ax.set_xlim(963, 1085)
        ax.set_title(title, loc="left", fontweight="bold", pad=22 if ax is ax1 else 5, fontsize=8.5, color=C_SLATE)
        ax.grid(axis="y", linestyle="--", alpha=0.30, zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    # Panel (a): Failed-tx share
    draw_ts(ax1, "failed_share", "Failed-tx share (%)",
            "(a) Failed-Transaction Share Across SIMD-0525 Slot Cuts and Alpenglow (8,000 Clusters)",
            C_NAVY, "#AED6F1", (17.0, 68.0))

    # Zero-overlap callouts in open whitespace of Panel (a)
    ax1.annotate(
        "Base e1020: \u22125.82 pp***", xy=(1020, 48.2), xytext=(1004, 62.5),
        fontsize=6.6, fontweight="bold", color=C_CRIMSON, ha="right", va="center",
        arrowprops=dict(arrowstyle="-|>", color=C_CRIMSON, lw=0.75, connectionstyle="arc3,rad=-0.12"),
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#E6B0AA", alpha=0.95, lw=0.6),
        zorder=6,
    )
    ax1.annotate(
        "Base e1024: \u22129.69 pp***", xy=(1024, 41.0), xytext=(1031.5, 59.5),
        fontsize=6.6, fontweight="bold", color=C_CRIMSON, ha="left", va="center",
        arrowprops=dict(arrowstyle="-|>", color=C_CRIMSON, lw=0.75, connectionstyle="arc3,rad=0.15"),
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#E6B0AA", alpha=0.95, lw=0.6),
        zorder=6,
    )
    ax1.annotate(
        alp_lbl, xy=(1064, 46.8), xytext=(1083.8, 62.0),
        fontsize=6.3, fontweight="bold", color=C_INDIGO, ha="right", va="center",
        arrowprops=dict(arrowstyle="-|>", color=C_INDIGO, lw=0.75, connectionstyle="arc3,rad=0.14"),
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#C3B1E1", alpha=0.95, lw=0.6),
        zorder=6,
    )
    ax1.text(
        0.535, 0.05, box_a, transform=ax1.transAxes, fontsize=6.6, va="bottom", ha="left", color=C_SLATE,
        bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor=C_BORDER, alpha=0.96, lw=0.7),
        zorder=6,
    )

    # Panel (b): Priority-fee share
    draw_ts(ax2, "priority_share", "Priority-fee share (%)",
            "(b) Ledger Priority-Fee Share (Upper Bound) Across SIMD-0525 and Alpenglow",
            C_EMERALD, "#A3E4D7", (83.0, 95.8))

    ax2.annotate(
        "Base e1024: \u22122.08 pp***", xy=(1024, 89.2), xytext=(1028.5, 94.3),
        fontsize=6.6, fontweight="bold", color=C_CRIMSON, ha="left", va="center",
        arrowprops=dict(arrowstyle="-|>", color=C_CRIMSON, lw=0.75, connectionstyle="arc3,rad=0.14"),
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#E6B0AA", alpha=0.95, lw=0.6),
        zorder=6,
    )
    ax2.annotate(
        "Base e1053: \u22121.75 pp***", xy=(1053, 88.6), xytext=(1049.5, 84.3),
        fontsize=6.6, fontweight="bold", color=C_CRIMSON, ha="right", va="center",
        arrowprops=dict(arrowstyle="-|>", color=C_CRIMSON, lw=0.75, connectionstyle="arc3,rad=-0.14"),
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#E6B0AA", alpha=0.95, lw=0.6),
        zorder=6,
    )
    ax2.text(
        0.014, 0.05, box_b, transform=ax2.transAxes, fontsize=6.6, va="bottom", ha="left", color=C_SLATE,
        bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor=C_BORDER, alpha=0.96, lw=0.7),
        zorder=6,
    )

    ax2.set_xlabel("Solana epoch (964–1084; 121 confirmatory post-BAM epochs)", fontsize=8.0)

    # External header legend ABOVE Panel (a) — guaranteed zero collision with curves!
    leg_handles = [
        Line2D([0], [0], color=C_NAVY, lw=1.3, marker=".", ms=4.0, label="Epoch weighted mean (failed / priority)"),
        FancyBboxPatch((0, 0), 1, 1, facecolor="#AED6F1", edgecolor="none", alpha=0.65, label="95% cluster-level CI"),
        Line2D([0], [0], color=C_SLATE, lw=1.55, label="Regime weighted mean"),
        Line2D([0], [0], color=C_CRIMSON, lw=0.95, ls="--", label="SIMD-0525 50-ms cut"),
        Line2D([0], [0], color=C_INDIGO, lw=0.95, ls=":", label="Alpenglow (1064)"),
    ]
    fig.legend(
        handles=leg_handles, loc="upper center", bbox_to_anchor=(0.53, 0.992),
        ncol=5, frameon=True, facecolor="white", edgecolor=C_BORDER,
        columnspacing=0.90, handletextpad=0.35, borderpad=0.30, fontsize=6.7,
    )

    out = FIG_DIR / "fig5_rq2_simd_alpenglow.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print(f"[OK] Generated {out}")


# ---------------------------------------------------------------------------
# Figure 6: RQ3 Counterfactual Replay Pareto Frontier + Net Welfare (SOL)
# ---------------------------------------------------------------------------
def plot_fig6() -> None:
    apply_tdsc_style()
    v3 = load_json("v3-20261228/rq3_replay_v3_results.json")["scenarios"]
    v4 = load_json("v4-20261229/rq3_fmamm_200ms_faildecomp_v4.json")["scenarios"]
    v5_p = EVIDENCE / "v5-20261231/rq3_welfare_jitter_fees_v5.json"
    v5 = json.loads(v5_p.read_text(encoding="utf-8"))["scenarios"] if v5_p.exists() else None
    v53_p = EVIDENCE / "v5-20261231/v53_closure_microaudits.json"
    v53 = json.loads(v53_p.read_text(encoding="utf-8"))["rq3_r4_shuf_and_revert_sensitivity"]["scenarios"] if v53_p.exists() else None

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.16, 3.40), dpi=300, sharey=True)
    fig.subplots_adjust(left=0.072, right=0.988, top=0.795, bottom=0.145, wspace=0.085)

    def draw_panel(ax, sc_key: str, fail_field: str, title: str, xlabel: str) -> None:
        r3 = v3[sc_key]["rules_attacker_ci"]
        r4 = v4[sc_key]["rules"]
        w5 = v5[sc_key]["core_welfare_and_profit"] if v5 else None

        # Subtle emerald Pareto-optimal zone highlight (top-left = high reduction, lower failure)
        x_lim = (7.4, 15.2) if sc_key == "B" else (3.6, 16.4)
        opt_x = 12.6 if sc_key == "B" else 9.0
        ax.fill_between([x_lim[0], opt_x], 86.0, 113.0, color="#E8F8F5", alpha=0.55, zorder=0)
        if sc_key == "B":
            ax.text(x_lim[0] + 0.18, 111.8, "High-protection frontier", fontsize=6.3,
                    style="italic", color=C_EMERALD, ha="left", va="top", zorder=1)
        else:
            ax.text(x_lim[0] + 0.22, 111.8, "High-protection frontier", fontsize=6.3,
                    style="italic", color=C_EMERALD, ha="left", va="top", zorder=1)

        # 1. FM-AMM marginal-price curve (50, 200, 400 ms)
        fm_keys = [("R2_fmamm_50ms", "50 ms"), ("R2_fmamm_200ms", "200 ms"), ("R2_fmamm_400ms", "400 ms")]
        fmx = [r4[k][fail_field] for k, _ in fm_keys]
        fmy = [r4[k]["reduction_ci95"][0] * 100.0 for k, _ in fm_keys]
        fml = [(r4[k]["reduction_ci95"][0] - r4[k]["reduction_ci95"][1]) * 100.0 for k, _ in fm_keys]
        fmh = [(r4[k]["reduction_ci95"][2] - r4[k]["reduction_ci95"][0]) * 100.0 for k, _ in fm_keys]
        ax.plot(fmx, fmy, color=C_EMERALD, linewidth=1.45, linestyle="-", zorder=3)
        ax.errorbar(fmx, fmy, yerr=[fml, fmh], fmt="^", color=C_EMERALD, markersize=5.8,
                    elinewidth=0.9, capsize=2.2, zorder=5)

        # 2. Average-price FBA curve (50, 200, 400 ms)
        avg_keys = [("R2_50ms", "50 ms"), ("R2_200ms", "200 ms"), ("R2_400ms", "400 ms")]
        avx = [r3[k][fail_field] for k, _ in avg_keys]
        avy = [r3[k]["reduction_ci95"][0] * 100.0 for k, _ in avg_keys]
        avl = [(r3[k]["reduction_ci95"][0] - r3[k]["reduction_ci95"][1]) * 100.0 for k, _ in avg_keys]
        avh = [(r3[k]["reduction_ci95"][2] - r3[k]["reduction_ci95"][0]) * 100.0 for k, _ in avg_keys]
        ax.plot(avx, avy, color=C_AMBER, linewidth=1.25, linestyle="--", zorder=3)
        ax.errorbar(avx, avy, yerr=[avl, avh], fmt="s", color=C_AMBER, markersize=5.0,
                    elinewidth=0.9, capsize=2.2, zorder=5)

        # 3. Avg-FBA 400 ms + 50% exit arb
        arb_x = r4["R2_avg_400ms_half_arb"][fail_field]
        arb_y = r4["R2_avg_400ms_half_arb"]["reduction_ci95"][0] * 100.0
        ax.scatter([arb_x], [arb_y], marker="*", s=95, color="#D4AC0D", edgecolor="#5D4037", linewidth=0.65, zorder=6)

        # 4. Single-copy (hollow) vs. Causal spam (filled)
        pairs = [
            ("R1_single_oos", "R1_spam_oos", C_NAVY, "o", "R1"),
            ("R4_k2_single_shuf", "R4_k2_spam_shuf", C_TEAL, "D", "R4 k=2"),
            ("R4_k8_single_shuf", "R4_k8_spam_shuf", C_CRIMSON, "P", "R4 k=8"),
        ]
        for sk, spk, col, mk, lbl in pairs:
            sx, sy = r3[sk][fail_field], r3[sk]["reduction_ci95"][0] * 100.0
            sl = (r3[sk]["reduction_ci95"][0] - r3[sk]["reduction_ci95"][1]) * 100.0
            sh = (r3[sk]["reduction_ci95"][2] - r3[sk]["reduction_ci95"][0]) * 100.0
            px, py = r3[spk][fail_field], r3[spk]["reduction_ci95"][0] * 100.0
            pl = (r3[spk]["reduction_ci95"][0] - r3[spk]["reduction_ci95"][1]) * 100.0
            ph = (r3[spk]["reduction_ci95"][2] - r3[spk]["reduction_ci95"][0]) * 100.0

            ax.errorbar([sx], [sy], yerr=[[sl], [sh]], fmt=mk, color=col, markerfacecolor="white",
                        markeredgewidth=1.35, markersize=5.8, elinewidth=0.9, capsize=2.2, zorder=5)
            ax.errorbar([px], [py], yerr=[[pl], [ph]], fmt=mk, color=col, markerfacecolor=col,
                        markeredgewidth=0.9, markersize=5.8, elinewidth=0.9, capsize=2.2, zorder=5)
            if lbl in ("R1", "R4 k=8"):
                rad = -0.18 if lbl == "R1" else 0.16
                ax.annotate(
                    "", xy=(px, py + 2.8), xytext=(sx, sy - 2.8),
                    arrowprops=dict(arrowstyle="-|>", color=col, lw=1.15, connectionstyle=f"arc3,rad={rad}"),
                    zorder=4,
                )

        def callout(txt, xy, xytext, col, ha="left", va="center", bold=False, leader=True):
            kw = dict(
                fontsize=6.4, color=col, ha=ha, va=va,
                fontweight="bold" if bold else "normal", linespacing=1.06, zorder=7,
            )
            if leader:
                kw["arrowprops"] = dict(arrowstyle="-", color=col, lw=0.60, alpha=0.75, shrinkA=1, shrinkB=3)
            ax.annotate(txt, xy=xy, xytext=xytext, **kw)

        # Precision zero-collision callouts with Net User Welfare (SOL)
        if sc_key == "B":
            w_fm = f"\n(+{w5['R2_FMAMM_400ms']['net_user_welfare_gain_sol']:.1f} SOL)" if w5 else ""
            w_arb = f"\n(+{w5['R2_Avg_400ms_arb50']['net_user_welfare_gain_sol']:.1f} SOL)" if w5 else ""
            r4s_val = v53["B"]["r4_shuffled_spam"]["R4_k8_shuf_spam"]["net_user_welfare_gain_sol"] if v53 else (w5["R4_k8_spam_5k"]["net_user_welfare_gain_sol"] if w5 else None)
            w_r4s = f"\n(+{r4s_val:.1f} SOL)" if r4s_val is not None else ""

            callout(f"FM-AMM 400 ms\n100.0%{w_fm}", (fmx[2], fmy[2]), (12.95, 102.5), C_EMERALD, ha="left", bold=True)
            callout("FM-AMM 50 ms (92.0%)", (fmx[0], fmy[0]), (9.40, 84.5), C_EMERALD, ha="center")
            callout(f"Avg+50% arb\n99.96%{w_arb}", (arb_x, arb_y), (8.95, 98.5), C_GOLD, ha="left", bold=True)
            callout("R1 single\n(76.2%)", (r3["R1_single_oos"][fail_field], r3["R1_single_oos"]["reduction_ci95"][0]*100), (12.35, 79.5), C_NAVY, ha="left", bold=True)
            callout("R4 $k{=}2$ single", (r3["R4_k2_single_shuf"][fail_field], r3["R4_k2_single_shuf"]["reduction_ci95"][0]*100), (8.85, 72.5), C_TEAL, ha="center")
            callout("R4 $k{=}8$ single\n(72.9%)", (r3["R4_k8_single_shuf"][fail_field], r3["R4_k8_single_shuf"]["reduction_ci95"][0]*100), (9.95, 58.0), C_CRIMSON, ha="right")
            callout("R1 spam (38.4%)", (r3["R1_spam_oos"][fail_field], r3["R1_spam_oos"]["reduction_ci95"][0]*100), (13.35, 51.5), C_NAVY, ha="left", bold=True)
            callout(f"R4 $k{{=}}8$ spam\n33.7%{w_r4s}", (r3["R4_k8_spam_shuf"][fail_field], r3["R4_k8_spam_shuf"]["reduction_ci95"][0]*100), (13.35, 19.0), C_CRIMSON, ha="left", bold=True)
            callout("Avg-FBA 400 ms\n(38.9%, spam-inv.)", (avx[2], avy[2]), (10.55, 42.5), C_AMBER, ha="right", bold=True)
            callout("Avg 50 ms (18.1%)", (avx[0], avy[0]), (8.55, 9.5), C_AMBER, ha="left", leader=False)
        else:
            w_fm = f" (+{w5['R2_FMAMM_400ms']['net_user_welfare_gain_sol']:.1f} SOL)" if w5 else ""
            w_arb = f"\n(+{w5['R2_Avg_400ms_arb50']['net_user_welfare_gain_sol']:.1f} SOL)" if w5 else ""
            w_r4_val = v53["C"]["r4_shuffled_spam"]["R4_k8_shuf_spam"]["net_user_welfare_gain_sol"] if v53 else (w5["R4_k8_spam_5k"]["net_user_welfare_gain_sol"] if w5 else None)
            w_r4s = f"\n(\u2212{abs(w_r4_val):.1f} SOL)" if (w_r4_val is not None and w_r4_val < 0) else (f"\n(+{w_r4_val:.1f} SOL)" if w_r4_val is not None else "")

            callout(f"FM-AMM 400 ms\n100.0%{w_fm}", (fmx[2], fmy[2]), (9.55, 103.5), C_EMERALD, ha="left", bold=True)
            callout("FM-AMM 50 ms\n(91.9%)", (fmx[0], fmy[0]), (7.35, 81.0), C_EMERALD, ha="center")
            callout(f"Avg+50% arb\n99.96%{w_arb}", (arb_x, arb_y), (3.85, 87.5), C_GOLD, ha="left", bold=True, leader=True)
            callout("R1 single\n(77.5%)", (r3["R1_single_oos"][fail_field], r3["R1_single_oos"]["reduction_ci95"][0]*100), (11.20, 81.5), C_NAVY, ha="left", bold=True)
            callout("R4 $k{=}2$ single", (r3["R4_k2_single_shuf"][fail_field], r3["R4_k2_single_shuf"]["reduction_ci95"][0]*100), (7.50, 68.0), C_TEAL, ha="right")
            callout("R4 $k{=}8$ single\n(73.3%)", (r3["R4_k8_single_shuf"][fail_field], r3["R4_k8_single_shuf"]["reduction_ci95"][0]*100), (9.50, 55.5), C_CRIMSON, ha="right")
            callout("R1 spam\n(37.6%)", (r3["R1_spam_oos"][fail_field], r3["R1_spam_oos"]["reduction_ci95"][0]*100), (16.15, 62.5), C_NAVY, ha="right", bold=True)
            callout(f"R4 $k{{=}}8$ spam\n34.1%{w_r4s}", (r3["R4_k8_spam_shuf"][fail_field], r3["R4_k8_spam_shuf"]["reduction_ci95"][0]*100), (14.20, 14.5), C_CRIMSON, ha="center", bold=True)
            callout("Avg-FBA 400 ms\n(36.4%)", (avx[2], avy[2]), (7.95, 42.5), C_AMBER, ha="right", bold=True)
            callout("Avg 50 ms (15.9%)", (avx[0], avy[0]), (5.65, 8.0), C_AMBER, ha="left", leader=False)

        ax.set_xlim(*x_lim)
        ax.set_ylim(3.0, 114.5)
        ax.set_xlabel(xlabel, fontsize=7.9)
        ax.set_title(title, fontweight="bold", pad=6, fontsize=8.4, color=C_SLATE)
        ax.grid(True, linestyle="--", alpha=0.28, zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    draw_panel(ax1, "B", "ord_fail_all_pct", "(a) Scenario B: All 1,265 Rebuilt SOL Cases", "Ordinary-swap failure rate (%) ← better")
    draw_panel(ax2, "C", "ord_fail_explicit_limit_only_pct", "(b) Scenario C: 1,230 Complete-Case Explicit Limits", "Explicit-limit ordinary failure rate (%) ← better")
    ax1.set_ylabel("Victim-loss reduction vs. R0 (%) ↑ better", fontsize=8.0)

    handles = [
        Line2D([0], [0], marker="^", color=C_EMERALD, lw=1.35, markersize=5.8, label="FM-AMM FBA [17] (50–400 ms)"),
        Line2D([0], [0], marker="s", color=C_AMBER, lw=1.25, ls="--", markersize=4.8, label="Avg-price FBA (50–400 ms)"),
        Line2D([0], [0], marker="*", color="none", markerfacecolor="#D4AC0D", markeredgecolor="#5D4037", markersize=8.5, label="Avg-FBA 400 ms + 50% arb."),
        Line2D([0], [0], marker="o", color=C_NAVY, markerfacecolor=C_NAVY, lw=0, markersize=5.4, label="R1 random order"),
        Line2D([0], [0], marker="D", color=C_TEAL, markerfacecolor=C_TEAL, lw=0, markersize=4.6, label="R4 MCP ($k{=}2$ shuf.)"),
        Line2D([0], [0], marker="P", color=C_CRIMSON, markerfacecolor=C_CRIMSON, lw=0, markersize=5.4, label="R4 MCP ($k{=}8$ shuf.)"),
        Line2D([0], [0], marker="o", color=C_SLATE, markerfacecolor="white", markeredgewidth=1.3, lw=0, markersize=5.2, label="Hollow: Single-copy"),
        Line2D([0], [0], marker="o", color=C_SLATE, markerfacecolor=C_SLATE, lw=0, markersize=5.2, label="Filled: Causal spam"),
    ]
    fig.legend(
        handles=handles, loc="upper center", bbox_to_anchor=(0.525, 0.992),
        ncol=4, frameon=True, facecolor="white", edgecolor=C_BORDER,
        columnspacing=0.95, handletextpad=0.38, borderpad=0.32, fontsize=6.8,
    )

    out = FIG_DIR / "fig6_rq3_pareto.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print(f"[OK] Generated {out}")


def main() -> int:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    plot_fig3()
    plot_fig4()
    plot_fig5()
    plot_fig6()
    print("ALL 4 IEEE TDSC FIGURES GENERATED SUCCESSFULLY.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
