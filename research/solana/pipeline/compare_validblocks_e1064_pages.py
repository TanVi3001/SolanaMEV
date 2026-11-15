#!/usr/bin/env python3
"""Checkpointed, rate-limited pagination audit for the e1064 block-count delta.

This captures ValidBlocks produced-block rows only. It does not infer a leader
for skipped slots and is not a leader-schedule source.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any


EPOCH = 1064
START_SLOT = 459_648_000
END_SLOT_EXCLUSIVE = 460_080_000
REQUESTED_LIMIT = 5_000  # The endpoint has returned an effective 500 rows/page.
MAX_RESPONSE_BYTES = 1_000_000
MAX_INDEX_BYTES = 8_000_000
DEFAULT_DELAY_SECONDS = 1.0
DEFAULT_TIMEOUT_SECONDS = 45.0
DEFAULT_MIN_FREE_BYTES = 10 * 1024**3
API_URL = "https://dashboards.validblocks.com/api/blocks-live"
SCHEMA_VERSION = "solanamev.m2_03.validblocks_e1064_full_pages.v1"
USER_AGENT = "SolanaMEV-M2-03-pagination-audit/1.0"


class AuditError(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return sha256_bytes(encoded)


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def fetch_page(
    page: int,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    retries: int = 5,
) -> tuple[dict[str, Any], bytes, str, int, str]:
    query = urllib.parse.urlencode({"epoch": EPOCH, "page": page, "limit": REQUESTED_LIMIT})
    url = f"{API_URL}?{query}"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Encoding": "gzip"},
    )
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                wire_body = response.read(MAX_RESPONSE_BYTES + 1)
                content_encoding = (response.headers.get("Content-Encoding") or "identity").strip().lower()
                status = int(response.status)
            if status != 200:
                raise AuditError(f"page {page}: HTTP {status}")
            if len(wire_body) > MAX_RESPONSE_BYTES:
                raise AuditError(f"page {page}: wire response exceeded {MAX_RESPONSE_BYTES} bytes")
            body = decode_response_body(wire_body, content_encoding)
            try:
                payload = json.loads(body)
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise AuditError(f"page {page}: response was not valid JSON") from None
            if not isinstance(payload, dict):
                raise AuditError(f"page {page}: response root was not an object")
            return payload, body, url, len(wire_body), content_encoding
        except urllib.error.HTTPError as error:
            retryable = error.code == 429 or 500 <= error.code <= 599
            if not retryable or attempt >= retries:
                raise AuditError(f"page {page}: HTTP {error.code} after {attempt + 1} attempt(s)") from None
            delay = _retry_after_seconds(error.headers.get("Retry-After"))
            time.sleep(min(delay if delay is not None else 2**attempt, 120.0))
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            if attempt >= retries:
                raise AuditError(f"page {page}: {error.__class__.__name__} after {attempt + 1} attempt(s)") from None
            time.sleep(min(2**attempt, 30.0))
    raise AuditError(f"page {page}: retry loop ended unexpectedly")


def decode_response_body(wire_body: bytes, content_encoding: str) -> bytes:
    """Decode bounded JSON response bytes without allowing gzip expansion past the cap."""
    encoding = content_encoding.strip().lower() or "identity"
    if encoding in {"identity", "none"}:
        decoded = wire_body
    elif encoding in {"gzip", "x-gzip"}:
        try:
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
            decoded = decoder.decompress(wire_body, MAX_RESPONSE_BYTES + 1)
            if len(decoded) > MAX_RESPONSE_BYTES or decoder.unconsumed_tail:
                raise AuditError(f"decoded response exceeded {MAX_RESPONSE_BYTES} bytes")
            decoded += decoder.flush(MAX_RESPONSE_BYTES + 1 - len(decoded))
            if len(decoded) > MAX_RESPONSE_BYTES:
                raise AuditError(f"decoded response exceeded {MAX_RESPONSE_BYTES} bytes")
            if not decoder.eof or decoder.unused_data:
                raise AuditError("gzip response is truncated or has trailing data")
        except zlib.error:
            raise AuditError("gzip response could not be decoded") from None
    else:
        raise AuditError(f"unsupported Content-Encoding: {encoding}")
    if len(decoded) > MAX_RESPONSE_BYTES:
        raise AuditError(f"decoded response exceeded {MAX_RESPONSE_BYTES} bytes")
    return decoded


def validate_payload(payload: dict[str, Any], page: int) -> dict[str, Any]:
    if payload.get("epoch") != EPOCH or payload.get("page") != page:
        raise AuditError(f"page {page}: response epoch/page does not match request")
    rows = payload.get("blocks")
    if not isinstance(rows, list):
        raise AuditError(f"page {page}: missing blocks array")
    try:
        total_blocks = int(payload["totalBlocks"])
        total_blocks_all = int(payload["totalBlocksAll"])
        total_pages = int(payload["totalPages"])
    except (KeyError, TypeError, ValueError):
        raise AuditError(f"page {page}: missing pagination totals") from None
    if total_blocks < 1 or total_blocks_all != total_blocks or total_pages < 1:
        raise AuditError(f"page {page}: inconsistent or invalid unfiltered totals")
    seen_on_page: set[int] = set()
    normalized: list[tuple[int, str]] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("slot"), int) or not isinstance(row.get("identity"), str):
            raise AuditError(f"page {page}: malformed block row (slot/identity missing)")
        slot, identity = row["slot"], row["identity"]
        if not START_SLOT <= slot < END_SLOT_EXCLUSIVE:
            raise AuditError(f"page {page}: slot {slot} is outside e1064")
        if not identity:
            raise AuditError(f"page {page}: empty identity for slot {slot}")
        if slot in seen_on_page:
            raise AuditError(f"page {page}: duplicate slot {slot} within page")
        seen_on_page.add(slot)
        normalized.append((slot, identity))
    if any(left_slot <= right_slot for (left_slot, _), (right_slot, _) in zip(normalized, normalized[1:])):
        raise AuditError(f"page {page}: block slots are not strictly descending")
    return {
        "page": page,
        "rows": normalized,
        "row_count": len(normalized),
        "total_blocks": total_blocks,
        "total_blocks_all": total_blocks_all,
        "total_pages": total_pages,
        "first_slot": normalized[0][0] if normalized else None,
        "last_slot": normalized[-1][0] if normalized else None,
    }


def open_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=FULL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pages (
            page INTEGER PRIMARY KEY,
            url TEXT NOT NULL,
            fetched_at_utc TEXT NOT NULL,
            response_bytes INTEGER NOT NULL,
            response_sha256 TEXT NOT NULL,
            payload_gzip BLOB NOT NULL,
            row_count INTEGER NOT NULL,
            total_blocks INTEGER NOT NULL,
            total_blocks_all INTEGER NOT NULL,
            total_pages INTEGER NOT NULL,
            first_slot INTEGER,
            last_slot INTEGER,
            wire_response_bytes INTEGER NOT NULL DEFAULT 0,
            content_encoding TEXT NOT NULL DEFAULT 'identity'
        );
        CREATE TABLE IF NOT EXISTS block_rows (
            page INTEGER NOT NULL REFERENCES pages(page),
            ordinal INTEGER NOT NULL,
            slot INTEGER NOT NULL,
            identity TEXT NOT NULL,
            PRIMARY KEY(page, ordinal)
        );
        CREATE INDEX IF NOT EXISTS block_rows_slot_idx ON block_rows(slot);
        """
    )
    columns = {str(row[1]) for row in connection.execute("PRAGMA table_info(pages)")}
    if "wire_response_bytes" not in columns:
        connection.execute("ALTER TABLE pages ADD COLUMN wire_response_bytes INTEGER NOT NULL DEFAULT 0")
    if "content_encoding" not in columns:
        connection.execute("ALTER TABLE pages ADD COLUMN content_encoding TEXT NOT NULL DEFAULT 'identity'")
    # Legacy rows were fetched without compression negotiation and stored as parseable JSON bytes.
    connection.execute(
        "UPDATE pages SET wire_response_bytes=response_bytes WHERE wire_response_bytes=0 AND content_encoding='identity'"
    )
    connection.commit()
    return connection


def metadata(connection: sqlite3.Connection) -> dict[str, str]:
    return {key: value for key, value in connection.execute("SELECT key, value FROM meta")}


def save_page(
    connection: sqlite3.Connection,
    payload: dict[str, Any],
    body: bytes,
    url: str,
    page: int,
    *,
    wire_response_bytes: int | None = None,
    content_encoding: str = "identity",
) -> dict[str, Any]:
    checked = validate_payload(payload, page)
    if wire_response_bytes is None:
        wire_response_bytes = len(body)
    if wire_response_bytes < 0 or content_encoding not in {"identity", "gzip", "x-gzip", "none"}:
        raise AuditError(f"page {page}: invalid transfer metadata")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    digest = sha256_bytes(body)
    compressed = gzip.compress(body, compresslevel=6, mtime=0)
    try:
        with connection:
            expected_meta = {
                "epoch": str(EPOCH),
                "total_blocks": str(checked["total_blocks"]),
                "total_blocks_all": str(checked["total_blocks_all"]),
                "total_pages": str(checked["total_pages"]),
                "requested_limit": str(REQUESTED_LIMIT),
            }
            existing = metadata(connection)
            for key, value in expected_meta.items():
                if key in existing and existing[key] != value:
                    raise AuditError(f"page {page}: source pagination metadata changed ({key})")
                connection.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)", (key, value))
            connection.execute(
                """INSERT INTO pages(page,url,fetched_at_utc,response_bytes,response_sha256,payload_gzip,
                   row_count,total_blocks,total_blocks_all,total_pages,first_slot,last_slot,wire_response_bytes,content_encoding)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (page, url, now, len(body), digest, compressed, checked["row_count"], checked["total_blocks"],
                 checked["total_blocks_all"], checked["total_pages"], checked["first_slot"], checked["last_slot"],
                 wire_response_bytes, content_encoding),
            )
            connection.executemany(
                "INSERT INTO block_rows(page,ordinal,slot,identity) VALUES(?,?,?,?)",
                ((page, ordinal, slot, identity) for ordinal, (slot, identity) in enumerate(checked["rows"])),
            )
    except sqlite3.IntegrityError as error:
        raise AuditError(f"page {page}: duplicate page or duplicate row key in checkpoint ({error.__class__.__name__})") from None
    return {
        "page": page, "rows": checked["row_count"], "sha256": digest,
        "total_pages": checked["total_pages"], "total_blocks": checked["total_blocks"],
    }


def collect_pages(
    connection: sqlite3.Connection,
    *,
    max_pages: int | None = None,
    delay_seconds: float = DEFAULT_DELAY_SECONDS,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, int]:
    done = {int(row[0]) for row in connection.execute("SELECT page FROM pages")}
    requested_this_invocation = 0
    if 1 not in done:
        payload, body, url, wire_bytes, encoding = fetch_page(1, timeout=timeout)
        requested_this_invocation += 1
        first = save_page(connection, payload, body, url, 1, wire_response_bytes=wire_bytes, content_encoding=encoding)
        done.add(1)
        print(f"checkpointed page 1/{first['total_pages']} ({first['rows']} rows)", flush=True)
    config = metadata(connection)
    try:
        total_pages = int(config["total_pages"])
        total_blocks = int(config["total_blocks"])
    except (KeyError, ValueError):
        raise AuditError("checkpoint lacks validated page-1 totals") from None
    end_page = min(total_pages, max_pages) if max_pages is not None else total_pages
    missing = [page for page in range(1, end_page + 1) if page not in done]
    for index, page in enumerate(missing):
        if delay_seconds > 0:
            time.sleep(delay_seconds)
        payload, body, url, wire_bytes, encoding = fetch_page(page, timeout=timeout)
        requested_this_invocation += 1
        receipt = save_page(connection, payload, body, url, page, wire_response_bytes=wire_bytes, content_encoding=encoding)
        if index == 0 or (index + 1) % 25 == 0 or page == end_page:
            print(f"checkpointed page {page}/{total_pages} ({receipt['rows']} rows; {len(done) + index + 1}/{total_pages} stored)", flush=True)
    stored = int(connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0])
    return {
        "stored_pages": stored,
        "expected_pages": total_pages,
        "reported_blocks": total_blocks,
        "page_fetches_this_invocation": requested_this_invocation,
    }


def read_index(path: Path) -> tuple[set[int], dict[str, Any]]:
    if not path.is_file():
        raise AuditError(f"Old Faithful slot index not found: {path}")
    if path.stat().st_size > MAX_INDEX_BYTES:
        raise AuditError(f"Old Faithful slot index exceeds {MAX_INDEX_BYTES} bytes")
    digest = hashlib.sha256()
    all_slots: list[int] = []
    with path.open("rb") as stream:
        for raw in stream:
            digest.update(raw)
            try:
                all_slots.append(int(raw.strip()))
            except ValueError:
                raise AuditError("Old Faithful slot index contains a non-integer row") from None
    if len(all_slots) != len(set(all_slots)):
        raise AuditError("Old Faithful slot index contains duplicate rows")
    in_epoch = {slot for slot in all_slots if START_SLOT <= slot < END_SLOT_EXCLUSIVE}
    return in_epoch, {
        "path": "research/solana/data/raw/epoch=1064/epoch-1064.slots.txt",
        "bytes": path.stat().st_size,
        "sha256": digest.hexdigest(),
        "rows_all": len(all_slots),
        "unique_rows_all": len(set(all_slots)),
        "in_epoch_indexed_block_slots": len(in_epoch),
        "outside_epoch_rows": len(all_slots) - len(in_epoch),
        "min_slot": min(all_slots),
        "max_slot": max(all_slots),
    }


def analyze_database(connection: sqlite3.Connection, index_path: Path) -> dict[str, Any]:
    config = metadata(connection)
    required = {"epoch", "total_blocks", "total_blocks_all", "total_pages", "requested_limit"}
    if not required.issubset(config):
        raise AuditError("checkpoint is missing pagination metadata")
    total_pages = int(config["total_pages"])
    requested_limit = int(config["requested_limit"])
    if requested_limit < 1:
        raise AuditError("checkpoint has an invalid requested page limit")
    stored_pages = [int(row[0]) for row in connection.execute("SELECT page FROM pages ORDER BY page")]
    if stored_pages != list(range(1, total_pages + 1)):
        missing = sorted(set(range(1, total_pages + 1)) - set(stored_pages))
        raise AuditError(f"pagination is incomplete: {len(missing)} page(s) missing; first={missing[:5]}")

    receipts: list[dict[str, Any]] = []
    page_rows_total = 0
    metadata_conflicts: list[int] = []
    api_slots: set[int] = set()
    identities_by_slot: dict[int, set[str]] = {}
    identity_errors: list[dict[str, Any]] = []
    normalized = hashlib.sha256()
    first_total = int(config["total_blocks"])
    first_total_all = int(config["total_blocks_all"])
    page_boundary_pairs_checked = 0
    previous_page_last_slot: int | None = None
    for row in connection.execute(
        "SELECT page,url,response_bytes,response_sha256,payload_gzip,row_count,total_blocks,total_blocks_all,total_pages,first_slot,last_slot,wire_response_bytes,content_encoding "
        "FROM pages ORDER BY page"
    ):
        (page, url, response_bytes, response_hash, compressed, row_count, total, total_all, pages,
         first_slot, last_slot, wire_response_bytes, content_encoding) = row
        try:
            body = gzip.decompress(compressed)
            payload = json.loads(body)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise AuditError(f"checkpoint page {page}: compressed source body is corrupt") from None
        if len(body) != response_bytes or sha256_bytes(body) != response_hash:
            raise AuditError(f"checkpoint page {page}: response size/hash mismatch")
        if int(wire_response_bytes) < 1 or content_encoding not in {"identity", "gzip", "x-gzip", "none"}:
            raise AuditError(f"checkpoint page {page}: missing or invalid transfer metadata")
        checked = validate_payload(payload, int(page))
        if checked["row_count"] < 1 or checked["row_count"] > requested_limit:
            raise AuditError(f"page {page}: row count is empty or exceeds requested limit {requested_limit}")
        stored_rows = list(connection.execute(
            "SELECT ordinal,slot,identity FROM block_rows WHERE page=? ORDER BY ordinal", (page,)
        ))
        parsed_rows = checked["rows"]
        if len(stored_rows) != row_count or row_count != len(parsed_rows):
            raise AuditError(f"checkpoint page {page}: payload/database row-count mismatch")
        if [(int(ord_), int(slot), identity) for ord_, slot, identity in stored_rows] != [
            (ordinal, slot, identity) for ordinal, (slot, identity) in enumerate(parsed_rows)
        ]:
            raise AuditError(f"checkpoint page {page}: normalized rows differ from stored payload")
        if parsed_rows:
            page_first_slot = parsed_rows[0][0]
            page_last_slot = parsed_rows[-1][0]
            duplicate_page_slots = [slot for slot, _ in parsed_rows if slot in api_slots]
            if duplicate_page_slots:
                raise AuditError(f"page {page}: duplicate slot occurrence across pages, first={duplicate_page_slots[0]}")
            if previous_page_last_slot is not None:
                if previous_page_last_slot <= page_first_slot:
                    raise AuditError(f"page boundary before page {page} is not strictly descending")
                page_boundary_pairs_checked += 1
            previous_page_last_slot = page_last_slot
        page_rows_total += int(row_count)
        if (int(total), int(total_all), int(pages)) != (first_total, first_total_all, total_pages):
            metadata_conflicts.append(int(page))
        for slot, identity in parsed_rows:
            api_slots.add(slot)
            identities_by_slot.setdefault(slot, set()).add(identity)
            normalized.update(f"{slot}\t{identity}\n".encode("utf-8"))
        receipts.append({
            "page": int(page), "rows": int(row_count), "response_bytes": int(response_bytes),
            "response_sha256": response_hash, "wire_response_bytes": int(wire_response_bytes),
            "content_encoding": content_encoding, "first_slot": first_slot, "last_slot": last_slot,
        })
    if metadata_conflicts:
        raise AuditError(f"pagination metadata changed across pages: {metadata_conflicts[:10]}")

    index_slots, index_meta = read_index(index_path)
    api_only = sorted(api_slots - index_slots)
    index_only = sorted(index_slots - api_slots)
    identity_conflicts = sorted(slot for slot, identities in identities_by_slot.items() if len(identities) > 1)
    duplicate_rows = page_rows_total - len(api_slots)
    expected_total = int(config["total_blocks"])
    if page_rows_total != expected_total:
        raise AuditError(f"fetched row count {page_rows_total} != reported totalBlocks {expected_total}")
    if page_boundary_pairs_checked != total_pages - 1:
        raise AuditError("not every adjacent page boundary was checked")
    effective_page_size = (expected_total + total_pages - 1) // total_pages
    if not receipts or any(receipt["rows"] != effective_page_size for receipt in receipts[:-1]):
        raise AuditError("page row counts do not match the inferred provider page size before the final page")
    if not 1 <= receipts[-1]["rows"] <= effective_page_size:
        raise AuditError("final page row count is inconsistent with totalBlocks and totalPages")
    if (expected_total + effective_page_size - 1) // effective_page_size != total_pages:
        raise AuditError("reported totalPages is inconsistent with inferred effective page size")
    if duplicate_rows:
        raise AuditError(f"pagination contains {duplicate_rows} duplicate slot occurrence(s) across pages")
    if identity_conflicts:
        raise AuditError(f"pagination contains conflicting producer identities for {len(identity_conflicts)} slot(s)")

    if not api_only and not index_only and len(api_slots) == len(index_slots):
        relationship = "exact_slot_set_match"
    elif not api_only and index_only:
        relationship = "validblocks_slot_set_is_subset_of_old_faithful_index"
    elif api_only and not index_only:
        relationship = "old_faithful_slot_set_is_subset_of_validblocks"
    else:
        relationship = "slot_sets_differ_in_both_directions"
    count_delta = expected_total - len(index_slots)
    if relationship == "validblocks_slot_set_is_subset_of_old_faithful_index" and count_delta == -len(index_only):
        count_interpretation = (
            f"The count delta is exactly the {len(index_only)} Old Faithful indexed block slots not present in the "
            "ValidBlocks paginated listing. This localizes the numeric difference to cross-source listing coverage; "
            "the provider's underlying reason for omitting those rows remains unknown."
        )
    else:
        count_interpretation = (
            "The full slot-set comparison does not reduce to a simple subset count; inspect both difference sets. "
            "No cause is inferred from counts alone."
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "epoch": EPOCH,
        "epoch_slot_range": {"start_inclusive": START_SLOT, "end_exclusive": END_SLOT_EXCLUSIVE},
        "source": {
            "name": "ValidBlocks /api/blocks-live",
            "url_template": f"{API_URL}?epoch={EPOCH}&page={{page}}&limit={REQUESTED_LIMIT}",
            "api_documentation": "https://dashboards.validblocks.com/api-docs",
            "result_semantics": "per-block produced-block listing; not a scheduled leader map",
            "requested_limit": requested_limit,
            "effective_page_size_inferred": (expected_total + total_pages - 1) // total_pages,
            "total_pages": total_pages,
            "reported_total_blocks": expected_total,
            "reported_total_blocks_all": first_total_all,
            "response_rows_across_pages": page_rows_total,
            "requested_accept_encoding": "gzip",
            "transfer_encodings_seen": sorted({receipt["content_encoding"] for receipt in receipts}),
            "total_wire_response_bytes": sum(receipt["wire_response_bytes"] for receipt in receipts),
            "total_decoded_json_bytes": sum(receipt["response_bytes"] for receipt in receipts),
            "response_hash_semantics": "response_bytes and response_sha256 cover decoded JSON bytes; wire_response_bytes records transferred body size",
            "unique_returned_slots": len(api_slots),
            "duplicate_row_occurrences": duplicate_rows,
            "identity_conflicting_duplicate_slots": identity_conflicts,
            "normalized_slot_identity_sha256": normalized.hexdigest(),
            "page_receipt_count": len(receipts),
            "page_receipts": receipts,
        },
        "independent_old_faithful_index": index_meta,
        "slot_set_comparison": {
            "relationship": relationship,
            "intersection_slots": len(api_slots & index_slots),
            "validblocks_only_slots": len(api_only),
            "old_faithful_only_indexed_block_slots": len(index_only),
            "validblocks_minus_old_faithful_count": count_delta,
            "slots_absent_from_old_faithful_index_within_epoch": (END_SLOT_EXCLUSIVE - START_SLOT) - len(index_slots),
            "count_interpretation": count_interpretation,
            "missing_from_validblocks_sample": index_only[:20],
            "api_only_sample": api_only[:20],
            "skipped_slot_classification": (
                "not determined: absence from the Old Faithful block-slot index alone cannot distinguish a skipped "
                "slot from archive omission; no full independent block-presence source was fetched for these slots"
            ),
        },
        "quality": {
            "all_pages_contiguous": True,
            "response_body_hashes_and_row_replays_match": True,
            "wire_transfer_metadata_present_for_all_pages": all(receipt["wire_response_bytes"] > 0 for receipt in receipts),
            "page_metadata_consistent": True,
            "fetched_rows_match_provider_total": page_rows_total == expected_total,
            "provider_slots_unique": duplicate_rows == 0,
            "provider_slots_inside_epoch": True,
            "old_faithful_index_unique_and_hashed": True,
            "identity_sampled_crosscheck_from_prior_evidence": "849/849 matched; not repeated in this count audit",
        },
        "execution": {
            "run_1": "all API pages fetched sequentially with gzip requested, transfer encoding/bytes recorded, and decoded JSON checkpointed in SQLite as gzip blobs",
            "run_2": "deterministic offline replay of every saved response, checksum, page row and summary; no second API crawl",
            "independent_check": "complete ValidBlocks slot set compared against local Old Faithful epoch slot index",
            "hpc_used": False,
            "car_or_snapshot_downloaded": False,
            "page_receipts_csv": None,
            "difference_csv": None,
        },
        "scope_limits": [
            "ValidBlocks documents /api/blocks-live as a per-block list for a selected epoch and states that endpoints are rate-limited; requests were sequential with a delay.",
            "This compares produced-block listing slots only. It does not create an assigned leader for any skipped slot.",
            "Old Faithful slot-index absence is not automatically classified as a skipped slot; archive omission remains possible.",
            "A full page traversal can identify the exact cross-source difference set but does not explain ValidBlocks' upstream ingestion policy.",
            "The local compressed page database is not committed; compact report, per-page digests and difference CSV are the tracked evidence.",
        ],
    }


def write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def write_outputs(
    report_path: Path,
    diff_path: Path,
    report: dict[str, Any],
    connection: sqlite3.Connection,
    *,
    index_path: Path,
    database_path: Path,
    delay_seconds: float,
    page_fetches_this_invocation: int,
) -> None:
    diff_sidecar_path = diff_path.with_name(diff_path.name + ".sha256")
    for path in (report_path, report_path.with_name(report_path.name + ".sha256"), diff_path, diff_sidecar_path):
        if path.exists():
            raise AuditError(f"refusing to overwrite existing evidence: {path}")
    summary_hash = canonical_hash(report)
    replay = analyze_database(connection, index_path)
    if canonical_hash(replay) != summary_hash:
        raise AuditError("Run 2 offline replay does not match Run 1 analysis")
    report["execution"]["inter_request_delay_seconds"] = delay_seconds
    report["execution"]["page_fetches_this_invocation"] = page_fetches_this_invocation
    diff_path.parent.mkdir(parents=True, exist_ok=True)
    api_rows = {int(slot): identity for slot, identity in connection.execute("SELECT slot,identity FROM block_rows ORDER BY slot,identity")}
    index_slots, _ = read_index(index_path)
    api_slots = set(api_rows)
    diff_rows = [("old_faithful_only", slot, "") for slot in sorted(index_slots - api_slots)]
    diff_rows += [("validblocks_only", slot, api_rows[slot]) for slot in sorted(api_slots - index_slots)]
    import io
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["difference_type", "slot", "validblocks_identity"])
    writer.writerows(diff_rows)
    csv_bytes = buffer.getvalue().encode("utf-8")
    report["execution"]["page_receipts_csv"] = None
    report["execution"]["difference_csv"] = diff_path.name
    report["execution"]["difference_csv_sha256"] = sha256_bytes(csv_bytes)
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    report["execution"]["local_response_database"] = {
        "path": database_path.relative_to(Path(__file__).resolve().parents[3]).as_posix(),
        "bytes": database_path.stat().st_size,
        "sha256": sha256_file(database_path),
        "git_tracked": False,
    }
    report_bytes = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    report_hash = sha256_bytes(report_bytes)
    sidecar = f"{report_hash}  {report_path.name}\n".encode("ascii")
    csv_sidecar = f"{sha256_bytes(csv_bytes)}  {diff_path.name}\n".encode("ascii")
    write_new(diff_path, csv_bytes)
    try:
        write_new(diff_sidecar_path, csv_sidecar)
        write_new(report_path, report_bytes)
        write_new(report_path.with_name(report_path.name + ".sha256"), sidecar)
    except Exception:
        report_path.unlink(missing_ok=True)
        report_path.with_name(report_path.name + ".sha256").unlink(missing_ok=True)
        diff_sidecar_path.unlink(missing_ok=True)
        diff_path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    repo_root = Path(__file__).resolve().parents[3]
    parser.add_argument("--database", type=Path, default=Path("research/solana/data/tmp/validblocks-e1064-pages.sqlite3"))
    parser.add_argument("--index", type=Path, default=Path("research/solana/data/raw/epoch=1064/epoch-1064.slots.txt"))
    parser.add_argument("--report", type=Path, default=Path("research/solana/pipeline/evidence/m2-03/validblocks-e1064-full-pagination-20261114.json"))
    parser.add_argument("--difference-csv", type=Path, default=Path("research/solana/pipeline/evidence/m2-03/validblocks-e1064-full-pagination-diff-20261114.csv"))
    parser.add_argument("--delay-seconds", type=float, default=DEFAULT_DELAY_SECONDS)
    parser.add_argument("--timeout-seconds", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--min-free-bytes", type=int, default=DEFAULT_MIN_FREE_BYTES)
    parser.add_argument("--max-pages", type=int, help="bounded preflight/checkpoint only; no final report is written")
    parser.add_argument("--offline-replay", action="store_true", help="verify a completed local database without HTTP requests")
    args = parser.parse_args(argv)
    if args.delay_seconds < 0 or args.timeout_seconds <= 0 or args.min_free_bytes < 0:
        parser.error("delay must be nonnegative; timeout must be positive; disk reserve must be nonnegative")
    if args.max_pages is not None and args.max_pages < 1:
        parser.error("--max-pages must be positive")

    def resolve(path: Path) -> Path:
        return path if path.is_absolute() else repo_root / path

    database, index_path = resolve(args.database), resolve(args.index)
    report_path, diff_path = resolve(args.report), resolve(args.difference_csv)
    if not args.offline_replay:
        if not index_path.is_file():
            parser.exit(2, f"ERROR: required local index missing: {index_path}\n")
        if index_path.stat().st_size > MAX_INDEX_BYTES:
            parser.exit(2, "ERROR: Old Faithful index exceeds the 8 MB safety cap\n")
        free = os.statvfs(database.parent).f_bavail * os.statvfs(database.parent).f_frsize if hasattr(os, "statvfs") else None
        if free is None:
            import shutil
            free = shutil.disk_usage(database.parent if database.parent.exists() else repo_root).free
        if free < args.min_free_bytes:
            parser.exit(2, f"ERROR: free space {free} is below configured reserve {args.min_free_bytes}; no request made\n")

    connection = open_database(database)
    try:
        page_fetches = 0
        if not args.offline_replay:
            progress = collect_pages(
                connection, max_pages=args.max_pages,
                delay_seconds=args.delay_seconds, timeout=args.timeout_seconds,
            )
            if progress["stored_pages"] < progress["expected_pages"]:
                print(json.dumps({"status": "checkpointed_partial", **progress, "database": database.as_posix()}, indent=2))
                return 0
            page_fetches = progress["page_fetches_this_invocation"]
        report = analyze_database(connection, index_path)
        if args.max_pages is not None and not args.offline_replay:
            print(json.dumps({"status": "complete_preflight_only", "pages": report["source"]["total_pages"]}, indent=2))
            return 0
        write_outputs(
            report_path, diff_path, report, connection,
            index_path=index_path, database_path=database,
            delay_seconds=args.delay_seconds,
            page_fetches_this_invocation=page_fetches,
        )
        print(json.dumps({
            "status": "complete",
            "report": report_path.relative_to(repo_root).as_posix(),
            "difference_csv": diff_path.relative_to(repo_root).as_posix(),
            "pages": report["source"]["page_receipt_count"],
            "rows": report["source"]["response_rows_across_pages"],
            "unique_slots": report["source"]["unique_returned_slots"],
            "count_delta": report["slot_set_comparison"]["validblocks_minus_old_faithful_count"],
            "set_relationship": report["slot_set_comparison"]["relationship"],
        }, indent=2, ensure_ascii=False))
        return 0
    except (OSError, sqlite3.Error, AuditError, ValueError) as error:
        parser.exit(2, f"ERROR: {error}\n")
    finally:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
