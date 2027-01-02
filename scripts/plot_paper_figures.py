#!/usr/bin/env python3
"""Generate all four publication-quality IEEE TDSC vector figures (Figs. 3, 4, 5, 6)
directly from locked JSON evidence files in research/solana/validation/evidence/.

Unified SolMEV IEEE TDSC Editorial Style:
  - Times New Roman / STIX serif typography across all 4 figures (pdf.fonttype=42)
  - Colorblind- & grayscale-safe high-contrast palette (Navy, Crimson, Emerald, Amber, Indigo, Teal)
  - Zero overlapping labels via precision hairline leaders and external header legends
  - Full integration of v6 evidence (recovered 145-epoch BAM telemetry provenance + clean
    documented-cohort CS-DiD, lag-1 non-overlapping CEX controls + Alpenglow trend sensitivity,
    and unified single-run RQ3 common-baseline user welfare in SOL).

Figures produced:
  1. paper/figures/fig3_rq2_bam.pdf          (1-col, 3.50 in, 3-panel BAM provenance & clean CS-DiD)
  2. paper/figures/fig4_rq1_gate_migration.pdf (2-col, 7.16 in, 3-panel RQ1 gate & migration)
  3. paper/figures/fig5_rq2_simd_alpenglow.pdf (2-col, 7.16 in, 2-panel 121-epoch trajectories)
  4. paper/figures/fig6_rq3_pareto.pdf       (2-col, 7.16 in, 2-panel unified Pareto + common-baseline gain)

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
# Figure 3: BAM Telemetry Provenance & Clean Documented-Cohort Event Study
# ---------------------------------------------------------------------------
def plot_fig3() -> None:
    apply_tdsc_style()
    v6 = load_json("v6-20270101/rq2_v6_bam_audit.json")
    prov = v6["telemetry_provenance"]
    cs_tril = v6["cohort_cs_did_and_joint_rr"]["trillium_post940_documented_cohorts"]["pre24"]
    cs_pda = v6["cohort_cs_did_and_joint_rr"]["pda_post964_documented_cohorts"]["pre24"]

    fig, (ax1, ax2, ax3) = plt.subplots(
        3, 1, figsize=(3.50, 5.15), dpi=300,
        gridspec_kw={"height_ratios": [1.42, 2.08, 0.98], "hspace": 0.68},
    )

    def style_panel(ax, title_str: str) -> None:
        ax.set_title(title_str, loc="left", pad=3.5, fontsize=8.0, fontweight="bold", color=C_SLATE)
        ax.yaxis.grid(True, color="#D5DCE4", lw=0.48, ls=":")
        ax.set_axisbelow(True)
        ax.spines["top"].set_color(C_BORDER)
        ax.spines["right"].set_color(C_BORDER)
        ax.spines["top"].set_linewidth(0.55)
        ax.spines["right"].set_linewidth(0.55)
        ax.spines["left"].set_color(C_SLATE)
        ax.spines["bottom"].set_color(C_SLATE)
        ax.tick_params(direction="in", top=False, right=False, pad=2.6, labelsize=7.3)

    # Panel (a): BAM Telemetry Coverage across audited epoch checkpoints (940-1084)
    ep_keys = ["940", "950", "963", "964", "965", "1000", "1050", "1084"]
    x_ep = np.arange(len(ep_keys))
    y_tril = [prov["trillium_isbam_sample_epochs"][e].get("is_bam_true", 0) for e in ep_keys]
    y_cf = [prov["pda_clientfamily_sample_epochs"][e].get("BAM_family", 0) for e in ep_keys]
    y_raw = [prov["pda_raw_sample_epochs"][e].get("connected", 0) for e in ep_keys]

    ax1.axvspan(-0.45, 2.48, color="#FDEDEC", alpha=0.85, zorder=0)
    ax1.axvline(2.5, color=C_CRIMSON, lw=0.95, ls="--", zorder=2)
    (l1,) = ax1.plot(x_ep, y_tril, color=C_NAVY, lw=1.35, marker="o", ms=3.5, label="Trillium is_bam", zorder=4)
    (l2,) = ax1.plot(x_ep, y_cf, color=C_TEAL, lw=1.20, ls="--", marker="s", ms=3.2, mfc="white", label="PDA client_family", zorder=4)
    (l3,) = ax1.plot(x_ep, y_raw, color=C_CRIMSON, lw=1.25, ls=":", marker="^", ms=3.6, label="PDA bam_raw", zorder=5)

    ax1.text(1.0, 215, "PDA bam_raw\n100% unknown\n(ep 940–963)", fontsize=6.2, fontweight="bold",
             color=C_CRIMSON, ha="center", va="center", linespacing=1.06,
             bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor="#E6B0AA", alpha=0.92, lw=0.5))
    ax1.text(5.4, 155, "97.8–99.8%\ncross-source\nagreement", fontsize=6.1, color=C_SLATE,
             ha="center", va="center", linespacing=1.05,
             bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor=C_BORDER, alpha=0.92, lw=0.5))

    style_panel(ax1, "(a) BAM-connected validators by telemetry source")
    ax1.set_xticks(x_ep)
    ax1.set_xticklabels(ep_keys, fontsize=7.0)
    ax1.set_xlim(-0.4, len(ep_keys) - 0.6)
    ax1.set_ylim(-20, 445)
    ax1.set_yticks([0, 150, 300, 420])
    ax1.set_ylabel("Validators", fontsize=7.6)
    ax1.legend(handles=[l1, l2, l3], loc="lower left", bbox_to_anchor=(-0.01, 1.15), ncol=3,
               frameon=False, borderaxespad=0.0, fontsize=6.4, handlelength=1.25,
               columnspacing=0.70, handletextpad=0.25)

    # Panel (b): Clean documented-cohort CS-DiD event study (zero forced zeros, pre24 ref.)
    kb_t = np.array(sorted(int(k) for k in cs_tril["event_bins"].keys()), dtype=float)
    yt = np.array([cs_tril["event_bins"][str(int(k))] for k in kb_t], dtype=float)
    kb_p = np.array(sorted(int(k) for k in cs_pda["event_bins"].keys()), dtype=float)
    yp = np.array([cs_pda["event_bins"][str(int(k))] for k in kb_p], dtype=float)

    h_ref = ax2.axvspan(-24, 0, color="#EAEFF4", alpha=0.95, zorder=0, label=r"$[g{-}24,\,g{-}1]$ ref.")
    ax2.axhline(0, color=C_SLATE, lw=0.70, zorder=2)
    ax2.axvline(0, color=C_CRIMSON, lw=0.95, ls="--", zorder=2)
    (h_tril,) = ax2.plot(kb_t + 3.0, yt, color=C_NAVY, lw=1.30, marker="o", ms=2.3, mfc=C_NAVY,
                         mec="white", mew=0.3, zorder=4, label="Tril. post-940 (379)")
    (h_pda,) = ax2.plot(kb_p + 3.0, yp, color=C_AMBER, lw=1.15, ls="--", marker="^", ms=2.8,
                        mfc="white", mec=C_AMBER, mew=0.7, zorder=3, label="PDA post-964 (370)")

    style_panel(ax2, "(b) Clean documented-cohort CS-DiD (zero forced zeros)")
    ax2.text(3.5, 4.75, "BAM adoption", fontsize=6.5, color=C_CRIMSON, fontweight="bold",
             ha="left", va="top",
             bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="#E6B0AA", alpha=0.94, lw=0.5))
    ax2.text(
        0.985, 0.04,
        "Tril. 145-ep: FE +37.4% ($p{=}0.13$); $\\mathrm{DID}_M$ +3.87 ($p{=}0.105$)\n"
        "PDA 964+: FE \u22122.1% ($p{=}0.92$); $\\mathrm{DID}_M$ +3.02 ($p{=}0.082$)",
        transform=ax2.transAxes, fontsize=5.75, ha="right", va="bottom", color=C_SLATE,
        bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor=C_BORDER, alpha=0.96, lw=0.5),
        zorder=6,
    )
    ax2.set_xlim(-132, 138)
    ax2.set_xticks([-120, -84, -48, 0, 36, 72, 108])
    ax2.set_ylim(-4.1, 5.2)
    ax2.set_yticks([-4, -2, 0, 2, 4])
    ax2.set_ylabel(r"Gap (/$10^5$ sw.)", fontsize=7.6)
    ax2.legend(handles=[h_tril, h_pda, h_ref], loc="lower left", bbox_to_anchor=(-0.02, 1.13), ncol=3,
               frameon=False, borderaxespad=0.0, fontsize=5.7, handlelength=1.05,
               columnspacing=0.45, handletextpad=0.20)

    # Panel (c): Swap-weighted exposure per 6-epoch bin (in 10^5 swaps)
    wt = np.array([cs_tril["event_weights"][str(int(k))] / 1e5 for k in kb_t], dtype=float)
    wp = np.array([cs_pda["event_weights"][str(int(k))] / 1e5 for k in kb_p], dtype=float)
    ax3.axvspan(-24, 0, color="#EAEFF4", alpha=0.95, zorder=0)
    ax3.axvline(0, color=C_CRIMSON, lw=0.95, ls="--", zorder=2)
    ax3.bar(kb_t + 0.4, wt, width=5.0, align="edge", color="#9FB3C8", edgecolor=C_NAVY, lw=0.35, alpha=0.82, zorder=3, label="Tril.")
    ax3.plot(kb_p + 3.0, wp, color=C_AMBER, lw=1.10, ls="-", zorder=4, label="PDA")
    style_panel(ax3, r"(c) Treated swap weight per 6-epoch bin ($10^5$ swaps)")
    ax3.set_xlabel("Epochs relative to documented BAM adoption", fontsize=7.7, labelpad=3.0)
    ax3.set_xlim(-132, 138)
    ax3.set_xticks([-120, -84, -48, 0, 36, 72, 108])
    ax3.set_ylim(0, 6.6)
    ax3.set_yticks([0, 3, 6])
    ax3.set_ylabel(r"$10^5$ swaps", fontsize=7.5)

    fig.subplots_adjust(left=0.175, right=0.985, top=0.920, bottom=0.080, hspace=0.68)

    out = FIG_DIR / "fig3_rq2_bam.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.04, metadata={"CreationDate": None})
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
    fig.savefig(out, bbox_inches="tight", pad_inches=0.04, metadata={"CreationDate": None})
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
    v6_simd = load_json("v6-20270101/rq2_v6_simd_sensitivity.json")["specs"]
    v6_exo = v6_simd["M_exo_quadratic"]
    v6_lag1 = v6_simd["M_exo_lag1_nonoverlap_quadratic"]
    v6_lin = v6_simd["M_exo_linear"]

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
    p_m2 = v4_m2["priority_share"]["linear_step_50ms"]["est"] * 100.0
    p_m2_p = v4_m2["priority_share"]["linear_step_50ms"]["p"]

    f_exo = v6_exo["failed_share"]["common_slope_step_50ms"]["est"] * 100.0
    f_lag = v6_lag1["failed_share"]["common_slope_step_50ms"]["est"] * 100.0
    p_exo = v6_exo["priority_share"]["common_slope_step_50ms"]["est"] * 100.0
    p_lag = v6_lag1["priority_share"]["common_slope_step_50ms"]["est"] * 100.0
    af_sep = v6_exo["failed_share"]["separate_steps"]["alpenglow_1064"]["est"] * 100.0
    af_com = v6_exo["failed_share"]["common_slope_alpenglow"]["est"] * 100.0
    af_lin = v6_lin["failed_share"]["common_slope_alpenglow"]["est"] * 100.0

    def sgn(v: float) -> str:
        return f"\u2212{abs(v):.2f}" if v < 0 else f"+{v:.2f}"

    box_a = (
        f"Exog. CEX ($M_{{\\mathrm{{exo}}}}$): {sgn(f_exo)} pp / lag-1 {sgn(f_lag)} pp (Holm $p{{<}}0.001$)\n"
        f"Full M2 controls: {sgn(f_m2)} pp/50 ms (Wald $p{{=}}{f_wp:.2f}$)"
    )
    box_b = (
        f"Exog. CEX ($M_{{\\mathrm{{exo}}}}$): {sgn(p_exo)} pp / lag-1 {sgn(p_lag)} pp (Holm $p{{\\leq}}0.0013$)\n"
        f"Full M2 controls: {sgn(p_m2)} pp/50 ms (n.s., raw $p{{=}}{p_m2_p:.2f}$)"
    )
    alp_lbl = (
        f"Alpenglow (trend-sensitive):\n"
        f"sep. +{af_sep:.2f} pp* / com. +{af_com:.2f} (n.s.); lin. {sgn(af_lin)}"
    )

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
    fig.savefig(out, bbox_inches="tight", pad_inches=0.05, metadata={"CreationDate": None})
    plt.close(fig)
    print(f"[OK] Generated {out}")


# ---------------------------------------------------------------------------
# Figure 6: RQ3 Unified Single-Run Pareto Frontier + Common-Baseline Gain (SOL)
# ---------------------------------------------------------------------------
def plot_fig6() -> None:
    apply_tdsc_style()
    v6 = load_json("v6-20270101/rq3_v6_unified_welfare.json")["scenarios"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.16, 3.45), dpi=300, sharey=True)
    fig.subplots_adjust(left=0.072, right=0.988, top=0.790, bottom=0.145, wspace=0.085)

    def draw_panel(ax, sc_key: str, fail_field: str, title: str, xlabel: str) -> None:
        rules = v6[sc_key]["rules"]

        x_lim = (7.4, 15.2) if sc_key == "B" else (3.6, 16.4)
        opt_x = 12.6 if sc_key == "B" else 9.0
        ax.fill_between([x_lim[0], opt_x], 86.0, 113.0, color="#E8F8F5", alpha=0.55, zorder=0)
        ax.text(x_lim[0] + 0.18, 111.8, "High-protection frontier", fontsize=6.3,
                style="italic", color=C_EMERALD, ha="left", va="top", zorder=1)

        def get_xy_err(rk: str):
            r = rules[rk]
            ci = r["attack_harm_reduction_pct_ci95"]
            return r[fail_field], ci[0], ci[0] - ci[1], ci[2] - ci[0]

        from decimal import Decimal, ROUND_HALF_UP

        def r1(v: float) -> str:
            return str(Decimal(str(v)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

        def fmt_gain(rk: str) -> str:
            g, lo, hi = rules[rk]["common_baseline_r0_user_gain"]["total_filled_both_gain_sol_ci95"]
            sgn = "\u2212" if g < 0 else "+"
            ns = " n.s." if (lo <= 0 <= hi) else ""
            return f"({sgn}{r1(abs(g))} SOL{ns})"

        # 1. FM-AMM marginal-price curve (50, 200, 400 ms)
        fm_keys = ["R2_FMAMM_50ms", "R2_FMAMM_200ms", "R2_FMAMM_400ms"]
        fmx, fmy, fml, fmh = zip(*[get_xy_err(k) for k in fm_keys])
        ax.plot(fmx, fmy, color=C_EMERALD, linewidth=1.45, linestyle="-", zorder=3)
        ax.errorbar(fmx, fmy, yerr=[fml, fmh], fmt="^", color=C_EMERALD, markersize=5.8,
                    elinewidth=0.9, capsize=2.2, zorder=5)

        # 2. Average-price FBA curve (50, 200, 400 ms)
        avg_keys = ["R2_Avg_50ms", "R2_Avg_200ms", "R2_Avg_400ms"]
        avx, avy, avl, avh = zip(*[get_xy_err(k) for k in avg_keys])
        ax.plot(avx, avy, color=C_AMBER, linewidth=1.25, linestyle="--", zorder=3)
        ax.errorbar(avx, avy, yerr=[avl, avh], fmt="s", color=C_AMBER, markersize=5.0,
                    elinewidth=0.9, capsize=2.2, zorder=5)

        # 3. Avg-FBA 400 ms + 50% exit arb
        arb_x, arb_y, _, _ = get_xy_err("R2_Avg_400ms_arb50")
        ax.scatter([arb_x], [arb_y], marker="*", s=95, color="#D4AC0D", edgecolor="#5D4037", linewidth=0.65, zorder=6)

        # 4. Single-copy (hollow) vs. Causal spam (filled)
        pairs = [
            ("R1_single", "R1_spam", C_NAVY, "o", "R1"),
            ("R4_k2_single_shuf", "R4_k2_spam_shuf", C_TEAL, "D", "R4 k=2"),
            ("R4_k8_single_shuf", "R4_k8_spam_shuf", C_CRIMSON, "P", "R4 k=8"),
        ]
        for sk, spk, col, mk, lbl in pairs:
            sx, sy, sl, sh = get_xy_err(sk)
            px, py, pl, ph = get_xy_err(spk)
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
                fontsize=6.3, color=col, ha=ha, va=va,
                fontweight="bold" if bold else "normal", linespacing=1.06, zorder=7,
            )
            if leader:
                kw["arrowprops"] = dict(arrowstyle="-", color=col, lw=0.60, alpha=0.75, shrinkA=1, shrinkB=3)
            ax.annotate(txt, xy=xy, xytext=xytext, **kw)

        r1s_x, r1s_y, _, _ = get_xy_err("R1_single")
        r1p_x, r1p_y, _, _ = get_xy_err("R1_spam")
        r42s_x, r42s_y, _, _ = get_xy_err("R4_k2_single_shuf")
        r48s_x, r48s_y, _, _ = get_xy_err("R4_k8_single_shuf")
        r48p_x, r48p_y, _, _ = get_xy_err("R4_k8_spam_shuf")

        if sc_key == "B":
            callout(f"FM-AMM 400 ms\n100.0%\n{fmt_gain('R2_FMAMM_400ms')}", (fmx[2], fmy[2]), (12.88, 102.0), C_EMERALD, ha="left", bold=True)
            callout(f"FM-AMM 50 ms ({r1(fmy[0])}%)", (fmx[0], fmy[0]), (9.45, 84.5), C_EMERALD, ha="center")
            callout(f"Avg+50% arb\n99.96%\n{fmt_gain('R2_Avg_400ms_arb50')}", (arb_x, arb_y), (8.92, 98.5), C_GOLD, ha="left", bold=True)
            callout(f"R1 single\n({r1(r1s_y)}%)", (r1s_x, r1s_y), (12.35, 79.0), C_NAVY, ha="left", bold=True)
            callout("R4 $k{=}2$ single", (r42s_x, r42s_y), (8.85, 72.5), C_TEAL, ha="center")
            callout(f"R4 $k{{=}}8$ single\n({r1(r48s_y)}%)", (r48s_x, r48s_y), (9.95, 58.0), C_CRIMSON, ha="right")
            callout(f"R1 spam ({r1(r1p_y)}%)", (r1p_x, r1p_y), (13.30, 52.5), C_NAVY, ha="left", bold=True)
            callout(f"R4 $k{{=}}8$ spam\n{r1(r48p_y)}%\n{fmt_gain('R4_k8_spam_shuf')}", (r48p_x, r48p_y), (13.25, 19.0), C_CRIMSON, ha="left", bold=True)
            callout(f"Avg-FBA 400 ms\n({r1(avy[2])}%, spam-inv.)", (avx[2], avy[2]), (10.55, 42.5), C_AMBER, ha="right", bold=True)
            callout(f"Avg 50 ms ({r1(avy[0])}%)", (avx[0], avy[0]), (8.55, 9.5), C_AMBER, ha="left", leader=False)
        else:
            callout(f"FM-AMM 400 ms\n100.0% {fmt_gain('R2_FMAMM_400ms')}", (fmx[2], fmy[2]), (9.45, 103.5), C_EMERALD, ha="left", bold=True)
            callout(f"FM-AMM 50 ms\n({r1(fmy[0])}%)", (fmx[0], fmy[0]), (7.35, 81.0), C_EMERALD, ha="center")
            callout(f"Avg+50% arb\n99.96%\n{fmt_gain('R2_Avg_400ms_arb50')}", (arb_x, arb_y), (3.85, 87.5), C_GOLD, ha="left", bold=True)
            callout(f"R1 single\n({r1(r1s_y)}%)", (r1s_x, r1s_y), (11.20, 81.5), C_NAVY, ha="left", bold=True)
            callout("R4 $k{=}2$ single", (r42s_x, r42s_y), (7.50, 68.0), C_TEAL, ha="right")
            callout(f"R4 $k{{=}}8$ single\n({r1(r48s_y)}%)", (r48s_x, r48s_y), (9.50, 55.5), C_CRIMSON, ha="right")
            callout(f"R1 spam\n({r1(r1p_y)}%)", (r1p_x, r1p_y), (16.15, 62.5), C_NAVY, ha="right", bold=True)
            callout(f"R4 $k{{=}}8$ spam\n{r1(r48p_y)}%\n{fmt_gain('R4_k8_spam_shuf')}", (r48p_x, r48p_y), (14.05, 14.5), C_CRIMSON, ha="center", bold=True)
            callout(f"Avg-FBA 400 ms\n({r1(avy[2])}%)", (avx[2], avy[2]), (7.95, 42.5), C_AMBER, ha="right", bold=True)
            callout(f"Avg 50 ms ({r1(avy[0])}%)", (avx[0], avy[0]), (5.65, 8.0), C_AMBER, ha="left", leader=False)

        ax.set_xlim(*x_lim)
        ax.set_ylim(3.0, 114.5)
        ax.set_xlabel(xlabel, fontsize=7.9)
        ax.set_title(title, fontweight="bold", pad=6, fontsize=8.4, color=C_SLATE)
        ax.grid(True, linestyle="--", alpha=0.28, zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    draw_panel(ax1, "B", "ord_fail_all_pct", "(a) Scenario B: All 1,265 Rebuilt SOL Cases", "Ordinary-swap failure rate (%) ← better")
    draw_panel(ax2, "C", "ord_fail_explicit_limit_pct", "(b) Scenario C: 1,230 Complete-Case Explicit Limits", "Explicit-limit ordinary failure rate (%) ← better")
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
    fig.savefig(out, bbox_inches="tight", pad_inches=0.04, metadata={"CreationDate": None})
    plt.close(fig)
    print(f"[OK] Generated {out}")


def main() -> int:
    global FIG_DIR
    import argparse
    ap = argparse.ArgumentParser(description="Generate Figs. 3, 4, 5, 6 IEEE TDSC vector PDFs.")
    ap.add_argument("--out-dir", type=pathlib.Path, default=FIG_DIR, help="Output directory for generated PDFs")
    args = ap.parse_args()
    FIG_DIR = args.out_dir
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    plot_fig3()
    plot_fig4()
    plot_fig5()
    plot_fig6()
    print("ALL 4 IEEE TDSC FIGURES GENERATED SUCCESSFULLY.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
