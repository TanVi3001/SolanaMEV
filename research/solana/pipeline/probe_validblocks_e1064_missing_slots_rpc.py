#!/usr/bin/env python3
"""One bounded public Solana RPC check of ValidBlocks/Old Faithful e1064 differences."""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


EPOCH = 1064
START_SLOT = 459_648_000
END_SLOT_EXCLUSIVE = 460_080_000
RPC_URL = "https://api.mainnet-beta.solana.com"
MAX_RANGE_SLOTS = 500_000
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
USER_AGENT = "SolanaMEV-M2-03-e1064-public-rpc-check/1.0"


class ProbeError(RuntimeError):
    pass


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ProbeError(f"expected a JSON object: {path}")
    return value


def fetch_confirmed_blocks(start: int, end: int, *, timeout: float = 60.0) -> tuple[list[int], bytes, str]:
    if not START_SLOT <= start <= end < END_SLOT_EXCLUSIVE:
        raise ProbeError("requested range is outside e1064")
    if end - start > MAX_RANGE_SLOTS:
        raise ProbeError("requested range exceeds the documented getBlocks limit")
    request_body = json.dumps({
        "jsonrpc": "2.0",
        "id": "solmev-e1064-missing-slots",
        "method": "getBlocks",
        "params": [start, end, {"commitment": "finalized"}],
    }, separators=(",", ":")).encode("ascii")
    request = urllib.request.Request(
        RPC_URL,
        data=request_body,
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
                status = int(response.status)
            if status != 200:
                raise ProbeError(f"public RPC returned HTTP {status}")
            if len(body) > MAX_RESPONSE_BYTES:
                raise ProbeError(f"public RPC response exceeded {MAX_RESPONSE_BYTES} bytes")
            payload = json.loads(body)
            if not isinstance(payload, dict) or payload.get("id") != "solmev-e1064-missing-slots":
                raise ProbeError("public RPC response ID/root does not match request")
            if payload.get("error") is not None:
                error = payload["error"]
                code = error.get("code") if isinstance(error, dict) else None
                message = error.get("message") if isinstance(error, dict) else None
                raise ProbeError(f"getBlocks JSON-RPC error {code}: {message}")
            result = payload.get("result")
            if not isinstance(result, list) or any(type(slot) is not int for slot in result):
                raise ProbeError("getBlocks result is not an integer slot array")
            if result != sorted(set(result)):
                raise ProbeError("getBlocks result is unsorted or has duplicate slots")
            if any(slot < start or slot > end for slot in result):
                raise ProbeError("getBlocks returned a slot outside the requested inclusive range")
            return result, body, request_body.decode("ascii")
        except urllib.error.HTTPError as error:
            retryable = error.code == 429 or 500 <= error.code <= 599
            if not retryable or attempt == 2:
                raise ProbeError(f"public RPC HTTP {error.code} after {attempt + 1} attempt(s)") from None
            time.sleep(2**attempt)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            if attempt == 2:
                raise ProbeError(f"public RPC {error.__class__.__name__} after {attempt + 1} attempt(s)") from None
            time.sleep(2**attempt)
    raise ProbeError("public RPC retry loop ended unexpectedly")


def main() -> int:
    repo_root = Path(__file__).resolve().parents[3]
    evidence = repo_root / "research/solana/pipeline/evidence/m2-03"
    pagination_report = read_json(evidence / "validblocks-e1064-full-pagination-20261114.json")
    independent_report = read_json(evidence / "validblocks-e1064-full-pagination-independent-check-20261114.json")
    index_path = repo_root / "research/solana/data/raw/epoch=1064/epoch-1064.slots.txt"
    missing = independent_report["independent_old_faithful_comparison"]["missing_from_validblocks"]
    if not missing:
        raise ProbeError("the independent evidence contains no Old Faithful-only slots")
    if missing != sorted(set(missing)):
        raise ProbeError("Old Faithful-only slots are not a sorted unique list")
    start, end = int(missing[0]), int(missing[-1])
    if end - start > MAX_RANGE_SLOTS:
        raise ProbeError("Old Faithful-only slot span exceeds getBlocks documented range")

    rpc_slots, raw_body, request_text = fetch_confirmed_blocks(start, end)
    rpc_set = set(rpc_slots)
    oldfaithful_indexed = set(int(line) for line in index_path.read_text(encoding="ascii").splitlines())
    validblocks_slots = set()
    import sqlite3
    database = repo_root / "research/solana/data/tmp/validblocks-e1064-pages.sqlite3"
    with sqlite3.connect(database) as connection:
        validblocks_slots = {int(row[0]) for row in connection.execute("SELECT DISTINCT slot FROM block_rows")}
    if len(missing) != len(oldfaithful_indexed.intersection(range(START_SLOT, END_SLOT_EXCLUSIVE)) - validblocks_slots):
        raise ProbeError("missing-slot list differs from local source set difference")

    missing_set = set(missing)
    confirmed_oldfaithful_only = sorted(missing_set & rpc_set)
    not_returned_oldfaithful_only = sorted(missing_set - rpc_set)
    validblocks_in_span = validblocks_slots.intersection(range(start, end + 1))
    validblocks_not_in_rpc = sorted(validblocks_in_span - rpc_set)
    index_slots_in_span = oldfaithful_indexed.intersection(range(start, end + 1))
    if not missing_set.issubset(index_slots_in_span):
        raise ProbeError("local Old Faithful index does not contain every compared slot")

    raw_path = repo_root / "research/solana/data/tmp/solana-mainnet-getBlocks-e1064-missing-span-20261114.json"
    if raw_path.exists():
        raise ProbeError(f"refusing to overwrite raw response: {raw_path}")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    with raw_path.open("xb") as stream:
        stream.write(raw_body)
        stream.flush()
        os.fsync(stream.fileno())

    report_path = evidence / "validblocks-e1064-public-rpc-getBlocks-check-20261114.json"
    report_sha_path = report_path.with_name(report_path.name + ".sha256")
    if report_path.exists() or report_sha_path.exists():
        raise ProbeError(f"refusing to overwrite evidence: {report_path}")
    raw_sha = sha256_bytes(raw_body)
    report: dict[str, Any] = {
        "schema_version": "solanamev.m2_03.e1064_public_rpc_presence_check.v1",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "epoch": EPOCH,
        "source": {
            "name": "Solana mainnet public JSON-RPC",
            "endpoint": RPC_URL,
            "method": "getBlocks",
            "documentation": "https://solana.com/docs/rpc/http/getblocks",
            "commitment": "finalized",
            "range_semantics": "inclusive start and end; method documentation permits up to 500,000 slots",
            "start_slot_inclusive": start,
            "end_slot_inclusive": end,
            "requested_slot_span_inclusive": end - start + 1,
            "request_body_sha256": sha256_bytes(request_text.encode("ascii")),
        },
        "response": {
            "http_status": 200,
            "jsonrpc_id_matches": True,
            "bytes": len(raw_body),
            "sha256": raw_sha,
            "local_raw_path": raw_path.relative_to(repo_root).as_posix(),
            "returned_confirmed_block_slots": len(rpc_slots),
            "result_is_sorted_unique_and_in_range": True,
        },
        "comparison": {
            "old_faithful_only_slots_in_span": len(missing),
            "old_faithful_only_slots_present_in_finalized_rpc": len(confirmed_oldfaithful_only),
            "old_faithful_only_slots_absent_from_finalized_rpc": len(not_returned_oldfaithful_only),
            "validblocks_slots_in_span": len(validblocks_in_span),
            "validblocks_slots_not_returned_by_finalized_rpc": len(validblocks_not_in_rpc),
            "finalized_rpc_slots_in_span": len(rpc_set),
            "old_faithful_only_confirmed_slots": confirmed_oldfaithful_only,
            "old_faithful_only_not_returned_slots": not_returned_oldfaithful_only,
            "validblocks_not_returned_by_rpc_sample": validblocks_not_in_rpc[:50],
            "interpretation": (
                "Presence in finalized getBlocks independently supports a produced confirmed block. "
                "Absence from this RPC result is recorded only as not returned by this endpoint; it is not by itself "
                "a definitive skipped-slot classification. This public RPC result is not a Dune comparison."
            ),
        },
        "scope_limits": [
            "One inclusive range request covers the min-to-max span of the 590 Old Faithful-only slots; the returned array also includes intervening block slots.",
            "This is a public RPC observation and may have provider-specific ledger retention/availability limits.",
            "No transaction bodies, receipts, CAR, archive snapshot, API key, or HPC resource was used.",
        ],
    }
    body = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    sidecar = f"{sha256_bytes(body)}  {report_path.name}\n".encode("ascii")
    with report_path.open("xb") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        with report_sha_path.open("xb") as stream:
            stream.write(sidecar)
    except Exception:
        report_path.unlink(missing_ok=True)
        raise
    print(json.dumps({
        "status": "complete",
        "report": report_path.relative_to(repo_root).as_posix(),
        "report_sha256": sha256_bytes(body),
        "raw_response_sha256": raw_sha,
        "requested_span": [start, end],
        "returned_confirmed_blocks": len(rpc_slots),
        "old_faithful_only": len(missing),
        "old_faithful_only_present_finalized_rpc": len(confirmed_oldfaithful_only),
        "old_faithful_only_absent_rpc": len(not_returned_oldfaithful_only),
        "validblocks_present_in_rpc": len(validblocks_in_span) - len(validblocks_not_in_rpc),
    }, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, json.JSONDecodeError, ProbeError, ValueError) as error:
        raise SystemExit(f"ERROR: {error}") from None
