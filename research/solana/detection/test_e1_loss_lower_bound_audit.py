from __future__ import annotations

import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from research.solana.detection.e1_loss_lower_bound_audit import (
    append_result_rows,
    format_lower_bound_usd_m,
)


class LowerBoundFormattingTests(unittest.TestCase):
    def test_floor_does_not_overstate_subtotal(self) -> None:
        exact = Decimal("35355.80681649")
        paper = Decimal(format_lower_bound_usd_m(exact))
        self.assertEqual(paper, Decimal("0.035355"))
        self.assertLessEqual(paper * Decimal(1_000_000), exact)

    def test_negative_or_nonfinite_rejected(self) -> None:
        for value in ("-0.1", "NaN", "Infinity"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                format_lower_bound_usd_m(value)


class AppendResultTests(unittest.TestCase):
    def test_append_is_idempotent_and_preserves_existing_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "step2.jsonl"
            original = {"key": "existing", "value": "1", "run": "r0", "commit": "abc", "machine": "m"}
            path.write_text(json.dumps(original, separators=(",", ":")) + "\n", encoding="utf-8")
            new = [{"key": "e1_ours_loss", "value": "0.035355"}]
            digest_1 = append_result_rows(path, rows=new, run="r1", commit="abc", machine="m")
            bytes_1 = path.read_bytes()
            digest_2 = append_result_rows(path, rows=new, run="r1", commit="abc", machine="m")
            self.assertEqual(digest_1, digest_2)
            self.assertEqual(path.read_bytes(), bytes_1)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 2)
            self.assertEqual(path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()[0], digest_2)

    def test_conflicting_key_refuses_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "step2.jsonl"
            existing = {"key": "e1_ours_loss", "value": "old", "run": "r0", "commit": "abc", "machine": "m"}
            path.write_text(json.dumps(existing) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
                append_result_rows(path, rows=[{"key": "e1_ours_loss", "value": "0.035355"}], run="r1", commit="abc", machine="m")


if __name__ == "__main__":
    unittest.main()
