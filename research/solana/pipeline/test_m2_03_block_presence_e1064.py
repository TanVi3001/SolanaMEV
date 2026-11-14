from __future__ import annotations

import unittest

from audit_m2_03_block_presence_e1064 import plan_chunks, summarize_slots


class ChunkPlanTests(unittest.TestCase):
    def test_inclusive_chunks_cover_half_open_range_without_overlap(self) -> None:
        chunks = plan_chunks(10, 36, 10)
        self.assertEqual(chunks, [(10, 19), (20, 29), (30, 35)])
        flattened = [slot for start, end in chunks for slot in range(start, end + 1)]
        self.assertEqual(flattened, list(range(10, 36)))

    def test_rejects_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            plan_chunks(10, 10, 1)
        with self.assertRaises(ValueError):
            plan_chunks(10, 20, 0)


class SlotSummaryTests(unittest.TestCase):
    def test_hash_and_count_are_order_independent(self) -> None:
        left = summarize_slots([11, 13, 12], 10, 20)
        right = summarize_slots([12, 11, 13], 10, 20)
        self.assertEqual(left, right)
        self.assertEqual(left["count"], 3)

    def test_rejects_duplicates_and_out_of_range(self) -> None:
        with self.assertRaises(ValueError):
            summarize_slots([11, 11], 10, 20)
        with self.assertRaises(ValueError):
            summarize_slots([9], 10, 20)

    def test_rejects_non_integer(self) -> None:
        with self.assertRaises(ValueError):
            summarize_slots([True], 10, 20)


if __name__ == "__main__":
    unittest.main()
