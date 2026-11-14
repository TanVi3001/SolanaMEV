#!/usr/bin/env python3
"""Bounded metadata/page probe for the e1064 ValidBlocks count discrepancy."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


EPOCH = 1064
START_SLOT = 459_648_000
END_SLOT_EXCLUSIVE = 460_080_000
REQUESTED_PAGE_LIMIT = 5_000
MAX_RESPONSE_BYTES = 1_000_000
MAX_INDEX_BYTES = 8_000_000
EPOCHS_URL = "https://dashboards.validblocks.com/api/blocks-epochs"
LIVE_URL = (
    "https://dashboards.validblocks.com/api/blocks-live"
    f"?epoch={EPOCH}&page=1&limit={REQUESTED_PAGE_LIMIT}"
)
SCHEMA_VERSION = "solanamev.m2_03.validblocks_e1064_scope.v1"


class ProbeError(RuntimeError):
    pass


def _get_json(url: str, timeout: float) -> tuple[dict[str, Any], dict[str, Any]]:
    request = Request(url, headers={"User-Agent": "SolanaMEV-research-evidence/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            status = int(response.status)
    except HTTPError as error:
        raise ProbeError(f"HTTP request to {url.split('?')[0]} failed with status {error.code}") from None
    except (OSError, URLError, TimeoutError) as error:
        raise ProbeError(f"HTTP request to {url.split('?')[0]} failed ({error.__class__.__name__})") from None
    if status != 200:
        raise ProbeError(f"HTTP request returned status {status}")
    if len(body) > MAX_RESPONSE_BYTES:
        raise ProbeError("HTTP response exceeded the 1 MB safety cap")
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProbeError("HTTP response was not valid JSON") from None
    if not isinstance(payload, dict):
        raise ProbeError("HTTP response root must be an object")
    return payload, {
        "url": url,
        "http_status": status,
        "response_bytes": len(body),
        "response_sha256": hashlib.sha256(body).hexdigest(),
    }


def summarize_epoch_catalog(payload: dict[str, Any]) -> dict[str, Any]:
    rows = payload.get("epochs")
    if not isinstance(rows, list):
        raise ProbeError("blocks-epochs response has no epochs array")
    matches = [row for row in rows if isinstance(row, dict) and row.get("epoch") == EPOCH]
    if len(matches) != 1:
        raise ProbeError("blocks-epochs response did not contain exactly one e1064 row")
    row = matches[0]
    required = {"totalBlocks", "startSlot", "lastSlot", "sealed", "live"}
    if not required.issubset(row):
        raise ProbeError("e1064 epoch row is missing expected metadata fields")
    if (int(row["startSlot"]), int(row["lastSlot"])) != (START_SLOT, END_SLOT_EXCLUSIVE - 1):
        raise ProbeError("e1064 slot bounds did not match the configured epoch range")
    return {
        "epoch": EPOCH,
        "total_blocks": int(row["totalBlocks"]),
        "start_slot": int(row["startSlot"]),
        "last_slot": int(row["lastSlot"]),
        "sealed": bool(row["sealed"]),
        "live": bool(row["live"]),
    }


def summarize_live_page(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("epoch") != EPOCH or payload.get("page") != 1:
        raise ProbeError("blocks-live response did not match the requested e1064 page 1")
    rows = payload.get("blocks")
    if not isinstance(rows, list):
        raise ProbeError("blocks-live response has no blocks array")
    slots: list[int] = []
    for row in rows:
        if not isinstance(row, dict) or "slot" not in row:
            raise ProbeError("blocks-live page contains a row without a slot")
        slot = int(row["slot"])
        if not START_SLOT <= slot < END_SLOT_EXCLUSIVE:
            raise ProbeError("blocks-live page contains a slot outside e1064")
        slots.append(slot)
    total = int(payload.get("totalBlocks", -1))
    total_all = int(payload.get("totalBlocksAll", -1))
    pages = int(payload.get("totalPages", -1))
    if total < 0 or total_all < 0 or pages < 1:
        raise ProbeError("blocks-live response is missing total metadata")
    if total != total_all:
        raise ProbeError("unfiltered e1064 blocks-live totals differ")
    if not rows or not slots:
        raise ProbeError("blocks-live page 1 is unexpectedly empty")
    return {
        "epoch": EPOCH,
        "total_blocks": total,
        "total_blocks_all": total_all,
        "page": 1,
        "total_pages": pages,
        "requested_limit": REQUESTED_PAGE_LIMIT,
        "returned_rows": len(rows),
        "first_slot": slots[0],
        "last_slot": slots[-1],
        "response_rows_below_requested_limit": len(rows) < REQUESTED_PAGE_LIMIT,
        "implied_page_size_from_total_pages": math.ceil(total / pages),
    }


def summarize_slot_index(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ProbeError(f"Old Faithful slot index is missing: {path}")
    size = path.stat().st_size
    if size > MAX_INDEX_BYTES:
        raise ProbeError("Old Faithful slot index exceeded the 8 MB safety cap")
    digest = hashlib.sha256()
    slots: list[int] = []
    with path.open("rb") as stream:
        for raw_line in stream:
            digest.update(raw_line)
            try:
                slots.append(int(raw_line.strip()))
            except ValueError:
                raise ProbeError("Old Faithful slot index contains a non-integer row") from None
    if not slots:
        raise ProbeError("Old Faithful slot index is empty")
    unique = set(slots)
    inside = sum(START_SLOT <= slot < END_SLOT_EXCLUSIVE for slot in slots)
    outside = len(slots) - inside
    return {
        "path": "research/solana/data/raw/epoch=1064/epoch-1064.slots.txt",
        "bytes": size,
        "sha256": digest.hexdigest(),
        "rows": len(slots),
        "unique_slots": len(unique),
        "duplicate_rows": len(slots) - len(unique),
        "in_epoch_block_slots": inside,
        "outside_epoch_boundary_rows": outside,
        "min_slot": min(slots),
        "max_slot": max(slots),
    }


def build_report(
    epochs_payload: dict[str, Any],
    epochs_meta: dict[str, Any],
    live_payload: dict[str, Any],
    live_meta: dict[str, Any],
    index_path: Path,
) -> dict[str, Any]:
    epochs = summarize_epoch_catalog(epochs_payload)
    live = summarize_live_page(live_payload)
    index = summarize_slot_index(index_path)
    delta = live["total_blocks"] - index["in_epoch_block_slots"]
    return {
        "schema_version": SCHEMA_VERSION,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "run_label": "bounded scripted capture",
        "epoch_range": {"epoch": EPOCH, "start_slot": START_SLOT, "end_slot_exclusive": END_SLOT_EXCLUSIVE},
        "requests": {"blocks_epochs": epochs_meta, "blocks_live_page_1": live_meta},
        "validblocks_epoch_catalog": epochs,
        "validblocks_blocks_live": live,
        "old_faithful_index": index,
        "comparison": {
            "blocks_epochs_matches_blocks_live": epochs["total_blocks"] == live["total_blocks"],
            "validblocks_minus_old_faithful_in_epoch": delta,
            "discrepancy_explained": False,
            "interpretation": (
                "This is a count difference between ValidBlocks stored block metadata and the Old Faithful "
                "in-epoch slot index. It does not establish 590 skipped slots, chain omissions, or a causal event."
            ),
        },
        "scope_limits": [
            "Only the epoch catalog and one blocks-live page were requested; no full API pagination was performed.",
            "No Solana RPC, CAR, block body, snapshot, or HPC was used.",
            "No raw API response body was saved; byte counts and SHA-256 digests are recorded.",
            "The Old Faithful index is local-only and remains excluded from Git.",
        ],
        "source_documentation": {
            "validblocks_api": "https://dashboards.validblocks.com/api-docs",
            "old_faithful_files": "https://docs.old-faithful.net/references/of1-files",
        },
    }


def _write_new(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def run_probe(repo_root: Path, report_path: Path, *, timeout: float = 45.0, delay: float = 1.0) -> dict[str, Any]:
    if report_path.exists() or report_path.with_name(report_path.name + ".sha256").exists():
        raise ProbeError("Refusing to overwrite an existing report or checksum")
    index_path = repo_root / "research/solana/data/raw/epoch=1064/epoch-1064.slots.txt"
    if index_path.stat().st_size > MAX_INDEX_BYTES:
        raise ProbeError("Old Faithful slot index exceeded the 8 MB safety cap")
    epochs_payload, epochs_meta = _get_json(EPOCHS_URL, timeout)
    time.sleep(delay)
    live_payload, live_meta = _get_json(LIVE_URL, timeout)
    report = build_report(epochs_payload, epochs_meta, live_payload, live_meta, index_path)
    report_bytes = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    report_hash = hashlib.sha256(report_bytes).hexdigest()
    sidecar = f"{report_hash}  {report_path.name}\n".encode("ascii")
    _write_new(report_path, report_bytes)
    try:
        _write_new(report_path.with_name(report_path.name + ".sha256"), sidecar)
    except Exception:
        report_path.unlink(missing_ok=True)
        raise
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("research/solana/pipeline/evidence/m2-03/validblocks-e1064-count-scope-20261114.json"),
    )
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--delay", type=float, default=1.0)
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parents[3]
    report_path = args.report if args.report.is_absolute() else repo_root / args.report
    try:
        report = run_probe(repo_root, report_path, timeout=args.timeout, delay=args.delay)
    except (OSError, ProbeError, ValueError) as error:
        parser.exit(2, f"ERROR: {error}\n")
    print(json.dumps({
        "status": "captured",
        "report": report_path.relative_to(repo_root).as_posix(),
        "comparison": report["comparison"],
        "validblocks": {
            "blocks_epochs_total": report["validblocks_epoch_catalog"]["total_blocks"],
            "blocks_live_total": report["validblocks_blocks_live"]["total_blocks"],
            "page_rows": report["validblocks_blocks_live"]["returned_rows"],
            "total_pages": report["validblocks_blocks_live"]["total_pages"],
        },
        "old_faithful": report["old_faithful_index"],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
