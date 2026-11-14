from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from verify_m2_01_pilot_reruns import table_comparison


SOLANA_ROOT = Path(__file__).resolve().parents[1]


class M201BoundaryComparisonTests(unittest.TestCase):
    def test_streamed_fingerprint_comparison_detects_null_and_value_differences(self) -> None:
        temp_root = SOLANA_ROOT / "data" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as temporary:
            base = Path(temporary)
            left_dir, right_dir = base / "left", base / "right"
            left_dir.mkdir()
            right_dir.mkdir()
            pq.write_table(pa.table({"slot": [1, 2, 3], "value": [None, 1, 2]}), left_dir / "slots.parquet")
            pq.write_table(pa.table({"slot": [1, 2, 3], "value": [7, 1, 3]}), right_dir / "slots.parquet")
            comparison = table_comparison(left_dir, right_dir, "slots")
            self.assertFalse(comparison["common_columns_data_equal"])
            self.assertEqual(comparison["mismatched_fingerprint_rows"], 2)
            self.assertEqual(comparison["comparison_method"].split(";")[0], "stream rows in 4096-row batches")


if __name__ == "__main__":
    unittest.main()
