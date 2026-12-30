"""Unit tests for M5 J3 temporal hetero graph and J4 OOD/Wilcoxon+Holm harness."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m5_01_hetero_graph import TemporalHeteroGraph
from m5_02_to_05_eval_harness import (
    assert_param_budget,
    assert_temporal_split_no_leakage,
    compute_auprc,
    compute_macro_f1_and_recall,
    holm_bonferroni,
    mean_and_ci95,
    wilcoxon_signed_rank_exact_two_sided,
)


class TestM5Fingerprint(unittest.TestCase):
    def test_j3_hetero_graph_and_ablations(self) -> None:
        g_full = TemporalHeteroGraph()
        g_full.add_interaction(
            wallet="bot1", slot=100, tx_index=5, fee_lamports=10000, is_failed=False,
            program_ids=["Raydium", "Jito"], pool="PoolA", tip_account="Tip1", tip_lamports=50000,
            funder="Funder1", fund_lamports=1_000_000,
        )
        g_full.add_interaction(
            wallet="bot1", slot=102, tx_index=8, fee_lamports=12000, is_failed=True,
            program_ids=["Raydium"], pool="PoolA",
        )
        s = g_full.summary()
        self.assertEqual(s["node_counts"]["wallet"], 1)
        self.assertEqual(s["node_counts"]["program"], 2)
        self.assertEqual(s["edge_counts"]["wallet__tip__tip_account"], 1)
        self.assertEqual(s["edge_counts"]["funder__fund__wallet"], 1)
        self.assertEqual(len(g_full.wallet_sequences[0]), 2)
        self.assertEqual(g_full.wallet_sequences[0][1][0], 2.0)  # delta_slot = 102 - 100

        # Ablation: drop_tip_edges=True removes tip edges cleanly
        g_notip = TemporalHeteroGraph()
        g_notip.add_interaction(
            wallet="bot1", slot=100, tx_index=5, fee_lamports=10000, is_failed=False,
            tip_account="Tip1", tip_lamports=50000, drop_tip_edges=True,
        )
        self.assertEqual(g_notip.summary()["edge_counts"]["wallet__tip__tip_account"], 0)

    def test_j4_metrics_guards_and_wilcoxon_holm(self) -> None:
        assert_param_budget(12_500_000)
        with self.assertRaises(ValueError):
            assert_param_budget(25_000_000)
        assert_temporal_split_no_leakage(454895999, 454896000)
        with self.assertRaises(ValueError):
            assert_temporal_split_no_leakage(454896000, 454896000)

        self.assertEqual(compute_auprc([1, 1, 0, 0], [0.9, 0.8, 0.2, 0.1]), 1.0)
        m = compute_macro_f1_and_recall([1, 1, 0, 0], [1, 0, 0, 0])
        self.assertAlmostEqual(m["recall_pos"], 0.5, places=5)

        ci = mean_and_ci95([0.80, 0.82, 0.81, 0.83, 0.84])
        self.assertAlmostEqual(ci["mean"], 0.82, places=5)
        self.assertLess(ci["lo"], ci["mean"])
        self.assertGreater(ci["hi"], ci["mean"])

        # Exact Wilcoxon for n=5 all positive diffs: 2 / 32 = 0.0625
        p = wilcoxon_signed_rank_exact_two_sided([0.85, 0.86, 0.87, 0.88, 0.89], [0.80, 0.81, 0.82, 0.83, 0.84])
        self.assertAlmostEqual(p, 0.0625, places=6)
        self.assertEqual(holm_bonferroni([0.01, 0.04, 0.20]), [0.03, 0.08, 0.2])


if __name__ == "__main__":
    unittest.main()
