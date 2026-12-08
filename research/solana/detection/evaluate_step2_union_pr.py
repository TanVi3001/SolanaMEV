#!/usr/bin/env python3
"""Fail-closed evaluator for Union, Heimbach, IMC, and Ours Table 3 P/R metrics.

Joins human-labeled blind candidate rows (plus private stratum map) and a
probability-sampled human-labeled unflagged frame, computes IPW-weighted
Precision/Recall/F1 via `m3_05_evaluate:evaluate_table3_suite`, and emits ready
JSONL lines for `e1_heim_p/r`, `e1_imc_p/r`, `e1_union_p/r`, and `e1_ours_p/r`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

DETECTION_DIR = Path(__file__).resolve().parent
if str(DETECTION_DIR) not in sys.path:
    sys.path.insert(0, str(DETECTION_DIR))

from m3_05_evaluate import LabeledExample, evaluate_table3_suite  # noqa: E402

TOOL_VERSION = "step2-union-pr-eval-v1.0.0"
VALID_LABELS = frozenset({"positive", "negative", "ambiguous", "insufficient_evidence"})
DETECTORS = ("ours", "heimbach", "imc", "union")


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def evaluate_from_files(
    labeled_candidates_csv: Path,
    private_map_json: Path,
    labeled_unflagged_csv: Path,
    *,
    adjudication_note: str = "",
) -> dict[str, Any]:
    cand_rows = _read_csv(labeled_candidates_csv)
    unfl_rows = _read_csv(labeled_unflagged_csv)
    pmap_list = json.loads(private_map_json.read_text(encoding="utf-8"))
    if not cand_rows:
        raise ValueError("labeled candidates CSV is empty")
    if not unfl_rows:
        raise ValueError("labeled unflagged CSV is empty")

    stratum_by_id = {str(item["sample_id"]): str(item["stratum"]) for item in pmap_list}
    if len(stratum_by_id) != len(cand_rows):
        raise ValueError(
            f"candidate row count ({len(cand_rows)}) does not match private map ({len(stratum_by_id)})"
        )

    examples_by_detector: dict[str, list[LabeledExample]] = {d: [] for d in DETECTORS}

    for idx, row in enumerate(cand_rows):
        sid = str(row.get("sample_id") or "").strip()
        if sid not in stratum_by_id:
            raise ValueError(f"sample_id {sid!r} missing from private map")
        lbl = str(row.get("label") or "").strip().lower()
        if lbl not in VALID_LABELS:
            raise ValueError(f"candidate row {idx} (sample_id={sid}) has invalid or blank label: {lbl!r}")
        stratum = stratum_by_id[sid]
        members = set(stratum.split("+"))
        epoch = int(row["epoch"])
        weight = float(row["sampling_weight"])
        for det in DETECTORS:
            pred = True if det == "union" else (det in members)
            examples_by_detector[det].append(
                LabeledExample(
                    sample_id=sid,
                    epoch=epoch,
                    stratum=stratum,
                    sampling_weight=weight,
                    predicted_positive=pred,
                    adjudicated_label=lbl,
                )
            )

    for idx, row in enumerate(unfl_rows):
        lbl = str(row.get("label") or "").strip().lower()
        if lbl not in VALID_LABELS:
            raise ValueError(f"unflagged row {idx} has invalid or blank label: {lbl!r}")
        epoch = int(row["epoch"])
        weight = float(row["sampling_weight"])
        sid = f"unflagged_{idx}_{str(row.get('victim_sig') or '')[:12]}"
        for det in DETECTORS:
            examples_by_detector[det].append(
                LabeledExample(
                    sample_id=sid,
                    epoch=epoch,
                    stratum="unflagged",
                    sampling_weight=weight,
                    predicted_positive=False,
                    adjudicated_label=lbl,
                )
            )

    suites = {det: evaluate_table3_suite(examples_by_detector[det]) for det in DETECTORS}
    paper_keys: dict[str, str] = {}
    key_prefix = {"ours": "e1_ours", "heimbach": "e1_heim", "imc": "e1_imc", "union": "e1_union"}
    for det, pref in key_prefix.items():
        ipw = suites[det]["primary_ipw_weighted"]
        if ipw["precision"] is not None:
            paper_keys[f"{pref}_p"] = f"{ipw['precision'] * 100.0:.1f}"
        if ipw["recall"] is not None:
            paper_keys[f"{pref}_r"] = f"{ipw['recall'] * 100.0:.1f}"

    return {
        "schema_version": "solanamev.step2_union_pr.v1",
        "tool_version": TOOL_VERSION,
        "adjudication_note": adjudication_note,
        "inputs": {
            "labeled_candidates_csv": labeled_candidates_csv.as_posix(),
            "labeled_candidates_sha256": _sha256_file(labeled_candidates_csv),
            "private_map_json": private_map_json.as_posix(),
            "private_map_sha256": _sha256_file(private_map_json),
            "labeled_unflagged_csv": labeled_unflagged_csv.as_posix(),
            "labeled_unflagged_sha256": _sha256_file(labeled_unflagged_csv),
        },
        "suites": suites,
        "paper_keys_pct": paper_keys,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--labeled-candidates-csv", required=True, type=Path)
    p.add_argument("--private-map-json", required=True, type=Path)
    p.add_argument("--labeled-unflagged-csv", required=True, type=Path)
    p.add_argument("--output-dir", required=True, type=Path)
    p.add_argument("--adjudication-note", default="")
    args = p.parse_args(argv)

    report = evaluate_from_files(
        args.labeled_candidates_csv,
        args.private_map_json,
        args.labeled_unflagged_csv,
        adjudication_note=args.adjudication_note,
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.output_dir / "step2_union_pr_report.json"
    raw = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    out_path.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    out_path.with_name(out_path.name + ".sha256").write_text(f"{sha}  {out_path.name}\n", encoding="ascii")
    print(json.dumps({"status": "COMPLETE", "paper_keys_pct": report["paper_keys_pct"], "report": out_path.as_posix()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
