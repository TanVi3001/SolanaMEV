from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

PIPELINE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PIPELINE_ROOT))

from j1_jobs import (  # noqa: E402
    find_plan_range,
    plan_ranges,
    prepare_range_config,
    range_output_dir,
    read_json,
    sha256_file,
    state_paths,
    validate_local_range_settings,
    run_range,
)


class LocalRangeRuntimeTests(unittest.TestCase):
    def _range_item(self, config_path: Path) -> dict:
        return {
            "range_id": "r-test64",
            "cohort_id": "tier-b-sampled",
            "stratum": "tier-b-time-q1",
            "epoch": 741,
            "start_slot": 320113280,
            "end_slot_exclusive": 320113344,
            "requested_slots": 64,
            "source_config": str(config_path.resolve()),
            "source_config_sha256": sha256_file(config_path),
            "window_ids": ["w-test"],
            "sampling_probability": 0.01,
            "sampling_cluster_id": "tier-b:e741:c20",
            "cluster_id": "tier-b:e741:c20",
            "epoch_inclusion_probability": 0.1,
            "cluster_inclusion_probability": 0.1,
            "is_buffer": False,
        }

    def test_local_worker_and_batch_limits(self) -> None:
        for batch_size in (2, 3, 4):
            validate_local_range_settings(1, batch_size)
        for workers, batch_size in ((2, 4), (1, 1), (1, 5)):
            with self.subTest(workers=workers, batch_size=batch_size):
                with self.assertRaises(ValueError):
                    validate_local_range_settings(workers, batch_size)

    def test_runtime_override_is_deterministic_and_keeps_source_immutable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "epoch-741.json"
            original = {
                "epoch": 741,
                "start_slot": 320000000,
                "end_slot_exclusive": 320432000,
                "fetch_workers": 8,
                "retry_attempts": 4,
            }
            source.write_text(json.dumps(original), encoding="utf-8")
            source_before = source.read_bytes()
            item = self._range_item(source)

            runtime_path, runtime_sha = prepare_range_config(
                item, root / "data", "a" * 64,
                fetch_workers=1, fetch_batch_size_slots=4,
            )
            runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
            self.assertEqual(runtime["fetch_workers"], 1)
            self.assertEqual(runtime["fetch_batch_size_slots"], 4)
            self.assertEqual(source.read_bytes(), source_before)
            self.assertEqual(sha256_file(runtime_path), runtime_sha)

            same_path, same_sha = prepare_range_config(
                item, root / "data", "a" * 64,
                fetch_workers=1, fetch_batch_size_slots=4,
            )
            self.assertEqual(same_path, runtime_path)
            self.assertEqual(same_sha, runtime_sha)

            with self.assertRaises(FileExistsError):
                prepare_range_config(
                    item, root / "data", "a" * 64,
                    fetch_workers=1, fetch_batch_size_slots=3,
                )

    def test_range_lookup_requires_unique_planned_range(self) -> None:
        item = {"range_id": "r-test64"}
        plan = {"units": [{"unit_id": "u0", "ranges": [item]}]}
        unit, found = find_plan_range(plan, "r-test64")
        self.assertEqual(unit["unit_id"], "u0")
        self.assertIs(found, item)
        with self.assertRaises(ValueError):
            find_plan_range(plan, "r-missing")

    def test_run_range_checkpoint_resume_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source_config = root / "epoch-741.json"
            source_config.write_text(json.dumps({
                "epoch": 741,
                "start_slot": 320000000,
                "end_slot_exclusive": 320432000,
                "fetch_workers": 8,
            }), encoding="utf-8")
            source_plan = root / "source-windows.json"
            source_plan.write_text(json.dumps({
                "schema_version": "j1.source-windows.v1",
                "plan_id": "fixture-tier-b",
                "sampling": {
                    "cluster_size_slots": 64,
                    "seed": 20261113,
                },
                "windows": [{
                    "window_id": "sample-e741-c20",
                    "cohort_id": "tier-b-sampled",
                    "stratum": "tier-b-time-q1",
                    "epoch": 741,
                    "start_slot": 320113280,
                    "end_slot_exclusive": 320113344,
                    "source_config": str(source_config.resolve()),
                    "sampling_cluster_id": "tier-b:e741:c20",
                    "sampling_probability": 0.01,
                }],
            }), encoding="utf-8")
            plan_path = root / "job-plan.json"
            plan_ranges(source_plan, plan_path, unit_slots=10000, max_ranges=128)
            plan = read_json(plan_path)
            plan_sha256 = plan["plan_sha256"]
            sampling_manifest = root / "sampling-manifest.json"
            selected_epochs = [{
                "epoch": 741,
                "stratum_id": "tier-b-time-q1",
                "epoch_inclusion_probability": 0.1,
                "selected_epoch_count_in_stratum": 1,
                "frame_epoch_count_in_stratum": 10,
                "cluster_inclusion_probability_given_epoch": 0.1,
                "selected_cluster_count": 10,
                "cluster_count_in_epoch": 100,
                "overall_slot_inclusion_probability": 0.01,
                "sampled_cluster_runs": [{
                    "cluster_start_inclusive": 20,
                    "cluster_end_exclusive": 21,
                    "slot_start_inclusive": 320113280,
                    "slot_end_exclusive": 320113344,
                }],
                "buffer_cluster_runs": [],
            }]
            selected_epochs.extend({
                "epoch": 800 + index,
                "stratum_id": "tier-b-time-q2",
                "epoch_inclusion_probability": 0.1,
                "selected_epoch_count_in_stratum": 1,
                "frame_epoch_count_in_stratum": 10,
                "cluster_inclusion_probability_given_epoch": 0.1,
                "selected_cluster_count": 10,
                "cluster_count_in_epoch": 100,
                "overall_slot_inclusion_probability": 0.01,
                "sampled_cluster_runs": [],
                "buffer_cluster_runs": [],
            } for index in range(39))
            sampling_manifest.write_text(json.dumps({
                "schema_version": "m2-02.tier-b-sampling.v1",
                "sampling_design": {
                    "seed": 20261113,
                    "seed_namespace": "SolanaMEV-M2-02-v1",
                    "cluster_size_slots": 64,
                    "requested_epoch_count": 40,
                    "cluster_fraction_within_selected_epoch": "0.10",
                },
                "selected_epochs": selected_epochs,
            }), encoding="utf-8")
            sampling_manifest_sha256 = sha256_file(sampling_manifest)
            unit, item = next(
                (candidate_unit, candidate_range)
                for candidate_unit in plan["units"]
                for candidate_range in candidate_unit["ranges"]
            )
            data_root = root / "data"
            range_state_path, _ = state_paths(
                data_root, plan["plan_sha256"], f"range-{item['range_id']}"
            )
            output_path = range_output_dir(data_root, plan["plan_sha256"], item)

            with self.assertRaises(ValueError):
                run_range(
                    plan_path, "0" * 64, sampling_manifest,
                    sampling_manifest_sha256, item["range_id"], data_root,
                    max_attempts=2,
                )
            self.assertFalse(range_state_path.exists())
            with self.assertRaises(ValueError):
                run_range(
                    plan_path, plan_sha256, sampling_manifest,
                    "0" * 64, item["range_id"], data_root,
                    max_attempts=2,
                )
            self.assertFalse(range_state_path.exists())

            with patch("j1_jobs.run_one_range", side_effect=RuntimeError("fixture retry")):
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    status = run_range(
                        plan_path, plan_sha256, sampling_manifest,
                        sampling_manifest_sha256, item["range_id"], data_root,
                        max_attempts=2,
                    )
            self.assertEqual(status, 2)
            checkpoint = read_json(range_state_path)
            self.assertEqual(checkpoint["status"], "retry")
            self.assertEqual(checkpoint["attempts"], 1)
            self.assertEqual(checkpoint["tier_b_metadata_source"]["sampling_manifest_sha256"], sampling_manifest_sha256)
            runtime_config_path = (
                data_root / "raw" / "j1" / "configs" / f"plan={plan_sha256}" / f"{item['range_id']}.json"
            )
            runtime_config = read_json(runtime_config_path)
            self.assertEqual(runtime_config["fetch_workers"], 1)
            self.assertEqual(runtime_config["fetch_batch_size_slots"], 4)
            self.assertEqual(runtime_config["tier_b_metadata"]["cluster_id"], "e741:c20")
            self.assertEqual(
                runtime_config["tier_b_metadata_source"]["sampling_manifest_sha256"],
                sampling_manifest_sha256,
            )
            self.assertFalse(output_path.exists())

            def complete_range(*args, **kwargs):
                enriched_item = args[0]
                self.assertEqual(enriched_item["cluster_id"], "e741:c20")
                self.assertEqual(enriched_item["epoch_inclusion_probability"], 0.1)
                self.assertEqual(enriched_item["cluster_inclusion_probability"], 0.1)
                self.assertFalse(enriched_item["is_buffer"])
                checkpoint = read_json(range_state_path)
                output_path.mkdir(parents=True)
                return {
                    "range_id": item["range_id"],
                    "status": "done",
                    "runtime_config_sha256": checkpoint["runtime_config_sha256"],
                    "path": str(output_path),
                    "rows": {},
                }

            with patch("j1_jobs.run_one_range", side_effect=complete_range):
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    status = run_range(
                        plan_path, plan_sha256, sampling_manifest,
                        sampling_manifest_sha256, item["range_id"], data_root,
                        max_attempts=2,
                    )
            self.assertEqual(status, 0)
            checkpoint = read_json(range_state_path)
            self.assertEqual(checkpoint["status"], "done")
            self.assertEqual(checkpoint["attempts"], 2)
            self.assertEqual(checkpoint["fetch_workers"], 1)
            self.assertEqual(checkpoint["fetch_batch_size_slots"], 4)

            with patch("j1_jobs.run_one_range", return_value={
                "range_id": item["range_id"],
                "status": "already_complete",
                "runtime_config_sha256": checkpoint["runtime_config_sha256"],
                "path": str(output_path),
                "rows": {},
            }) as run_mock:
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    status = run_range(
                        plan_path, plan_sha256, sampling_manifest,
                        sampling_manifest_sha256, item["range_id"], data_root,
                        max_attempts=2,
                    )
            self.assertEqual(status, 0)
            self.assertEqual(run_mock.call_count, 1)
            self.assertEqual(read_json(range_state_path)["attempts"], 2)


if __name__ == "__main__":
    unittest.main()
