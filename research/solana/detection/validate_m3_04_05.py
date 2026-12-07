#!/usr/bin/env python3
"""Audit M3-04 labels, Pass-2 agreement and weighted M3-05 metrics offline."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

LABELS_4 = ("positive", "negative", "ambiguous", "insufficient_evidence")
LABELS_3 = ("positive", "negative", "ambiguous")
LABELS_2 = ("positive", "negative")
BOOTSTRAP_REPLICATES = 20_000
BOOTSTRAP_SEED = 20261207


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def confusion_and_kappa(pairs: list[tuple[str, str]], categories: tuple[str, ...]) -> dict[str, Any]:
    if not pairs:
        return {"n": 0, "agreement": None, "cohens_kappa": None, "confusion_matrix": {}}
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    a_counts, b_counts = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(a_counts[c] * b_counts[c] for c in categories) / (n * n)
    kappa = 1.0 if expected == 1.0 and observed == 1.0 else (0.0 if expected == 1.0 else (observed - expected) / (1.0 - expected))
    return {
        "n": n,
        "n_agree": sum(a == b for a, b in pairs),
        "n_disagree": sum(a != b for a, b in pairs),
        "observed_agreement": observed,
        "expected_agreement": expected,
        "cohens_kappa": kappa,
        "confusion_matrix": {a: {b: sum(x == a and y == b for x, y in pairs) for b in categories} for a in categories},
    }


def weighted_metrics(rows: list[dict[str, str]]) -> dict[str, Any]:
    tp = fp = fn = tn = 0.0
    unweighted = Counter()
    for row in rows:
        label = row["annotator_vi_label"].strip()
        if label not in LABELS_2:
            continue
        weight = float(row["sampling_weight"])
        predicted = row["detector_flag"].startswith("flagged")
        if predicted and label == "positive":
            tp += weight
            unweighted["TP"] += 1
        elif predicted and label == "negative":
            fp += weight
            unweighted["FP"] += 1
        elif not predicted and label == "positive":
            fn += weight
            unweighted["FN"] += 1
        else:
            tn += weight
            unweighted["TN"] += 1
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else None
    return {
        "weighted_confusion": {"TP": tp, "FP": fp, "FN": fn, "TN": tn},
        "unweighted_confusion": dict(unweighted),
        "decision_n": sum(unweighted.values()),
        "precision_pct": 100 * precision if precision is not None else None,
        "recall_pct": 100 * recall if recall is not None else None,
        "f1_pct": 100 * f1 if f1 is not None else None,
    }


def _quantile(sorted_values: list[float], probability: float) -> float:
    index = (len(sorted_values) - 1) * probability
    lower = int(index)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = index - lower
    return sorted_values[lower] * (1.0 - fraction) + sorted_values[upper] * fraction


def bootstrap_weighted_metrics(rows: list[dict[str, str]], replicates: int = BOOTSTRAP_REPLICATES, seed: int = BOOTSTRAP_SEED) -> dict[str, Any]:
    by_stratum: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        by_stratum.setdefault(row["stratum"], []).append(row)
    rng = random.Random(seed)
    p_values: list[float] = []
    r_values: list[float] = []
    f_values: list[float] = []
    for _ in range(replicates):
        sample: list[dict[str, str]] = []
        for stratum_rows in by_stratum.values():
            sample.extend(stratum_rows[rng.randrange(len(stratum_rows))] for _ in range(len(stratum_rows)))
        metrics = weighted_metrics(sample)
        if metrics["precision_pct"] is not None and metrics["recall_pct"] is not None and metrics["f1_pct"] is not None:
            p_values.append(metrics["precision_pct"])
            r_values.append(metrics["recall_pct"])
            f_values.append(metrics["f1_pct"])

    intervals = {}
    for name, values in (("precision_pct", p_values), ("recall_pct", r_values), ("f1_pct", f_values)):
        ordered = sorted(values)
        intervals[name] = [_quantile(ordered, 0.025), _quantile(ordered, 0.975)]
    return {
        "replicates_requested": replicates,
        "replicates_valid": len(p_values),
        "seed": seed,
        "method": "stratified nonparametric percentile bootstrap; resample with replacement within each original stratum, retaining each stratum's sample size",
        "confidence_level_pct": 95,
        "intervals_pct": intervals,
    }


def m3_04_acceptance_status(second_annotator_n: int, adjudicated_n: int) -> str:
    """Fail closed when the recorded M3-04 source requirements are absent."""
    if second_annotator_n <= 0:
        return "BLOCKED_MISSING_INDEPENDENT_SECOND_ANNOTATOR_LABELS"
    if adjudicated_n <= 0:
        return "BLOCKED_MISSING_DISAGREEMENT_ADJUDICATION_RECORD"
    return "EVIDENCE_PRESENT_REQUIRES_HUMAN_DOD_REVIEW"


def build_report(
    pass1_path: Path,
    pass2_path: Path,
    plan_path: Path | None = None,
    stored_kappa_path: Path | None = None,
) -> dict[str, Any]:
    pass1 = load_csv(pass1_path)
    pass2 = load_csv(pass2_path)
    required1 = {"sample_id", "stratum", "sampling_weight", "detector_flag", "annotator_vi_label", "adjudicated_label"}
    required2 = {"sample_id", "annotator_vi_pass2_label"}
    if not pass1 or not required1.issubset(pass1[0]):
        raise ValueError("Pass-1 CSV schema is missing required columns")
    if not pass2 or not required2.issubset(pass2[0]):
        raise ValueError("Pass-2 CSV schema is missing required columns")
    ids1 = [row["sample_id"].strip() for row in pass1]
    ids2 = [row["sample_id"].strip() for row in pass2]
    if any(not x for x in ids1 + ids2):
        raise ValueError("Blank sample_id found")
    if len(ids1) != len(set(ids1)) or len(ids2) != len(set(ids2)):
        raise ValueError("Duplicate sample_id found")
    if not set(ids2).issubset(set(ids1)):
        raise ValueError("Pass-2 contains sample_ids absent from Pass-1")
    bad1 = sorted({row["annotator_vi_label"].strip() for row in pass1} - set(LABELS_4))
    bad2 = sorted({row["annotator_vi_pass2_label"].strip() for row in pass2} - set(LABELS_4))
    if bad1 or bad2:
        raise ValueError(f"Invalid labels: Pass-1={bad1}, Pass-2={bad2}")
    pass1_by_id = dict(zip(ids1, pass1))
    pairs_all = [(pass1_by_id[sid]["annotator_vi_label"].strip(), row["annotator_vi_pass2_label"].strip()) for sid, row in zip(ids2, pass2)]
    pairs_3 = [(a, b) for a, b in pairs_all if a in LABELS_3 and b in LABELS_3]
    pairs_2 = [(a, b) for a, b in pairs_all if a in LABELS_2 and b in LABELS_2]

    strata = Counter(row["stratum"].strip() for row in pass1)
    second_annotator_n = sum(bool(row.get("annotator_duy_label", "").strip()) for row in pass1)
    adjudicated_n = sum(bool(row["adjudicated_label"].strip()) for row in pass1)
    weights_by_stratum: dict[str, dict[str, Any]] = {}
    for stratum in sorted(strata):
        subset = [row for row in pass1 if row["stratum"].strip() == stratum]
        weights = sorted({float(row["sampling_weight"]) for row in subset})
        weights_by_stratum[stratum] = {"n": len(subset), "unique_weights": weights, "weight_sum": sum(float(row["sampling_weight"]) for row in subset)}
    m3_04_plan = None
    if plan_path and plan_path.exists():
        plan_summary = json.loads(plan_path.read_text(encoding="utf-8"))
        m3_04_plan = plan_summary.get("m3_04_annotation_plan") or plan_summary
        for stratum, observed in weights_by_stratum.items():
            expected = (m3_04_plan.get("strata") or {}).get(stratum)
            if expected and (len(observed["unique_weights"]) != 1 or abs(observed["unique_weights"][0] - float(expected["sampling_weight"])) > 1e-6):
                raise ValueError(f"Sampling weight mismatch for {stratum}")

    disagreements = [
        {"sample_id": sid, "pass1": a, "pass2": b}
        for sid, (a, b) in zip(ids2, pairs_all) if a != b
    ]
    computed = weighted_metrics(pass1)
    bootstrap = bootstrap_weighted_metrics(pass1)
    legacy_kappa_path = stored_kappa_path
    if legacy_kappa_path is None:
        legacy_kappa_path = Path(__file__).resolve().parent / "evidence/m3-04-kappa-summary-20261207.json"
    legacy_kappa_path = legacy_kappa_path.resolve()
    legacy_kappa = json.loads(legacy_kappa_path.read_text(encoding="utf-8")) if legacy_kappa_path.is_file() else None
    reported = {"precision_pct": 73.29, "precision_ci95_pct": [68.45, 78.29], "recall_pct": 100.0, "recall_ci95_pct": [100.0, 100.0], "f1_pct": 84.59, "f1_ci95_pct": [81.27, 87.82]}
    current_p_ci = bootstrap["intervals_pct"]["precision_pct"]
    current_f_ci = bootstrap["intervals_pct"]["f1_pct"]
    return {
        "schema_version": "solanamev.m3_04_05_validation.v1",
        "technical_audit_status": "PASS_WITH_RESEARCH_LIMITATIONS",
        "paper_mapping_eligible_e0_kappa": False,
        "task_acceptance": {
            "m3_04": m3_04_acceptance_status(second_annotator_n, adjudicated_n),
            "m3_05": "PROVISIONAL_METRICS_ONLY_PENDING_INDEPENDENT_OR_ADJUDICATED_REFERENCE_LABELS",
        },
        "m3_04_acceptance_basis": {
            "student_guide": "huong-dan-sinh-vien.md lines 99 and 183: two people independently label the manual sample and compute Cohen's kappa",
            "notion_dod": "M3-04 requires evidence bundle, labels from each annotator, and a record of disagreement handling",
            "independent_second_annotator_labels_nonempty": second_annotator_n,
            "adjudicated_labels_nonempty": adjudicated_n,
            "solo_blind_recheck_satisfies_independent_rater_requirement": False,
        },
        "technical_audit_status": "PASS_WITH_RESEARCH_LIMITATIONS",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "inputs": {
            "pass1_path": pass1_path.as_posix(),
            "pass1_sha256": sha256_file(pass1_path),
            "pass2_path": pass2_path.as_posix(),
            "pass2_sha256": sha256_file(pass2_path),
            "pass1_n": len(pass1),
            "pass2_n": len(pass2),
        },
        "integrity": {
            "pass1_unique_ids": len(set(ids1)),
            "pass2_unique_ids": len(set(ids2)),
            "pass2_all_ids_subset_of_pass1": set(ids2).issubset(set(ids1)),
            "pass1_blank_labels": sum(not row["annotator_vi_label"].strip() for row in pass1),
            "pass2_blank_labels": sum(not row["annotator_vi_pass2_label"].strip() for row in pass2),
            "invalid_labels": {"pass1": bad1, "pass2": bad2},
            "pass1_adjudicated_label_nonempty": adjudicated_n,
            "pass1_second_annotator_label_nonempty": second_annotator_n,
            "pass1_strata_counts": dict(strata),
            "pass1_weights_by_stratum": weights_by_stratum,
            "sampling_plan_summary_available": m3_04_plan is not None,
            "sampling_plan_summary": m3_04_plan,
        },
        "pass1_vs_blind_pass2": {
            "reviewer_design": "same annotator, blind recheck; intra-rater only, not two independent reviewers",
            "four_class": confusion_and_kappa(pairs_all, LABELS_4),
            "three_class_excluding_insufficient_evidence": confusion_and_kappa(pairs_3, LABELS_3),
            "binary_positive_negative_only_where_both_passes_are_definitive": confusion_and_kappa(pairs_2, LABELS_2),
            "disagreement_cases": disagreements,
            "stored_kappa_summary_path": legacy_kappa_path.as_posix() if legacy_kappa else None,
            "stored_kappa_summary_matches": bool(legacy_kappa and legacy_kappa.get("four_class_kappa", {}).get("n_disagree") == len(disagreements) and abs(float(legacy_kappa.get("three_class_kappa_pos_neg_amb", -1)) - confusion_and_kappa(pairs_3, LABELS_3)["cohens_kappa"]) < 1e-6),
        },
        "m3_05_ht_weighted_pass1_metrics": {
            "label_field": "annotator_vi_label (single-rater Pass 1); adjudicated_label is blank for all 1,000 rows",
            "uncertain_policy": "exclude ambiguous and insufficient_evidence from primary decision metrics",
            "metrics": computed,
            "bootstrap_95pct": bootstrap,
            "previously_reported": reported,
            "comparison": {
                "precision_point_matches_rounded": round(computed["precision_pct"], 2) == reported["precision_pct"],
                "recall_point_matches": round(computed["recall_pct"], 2) == reported["recall_pct"],
                "f1_point_matches_rounded": round(computed["f1_pct"], 2) == reported["f1_pct"],
                "precision_ci_exact_match_to_two_decimals": [round(x, 2) for x in current_p_ci] == reported["precision_ci95_pct"],
                "f1_ci_exact_match_to_two_decimals": [round(x, 2) for x in current_f_ci] == reported["f1_ci95_pct"],
                "difference_note": "Point estimates reproduce. The newly implemented, seeded, stratified percentile bootstrap does not exactly reproduce the previously recorded CI endpoints; the earlier bootstrap algorithm/seed is not present in the checked-in evaluator, which currently reports Wilson intervals.",
            },
            "paper_mapping_eligible": False,
            "mapping_blocker": "These are Pass-1 single-rater metrics for the flagged M3-02 W=4 frame. They do not validate a distinct final W=8+Graph method or replace independent/adjudicated labels.",
        },
        "limitations": [
            "Pass-2 is a same-rater blinded recheck; kappa is intra-rater, not inter-rater.",
            "All 1,000 adjudicated_label fields are blank; evaluation uses annotator_vi_label only.",
            "The student guide and M3-04 task page require independent annotator labels and disagreement handling; no second independent annotator's label or adjudication record is present, so M3-04 acceptance is blocked.",
            "The observed 100% recall has zero sampled false negatives; it is not proof of population recall=100%.",
            "The 1,000-row sample is stratified and weighted; results are specific to the two recorded sampling strata and label policy.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pass1-csv", type=Path, required=True)
    parser.add_argument("--pass2-csv", type=Path, required=True)
    parser.add_argument("--m3-summary", type=Path, default=None)
    parser.add_argument("--stored-kappa-summary", type=Path, default=None)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap-replicates", type=int, default=BOOTSTRAP_REPLICATES)
    parser.add_argument("--bootstrap-seed", type=int, default=BOOTSTRAP_SEED)
    args = parser.parse_args()
    report = build_report(args.pass1_csv, args.pass2_csv, args.m3_summary, args.stored_kappa_summary)
    if args.bootstrap_replicates != BOOTSTRAP_REPLICATES or args.bootstrap_seed != BOOTSTRAP_SEED:
        pass1 = load_csv(args.pass1_csv)
        report["m3_05_ht_weighted_pass1_metrics"]["bootstrap_95pct"] = bootstrap_weighted_metrics(pass1, args.bootstrap_replicates, args.bootstrap_seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    args.output.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    args.output.with_name(args.output.name + ".sha256").write_text(f"{digest}  {args.output.name}\n", encoding="utf-8")
    print(json.dumps({"status": report["technical_audit_status"], "pass1": report["inputs"]["pass1_n"], "pass2": report["inputs"]["pass2_n"], "kappa_4class": report["pass1_vs_blind_pass2"]["four_class"]["cohens_kappa"], "kappa_3class": report["pass1_vs_blind_pass2"]["three_class_excluding_insufficient_evidence"]["cohens_kappa"], "kappa_binary": report["pass1_vs_blind_pass2"]["binary_positive_negative_only_where_both_passes_are_definitive"]["cohens_kappa"], "weighted_precision_pct": report["m3_05_ht_weighted_pass1_metrics"]["metrics"]["precision_pct"], "weighted_recall_pct": report["m3_05_ht_weighted_pass1_metrics"]["metrics"]["recall_pct"], "weighted_f1_pct": report["m3_05_ht_weighted_pass1_metrics"]["metrics"]["f1_pct"], "output": args.output.as_posix(), "sha256": digest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
