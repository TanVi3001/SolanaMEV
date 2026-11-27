"""Unit tests for M6 CPMM pool math, R0 accuracy (<0.1%), and R0-R4 frontier CSV."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "replay"))
sys.path.insert(0, str(ROOT / "validation"))

from m6_pool_math import CPMMPool, validate_r0_price_accuracy
from m6_replay_r0_r4 import ReplaySlot, ReplaySwap, run_counterfactual_frontier, write_replay_frontier_csv
from validate_m7_paper_artifacts import EXPECTED_SCHEMAS, EXPECTED_REPLAY_RULES_PREFIX


class TestM6Replay(unittest.TestCase):
    def test_cpmm_r0_accuracy_under_0_1_pct(self) -> None:
        pool = CPMMPool(reserve_base=1000.0, reserve_quote=100_000.0, fee_bps=25.0)
        ok, out, _ = pool.swap("base_to_quote", 10.0, min_amount_out=900.0)
        self.assertTrue(ok)
        # Exact constant-product formula: 100000 * (10*0.9975) / (1000 + 10*0.9975) = 987.648...
        expected = 100_000.0 * 9.975 / 1009.975
        rep = validate_r0_price_accuracy([expected], [out])
        self.assertTrue(rep["r0_pass"])
        self.assertLess(rep["max_rel_error"], 1e-6)

    def test_r0_to_r4_frontier_and_exact_m7_row_order(self) -> None:
        slot = ReplaySlot(
            slot=459653000,
            initial_pool=CPMMPool(reserve_base=500.0, reserve_quote=50_000.0, fee_bps=25.0),
            swaps=[
                ReplaySwap("A", "attacker_front", "base_to_quote", 40.0, 0.0, arrival_ms=10.0),
                ReplaySwap("V", "victim", "base_to_quote", 25.0, 1500.0, arrival_ms=20.0),
                ReplaySwap("B", "attacker_back", "quote_to_base", 3500.0, 0.0, arrival_ms=30.0),
            ],
            is_anomalous_leader=True,
        )
        rows = run_counterfactual_frontier([slot], r1_permutations=50, seed=7)
        self.assertEqual(len(rows), len(EXPECTED_REPLAY_RULES_PREFIX))
        for r, (exp_rule, exp_param) in zip(rows, EXPECTED_REPLAY_RULES_PREFIX):
            self.assertEqual(r["rule"], exp_rule)
            if exp_param is not None:
                self.assertIn(exp_param, r["param"])
            # Adaptive reduction must never exceed static reduction
            self.assertLessEqual(r["loss_red_adaptive"], r["loss_red_static"] + 1e-9)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "replay_frontier.csv"
            write_replay_frontier_csv(rows, p)
            header = p.read_text(encoding="utf-8").splitlines()[0].split(",")
            self.assertEqual(header, EXPECTED_SCHEMAS["replay_frontier.csv"])


if __name__ == "__main__":
    unittest.main()
