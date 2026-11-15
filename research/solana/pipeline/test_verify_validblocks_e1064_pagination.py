from __future__ import annotations

import contextlib
import csv
import gzip
import hashlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from verify_validblocks_e1064_pagination import (  # noqa: E402
    EPOCH,
    START_SLOT,
    VerificationError,
    main,
    sha256_bytes,
    sha256_file,
    verify_sidecar,
)


def write_with_sidecar(path: Path, content: bytes) -> None:
    path.write_bytes(content)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(content).hexdigest()}  {path.name}\n", encoding="ascii"
    )


class ValidBlocksPaginationVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _make_replay_inputs(
        self, *, wire_drift: bool = False, duplicate_boundary: bool = False,
        ascending_boundary: bool = False, omit_page: int | None = None,
    ) -> tuple[Path, Path, Path, Path]:
        database = self.root / "recreated-checkpoint.sqlite3"
        index = self.root / "1064.slots.txt"
        report_path = self.root / "run1.json"
        csv_path = self.root / "run1.csv"
        page_total = 861
        page_receipts: list[dict[str, object]] = []
        slots = list(range(START_SLOT + page_total - 1, START_SLOT - 1, -1))
        if duplicate_boundary:
            slots[1] = slots[0]
        if ascending_boundary:
            slots[1] = slots[0] + 1

        with closing(sqlite3.connect(database)) as connection:
            connection.executescript(
                """
                CREATE TABLE pages (
                    page INTEGER PRIMARY KEY, url TEXT NOT NULL, fetched_at_utc TEXT NOT NULL,
                    response_bytes INTEGER NOT NULL, response_sha256 TEXT NOT NULL,
                    payload_gzip BLOB NOT NULL, row_count INTEGER NOT NULL,
                    total_blocks INTEGER NOT NULL, total_blocks_all INTEGER NOT NULL,
                    total_pages INTEGER NOT NULL, first_slot INTEGER, last_slot INTEGER,
                    wire_response_bytes INTEGER NOT NULL, content_encoding TEXT NOT NULL
                );
                CREATE TABLE block_rows (
                    page INTEGER NOT NULL, ordinal INTEGER NOT NULL, slot INTEGER NOT NULL,
                    identity TEXT NOT NULL, PRIMARY KEY(page, ordinal)
                );
                """
            )
            for page, slot in enumerate(slots, start=1):
                if page == omit_page:
                    continue
                identity = f"validator-{page:04d}"
                payload = {
                    "epoch": EPOCH,
                    "page": page,
                    "totalBlocks": page_total,
                    "totalBlocksAll": page_total,
                    "totalPages": page_total,
                    "blocks": [{"slot": slot, "identity": identity}],
                }
                body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
                compressed = gzip.compress(body, mtime=0)
                receipt = {
                    "page": page,
                    "rows": 1,
                    "response_bytes": len(body),
                    "response_sha256": sha256_bytes(body),
                    "wire_response_bytes": len(compressed),
                    "content_encoding": "gzip",
                    "first_slot": slot,
                    "last_slot": slot,
                }
                page_receipts.append(receipt)
                connection.execute(
                    """INSERT INTO pages (
                        page,url,fetched_at_utc,response_bytes,response_sha256,payload_gzip,row_count,
                        total_blocks,total_blocks_all,total_pages,first_slot,last_slot,wire_response_bytes,content_encoding
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (page, f"https://fixture.invalid/{page}", "2026-11-14T00:00:00Z", len(body),
                     sha256_bytes(body), compressed, 1, page_total, page_total, page_total,
                     slot, slot, len(body) if wire_drift else len(compressed),
                     "identity" if wire_drift else "gzip"),
                )
                connection.execute(
                    "INSERT INTO block_rows(page,ordinal,slot,identity) VALUES(?,?,?,?)",
                    (page, 0, slot, identity),
                )
            connection.commit()

        unique_slots = sorted(set(slots))
        index_bytes = ("\n".join(str(slot) for slot in unique_slots) + "\n").encode("ascii")
        index.write_bytes(index_bytes)
        with csv_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["difference_type", "slot", "validblocks_identity"])
        write_with_sidecar(csv_path, csv_path.read_bytes())
        normalized_digest = hashlib.sha256()
        for page, slot in enumerate(slots, start=1):
            normalized_digest.update(f"{slot}\tvalidator-{page:04d}\n".encode("utf-8"))

        report = {
            "source": {
                "total_pages": page_total,
                "requested_limit": 5000,
                "effective_page_size_inferred": 1,
                "reported_total_blocks": page_total,
                "response_rows_across_pages": page_total,
                "unique_returned_slots": len(unique_slots),
                "normalized_slot_identity_sha256": normalized_digest.hexdigest(),
                "page_receipts": page_receipts,
                "transfer_encodings_seen": ["gzip"],
                "total_wire_response_bytes": sum(int(receipt["wire_response_bytes"]) for receipt in page_receipts),
                "total_decoded_json_bytes": sum(int(receipt["response_bytes"]) for receipt in page_receipts),
            },
            "execution": {"local_response_database": {"sha256": "0" * 64}},
            "independent_old_faithful_index": {
                "sha256": sha256_bytes(index_bytes),
                "in_epoch_indexed_block_slots": len(unique_slots),
            },
            "slot_set_comparison": {
                "relationship": "exact_slot_set_match",
                "intersection_slots": page_total,
                "validblocks_only_slots": 0,
                "old_faithful_only_indexed_block_slots": 0,
                "validblocks_minus_old_faithful_count": 0,
                "missing_from_validblocks": [],
            },
            "quality": {
                "all_pages_contiguous": True,
                "page_slots_strictly_descending": True,
                "page_boundaries_strictly_descending": True,
                "page_boundary_pairs_checked": page_total - 1,
                "response_body_hashes_and_row_replays_match": True,
                "wire_transfer_metadata_present_for_all_pages": True,
                "page_metadata_consistent": True,
                "fetched_rows_match_provider_total": True,
                "provider_slots_unique": True,
                "provider_slots_inside_epoch": True,
                "old_faithful_index_unique_and_hashed": True,
            },
            "scope_limits": {"skipped_slot_classification": "unknown"},
        }
        write_with_sidecar(report_path, (json.dumps(report, sort_keys=True) + "\n").encode("utf-8"))
        return database, index, report_path, csv_path

    def test_recreated_checkpoint_verifies_without_machine_local_run2_or_backup(self) -> None:
        database, index, report, difference_csv = self._make_replay_inputs(wire_drift=True)
        output = self.root / "independent-check.json"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            result = main([
                "--database", str(database),
                "--index", str(index),
                "--run1-report", str(report),
                "--run1-difference-csv", str(difference_csv),
                "--output", str(output),
                "--allow-wire-drift",
            ])

        self.assertEqual(result, 0)
        printed = json.loads(stdout.getvalue())
        self.assertEqual(printed["status"], "PASS")
        self.assertIsNone(printed["run2_semantic_match"])
        self.assertFalse(printed["captured_checkpoint_sha256_matches"])
        generated = json.loads(output.read_text(encoding="utf-8"))
        self.assertIsNone(generated["verification"]["prior_checkpoint_pages_1_to_64_preserved"])
        self.assertFalse(generated["verification"]["wire_metadata_matches_captured_report"])
        self.assertTrue(generated["verification"]["wire_drift_allowed"])
        self.assertEqual(generated["independent_old_faithful_comparison"]["intersection_slots"], 861)
        self.assertEqual(generated["pagination"]["page_boundary_pairs_checked"], 860)
        self.assertEqual(generated["pagination"]["page_row_count_distribution"], {"1": 861})
        self.assertTrue(generated["pagination"]["page_slots_strictly_descending"])
        self.assertEqual(verify_sidecar(output), sha256_file(output))

    def test_duplicate_slot_across_pages_fails_closed(self) -> None:
        database, index, report, difference_csv = self._make_replay_inputs(duplicate_boundary=True)
        with self.assertRaisesRegex(VerificationError, "duplicate slot occurrence"):
            main([
                "--database", str(database), "--index", str(index),
                "--run1-report", str(report), "--run1-difference-csv", str(difference_csv),
                "--output", str(self.root / "duplicate-check.json"), "--allow-wire-drift",
            ])

    def test_out_of_order_page_boundary_fails_closed(self) -> None:
        database, index, report, difference_csv = self._make_replay_inputs(ascending_boundary=True)
        with self.assertRaisesRegex(VerificationError, "boundary before page 2"):
            main([
                "--database", str(database), "--index", str(index),
                "--run1-report", str(report), "--run1-difference-csv", str(difference_csv),
                "--output", str(self.root / "boundary-check.json"), "--allow-wire-drift",
            ])

    def test_missing_page_fails_closed(self) -> None:
        database, index, report, difference_csv = self._make_replay_inputs(omit_page=17)
        with self.assertRaisesRegex(VerificationError, "not complete and contiguous"):
            main([
                "--database", str(database), "--index", str(index),
                "--run1-report", str(report), "--run1-difference-csv", str(difference_csv),
                "--output", str(self.root / "missing-page-check.json"), "--allow-wire-drift",
            ])

    def test_wire_metadata_drift_requires_explicit_option(self) -> None:
        database, index, report, difference_csv = self._make_replay_inputs(wire_drift=True)
        with self.assertRaisesRegex(VerificationError, "transfer encoding or wire byte counts differ"):
            main([
                "--database", str(database),
                "--index", str(index),
                "--run1-report", str(report),
                "--run1-difference-csv", str(difference_csv),
                "--output", str(self.root / "must-not-be-written.json"),
            ])

    def test_run2_allows_transport_only_difference_when_explicit(self) -> None:
        database, index, report, difference_csv = self._make_replay_inputs(wire_drift=True)
        run2_report = self.root / "run2.json"
        run2_csv = self.root / "run2.csv"
        run2 = json.loads(report.read_text(encoding="utf-8"))
        run2["source"]["transfer_encodings_seen"] = ["identity"]
        run2["source"]["total_wire_response_bytes"] = run2["source"]["total_decoded_json_bytes"]
        for receipt in run2["source"]["page_receipts"]:
            receipt["wire_response_bytes"] = receipt["response_bytes"]
            receipt["content_encoding"] = "identity"
        write_with_sidecar(run2_report, (json.dumps(run2, sort_keys=True) + "\n").encode("utf-8"))
        write_with_sidecar(run2_csv, difference_csv.read_bytes())
        output = self.root / "run2-independent-check.json"
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            result = main([
                "--database", str(database),
                "--index", str(index),
                "--run1-report", str(report),
                "--run1-difference-csv", str(difference_csv),
                "--run2-report", str(run2_report),
                "--run2-difference-csv", str(run2_csv),
                "--output", str(output),
                "--allow-wire-drift",
            ])

        self.assertEqual(result, 0)
        generated = json.loads(output.read_text(encoding="utf-8"))
        self.assertTrue(generated["verification"]["run1_run2_semantic_sections_match"])
        self.assertFalse(generated["verification"]["run1_run2_wire_metadata_matches"])

    def test_sidecar_rejects_wrong_filename(self) -> None:
        path = self.root / "report.json"
        path.write_text("{}\n", encoding="utf-8")
        path.with_name(path.name + ".sha256").write_text(
            f"{sha256_file(path)}  different-name.json\n", encoding="ascii"
        )
        with self.assertRaisesRegex(VerificationError, "filename mismatch"):
            verify_sidecar(path)

    def test_run2_arguments_must_be_paired(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                main(["--run2-report", "run2.json"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
