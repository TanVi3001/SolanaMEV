from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from probe_validblocks_e1064_scope import (
    ProbeError,
    summarize_epoch_catalog,
    summarize_live_page,
    summarize_slot_index,
)


class ValidBlocksE1064ScopeTests(unittest.TestCase):
    def test_epoch_catalog_checks_exact_bounds(self) -> None:
        result = summarize_epoch_catalog({"epochs": [{
            "epoch": 1064,
            "totalBlocks": 430364,
            "startSlot": 459648000,
            "lastSlot": 460079999,
            "sealed": True,
            "live": False,
        }]})
        self.assertEqual(result["total_blocks"], 430364)
        self.assertTrue(result["sealed"])

    def test_live_page_reports_response_limit_and_scope(self) -> None:
        result = summarize_live_page({
            "epoch": 1064,
            "page": 1,
            "totalBlocks": 430364,
            "totalBlocksAll": 430364,
            "totalPages": 861,
            "blocks": [{"slot": 460079999}, {"slot": 460079497}],
        })
        self.assertEqual(result["returned_rows"], 2)
        self.assertTrue(result["response_rows_below_requested_limit"])
        self.assertEqual(result["implied_page_size_from_total_pages"], 500)

    def test_live_page_rejects_out_of_epoch_rows(self) -> None:
        with self.assertRaisesRegex(ProbeError, "outside e1064"):
            summarize_live_page({
                "epoch": 1064,
                "page": 1,
                "totalBlocks": 1,
                "totalBlocksAll": 1,
                "totalPages": 1,
                "blocks": [{"slot": 459647999}],
            })

    def test_slot_index_separates_boundary_and_in_epoch_counts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "slots.txt"
            path.write_text("459647999\n459648000\n459648001\n460079999\n460080000\n", encoding="ascii")
            result = summarize_slot_index(path)
        self.assertEqual(result["rows"], 5)
        self.assertEqual(result["unique_slots"], 5)
        self.assertEqual(result["in_epoch_block_slots"], 3)
        self.assertEqual(result["outside_epoch_boundary_rows"], 2)

    def test_slot_index_counts_duplicate_rows(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "slots.txt"
            path.write_text("459648000\n459648000\n", encoding="ascii")
            result = summarize_slot_index(path)
        self.assertEqual(result["duplicate_rows"], 1)


if __name__ == "__main__":
    unittest.main()
