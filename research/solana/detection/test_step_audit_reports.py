"""Focused unit checks for Step-1/2 audit calculations and paper-value gates."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "research/solana/jobs"))

import build_step2_e1_summary as e1  # noqa: E402
import validate_m3_04_05 as m3audit  # noqa: E402
import build_paper_values as mapper  # noqa: E402


class KappaTests(unittest.TestCase):
    def test_m3_04_acceptance_requires_independent_labels_and_adjudication(self) -> None:
        self.assertEqual(
            m3audit.m3_04_acceptance_status(second_annotator_n=0, adjudicated_n=0),
            "BLOCKED_MISSING_INDEPENDENT_SECOND_ANNOTATOR_LABELS",
        )
        self.assertEqual(
            m3audit.m3_04_acceptance_status(second_annotator_n=100, adjudicated_n=0),
            "BLOCKED_MISSING_DISAGREEMENT_ADJUDICATION_RECORD",
        )
        self.assertEqual(
            m3audit.m3_04_acceptance_status(second_annotator_n=100, adjudicated_n=100),
            "EVIDENCE_PRESENT_REQUIRES_HUMAN_DOD_REVIEW",
        )

    def test_approved_result_jsonl_validates_schema_and_duplicate_keys(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "results.jsonl"
            path.write_text(
                '{"key":"e2_bam_est","value":"-23.9792","run":"r1","commit":"abc","machine":"host"}\n',
                encoding="utf-8",
            )
            mapped, evidence = mapper.collect_approved_result_jsonls([path], allowed_keys={"e2_bam_est"})
            self.assertEqual(mapped["e2_bam_est"], "$-$23.98")
            self.assertEqual(evidence[0]["rows"], 1)
            with self.assertRaisesRegex(ValueError, "duplicate result key"):
                mapper.collect_approved_result_jsonls([path, path], allowed_keys={"e2_bam_est"})

    def test_approved_result_jsonl_rejects_non_exact_schema_and_unknown_keys(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "results.jsonl"
            path.write_text('{"key":"not_a_paper_key","value":1}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "schema mismatch"):
                mapper.collect_approved_result_jsonls([path], allowed_keys={"e0_kappa"})
            path.write_text(
                '{"key":"not_a_paper_key","value":"1","run":"r1","commit":"abc","machine":"host"}\n',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "unknown paper key"):
                mapper.collect_approved_result_jsonls([path], allowed_keys={"e0_kappa"})

    def test_four_class_kappa_and_confusion_matrix(self) -> None:
        result = m3audit.confusion_and_kappa(
            [("positive", "positive"), ("positive", "ambiguous"), ("negative", "negative")],
            m3audit.LABELS_4,
        )
        self.assertEqual(result["n_agree"], 2)
        self.assertEqual(result["n_disagree"], 1)
        self.assertEqual(result["confusion_matrix"]["positive"]["ambiguous"], 1)
        self.assertAlmostEqual(result["cohens_kappa"], 0.5)

    def test_weighted_metrics_exclude_uncertain_labels(self) -> None:
        rows = [
            {"annotator_vi_label": "positive", "sampling_weight": "2", "detector_flag": "flagged_m3_02", "stratum": "a"},
            {"annotator_vi_label": "negative", "sampling_weight": "3", "detector_flag": "flagged_m3_02", "stratum": "a"},
            {"annotator_vi_label": "positive", "sampling_weight": "4", "detector_flag": "unflagged_negative_pool", "stratum": "b"},
            {"annotator_vi_label": "ambiguous", "sampling_weight": "9", "detector_flag": "flagged_m3_02", "stratum": "a"},
        ]
        result = m3audit.weighted_metrics(rows)
        self.assertEqual(result["weighted_confusion"], {"TP": 2.0, "FP": 3.0, "FN": 4.0, "TN": 0.0})
        self.assertEqual(result["decision_n"], 3)
        self.assertAlmostEqual(result["precision_pct"], 40.0)
        self.assertAlmostEqual(result["recall_pct"], 33.3333333333)

    def test_bootstrap_is_reproducible(self) -> None:
        rows = [
            {"annotator_vi_label": "positive", "sampling_weight": "1", "detector_flag": "flagged", "stratum": "a"},
            {"annotator_vi_label": "negative", "sampling_weight": "1", "detector_flag": "flagged", "stratum": "a"},
            {"annotator_vi_label": "negative", "sampling_weight": "1", "detector_flag": "unflagged", "stratum": "b"},
        ]
        first = m3audit.bootstrap_weighted_metrics(rows, replicates=100, seed=77)
        second = m3audit.bootstrap_weighted_metrics(rows, replicates=100, seed=77)
        self.assertEqual(first, second)
        self.assertGreater(first["replicates_valid"], 0)
        self.assertLess(first["replicates_valid"], 100)


class BreakdownTests(unittest.TestCase):
    def test_e1_report_paths_under_repo_are_portable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            report = {
                "input": {"path": str(root / "research/solana/data/source.json")},
                "url": "https://example.invalid/source.json",
            }
            result = e1.repo_relative_paths(report, root)
        self.assertEqual(result["input"]["path"], "research/solana/data/source.json")
        self.assertEqual(result["url"], "https://example.invalid/source.json")

    def test_window_shares_keep_overlap_and_partition_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "summary.json"
            path.write_text(json.dumps({"per_range": [{"m3_02": {"W=4": {
                "total": 10, "H1_same_wallet": 3, "H2_split_leg": 1,
                "H3_evasive_multi_wallet": 6, "cross_slot_only": 8,
                "candidate": 2, "ambiguous": 8,
            }}}]}), encoding="utf-8")
            result = e1.summarize_window(path, "W=4")
        self.assertEqual(result["counts"]["total"], 10)
        self.assertEqual(result["shares_pct"]["same_wallet_or_split_leg"], 40)
        self.assertEqual(result["shares_pct"]["cross_slot_only"], 80)
        self.assertEqual(result["shares_pct"]["evasive_multi_wallet"], 60)
        self.assertIn("overlap", result["scope_note"])

    def test_window_bad_partition_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "summary.json"
            path.write_text(json.dumps({"per_range": [{"m3_02": {"W=4": {
                "total": 10, "H1_same_wallet": 2, "H2_split_leg": 1,
                "H3_evasive_multi_wallet": 6, "cross_slot_only": 8,
                "candidate": 2, "ambiguous": 8,
            }}}]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                e1.summarize_window(path, "W=4")


class MapperSafetyTests(unittest.TestCase):
    def test_mapper_only_maps_explicitly_eligible_report_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            step1 = root / "step1.json"
            step1.write_text(json.dumps({"paper_keys": {
                "e0_dense_gap": {"value": 11.09, "paper_mapping_eligible": True},
                "e0_slots": {"value": 0.21, "paper_mapping_eligible": True},
                "e0_swaps": {"value": 3.25, "paper_mapping_eligible": True},
                "e0_gb": {"value": 36.5, "paper_mapping_eligible": True},
                "e0_dune": {"value": 0.27, "paper_mapping_eligible": True},
                "e0_future": {"value": 99.9, "paper_mapping_eligible": False},
            }}), encoding="utf-8")
            validation = root / "m3.json"
            validation.write_text(json.dumps({"paper_mapping_eligible_e0_kappa": False,
                "pass1_vs_blind_pass2": {"three_class_excluding_insufficient_evidence": {"cohens_kappa": 0.80}}}), encoding="utf-8")
            e1_path = root / "e1.json"
            e1_path.write_text(json.dumps({"paper_keys": {
                "e1_ours_p": {"value": 73.29, "paper_mapping_eligible": False},
            }}), encoding="utf-8")
            did_summary = root / "did_summary.json"
            did_summary.write_text(json.dumps({
                "m4_05_retail_flow_balance": {"baseline_pre_mean": 9.1106, "post_att": 1.1499},
            }), encoding="utf-8")
            actual = mapper.collect_real_mappings(
                nb2_dir=root, m5_json=None, labels_csv=root / "missing.csv", pass2_csv=None,
                tierb_did_csv=None, tierb_did_summary=did_summary, step1_summary=step1,
                m3_validation_report=validation, e1_summary=e1_path,
            )
        self.assertEqual(actual, {
            "e0_dense_gap": "11.09",
            "e0_slots": "0.21",
            "e0_swaps": "3.25",
            "e0_gb": "36.5",
            "e0_dune": "0.27",
        })
        self.assertNotIn("e0_future", actual)
        self.assertNotIn("e2_balance", actual)


class Step1PlanProofTests(unittest.TestCase):
    def test_cross_tier_overlap_and_exact_plan_hashes(self) -> None:
        sys.path.insert(0, str(REPO / "research/solana/validation"))
        import audit_step1_range_manifest_availability as plan_audit  # noqa: E402
        ta_info, ta_intervals = plan_audit.reconstruct_tier_a_range_mapping()
        tb_info, tb_intervals = plan_audit.reconstruct_tier_b_range_mapping()
        cross = plan_audit.compute_cross_tier_overlap(ta_intervals, tb_intervals)
        self.assertTrue(ta_info["job_plan_hash_matches_summary_path"])
        self.assertTrue(tb_info["job_plan_hash_matches_summary_path"])
        self.assertEqual(ta_info["m3_range_ids_matching_plan"], 39)
        self.assertEqual(tb_info["m3_range_ids_matching_plan"], 546)
        self.assertEqual(ta_info["intra_tier_overlap_slots"], 0)
        self.assertEqual(tb_info["intra_tier_overlap_slots"], 0)
        self.assertEqual(cross["cross_tier_overlap_slots"], 0)
        self.assertTrue(cross["disjoint_verified"])


if __name__ == "__main__":
    unittest.main()
