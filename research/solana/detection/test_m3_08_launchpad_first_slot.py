"""Tests for the launchpad first-slot structural proxy and evidence gates."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m3_08_launchpad_first_slot import (
    LaunchEvent,
    audit_hourly_panel_compatibility,
    build_hourly_first_slot_series,
    detect_first_slot_buy_candidates,
    validate_launch_discovery_coverage,
)


def launch(*, complete: bool = True) -> LaunchEvent:
    return LaunchEvent.from_mapping({
        "launch_id": "launch-1", "token_mint": "MINT", "pool_id": "POOL",
        "launch_slot": 100, "launch_tx_index": 4, "creator": "creator",
        "excluded_signers": ["verified-funder"], "timestamp_unix": 3601,
        "leader_id": "leader", "slot_time_ms": 200,
        "first_slot_complete": complete, "source_id": "old-faithful", "source_sha256": "c" * 64,
    })


def swaps() -> list[dict]:
    return [
        {"slot": 100, "tx_index": 3, "signature": "before", "success": True, "token_in": "SOL", "token_out": "MINT", "amount_out_raw": 1, "trader": "buyer1", "pool_id": "POOL"},
        {"slot": 100, "tx_index": 5, "signature": "valid", "success": True, "token_in": "SOL", "token_out": "MINT", "amount_out_raw": 100, "trader": "buyer1", "pool_id": "POOL"},
        {"slot": 100, "tx_index": 6, "signature": "creator-buy", "success": True, "token_in": "SOL", "token_out": "MINT", "amount_out_raw": 100, "trader": "creator", "pool_id": "POOL"},
        {"slot": 100, "tx_index": 7, "signature": "failed", "success": False, "token_in": "SOL", "token_out": "MINT", "amount_out_raw": 100, "trader": "buyer2", "pool_id": "POOL"},
        {"slot": 100, "tx_index": 8, "signature": "funder-buy", "success": True, "token_in": "SOL", "token_out": "MINT", "amount_out_raw": 100, "trader": "verified-funder", "pool_id": "POOL"},
        {"slot": 101, "tx_index": 1, "signature": "later", "success": True, "token_in": "SOL", "token_out": "MINT", "amount_out_raw": 100, "trader": "buyer3", "pool_id": "POOL"},
    ]


def coverage(*, complete: bool = True, count: int = 1) -> dict:
    return {
        "schema_version": "solanamev.launchpad_coverage.v1",
        "coverage_complete": complete,
        "start_slot": 90,
        "end_slot_exclusive": 110,
        "launch_program_ids": ["program-1"],
        "discovery_method": "synthetic fixture only",
        "source_sha256s": ["c" * 64],
        "launch_record_count": count,
        "hourly_panel_coverage_complete": False,
    }


class TestLaunchpadFirstSlot(unittest.TestCase):
    def test_only_successful_post_initialize_non_creator_same_slot_buy_counts(self) -> None:
        rows, report = detect_first_slot_buy_candidates(
            [launch()], swaps(), allowed_base_mints={"SOL"}, launch_discovery_complete=True
        )
        self.assertEqual(rows[0]["candidate_buy_count"], 1)
        self.assertEqual(rows[0]["candidate_buyers"], ["buyer1"])
        self.assertEqual(report["status"], "MEASURED_CANDIDATE_RATE")
        self.assertEqual(report["candidate_launch_share_pct"], 100.0)
        self.assertFalse(report["price_or_profit_claim"])

    def test_incomplete_first_slot_is_unknown_not_a_negative(self) -> None:
        rows, report = detect_first_slot_buy_candidates(
            [launch(complete=False)], swaps(), launch_discovery_complete=True
        )
        self.assertIsNone(rows[0]["candidate_first_slot_buy"])
        self.assertIsNone(report["candidate_launch_share_pct"])
        self.assertIsNone(report["eligible_launch_denominator"])
        self.assertEqual(report["status"], "BLOCKED_INCOMPLETE_FIRST_SLOT_COVERAGE")

    def test_hourly_series_is_deterministic_and_does_not_zero_fill_unobserved_hours(self) -> None:
        rows, _ = detect_first_slot_buy_candidates([launch()], swaps(), launch_discovery_complete=True)
        hourly = build_hourly_first_slot_series(rows)
        self.assertEqual(len(hourly), 1)
        self.assertEqual(hourly[0]["timestamp_unix"], 3600)
        self.assertEqual(hourly[0]["validator_id"], "leader")
        self.assertEqual(hourly[0]["new_launchpad_tokens"], 1)
        self.assertEqual(hourly[0]["snipe_first_slot_pct"], 100.0)
        self.assertFalse(audit_hourly_panel_compatibility([{"timestamp_unix": 3600, "validator_id": "leader", "slot_ms": 200, "snipe_first_slot_pct": 0}])["eligible_for_m4_estimator"])

    def test_duplicate_token_launch_in_same_slot_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "duplicate launch_id"):
            detect_first_slot_buy_candidates([launch(), launch()], swaps())

    def test_partial_launch_discovery_blocks_rate_even_when_found_launch_is_complete(self) -> None:
        _, report = detect_first_slot_buy_candidates([launch()], swaps(), launch_discovery_complete=False)
        self.assertEqual(report["status"], "BLOCKED_LAUNCH_DISCOVERY_COVERAGE_UNKNOWN")
        self.assertIsNone(report["eligible_launch_denominator"])
        self.assertIsNone(report["candidate_launch_share_pct"])

    def test_coverage_manifest_is_bound_to_range_source_hash_and_record_count(self) -> None:
        manifest = coverage()
        self.assertTrue(validate_launch_discovery_coverage(manifest, [launch()])["coverage_complete"])
        with self.assertRaisesRegex(ValueError, "launch_record_count"):
            validate_launch_discovery_coverage(coverage(count=2), [launch()])
        invalid = coverage()
        invalid["source_sha256s"] = ["not-a-hash"]
        with self.assertRaisesRegex(ValueError, "invalid source SHA"):
            validate_launch_discovery_coverage(invalid, [launch()])

    def test_duplicate_identical_swap_rows_do_not_double_count_transactions(self) -> None:
        duplicated = swaps() + [dict(swaps()[1])]
        rows, _ = detect_first_slot_buy_candidates(
            [launch()], duplicated, allowed_base_mints={"SOL"}, launch_discovery_complete=True
        )
        self.assertEqual(rows[0]["candidate_buy_count"], 1)

    def test_panel_gate_requires_complete_fields_two_clusters_and_finite_outcome(self) -> None:
        base = {
            "timestamp_unix": 3600, "slot_ms": 200,
            "log_volume_per_hour": 1.0, "sol_volatility_per_hour": 0.1,
            "same_per_10k": 1.0, "cross_per_10k": 2.0,
            "snipe_first_slot_pct": 5.0,
        }
        one_cluster = [{**base, "validator_id": "v1"}]
        self.assertFalse(audit_hourly_panel_compatibility(one_cluster)["eligible_for_m4_estimator"])
        two_clusters = [one_cluster[0], {**base, "validator_id": "v2", "timestamp_unix": 7200}]
        self.assertTrue(audit_hourly_panel_compatibility(two_clusters)["eligible_for_m4_estimator"])
        invalid = [dict(row) for row in two_clusters]
        invalid[0]["snipe_first_slot_pct"] = "NaN"
        report = audit_hourly_panel_compatibility(invalid)
        self.assertEqual(report["snipe_invalid_value_rows"], 1)
        self.assertFalse(report["eligible_for_m4_estimator"])


if __name__ == "__main__":
    unittest.main()
