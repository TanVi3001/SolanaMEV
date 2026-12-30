"""Unit tests for pool-level swap extraction (no network, synthetic balances)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from swap_extractor_v2 import (  # noqa: E402
    SHARED_AUTHORITIES, VaultTracker, extract_swaps_from_range_dir, find_legs, is_on_curve,
    order_legs, parse_accounts,
)

# Program-derived vault owners (off curve) and ordinary wallets (on curve) seen on mainnet.
POOL_1 = "PjSRw24YC2VbLV9JkMsXsrqBGN1DevTy6DpwAimq64h"
POOL_2 = "Lkga4Y1MQe1XUi4zXVFZuqaz92pD1fVSpF1SPyumKrR"
USER = "7r79iCHYVaP8kxfDx4HjfjhpyXzu63JNp9Bvqt5VLD2c"
WALLET = "wH3Wk5X7WLCScgSzDoZvSTG3n9SKvBivXGDn3k5h2gx"
AUTH = next(iter(SHARED_AUTHORITIES))
A, B, C = "MintA", "MintB", "MintC"


def balances(rows, side):
    return json.dumps([{"accountIndex": i, "mint": m, "owner": o,
                        "uiTokenAmount": {"amount": str((pre, post)[side]), "decimals": 6}}
                       for i, o, m, pre, post in rows])


def accounts(rows):
    return parse_accounts(balances(rows, 0), balances(rows, 1))


class LegTests(unittest.TestCase):
    def test_curve_check(self):
        self.assertFalse(is_on_curve(POOL_1))
        self.assertFalse(is_on_curve(POOL_2))
        self.assertTrue(is_on_curve(USER))
        self.assertTrue(is_on_curve(WALLET))

    def test_single_hop_native_sol_user(self):
        # The user pays in native SOL, so only one token delta is visible on the user side.
        legs = find_legs(accounts([(1, USER, A, 0, 90), (2, POOL_1, A, 1000, 910), (3, POOL_1, B, 500, 550)]), USER)
        self.assertEqual([(l.owner, l.mint_in, l.amount_in, l.mint_out, l.amount_out) for l in legs],
                         [(POOL_1, B, 50, A, 90)])

    def test_multi_hop_and_route_order(self):
        rows = [(1, USER, A, 100, 0), (2, USER, C, 0, 40),
                (3, POOL_2, B, 900, 970), (4, POOL_2, C, 400, 360),
                (5, POOL_1, A, 800, 900), (6, POOL_1, B, 700, 630)]
        legs = order_legs(find_legs(accounts(rows), USER), {A})
        self.assertEqual([l.owner for l in legs], [POOL_1, POOL_2])

    def test_liquidity_change_is_not_a_swap(self):
        rows = [(1, USER, A, 100, 0), (2, USER, B, 100, 0), (3, POOL_1, A, 10, 110), (4, POOL_1, B, 10, 110)]
        self.assertEqual(find_legs(accounts(rows), USER), [])

    def test_other_wallet_is_not_a_pool(self):
        rows = [(1, USER, A, 100, 0), (2, USER, B, 0, 50), (3, WALLET, A, 0, 100), (4, WALLET, B, 50, 0)]
        self.assertEqual(find_legs(accounts(rows), USER), [])

    def test_shared_authority_two_pools(self):
        rows = [(1, AUTH, A, 100, 110), (2, AUTH, B, 200, 180), (3, AUTH, B, 300, 320), (4, AUTH, C, 400, 350)]
        legs = find_legs(accounts(rows), USER)
        self.assertEqual({l.accounts for l in legs}, {(1, 2), (3, 4)})

    def test_vault_tracker_follows_and_separates_pools(self):
        t = VaultTracker()
        ids = []
        for rows in ([(1, AUTH, A, 100, 110), (2, AUTH, B, 200, 180)],
                     [(5, AUTH, A, 900, 910), (6, AUTH, B, 800, 790)],   # same mints, other pool
                     [(1, AUTH, A, 110, 120), (2, AUTH, B, 180, 190)],   # liquidity added to the first
                     [(7, AUTH, A, 120, 130), (8, AUTH, B, 190, 170)]):  # first pool again
            acc = accounts(rows)
            v = t.step(acc)
            for leg in find_legs(acc, USER):
                ids.append(t.pools[t.pool_id(leg, v)])
        self.assertEqual(ids[0], ids[2])
        self.assertNotEqual(ids[0], ids[1])


class RangeTest(unittest.TestCase):
    def test_compact_tables_end_to_end(self):
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("pyarrow not installed")
        good = [(1, USER, A, 0, 90), (2, POOL_1, A, 1000, 910), (3, POOL_1, B, 500, 550)]
        tx = [dict(epoch=1, slot=10, tx_index=i, signature=s, transaction_status=st, fee_lamports=5000,
                   fee_payer=USER, block_time_unix=1, pre_token_balances_json=balances(good, 0),
                   post_token_balances_json=balances(good, 1))
              for i, (s, st) in enumerate([("ok", "success"), ("bad", "failed"), ("nodex", "success")])]
        sw = [dict(signature=s, protocol="Pump.fun", product="PumpSwap AMM", program_role="pool_venue", pool=None,
                   input_mint=None, output_mint=None, decode_status="unsupported") for s in ("ok", "bad")]
        with tempfile.TemporaryDirectory() as d:
            pq.write_table(pa.Table.from_pylist(tx), Path(d) / "transactions.parquet")
            pq.write_table(pa.Table.from_pylist(sw), Path(d) / "swaps.parquet")
            ev, st = extract_swaps_from_range_dir(Path(d))
        self.assertEqual([(e.signature, e.pool, e.protocol, e.trader) for e in ev], [("ok", POOL_1, "Pump.fun", USER)])
        self.assertEqual(st["transactions_failed"], 1)

    def test_rows_out_of_slot_order_keep_one_pool_id(self):
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("pyarrow not installed")
        steps = [(100, 110, 200, 180), (110, 120, 180, 165), (120, 130, 165, 150)]
        tx = []
        for k in (2, 0, 1):
            a0, a1, b0, b1 = steps[k]
            r = [(1, AUTH, A, a0, a1), (2, AUTH, B, b0, b1)]
            tx.append(dict(epoch=1, slot=10 + k, tx_index=0, signature=f"s{k}", transaction_status="success",
                           fee_lamports=5000, fee_payer=USER, block_time_unix=1,
                           pre_token_balances_json=balances(r, 0), post_token_balances_json=balances(r, 1)))
        sw = [dict(signature=f"s{k}", protocol="Raydium", product="AMM v4", program_role="pool_venue", pool=None,
                   input_mint=None, output_mint=None, decode_status="unsupported") for k in range(3)]
        with tempfile.TemporaryDirectory() as d:
            pq.write_table(pa.Table.from_pylist(tx), Path(d) / "transactions.parquet")
            pq.write_table(pa.Table.from_pylist(sw), Path(d) / "swaps.parquet")
            ev, _ = extract_swaps_from_range_dir(Path(d))
        self.assertEqual([e.slot for e in ev], [10, 11, 12])
        self.assertEqual(len({e.pool for e in ev}), 1)


if __name__ == "__main__":
    unittest.main()
