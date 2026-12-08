"""Unit tests for explicit R1/R3 adaptive attacker bounds in Step 5 replay."""
from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

SOLANA_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOLANA_ROOT / "jobs"))
sys.path.insert(0, str(SOLANA_ROOT / "replay"))

from m6_pool_math import CPMMPool  # noqa: E402
from m6_replay_r0_r4 import ReplaySlot, ReplaySwap, _execute_sequence  # noqa: E402
from m6_adaptive_bounds import evaluate_r1_adaptive as _evaluate_r1_adaptive  # noqa: E402
from m6_adaptive_bounds import evaluate_r3_adaptive as _evaluate_r3_adaptive  # noqa: E402


class TestR1R3AdaptiveReplay(unittest.TestCase):
    def _sample_sandwich_slot(self) -> ReplaySlot:
        pool = CPMMPool(reserve_base=1_000_000.0, reserve_quote=1_000_000.0, fee_bps=30)
        swaps = [
            ReplaySwap("f1", "attacker_front", "quote_to_base", 50_000.0, 0.0, 10.0),
            ReplaySwap("v1", "victim", "quote_to_base", 20_000.0, 0.0, 20.0),
            ReplaySwap("b1", "attacker_back", "base_to_quote", 45_000.0, 0.0, 30.0),
        ]
        return ReplaySlot(slot=100, initial_pool=pool, swaps=swaps, is_anomalous_leader=True)

    def test_r1_adaptive_preserves_cross_slot_sandwich_loss(self) -> None:
        slot = self._sample_sandwich_slot()
        r0_loss, _, _ = _execute_sequence(slot.initial_pool, slot.swaps)
        self.assertGreater(r0_loss, 0.0)

        rng = random.Random(20261208)
        ad_loss, _, _ = _evaluate_r1_adaptive(slot, rng)
        # Cross-slot adaptive attacker brackets the victim in t-1 / t+1, preserving R0 loss
        self.assertAlmostEqual(ad_loss, r0_loss, places=6)

    def test_r3_adaptive_bounded_by_static(self) -> None:
        self.assertEqual(_evaluate_r3_adaptive(0.0, 0.12), 0.0)
        self.assertEqual(_evaluate_r3_adaptive(10.0, 0.10), 1.0)
        self.assertEqual(_evaluate_r3_adaptive(10.0, 1.0), 10.0)
        self.assertIsNone(_evaluate_r3_adaptive(None, 0.10))


if __name__ == "__main__":
    unittest.main()
