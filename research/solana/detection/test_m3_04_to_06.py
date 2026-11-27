"""Unit tests for M3-04 (annotation/kappa), M3-05 (Table 3), and M3-06 (HHI)."""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m3_04_annotation import CSV_COLUMNS, build_stratified_sample, compute_cohens_kappa, write_labels_csv
from m3_05_evaluate import LabeledExample, evaluate_predictions, evaluate_table3_suite, wilson_ci_95
from m3_06_concentration import compute_outside_bundle_and_concentration


class TestM304Annotation(unittest.TestCase):
    def test_stratified_sample_1000_with_100_cross_check(self) -> None:
        strata = {
            "flagged_m3_02": [
                {"epoch": 1064, "slot": 100 + i, "victim_sig": f"v_pos_{i}", "base_mint": "SOL", "target_mint": "MEME", "detector_flag": "flagged_m3_02"}
                for i in range(600)
            ],
            "unflagged_neg": [
                {"epoch": 1064, "slot": 1000 + i, "victim_sig": f"v_neg_{i}", "base_mint": "SOL", "target_mint": "MEME", "detector_flag": "unflagged_negative_pool"}
                for i in range(5000)
            ],
        }
        items, meta = build_stratified_sample(strata, total_unique=1000, cross_check_count=100, seed=42)
        self.assertEqual(len(items), 1000)
        self.assertEqual(meta["cross_check_items"], 100)
        self.assertEqual(meta["vi_only_items"], 450)
        self.assertEqual(meta["duy_only_items"], 450)
        self.assertEqual(meta["vi_total_workload"], 550)
        self.assertEqual(meta["duy_total_workload"], 550)
        self.assertEqual(sum(x.is_cross_check for x in items), 100)

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "labels_manual.csv"
            write_labels_csv(items, out)
            with out.open("r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 1000)
            self.assertEqual(list(rows[0].keys()), CSV_COLUMNS)

    def test_cohens_kappa_exact(self) -> None:
        # 80 positive-positive, 10 negative-negative, 5 pos-neg, 5 neg-pos -> po=0.90, pe=0.85*0.85+0.15*0.15=0.745
        pairs = [("positive", "positive")] * 80 + [("negative", "negative")] * 10 + [("positive", "negative")] * 5 + [("negative", "positive")] * 5
        res = compute_cohens_kappa(pairs)
        self.assertEqual(res["n_pairs"], 100)
        self.assertAlmostEqual(res["observed_agreement"], 0.90, places=6)
        self.assertAlmostEqual(res["expected_agreement"], 0.745, places=6)
        self.assertAlmostEqual(res["cohens_kappa"], (0.90 - 0.745) / (1.0 - 0.745), places=5)


class TestM305Evaluate(unittest.TestCase):
    def test_table3_precision_recall_f1_and_sensitivity(self) -> None:
        examples = [
            LabeledExample("s1", 1020, "pos", 1.0, True, "positive"),   # TP
            LabeledExample("s2", 1020, "pos", 1.0, True, "positive"),   # TP
            LabeledExample("s3", 1020, "pos", 1.0, True, "negative"),   # FP
            LabeledExample("s4", 1064, "neg", 10.0, False, "positive"), # FN (weight 10)
            LabeledExample("s5", 1064, "neg", 10.0, False, "negative"), # TN (weight 10)
            LabeledExample("s6", 1064, "pos", 1.0, True, "ambiguous"),  # uncertain
        ]
        suite = evaluate_table3_suite(examples)
        u = suite["primary_unweighted"]
        self.assertEqual((u["TP"], u["FP"], u["FN"], u["TN"]), (2.0, 1.0, 1.0, 1.0))
        self.assertAlmostEqual(u["precision"], 2 / 3, places=5)
        self.assertAlmostEqual(u["recall"], 2 / 3, places=5)
        self.assertAlmostEqual(u["f1"], 2 / 3, places=5)
        self.assertEqual(u["uncertain_examples"], 1)

        # IPW weighted: TP=2, FP=1, FN=10, TN=10 -> recall drops to 2/12
        w = suite["primary_ipw_weighted"]
        self.assertAlmostEqual(w["recall"], 2 / 12, places=5)

        # Uncertain as negative lowers precision (FP becomes 2 -> 2/4 = 0.5)
        sn = suite["sensitivity_uncertain_as_negative"]
        self.assertAlmostEqual(sn["precision"], 0.5, places=5)

        # Wilson CI sanity
        lo, hi = wilson_ci_95(80, 100)
        self.assertTrue(0.70 < lo < 0.80 < hi < 0.88)


class TestM306Concentration(unittest.TestCase):
    def test_outside_bundle_and_hhi_sensitivity(self) -> None:
        records = [
            {"attacker_frontrun": "w1", "attacker_backrun": "w1", "bundle_membership": "confirmed_in_bundle"},
            {"attacker_frontrun": "w1", "attacker_backrun": "w2", "bundle_membership": "confirmed_out_of_bundle"},
            {"attacker_frontrun": "w2", "attacker_backrun": "w2", "bundle_membership": "confirmed_out_of_bundle"},
            {"attacker_frontrun": "w3", "attacker_backrun": "w3", "bundle_membership": "unknown_bundle_membership"},
        ]
        res = compute_outside_bundle_and_concentration(records)
        bm = res["bundle_membership_breakdown"]
        self.assertEqual(bm["confirmed_in_bundle"], 1)
        self.assertEqual(bm["confirmed_out_of_bundle"], 2)
        self.assertEqual(bm["unknown_bundle_membership"], 1)
        self.assertAlmostEqual(bm["outside_bundle_share_among_known"], 2 / 3, places=5)

        # Wallet level: w1=2, w2=1, w3=1 -> shares 0.5, 0.25, 0.25 -> HHI = 0.25 + 0.0625 + 0.0625 = 0.375
        wl = res["concentration_wallet_level"]
        self.assertEqual(wl["unique_entities"], 3)
        self.assertAlmostEqual(wl["hhi_unit"], 0.375, places=6)
        self.assertAlmostEqual(wl["hhi_10000"], 3750.0, places=2)

        # Linked entity: w1+w2 merged -> 3 cases, w3 -> 1 case -> shares 0.75, 0.25 -> HHI = 0.625
        le = res["concentration_linked_entity"]
        self.assertEqual(le["unique_entities"], 2)
        self.assertAlmostEqual(le["hhi_unit"], 0.625, places=6)
        self.assertAlmostEqual(le["hhi_10000"], 6250.0, places=2)


if __name__ == "__main__":
    unittest.main()
