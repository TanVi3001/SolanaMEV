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
    def test_gzip_http_response_is_bounded_and_records_wire_metadata(self) -> None:
        body = json.dumps(payload(1, [audit.START_SLOT]), separators=(",", ":")).encode("utf-8")
        wire_body = gzip.compress(body, mtime=0)
        request_headers: dict[str, str] = {}

        class Response:
            status = 200
            headers = {"Content-Encoding": "gzip"}

            def __enter__(self):
                return self

            def __exit__(self, *_: object) -> None:
                return None

            def read(self, limit: int) -> bytes:
                return wire_body[:limit]

        def fake_open(request, *, timeout):
            request_headers.update(dict(request.header_items()))
            self.assertGreater(timeout, 0)
            return Response()

        with patch.object(audit.urllib.request, "urlopen", side_effect=fake_open):
            result = audit.fetch_page(1, retries=0)
        decoded_payload, decoded_body, _, wire_bytes, encoding = result
        self.assertEqual(request_headers.get("Accept-encoding"), "gzip")
        self.assertEqual(decoded_payload, payload(1, [audit.START_SLOT]))
        self.assertEqual(decoded_body, body)
        self.assertEqual(wire_bytes, len(wire_body))
        self.assertEqual(encoding, "gzip")

    def test_gzip_expansion_is_limited_and_bad_encoding_fails_closed(self) -> None:
        compressed_bomb = gzip.compress(b"x" * (audit.MAX_RESPONSE_BYTES + 1), mtime=0)
        with self.assertRaisesRegex(audit.AuditError, "decoded response exceeded"):
            audit.decode_response_body(compressed_bomb, "gzip")
        with self.assertRaisesRegex(audit.AuditError, "could not be decoded"):
            audit.decode_response_body(b"not-gzip", "gzip")
        with self.assertRaisesRegex(audit.AuditError, "unsupported Content-Encoding"):
            audit.decode_response_body(b"{}", "br")

    def test_legacy_checkpoint_schema_migrates_without_losing_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.sqlite3"
            connection = sqlite3.connect(path)
            connection.execute(
                """CREATE TABLE pages (
                    page INTEGER PRIMARY KEY, url TEXT NOT NULL, fetched_at_utc TEXT NOT NULL,
                    response_bytes INTEGER NOT NULL, response_sha256 TEXT NOT NULL, payload_gzip BLOB NOT NULL,
                    row_count INTEGER NOT NULL, total_blocks INTEGER NOT NULL, total_blocks_all INTEGER NOT NULL,
                    total_pages INTEGER NOT NULL, first_slot INTEGER, last_slot INTEGER
                )"""
            )
            connection.execute(
                "INSERT INTO pages VALUES(1,'https://example.test','2026-01-01T00:00:00Z',2,'h',?,0,1,1,1,NULL,NULL)",
                (gzip.compress(b"{}", mtime=0),),
            )
            connection.commit()
            connection.close()

            migrated = audit.open_database(path)
            columns = {row[1] for row in migrated.execute("PRAGMA table_info(pages)")}
            row = migrated.execute("SELECT wire_response_bytes,content_encoding FROM pages WHERE page=1").fetchone()
            self.assertIn("wire_response_bytes", columns)
            self.assertIn("content_encoding", columns)
            self.assertEqual(row, (2, "identity"))
            migrated.close()

    def test_valid_page_normalizes_slot_and_identity(self) -> None:
        result = audit.validate_payload(payload(1, [audit.START_SLOT]), 1)
        self.assertEqual(result["rows"], [(audit.START_SLOT, f"node-{audit.START_SLOT}")])
        self.assertEqual(result["total_pages"], 2)

    def test_page_slots_must_be_strictly_descending(self) -> None:
        with self.assertRaisesRegex(audit.AuditError, "not strictly descending"):
            audit.validate_payload(payload(1, [audit.START_SLOT, audit.START_SLOT + 1]), 1)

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
            body1 = json.dumps(payload(1, [audit.START_SLOT + 2]), separators=(",", ":")).encode()
            body2 = json.dumps(payload(2, [audit.START_SLOT + 1, audit.START_SLOT]), separators=(",", ":")).encode()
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
                1: payload(1, [audit.START_SLOT + 3, audit.START_SLOT + 2]),
                2: payload(2, [audit.START_SLOT + 1]),
            }
            with patch.object(audit, "REQUESTED_LIMIT", 2):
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
            self.assertTrue(first["quality"]["fetched_rows_match_provider_total"])
            self.assertIn("not determined", first["slot_set_comparison"]["skipped_slot_classification"])
            connection.close()

    def test_resume_skips_checkpointed_pages_without_network_calls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            connection = audit.open_database(Path(tmp) / "pages.sqlite3")
            pages = {
                1: payload(1, [audit.START_SLOT + 2]),
                2: payload(2, [audit.START_SLOT + 1, audit.START_SLOT]),
            }

            def fake_fetch(page: int, **_: object):
                body = json.dumps(pages[page], separators=(",", ":")).encode("utf-8")
                return pages[page], body, f"https://example.test?page={page}", len(body), "identity"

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
