from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


JOBS = Path(__file__).resolve().parent


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MAPPER = load_module("build_paper_values", JOBS / "build_paper_values.py")
INGEST = load_module("ingest_m5_v310_results", JOBS / "ingest_m5_v310_results.py")


def synthetic_m5() -> dict:
    models = INGEST.EXPECTED_MODELS
    splits = INGEST.EXPECTED_SPLITS
    summary = []
    for mi, model in enumerate(models):
        for si, split in enumerate(splits):
            mean = 0.40 + mi * 0.01 + si * 0.005
            summary.append({
                "model": model,
                "split": split,
                "auprc_mean": mean,
                "auprc_lo": mean - 0.01,
                "auprc_hi": mean + 0.01,
                "macro_f1_mean": 0.50 + mi * 0.01,
                "recall_mean": 0.20 + si * 0.05,
            })
    return {
        "trainer_version": INGEST.EXPECTED_TRAINER,
        "device": "cuda",
        "cuda_name": "NVIDIA H200 MIG 2g.35gb",
        "n_wallets": 195560,
        "compute_budget": {"elapsed_seconds": 28596.46, "cost_fp_gpu_h": 7.9435, "peak_vram_mb": 6193.52},
        "summary": summary,
        "wilcoxon_holm_vs_hgt": [],
    }


class M5IngestionTests(unittest.TestCase):
    def test_semantic_ingestion_emits_only_exact_model_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "m5.json"
            output = root / "step3.jsonl"
            audit = root / "audit.json"
            source.write_text(json.dumps(synthetic_m5()), encoding="utf-8")
            report = INGEST.ingest(source, output, require_known_hash=False, audit_path=audit)
            rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
            by_key = {row["key"]: row for row in rows}
            self.assertEqual(len(rows), 17)
            self.assertEqual(set(rows[0]), set(MAPPER.APPROVED_RESULT_FIELDS))
            self.assertEqual(by_key["fp_ours_in"]["value"], "0.430")
            self.assertEqual(by_key["fp_ours_ood"]["value"], "0.435")
            self.assertEqual(by_key["fp_ours_unseen"]["value"], "30.0")
            self.assertEqual(by_key["fp_ours_f1"]["value"], "53.0")
            self.assertEqual(by_key["cost_fp_2g_h"]["value"], "7.94")
            self.assertNotIn("fp_sandwatch_ood", by_key)
            self.assertNotIn("fp_heur_ood", by_key)
            self.assertNotIn("fp_gat_ood", by_key)
            self.assertEqual(report["summary_rows"], 28)

    def test_m5_ingestion_fails_closed_on_missing_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = synthetic_m5()
            data["summary"].pop()
            source = root / "m5.json"
            source.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "exactly one row"):
                INGEST.ingest(source, root / "step3.jsonl", require_known_hash=False, audit_path=root / "audit.json")

    def test_approved_result_loader_rejects_duplicate_keys_across_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = {"key": "fp_ours_in", "value": "0.400", "run": "test", "commit": "abc", "machine": "test"}
            p1, p2 = root / "one.jsonl", root / "two.jsonl"
            encoded = json.dumps(row, separators=(",", ":")) + "\n"
            p1.write_text(encoded, encoding="utf-8")
            p2.write_text(encoded, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate result key"):
                MAPPER.collect_approved_result_jsonls([p1, p2], allowed_keys={"fp_ours_in"})

    def test_approved_result_loader_rejects_non_paper_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.jsonl"
            row = {"key": "fp_sandwatch_ood", "value": "0.2", "run": "test", "commit": "abc", "machine": "test"}
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unknown paper key"):
                MAPPER.collect_approved_result_jsonls([path], allowed_keys={"fp_ours_ood"})

    def test_cli_accepts_step3_jsonl_and_maps_it_in_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            values = root / "values.tex"
            values.write_text("\\pqdef{fp_ours_in}{mock}{0.1}\n", encoding="utf-8")
            step1, step2, step3, step4, step5 = [root / f"step{i}.jsonl" for i in range(1, 6)]
            step3.write_text(
                json.dumps({"key": "fp_ours_in", "value": "0.296", "run": "test", "commit": "abc", "machine": "test"}) + "\n",
                encoding="utf-8",
            )
            report_path = root / "report.json"
            argv = [
                "build_paper_values.py", "--values-tex", str(values),
                "--step1-results-jsonl", str(step1), "--step2-results-jsonl", str(step2),
                "--step3-results-jsonl", str(step3), "--step4-results-jsonl", str(step4),
                "--step5-results-jsonl", str(step5), "--report-json", str(report_path),
            ]
            old_argv = sys.argv
            try:
                sys.argv = argv
                self.assertEqual(MAPPER.main(), 0)
            finally:
                sys.argv = old_argv
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(report["values_tex_unchanged"])
            self.assertEqual(report["mapped_approved_result_count"], 1)
            self.assertEqual(report["proposed_mappings"][0]["proposed_value"], "0.296")
            self.assertTrue(any(item["path"] == step3.as_posix() and item["rows"] == 1 for item in report["input_result_files"]))


if __name__ == "__main__":
    unittest.main()
