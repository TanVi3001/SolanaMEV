"""Offline validation tests for the M2-03 leader-schedule QC contract."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import leader_schedule


def valid_rows(epoch: int = 1064) -> list[dict[str, object]]:
    rows = []
    for slot in range(100, 104):
        leader_index = (slot - 100) // 2
        rows.append({
            "epoch": epoch,
            "slot": slot,
            "vote_pubkey": f"vote-{leader_index}",
            "node_pubkey": f"node-{leader_index}",
            "vintage_epoch_stakes_key": epoch,
            "vintage_captured_at_epoch": epoch - 1,
        })
    return rows


class LeaderScheduleValidationTests(unittest.TestCase):
    def validate(self, rows: list[dict[str, object]], observed_slots: set[int] | None = None):
        with tempfile.TemporaryDirectory(prefix="m2-03-leader-qc-") as tmp:
            path = Path(tmp) / "schedule.json"
            path.write_text(json.dumps(rows), encoding="utf-8")
            return leader_schedule.validate_source_rows(
                path,
                epoch=1064,
                expected_slots=4,
                observed_slots=observed_slots or set(),
            )

    def test_contiguous_assignments_and_boundary_overlap_are_reported(self):
        qc = self.validate(valid_rows(), {99, 100, 102, 103})

        self.assertEqual(qc["row_count"], 4)
        self.assertEqual(qc["unique_assigned_slots"], 4)
        self.assertEqual(qc["schedule_gap_count"], 0)
        self.assertEqual(qc["archive_slot_index_outside_schedule_count"], 1)
        self.assertEqual(qc["archive_slot_index_outside_schedule_sample"], [99])
        self.assertEqual(qc["scheduled_slots_with_archived_block"], 3)
        self.assertEqual(qc["scheduled_slots_without_archived_block"], 1)
        self.assertEqual(qc["scheduled_leader_count"], 2)

    def test_duplicate_assigned_slot_is_rejected(self):
        rows = valid_rows()
        rows[1]["slot"] = rows[0]["slot"]

        with self.assertRaisesRegex(ValueError, "duplicate assigned slot"):
            self.validate(rows)

    def test_wrong_epoch_is_rejected(self):
        rows = valid_rows()
        rows[2]["epoch"] = 1063

        with self.assertRaisesRegex(ValueError, "rows carry a different epoch"):
            self.validate(rows)

    def test_wrong_stake_vintage_is_rejected(self):
        rows = valid_rows()
        rows[0]["vintage_captured_at_epoch"] = 1062

        with self.assertRaisesRegex(ValueError, "unexpected stake vintage"):
            self.validate(rows)

    def test_vote_account_mapping_to_multiple_nodes_is_rejected(self):
        rows = valid_rows()
        rows[1]["node_pubkey"] = "node-unexpected"

        with self.assertRaisesRegex(ValueError, "multiple node identities"):
            self.validate(rows)

    def test_missing_assignment_is_rejected(self):
        rows = valid_rows()
        rows.pop(1)

        with self.assertRaisesRegex(ValueError, "expected 4 schedule rows"):
            self.validate(rows)

    def test_null_leader_identity_is_rejected(self):
        rows = valid_rows()
        rows[1]["node_pubkey"] = None

        with self.assertRaisesRegex(ValueError, "non-null string"):
            self.validate(rows)

    def test_non_object_row_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="m2-03-leader-qc-") as tmp:
            path = Path(tmp) / "schedule.json"
            path.write_text('[1]', encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "non-object row"):
                list(leader_schedule.iter_json_array(path))


if __name__ == "__main__":
    unittest.main()
