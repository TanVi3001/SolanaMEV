#!/usr/bin/env python3
"""Independently verify the saved e1064 ValidBlocks pagination evidence offline."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any


EPOCH = 1064
START_SLOT = 459_648_000
END_SLOT_EXCLUSIVE = 460_080_000
SCHEMA_VERSION = "solanamev.m2_03.validblocks_e1064_independent_check.v2"
PAGE_SEMANTIC_FIELDS = ("page", "rows", "response_bytes", "response_sha256", "first_slot", "last_slot")
PAGE_TRANSFER_FIELDS = ("wire_response_bytes", "content_encoding")


class VerificationError(RuntimeError):
    pass


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise VerificationError(f"JSON root is not an object: {path}")
    return value


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    fields = sidecar.read_text(encoding="ascii").strip().split()
    actual = sha256_file(path)
    if len(fields) < 1 or fields[0].lower() != actual:
        raise VerificationError(f"SHA-256 sidecar mismatch: {path.name}")
    if len(fields) > 1 and fields[-1] != path.name:
        raise VerificationError(f"SHA-256 sidecar filename mismatch: {path.name}")
    return actual


def build_csv(rows: list[tuple[str, int, str]]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["difference_type", "slot", "validblocks_identity"])
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def semantic_page_receipts(receipts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{key: receipt.get(key) for key in PAGE_SEMANTIC_FIELDS} for receipt in receipts]


def wire_metadata_matches(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_source = left.get("source", {})
    right_source = right.get("source", {})
    fields = ("transfer_encodings_seen", "total_wire_response_bytes")
    if any(left_source.get(key) != right_source.get(key) for key in fields):
        return False
    left_receipts = left_source.get("page_receipts", [])
    right_receipts = right_source.get("page_receipts", [])
    if len(left_receipts) != len(right_receipts):
        return False
    return all(
        all(left_receipt.get(key) == right_receipt.get(key) for key in PAGE_TRANSFER_FIELDS)
        for left_receipt, right_receipt in zip(left_receipts, right_receipts)
    )


def semantic_reports_match(left: dict[str, Any], right: dict[str, Any], *, allow_wire_drift: bool) -> bool:
    fields = ("source", "independent_old_faithful_index", "slot_set_comparison", "quality", "scope_limits")
    if not allow_wire_drift:
        return all(left.get(key) == right.get(key) for key in fields)
    for key in fields:
        left_value = left.get(key)
        right_value = right.get(key)
        if key == "source" and isinstance(left_value, dict) and isinstance(right_value, dict):
            left_value = dict(left_value)
            right_value = dict(right_value)
            for source in (left_value, right_value):
                source.pop("transfer_encodings_seen", None)
                source.pop("total_wire_response_bytes", None)
                source["page_receipts"] = semantic_page_receipts(source.get("page_receipts", []))
        if left_value != right_value:
            return False
    return True


def resolve_path(repo_root: Path, path: Path) -> Path:
    return path if path.is_absolute() else repo_root / path


def display_path(repo_root: Path, path: Path) -> str:
    try:
        return path.relative_to(repo_root).as_posix()
    except ValueError:
        return path.as_posix()


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parents[3]
    evidence = repo_root / "research/solana/pipeline/evidence/m2-03"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database", type=Path,
        default=Path("research/solana/data/tmp/validblocks-e1064-pages.sqlite3"),
        help="local checkpoint created by compare_validblocks_e1064_pages.py",
    )
    parser.add_argument(
        "--index", type=Path,
        default=Path("research/solana/data/raw/epoch=1064/epoch-1064.slots.txt"),
        help="Old Faithful e1064 slots index; it is intentionally not stored in Git",
    )
    parser.add_argument(
        "--run1-report", type=Path,
        default=Path("research/solana/pipeline/evidence/m2-03/validblocks-e1064-full-pagination-20261114.json"),
    )
    parser.add_argument(
        "--run1-difference-csv", type=Path,
        default=Path("research/solana/pipeline/evidence/m2-03/validblocks-e1064-full-pagination-diff-20261114.csv"),
    )
    parser.add_argument("--run2-report", type=Path, help="optional independent replay report with its .sha256 sidecar")
    parser.add_argument("--run2-difference-csv", type=Path, help="optional independent replay CSV with its .sha256 sidecar")
    parser.add_argument("--prior-database", type=Path, help="optional pre-migration checkpoint for pages 1-64 preservation check")
    parser.add_argument(
        "--allow-wire-drift", action="store_true",
        help="compare decoded response hashes/rows while permitting transfer encoding or wire-size changes",
    )
    parser.add_argument(
        "--output", type=Path,
        default=Path("research/solana/data/tmp/validblocks-e1064-independent-check.json"),
        help="new report path; existing files are never overwritten",
    )
    args = parser.parse_args(argv)
    if bool(args.run2_report) != bool(args.run2_difference_csv):
        parser.error("--run2-report and --run2-difference-csv must be supplied together")

    database = resolve_path(repo_root, args.database)
    index_path = resolve_path(repo_root, args.index)
    run1_report_path = resolve_path(repo_root, args.run1_report)
    run1_csv_path = resolve_path(repo_root, args.run1_difference_csv)
    run2_report_path = resolve_path(repo_root, args.run2_report) if args.run2_report else None
    run2_csv_path = resolve_path(repo_root, args.run2_difference_csv) if args.run2_difference_csv else None
    prior_database = resolve_path(repo_root, args.prior_database) if args.prior_database else None
    output_path = resolve_path(repo_root, args.output)

    required_inputs = (database, index_path, run1_report_path, run1_csv_path)
    missing = [str(path) for path in required_inputs if not path.is_file()]
    if missing:
        raise VerificationError("required input is missing: " + ", ".join(missing))
    if run2_report_path and not run2_report_path.is_file():
        raise VerificationError(f"Run 2 report is missing: {run2_report_path}")
    if run2_csv_path and not run2_csv_path.is_file():
        raise VerificationError(f"Run 2 difference CSV is missing: {run2_csv_path}")
    if prior_database and not prior_database.is_file():
        raise VerificationError(f"prior checkpoint is missing: {prior_database}")

    run1_report_sha = verify_sidecar(run1_report_path)
    run1_csv_sha = verify_sidecar(run1_csv_path)
    run2_report_sha = verify_sidecar(run2_report_path) if run2_report_path else None
    run2_csv_sha = verify_sidecar(run2_csv_path) if run2_csv_path else None
    run1 = load_json(run1_report_path)
    run2 = load_json(run2_report_path) if run2_report_path else None
    if run2 and run1_csv_path.read_bytes() != run2_csv_path.read_bytes():
        raise VerificationError("Run 1 and Run 2 difference CSVs differ")
    if run2 and not semantic_reports_match(run1, run2, allow_wire_drift=args.allow_wire_drift):
        raise VerificationError("Run 1 and Run 2 semantic report sections differ")
    run2_wire_metadata_matches = wire_metadata_matches(run1, run2) if run2 else None

    source_report = run1["source"]
    page_total = int(source_report["total_pages"])
    expected_rows = int(source_report["reported_total_blocks"])
    page_receipts: list[dict[str, Any]] = []
    api_slots: set[int] = set()
    identities: dict[int, set[str]] = {}
    transfer_encodings: Counter[str] = Counter()
    total_decoded_bytes = 0
    total_wire_bytes = 0
    row_total = 0
    duplicate_page_rows = 0
    normalized_slot_identity = hashlib.sha256()
    previous_page_last_slot: int | None = None
    page_boundary_pairs_checked = 0
    page_row_count_distribution: Counter[int] = Counter()
    requested_limit = int(source_report.get("requested_limit", 0))
    if requested_limit < 0:
        raise VerificationError("Run 1 requested page limit is invalid")
    effective_page_size = int(source_report.get("effective_page_size_inferred", 0))
    if effective_page_size < 1:
        raise VerificationError("Run 1 lacks a valid inferred provider page size")

    with closing(sqlite3.connect(database)) as connection:
        pages = list(connection.execute(
            """SELECT page,url,response_bytes,response_sha256,payload_gzip,row_count,total_blocks,
                      total_blocks_all,total_pages,first_slot,last_slot,wire_response_bytes,content_encoding
               FROM pages ORDER BY page"""
        ))
        if [int(row[0]) for row in pages] != list(range(1, page_total + 1)):
            raise VerificationError("saved page numbers are not complete and contiguous")
        for row in pages:
            (page, url, response_bytes, response_sha256, payload_gzip, row_count, total_blocks,
             total_blocks_all, total_pages_value, first_slot, last_slot, wire_bytes, encoding) = row
            try:
                body = gzip.decompress(payload_gzip)
                payload = json.loads(body)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                raise VerificationError(f"page {page}: compressed payload is corrupt") from None
            if len(body) != response_bytes or sha256_bytes(body) != response_sha256:
                raise VerificationError(f"page {page}: decoded response byte count/hash mismatch")
            if payload.get("epoch") != EPOCH or payload.get("page") != page:
                raise VerificationError(f"page {page}: response epoch/page mismatch")
            if (int(payload.get("totalBlocks", -1)), int(payload.get("totalBlocksAll", -1)),
                    int(payload.get("totalPages", -1))) != (total_blocks, total_blocks_all, total_pages_value):
                raise VerificationError(f"page {page}: pagination totals differ from SQLite metadata")
            if (int(total_blocks), int(total_blocks_all), int(total_pages_value)) != (expected_rows, expected_rows, page_total):
                raise VerificationError(f"page {page}: provider totals changed across pages")
            blocks = payload.get("blocks")
            if not isinstance(blocks, list) or len(blocks) != row_count:
                raise VerificationError(f"page {page}: block count differs from page metadata")
            normalized: list[tuple[int, str]] = []
            for block in blocks:
                if not isinstance(block, dict) or not isinstance(block.get("slot"), int) or not isinstance(block.get("identity"), str):
                    raise VerificationError(f"page {page}: malformed slot/identity row")
                slot, identity = block["slot"], block["identity"]
                if not START_SLOT <= slot < END_SLOT_EXCLUSIVE or not identity:
                    raise VerificationError(f"page {page}: out-of-range slot or empty identity")
                normalized.append((slot, identity))
            page_slots = [slot for slot, _ in normalized]
            page_row_count_distribution[len(normalized)] += 1
            if len(normalized) > effective_page_size:
                raise VerificationError(f"page {page}: row count exceeds the inferred provider page size")
            if len(normalized) == 0:
                raise VerificationError(f"page {page}: empty page inside the reported page range")
            if any(left <= right for left, right in zip(page_slots, page_slots[1:])):
                raise VerificationError(f"page {page}: block slots are not strictly descending")
            if normalized:
                if (first_slot, last_slot) != (normalized[0][0], normalized[-1][0]):
                    raise VerificationError(f"page {page}: stored first/last slot does not match payload")
            elif first_slot is not None or last_slot is not None:
                raise VerificationError(f"page {page}: empty page has first/last slot metadata")
            stored_rows = list(connection.execute(
                "SELECT ordinal,slot,identity FROM block_rows WHERE page=? ORDER BY ordinal", (page,)
            ))
            expected_page_rows = [(ordinal, slot, identity) for ordinal, (slot, identity) in enumerate(normalized)]
            if stored_rows != expected_page_rows:
                raise VerificationError(f"page {page}: normalized SQLite rows differ from saved response")
            page_duplicate_count = sum(1 for slot, _ in normalized if slot in api_slots)
            if page_duplicate_count:
                duplicate_page_rows += page_duplicate_count
                raise VerificationError(
                    f"page {page}: contains {page_duplicate_count} duplicate slot occurrence(s) across pages"
                )
            if previous_page_last_slot is not None:
                if previous_page_last_slot <= normalized[0][0]:
                    raise VerificationError(f"page boundary before page {page} is not strictly descending")
                page_boundary_pairs_checked += 1
            previous_page_last_slot = normalized[-1][0]
            for slot, identity in normalized:
                api_slots.add(slot)
                identities.setdefault(slot, set()).add(identity)
                normalized_slot_identity.update(f"{slot}\t{identity}\n".encode("utf-8"))
            row_total += len(normalized)
            total_decoded_bytes += int(response_bytes)
            total_wire_bytes += int(wire_bytes)
            if int(wire_bytes) < 1 or encoding not in {"identity", "gzip", "x-gzip", "none"}:
                raise VerificationError(f"page {page}: invalid transfer encoding or wire length")
            transfer_encodings[str(encoding)] += 1
            page_receipts.append({
                "page": int(page), "rows": int(row_count), "response_bytes": int(response_bytes),
                "response_sha256": response_sha256, "wire_response_bytes": int(wire_bytes),
                "content_encoding": encoding, "first_slot": first_slot, "last_slot": last_slot,
            })
    if row_total != expected_rows:
        raise VerificationError("independent database replay does not match Run 1 provider row total")
    if len(api_slots) != expected_rows:
        raise VerificationError("provider row total does not equal the unique slot count")
    if source_report.get("response_rows_across_pages") != row_total:
        raise VerificationError("Run 1 aggregate response row count differs from independent page sum")
    if source_report.get("unique_returned_slots") != len(api_slots):
        raise VerificationError("Run 1 unique slot count differs from independent replay")
    if source_report.get("normalized_slot_identity_sha256") != normalized_slot_identity.hexdigest():
        raise VerificationError("Run 1 normalized slot/identity digest differs from independent replay")
    if page_boundary_pairs_checked != page_total - 1:
        raise VerificationError("not all adjacent page boundaries were independently checked")
    if effective_page_size != (expected_rows + page_total - 1) // page_total:
        raise VerificationError("Run 1 inferred provider page size is inconsistent with totalBlocks and totalPages")
    if any(receipt["rows"] != effective_page_size for receipt in page_receipts[:-1]):
        raise VerificationError("non-final pages do not match the inferred provider page size")
    if not 1 <= page_receipts[-1]["rows"] <= effective_page_size:
        raise VerificationError("final page row count is inconsistent with inferred provider page size")
    if (expected_rows + effective_page_size - 1) // effective_page_size != page_total:
        raise VerificationError("reported totalPages is inconsistent with inferred provider page size")
    captured_receipts = source_report["page_receipts"]
    if semantic_page_receipts(page_receipts) != semantic_page_receipts(captured_receipts):
        raise VerificationError("independent database replay does not match Run 1 decoded response hashes/rows")
    captured_wire_metadata_matches = wire_metadata_matches(run1, {"source": {"page_receipts": page_receipts,
        "transfer_encodings_seen": sorted(transfer_encodings), "total_wire_response_bytes": total_wire_bytes}})
    if not captured_wire_metadata_matches and not args.allow_wire_drift:
        raise VerificationError("transfer encoding or wire byte counts differ; pass --allow-wire-drift only to accept transport-only changes")

    raw_index = index_path.read_bytes()
    if len(raw_index) > 8_000_000:
        raise VerificationError("Old Faithful index exceeds the 8 MB safety cap")
    index_all = [int(line) for line in raw_index.splitlines()]
    if len(index_all) != len(set(index_all)):
        raise VerificationError("Old Faithful index contains duplicate slot rows")
    index_slots = {slot for slot in index_all if START_SLOT <= slot < END_SLOT_EXCLUSIVE}
    recorded_index_sha = run1.get("independent_old_faithful_index", {}).get("sha256")
    if not recorded_index_sha or str(recorded_index_sha).lower() != sha256_bytes(raw_index):
        raise VerificationError("Old Faithful index SHA-256 does not match Run 1 provenance")
    api_only = sorted(api_slots - index_slots)
    index_only = sorted(index_slots - api_slots)
    intersection = api_slots & index_slots
    if not api_only and index_only:
        relationship = "validblocks_slot_set_is_subset_of_old_faithful_index"
    elif api_only and not index_only:
        relationship = "old_faithful_slot_set_is_subset_of_validblocks"
    elif not api_only and not index_only:
        relationship = "exact_slot_set_match"
    else:
        relationship = "slot_sets_differ_in_both_directions"
    count_delta = expected_rows - len(index_slots)
    independent_rows = [("old_faithful_only", slot, "") for slot in index_only]
    independent_rows += [("validblocks_only", slot, next(iter(identities[slot]))) for slot in api_only]
    csv_bytes = build_csv(independent_rows)
    independent_csv_matches = csv_bytes == run1_csv_path.read_bytes()
    if not independent_csv_matches:
        raise VerificationError("independently reconstructed set-difference CSV differs from evidence")

    database_sha = sha256_file(database)
    index_sha = sha256_bytes(raw_index)
    database_report = run1.get("execution", {}).get("local_response_database", {})
    captured_database_sha = database_report.get("sha256")
    if source_report.get("normalized_slot_identity_sha256") is None:
        raise VerificationError("Run 1 report lacks normalized slot/identity digest")
    quality = run1.get("quality", {})
    if not all(quality.get(key) for key in (
        "all_pages_contiguous", "response_body_hashes_and_row_replays_match",
        "wire_transfer_metadata_present_for_all_pages", "page_metadata_consistent",
        "fetched_rows_match_provider_total", "provider_slots_unique", "provider_slots_inside_epoch",
        "old_faithful_index_unique_and_hashed",
    )):
        raise VerificationError("Run 1 report has a failed required quality field")
    if (relationship != run1["slot_set_comparison"]["relationship"]
            or len(intersection) != run1["slot_set_comparison"]["intersection_slots"]
            or len(api_only) != run1["slot_set_comparison"]["validblocks_only_slots"]
            or len(index_only) != run1["slot_set_comparison"]["old_faithful_only_indexed_block_slots"]
            or count_delta != run1["slot_set_comparison"]["validblocks_minus_old_faithful_count"]):
        raise VerificationError("independent slot-set result differs from Run 1 report")

    prior_checkpoint_pages_preserved: bool | None = None
    if prior_database:
        with closing(sqlite3.connect(prior_database)) as prior, closing(sqlite3.connect(database)) as current:
            old_rows = list(prior.execute("SELECT page,response_sha256,row_count FROM pages ORDER BY page"))
            saved_old_rows = list(current.execute(
                "SELECT page,response_sha256,row_count FROM pages WHERE page<=64 ORDER BY page"
            ))
        if len(old_rows) != 64 or old_rows != saved_old_rows:
            raise VerificationError("pre-migration checkpoint pages 1-64 were not preserved exactly")
        prior_checkpoint_pages_preserved = True

    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "epoch": EPOCH,
        "verification": {
            "status": "PASS",
            "method": "Independent stdlib replay from saved compressed response payloads plus Old Faithful index set comparison",
            "no_network_calls": True,
            "run1_run2_semantic_sections_match": True if run2 else None,
            "run1_run2_difference_csv_identical": True if run2 else None,
            "run1_checksum": run1_report_sha,
            "run2_checksum": run2_report_sha,
            "run1_difference_csv_sha256": run1_csv_sha,
            "run2_difference_csv_sha256": run2_csv_sha,
            "checkpoint_database_sha256": database_sha,
            "captured_checkpoint_sha256": captured_database_sha,
            "captured_checkpoint_sha256_matches": database_sha == captured_database_sha if captured_database_sha else None,
            "wire_metadata_matches_captured_report": captured_wire_metadata_matches,
            "wire_drift_allowed": args.allow_wire_drift,
            "run1_run2_wire_metadata_matches": run2_wire_metadata_matches,
            "prior_checkpoint_pages_1_to_64_preserved": prior_checkpoint_pages_preserved,
            "independent_difference_csv_matches": independent_csv_matches,
        },
        "pagination": {
            "pages_expected_and_verified": page_total,
            "page_range": [1, page_total],
            "provider_rows_expected_and_verified": expected_rows,
            "provider_unique_slots": len(api_slots),
            "duplicate_slot_occurrences": duplicate_page_rows,
            "identity_conflicting_slots": sum(1 for values in identities.values() if len(values) > 1),
            "page_slots_strictly_descending": True,
            "page_boundaries_strictly_descending": True,
            "page_boundary_pairs_checked": page_boundary_pairs_checked,
            "page_row_count_distribution": dict(sorted(page_row_count_distribution.items())),
            "requested_limit": requested_limit or None,
            "effective_page_size_inferred": effective_page_size,
            "final_page_rows": int(page_receipts[-1]["rows"]),
            "transfer_encoding_page_counts": dict(sorted(transfer_encodings.items())),
            "wire_response_bytes": total_wire_bytes,
            "decoded_json_bytes": total_decoded_bytes,
            "wire_byte_reduction_percent": round((1 - total_wire_bytes / total_decoded_bytes) * 100, 4),
        },
        "independent_old_faithful_comparison": {
            "index_path": "research/solana/data/raw/epoch=1064/epoch-1064.slots.txt",
            "index_sha256": index_sha,
            "indexed_block_slots_in_epoch": len(index_slots),
            "intersection_slots": len(intersection),
            "validblocks_only_slots": len(api_only),
            "old_faithful_only_indexed_block_slots": len(index_only),
            "validblocks_minus_old_faithful_count": count_delta,
            "set_relationship": relationship,
            "missing_from_validblocks": index_only,
            "skipped_slot_classification": "unknown; an indexed-block-list difference alone does not distinguish skipped slots from provider/archive omissions",
        },
    }
    if output_path.exists() or output_path.with_name(output_path.name + ".sha256").exists():
        raise VerificationError(f"refusing to overwrite verifier evidence: {output_path}")
    body = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    sidecar = f"{sha256_bytes(body)}  {output_path.name}\n".encode("ascii")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("xb") as stream:
        stream.write(body)
    try:
        with output_path.with_name(output_path.name + ".sha256").open("xb") as stream:
            stream.write(sidecar)
    except Exception:
        output_path.unlink(missing_ok=True)
        raise
    print(json.dumps({
        "status": "PASS",
        "report": display_path(repo_root, output_path),
        "report_sha256": sha256_bytes(body),
        "pages": page_total,
        "rows": row_total,
        "encoding_counts": dict(sorted(transfer_encodings.items())),
        "wire_byte_reduction_percent": report["pagination"]["wire_byte_reduction_percent"],
        "validblocks_only": len(api_only),
        "old_faithful_only": len(index_only),
        "count_delta": count_delta,
        "set_relationship": relationship,
        "run2_semantic_match": True if run2 else None,
        "captured_checkpoint_sha256_matches": report["verification"]["captured_checkpoint_sha256_matches"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, sqlite3.Error, json.JSONDecodeError, VerificationError, ValueError) as error:
        raise SystemExit(f"ERROR: {error}") from None
