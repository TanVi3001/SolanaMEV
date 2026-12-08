"""Unit tests for the pure-stdlib CPU rule-based heuristic baseline (`fp_heur_*`)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

JOBS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(JOBS_DIR))

from run_m5_heuristic_baseline import evaluate_bundle, make_synthetic_bundle, write_outputs  # noqa: E402


class TestM5HeuristicBaseline(unittest.TestCase):
    def test_synthetic_bundle_produces_four_schema_valid_keys(self) -> None:
        bundle = make_synthetic_bundle()
        report = evaluate_bundle(bundle)
        self.assertEqual(report["n_wallets"], 240)
        self.assertEqual(report["n_seeds"], 5)
        self.assertEqual(len(report["summary"]), 4)
        self.assertEqual(
            set(report["paper_keys"]),
            {"fp_heur_in", "fp_heur_ood", "fp_heur_unseen", "fp_heur_f1"},
        )
        # On the synthetic bundle, bots have stronger fee/tip/cadence signals than random (~0.25)
        self.assertGreater(float(report["paper_keys"]["fp_heur_in"]), 0.5)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            meta = write_outputs(
                report,
                out_dir,
                run_id="unit-test-heur",
                commit="0000000",
                machine="test-host",
            )
            jsonl_path = Path(meta["jsonl_path"])
            rows = [json.loads(line) for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(rows), 4)
            for row in rows:
                self.assertEqual(list(row), ["key", "value", "run", "commit", "machine"])
            self.assertTrue((out_dir / "table4_heuristic_results.json.sha256").is_file())
            self.assertTrue((out_dir / "step3_m5_heur_real.jsonl.sha256").is_file())


if __name__ == "__main__":
    unittest.main()
