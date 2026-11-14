"""Offline tests for the e1064 full-pagination reconciliation audit."""

from __future__ import annotations

import gzip
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import compare_validblocks_e1064_pages as audit


def payload(page: int, slots: list[int]) -> dict[str, object]:
    return {
        "epoch": 1064,
        "page": page,
        "blocks": [{"slot": slot, "identity": f"node-{slot}"} for slot in slots],
        "totalBlocks": 3,
        "totalBlocksAll": 3,
        "totalPages": 2,
    }


class ValidBlocksPaginationTests(unittest.TestCase):
    def test_valid_page_normalizes_slot_and_identity(self) -> None:
        result = audit.validate_payload(payload(1, [audit.START_SLOT]), 1)
        self.assertEqual(result["rows"], [(audit.START_SLOT, f"node-{audit.START_SLOT}")])
        self.assertEqual(result["total_pages"], 2)

    def test_wrong_page_or_epoch_is_rejected(self) -> None:
        with self.assertRaisesRegex(audit.AuditError, "does not match"):
            audit.validate_payload(payload(1, [audit.START_SLOT]), 2)
        wrong = payload(1, [audit.START_SLOT])
        wrong["epoch"] = 1063
        with self.assertRaisesRegex(audit.AuditError, "does not match"):
            audit.validate_payload(wrong, 1)

    def test_out_of_epoch_and_duplicate_rows_are_rejected(self) -> None:
        with self.assertRaisesRegex(audit.AuditError, "outside e1064"):
            audit.validate_payload(payload(1, [audit.END_SLOT_EXCLUSIVE]), 1)
        duplicate = payload(1, [audit.START_SLOT, audit.START_SLOT])
        with self.assertRaisesRegex(audit.AuditError, "duplicate slot"):
            audit.validate_payload(duplicate, 1)

    def test_inconsistent_unfiltered_totals_are_rejected(self) -> None:
        bad = payload(1, [audit.START_SLOT])
        bad["totalBlocksAll"] = 2
        with self.assertRaisesRegex(audit.AuditError, "inconsistent"):
            audit.validate_payload(bad, 1)

    def test_sqlite_page_checkpoint_is_idempotent_for_offline_replay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            connection = audit.open_database(Path(tmp) / "pages.sqlite3")
            body1 = json.dumps(payload(1, [audit.START_SLOT]), separators=(",", ":")).encode()
            body2 = json.dumps(payload(2, [audit.START_SLOT + 1, audit.START_SLOT + 2]), separators=(",", ":")).encode()
            audit.save_page(connection, json.loads(body1), body1, "https://example.test?page=1", 1)
            audit.save_page(connection, json.loads(body2), body2, "https://example.test?page=2", 2)
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO pages(page,url,fetched_at_utc,response_bytes,response_sha256,payload_gzip,row_count,total_blocks,total_blocks_all,total_pages) "
                    "VALUES(1,'x','x',1,'x',?,0,3,3,2)", (gzip.compress(b"{}"),)
                )
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM block_rows").fetchone()[0], 3)
            connection.close()

    def test_comparison_localizes_subset_delta_without_calling_it_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            connection = audit.open_database(root / "pages.sqlite3")
            pages = {
                1: payload(1, [audit.START_SLOT]),
                2: payload(2, [audit.START_SLOT + 1, audit.START_SLOT + 2]),
            }
            for page, value in pages.items():
                body = json.dumps(value, separators=(",", ":")).encode("utf-8")
                audit.save_page(connection, value, body, f"https://example.test?page={page}", page)
            index = root / "1064.slots.txt"
            index.write_text(
                "\n".join(str(audit.START_SLOT + offset) for offset in range(4)) + "\n",
                encoding="ascii",
            )
            first = audit.analyze_database(connection, index)
            second = audit.analyze_database(connection, index)
            self.assertEqual(audit.canonical_hash(first), audit.canonical_hash(second))
            self.assertEqual(first["slot_set_comparison"]["relationship"], "validblocks_slot_set_is_subset_of_old_faithful_index")
            self.assertEqual(first["slot_set_comparison"]["validblocks_minus_old_faithful_count"], -1)
            self.assertEqual(first["slot_set_comparison"]["old_faithful_only_indexed_block_slots"], 1)
            self.assertIn("not determined", first["slot_set_comparison"]["skipped_slot_classification"])
            connection.close()

    def test_resume_skips_checkpointed_pages_without_network_calls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            connection = audit.open_database(Path(tmp) / "pages.sqlite3")
            pages = {
                1: payload(1, [audit.START_SLOT]),
                2: payload(2, [audit.START_SLOT + 1, audit.START_SLOT + 2]),
            }

            def fake_fetch(page: int, **_: object):
                body = json.dumps(pages[page], separators=(",", ":")).encode("utf-8")
                return pages[page], body, f"https://example.test?page={page}"

            with patch.object(audit, "fetch_page", side_effect=fake_fetch):
                first = audit.collect_pages(connection, delay_seconds=0)
            self.assertEqual(first["page_fetches_this_invocation"], 2)
            with patch.object(audit, "fetch_page", side_effect=AssertionError("must not refetch")):
                second = audit.collect_pages(connection, delay_seconds=0)
            self.assertEqual(second["stored_pages"], 2)
            self.assertEqual(second["page_fetches_this_invocation"], 0)
            connection.close()

    def test_retry_after_seconds_is_parsed(self) -> None:
        self.assertEqual(audit._retry_after_seconds("2"), 2.0)
        self.assertIsNone(audit._retry_after_seconds("invalid"))


if __name__ == "__main__":
    unittest.main()
