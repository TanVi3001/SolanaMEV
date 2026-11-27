"""M3-05: Detector Precision / Recall / F1 & Table 3 evaluator.

Evaluates M3-01 / M3-02 detector predictions against adjudicated manual labels
(labels_manual.csv from M3-04), reporting:
- Unweighted & inverse-probability-weighted (IPW) TP / FP / FN / TN
- Precision, Recall, F1 with Wilson 95% confidence intervals
- Sensitivity across 3 treatments of ambiguous / insufficient_evidence labels:
  (1) exclude_uncertain, (2) uncertain_as_negative, (3) uncertain_as_positive
- Breakdowns by stratum / epoch so period-level drift is surfaced explicitly.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

EVALUATOR_VERSION = "m3-05-evaluator-v1.0.0"
Z_95 = 1.959963984540054


@dataclass(frozen=True)
class LabeledExample:
    sample_id: str
    epoch: int
    stratum: str
    sampling_weight: float
    predicted_positive: bool
    adjudicated_label: str  # "positive" | "negative" | "ambiguous" | "insufficient_evidence"


def wilson_ci_95(successes: float, trials: float) -> tuple[float | None, float | None]:
    """Wilson score 95% confidence interval for a binomial proportion."""
    if trials <= 0:
        return (None, None)
    p = successes / trials
    z2 = Z_95 * Z_95
    denom = 1.0 + z2 / trials
    center = (p + z2 / (2.0 * trials)) / denom
    half = (Z_95 * math.sqrt((p * (1.0 - p) + z2 / (4.0 * trials)) / trials)) / denom
    return (round(max(0.0, center - half), 6), round(min(1.0, center + half), 6))


def _binary_metrics(tp: float, fp: float, fn: float, tn: float) -> dict[str, Any]:
    prec = tp / (tp + fp) if (tp + fp) > 0 else None
    rec = tp / (tp + fn) if (tp + fn) > 0 else None
    f1 = (2.0 * prec * rec / (prec + rec)) if (prec is not None and rec is not None and (prec + rec) > 0) else None
    p_lo, p_hi = wilson_ci_95(tp, tp + fp)
    r_lo, r_hi = wilson_ci_95(tp, tp + fn)
    return {
        "TP": round(tp, 4),
        "FP": round(fp, 4),
        "FN": round(fn, 4),
        "TN": round(tn, 4),
        "precision": round(prec, 6) if prec is not None else None,
        "precision_ci95": [p_lo, p_hi],
        "recall": round(rec, 6) if rec is not None else None,
        "recall_ci95": [r_lo, r_hi],
        "f1": round(f1, 6) if f1 is not None else None,
    }


def evaluate_predictions(
    examples: list[LabeledExample],
    *,
    uncertain_policy: str = "exclude_uncertain",
    use_weights: bool = False,
) -> dict[str, Any]:
    """Compute TP/FP/FN/TN, Precision, Recall, F1 under an explicit uncertain-label policy."""
    if uncertain_policy not in ("exclude_uncertain", "uncertain_as_negative", "uncertain_as_positive"):
        raise ValueError(f"unsupported uncertain_policy: {uncertain_policy}")

    tp = fp = fn = tn = 0.0
    uncertain_count = 0
    evaluated_count = 0

    for ex in examples:
        w = float(ex.sampling_weight) if use_weights else 1.0
        lbl = ex.adjudicated_label
        if lbl in ("ambiguous", "insufficient_evidence"):
            uncertain_count += 1
            if uncertain_policy == "exclude_uncertain":
                continue
            truth = (uncertain_policy == "uncertain_as_positive")
        elif lbl == "positive":
            truth = True
        elif lbl == "negative":
            truth = False
        else:
            raise ValueError(f"unknown adjudicated_label: {lbl!r}")

        evaluated_count += 1
        if ex.predicted_positive and truth:
            tp += w
        elif ex.predicted_positive and not truth:
            fp += w
        elif not ex.predicted_positive and truth:
            fn += w
        else:
            tn += w

    return {
        "evaluator_version": EVALUATOR_VERSION,
        "uncertain_policy": uncertain_policy,
        "weighted": use_weights,
        "total_examples": len(examples),
        "evaluated_examples": evaluated_count,
        "uncertain_examples": uncertain_count,
        "coverage": round(evaluated_count / len(examples), 6) if examples else 0.0,
        **_binary_metrics(tp, fp, fn, tn),
    }


def evaluate_table3_suite(examples: list[LabeledExample]) -> dict[str, Any]:
    """Run full Table 3 evaluation: unweighted, IPW weighted, uncertain sensitivity, and by-epoch."""
    by_epoch: dict[int, list[LabeledExample]] = {}
    for ex in examples:
        by_epoch.setdefault(ex.epoch, []).append(ex)

    return {
        "evaluator_version": EVALUATOR_VERSION,
        "primary_unweighted": evaluate_predictions(examples, uncertain_policy="exclude_uncertain", use_weights=False),
        "primary_ipw_weighted": evaluate_predictions(examples, uncertain_policy="exclude_uncertain", use_weights=True),
        "sensitivity_uncertain_as_negative": evaluate_predictions(examples, uncertain_policy="uncertain_as_negative", use_weights=False),
        "sensitivity_uncertain_as_positive": evaluate_predictions(examples, uncertain_policy="uncertain_as_positive", use_weights=False),
        "by_epoch_unweighted": {
            str(ep): evaluate_predictions(rows, uncertain_policy="exclude_uncertain", use_weights=False)
            for ep, rows in sorted(by_epoch.items())
        },
        "caveat": "Recall is only population-representative when negative/unflagged strata are sampled with known sampling_weight.",
    }
