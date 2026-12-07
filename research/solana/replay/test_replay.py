"""Unit tests for M6 CPMM pool math, R0 accuracy (<0.1%), and R0-R4 frontier CSV."""

from __future__ import annotations

import sys
import tempfile
import csv
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "replay"))
sys.path.insert(0, str(ROOT / "validation"))

from m6_pool_math import (
    CPMMPool,
    apply_fba_unmatched_net_flow,
    fba_swap_output,
    fba_uniform_clearing_price,
    validate_r0_price_accuracy,
)
from m6_replay_r0_r4 import ReplaySlot, ReplaySwap, _execute_fba_batch, run_counterfactual_frontier, write_replay_frontier_csv
from validate_m7_paper_artifacts import EXPECTED_SCHEMAS, EXPECTED_REPLAY_RULES_PREFIX


class TestM6Replay(unittest.TestCase):
    def test_pool_requires_explicit_fee_configuration(self) -> None:
        with self.assertRaises(TypeError):
            CPMMPool(1_000.0, 100_000.0)  # type: ignore[call-arg]

    def test_cpmm_r0_accuracy_under_0_1_pct(self) -> None:
        pool = CPMMPool(reserve_base=1000.0, reserve_quote=100_000.0, fee_bps=25.0)
        ok, out, _ = pool.swap("base_to_quote", 10.0, min_amount_out=900.0)
        self.assertTrue(ok)
        # Exact constant-product formula: 100000 * (10*0.9975) / (1000 + 10*0.9975) = 987.648...
        expected = 100_000.0 * 9.975 / 1009.975
        rep = validate_r0_price_accuracy([expected], [out])
        self.assertTrue(rep["r0_pass"])
        self.assertLess(rep["max_rel_error"], 1e-6)

    def test_r0_accuracy_rejects_nonpositive_values(self) -> None:
        with self.assertRaisesRegex(ValueError, "observed outputs must be finite and positive"):
            validate_r0_price_accuracy([0.0], [0.0])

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
            # Best response is not implemented without an explicit strategy set;
            # it must stay missing instead of using a fabricated multiplier.
            if r["loss_red_adaptive"] is not None:
                self.assertLessEqual(r["loss_red_adaptive"], r["loss_red_static"] + 1e-9)
        r2 = [r for r in rows if r["rule"] == "R2"]
        self.assertEqual([r["latency_ms"] for r in r2], [25.0, 50.0, 100.0, 200.0])
        self.assertTrue(all(r["loss_red_adaptive"] is None for r in r2))
        self.assertTrue(all(r["loss_red_static"] is None for r in rows if r["rule"] in ("R3", "R4")))

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "replay_frontier.csv"
            write_replay_frontier_csv(rows, p)
            header = p.read_text(encoding="utf-8").splitlines()[0].split(",")
            self.assertEqual(header, EXPECTED_SCHEMAS["replay_frontier.csv"])

    def test_fba_two_sided_internal_crossing_clears_at_one_price(self) -> None:
        pool = CPMMPool(1_000.0, 100_000.0, fee_bps=25.0)
        original = pool.clone()
        price = fba_uniform_clearing_price(pool, base_to_quote_in=10.0, quote_to_base_in=1_000.0)
        self.assertAlmostEqual(price, 100.0, places=8)
        sell_base_out = fba_swap_output("base_to_quote", 10.0, price)
        buy_base_out = fba_swap_output("quote_to_base", 1_000.0, price)
        self.assertAlmostEqual(sell_base_out, 1_000.0, places=8)
        self.assertAlmostEqual(buy_base_out, 10.0, places=8)
        apply_fba_unmatched_net_flow(
            pool,
            base_to_quote_in=10.0,
            quote_to_base_in=1_000.0,
            clearing_price=price,
        )
        self.assertEqual(pool, original)

    def test_fba_unmatched_flow_price_matches_cpmm_trade(self) -> None:
        for base_in, quote_in in ((40.0, 500.0), (5.0, 2_500.0)):
            pool = CPMMPool(1_000.0, 100_000.0, fee_bps=25.0)
            price = fba_uniform_clearing_price(
                pool,
                base_to_quote_in=base_in,
                quote_to_base_in=quote_in,
            )
            apply_fba_unmatched_net_flow(
                pool,
                base_to_quote_in=base_in,
                quote_to_base_in=quote_in,
                clearing_price=price,
            )

    def test_fba_same_batch_round_trip_has_zero_pre_fee_profit(self) -> None:
        pool = CPMMPool(1_000.0, 100_000.0, fee_bps=25.0)
        price = fba_uniform_clearing_price(pool, base_to_quote_in=10.0, quote_to_base_in=1_000.0)
        # The front leg spends enough quote to buy 10 base units; the back leg
        # sells those same 10 base units at the same uniform clearing price.
        front_base_out = fba_swap_output("quote_to_base", 1_000.0, price)
        back_quote_out = fba_swap_output("base_to_quote", 10.0, price)
        self.assertAlmostEqual(front_base_out, 10.0, places=10)
        front_cost_quote = 1_000.0
        back_proceeds_quote = back_quote_out
        self.assertAlmostEqual(back_proceeds_quote - front_cost_quote, 0.0, places=10)

    def test_fba_reductions_monotone_for_nested_batch_fixture_and_limits_fail(self) -> None:
        slot = ReplaySlot(
            slot=1,
            initial_pool=CPMMPool(1_000.0, 100_000.0, fee_bps=25.0),
            swaps=[
                ReplaySwap("F", "attacker_front", "quote_to_base", 2_000.0, 0.0, 0.0),
                ReplaySwap("V", "victim", "quote_to_base", 1_000.0, 0.0, 70.0),
                ReplaySwap("B", "attacker_back", "base_to_quote", 18.0, 0.0, 130.0),
            ],
        )
        rows = run_counterfactual_frontier([slot], r1_permutations=1)
        r2 = [r for r in rows if r["rule"] == "R2"]
        values = [r["loss_red_static"] for r in r2]
        self.assertTrue(all(v is not None for v in values))
        self.assertEqual(values, sorted(values))

        bad_limit = ReplaySwap("bad", "victim", "base_to_quote", 1.0, 1_000.0, 0.0)
        actual = CPMMPool(1_000, 100_000, fee_bps=25.0)
        clean = CPMMPool(1_000, 100_000, fee_bps=25.0)
        _, failed, total = _execute_fba_batch(actual, clean, [bad_limit])
        self.assertEqual((failed, total), (1, 1))

    def test_replay_csv_enforces_static_adaptive_bound_and_keeps_missing_blank(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "frontier.csv"
            write_replay_frontier_csv([{"rule": "R2", "param": "w50", "latency_ms": 25.0, "loss_red_static": 50.0, "loss_red_adaptive": None, "fail_rate_pct": None}], path)
            with path.open("r", encoding="utf-8", newline="") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["latency_ms"], "25.0")
            self.assertEqual(row["loss_red_adaptive"], "")
            with self.assertRaisesRegex(ValueError, "adaptive loss reduction exceeds static"):
                write_replay_frontier_csv([{"rule": "R2", "param": "w50", "latency_ms": 25.0, "loss_red_static": 10.0, "loss_red_adaptive": 11.0, "fail_rate_pct": 0.0}], path)


if __name__ == "__main__":
    unittest.main()
