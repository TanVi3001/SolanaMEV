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
import datetime as dt
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

from m4_01_panel import LeaderEpochRow

CAUSAL_VERSION = "m4-causal-v1.1.0"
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
) -> tuple[float | None, float | None, float | None]:
    """Compute point estimate (mean) and Rademacher wild cluster bootstrap 95% CI."""
    all_vals = [v for vs in cluster_vals.values() for v in vs]
    if not all_vals:
        return (None, None, None)
    mu = _mean(all_vals)
    clusters = sorted(cluster_vals)
    if len(clusters) < 2:
        return (round(mu, 6), None, None)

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
    """Legacy descriptive means by slot regime, not the paper's adjusted dose model.

    The paper estimand requires wall-clock controls and calendar fixed effects;
    use :func:`estimate_wall_clock_dose_response` for that design. This legacy
    exporter remains for compatibility with existing artifacts.
    """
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

        if not snipe_c or not any(v != 0 for values in snipe_c.values() for v in values):
            snipe, snipe_lo, snipe_hi = None, None, None

        rows_out.append({
            "slot_ms": ms,
            "same": same, "same_lo": same_lo, "same_hi": same_hi,
            "cross": cross, "cross_lo": cross_lo, "cross_hi": cross_hi,
            "evasive": evas, "evasive_lo": evas_lo, "evasive_hi": evas_hi,
            "snipe_first_slot_pct": snipe, "snipe_lo": snipe_lo, "snipe_hi": snipe_hi,
        })
    return rows_out


def _solve_linear_system(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Small dense Gauss-Jordan solver used by the standard-library OLS path."""
    n = len(vector)
    aug = [list(matrix[i]) + [vector[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) < 1e-10:
            raise ValueError("singular design matrix")
        aug[col], aug[pivot] = aug[pivot], aug[col]
        scale = aug[col][col]
        aug[col] = [v / scale for v in aug[col]]
        for row in range(n):
            if row == col:
                continue
            factor = aug[row][col]
            if factor:
                aug[row] = [a - factor * b for a, b in zip(aug[row], aug[col])]
    return [aug[i][-1] for i in range(n)]


def _ols_fit(x_rows: list[list[float]], y_values: list[float]) -> tuple[list[float], list[float], list[float]]:
    p = len(x_rows[0])
    xtx = [[sum(row[i] * row[j] for row in x_rows) for j in range(p)] for i in range(p)]
    xty = [sum(row[i] * y for row, y in zip(x_rows, y_values)) for i in range(p)]
    beta = _solve_linear_system(xtx, xty)
    fitted = [sum(a * b for a, b in zip(row, beta)) for row in x_rows]
    return beta, fitted, [y - fit for y, fit in zip(y_values, fitted)]


def estimate_wall_clock_dose_response(
    rows: list[dict[str, Any]],
    *,
    n_boot: int = 999,
    seed: int = 20261207,
) -> dict[str, Any]:
    """Estimate per-50ms slot-time effects with wall-clock controls and validator FE.

    Required input rows are hourly validator panels with ``timestamp_unix``,
    ``validator_id``, ``slot_ms``, ``log_volume_per_hour``,
    ``sol_volatility_per_hour`` and outcome columns ``same_per_10k``,
    ``cross_per_10k``, ``snipe_first_slot_pct``, ``tip_share_pct``. The dose is
    (400-slot_ms)/50. Confidence intervals use a Rademacher wild cluster
    bootstrap at validator level. Snipe/tip outcomes that are missing or all
    zero are explicitly UNMEASURED.
    """
    required = {
        "timestamp_unix", "validator_id", "slot_ms",
        "log_volume_per_hour", "sol_volatility_per_hour",
    }
    missing = sorted(required - set(rows[0])) if rows else sorted(required)
    if missing:
        return {"status": "UNMEASURED", "reason": f"missing required hourly panel fields: {missing}"}
    if n_boot < 19:
        raise ValueError("n_boot must be at least 19 for a percentile interval")

    parsed: list[dict[str, Any]] = []
    for row in rows:
        try:
            slot_ms = int(row["slot_ms"])
            if slot_ms not in SLOT_LEVELS:
                raise ValueError(f"unsupported slot_ms={slot_ms}")
            stamp = dt.datetime.fromtimestamp(float(row["timestamp_unix"]), tz=dt.timezone.utc)
            item = dict(row)
            item["slot_step"] = (400 - slot_ms) / 50.0
            item["hour_of_day"] = stamp.hour
            item["day_of_week"] = stamp.weekday()
            parsed.append(item)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            return {"status": "UNMEASURED", "reason": f"invalid hourly panel row: {exc}"}

    hour_levels = sorted({r["hour_of_day"] for r in parsed})
    weekday_levels = sorted({r["day_of_week"] for r in parsed})
    clusters = sorted({str(r["validator_id"]) for r in parsed})
    if len(clusters) < 2:
        return {"status": "UNMEASURED", "reason": "fewer than two validator clusters"}

    outcomes: dict[str, Any] = {}
    for outcome in ("same_per_10k", "cross_per_10k", "snipe_first_slot_pct", "tip_share_pct"):
        outcome_rows = [r for r in parsed if r.get(outcome) is not None]
        if not outcome_rows:
            outcomes[outcome] = {"status": "UNMEASURED", "reason": "outcome column is absent or entirely missing"}
            continue
        y = [float(r[outcome]) for r in outcome_rows]
        if outcome in ("snipe_first_slot_pct", "tip_share_pct") and not any(v != 0 for v in y):
            outcomes[outcome] = {"status": "UNMEASURED", "reason": "outcome is all zero; this is not evidence of a zero effect"}
            continue
        local_hours = sorted({r["hour_of_day"] for r in outcome_rows})
        local_weekdays = sorted({r["day_of_week"] for r in outcome_rows})
        x_rows: list[list[float]] = []
        for r in outcome_rows:
            x = [1.0, float(r["slot_step"]), float(r["log_volume_per_hour"]), float(r["sol_volatility_per_hour"])]
            x.extend(1.0 if r["hour_of_day"] == level else 0.0 for level in local_hours[1:])
            x.extend(1.0 if r["day_of_week"] == level else 0.0 for level in local_weekdays[1:])
            x_rows.append(x)
        local_clusters = sorted({str(r["validator_id"]) for r in outcome_rows})
        if len(local_clusters) < 2:
            outcomes[outcome] = {"status": "UNMEASURED", "reason": "fewer than two validator clusters with this outcome"}
            continue
        try:
            beta, fitted, residuals = _ols_fit(x_rows, y)
        except ValueError as exc:
            outcomes[outcome] = {"status": "UNMEASURED", "reason": str(exc)}
            continue
        cluster_rows: dict[str, list[int]] = defaultdict(list)
        for idx, row in enumerate(outcome_rows):
            cluster_rows[str(row["validator_id"])].append(idx)
        rng = random.Random(seed + sum(ord(c) for c in outcome))
        boot_betas: list[float] = []
        for _ in range(n_boot):
            signs = {cluster: (1.0 if rng.random() < 0.5 else -1.0) for cluster in local_clusters}
            y_star = [
                fitted[i] + signs[str(outcome_rows[i]["validator_id"])] * residuals[i]
                for i in range(len(y))
            ]
            try:
                boot_betas.append(_ols_fit(x_rows, y_star)[0][1])
            except ValueError:
                continue
        if len(boot_betas) < max(19, n_boot // 2):
            outcomes[outcome] = {"status": "UNMEASURED", "reason": "wild bootstrap had too few valid draws"}
            continue
        boot_betas.sort()
        outcomes[outcome] = {
            "status": "ESTIMATED",
            "estimate_per_50ms": round(beta[1], 6),
            "ci95": [round(_quantile(boot_betas, 0.025), 6), round(_quantile(boot_betas, 0.975), 6)],
            "n_rows": len(outcome_rows),
            "validator_clusters": len(local_clusters),
        }
    return {
        "status": "ESTIMATED_WITH_UNMEASURED_OUTCOMES" if any(v["status"] == "UNMEASURED" for v in outcomes.values()) else "ESTIMATED",
        "dose_definition": "one unit = a 50ms reduction from 400ms",
        "controls": ["log_volume_per_hour", "sol_volatility_per_hour"],
        "fixed_effects": ["UTC hour of day", "UTC day of week"],
        "cluster": "validator_id; Rademacher wild cluster bootstrap",
        "outcomes": outcomes,
    }


def compute_within_epoch_flow_balance(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare BAM and non-BAM flow within epoch using swap density and mix TVD.

    Each input row represents a validator-epoch and must carry retail swap
    count per produced slot plus token/pool count maps. The function reports
    per-epoch values; it never treats a different-epoch comparison as balance.
    """
    required = {"epoch", "bam_connected", "retail_swaps_per_slot", "token_counts", "pool_counts"}
    if not rows:
        return {"status": "UNMEASURED", "reason": "no validator-epoch rows supplied"}
    missing = sorted(required - set(rows[0]))
    if missing:
        return {"status": "UNMEASURED", "reason": f"missing same-epoch flow fields: {missing}"}

    def tvd(left: dict[str, float], right: dict[str, float]) -> float | None:
        lsum, rsum = sum(left.values()), sum(right.values())
        if lsum <= 0 or rsum <= 0:
            return None
        keys = set(left) | set(right)
        return 50.0 * sum(abs(left.get(k, 0.0) / lsum - right.get(k, 0.0) / rsum) for k in keys)

    by_epoch: dict[int, dict[bool, list[dict[str, Any]]]] = defaultdict(lambda: {True: [], False: []})
    for row in rows:
        if row.get("bam_connected") is None:
            continue
        by_epoch[int(row["epoch"])][bool(row["bam_connected"])].append(row)
    epoch_results = []
    for epoch, groups in sorted(by_epoch.items()):
        treated, control = groups[True], groups[False]
        if not treated or not control:
            continue
        t_mean = _mean([float(r["retail_swaps_per_slot"]) for r in treated])
        c_mean = _mean([float(r["retail_swaps_per_slot"]) for r in control])
        token_t: dict[str, float] = defaultdict(float)
        token_c: dict[str, float] = defaultdict(float)
        pool_t: dict[str, float] = defaultdict(float)
        pool_c: dict[str, float] = defaultdict(float)
        for row in treated:
            for key, value in row["token_counts"].items():
                token_t[str(key)] += float(value)
            for key, value in row["pool_counts"].items():
                pool_t[str(key)] += float(value)
        for row in control:
            for key, value in row["token_counts"].items():
                token_c[str(key)] += float(value)
            for key, value in row["pool_counts"].items():
                pool_c[str(key)] += float(value)
        epoch_results.append({
            "epoch": epoch,
            "bam_n": len(treated),
            "control_n": len(control),
            "retail_swaps_per_slot_difference_pct": (100.0 * (t_mean - c_mean) / c_mean) if c_mean else None,
            "token_mix_tvd_pct": tvd(token_t, token_c),
            "pool_mix_tvd_pct": tvd(pool_t, pool_c),
        })
    if not epoch_results:
        return {"status": "UNMEASURED", "reason": "no epoch contains both known BAM and non-BAM leaders"}
    valid_token = [r["token_mix_tvd_pct"] for r in epoch_results if r["token_mix_tvd_pct"] is not None]
    valid_pool = [r["pool_mix_tvd_pct"] for r in epoch_results if r["pool_mix_tvd_pct"] is not None]
    valid_retail = [abs(r["retail_swaps_per_slot_difference_pct"]) for r in epoch_results if r["retail_swaps_per_slot_difference_pct"] is not None]
    return {
        "status": "ESTIMATED" if len(valid_token) == len(epoch_results) and len(valid_pool) == len(epoch_results) else "PARTIAL",
        "epochs": epoch_results,
        "mean_abs_retail_swaps_per_slot_difference_pct": round(_mean(valid_retail), 6) if valid_retail else None,
        "mean_token_mix_tvd_pct": round(_mean(valid_token), 6) if valid_token else None,
        "mean_pool_mix_tvd_pct": round(_mean(valid_pool), 6) if valid_pool else None,
    }


def audit_relative_magnitude_inputs(
    event_rows: list[dict[str, Any]], covariance: list[list[float]] | None,
) -> dict[str, Any]:
    """Fail closed unless event-study covariance needed by RR bounds is present."""
    if not event_rows:
        return {"status": "UNMEASURED", "reason": "event-study coefficient rows are absent"}
    if covariance is None:
        return {"status": "UNMEASURED", "reason": "validator-cluster event-study covariance matrix is absent; marginal confidence intervals are insufficient"}
    n = len(event_rows)
    if len(covariance) != n or any(len(row) != n for row in covariance):
        return {"status": "INVALID_INPUT", "reason": f"covariance must be {n}x{n} for the supplied event coefficients"}
    for i in range(n):
        for j in range(n):
            value = float(covariance[i][j])
            if not math.isfinite(value) or (i == j and value < 0):
                return {"status": "INVALID_INPUT", "reason": "covariance entries must be finite with nonnegative diagonal"}
            if abs(value - float(covariance[j][i])) > 1e-9:
                return {"status": "INVALID_INPUT", "reason": "covariance matrix must be symmetric"}
    return {"status": "INPUTS_AVAILABLE", "reason": "covariance shape and symmetry validated; RR optimization still requires a specified constraint variant"}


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
