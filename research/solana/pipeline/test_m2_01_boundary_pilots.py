from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from prepare_m2_01_boundary_pilots import epoch_bounds, proposal_windows
from run_pilot import ParquetSink, pa, pq


SOLANA_ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = SOLANA_ROOT / "validation/research-window-proposal-20261114.json"


class M201BoundaryPilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.proposal = json.loads(PROPOSAL.read_text(encoding="utf-8"))

    def test_proposal_maps_to_eight_small_windows(self) -> None:
        windows = proposal_windows(self.proposal)
        self.assertEqual(len(windows), 8)
        self.assertEqual(sum(row["slot_count"] for row in windows), 1024)
        self.assertEqual(len({row["window_id"] for row in windows}), 8)

    def test_all_windows_stay_within_their_source_epoch(self) -> None:
        for row in proposal_windows(self.proposal):
            start, end = epoch_bounds(row["epoch"])
            self.assertGreaterEqual(row["start_slot_inclusive"], start)
            self.assertLessEqual(row["end_slot_exclusive"], end)

    def test_proposal_cannot_be_silently_treated_as_approved(self) -> None:
        altered = dict(self.proposal)
        altered["proposal_status"] = "APPROVED"
        with self.assertRaisesRegex(ValueError, "unapproved S-01"):
            proposal_windows(altered)

    def test_parquet_sink_flushes_with_configured_small_row_group(self) -> None:
        temp_root = SOLANA_ROOT / "data" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as temporary:
            path = Path(temporary) / "small-row-groups.parquet"
            schema = pa.schema([pa.field("slot", pa.int64())])
            sink = ParquetSink(path, schema, row_group_rows=2)
            sink.add([{"slot": 1}, {"slot": 2}])
            self.assertEqual(len(sink.buffer), 0)
            sink.add([{"slot": 3}])
            sink.close()
            parquet = pq.ParquetFile(path)
            self.assertEqual(parquet.metadata.num_rows, 3)
            self.assertEqual(parquet.metadata.num_row_groups, 2)


if __name__ == "__main__":
    unittest.main()
