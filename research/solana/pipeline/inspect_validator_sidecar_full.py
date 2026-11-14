#!/usr/bin/env python3
"""Fetch and audit only the small public validators.json sidecars for M2-03.

The request is bounded by both the published object size and a hard byte cap.
Payloads are parsed in memory and are never written to disk by this tool.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


BUCKET_URL = "https://storage.googleapis.com/marinade-solana-snapshot-mainnet/{epoch}/validators.json"
HARD_MAX_OBJECT_BYTES = 8_000_000
IDENTITY_KEYS = {
    "node_pubkey",
    "node_identity",
    "node_identity_pubkey",
    "identity_pubkey",
    "validator_identity",
    "identity",
}
USER_AGENT = "SolanaMEV-M2-03-validator-sidecar-audit/1.0"


class AuditError(ValueError):
    """Raised when source metadata or a bounded sidecar fails validation."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_metadata(index_path: Path) -> tuple[dict[int, dict[str, Any]], str]:
    try:
        declared_hash, declared_name = index_path.with_name(index_path.name + ".sha256").read_text(
            encoding="ascii"
        ).strip().split(maxsplit=1)
        raw = index_path.read_bytes()
    except (OSError, ValueError) as error:
        raise AuditError("Missing or unreadable checksummed predecessor object index") from error
    if declared_name != index_path.name or sha256_bytes(raw) != declared_hash:
        raise AuditError("Predecessor object index checksum does not match its sidecar")
    try:
        index = json.loads(raw)
    except json.JSONDecodeError as error:
        raise AuditError("Predecessor object index is not valid JSON") from error
    if index.get("schema_version") != "m2-03.snapshot-index-probe.v1":
        raise AuditError("Unexpected predecessor object-index schema")

    expected: dict[int, dict[str, Any]] = {}
    for row in index.get("results", []):
        epoch = row.get("epoch")
        if epoch not in (1019, 1023):
            continue
        matches = [
            item for item in row.get("stake_and_validator_outputs", [])
            if item.get("name") == f"{epoch}/validators.json"
        ]
        if len(matches) != 1:
            raise AuditError(f"Expected one validators.json index row for e{epoch}")
        item = matches[0]
        try:
            size = int(item["size_bytes"])
            generation = str(item["generation"])
            md5 = base64.b64decode(item["md5_base64"], validate=True)
        except (KeyError, TypeError, ValueError) as error:
            raise AuditError(f"Incomplete size/generation/MD5 metadata for e{epoch}") from error
        if size <= 0 or len(md5) != 16 or not generation.isdigit():
            raise AuditError(f"Invalid object metadata for e{epoch}")
        expected[epoch] = {
            "size_bytes": size,
            "generation": generation,
            "md5_base64": item["md5_base64"],
            "md5_hex": md5.hex(),
            "storage_class": item.get("storage_class"),
        }
    if set(expected) != {1019, 1023}:
        raise AuditError("The pinned index must contain e1019 and e1023 validators.json")
    return expected, declared_hash


def summarize_payload(payload: bytes, epoch: int, expected: dict[str, Any]) -> dict[str, Any]:
    if len(payload) != expected["size_bytes"]:
        raise AuditError(f"e{epoch} body size differs from the indexed object size")
    digest = hashlib.md5(payload).digest()
    if digest.hex() != expected["md5_hex"]:
        raise AuditError(f"e{epoch} payload MD5 differs from the independent object index")
    try:
        root = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AuditError(f"e{epoch} validators.json is not valid UTF-8 JSON") from error
    if not isinstance(root, dict) or root.get("epoch") != epoch:
        raise AuditError(f"e{epoch} sidecar root is not an object for the expected epoch")
    rows = root.get("validator_metas")
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise AuditError(f"e{epoch} has no non-empty validator_metas object array")

    all_fields: set[str] = set()
    identity_rows = 0
    vote_account_rows = 0
    stake_rows = 0
    vote_accounts: set[str] = set()
    duplicate_vote_accounts = 0
    for row in rows:
        fields = {str(key) for key in row}
        all_fields.update(fields)
        if any(key in row and row[key] not in (None, "") for key in IDENTITY_KEYS):
            identity_rows += 1
        vote = row.get("vote_account")
        if isinstance(vote, str) and vote:
            vote_account_rows += 1
            if vote in vote_accounts:
                duplicate_vote_accounts += 1
            vote_accounts.add(vote)
        if row.get("stake") is not None:
            stake_rows += 1

    vintage_metadata: dict[str, Any] = {}
    for key, value in root.items():
        normalized = str(key).lower()
        if any(marker in normalized for marker in ("vintage", "epoch_stakes", "schedule")):
            if isinstance(value, (str, int, float, bool)) or value is None:
                vintage_metadata[str(key)] = value
            else:
                vintage_metadata[str(key)] = f"<{type(value).__name__}>"

    return {
        "epoch": epoch,
        "target_schedule_epoch": epoch + 1,
        "object_name": f"{epoch}/validators.json",
        "object_size_bytes": len(payload),
        "object_md5_hex": digest.hex(),
        "object_sha256": sha256_bytes(payload),
        "root_fields": sorted(str(key) for key in root),
        "root_slot": root.get("slot"),
        "validator_meta_rows": len(rows),
        "validator_meta_field_union": sorted(all_fields),
        "rows_with_vote_account": vote_account_rows,
        "rows_with_stake": stake_rows,
        "rows_with_direct_identity_candidate": identity_rows,
        "direct_identity_candidate_rows_complete": identity_rows == len(rows),
        "unique_vote_accounts": len(vote_accounts),
        "duplicate_vote_account_rows": duplicate_vote_accounts,
        "vintage_or_schedule_root_metadata": vintage_metadata,
        "indexed_storage_class": expected.get("storage_class"),
        "index_md5_base64": expected["md5_base64"],
    }


def inspect_epoch(epoch: int, expected: dict[str, Any], *, timeout: float, max_bytes: int) -> dict[str, Any]:
    size = int(expected["size_bytes"])
    if size > max_bytes or size > HARD_MAX_OBJECT_BYTES:
        raise AuditError(f"e{epoch} object size {size} exceeds the configured hard cap")
    request = urllib.request.Request(
        BUCKET_URL.format(epoch=epoch),
        headers={
            "Range": f"bytes=0-{size - 1}",
            "If-Match": f'"{expected["md5_hex"]}"',
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_range = response.headers.get("Content-Range")
            generation = response.headers.get("x-goog-generation")
            stored_size = response.headers.get("x-goog-stored-content-length")
            etag = (response.headers.get("ETag") or "").strip('"').lower()
            body = response.read(max_bytes + 1)
            if response.status != 206:
                raise AuditError(f"e{epoch} expected HTTP 206 for bounded Range, received {response.status}")
            if content_range != f"bytes 0-{size - 1}/{size}":
                raise AuditError(f"e{epoch} Content-Range differs from the exact indexed object size")
            if generation != expected["generation"] or stored_size != str(size):
                raise AuditError(f"e{epoch} response generation or stored size differs from the independent index")
            if etag != expected["md5_hex"]:
                raise AuditError(f"e{epoch} HTTP ETag differs from the independent GCS MD5")
            observation = summarize_payload(body, epoch, expected)
            return {
                **observation,
                "http_status": response.status,
                "content_range": content_range,
                "response_generation": generation,
                "response_stored_size_bytes": int(stored_size),
                "etag_md5_matches_index": True,
                "generation_and_size_match_index": True,
                "requested_range_bytes": size,
                "raw_payload_saved": False,
            }
    except urllib.error.HTTPError as error:
        raise AuditError(f"e{epoch} public object returned HTTP {error.code}") from error
    except urllib.error.URLError as error:
        raise AuditError(f"e{epoch} public object request failed ({error.__class__.__name__})") from error


def write_report(output: Path, report: dict[str, Any], *, overwrite: bool = False) -> str:
    sidecar = output.with_name(output.name + ".sha256")
    if not overwrite and (output.exists() or sidecar.exists()):
        raise AuditError(f"Refusing to overwrite existing evidence or checksum: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_bytes(raw)
    temporary.replace(output)
    digest = sha256_file(output)
    sidecar.write_text(f"{digest}  {output.name}\n", encoding="ascii", newline="\n")
    return digest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-report", type=Path, required=True)
    parser.add_argument("--epochs", type=int, nargs="+", choices=(1019, 1023), default=(1019, 1023))
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument("--max-object-bytes", type=int, default=2_500_000)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    if args.timeout_seconds <= 0 or not 0 < args.max_object_bytes <= HARD_MAX_OBJECT_BYTES:
        parser.error("timeout must be positive and max-object-bytes must be between 1 and 8,000,000")
    try:
        expected, index_hash = load_metadata(args.index_report)
        observations = [
            inspect_epoch(epoch, expected[epoch], timeout=args.timeout_seconds, max_bytes=args.max_object_bytes)
            for epoch in args.epochs
        ]
        report = {
            "schema_version": "m2-03.validator-sidecar-full-audit-run.v1",
            "checked_at_utc": utc_now(),
            "run_scope": "Two small predecessor validators.json sidecars only; no snapshot, stakes.json, CAR, or block body.",
            "configured_max_object_bytes": args.max_object_bytes,
            "index_report": {
                "path": args.index_report.as_posix(),
                "sha256": index_hash,
            },
            "implementation": {
                "path": Path(__file__).name,
                "sha256": sha256_file(Path(__file__)),
            },
            "observations": observations,
            "raw_payloads_saved": False,
            "interpretation": (
                "This is a full-object schema/identity/vintage feasibility audit of small validator sidecars. "
                "It does not itself reconstruct or certify an assigned slot-to-node leader schedule."
            ),
        }
        digest = write_report(args.report, report, overwrite=args.overwrite)
    except (AuditError, OSError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps({"report": args.report.as_posix(), "sha256": digest, "epochs": len(observations)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
