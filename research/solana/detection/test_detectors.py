"""Unit tests for M3-01 (IMC 2025) and M3-02 (Heimbach W=1,2,4) detectors."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m3_01_in_bundle import M301Config, detect_in_bundle_sandwiches, evaluate_triplet
from m3_02_cross_slot import M302Config, detect_cross_slot_and_evasive
from swap_extractor import SwapEvent, _owner_mint_deltas

BASE = "So11111111111111111111111111111111111111112"
MEME = "MemeToken1111111111111111111111111111111111"
POOL_1 = "Pool111111111111111111111111111111111111111"


def make_swap(
    *,
    slot: int = 100,
    tx_index: int = 0,
    sig: str = "sig",
    trader: str = "alice",
    token_in: str = BASE,
    amount_in: int = 1_000_000,
    token_out: str = MEME,
    amount_out: int = 500_000,
    pool: str | None = POOL_1,
    bundle_id: str | None = None,
    bundle_index: int | None = None,
    bundle_len: int | None = None,
) -> SwapEvent:
    return SwapEvent(
        epoch=1064,
        slot=slot,
        tx_index=tx_index,
        signature=sig,
        block_time_unix=1760000000,
        fee_payer=trader,
        trader=trader,
        token_in=token_in,
        amount_in=amount_in,
        decimals_in=9,
        token_out=token_out,
        amount_out=amount_out,
        decimals_out=6,
        pool=pool,
        protocol="Raydium" if pool else None,
        product="CPMM" if pool else None,
        fee_lamports=5000,
        decode_source="decoded_swap" if pool else "token_balance_delta",
        bundle_id=bundle_id,
        bundle_index=bundle_index,
        bundle_len=bundle_len,
    )


class TestM301InBundle(unittest.TestCase):
    def test_confirmed_len3_bundle_sandwich_is_candidate(self) -> None:
        a = make_swap(tx_index=10, sig="A", trader="bot1", amount_in=1000, amount_out=500, bundle_id="b1", bundle_index=0, bundle_len=3)
        v = make_swap(tx_index=11, sig="V", trader="vic1", amount_in=2000, amount_out=900, bundle_id="b1", bundle_index=1, bundle_len=3)
        b = make_swap(tx_index=12, sig="B", trader="bot1", token_in=MEME, amount_in=500, token_out=BASE, amount_out=1150, bundle_id="b1", bundle_index=2, bundle_len=3)
        cases, summary = detect_in_bundle_sandwiches([a, v, b])
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0].classification, "candidate")
        self.assertEqual(cases[0].evidence_mode, "confirmed_bundle_len3")
        self.assertEqual(cases[0].gross_profit_base_raw, 150)
        self.assertEqual(summary["candidate_count"], 1)
        self.assertTrue(all(r["status"] == "pass" for r in cases[0].rules.values()))

    def test_three_tx_bundle_not_sandwich_is_rejected(self) -> None:
        # Three swaps in a length-3 bundle, but B is a different trader (not a sandwich)
        a = make_swap(tx_index=10, sig="A", trader="bot1", amount_in=1000, amount_out=500, bundle_id="b2", bundle_index=0, bundle_len=3)
        v = make_swap(tx_index=11, sig="V", trader="vic1", amount_in=2000, amount_out=900, bundle_id="b2", bundle_index=1, bundle_len=3)
        b = make_swap(tx_index=12, sig="B", trader="other_user", token_in=MEME, amount_in=500, token_out=BASE, amount_out=1150, bundle_id="b2", bundle_index=2, bundle_len=3)
        case = evaluate_triplet(a, v, b, M301Config())
        self.assertEqual(case.classification, "rejected")
        self.assertEqual(case.rules["R2_attacker_victim"]["status"], "fail")

    def test_ledger_proxy_without_bundle_metadata_is_ambiguous(self) -> None:
        a = make_swap(tx_index=10, sig="A", trader="bot1", amount_in=1000, amount_out=500, pool=None)
        v = make_swap(tx_index=11, sig="V", trader="vic1", amount_in=2000, amount_out=900, pool=None)
        b = make_swap(tx_index=12, sig="B", trader="bot1", token_in=MEME, amount_in=500, token_out=BASE, amount_out=1120, pool=None)
        cases, summary = detect_in_bundle_sandwiches([a, v, b])
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0].classification, "ambiguous")
        self.assertEqual(cases[0].evidence_mode, "ledger_tight_proxy_no_bundle_api")
        self.assertEqual(cases[0].rules["R4_pool_match"]["status"], "unknown")
        self.assertEqual(cases[0].rules["R7_bundle_len3"]["status"], "unknown")
        self.assertEqual(summary["ambiguous_count"], 1)


class TestM302CrossSlotEvasive(unittest.TestCase):
    def test_window_sensitivity_w1_w2_w4(self) -> None:
        # Spans 3 slots (100 -> 103): must be missed by W=1, W=2 and caught by W=4
        a = make_swap(slot=100, tx_index=5, sig="A", trader="bot1", amount_in=1000, amount_out=500)
        v = make_swap(slot=101, tx_index=2, sig="V", trader="vic1", amount_in=3000, amount_out=1400)
        b = make_swap(slot=103, tx_index=1, sig="B", trader="bot1", token_in=MEME, amount_in=500, token_out=BASE, amount_out=1200)
        by_w, summary = detect_cross_slot_and_evasive([a, v, b], M302Config(windows=(1, 2, 4)))
        self.assertEqual(len(by_w[1]), 0)
        self.assertEqual(len(by_w[2]), 0)
        self.assertEqual(len(by_w[4]), 1)
        self.assertEqual(by_w[4][0].pattern, "H1_same_wallet")
        self.assertTrue(by_w[4][0].is_cross_slot)
        self.assertEqual(by_w[4][0].slot_span, 3)
        self.assertEqual(summary["by_window"]["W=4"]["cross_slot_only"], 1)

    def test_h2_split_leg_frontrun(self) -> None:
        a1 = make_swap(slot=200, tx_index=1, sig="A1", trader="bot1", amount_in=500, amount_out=250)
        a2 = make_swap(slot=200, tx_index=2, sig="A2", trader="bot1", amount_in=500, amount_out=250)
        v = make_swap(slot=200, tx_index=5, sig="V", trader="vic1", amount_in=2000, amount_out=900)
        b = make_swap(slot=201, tx_index=1, sig="B", trader="bot1", token_in=MEME, amount_in=500, token_out=BASE, amount_out=1150)
        by_w, _ = detect_cross_slot_and_evasive([a1, a2, v, b], M302Config(windows=(1,)))
        patterns = {c.pattern for c in by_w[1]}
        self.assertIn("H2_split_leg", patterns)

    def test_h3_evasive_multi_wallet_is_ambiguous(self) -> None:
        a = make_swap(slot=300, tx_index=1, sig="A", trader="wallet_front", amount_in=1000, amount_out=500)
        v = make_swap(slot=300, tx_index=3, sig="V", trader="vic1", amount_in=2500, amount_out=1100)
        b = make_swap(slot=301, tx_index=2, sig="B", trader="wallet_back", token_in=MEME, amount_in=495, token_out=BASE, amount_out=1100)
        by_w, _ = detect_cross_slot_and_evasive([a, v, b], M302Config(windows=(1,)))
        self.assertEqual(len(by_w[1]), 1)
        self.assertEqual(by_w[1][0].pattern, "H3_evasive_multi_wallet")
        self.assertEqual(by_w[1][0].classification, "ambiguous")

    def test_no_future_leakage_backward_order(self) -> None:
        # Backrun occurs BEFORE victim -> must NOT match
        a = make_swap(slot=400, tx_index=1, sig="A", trader="bot1", amount_in=1000, amount_out=500)
        b = make_swap(slot=400, tx_index=2, sig="B", trader="bot1", token_in=MEME, amount_in=500, token_out=BASE, amount_out=1150)
        v = make_swap(slot=400, tx_index=5, sig="V", trader="vic1", amount_in=2000, amount_out=900)
        by_w, _ = detect_cross_slot_and_evasive([a, b, v], M302Config(windows=(1, 2, 4)))
        self.assertEqual(len(by_w[4]), 0)


class TestSwapExtractor(unittest.TestCase):
    def test_owner_mint_deltas(self) -> None:
        pre = json.dumps([
            {"accountIndex": 1, "mint": BASE, "owner": "u1", "uiTokenAmount": {"amount": "1000", "decimals": 9}},
            {"accountIndex": 2, "mint": MEME, "owner": "u1", "uiTokenAmount": {"amount": "0", "decimals": 6}},
        ])
        post = json.dumps([
            {"accountIndex": 1, "mint": BASE, "owner": "u1", "uiTokenAmount": {"amount": "400", "decimals": 9}},
            {"accountIndex": 2, "mint": MEME, "owner": "u1", "uiTokenAmount": {"amount": "2500", "decimals": 6}},
        ])
        deltas, decs = _owner_mint_deltas(pre, post)
        self.assertEqual(deltas["u1"][BASE], -600)
        self.assertEqual(deltas["u1"][MEME], 2500)
        self.assertEqual(decs[BASE], 9)
        self.assertEqual(decs[MEME], 6)


if __name__ == "__main__":
    unittest.main()
