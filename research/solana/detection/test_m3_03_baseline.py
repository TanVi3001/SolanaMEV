"""Unit tests for M3-03 IMC 2025 baseline reconciliation tool."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m3_03_imc2025_baseline import IMC2025_BENCHMARK, ObservedWindowRun, reconcile_against_imc2025


class TestM303IMC2025Baseline(unittest.TestCase):
    def test_partial_ledger_only_flags_source_and_coverage_limits(self) -> None:
        obs = ObservedWindowRun(
            run_label="tier_b_q1_e741_pilot",
            slots_observed=64,
            epochs_covered=[741],
            has_jito_bundle_api_metadata=False,
            m3_01_in_bundle_candidates=0,
            m3_01_ledger_proxy_ambiguous=0,
            m3_02_w4_candidates=29,
        )
        rep = reconcile_against_imc2025(obs)
        self.assertEqual(rep["reproducibility_status"], "PARTIAL_OR_SOURCE_LIMITED_NOT_FULL_REPLICATION")
        self.assertEqual(rep["published_benchmark"]["published_sandwich_cases"], 521_903)
        self.assertTrue(any("MISSING_HISTORICAL_JITO_BUNDLE_API" in c for c in rep["discrepancy_causes"]))
        self.assertTrue(any("PARTIAL_WINDOW_COVERAGE" in c for c in rep["discrepancy_causes"]))

    def test_full_window_with_bundle_metadata_marked_comparable(self) -> None:
        obs = ObservedWindowRun(
            run_label="full_window_synthetic",
            slots_observed=IMC2025_BENCHMARK["approx_window_slots_at_400ms"],
            epochs_covered=list(range(740, 800)),
            has_jito_bundle_api_metadata=True,
            m3_01_in_bundle_candidates=510_000,
            m3_01_ledger_proxy_ambiguous=5_000,
            m3_02_w4_candidates=800_000,
            observed_victim_loss_sol=50_000.0,
            sol_usd_rate_used=160.0,
        )
        rep = reconcile_against_imc2025(obs)
        self.assertEqual(rep["reproducibility_status"], "FULL_WINDOW_COMPARABLE")
        self.assertEqual(rep["normalized_comparison"]["observed_victim_loss_usd"], 8_000_000.0)
        self.assertEqual(len(rep["discrepancy_causes"]), 0)


if __name__ == "__main__":
    unittest.main()
