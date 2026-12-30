from __future__ import annotations

import unittest

from m6_pool_math import CPMMPool
from m6_replay_r0_r4 import ReplaySlot, ReplaySwap, _execute_sequence
from m6_usd_units import STABLES_6DP, WSOL_MINT, slot_in_micro_usd

USDC = sorted(STABLES_6DP)[0]


def slot(rb, rq, d, amts, min_out=0.0):
    rev = "quote_to_base" if d == "base_to_quote" else "base_to_quote"
    return ReplaySlot(slot=1, initial_pool=CPMMPool(rb, rq, 25), swaps=[
        ReplaySwap("a", "attacker_front", d, amts[0], 0.0, 0.0),
        ReplaySwap("v", "victim", d, amts[1], min_out, 1.0),
        ReplaySwap("b", "attacker_back", rev, amts[2], 0.0, 2.0)])


class UsdUnitsTests(unittest.TestCase):
    def test_loss_equals_raw_loss_times_initial_price(self):
        s = slot(1e15, 5e11, "quote_to_base", (1e9, 2e9, 2e12))  # quote = WSOL, victim receives the token
        raw = _execute_sequence(s.initial_pool, s.swaps)[0]
        u = slot_in_micro_usd(s, "TOKEN", WSOL_MINT, 150.0)
        usd = _execute_sequence(u.initial_pool, u.swaps)[0] / 1e6
        self.assertGreater(raw, 0)
        self.assertAlmostEqual(usd, raw * (5e11 / 1e15) / 1e9 * 150.0, places=6)

    def test_token_decimals_do_not_matter(self):
        def usd(k):
            s = slot(1e12 * k, 5e11, "quote_to_base", (1e9, 2e9, 2e9 * k))
            u = slot_in_micro_usd(s, "TOKEN", WSOL_MINT, 100.0)
            return _execute_sequence(u.initial_pool, u.swaps)[0]
        self.assertAlmostEqual(usd(1), usd(1e6), places=3)

    def test_min_out_failure_is_preserved(self):
        for m in (1e11, 1e13):
            s = slot(1e15, 5e11, "quote_to_base", (1e9, 2e9, 2e12), min_out=m)
            u = slot_in_micro_usd(s, "TOKEN", WSOL_MINT, 150.0)
            self.assertEqual(_execute_sequence(s.initial_pool, s.swaps)[1], _execute_sequence(u.initial_pool, u.swaps)[1])

    def test_stable_anchor_and_unpriced(self):
        s = slot(1e12, 1.5e11, "base_to_quote", (1e9, 2e9, 1e8))
        self.assertAlmostEqual(slot_in_micro_usd(s, WSOL_MINT, USDC, None).initial_pool.reserve_quote, 1.5e11)
        self.assertIsNone(slot_in_micro_usd(s, "T1", "T2", 150.0))
        self.assertIsNone(slot_in_micro_usd(s, "T1", WSOL_MINT, None))


if __name__ == "__main__":
    unittest.main()
