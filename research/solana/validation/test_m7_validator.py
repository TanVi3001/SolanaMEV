"""Unit tests for M7-01/M7-04 paper CSV schema and LaTeX no-mock validator."""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from validate_m7_paper_artifacts import EXPECTED_SCHEMAS, audit_latex_no_mock, validate_csv_dir


def _write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


class TestM7Validator(unittest.TestCase):
    def _populate_valid_dir(self, d: Path) -> None:
        _write_csv(d / "did_bam.csv", EXPECTED_SCHEMAS["did_bam.csv"], [[-2, 0.1, -0.5, 0.7], [-1, 0.0, 0.0, 0.0], [0, -2.5, -3.5, -1.5]])
        _write_csv(
            d / "dose_slot.csv",
            EXPECTED_SCHEMAS["dose_slot.csv"],
            [[ms, 10, 9, 11, 5, 4, 6, 2, 1, 3, 12, 10, 14] for ms in (400, 350, 300, 250, 200)],
        )
        _write_csv(d / "event_alpenglow.csv", EXPECTED_SCHEMAS["event_alpenglow.csv"], [[-2, 0.2, -0.4, 0.8], [-1, 0.0, 0.0, 0.0], [0, -1.8, -2.6, -1.0]])
        _write_csv(d / "leader_heat.csv", EXPECTED_SCHEMAS["leader_heat.csv"], [["P1", "L01", 12.3, 0], ["P6", "L12", 8.1, 1]])
        _write_csv(
            d / "replay_frontier.csv",
            EXPECTED_SCHEMAS["replay_frontier.csv"],
            [
                ["R0", "obs", 0, 0, 0, 1.0],
                ["R1", "perm100", 0, 40, 25, 1.2],
                ["R3", "rep", 5, 30, 20, 1.1],
                ["R2", "w50", 50, 55, 45, 1.5],
                ["R2", "w100", 100, 60, 50, 1.8],
                ["R2", "w200", 200, 65, 54, 2.1],
                ["R2", "w400", 400, 70, 58, 2.5],
                ["R4", "k2", 20, 48, 35, 1.4],
                ["R4", "k4", 35, 58, 44, 1.7],
                ["R4", "k8", 60, 66, 52, 2.0],
            ],
        )

    def test_valid_real_csv_dir_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self._populate_valid_dir(d)
            res = validate_csv_dir(d)
            self.assertEqual(res["status"], "PASS")

    def test_non_anonymized_leader_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self._populate_valid_dir(d)
            _write_csv(d / "leader_heat.csv", EXPECTED_SCHEMAS["leader_heat.csv"], [["P1", "ValidatorPubkeyXYZ", 12.3, 0]])
            res = validate_csv_dir(d)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(res["files"]["leader_heat.csv"]["status"], "fail")

    def test_wrong_replay_row_order_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self._populate_valid_dir(d)
            # Swap R1 and R3
            with (d / "replay_frontier.csv").open("r", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            rows[2], rows[3] = rows[3], rows[2]
            _write_csv(d / "replay_frontier.csv", rows[0], rows[1:])
            res = validate_csv_dir(d)
            self.assertEqual(res["status"], "FAIL")

    def test_latex_no_mock_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            main = d / "main.tex"
            common = d / "common.tex"
            common.write_text(r"\def\datadir{../data/real}" + "\n", encoding="utf-8")
            main.write_text(r"\newcommand{\mock}[1]{#1}" + "\n" + r"Real result is 12.3\%." + "\n", encoding="utf-8")
            self.assertEqual(audit_latex_no_mock(main, common)["status"], "PASS")

            main.write_text(r"\newcommand{\mock}[1]{#1}" + "\n" + r"Result is \mock{58\%}." + "\n", encoding="utf-8")
            res = audit_latex_no_mock(main, common)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(res["mock_lines"], [2])


if __name__ == "__main__":
    unittest.main()
