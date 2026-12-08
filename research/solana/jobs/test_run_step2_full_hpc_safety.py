from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from output_safety import ensure_empty_output_directory


class OutputDirectorySafetyTests(unittest.TestCase):
    def test_creates_missing_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "new-output"
            self.assertEqual(ensure_empty_output_directory(target), target)
            self.assertTrue(target.is_dir())

    def test_accepts_existing_empty_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "empty-output"
            target.mkdir()
            self.assertEqual(ensure_empty_output_directory(target), target)

    def test_refuses_existing_files_without_modifying_them(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "existing-output"
            target.mkdir()
            file = target / "checkpoint.json"
            file.write_text("preserve", encoding="utf-8")
            with self.assertRaisesRegex(FileExistsError, "refusing to overwrite"):
                ensure_empty_output_directory(target)
            self.assertEqual(file.read_text(encoding="utf-8"), "preserve")

    def test_refuses_non_directory_output_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "output.txt"
            target.write_text("preserve", encoding="utf-8")
            with self.assertRaisesRegex(FileExistsError, "not a directory"):
                ensure_empty_output_directory(target)
            self.assertEqual(target.read_text(encoding="utf-8"), "preserve")


if __name__ == "__main__":
    unittest.main()
