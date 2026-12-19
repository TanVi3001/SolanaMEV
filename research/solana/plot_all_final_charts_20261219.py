#!/usr/bin/env python3
"""Render all four publication-grade IEEE TDSC vector charts following IEEE visual design rules:
  - Colorblind-safe Okabe-Ito high-contrast palette (#0072B2 Blue, #D55E00 Vermilion)
  - Grayscale-safe redundant encoding: distinct markers (filled circle vs. open diamond),
    line styles (solid vs. dashed), and hatched fills (////) for placebo bands
  - Consistent 8 pt Times New Roman typography matching IEEEtran caption size (pdf.fonttype=42)
  - Full zero-anchored axes with explicit units and no dual y-axes
"""
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

ROOT = Path(r"E:\BlockChain\NCKH_BlockChain\research\solana")
OUT_FIGS = Path(r"E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\figures")
OUT_PREVIEW = Path(r"E:\claude-tmp\charts_preview_20261219")
OUT_PREVIEW.mkdir(parents=True, exist_ok=True)
OUT_FIGS.mkdir(parents=True, exist_ok=True)

# Okabe-Ito high-contrast colorblind-safe palette (>4.5:1 on white)
BLUE = "#0072B2"      # Primary / SolMEV / Main condition (solid line, filled circle)
VERM = "#D55E00"      # Secondary / Comparison / Adversarial (dashed line, open diamond)
BAND_FC = "#E6EFF7"   # Soft tint for placebo band (paired with diagonal hatch for B&W)
BAND_EC = "#6C8EAD"   # Hatch/border color for placebo band
INK = "#111111"
MUTED = "#555555"
GRID = "#E5E5E5"

def set_ieee_style():
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
        "font.size": 8,
        "axes.titlesize": 8,
        "axes.labelsize": 8,
        "xtick.labelsize": 7.8,
        "ytick.labelsize": 7.8,
        "legend.fontsize": 7.4,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "mathtext.fontset": "stix",
    })

def render_fig3_bam():
    """Fig. 3: BAM cohort event study on 10,000 confirmatory clusters (job 450151)."""
    src_json = ROOT / "validation/evidence/rq2-prereg-20261213/confirm_run_450151/rq2_confirm_result.json"
    res = json.loads(src_json.read_text())
    prof = res["cohort_event_time_per_100k"]
    pts = sorted((int(k.split("..")[0]), v) for k, v in prof.items() if int(k.split("..")[0]) >= -24)
    x = [k + 2.5 for k, _ in pts]
    y = [v for _, v in pts]

    p = res["primary"]
    eff = 100.0 * (math.exp(p["beta"]) - 1.0)
    ci_lo = 100.0 * p["ci95"][0]
    ci_hi = 100.0 * p["ci95"][1]
    pval = p["p"]

    set_ieee_style()
    fig, ax = plt.subplots(figsize=(3.5, 2.25))
    ax.axhline(0, color=MUTED, lw=0.75, ls="-", zorder=1)
    ax.axvline(0, color=INK, lw=0.85, ls="--", zorder=1)
    ax.plot(x, y, color=BLUE, lw=1.6, ls="-", solid_capstyle="round", zorder=2)
    ax.plot(x, y, ls="none", marker="o", ms=4.2, mfc=BLUE, mec="white", mew=0.7, zorder=3)

    ax.text(2.5, 1.58, "BAM adoption", fontsize=7.2, color=INK, ha="left", va="top")
    ax.set_title(f"FE Poisson: {eff:+.1f}% (95% CI: {ci_lo:+.1f}% to {ci_hi:+.1f}%, $p={pval:.3f}$)",
                 loc="left", fontsize=7.6, color=INK, pad=5)
    ax.set_xlabel("Epochs relative to BAM adoption (6-epoch bins)")
    ax.set_ylabel("Strict cases per $10^5$ swaps\n(adopters minus non-adopters)")
    ax.set_ylim(-1.55, 1.85)
    ax.yaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout(pad=0.35)
    fig.savefig(OUT_FIGS / "fig3_rq2_bam.pdf")
    fig.savefig(OUT_PREVIEW / "fig3_rq2_bam.png", dpi=300)
    plt.close(fig)
    print("OK fig3_rq2_bam.pdf")

def render_fig4_slot_time():
    """Fig. 4: SIMD-0525 50-ms step & Alpenglow descriptive step (percentage points, 95% CI + hatched placebo)."""
    src_json = ROOT / "validation/evidence/rq2-prereg-20261213/slot_time_run_451469/rq2_slot_time_rq2c.json"
    eff = json.loads(src_json.read_text())["effects"]
    rows = [
        ("Priority-fee share", "priority_share"),
        ("Failed-tx share", "failed_share"),
        ("Launch-slot buy", "launch_s0"),
        ("Launch 1-s buy", "launch_1s"),
    ]
    set_ieee_style()
    fig, ax = plt.subplots(figsize=(3.5, 2.35))
    ax.axvline(0, color=INK, lw=0.75, ls=":", zorder=1)

    for i, (lab, key) in enumerate(rows):
        y = len(rows) - 1 - i
        d = eff[key]
        # Hatched 95% placebo band (grayscale-safe)
        plo, phi = [100 * v for v in d["step_50ms"]["placebo"]["central95"]]
        ax.barh(y + 0.16, phi - plo, left=plo, height=0.25,
                facecolor=BAND_FC, edgecolor=BAND_EC, lw=0.5, hatch="////", zorder=1)

        # SIMD-0525 50-ms step (solid Blue + filled circle)
        est = 100 * d["step_50ms"]["estimate"]
        lo, hi = [100 * v for v in d["step_50ms"]["ci95"]]
        ph = d["step_50ms"]["p_holm"]
        ax.plot([lo, hi], [y + 0.16, y + 0.16], color=BLUE, lw=1.4, ls="-", solid_capstyle="round", zorder=2)
        ax.plot([est], [y + 0.16], marker="o", ms=4.5, mfc=BLUE, mec="white", mew=0.6, ls="none", zorder=3)
        if ph <= 0.05 and not d["step_50ms"]["placebo"]["inside"]:
            ax.text(lo - 0.35, y + 0.16, f"{est:+.2f}*", ha="right", va="center",
                    fontsize=7.2, color=BLUE, fontweight="bold")

        # Alpenglow descriptive step (dashed Vermilion + open diamond)
        a_est = 100 * d["alpenglow"]["estimate"]
        a_lo, a_hi = [100 * v for v in d["alpenglow"]["ci95"]]
        ax.plot([a_lo, a_hi], [y - 0.17, y - 0.17], color=VERM, lw=1.2, ls="--", solid_capstyle="round", zorder=2)
        ax.plot([a_est], [y - 0.17], marker="D", ms=4.1, mfc="white", mec=VERM, mew=1.15, ls="none", zorder=3)

    for y in (0.5, 1.5, 2.5):
        ax.axhline(y, color=GRID, lw=0.7, zorder=0)

    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in rows][::-1])
    ax.set_xlim(-12.5, 11.5)
    ax.set_ylim(-0.55, len(rows) - 0.45)
    ax.set_xlabel("Outcome change (percentage points, 95% CI)")
    ax.xaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(axis="y", length=0)

    h = [
        plt.Line2D([], [], marker="o", ms=4.4, mfc=BLUE, mec="white", color=BLUE, lw=1.4, ls="-", label="SIMD-0525 (per 50 ms)"),
        plt.Line2D([], [], marker="D", ms=4.0, mfc="white", mec=VERM, mew=1.15, color=VERM, lw=1.2, ls="--", label="Alpenglow (descr.)"),
        mpatches.Patch(facecolor=BAND_FC, edgecolor=BAND_EC, lw=0.5, hatch="////", label="Step placebo 95%"),
    ]
    ax.legend(handles=h, loc="lower center", bbox_to_anchor=(0.45, 1.01), ncol=2, frameon=False, handlelength=1.8, columnspacing=0.9)
    fig.tight_layout(pad=0.35)
    fig.savefig(OUT_FIGS / "fig4_slot_time.pdf")
    fig.savefig(OUT_PREVIEW / "fig4_slot_time.png", dpi=300)
    plt.close(fig)
    print("OK fig4_slot_time.pdf")

def render_fig5_replay():
    """Fig. 5: RQ3 Replay on 2,000 early clusters (1,265 SOL cases), zero-anchored 0-100% axis."""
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

    rows = [
        ("R1 random order",   "R1",      "R1 copies"),
        ("R2 FBA, 50 ms",     "R2_w50",  "R2_w50 split"),
        ("R2 FBA, 100 ms",    "R2_w100", "R2_w100 split"),
        ("R2 FBA, 200 ms",    "R2_w200", "R2_w200 split"),
        ("R2 FBA, 400 ms",    "R2_w400", "R2_w400 split"),
        ("R4 MCP, $k=2$",     "R4_k2",   "R4_k2 all"),
        ("R4 MCP, $k=4$",     "R4_k4",   "R4_k4 all"),
        ("R4 MCP, $k=8$",     "R4_k8",   "R4_k8 all"),
    ]

    set_ieee_style()
    fig, ax = plt.subplots(figsize=(3.5, 2.75))
    for i, (lab, rk, sk) in enumerate(rows):
        y = len(rows) - 1 - i
        r_ad = rl[rk]["reduction_adaptive"]
        s_sp = find_sp(sk, rk)["reduction"]
        va, alo, ahi = 100 * r_ad[0], max(0.0, 100 * r_ad[1]), min(100.0, 100 * r_ad[2])
        vs, slo, shi = max(0.0, 100 * s_sp[0]), max(0.0, 100 * s_sp[1]), min(100.0, 100 * s_sp[2])

        ax.plot([va, vs], [y, y], color="#C8C8C8", lw=0.8, ls=":", zorder=1)
        # Real slippage adaptive (solid Blue + filled circle)
        ax.plot([alo, ahi], [y + 0.15, y + 0.15], color=BLUE, lw=1.4, ls="-", solid_capstyle="round", zorder=2)
        ax.plot([va], [y + 0.15], marker="o", ms=4.5, mfc=BLUE, mec="white", mew=0.6, ls="none", zorder=3)
        # Multi-copy spam (dashed Vermilion + open diamond)
        ax.plot([slo, shi], [y - 0.15, y - 0.15], color=VERM, lw=1.2, ls="--", solid_capstyle="round", zorder=2)
        ax.plot([vs], [y - 0.15], marker="D", ms=4.1, mfc="white", mec=VERM, mew=1.15, ls="none", zorder=3)

    for y in (len(rows) - 1.5, len(rows) - 5.5):
        ax.axhline(y, color=GRID, lw=0.8, zorder=0)

    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in rows][::-1])
    ax.set_xlim(-3, 103)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_ylim(-0.6, len(rows) - 0.4)
    ax.set_xlabel("Adaptive victim-loss reduction vs. R0 (%)")
    ax.xaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for sp_name in ("top", "right", "left"):
        ax.spines[sp_name].set_visible(False)
    ax.tick_params(axis="y", length=0)

    h = [
        plt.Line2D([], [], marker="o", ms=4.4, mfc=BLUE, mec="white", color=BLUE, lw=1.4, ls="-", label="Real slippage limits"),
        plt.Line2D([], [], marker="D", ms=4.0, mfc="white", mec=VERM, mew=1.15, color=VERM, lw=1.2, ls="--", label="Multi-copy spam"),
    ]
    ax.legend(handles=h, loc="lower center", bbox_to_anchor=(0.45, 1.01), ncol=2, frameon=False, handlelength=1.8, columnspacing=1.0)
    fig.tight_layout(pad=0.35)
    fig.savefig(OUT_FIGS / "fig5_replay.pdf")
    fig.savefig(OUT_PREVIEW / "fig5_replay.png", dpi=300)
    plt.close(fig)
    print("OK fig5_replay.pdf")

def render_fig6_fingerprint():
    """Fig. 6: RQ4 Wallet recognition on 2,314 pooled clusters (330 unseen attackers), zero-anchored 0-100% axis."""
    ev = ROOT / "validation/evidence/early-sample-20261215/m5_pooled_469189/out"
    S = json.loads((ev / "dualB_std.json").read_text())["protocol_B"]
    Hd = json.loads((ev / "dualB_hard.json").read_text())["protocol_B"]
    rows = [
        ("Hybrid (ours)",            "hybrid"),
        ("GBDT + swap/pool ctx.",    "gbdt_ctx"),
        ("GBDT (32 window feat.)",   "gbdt"),
        ("Static MLP",               "static_mlp"),
        ("Dual (seq. + pool)",       "dual"),
        ("Sequence branch",          "seq"),
        ("Pool branch",              "pool"),
    ]
    set_ieee_style()
    fig, ax = plt.subplots(figsize=(3.5, 2.55))
    for i, (lab, k) in enumerate(rows):
        y = len(rows) - 1 - i
        for res, col, mk, fill, ls, lw, dy, name in (
            (S, BLUE, "o", BLUE, "-", 1.4, 0.15, "Activity-matched (std)"),
            (Hd, VERM, "D", "white", "--", 1.2, -0.15, "Fee-matched (hard)"),
        ):
            v = 100.0 * res[k]["wallet_macro_hit1"]
            lo, hi = [100.0 * c for c in res[k]["ci_wallet_macro_hit1"]]
            ax.plot([lo, hi], [y + dy, y + dy], color=col, lw=lw, ls=ls, solid_capstyle="round", zorder=2)
            ax.plot([v], [y + dy], marker=mk, ms=4.5 if mk == "o" else 4.1, mfc=fill, mec=col,
                    mew=0.6 if mk == "o" else 1.15, ls="none", zorder=3, label=name if i == 0 else None)

    ax.axvline(4.8, color=BLUE, lw=0.8, ls=":", zorder=1)
    ax.axvline(7.5, color=VERM, lw=0.8, ls="-.", zorder=1)
    ax.text(9.0, len(rows) - 0.55, "chance\n(4.8%, 7.5%)", color=MUTED, fontsize=6.8, va="center", linespacing=1.15)

    ax.set_yticks(range(len(rows)))
    ylabels = [r[0] for r in rows][::-1]
    ax.set_yticklabels(ylabels)
    # Bold our proposed model label
    ax.get_yticklabels()[-1].set_fontweight("bold")
    ax.set_xlim(-3, 103)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_ylim(-0.6, len(rows) - 0.4)
    ax.set_xlabel("Wallet-macro hit@1 on 330 unseen attackers (%)")
    ax.xaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(axis="y", length=0)

    h = [
        plt.Line2D([], [], marker="o", ms=4.4, mfc=BLUE, mec="white", color=BLUE, lw=1.4, ls="-", label="Activity-matched (std)"),
        plt.Line2D([], [], marker="D", ms=4.0, mfc="white", mec=VERM, mew=1.15, color=VERM, lw=1.2, ls="--", label="Fee-matched (hard)"),
    ]
    ax.legend(handles=h, loc="lower center", bbox_to_anchor=(0.45, 1.01), ncol=2, frameon=False, handlelength=1.8, columnspacing=0.9)
    fig.tight_layout(pad=0.35)
    fig.savefig(OUT_FIGS / "fig6_fingerprint.pdf")
    fig.savefig(OUT_PREVIEW / "fig6_fingerprint.png", dpi=300)
    plt.close(fig)
    print("OK fig6_fingerprint.pdf")

if __name__ == "__main__":
    render_fig3_bam()
    render_fig4_slot_time()
    render_fig5_replay()
    render_fig6_fingerprint()
    print("ALL 4 ACCESSIBLE IEEE CHARTS RENDERED.")
