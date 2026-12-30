#!/usr/bin/env python3
"""Generate publication-quality IEEE TDSC vector figures (Figs. 4, 5, 6)
directly from locked JSON evidence files in research/solana/validation/evidence/.

Figures produced:
  1. paper/figures/fig4_rq1_gate_migration.pdf
       (a) RQ1 order-permutation gate ratios across 6 epoch bands (5x gate)
       (b) Late-epoch bot execution migration (delegated payer, multi-leg CPI,
           signer-changing & 2-slot multi-split brackets)
  2. paper/figures/fig5_rq2_simd_alpenglow.pdf
       (a) 121-epoch failed-transaction share (%) + 95% cluster CI + SIMD/Alpenglow steps
       (b) 121-epoch ledger priority-fee share (%) + 95% cluster CI + SIMD/Alpenglow steps
  3. paper/figures/fig6_rq3_pareto.pdf
       (a) Scenario B (1,265 SOL cases) Pareto frontier: victim-loss reduction vs. ordinary failure
       (b) Scenario C (1,230 complete-case explicit limits) Pareto frontier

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
import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
EVIDENCE = REPO_ROOT / "research" / "solana" / "validation" / "evidence"
FIG_DIR = REPO_ROOT / "paper" / "figures"

# Unified IEEE TDSC typography & vector export settings
plt.rcParams.update({
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.family": "serif",
    "font.serif": ["Times New Roman", "STIXGeneral", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "axes.unicode_minus": True,
    "font.size": 8.5,
    "axes.titlesize": 9.0,
    "axes.labelsize": 8.5,
    "xtick.labelsize": 7.8,
    "ytick.labelsize": 7.8,
    "legend.fontsize": 7.1,
    "axes.linewidth": 0.7,
    "xtick.major.width": 0.65,
    "ytick.major.width": 0.65,
    "grid.linewidth": 0.45,
})

# Colorblind- & grayscale-safe palette
C_NAVY = "#1B4F72"
C_RED = "#A93226"
C_TEAL = "#117864"
C_ORANGE = "#C06C0B"
C_PURPLE = "#6C3483"
C_GREEN = "#1E8449"
C_SLATE = "#566573"
C_LIGHT_GRAY = "#EAECEE"


def load_json(rel: str) -> dict:
    p = EVIDENCE / rel
    if not p.exists():
        raise FileNotFoundError(f"Missing required evidence JSON: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Figure 4: RQ1 Permutation Gate Collapse & Execution Migration
# ---------------------------------------------------------------------------
def plot_fig4() -> None:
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
    shared_payer = [mig[k]["liu_shared_payer_per_100k"] for k, _ in bands]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.16, 2.80), dpi=300)
    fig.subplots_adjust(left=0.065, right=0.925, top=0.86, bottom=0.19, wspace=0.28)

    # Panel (a): Obs / max(Label, Order) gate ratios
    bar_colors = [C_NAVY if p else "#D98880" for p in passed]
    bar_edges = [C_NAVY if p else C_RED for p in passed]
    bar_hatches = ["" if p else "///" for p in passed]

    bars = ax1.bar(x, ratios, width=0.58, color=bar_colors, edgecolor=bar_edges, linewidth=0.9, zorder=3)
    for bar, h in zip(bars, bar_hatches):
        if h:
            bar.set_hatch(h)

    ax1.axhline(5.0, color=C_RED, linestyle="--", linewidth=1.1, zorder=4)
    ax1.text(5.42, 5.14, "5× gate", color=C_RED, fontsize=7.6, fontweight="bold", ha="right", va="bottom")
    ax1.axvline(1.5, color=C_SLATE, linestyle=":", linewidth=0.85, zorder=2)

    for xi, r, p in zip(x, ratios, passed):
        tag = "PASS" if p else "FAIL"
        col = C_NAVY if p else C_RED
        ax1.text(
            xi, r + 0.14, f"{r:.2f}×\n({tag})", ha="center", va="bottom",
            fontsize=7.1, fontweight="bold", color=col, linespacing=1.05,
        )

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=18, ha="right")
    ax1.set_ylim(0, 7.15)
    ax1.set_ylabel(r"Observed / $\max(\mathrm{Label},\,\mathrm{Order})$ ratio")
    ax1.set_xlabel("Epoch band")
    ax1.set_title("(a) Strict-Rule Permutation Gate Across Epoch Bands", fontweight="bold", pad=6)
    ax1.grid(axis="y", linestyle="--", alpha=0.35, zorder=0)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Panel (b): Execution migration indicators
    ax2.axvspan(1.5, 5.5, color=C_LIGHT_GRAY, alpha=0.65, zorder=0)
    ax2.axvline(1.5, color=C_SLATE, linestyle=":", linewidth=0.85, zorder=1)
    ax2.text(
        4.15, 34.5, "Gate-fail window", ha="center", va="top",
        fontsize=7.2, style="italic", color=C_SLATE,
    )

    l1, = ax2.plot(x, multileg, color=C_NAVY, marker="o", markersize=4.4, linewidth=1.4, linestyle="-", label="Multi-leg CPI (%)", zorder=4)
    l2, = ax2.plot(x, sep_payer, color=C_TEAL, marker="s", markersize=4.2, linewidth=1.4, linestyle="--", label="Delegated fee-payer (%)", zorder=4)
    ax2.set_ylabel("Share of interior swaps (%)", color=C_NAVY)
    ax2.set_ylim(0, 35.8)
    ax2.tick_params(axis="y", colors=C_NAVY)
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, rotation=18, ha="right")
    ax2.set_xlabel("Epoch band")
    ax2.grid(axis="y", linestyle="--", alpha=0.30, zorder=0)
    ax2.spines["top"].set_visible(False)

    ax2r = ax2.twinx()
    l3, = ax2r.plot(x, multisplit, color=C_ORANGE, marker="^", markersize=4.7, linewidth=1.35, linestyle="-.", label=r"2-slot multi-split (/$10^5$)", zorder=5)
    l4, = ax2r.plot(x, [v * 10.0 for v in shared_payer], color=C_RED, marker="D", markersize=3.7, linewidth=1.2, linestyle=":", label=r"Signer-changing ($\times 10$ / $10^5$)", zorder=5)
    ax2r.set_ylabel(r"Relaxed brackets (per $10^5$ swaps)", color=C_ORANGE)
    ax2r.set_ylim(0, 15.5)
    ax2r.tick_params(axis="y", colors=C_ORANGE)
    ax2r.spines["top"].set_visible(False)

    # Clean endpoint callouts with zero overlap
    ax2.annotate(f"{multileg[-1]:.1f}%", (5, multileg[-1]), xytext=(-7, 5), textcoords="offset points", fontsize=7.0, color=C_NAVY, fontweight="bold", ha="right")
    ax2.annotate(f"{sep_payer[-1]:.2f}%", (5, sep_payer[-1]), xytext=(-6, 6), textcoords="offset points", fontsize=7.0, color=C_TEAL, fontweight="bold", ha="right")
    ax2r.annotate(f"{multisplit[4]:.1f}", (4, multisplit[4]), xytext=(-2, 6), textcoords="offset points", fontsize=7.0, color=C_ORANGE, fontweight="bold", ha="center")
    ax2r.annotate("0.87", (5, shared_payer[-1] * 10.0), xytext=(-6, -11), textcoords="offset points", fontsize=7.0, color=C_RED, fontweight="bold", ha="right")

    ax2.set_title("(b) Execution-Structure Migration (60.74M Swaps)", fontweight="bold", pad=6)
    lines = [l1, l2, l3, l4]
    ax2.legend(
        lines, [l.get_label() for l in lines], loc="upper left",
        frameon=True, facecolor="white", framealpha=0.94, edgecolor="#CCCCCC",
        borderpad=0.32, handlelength=1.8, fontsize=6.7,
    )

    out = FIG_DIR / "fig4_rq1_gate_migration.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print(f"[OK] Generated {out}")


# ---------------------------------------------------------------------------
# Figure 5: 121-Epoch SIMD-0525 & Alpenglow Time Series
# ---------------------------------------------------------------------------
def plot_fig5() -> None:
    series = load_json("v3-20261228/simd_epoch_series_v3.json")["outcomes"]
    hpc3 = load_json("hpc-v2.1-20261227/hpc3_simd_8k_steps.json")["outcomes"]
    v4 = load_json("v4-20261229/rq2_simd_market_controls_v4.json")["specs"]["M2_full_market_controls"]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.16, 4.25), dpi=300, sharex=True)
    fig.subplots_adjust(left=0.085, right=0.985, top=0.91, bottom=0.10, hspace=0.20)

    events = [
        (1020, "350 ms\n(1020)", "--", C_RED),
        (1024, "300 ms\n(1024)", "--", C_RED),
        (1037, "250 ms\n(1037)", "--", C_RED),
        (1053, "200 ms\n(1053)", "--", C_RED),
        (1064, "Alpenglow\n(1064)", ":", C_PURPLE),
    ]
    regimes = [
        ("400ms_pre1020", 964, 1019.5),
        ("350ms_1020_1023", 1019.5, 1023.5),
        ("300ms_1024_1036", 1023.5, 1036.5),
        ("250ms_1037_1052", 1036.5, 1052.5),
        ("200ms_1053_1063", 1052.5, 1063.5),
        ("200ms_alpenglow_1064+", 1063.5, 1084),
    ]

    f_est = abs(v4["failed_share"]["linear_step_50ms"]["est"] * 100.0)
    f_wp = v4["failed_share"]["separate_steps"]["equal_steps_p"]
    p_est = abs(v4["priority_share"]["linear_step_50ms"]["est"] * 100.0)
    p_pv = v4["priority_share"]["linear_step_50ms"]["p"]

    panels = [
        (
            ax1,
            "failed_share",
            "Failed-tx share (%)",
            "(a) Failed-Transaction Share Across SIMD-0525 Slot Cuts and Alpenglow (8,000 Clusters)",
            C_NAVY,
            "#AED6F1",
            (17.5, 67.5),
            [
                (1020, "e1020: \u22125.82 pp***", 57.5, "right", -5),
                (1024, "e1024: \u22129.69 pp***", 57.5, "left", 5),
            ],
            f"M2 market-controlled slope:\n\u2212{f_est:.2f} pp / 50 ms (Holm $p < 0.001$)\nUniform steps (Wald $p = {f_wp:.2f}$)",
            (0.655, 0.05),
        ),
        (
            ax2,
            "priority_share",
            "Priority-fee share (%)",
            "(b) Ledger Priority-Fee Share (Upper Bound) Across SIMD-0525 and Alpenglow",
            C_TEAL,
            "#A3E4D7",
            (83.2, 95.8),
            [
                (1024, "e1024: \u22122.08 pp***", 94.3, "left", 5),
                (1053, "e1053: \u22121.75 pp***", 84.5, "right", -5),
            ],
            f"M2 market-controlled slope:\n\u2212{p_est:.2f} pp / 50 ms (n.s., $p = {p_pv:.2f}$)\nBaseline drop tracks volume/vol.",
            (0.015, 0.05),
        ),
    ]

    for ax, key, ylabel, title, col, fill_col, ylim, step_annots, box_txt, box_xy in panels:
        ep_rows = series[key]["epochs"]
        es = np.array([r["epoch"] for r in ep_rows], float)
        ym = np.array([r["wmean"] * 100.0 for r in ep_rows], float)
        lo = np.array([r["ci95"][0] * 100.0 for r in ep_rows], float)
        hi = np.array([r["ci95"][1] * 100.0 for r in ep_rows], float)

        ax.fill_between(es, lo, hi, color=fill_col, alpha=0.55, clip_on=True, label="95% cluster-level CI", zorder=2)
        ax.plot(es, ym, color=col, linewidth=1.15, marker=".", markersize=2.5, label="Epoch weighted mean", zorder=4)

        rm = hpc3[key]["regime_weighted_means"]
        first_reg = True
        for rk, x0, x1 in regimes:
            val = rm[rk]["wmean"] * 100.0
            ax.hlines(
                val, x0, x1, colors="#2C3E50", linestyles="-", linewidth=1.45, alpha=0.85, zorder=5,
                label="Regime weighted mean" if first_reg else None,
            )
            first_reg = False

        for ev_e, ev_lbl, ls, ev_col in events:
            ax.axvline(ev_e, color=ev_col, linestyle=ls, linewidth=0.9, alpha=0.85, zorder=3)
            if ax is ax1:
                y_top = ylim[1] + 0.9
                x_shift = -2.3 if ev_e == 1020 else (2.5 if ev_e == 1024 else 0.0)
                ax.text(
                    ev_e + x_shift, y_top, ev_lbl, ha="center", va="bottom",
                    fontsize=6.9, fontweight="bold", color=ev_col, linespacing=1.02, clip_on=False,
                )

        for ev_e, txt, y_pos, ha, x_off in step_annots:
            ax.annotate(
                txt, xy=(ev_e, y_pos), xytext=(x_off, 0), textcoords="offset points",
                fontsize=6.9, fontweight="bold", color=C_RED, ha=ha, va="center",
                bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#E6B0AA", alpha=0.92, linewidth=0.6),
                zorder=6,
            )

        ax.text(
            box_xy[0], box_xy[1], box_txt, transform=ax.transAxes,
            fontsize=6.9, va="bottom", ha="left", color="#1B2631",
            bbox=dict(boxstyle="round,pad=0.30", facecolor="white", edgecolor="#BDC3C7", alpha=0.95, linewidth=0.7),
            zorder=6,
        )

        ax.set_ylabel(ylabel)
        ax.set_ylim(*ylim)
        ax.set_xlim(963, 1085)
        ax.set_title(title, fontweight="bold", pad=22 if ax is ax1 else 6, fontsize=8.8)
        ax.grid(axis="y", linestyle="--", alpha=0.32, zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    ax1.legend(
        loc="upper left", frameon=True, facecolor="white", framealpha=0.94,
        edgecolor="#CCCCCC", ncol=3, borderpad=0.28, fontsize=7.0,
    )
    ax2.set_xlabel("Solana epoch (964–1084; 121 confirmatory post-BAM epochs)")

    out = FIG_DIR / "fig5_rq2_simd_alpenglow.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print(f"[OK] Generated {out}")


# ---------------------------------------------------------------------------
# Figure 6: RQ3 Counterfactual Replay Pareto Frontier (Scenario B & C)
# ---------------------------------------------------------------------------
def plot_fig6() -> None:
    v3 = load_json("v3-20261228/rq3_replay_v3_results.json")["scenarios"]
    v4 = load_json("v4-20261229/rq3_fmamm_200ms_faildecomp_v4.json")["scenarios"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.16, 3.18), dpi=300, sharey=True)
    fig.subplots_adjust(left=0.07, right=0.985, top=0.79, bottom=0.15, wspace=0.09)

    def draw_panel(ax, sc_key: str, fail_field: str, title: str, xlabel: str) -> None:
        r3 = v3[sc_key]["rules_attacker_ci"]
        r4 = v4[sc_key]["rules"]

        # 1. FM-AMM marginal-price curve (50, 200, 400 ms)
        fm_keys = [("R2_fmamm_50ms", "50 ms"), ("R2_fmamm_200ms", "200 ms"), ("R2_fmamm_400ms", "400 ms")]
        fmx = [r4[k][fail_field] for k, _ in fm_keys]
        fmy = [r4[k]["reduction_ci95"][0] * 100.0 for k, _ in fm_keys]
        fml = [(r4[k]["reduction_ci95"][0] - r4[k]["reduction_ci95"][1]) * 100.0 for k, _ in fm_keys]
        fmh = [(r4[k]["reduction_ci95"][2] - r4[k]["reduction_ci95"][0]) * 100.0 for k, _ in fm_keys]
        ax.plot(fmx, fmy, color=C_GREEN, linewidth=1.35, linestyle="-", zorder=3)
        ax.errorbar(fmx, fmy, yerr=[fml, fmh], fmt="^", color=C_GREEN, markersize=5.8, elinewidth=0.9, capsize=2.2, zorder=5)

        # 2. Average-price FBA curve (50, 200, 400 ms)
        avg_keys = [("R2_50ms", "50 ms"), ("R2_200ms", "200 ms"), ("R2_400ms", "400 ms")]
        avx = [r3[k][fail_field] for k, _ in avg_keys]
        avy = [r3[k]["reduction_ci95"][0] * 100.0 for k, _ in avg_keys]
        avl = [(r3[k]["reduction_ci95"][0] - r3[k]["reduction_ci95"][1]) * 100.0 for k, _ in avg_keys]
        avh = [(r3[k]["reduction_ci95"][2] - r3[k]["reduction_ci95"][0]) * 100.0 for k, _ in avg_keys]
        ax.plot(avx, avy, color=C_ORANGE, linewidth=1.2, linestyle="--", zorder=3)
        ax.errorbar(avx, avy, yerr=[avl, avh], fmt="s", color=C_ORANGE, markersize=5.2, elinewidth=0.9, capsize=2.2, zorder=5)

        # 3. Average-price 400 ms + 50% exit arb
        arb_x = r4["R2_avg_400ms_half_arb"][fail_field]
        arb_y = r4["R2_avg_400ms_half_arb"]["reduction_ci95"][0] * 100.0
        ax.scatter([arb_x], [arb_y], marker="*", s=85, color="#B7950B", edgecolor="#5D4037", linewidth=0.6, zorder=6)

        # 4. Single-copy (hollow) vs. Causal spam (filled)
        pairs = [
            ("R1_single_oos", "R1_spam_oos", C_NAVY, "o", "R1"),
            ("R4_k2_single_shuf", "R4_k2_spam_shuf", C_TEAL, "D", "R4 k=2"),
            ("R4_k8_single_shuf", "R4_k8_spam_shuf", C_RED, "P", "R4 k=8"),
        ]
        for sk, spk, col, mk, lbl in pairs:
            sx, sy = r3[sk][fail_field], r3[sk]["reduction_ci95"][0] * 100.0
            sl = (r3[sk]["reduction_ci95"][0] - r3[sk]["reduction_ci95"][1]) * 100.0
            sh = (r3[sk]["reduction_ci95"][2] - r3[sk]["reduction_ci95"][0]) * 100.0
            px, py = r3[spk][fail_field], r3[spk]["reduction_ci95"][0] * 100.0
            pl = (r3[spk]["reduction_ci95"][0] - r3[spk]["reduction_ci95"][1]) * 100.0
            ph = (r3[spk]["reduction_ci95"][2] - r3[spk]["reduction_ci95"][0]) * 100.0

            ax.errorbar(
                [sx], [sy], yerr=[[sl], [sh]], fmt=mk, color=col, markerfacecolor="white",
                markeredgewidth=1.35, markersize=5.8, elinewidth=0.9, capsize=2.2, zorder=5,
            )
            ax.errorbar(
                [px], [py], yerr=[[pl], [ph]], fmt=mk, color=col, markerfacecolor=col,
                markeredgewidth=0.9, markersize=5.8, elinewidth=0.9, capsize=2.2, zorder=5,
            )
            if lbl in ("R1", "R4 k=8"):
                rad = -0.18 if lbl == "R1" else 0.18
                ax.annotate(
                    "", xy=(px, py + 2.6), xytext=(sx, sy - 2.6),
                    arrowprops=dict(arrowstyle="-|>", color=col, lw=1.15, ls="-", connectionstyle=f"arc3,rad={rad}"),
                    zorder=4,
                )

        # Carefully spaced, zero-collision callouts
        if sc_key == "B":
            ax.annotate("FM-AMM 400 ms\n(100.0%)", (fmx[2], fmy[2]), xytext=(6, -1), textcoords="offset points", fontsize=6.7, fontweight="bold", color=C_GREEN, ha="left", va="center")
            ax.annotate("FM-AMM 50 ms (92.0%)", (fmx[0], fmy[0]), xytext=(-4, -13), textcoords="offset points", fontsize=6.5, color=C_GREEN, ha="center")
            ax.annotate("Avg-FBA 400 ms\n+50% arb (99.96%)", (arb_x, arb_y), xytext=(6, 0), textcoords="offset points", fontsize=6.5, fontweight="bold", color="#7D6608", ha="left", va="center")
            ax.annotate("R1 single\n(76.2%)", (r3["R1_single_oos"][fail_field], r3["R1_single_oos"]["reduction_ci95"][0]*100), xytext=(6, 2), textcoords="offset points", fontsize=6.7, color=C_NAVY, fontweight="bold", ha="left")
            ax.annotate("R4 $k{=}8$\nsingle (72.9%)", (r3["R4_k8_single_shuf"][fail_field], r3["R4_k8_single_shuf"]["reduction_ci95"][0]*100), xytext=(-10, -24), textcoords="offset points", fontsize=6.5, color=C_RED, ha="right")
            ax.annotate("R1 spam\n(38.4%)", (r3["R1_spam_oos"][fail_field], r3["R1_spam_oos"]["reduction_ci95"][0]*100), xytext=(6, 4), textcoords="offset points", fontsize=6.6, color=C_NAVY, ha="left", fontweight="bold")
            ax.annotate("R4 $k{=}8$ spam\n(33.7%)", (r3["R4_k8_spam_shuf"][fail_field], r3["R4_k8_spam_shuf"]["reduction_ci95"][0]*100), xytext=(4, -20), textcoords="offset points", fontsize=6.5, color=C_RED, ha="center", fontweight="bold")
            ax.annotate("Avg-FBA 400 ms\n(38.9%, spam-inv.)", (avx[2], avy[2]), xytext=(-12, 3), textcoords="offset points", fontsize=6.5, color=C_ORANGE, ha="right", fontweight="bold")
            ax.annotate("Avg 50 ms (18.1%)", (avx[0], avy[0]), xytext=(4, -12), textcoords="offset points", fontsize=6.5, color=C_ORANGE, ha="left")
            ax.set_xlim(7.5, 14.9)
        else:
            ax.annotate("FM-AMM 400 ms (100.0%)", (fmx[2], fmy[2]), xytext=(6, 0), textcoords="offset points", fontsize=6.7, fontweight="bold", color=C_GREEN, ha="left", va="center")
            ax.annotate("FM-AMM 50 ms\n(91.9%)", (fmx[0], fmy[0]), xytext=(-4, -21), textcoords="offset points", fontsize=6.5, color=C_GREEN, ha="center")
            ax.annotate("Avg-FBA+arb\n(99.96%)", (arb_x, arb_y), xytext=(6, -1), textcoords="offset points", fontsize=6.5, fontweight="bold", color="#7D6608", ha="left", va="center")
            ax.annotate("R1 single\n(77.5%)", (r3["R1_single_oos"][fail_field], r3["R1_single_oos"]["reduction_ci95"][0]*100), xytext=(7, 1), textcoords="offset points", fontsize=6.7, color=C_NAVY, ha="left", fontweight="bold")
            ax.annotate("R4 $k{=}8$\nsingle (73.3%)", (r3["R4_k8_single_shuf"][fail_field], r3["R4_k8_single_shuf"]["reduction_ci95"][0]*100), xytext=(-9, -23), textcoords="offset points", fontsize=6.5, color=C_RED, ha="right")
            ax.annotate("R1 spam\n(37.6%)", (r3["R1_spam_oos"][fail_field], r3["R1_spam_oos"]["reduction_ci95"][0]*100), xytext=(4, 14), textcoords="offset points", fontsize=6.6, color=C_NAVY, ha="center", fontweight="bold")
            ax.annotate("R4 $k{=}8$ spam\n(34.1%)", (r3["R4_k8_spam_shuf"][fail_field], r3["R4_k8_spam_shuf"]["reduction_ci95"][0]*100), xytext=(-2, -21), textcoords="offset points", fontsize=6.5, color=C_RED, ha="center", fontweight="bold")
            ax.annotate("Avg-FBA 400 ms\n(36.4%)", (avx[2], avy[2]), xytext=(-10, 4), textcoords="offset points", fontsize=6.5, color=C_ORANGE, ha="right", fontweight="bold")
            ax.annotate("Avg 50 ms (15.9%)", (avx[0], avy[0]), xytext=(4, -12), textcoords="offset points", fontsize=6.5, color=C_ORANGE, ha="left")
            ax.set_xlim(4.2, 16.0)

        ax.set_ylim(5.0, 114.0)
        ax.set_xlabel(xlabel)
        ax.set_title(title, fontweight="bold", pad=6, fontsize=8.8)
        ax.grid(True, linestyle="--", alpha=0.30, zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    draw_panel(ax1, "B", "ord_fail_all_pct", "(a) Scenario B: All 1,265 Rebuilt SOL Cases", "Ordinary-swap failure rate (%) ← better")
    draw_panel(ax2, "C", "ord_fail_explicit_limit_only_pct", "(b) Scenario C: 1,230 Complete-Case Explicit Limits", "Explicit-limit ordinary failure rate (%) ← better")
    ax1.set_ylabel("Victim-loss reduction vs. R0 (%) ↑ better")

    handles = [
        Line2D([0], [0], marker="^", color=C_GREEN, lw=1.3, markersize=5.8, label="FM-AMM FBA [17] (50–400 ms)"),
        Line2D([0], [0], marker="s", color=C_ORANGE, lw=1.2, ls="--", markersize=5.0, label="Avg-price FBA (50–400 ms)"),
        Line2D([0], [0], marker="*", color="none", markerfacecolor="#B7950B", markeredgecolor="#5D4037", markersize=8.2, label="Avg-FBA 400 ms + 50% arb."),
        Line2D([0], [0], marker="o", color=C_NAVY, markerfacecolor="white", markeredgewidth=1.3, lw=0, markersize=5.5, label="Hollow: Single-copy adaptive"),
        Line2D([0], [0], marker="o", color=C_NAVY, markerfacecolor=C_NAVY, lw=0, markersize=5.5, label="Filled: Causal multi-copy spam"),
        Line2D([0], [0], marker="P", color=C_RED, markerfacecolor=C_RED, lw=0, markersize=5.5, label="R4 MCP ($k{=}8$ shuf.)"),
        Line2D([0], [0], marker="D", color=C_TEAL, markerfacecolor=C_TEAL, lw=0, markersize=4.8, label="R4 MCP ($k{=}2$ shuf.)"),
    ]
    fig.legend(
        handles=handles, loc="upper center", bbox_to_anchor=(0.525, 0.99),
        ncol=4, frameon=True, facecolor="white", edgecolor="#CCCCCC",
        columnspacing=0.95, handletextpad=0.38, borderpad=0.32, fontsize=7.0,
    )

    out = FIG_DIR / "fig6_rq3_pareto.pdf"
    fig.savefig(out, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print(f"[OK] Generated {out}")


def main() -> int:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    plot_fig4()
    plot_fig5()
    plot_fig6()
    print("ALL 3 FIGURES GENERATED SUCCESSFULLY.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
