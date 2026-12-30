import unittest

from m3_09_strict_round_trip import WSOL, Ev, round_trips, tier


def ev(txi, who, buy, sol, tok, slot=10, legs=1, fee=5000):
    a = (WSOL, sol, "T", tok) if buy else ("T", tok, WSOL, sol)
    return Ev(slot, txi, f"s{slot}-{txi}", who, who, "P", *a, fee, legs, "x")


def tiers(es):
    return [tier(es, r) for r in round_trips(es, 8)]


class T(unittest.TestCase):
    base = [ev(1, "A", 1, 10**9, 1000), ev(2, "V", 1, 10**9, 900), ev(3, "A", 0, 11 * 10**8, 1000)]

    def test_classic(self):
        self.assertEqual(tiers(self.base), ["same_slot_adjacent"])

    def test_rejected(self):
        a, v, b = self.base
        self.assertEqual(tiers([a, ev(2, "V", 0, 10**9, 900), b]), [None])               # nobody harmed
        self.assertEqual(tiers([a, v, ev(3, "A", 0, 10**9 + 9000, 1000)]), [None])       # fees exceed profit
        self.assertEqual(tiers([a, v, ev(3, "A", 0, 11 * 10**8, 1005)]), [None])         # sells more than it bought
        self.assertEqual(tiers([a, v, ev(3, "A", 0, 11 * 10**8, 1000, legs=2)]), [None])  # part of a route
        self.assertEqual(tiers([a, v, ev(3, "B", 0, 11 * 10**8, 1000)]), [])             # other wallet

    def test_tiers(self):
        a, v, b = self.base
        self.assertEqual(tiers([a, ev(40, "V", 1, 10**9, 900), ev(41, "A", 0, 11 * 10**8, 1000)]), ["same_slot_distant"])
        self.assertEqual(tiers([a, v, ev(3, "A", 0, 11 * 10**8, 1000, slot=11)]), ["span_1"])
        self.assertEqual(tiers([a, v, ev(3, "A", 0, 11 * 10**8, 1000, slot=19)]), [])

    def test_split_legs_and_single_use(self):
        es = [ev(1, "A", 1, 5 * 10**8, 500), ev(2, "A", 1, 5 * 10**8, 500), ev(3, "V", 1, 10**9, 900),
              ev(4, "A", 0, 6 * 10**8, 500), ev(5, "A", 0, 6 * 10**8, 500)]
        self.assertEqual(tiers(es), ["same_slot_adjacent"])


if __name__ == "__main__":
    unittest.main()
