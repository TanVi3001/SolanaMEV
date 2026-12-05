"""M3-04: Stratified manual annotation planner, Cohen's kappa, and adjudication tool.

Implements the todo.docx M3-04 protocol:
- 1,000 unique samples (450 Vĩ-only + 450 Duy-only + 100 shared cross-check
  items = 550 annotations per person, 100 cross-check items explicitly nested
  inside the 1,000 unique samples; configurable).
- Stratifies across detector-flagged candidates AND unflagged swaps so Recall
  can be estimated without circularity.
- Preserves original annotator labels untouched while recording adjudication.
"""

from __future__ import annotations

import csv
import random
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

TOOL_VERSION = "m3-04-annotation-v1.0.0"
VALID_LABELS = ("positive", "negative", "ambiguous", "insufficient_evidence")

CSV_COLUMNS = [
    "sample_id",
    "epoch",
    "slot",
    "frontrun_sig",
    "victim_sig",
    "backrun_sig",
    "pool",
    "base_mint",
    "target_mint",
    "stratum",
    "sampling_weight",
    "detector_flag",
    "assigned_annotators",
    "is_cross_check",
    "annotator_vi_label",
    "annotator_vi_reason",
    "annotator_duy_label",
    "annotator_duy_reason",
    "adjudicated_label",
    "adjudication_note",
]


@dataclass(frozen=True)
class AnnotationItem:
    sample_id: str
    epoch: int
    slot: int
    frontrun_sig: str
    victim_sig: str
    backrun_sig: str
    pool: str
    base_mint: str
    target_mint: str
    stratum: str
    sampling_weight: float
    detector_flag: str  # "flagged_m3_01" | "flagged_m3_02" | "unflagged_negative_pool"
    assigned_annotators: str  # "vi" | "duy" | "vi+duy"
    is_cross_check: bool
    annotator_vi_label: str = ""
    annotator_vi_reason: str = ""
    annotator_duy_label: str = ""
    annotator_duy_reason: str = ""
    adjudicated_label: str = ""
    adjudication_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_stratified_sample(
    strata_pools: dict[str, list[dict[str, Any]]],
    *,
    total_unique: int = 1000,
    cross_check_count: int = 100,
    seed: int = 20261127,
    annotator_mode: str = "dual",
) -> tuple[list[AnnotationItem], dict[str, Any]]:
    """Draw a deterministic stratified sample and assign annotators.

    Modes:
    - ``dual`` (default): 450 Vĩ-only + 450 Duy-only + 100 shared (inter-rater κ).
    - ``solo``: 100% assigned to Vĩ, with ``cross_check_count`` items flagged for
      blind Pass-2 re-annotation (intra-rater κ).

    Each item in `strata_pools[stratum]` must be a dict containing at least
    epoch, slot, victim_sig, base_mint, target_mint, detector_flag (and optional
    frontrun_sig, backrun_sig, pool).
    """
    if annotator_mode not in ("dual", "solo"):
        raise ValueError(f"annotator_mode must be 'dual' or 'solo', got {annotator_mode!r}")
    if cross_check_count > total_unique:
        raise ValueError("cross_check_count cannot exceed total_unique")
    non_empty = {k: list(v) for k, v in strata_pools.items() if v}
    if not non_empty:
        raise ValueError("strata_pools has no non-empty strata")

    rng = random.Random(seed)
    n_strata = len(non_empty)
    base_quota = total_unique // n_strata
    remainder = total_unique % n_strata

    selected_raw: list[tuple[str, float, dict[str, Any]]] = []
    stratum_counts: dict[str, dict[str, Any]] = {}

    for idx, stratum in enumerate(sorted(non_empty)):
        pool = non_empty[stratum]
        pop_size = len(pool)
        quota = min(pop_size, base_quota + (1 if idx < remainder else 0))
        chosen = rng.sample(pool, quota)
        weight = round(pop_size / quota, 6) if quota > 0 else 0.0
        stratum_counts[stratum] = {
            "population_size": pop_size,
            "sampled": quota,
            "sampling_weight": weight,
        }
        for row in chosen:
            selected_raw.append((stratum, weight, row))

    rng.shuffle(selected_raw)
    actual_total = len(selected_raw)
    actual_cross = min(cross_check_count, actual_total)
    remaining = actual_total - actual_cross
    if annotator_mode == "solo":
        vi_only = remaining
        duy_only = 0
    else:
        vi_only = remaining // 2
        duy_only = remaining - vi_only

    items: list[AnnotationItem] = []
    for i, (stratum, weight, row) in enumerate(selected_raw):
        if annotator_mode == "solo":
            if i < actual_cross:
                assigned, is_cross = "vi_recheck", True
            else:
                assigned, is_cross = "vi", False
        else:
            if i < actual_cross:
                assigned, is_cross = "vi+duy", True
            elif i < actual_cross + vi_only:
                assigned, is_cross = "vi", False
            else:
                assigned, is_cross = "duy", False

        items.append(
            AnnotationItem(
                sample_id=f"M304-{i + 1:04d}",
                epoch=int(row.get("epoch", 0)),
                slot=int(row.get("slot", 0)),
                frontrun_sig=str(row.get("frontrun_sig", "")),
                victim_sig=str(row.get("victim_sig", "")),
                backrun_sig=str(row.get("backrun_sig", "")),
                pool=str(row.get("pool") or ""),
                base_mint=str(row.get("base_mint", "")),
                target_mint=str(row.get("target_mint", "")),
                stratum=stratum,
                sampling_weight=weight,
                detector_flag=str(row.get("detector_flag", "unknown")),
                assigned_annotators=assigned,
                is_cross_check=is_cross,
            )
        )

    plan_meta = {
        "tool_version": TOOL_VERSION,
        "seed": seed,
        "annotator_mode": annotator_mode,
        "reliability_metric": (
            "intra_rater_cohens_kappa" if annotator_mode == "solo" else "inter_rater_cohens_kappa"
        ),
        "cross_check_design": (
            "nested_blind_pass2_recheck" if annotator_mode == "solo" else "nested_within_unique_total"
        ),
        "requested_total_unique": total_unique,
        "actual_total_unique": actual_total,
        "cross_check_items": actual_cross,
        "vi_only_items": vi_only,
        "duy_only_items": duy_only,
        "vi_total_workload": (actual_total + actual_cross) if annotator_mode == "solo" else (actual_cross + vi_only),
        "duy_total_workload": 0 if annotator_mode == "solo" else (actual_cross + duy_only),
        "strata": stratum_counts,
    }
    return items, plan_meta


def write_blind_recheck_csv(
    items: list[AnnotationItem],
    path: Path,
    *,
    seed: int = 20261204,
) -> int:
    """Write a shuffled blind Pass-2 CSV for intra-rater reliability (solo mode)."""
    recheck = [it for it in items if it.is_cross_check]
    rng = random.Random(seed)
    rng.shuffle(recheck)
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = [
        "sample_id",
        "epoch",
        "slot",
        "frontrun_sig",
        "victim_sig",
        "backrun_sig",
        "pool",
        "base_mint",
        "target_mint",
        "annotator_vi_pass2_label",
        "annotator_vi_pass2_reason",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=cols)
        writer.writeheader()
        for it in recheck:
            writer.writerow({
                "sample_id": it.sample_id,
                "epoch": it.epoch,
                "slot": it.slot,
                "frontrun_sig": it.frontrun_sig,
                "victim_sig": it.victim_sig,
                "backrun_sig": it.backrun_sig,
                "pool": it.pool,
                "base_mint": it.base_mint,
                "target_mint": it.target_mint,
                "annotator_vi_pass2_label": "",
                "annotator_vi_pass2_reason": "",
            })
    return len(recheck)


def write_labels_csv(items: list[AnnotationItem], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for item in items:
            writer.writerow(item.to_dict())


def compute_cohens_kappa(
    pairs: list[tuple[str, str]],
    labels: tuple[str, ...] = VALID_LABELS,
) -> dict[str, Any]:
    """Compute exact unweighted Cohen's kappa and disagreement breakdown."""
    if not pairs:
        raise ValueError("pairs must be non-empty")
    for a, b in pairs:
        if a not in labels or b not in labels:
            raise ValueError(f"invalid label in pair ({a!r}, {b!r}); allowed={labels}")

    n = len(pairs)
    agree = sum(1 for a, b in pairs if a == b)
    p_o = agree / n

    counts_a = Counter(a for a, _ in pairs)
    counts_b = Counter(b for _, b in pairs)
    p_e = sum((counts_a[lbl] / n) * (counts_b[lbl] / n) for lbl in labels)

    if abs(1.0 - p_e) < 1e-12:
        kappa = 1.0 if abs(p_o - 1.0) < 1e-12 else 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)

    confusion = {
        la: {lb: sum(1 for a, b in pairs if a == la and b == lb) for lb in labels}
        for la in labels
    }

    return {
        "tool_version": TOOL_VERSION,
        "n_pairs": n,
        "n_agree": agree,
        "n_disagree": n - agree,
        "observed_agreement": round(p_o, 6),
        "expected_agreement": round(p_e, 6),
        "cohens_kappa": round(kappa, 6),
        "confusion_matrix": confusion,
    }
