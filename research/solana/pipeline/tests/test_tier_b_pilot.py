from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PIPELINE_ROOT.parent
sys.path.insert(0, str(PIPELINE_ROOT))

from j1_jobs import plan_ranges, prepare_range_config, verify_tier_b_parquet  # noqa: E402
from run_pilot import PARSER_VERSION, tier_b_row_metadata  # noqa: E402
from schemas import SCHEMA_VERSION, arrow_schemas  # noqa: E402
from tier_b_pilot import build_pilot_source_plan  # noqa: E402


def fixture_inputs() -> tuple[dict, dict]:
    strata = [f"tier-b-time-q{i}" for i in range(1, 5)]
    manifest = {
        "schema_version": "m2-02.tier-b-sampling.v1",
        "sampling_design": {
            "seed": 20261113,
            "cluster_size_slots": 64,
            "strata": [{"stratum_id": value} for value in strata],
        },
        "selected_epochs": [],
    }
    windows = []
    for index, stratum in enumerate(strata):
        epoch = (741, 835, 911, 1000)[index]
        cluster = 5 + index
        p_epoch = (10 / 87) if index < 3 else (10 / 88)
        p_cluster = 0.1
        sample_start = epoch * 432000 + cluster * 64
        manifest["selected_epochs"].append({
            "epoch": epoch,
            "stratum_id": stratum,
            "epoch_inclusion_probability": p_epoch,
            "cluster_inclusion_probability_given_epoch": p_cluster,
            "sampled_cluster_runs": [{
                "cluster_start_inclusive": cluster,
                "cluster_end_exclusive": cluster + 1,
            }],
            "buffer_cluster_runs": [
                {"cluster_start_inclusive": cluster - 1, "cluster_end_exclusive": cluster},
                {"cluster_start_inclusive": cluster + 1, "cluster_end_exclusive": cluster + 2},
            ],
        })
        for number, cohort, start in (
            (cluster - 1, "tier-b-boundary-buffer", sample_start - 64),
            (cluster, "tier-b-sampled", sample_start),
            (cluster + 1, "tier-b-boundary-buffer", sample_start + 64),
        ):
            prefix = "tier-b" if cohort == "tier-b-sampled" else "tier-b-buffer"
            windows.append({
                "window_id": f"{cohort}-e{epoch}-c{number}",
                "epoch": epoch,
                "stratum": stratum,
                "cohort_id": cohort,
                "start_slot": start,
                "end_slot_exclusive": start + 64,
                "sampling_probability": p_epoch * p_cluster if cohort == "tier-b-sampled" else None,
                "sampling_cluster_id": f"{prefix}:e{epoch}:c{number}",
                "source_config": "placeholder.json",
            })
    source_plan = {
        "schema_version": "j1.source-windows.v1",
        "plan_id": "fixture",
        "sampling": {"seed": 20261113, "cluster_size_slots": 64},
        "windows": windows,
    }
    return manifest, source_plan


class TestTierBPilotSelection(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest, self.source_plan = fixture_inputs()

    def test_reproducible_four_strata_and_adjacent_buffers(self) -> None:
        first = build_pilot_source_plan(self.manifest, self.source_plan, manifest_sha256="m" * 64, source_plan_sha256="s" * 64)
        second = build_pilot_source_plan(self.manifest, self.source_plan, manifest_sha256="m" * 64, source_plan_sha256="s" * 64)
        self.assertEqual(first, second)
        self.assertEqual(len(first["windows"]), 12)
        self.assertEqual(first["pilot_selection"]["sample_slots"], 256)
        self.assertEqual(first["pilot_selection"]["buffer_slots"], 512)
        self.assertEqual(first["pilot_selection"]["total_requested_slots"], 768)
        self.assertEqual(sum(not row["is_buffer"] for row in first["windows"]), 4)
        self.assertEqual(sum(row["is_buffer"] for row in first["windows"]), 8)
        for epoch in (741, 835, 911, 1000):
            rows = [row for row in first["windows"] if row["epoch"] == epoch]
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[1]["cohort_id"], "tier-b-sampled")
            self.assertEqual(rows[0]["end_slot_exclusive"], rows[1]["start_slot"])
            self.assertEqual(rows[1]["end_slot_exclusive"], rows[2]["start_slot"])

    def test_buffers_have_no_probability_and_sample_product_is_exact(self) -> None:
        result = build_pilot_source_plan(self.manifest, self.source_plan, manifest_sha256="m" * 64, source_plan_sha256="s" * 64)
        for row in result["windows"]:
            if row["is_buffer"]:
                self.assertIsNone(row["sampling_probability"])
                self.assertIsNone(row["epoch_inclusion_probability"])
                self.assertIsNone(row["cluster_inclusion_probability"])
            else:
                self.assertAlmostEqual(
                    row["sampling_probability"],
                    row["epoch_inclusion_probability"] * row["cluster_inclusion_probability"],
                )

    def test_inconsistent_sample_probability_is_rejected(self) -> None:
        self.source_plan["windows"] = [
            row | {"sampling_probability": 0.5}
            if row["cohort_id"] == "tier-b-sampled" and row["epoch"] == 741
            else row
            for row in self.source_plan["windows"]
        ]
        with self.assertRaisesRegex(ValueError, "overall inclusion probability mismatch"):
            build_pilot_source_plan(self.manifest, self.source_plan, manifest_sha256="m" * 64, source_plan_sha256="s" * 64)

    def test_missing_adjacent_manifest_buffer_is_rejected(self) -> None:
        self.source_plan["windows"] = [
            row for row in self.source_plan["windows"]
            if row["sampling_cluster_id"] != "tier-b-buffer:e741:c4"
        ]
        with self.assertRaisesRegex(ValueError, "required adjacent buffer"):
            build_pilot_source_plan(self.manifest, self.source_plan, manifest_sha256="m" * 64, source_plan_sha256="s" * 64)


class TestTierBPipelineIntegration(unittest.TestCase):
    def test_sampling_to_j1_range_config_preserves_provenance(self) -> None:
        import os

        temp_base = PROJECT_ROOT / "data" / "tmp"
        temp_base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_base) as directory:
            root = Path(directory)
            manifest, source_plan = fixture_inputs()
            configs = {}
            for epoch in (741, 835, 911, 1000):
                source_config = root / f"epoch-{epoch}.json"
                source_config.write_text(json.dumps({
                    "epoch": epoch,
                    "start_slot": epoch * 432000,
                    "end_slot_exclusive": (epoch + 1) * 432000,
                    "source_base_url": "https://fixture.invalid",
                }), encoding="utf-8")
                configs[epoch] = str(source_config)
            for window in source_plan["windows"]:
                window["source_config"] = configs[window["epoch"]]
            pilot = build_pilot_source_plan(manifest, source_plan, manifest_sha256="m" * 64, source_plan_sha256="s" * 64)
            pilot["sampling"]["tier_b_metadata_schema_version"] = "m2-02.tier-b-row-metadata.v1"
            pilot_path = root / "pilot-source-windows.json"
            pilot_path.write_text(json.dumps(pilot), encoding="utf-8")
            job_plan_path = root / "pilot-job-plan.json"
            result = plan_ranges(pilot_path, job_plan_path, 10000, 128)
            self.assertEqual(result["status"], "created")
            job_plan = json.loads(job_plan_path.read_text(encoding="utf-8"))
            sample_item = next(
                item for unit in job_plan["units"] for item in unit["ranges"]
                if item["cohort_id"] == "tier-b-sampled"
            )
            runtime_config, _ = prepare_range_config(sample_item, root, job_plan["plan_sha256"])
            config = json.loads(runtime_config.read_text(encoding="utf-8"))
            self.assertEqual(config["tier_b_metadata"]["cluster_id"], sample_item["cluster_id"])
            self.assertFalse(config["tier_b_metadata"]["is_buffer"])
            self.assertAlmostEqual(
                config["tier_b_metadata"]["sampling_probability"],
                config["tier_b_metadata"]["epoch_inclusion_probability"]
                * config["tier_b_metadata"]["cluster_inclusion_probability"],
            )
            self.assertEqual(config["tier_b_metadata"]["window_start_slot"], sample_item["start_slot"])
            buffer_item = next(
                item for unit in job_plan["units"] for item in unit["ranges"]
                if item["cohort_id"] == "tier-b-boundary-buffer"
            )
            buffer_config_path, _ = prepare_range_config(buffer_item, root, job_plan["plan_sha256"])
            buffer_config = json.loads(buffer_config_path.read_text(encoding="utf-8"))
            self.assertTrue(buffer_config["tier_b_metadata"]["is_buffer"])
            self.assertIsNone(buffer_config["tier_b_metadata"]["sampling_probability"])
            self.assertIsNone(buffer_config["tier_b_metadata"]["epoch_inclusion_probability"])
            self.assertIsNone(buffer_config["tier_b_metadata"]["cluster_inclusion_probability"])

    def test_parquet_metadata_schema_and_row_validation(self) -> None:
        import pyarrow as pa
        import pyarrow.parquet as pq

        self.assertEqual(SCHEMA_VERSION, "1.1.0")
        self.assertEqual(PARSER_VERSION, "solmev-run-pilot/1.1.0")
        schemas = arrow_schemas(pa)
        expected = {
            "cluster_id": "e741:c5",
            "sampling_probability": 10 / 87 * 0.1,
            "epoch_inclusion_probability": 10 / 87,
            "cluster_inclusion_probability": 0.1,
            "cohort_id": "tier-b-sampled",
            "is_buffer": False,
        }
        self.assertIn("is_buffer", schemas["slots"].names)
        row = {"cluster_id": "e741:c5", "cohort_id": "tier-b-sampled", "is_buffer": False}
        self.assertEqual(
            tier_b_row_metadata({
                **expected, "epoch": 741, "window_start_slot": 320112320,
                "window_end_slot_exclusive": 320112384, "cluster_size_slots": 64,
            }, epoch=741, start=320112320, end=320112384),
            expected,
        )
        temp_base = PROJECT_ROOT / "data" / "tmp"
        temp_base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_base) as directory:
            path = Path(directory) / "slots.parquet"
            table = pa.Table.from_pylist([row | expected], schema=schemas["slots"])
            pq.write_table(table, path)
            verify_tier_b_parquet(path, expected)
            with self.assertRaisesRegex(ValueError, "Tier-B is_buffer mismatch"):
                verify_tier_b_parquet(path, expected | {"is_buffer": True})


if __name__ == "__main__":
    unittest.main()
