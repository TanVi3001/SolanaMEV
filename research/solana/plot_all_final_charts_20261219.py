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
        "mathtext.fontset": "dejavusans",
        "hatch.linewidth": 0.75,
    })

def render_fig3_bam():
    """Fig. 3: Full-horizon BAM cohort event study (-144 to +125 epochs) with 95% bootstrap CI band."""
    src_v1 = ROOT / "validation/evidence/rq2-prereg-20261213/confirm_run_450151/rq2_confirm_result.json"
    src_ci = ROOT / "validation/evidence/wave2-v2-20261227/rq2_sa_fig3_ci_v2.json"
    res = json.loads(src_v1.read_text(encoding="utf-8"))
    vci = json.loads(src_ci.read_text(encoding="utf-8"))

    m_pre24 = vci["modes"]["pre24_mean"]
    m_g1 = vci["modes"]["canonical_g_minus_1"]
    b_pre24 = m_pre24["cs_event_time_bins_ci95"]
    b_g1 = m_g1["cs_event_time_bins_ci95"]

    keys = sorted(b_pre24.keys(), key=lambda s: int(s.split("..")[0]))
    x = np.array([int(k.split("..")[0]) + 2.5 for k in keys])
    y_pre24 = np.array([b_pre24[k]["est"] for k in keys])
    lo_pre24 = np.array([b_pre24[k]["ci95"][0] for k in keys])
    hi_pre24 = np.array([b_pre24[k]["ci95"][1] for k in keys])
    y_g1 = np.array([b_g1[k]["est"] for k in keys])

    p = res["primary"]
    eff = 100.0 * (math.exp(p["beta"]) - 1.0)
    pval = p["p"]
    att = m_pre24["cs_post_att_per_100k"]["est"]
    sa_att = m_pre24["sun_abraham_iw_post_att_per_100k"]["est"]

    set_ieee_sans_style()
    fig, ax = plt.subplots(figsize=(3.55, 2.7))
    ax.axvspan(-24, 0, color="#ECECEC", alpha=0.85, zorder=0, label=r"$[g-24,\,g-1]$ ref.")
    ax.fill_between(x, lo_pre24, hi_pre24, color=LIGHT_BLUE, alpha=0.55, lw=0, zorder=1, label="95% boot CI")
    ax.axhline(0, color=BLACK, lw=0.85, ls="-", zorder=2)
    ax.axvline(0, color=BLACK, lw=1.05, ls="--", zorder=2)

    ax.plot(x, y_g1, color=VERM, lw=1.0, ls="--", marker="^", ms=2.4, mfc="white",
            mec=VERM, mew=0.7, alpha=0.9, zorder=3, label=r"Canonical $g-1$")
    ax.plot(x, y_pre24, color=BLUE, lw=1.45, ls="-", marker="o", ms=2.7, mfc=BLUE,
            mec="white", mew=0.45, zorder=4, label=r"CS $g-24\mathrm{:}g-1$")

    ax.text(4.0, 4.95, "BAM adoption", fontsize=7.1, color=BLACK, fontweight="bold", ha="left", va="top")
    ax.set_title(
        f"FE Poisson: {eff:+.1f}% (p={pval:.3f}) | CS: {att:+.2f} | SA IW: {sa_att:+.2f}",
        loc="left", fontsize=6.8, color=BLACK, fontweight="bold", pad=27,
    )
    ax.set_xlabel("Epochs relative to BAM adoption (6-epoch bins, full horizon)")
    ax.set_ylabel("Strict case gap (per $10^5$ swaps)")
    ax.set_xlim(-148, 129)
    ax.set_xticks([-144, -108, -72, -36, 0, 36, 72, 108])
    ax.set_ylim(-3.6, 5.3)
    ax.yaxis.grid(True, color=GRID, lw=0.65)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower center", bbox_to_anchor=(0.49, 1.00), ncol=2, frameon=False,
              fontsize=6.4, handlelength=1.45, columnspacing=0.9, labelspacing=0.25, handletextpad=0.35)
    fig.tight_layout(pad=0.35)
    OUT_PAPER_FIGS.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PAPER_FIGS / "fig3_rq2_bam.pdf")
    if OUT_FIGS is not None and OUT_FIGS != OUT_PAPER_FIGS:
        OUT_FIGS.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_FIGS / "fig3_rq2_bam.pdf")
    if OUT_PREVIEW is not None:
        OUT_PREVIEW.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUT_PREVIEW / "fig3_rq2_bam.png", dpi=300)
    plt.close(fig)
    print(f"OK {OUT_PAPER_FIGS / 'fig3_rq2_bam.pdf'} (full horizon -144..+125 with 95% bootstrap CI band)")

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
