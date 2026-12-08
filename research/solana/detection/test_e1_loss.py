"""Tests for sourced, no-look-ahead victim-loss USD valuation."""

from __future__ import annotations

import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from e1_loss import PricePoint, VictimTokenLoss, value_victim_losses


SOURCE_SHA = "a" * 64


def loss(case_id: str, slot: int, raw: int = 2_500_000) -> VictimTokenLoss:
    return VictimTokenLoss.from_mapping({
        "case_id": case_id, "epoch": 100, "victim_slot": slot,
        "token_mint": "MINT_A", "loss_amount_raw": raw, "token_decimals": 6,
        "loss_definition": "counterfactual_output_shortfall", "loss_method_version": "replay-v1",
    })


def price(slot: int, usd: str) -> PricePoint:
    return PricePoint.from_mapping({
        "token_mint": "MINT_A", "slot": slot, "price_usd": usd,
        "source_id": "verified-feed-v1", "source_uri": "https://prices.example/feed.csv",
        "source_sha256": SOURCE_SHA,
    })


class TestVictimLossUsdJoin(unittest.TestCase):
    def test_backward_asof_join_and_decimal_normalization(self) -> None:
        rows, report = value_victim_losses(
            [loss("c1", 102)], [price(100, "2.5"), price(103, "999")], join_tolerance_slots=2
        )
        self.assertEqual(rows[0]["valuation_status"], "PRICED")
        self.assertEqual(rows[0]["price_slot"], 100)
        self.assertEqual(rows[0]["price_age_slots"], 2)
        self.assertEqual(rows[0]["loss_amount_token"], "2.5")
        self.assertEqual(rows[0]["usd_loss"], "6.25000000")
        self.assertEqual(report["status"], "COMPLETE_PRICED")
        self.assertEqual(report["paper_key_value_usd_m"], "0.000006")

    def test_missing_or_stale_price_fails_closed_on_paper_key(self) -> None:
        rows, report = value_victim_losses(
            [loss("missing", 20), loss("stale", 103)], [price(100, "2")], join_tolerance_slots=2
        )
        self.assertEqual([row["valuation_status"] for row in rows], ["NO_PRIOR_PRICE_FOR_MINT", "PRICE_STALE"])
        self.assertEqual(report["priced_case_count"], 0)
        self.assertIsNone(report["paper_key_value_usd_m"])
        self.assertEqual(report["status"], "BLOCKED_INCOMPLETE_PRICE_COVERAGE")

    def test_duplicate_case_ids_and_conflicting_prices_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "duplicate case_id"):
            value_victim_losses([loss("same", 101), loss("same", 102)], [price(100, "1")], join_tolerance_slots=1)
        with self.assertRaisesRegex(ValueError, "conflicting price"):
            value_victim_losses([loss("c", 101)], [price(100, "1"), price(100, "2")], join_tolerance_slots=1)

    def test_unverified_price_provenance_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "source_sha256"):
            PricePoint.from_mapping({
                "token_mint": "MINT_A", "slot": 100, "price_usd": "1",
                "source_id": "feed", "source_uri": "https://prices.example/feed.csv", "source_sha256": "bad",
            })
        with self.assertRaisesRegex(ValueError, "non-negative"):
            VictimTokenLoss.from_mapping({
                "case_id": "c", "epoch": 100, "victim_slot": 101, "token_mint": "MINT_A",
                "loss_amount_raw": -1, "token_decimals": 6, "loss_definition": "x", "loss_method_version": "v1",
            })
        with self.assertRaisesRegex(ValueError, "credential-like"):
            PricePoint.from_mapping({
                "token_mint": "MINT_A", "slot": 100, "price_usd": "1",
                "source_id": "feed", "source_uri": "https://prices.example/data?api_key=do-not-store",
                "source_sha256": SOURCE_SHA,
            })


if __name__ == "__main__":
    unittest.main()
