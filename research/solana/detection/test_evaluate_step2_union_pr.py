#!/usr/bin/env python3
"""Unit tests for fail-closed Step 2 Union/Baseline P/R evaluator."""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

DETECTION_DIR = Path(__file__).resolve().parent
if str(DETECTION_DIR) not in sys.path:
    sys.path.insert(0, str(DETECTION_DIR))

from evaluate_step2_union_pr import evaluate_from_files  # noqa: E402


class TestEvaluateStep2UnionPR(unittest.TestCase):
    def _write_csv(self, path: Path, cols: list[str], rows: list[dict[str, str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    def test_rejects_blank_label_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cand = td / "cand.csv"
            unfl = td / "unfl.csv"
            pmap = td / "pmap.json"
            self._write_csv(cand, ["sample_id", "epoch", "sampling_weight", "label"], [
                {"sample_id": "s1", "epoch": "741", "sampling_weight": "10.0", "label": ""},
            ])
            self._write_csv(unfl, ["epoch", "victim_sig", "sampling_weight", "label"], [
                {"epoch": "741", "victim_sig": "v1", "sampling_weight": "100.0", "label": "negative"},
            ])
            pmap.write_text(json.dumps([{"sample_id": "s1", "stratum": "ours"}]), encoding="utf-8")
            with self.assertRaises(ValueError):
                evaluate_from_files(cand, pmap, unfl)

    def test_computes_ipw_precision_and_recall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cand = td / "cand.csv"
            unfl = td / "unfl.csv"
            pmap = td / "pmap.json"
            # ours+heimbach TP=10, ours-only FP=10, unflagged FN=5, unflagged TN=95
            self._write_csv(cand, ["sample_id", "epoch", "sampling_weight", "label"], [
                {"sample_id": "s1", "epoch": "741", "sampling_weight": "10.0", "label": "positive"},
                {"sample_id": "s2", "epoch": "741", "sampling_weight": "10.0", "label": "negative"},
            ])
            self._write_csv(unfl, ["epoch", "victim_sig", "sampling_weight", "label"], [
                {"epoch": "741", "victim_sig": "v1", "sampling_weight": "5.0", "label": "positive"},
                {"epoch": "741", "victim_sig": "v2", "sampling_weight": "95.0", "label": "negative"},
            ])
            pmap.write_text(json.dumps([
                {"sample_id": "s1", "stratum": "ours+heimbach"},
                {"sample_id": "s2", "stratum": "ours"},
            ]), encoding="utf-8")
            rep = evaluate_from_files(cand, pmap, unfl, adjudication_note="synthetic unit test")
            self.assertEqual(rep["paper_keys_pct"]["e1_union_p"], "50.0")  # 10 / (10+10)
            self.assertEqual(rep["paper_keys_pct"]["e1_union_r"], "66.7")  # 10 / (10+5)
            self.assertEqual(rep["paper_keys_pct"]["e1_heim_p"], "100.0")  # 10 / 10
            self.assertEqual(rep["paper_keys_pct"]["e1_heim_r"], "66.7")   # 10 / (10+5)


if __name__ == "__main__":
    unittest.main()
