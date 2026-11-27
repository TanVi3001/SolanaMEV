"""M4-02 through M4-06 causal estimators and exact paper CSV exporters.

Exports the exact schemas required by todo.docx Section 2:
- did_bam.csv:         rel_epoch,att,lo,hi
- dose_slot.csv:       slot_ms,same,same_lo,same_hi,cross,cross_lo,cross_hi,
                       evasive,evasive_lo,evasive_hi,snipe_first_slot_pct,snipe_lo,snipe_hi
- event_alpenglow.csv: rel_epoch,coef,lo,hi
- leader_heat.csv:     period,leader,rate,bam

Pure-Python implementation (standard library only) so it runs identically on
local workstations and HPC Python 3.12 without external solver dependencies.
"""

from __future__ import annotations

import csv
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

from m4_01_panel import LeaderEpochRow

CAUSAL_VERSION = "m4-causal-v1.0.0"
SLOT_LEVELS = (400, 350, 300, 250, 200)
Z_95 = 1.959963984540054


def _mean(vals: list[float]) -> float:
    return sum(vals) / len(vals)


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (pos - lo) * (sorted_vals[hi] - sorted_vals[lo])


def _cluster_wild_bootstrap_ci(
    cluster_vals: dict[str, list[float]],
    *,
    n_boot: int = 999,
    seed: int = 20261127,
) -> tuple[float, float, float]:
    """Compute point estimate (mean) and Rademacher wild cluster bootstrap 95% CI."""
    all_vals = [v for vs in cluster_vals.values() for v in vs]
    if not all_vals:
        return (0.0, 0.0, 0.0)
    mu = _mean(all_vals)
    clusters = sorted(cluster_vals)
    if len(clusters) < 2:
        return (round(mu, 6), round(mu, 6), round(mu, 6))

    # Cluster-level centered sums for Rademacher wild bootstrap
    n_total = len(all_vals)
    c_resids = [sum(v - mu for v in cluster_vals[c]) for c in clusters]
    rng = random.Random(seed)
    boot_means: list[float] = []
    for _ in range(n_boot):
        delta = sum((1.0 if rng.random() < 0.5 else -1.0) * r for r in c_resids) / n_total
        boot_means.append(mu + delta)
    boot_means.sort()
    return (
        round(mu, 6),
        round(_quantile(boot_means, 0.025), 6),
        round(_quantile(boot_means, 0.975), 6),
    )


# ---------------------------------------------------------------------------
# M4-02: Staggered DiD for BAM (Callaway & Sant'Anna not-yet-treated control)
# ---------------------------------------------------------------------------

def estimate_staggered_did_bam(
    panel: list[LeaderEpochRow],
    *,
    use_retail: bool = False,
    n_boot: int = 999,
    seed: int = 20261127,
) -> list[dict[str, Any]]:
    """Estimate Callaway-Sant'Anna style dynamic ATT(e) using not-yet-treated controls.

    Only rows with verified BAM status (bam_connected is not None) are used;
    unknown BAM rows are excluded rather than treated as controls.
    """
    by_leader_epoch: dict[tuple[str, int], float] = {}
    cohort_by_leader: dict[str, int | None] = {}

    for row in panel:
        if row.bam_connected is None:
            continue
        y = row.y_retail_per_10k if use_retail else row.y_all_per_10k
        if y is None:
            continue
        by_leader_epoch[(row.leader_id, row.epoch)] = y
        cohort_by_leader[row.leader_id] = row.first_bam_epoch

    treated_leaders = {l: g for l, g in cohort_by_leader.items() if g is not None}
    rel_clusters: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))

    # For each treated leader with adoption epoch g, compare (Y_{i,t} - Y_{i,g-1})
    # against mean (Y_{j,t} - Y_{j,g-1}) of not-yet-treated leaders (g_j is None or g_j > t).
    epochs_present = sorted({ep for _, ep in by_leader_epoch})
    for leader_i, g in treated_leaders.items():
        base_epoch = g - 1
        if (leader_i, base_epoch) not in by_leader_epoch:
            continue
        y_i_base = by_leader_epoch[(leader_i, base_epoch)]
        for t in epochs_present:
            if (leader_i, t) not in by_leader_epoch:
                continue
            rel = t - g
            if rel == -1:
                rel_clusters[-1][leader_i].append(0.0)
                continue
            ctrl_diffs: list[float] = []
            for leader_j, g_j in cohort_by_leader.items():
                if g_j is not None and g_j <= max(t, g):
                    continue
                if (leader_j, t) in by_leader_epoch and (leader_j, base_epoch) in by_leader_epoch:
                    ctrl_diffs.append(by_leader_epoch[(leader_j, t)] - by_leader_epoch[(leader_j, base_epoch)])
            if not ctrl_diffs:
                continue
            diff_i = by_leader_epoch[(leader_i, t)] - y_i_base
            did_val = diff_i - _mean(ctrl_diffs)
            rel_clusters[rel][leader_i].append(did_val)

    results: list[dict[str, Any]] = []
    for rel in sorted(rel_clusters):
        if rel == -1:
            results.append({"rel_epoch": -1, "att": 0.0, "lo": 0.0, "hi": 0.0})
        else:
            att, lo, hi = _cluster_wild_bootstrap_ci(rel_clusters[rel], n_boot=n_boot, seed=seed + rel + 100)
            results.append({"rel_epoch": rel, "att": att, "lo": lo, "hi": hi})
    return results


def write_did_bam_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["rel_epoch", "att", "lo", "hi"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in ["rel_epoch", "att", "lo", "hi"]})


# ---------------------------------------------------------------------------
# M4-03: Dose-response across 5 slot-time levels (400/350/300/250/200 ms)
# ---------------------------------------------------------------------------

def estimate_dose_response_slot_time(
    panel: list[LeaderEpochRow],
    *,
    exclude_alpenglow: bool = True,
    n_boot: int = 999,
    seed: int = 20261127,
) -> list[dict[str, Any]]:
    """Estimate cluster-bootstrapped mean rates at each of the 5 slot-time levels."""
    rows_out: list[dict[str, Any]] = []
    for ms in SLOT_LEVELS:
        subset = [
            r for r in panel
            if r.slot_time_ms == ms and (not exclude_alpenglow or r.epoch < 1064)
        ]
        same_c: dict[str, list[float]] = defaultdict(list)
        cross_c: dict[str, list[float]] = defaultdict(list)
        evas_c: dict[str, list[float]] = defaultdict(list)
        snipe_c: dict[str, list[float]] = defaultdict(list)
        for r in subset:
            if r.y_same_per_10k is not None:
                same_c[r.leader_id].append(r.y_same_per_10k)
            if r.y_cross_per_10k is not None:
                cross_c[r.leader_id].append(r.y_cross_per_10k)
            if r.y_evasive_per_10k is not None:
                evas_c[r.leader_id].append(r.y_evasive_per_10k)
            if r.snipe_first_slot_pct is not None:
                snipe_c[r.leader_id].append(r.snipe_first_slot_pct)

        same, same_lo, same_hi = _cluster_wild_bootstrap_ci(same_c, n_boot=n_boot, seed=seed + ms)
        cross, cross_lo, cross_hi = _cluster_wild_bootstrap_ci(cross_c, n_boot=n_boot, seed=seed + ms + 1)
        evas, evas_lo, evas_hi = _cluster_wild_bootstrap_ci(evas_c, n_boot=n_boot, seed=seed + ms + 2)
        snipe, snipe_lo, snipe_hi = _cluster_wild_bootstrap_ci(snipe_c, n_boot=n_boot, seed=seed + ms + 3)

        rows_out.append({
            "slot_ms": ms,
            "same": same, "same_lo": same_lo, "same_hi": same_hi,
            "cross": cross, "cross_lo": cross_lo, "cross_hi": cross_hi,
            "evasive": evas, "evasive_lo": evas_lo, "evasive_hi": evas_hi,
            "snipe_first_slot_pct": snipe, "snipe_lo": snipe_lo, "snipe_hi": snipe_hi,
        })
    return rows_out


def write_dose_slot_csv(rows: list[dict[str, Any]], path: Path) -> None:
    cols = [
        "slot_ms", "same", "same_lo", "same_hi",
        "cross", "cross_lo", "cross_hi",
        "evasive", "evasive_lo", "evasive_hi",
        "snipe_first_slot_pct", "snipe_lo", "snipe_hi",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in cols})


# ---------------------------------------------------------------------------
# M4-04: Alpenglow Event Study (epochs 1056..1072, 200ms only, ref = -1)
# ---------------------------------------------------------------------------

def estimate_alpenglow_event_study(
    panel: list[LeaderEpochRow],
    *,
    event_epoch: int = 1064,
    window_start: int = 1056,
    window_end: int = 1072,
    use_retail: bool = False,
    n_boot: int = 999,
    seed: int = 20261127,
) -> list[dict[str, Any]]:
    """Estimate within-leader event-study coefficients relative to rel_epoch = -1 (e1063).

    Restricts strictly to 200 ms epochs (epoch >= 1053) to prevent slot-time confounding.
    """
    ref_epoch = event_epoch - 1
    by_leader_epoch: dict[tuple[str, int], float] = {}
    for r in panel:
        if r.slot_time_ms != 200:
            continue
        if not (window_start <= r.epoch <= window_end):
            continue
        y = r.y_retail_per_10k if use_retail else r.y_all_per_10k
        if y is not None:
            by_leader_epoch[(r.leader_id, r.epoch)] = y

    leaders = sorted({l for l, _ in by_leader_epoch})
    rel_clusters: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))

    for leader in leaders:
        if (leader, ref_epoch) not in by_leader_epoch:
            continue
        y_ref = by_leader_epoch[(leader, ref_epoch)]
        for ep in range(window_start, window_end + 1):
            if (leader, ep) not in by_leader_epoch:
                continue
            rel = ep - event_epoch
            rel_clusters[rel][leader].append(by_leader_epoch[(leader, ep)] - y_ref)

    out: list[dict[str, Any]] = []
    for ep in range(window_start, window_end + 1):
        rel = ep - event_epoch
        if rel == -1:
            out.append({"rel_epoch": -1, "coef": 0.0, "lo": 0.0, "hi": 0.0})
        elif rel in rel_clusters:
            coef, lo, hi = _cluster_wild_bootstrap_ci(rel_clusters[rel], n_boot=n_boot, seed=seed + ep)
            out.append({"rel_epoch": rel, "coef": coef, "lo": lo, "hi": hi})
    return out


def write_event_alpenglow_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["rel_epoch", "coef", "lo", "hi"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in ["rel_epoch", "coef", "lo", "hi"]})


# ---------------------------------------------------------------------------
# M4-05: Pre-trend, Placebo, and Retail Order-Flow Balance Diagnostics
# ---------------------------------------------------------------------------

def evaluate_pretrend_and_placebo(
    event_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Check whether pre-period (rel_epoch < -1) CIs cover zero and compute max |z|."""
    pre_rows = [r for r in event_rows if r["rel_epoch"] < -1]
    val_key = "att" if (pre_rows and "att" in pre_rows[0]) else "coef"
    z_scores: list[float] = []
    outside_zero = 0
    for r in pre_rows:
        est = float(r[val_key])
        se = max((float(r["hi"]) - float(r["lo"])) / (2.0 * Z_95), 1e-9)
        z_scores.append(abs(est / se))
        if float(r["lo"]) > 0.0 or float(r["hi"]) < 0.0:
            outside_zero += 1
    max_z = max(z_scores) if z_scores else 0.0
    # Two-sided normal p-value approximation for max_z (conservative Bonferroni)
    p_bonf = min(1.0, len(z_scores) * math.erfc(max_z / math.sqrt(2.0))) if z_scores else 1.0
    return {
        "causal_version": CAUSAL_VERSION,
        "pre_periods_tested": len(pre_rows),
        "pre_periods_ci_excluding_zero": outside_zero,
        "max_abs_z": round(max_z, 4),
        "bonferroni_pretrend_p": round(p_bonf, 6),
        "pretrend_pass_alpha_05": outside_zero == 0 and p_bonf >= 0.05,
    }


# ---------------------------------------------------------------------------
# M4-06: Top-12 Anonymized Leader Heatmap (L01..L12 x P1..P6)
# ---------------------------------------------------------------------------

def build_leader_heatmap(
    panel: list[LeaderEpochRow],
    *,
    top_k: int = 12,
    use_retail: bool = False,
) -> list[dict[str, Any]]:
    """Aggregate mean MEV rate for Top-12 stake-ranked anonymized leaders (L01..L12)."""
    stake_by_leader: dict[str, list[int]] = defaultdict(list)
    for r in panel:
        stake_by_leader[r.leader_id].append(r.stake_lamports)
    ranked = sorted(
        stake_by_leader,
        key=lambda l: (-_mean([float(s) for s in stake_by_leader[l]]), l),
    )[:top_k]
    alias_map = {leader: idx + 1 for idx, leader in enumerate(ranked)}

    bucket_rates: dict[tuple[int, int], list[float]] = defaultdict(list)
    bucket_bam: dict[tuple[int, int], list[bool]] = defaultdict(list)
    for r in panel:
        if r.leader_id not in alias_map:
            continue
        leader_num = alias_map[r.leader_id]
        period_num = int(r.period.lstrip("P"))
        y = r.y_retail_per_10k if use_retail else r.y_all_per_10k
        if y is not None:
            bucket_rates[(period_num, leader_num)].append(y)
        if r.bam_connected is not None:
            bucket_bam[(period_num, leader_num)].append(r.bam_connected)

    periods = sorted({int(r.period.lstrip("P")) for r in panel})
    out: list[dict[str, Any]] = []
    for leader_num in range(1, len(ranked) + 1):
        for p in periods:
            rates = bucket_rates.get((p, leader_num), [])
            bams = bucket_bam.get((p, leader_num), [])
            bam_flag = int(sum(bams) >= len(bams) / 2.0) if bams else -1  # -1 = unknown
            out.append({
                "period": p,
                "leader": leader_num,
                "rate": round(_mean(rates), 6) if rates else "",
                "bam": bam_flag,
            })
    return out


def write_leader_heat_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["period", "leader", "rate", "bam"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in ["period", "leader", "rate", "bam"]})
