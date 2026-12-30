"""M5-02..M5-05 (J4): Evaluation, OOD split guard, and Wilcoxon+Holm statistics.

Implements the todo.docx Table 4 evaluation protocol:
- 3 models x 4 splits (in-dist, before/after upgrade OOD, leave-one-pattern-out,
  multi-wallet OOD) x 5 seeds
- Parameter budget guard (< 20M parameters for MIG 1g.18gb)
- AUPRC, Macro-F1, Recall with 95% CI across 5 seeds
- Wilcoxon signed-rank test + Holm-Bonferroni multiple-comparison correction
- Ablation registry: full, no_tip_edge, no_fund_edge, sequence_only.
"""

from __future__ import annotations

import math
from typing import Any

HARNESS_VERSION = "m5-j4-harness-v1.0.0"
MAX_PARAM_BUDGET = 20_000_000
DEFAULT_SEEDS = (42, 102, 202, 302, 402)
OOD_SPLITS = (
    "in_distribution_temporal",
    "ood_before_after_protocol_upgrade",
    "ood_leave_one_pattern_out",
    "ood_multi_wallet_evasive",
)
ABLATIONS = ("full", "no_tip_edge", "no_fund_edge", "sequence_only")


def assert_param_budget(param_count: int) -> None:
    if param_count >= MAX_PARAM_BUDGET:
        raise ValueError(f"model exceeds <20M MIG parameter budget: {param_count:,}")


def assert_temporal_split_no_leakage(train_max_slot: int, test_min_slot: int) -> None:
    if train_max_slot >= test_min_slot:
        raise ValueError(
            f"temporal leakage detected: train_max_slot={train_max_slot} >= test_min_slot={test_min_slot}"
        )


def compute_auprc(y_true: list[int], y_score: list[float]) -> float:
    """Exact step-wise Average Precision (AUPRC)."""
    if len(y_true) != len(y_score) or not y_true:
        raise ValueError("y_true and y_score must be non-empty and equal length")
    total_pos = sum(1 for y in y_true if y == 1)
    if total_pos == 0:
        return 0.0
    pairs = sorted(zip(y_score, y_true), key=lambda x: -x[0])
    tp = 0
    ap = 0.0
    for rank, (_, y) in enumerate(pairs, start=1):
        if y == 1:
            tp += 1
            ap += tp / rank
    return round(ap / total_pos, 6)


def compute_macro_f1_and_recall(y_true: list[int], y_pred: list[int]) -> dict[str, float]:
    tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)
    tn = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 0)

    def _f1(a: int, b: int, c: int) -> float:
        denom = 2 * a + b + c
        return (2.0 * a / denom) if denom > 0 else 0.0

    f1_pos = _f1(tp, fp, fn)
    f1_neg = _f1(tn, fn, fp)
    recall_pos = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    return {
        "macro_f1": round(0.5 * (f1_pos + f1_neg), 6),
        "recall_pos": round(recall_pos, 6),
        "f1_pos": round(f1_pos, 6),
    }


def mean_and_ci95(values: list[float]) -> dict[str, float]:
    n = len(values)
    if n == 0:
        raise ValueError("values must be non-empty")
    mu = sum(values) / n
    if n == 1:
        return {"mean": round(mu, 6), "lo": round(mu, 6), "hi": round(mu, 6)}
    var = sum((v - mu) ** 2 for v in values) / (n - 1)
    se = math.sqrt(var / n)
    # t_{0.975, df=4} = 2.7764 for 5 seeds; general fallback 1.96
    t_crit = 2.776445 if n == 5 else 1.959964
    return {
        "mean": round(mu, 6),
        "lo": round(mu - t_crit * se, 6),
        "hi": round(mu + t_crit * se, 6),
    }


def wilcoxon_signed_rank_exact_two_sided(x: list[float], y: list[float]) -> float:
    """Exact two-sided Wilcoxon signed-rank p-value for small paired samples (e.g. n=5 seeds)."""
    diffs = [a - b for a, b in zip(x, y) if abs(a - b) > 1e-12]
    n = len(diffs)
    if n == 0:
        return 1.0
    # Rank by absolute value (average ties)
    abs_sorted = sorted((abs(d), idx) for idx, d in enumerate(diffs))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(abs_sorted[j + 1][0] - abs_sorted[i][0]) < 1e-12:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[abs_sorted[k][1]] = avg_rank
        i = j + 1

    w_pos = sum(r for d, r in zip(diffs, ranks) if d > 0)
    w_neg = sum(r for d, r in zip(diffs, ranks) if d < 0)
    w_obs = min(w_pos, w_neg)

    # Exact enumeration over 2^n sign assignments (fast for n <= 16)
    extreme = 0
    total = 1 << n
    for mask in range(total):
        s_pos = sum(ranks[bit] for bit in range(n) if (mask >> bit) & 1)
        s_neg = sum(ranks) - s_pos
        if min(s_pos, s_neg) <= w_obs + 1e-12:
            extreme += 1
    return round(min(1.0, extreme / total), 6)


def holm_bonferroni(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values."""
    m = len(p_values)
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        val = min(1.0, p * (m - rank))
        running_max = max(running_max, val)
        adjusted[orig_idx] = round(running_max, 6)
    return adjusted
