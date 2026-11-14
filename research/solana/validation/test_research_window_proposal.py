from __future__ import annotations

import json
import unittest
from pathlib import Path

from build_research_window_proposal import build_proposal, epoch_range


ROOT = Path(__file__).resolve().parents[3]
TIMELINE = ROOT / "research/solana/validation/protocol-timeline-20261113.json"
EPOCH_SCHEDULE = ROOT / "research/solana/validation/m1-05-tier-a-car-sizes-20261113.json"


class ResearchWindowProposalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.timeline = json.loads(TIMELINE.read_text(encoding="utf-8"))
        cls.schedule = json.loads(EPOCH_SCHEDULE.read_text(encoding="utf-8"))
        cls.proposal = build_proposal(cls.timeline, cls.schedule, "timeline", "schedule")

    def test_verified_slot_time_boundaries_match_epoch_starts(self) -> None:
        expected = {1020: 440640000, 1024: 442368000, 1037: 447984000, 1053: 454896000}
        actual = {event["effect_epoch"]: event["runtime_effect_start_slot"] for event in self.proposal["slot_time_milestones"]}
        self.assertEqual(actual, expected)

    def test_each_bounded_pilot_is_split_and_stays_inside_its_epoch(self) -> None:
        for event in self.proposal["slot_time_milestones"]:
            pre, post = event["bounded_engineering_pilot"]
            boundary = event["runtime_effect_start_slot"]
            self.assertEqual(pre["end_slot_exclusive"], boundary)
            self.assertEqual(post["start_slot_inclusive"], boundary)
            self.assertEqual(pre["slot_count"], 128)
            self.assertEqual(post["slot_count"], 128)
            pre_bounds = epoch_range(pre["epoch"], 432000)
            post_bounds = epoch_range(post["epoch"], 432000)
            self.assertGreaterEqual(pre["start_slot_inclusive"], pre_bounds["start_slot_inclusive"])
            self.assertLessEqual(pre["end_slot_exclusive"], pre_bounds["end_slot_exclusive"])
            self.assertGreaterEqual(post["start_slot_inclusive"], post_bounds["start_slot_inclusive"])
            self.assertLessEqual(post["end_slot_exclusive"], post_bounds["end_slot_exclusive"])

    def test_alpenglow_handoff_is_distinct_from_feature_gate(self) -> None:
        alpenglow = self.proposal["alpenglow"]
        self.assertEqual(alpenglow["feature_gate_slot"], 459648000)
        self.assertEqual(alpenglow["consensus_handoff_slot"], 459653000)
        self.assertTrue(alpenglow["bounded_engineering_pilot"]["already_collected"])

    def test_bam_announcement_does_not_create_treatment_window(self) -> None:
        self.assertEqual(self.proposal["bam"]["candidate_epoch_from_date_mapping"], 854)
        self.assertEqual(self.proposal["bam"]["treatment_start_status"], "UNKNOWN_NOT_VERIFIED")
        self.assertFalse(self.proposal["bam"]["window_proposed"])
        self.assertEqual(self.proposal["proposal_status"], "PROPOSED_NOT_APPROVED")


if __name__ == "__main__":
    unittest.main()
