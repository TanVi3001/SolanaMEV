#!/usr/bin/env python3
"""Inspect only a bounded byte-range prefix of public epoch stake sidecars."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BUCKET_URL = "https://storage.googleapis.com/marinade-solana-snapshot-mainnet/{epoch}/{object_name}"
MAX_BYTES = 8192
ARRAY_NAME = {"stakes.json": "stake_metas", "validators.json": "validator_metas"}
USER_AGENT = "SolanaMEV-M2-stake-sidecar-prefix-probe/1.0"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_utf8_lf(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def inspect_prefix(epoch: int, object_name: str, timeout: float) -> dict[str, Any]:
    url = BUCKET_URL.format(epoch=epoch, object_name=object_name)
    request = urllib.request.Request(
        url,
        headers={"Range": f"bytes=0-{MAX_BYTES - 1}", "User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            sample = response.read(MAX_BYTES)
            content_range = response.headers.get("Content-Range")
            base: dict[str, Any] = {
                "epoch": epoch,
                "object_name": object_name,
                "source_uri": url,
                "http_status": response.status,
                "requested_range": f"bytes=0-{MAX_BYTES - 1}",
                "bytes_read_max": MAX_BYTES,
                "bytes_received": len(sample),
                "content_range": content_range,
                "content_length": response.headers.get("Content-Length"),
                "stored_content_length": response.headers.get("x-goog-stored-content-length"),
                "etag": response.headers.get("ETag"),
                "generation": response.headers.get("x-goog-generation"),
                "storage_class": response.headers.get("x-goog-storage-class"),
            }
            if response.status != 206 or not content_range:
                return {**base, "classification": "range_not_confirmed; body_read_was_bounded"}
            text = sample.decode("utf-8", errors="strict")
            epoch_match = re.search(r'"epoch"\s*:\s*(\d+)', text)
            slot_match = re.search(r'"slot"\s*:\s*(\d+)', text)
            array_name = ARRAY_NAME[object_name]
            marker = re.search(rf'"{array_name}"\s*:\s*\[', text)
            first_record_fields: list[str] | None = None
            first_record_complete = False
            if marker:
                decoder = json.JSONDecoder()
                try:
                    first_record, _ = decoder.raw_decode(text[marker.end() :].lstrip())
                    if isinstance(first_record, dict):
                        first_record_fields = sorted(first_record)
                        first_record_complete = True
                except json.JSONDecodeError:
                    pass
            return {
                **base,
                "classification": "range_prefix_inspected",
                "top_level_epoch": int(epoch_match.group(1)) if epoch_match else None,
                "top_level_slot": int(slot_match.group(1)) if slot_match else None,
                "record_array": array_name,
                "first_record_complete_in_prefix": first_record_complete,
                "first_record_field_names": first_record_fields,
                "scope_note": "Only the first bounded byte range was read. No complete object was downloaded or stored.",
            }
    except urllib.error.HTTPError as error:
        return {"epoch": epoch, "source_uri": url, "http_status": error.code, "classification": "http_error"}
    except (urllib.error.URLError, TimeoutError, UnicodeDecodeError) as error:
        return {"epoch": epoch, "source_uri": url, "http_status": None, "classification": f"{type(error).__name__}: {error}"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", type=int, nargs="+", default=[1020, 1024])
    parser.add_argument("--objects", choices=sorted(ARRAY_NAME), nargs="+", default=list(ARRAY_NAME))
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.timeout_seconds <= 0 or any(epoch < 0 for epoch in args.epochs):
        parser.error("timeout must be positive and epochs must be non-negative")

    report = {
        "schema_version": "m2-03.stake-sidecar-prefix-probe.v1",
        "checked_at_utc": utc_now(),
        "max_bytes_per_object": MAX_BYTES,
        "epochs": list(args.epochs),
        "object_names": list(args.objects),
        "results": [
            inspect_prefix(epoch, object_name, args.timeout_seconds)
            for epoch in args.epochs
            for object_name in args.objects
        ],
        "probe_implementation": {
            "path": Path(__file__).name,
            "sha256": sha256_file(Path(__file__)),
        },
        "interpretation": (
            "A prefix may expose schema and vintage markers, but this is not a full-file integrity check or proof that "
            "the sidecar contains the exact epoch_stakes(E) vote-account state used by Agave for leader scheduling."
        ),
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.report.with_suffix(args.report.suffix + ".tmp")
    write_utf8_lf(temporary, json.dumps(report, indent=2, sort_keys=True) + "\n")
    temporary.replace(args.report)
    digest = sha256_file(args.report)
    with args.report.with_suffix(args.report.suffix + ".sha256").open("w", encoding="ascii", newline="\n") as handle:
        handle.write(f"{digest}  {args.report.name}\n")
    print(json.dumps({"report": str(args.report), "sha256": digest, "epochs": len(args.epochs), "bytes_per_object_max": MAX_BYTES}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
