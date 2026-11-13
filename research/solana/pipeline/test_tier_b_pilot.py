"""Unit tests for deterministic M2-02 pilot selection and buffer metadata."""

from __future__ import annotations

import copy
import unittest
from typing import Any

from tier_b_pilot import build_pilot_source_plan
from run_pilot import tier_b_row_metadata


def synthetic_inputs() -> tuple[dict[str, Any], dict[str, Any]]:
    strata = [f"q{index}" for index in range(1, 5)]
    manifest = {
        "schema_version": "m2-02.tier-b-sampling.v1",
        "sampling_design": {
            "cluster_size_slots": 64,
            "seed": 20261113,
            "strata": [{"stratum_id": stratum} for stratum in strata],
        },
        "selected_epochs": [],
    }
    windows = []
    for epoch, stratum in enumerate(strata, start=100):
        base = epoch * 10_000
        manifest["selected_epochs"].append({
            "epoch": epoch,
            "stratum_id": stratum,
            "epoch_inclusion_probability": 0.25,
            "cluster_inclusion_probability_given_epoch": 0.1,
            "sampled_cluster_runs": [{
                "cluster_start_inclusive": 1,
                "cluster_end_exclusive": 2,
            }],
            "buffer_cluster_runs": [
                {"cluster_start_inclusive": 0, "cluster_end_exclusive": 1},
                {"cluster_start_inclusive": 2, "cluster_end_exclusive": 3},
            ],
        })
        windows.extend([
            {
                "window_id": f"e{epoch}-c0-buffer",
                "cohort_id": "tier-b-boundary-buffer",
                "stratum": stratum,
                "epoch": epoch,
                "start_slot": base,
                "end_slot_exclusive": base + 64,
                "sampling_probability": None,
                "sampling_cluster_id": f"tier-b-buffer:e{epoch}:c0",
            },
            {
                "window_id": f"e{epoch}-c1-sample",
                "cohort_id": "tier-b-sampled",
                "stratum": stratum,
                "epoch": epoch,
                "start_slot": base + 64,
                "end_slot_exclusive": base + 128,
                "sampling_probability": 0.025,
                "sampling_cluster_id": f"tier-b:e{epoch}:c1",
            },
            {
                "window_id": f"e{epoch}-c2-buffer",
                "cohort_id": "tier-b-boundary-buffer",
                "stratum": stratum,
                "epoch": epoch,
                "start_slot": base + 128,
                "end_slot_exclusive": base + 192,
                "sampling_probability": None,
                "sampling_cluster_id": f"tier-b-buffer:e{epoch}:c2",
            },
        ])
    source_plan = {
        "schema_version": "j1.source-windows.v1",
        "sampling": {"seed": 20261113},
        "windows": windows,
    }
    return manifest, source_plan


class TierBPilotPlanTests(unittest.TestCase):
    def build(self, manifest: dict[str, Any], source_plan: dict[str, Any]) -> dict[str, Any]:
        return build_pilot_source_plan(
            manifest,
            source_plan,
            manifest_sha256="a" * 64,
            source_plan_sha256="b" * 64,
        )

    def test_selection_is_deterministic_and_keeps_all_four_strata(self) -> None:
        manifest, source_plan = synthetic_inputs()
        first = self.build(manifest, source_plan)
        second = self.build(copy.deepcopy(manifest), copy.deepcopy(source_plan))

        self.assertEqual(first, second)
        self.assertEqual(first["pilot_selection"]["strata_count"], 4)
        self.assertEqual(first["pilot_selection"]["sample_cluster_count"], 4)
        self.assertEqual(first["pilot_selection"]["buffer_cluster_count"], 8)
        self.assertEqual(first["pilot_selection"]["sample_slots"], 256)
        self.assertEqual(first["pilot_selection"]["buffer_slots"], 512)
        self.assertEqual(first["pilot_selection"]["total_requested_slots"], 768)

    def test_sample_probability_is_product_of_two_stages(self) -> None:
        manifest, source_plan = synthetic_inputs()
        plan = self.build(manifest, source_plan)
        samples = [row for row in plan["windows"] if not row["is_buffer"]]

        self.assertEqual(len(samples), 4)
        self.assertTrue(all(row["cohort_id"] == "tier-b-sampled" for row in samples))
        self.assertTrue(all(row["sampling_probability"] == 0.025 for row in samples))
        self.assertTrue(all(row["epoch_inclusion_probability"] == 0.25 for row in samples))
        self.assertTrue(all(row["cluster_inclusion_probability"] == 0.1 for row in samples))

    def test_buffers_have_no_sampling_probability_and_do_not_enter_sample_count(self) -> None:
        manifest, source_plan = synthetic_inputs()
        plan = self.build(manifest, source_plan)
        buffers = [row for row in plan["windows"] if row["is_buffer"]]

        self.assertEqual(len(buffers), 8)
        self.assertTrue(all(row["cohort_id"] == "tier-b-boundary-buffer" for row in buffers))
        self.assertTrue(all(row["sampling_probability"] is None for row in buffers))
        self.assertTrue(all(row["epoch_inclusion_probability"] is None for row in buffers))
        self.assertTrue(all(row["cluster_inclusion_probability"] is None for row in buffers))
        self.assertEqual(
            plan["pilot_selection"]["kind"],
            "pipeline_validation_only_not_an_independent_statistical_sample",
        )

    def test_missing_adjacent_buffer_is_rejected(self) -> None:
        manifest, source_plan = synthetic_inputs()
        source_plan["windows"] = [
            row for row in source_plan["windows"]
            if row["sampling_cluster_id"] != "tier-b-buffer:e100:c0"
        ]

        with self.assertRaisesRegex(ValueError, "required adjacent buffer is missing"):
            self.build(manifest, source_plan)

    def test_duplicate_epoch_cluster_window_is_rejected(self) -> None:
        manifest, source_plan = synthetic_inputs()
        source_plan["windows"].append(copy.deepcopy(source_plan["windows"][0]))

        with self.assertRaisesRegex(ValueError, "duplicate source window"):
            self.build(manifest, source_plan)

    def test_wrong_probability_is_rejected(self) -> None:
        manifest, source_plan = synthetic_inputs()
        sample = next(row for row in source_plan["windows"] if row["cohort_id"] == "tier-b-sampled")
        sample["sampling_probability"] = 0.1

        with self.assertRaisesRegex(ValueError, "overall inclusion probability mismatch"):
            self.build(manifest, source_plan)

    def test_wrong_sample_cohort_is_rejected(self) -> None:
        manifest, source_plan = synthetic_inputs()
        sample = next(row for row in source_plan["windows"] if row["cohort_id"] == "tier-b-sampled")
        sample["cohort_id"] = "tier-b-boundary-buffer"

        with self.assertRaisesRegex(ValueError, "invalid selected sample window"):
            self.build(manifest, source_plan)


class TierBRowMetadataTests(unittest.TestCase):
    def metadata(self, *, is_buffer: bool = False) -> dict[str, Any]:
        return {
            "epoch": 741,
            "window_start_slot": 320_112_256,
            "window_end_slot_exclusive": 320_112_320,
            "cluster_size_slots": 64,
            "cohort_id": "tier-b-boundary-buffer" if is_buffer else "tier-b-sampled",
            "cluster_id": "e741:c4",
            "is_buffer": is_buffer,
            "sampling_probability": None if is_buffer else 0.025,
            "epoch_inclusion_probability": None if is_buffer else 0.25,
            "cluster_inclusion_probability": None if is_buffer else 0.1,
        }

    def test_sample_metadata_is_preserved_as_row_columns(self) -> None:
        actual = tier_b_row_metadata(
            self.metadata(), epoch=741, start=320_112_256, end=320_112_320,
        )

        self.assertEqual(actual["cluster_id"], "e741:c4")
        self.assertEqual(actual["sampling_probability"], 0.025)
        self.assertEqual(actual["epoch_inclusion_probability"], 0.25)
        self.assertEqual(actual["cluster_inclusion_probability"], 0.1)
        self.assertEqual(actual["cohort_id"], "tier-b-sampled")
        self.assertIs(actual["is_buffer"], False)

    def test_buffer_metadata_keeps_sampling_weights_null(self) -> None:
        actual = tier_b_row_metadata(
            self.metadata(is_buffer=True), epoch=741,
            start=320_112_256, end=320_112_320,
        )

        self.assertEqual(actual["cohort_id"], "tier-b-boundary-buffer")
        self.assertIs(actual["is_buffer"], True)
        self.assertIsNone(actual["sampling_probability"])
        self.assertIsNone(actual["epoch_inclusion_probability"])
        self.assertIsNone(actual["cluster_inclusion_probability"])

    def test_non_tier_b_rows_receive_null_metadata(self) -> None:
        actual = tier_b_row_metadata(
            None, epoch=741, start=320_112_256, end=320_112_320,
        )

        self.assertTrue(all(value is None for value in actual.values()))

    def test_buffer_with_sample_probability_is_rejected(self) -> None:
        metadata = self.metadata(is_buffer=True)
        metadata["sampling_probability"] = 0.025

        with self.assertRaisesRegex(ValueError, "buffers must not carry sample inclusion probabilities"):
            tier_b_row_metadata(metadata, epoch=741, start=320_112_256, end=320_112_320)

    def test_mismatched_sample_probability_product_is_rejected(self) -> None:
        metadata = self.metadata()
        metadata["sampling_probability"] = 0.1

        with self.assertRaisesRegex(ValueError, "does not equal the two-stage product"):
            tier_b_row_metadata(metadata, epoch=741, start=320_112_256, end=320_112_320)

    def test_cohort_and_buffer_flag_must_agree(self) -> None:
        metadata = self.metadata(is_buffer=True)
        metadata["is_buffer"] = False

        with self.assertRaisesRegex(ValueError, "is_buffer does not agree with cohort_id"):
            tier_b_row_metadata(metadata, epoch=741, start=320_112_256, end=320_112_320)

    def test_window_epoch_and_cluster_boundaries_are_enforced(self) -> None:
        metadata = self.metadata()

        with self.assertRaisesRegex(ValueError, "epoch does not match"):
            tier_b_row_metadata(metadata, epoch=742, start=320_112_256, end=320_112_320)
        with self.assertRaisesRegex(ValueError, "slot boundaries do not match"):
            tier_b_row_metadata(metadata, epoch=741, start=320_112_257, end=320_112_320)
        metadata["window_end_slot_exclusive"] = 320_112_321
        with self.assertRaisesRegex(ValueError, "cluster_size_slots"):
            tier_b_row_metadata(metadata, epoch=741, start=320_112_256, end=320_112_321)


if __name__ == "__main__":
    unittest.main()
