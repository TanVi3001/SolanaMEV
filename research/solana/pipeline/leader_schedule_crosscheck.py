#!/usr/bin/env python3
"""Spot-check published Solana block producers against saved epoch leader schedules.

Uses a public historical block API for produced blocks only. It does not infer
the scheduled leader of skipped slots and is not a replacement for a full
getLeaderSchedule source.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from json import JSONDecoder, JSONDecodeError
from pathlib import Path
from typing import Any, Iterator


SLOTS_PER_EPOCH = 432_000
DEFAULT_API = "https://dashboards.validblocks.com/api/blocks-live"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def iter_json_array(path: Path) -> Iterator[dict[str, Any]]:
    """Incrementally decode a flat JSON array without loading the whole file."""
    decoder = JSONDecoder()
    with path.open("r", encoding="utf-8") as source:
        buffer = source.read(1024 * 1024)
        position = 0
        eof = not buffer
        while True:
            while True:
                while position < len(buffer) and (buffer[position].isspace() or buffer[position] in "[,"):
                    position += 1
                if position < len(buffer):
                    break
                if eof:
                    return
                buffer = source.read(1024 * 1024)
                position = 0
                eof = not buffer
            if buffer[position] == "]":
                return
            try:
                row, next_position = decoder.raw_decode(buffer, position)
            except JSONDecodeError:
                if eof:
                    raise
                tail = buffer[position:]
                next_chunk = source.read(1024 * 1024)
                buffer = tail + next_chunk
                position = 0
                eof = not next_chunk
                continue
            if not isinstance(row, dict):
                raise ValueError(f"Expected object row in {path}, found {type(row).__name__}")
            yield row
            position = next_position


def discover_one(pattern: str, root: Path, label: str) -> Path:
    paths = sorted(root.glob(pattern))
    if len(paths) != 1:
        raise FileNotFoundError(f"Expected exactly one {label} matching {pattern}; found {len(paths)}")
    return paths[0]


def get_page(api_url: str, epoch: int, page: int, limit: int, timeout: int) -> dict[str, Any]:
    query = urllib.parse.urlencode({"epoch": epoch, "page": page, "limit": limit})
    url = f"{api_url}?{query}"
    request = urllib.request.Request(url, headers={"User-Agent": "SolanaMEV-M2-03-crosscheck/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.loads(response.read())
    if result.get("epoch") != epoch:
        raise ValueError(f"Historical API returned epoch {result.get('epoch')} for requested epoch {epoch}")
    blocks = result.get("blocks")
    if not isinstance(blocks, list):
        raise ValueError(f"Historical API response has no blocks array for epoch {epoch}, page {page}")
    return {"url": url, "payload": result, "blocks": blocks}


def count_index_slots(path: Path, epoch: int) -> dict[str, int]:
    start = epoch * SLOTS_PER_EPOCH
    end = start + SLOTS_PER_EPOCH
    inside = outside = 0
    with path.open("r", encoding="ascii") as source:
        for line in source:
            value = line.strip()
            if not value:
                continue
            slot = int(value)
            if start <= slot < end:
                inside += 1
            else:
                outside += 1
    return {"inside_epoch_block_slots": inside, "outside_epoch_boundary_rows": outside}


def sample_pages(total_pages: int) -> list[int]:
    if total_pages < 1:
        raise ValueError(f"Invalid totalPages={total_pages}")
    return sorted({1, (total_pages + 1) // 2, total_pages})


def verify_epoch(
    epoch: int,
    *,
    data_root: Path,
    api_url: str,
    page_size: int,
    delay_seconds: float,
    timeout: int,
    first_request: bool,
) -> tuple[dict[str, Any], bool]:
    schedule_path = discover_one(
        f"raw/leader-schedule/epoch={epoch}/generation=*/leader-schedule.json",
        data_root,
        f"epoch {epoch} leader schedule",
    )
    slot_index_path = discover_one(
        f"raw/epoch={epoch}/epoch-{epoch}.slots.txt",
        data_root,
        f"epoch {epoch} Old Faithful slot index",
    )

    if not first_request:
        time.sleep(delay_seconds)
    first = get_page(api_url, epoch, 1, page_size, timeout)
    first_payload = first["payload"]
    total_pages = int(first_payload.get("totalPages") or 1)
    pages = sample_pages(total_pages)
    responses: dict[int, dict[str, Any]] = {1: first}
    for page in pages:
        if page == 1:
            continue
        time.sleep(delay_seconds)
        responses[page] = get_page(api_url, epoch, page, page_size, timeout)

    sampled_blocks: dict[int, dict[str, Any]] = {}
    page_rows: list[dict[str, Any]] = []
    for page in pages:
        response = responses[page]
        blocks = response["blocks"]
        page_rows.append({
            "page": page,
            "rows_returned": len(blocks),
            "response_canonical_sha256": canonical_json_hash(response["payload"]),
        })
        for block in blocks:
            if not isinstance(block.get("slot"), int) or not isinstance(block.get("identity"), str):
                raise ValueError(f"Malformed block row in epoch {epoch}, page {page}")
            slot = block["slot"]
            if slot in sampled_blocks:
                raise ValueError(f"Duplicate sampled block slot {slot} across pages for epoch {epoch}")
            sampled_blocks[slot] = {"page": page, "identity": block["identity"]}

    start = epoch * SLOTS_PER_EPOCH
    end = start + SLOTS_PER_EPOCH
    out_of_epoch = sorted(slot for slot in sampled_blocks if not start <= slot < end)
    if out_of_epoch:
        raise ValueError(f"Historical API returned sampled blocks outside epoch {epoch}: {out_of_epoch[:5]}")

    wanted_slots = set(sampled_blocks)
    schedule_nodes: dict[int, str] = {}
    schedule_rows_scanned = 0
    for row in iter_json_array(schedule_path):
        schedule_rows_scanned += 1
        slot = row.get("slot")
        if slot in wanted_slots:
            if row.get("epoch") != epoch or not isinstance(row.get("node_pubkey"), str):
                raise ValueError(f"Malformed saved schedule row for sampled slot {slot}")
            if slot in schedule_nodes:
                raise ValueError(f"Duplicate saved schedule row for sampled slot {slot}")
            schedule_nodes[slot] = row["node_pubkey"]

    comparisons = []
    for slot in sorted(sampled_blocks):
        observed = sampled_blocks[slot]
        scheduled = schedule_nodes.get(slot)
        comparisons.append({
            "slot": slot,
            "page": observed["page"],
            "api_identity": observed["identity"],
            "scheduled_node_pubkey": scheduled,
            "match": scheduled == observed["identity"] if scheduled is not None else False,
        })

    matches = sum(row["match"] for row in comparisons)
    missing = sum(row["scheduled_node_pubkey"] is None for row in comparisons)
    mismatches = [row for row in comparisons if row["scheduled_node_pubkey"] is not None and not row["match"]]
    block_totals = {
        "api_total_blocks": first_payload.get("totalBlocks"),
        "api_total_blocks_all": first_payload.get("totalBlocksAll"),
        **count_index_slots(slot_index_path, epoch),
    }
    if isinstance(block_totals["api_total_blocks"], int):
        block_totals["api_minus_old_faithful_in_epoch_block_slots"] = (
            block_totals["api_total_blocks"] - block_totals["inside_epoch_block_slots"]
        )
    block_totals["api_count_matches_old_faithful_slot_index"] = (
        block_totals["api_total_blocks"] == block_totals["inside_epoch_block_slots"]
    )

    result = {
        "epoch": epoch,
        "epoch_slot_range": {"start_inclusive": start, "end_exclusive": end},
        "api_page_size": page_size,
        "sampled_pages": page_rows,
        "sampled_produced_blocks": len(comparisons),
        "schedule_identity_match_n": matches,
        "schedule_identity_mismatch_n": len(mismatches),
        "sampled_slot_missing_from_saved_schedule_n": missing,
        "identity_spot_check_status": "passed" if matches == len(comparisons) and missing == 0 and len(comparisons) > 0 else "failed",
        "schedule_row_count_matches_expected": schedule_rows_scanned == SLOTS_PER_EPOCH,
        "provider_block_count_crosscheck_status": "matched" if block_totals["api_count_matches_old_faithful_slot_index"] else "difference",
        "mismatch_examples": mismatches[:20],
        "comparison_rows": comparisons,
        "block_count_crosscheck": block_totals,
        "schedule_rows_scanned": schedule_rows_scanned,
        "schedule_file": {
            "path": schedule_path.relative_to(data_root.parent.parent.parent).as_posix(),
            "bytes": schedule_path.stat().st_size,
            "sha256": sha256_file(schedule_path),
        },
        "slot_index_file": {
            "path": slot_index_path.relative_to(data_root.parent.parent.parent).as_posix(),
            "bytes": slot_index_path.stat().st_size,
            "sha256": sha256_file(slot_index_path),
        },
    }
    identity_passed = matches == len(comparisons) and missing == 0 and len(comparisons) > 0 and schedule_rows_scanned == SLOTS_PER_EPOCH
    return result, identity_passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", nargs="+", type=int, default=[1037, 1053, 1064])
    parser.add_argument("--data-root", type=Path, default=Path("research/solana/data"))
    parser.add_argument("--api-url", default=DEFAULT_API)
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--delay-seconds", type=float, default=1.0)
    parser.add_argument("--timeout", type=int, default=40)
    parser.add_argument("--output", type=Path, default=Path("research/solana/pipeline/evidence/m2-03/leader-crosscheck-20261113.json"))
    args = parser.parse_args()
    if args.page_size < 1 or args.delay_seconds < 0:
        parser.error("page-size must be positive and delay-seconds cannot be negative")

    repo_root = Path(__file__).resolve().parents[3]
    data_root = (repo_root / args.data_root).resolve()
    output_path = (repo_root / args.output).resolve()
    epoch_results = []
    all_identity_passed = True
    request_count = 0
    for index, epoch in enumerate(args.epochs):
        if epoch < 0:
            parser.error("epochs must be non-negative")
        result, passed = verify_epoch(
            epoch,
            data_root=data_root,
            api_url=args.api_url,
            page_size=args.page_size,
            delay_seconds=args.delay_seconds,
            timeout=args.timeout,
            first_request=request_count == 0,
        )
        request_count += len(result["sampled_pages"])
        epoch_results.append(result)
        all_identity_passed = all_identity_passed and passed

    report = {
        "schema_version": "solanamev.m2_03.leader_crosscheck.v1",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "cluster": "mainnet-beta",
        "provider": "Valid Blocks public historical blocks API",
        "api_url": args.api_url,
        "source_documentation": "https://dashboards.validblocks.com/api-docs",
        "sampling_method": "For each epoch, select the first, midpoint, and final API pages deterministically; page size is configurable. Compare each sampled produced block slot's API identity against saved schedule node_pubkey.",
        "interpretation_limit": "This checks produced blocks only. It cannot assign leaders to skipped slots, prove full schedule coverage, or independently certify the provider's ledger source. Treat as an external provider spot-check, not a replacement for getLeaderSchedule.",
        "provider_count_interpretation": "A difference between provider totalBlocks and the Old Faithful in-epoch slot-index count is recorded without attributing a cause; treat it as a source-coverage/definition discrepancy until reconciled.",
        "overall_status": (
            "spot_check_passed" if all_identity_passed and all(row["block_count_crosscheck"]["api_count_matches_old_faithful_slot_index"] for row in epoch_results)
            else "identity_spot_check_passed_with_provider_count_difference" if all_identity_passed
            else "identity_mismatch_or_schedule_missing"
        ),
        "request_count": request_count,
        "epochs": epoch_results,
        "sources": [
            "https://dashboards.validblocks.com/api-docs",
            "https://solana.com/docs/rpc/http/getleaderschedule",
            "https://github.com/marinade-finance/solana-snapshot-parser",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_bytes = (json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    temp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    temp_path.write_bytes(output_bytes)
    os.replace(temp_path, output_path)
    digest = hashlib.sha256(output_bytes).hexdigest()
    output_path.with_suffix(".sha256").write_text(f"{digest}  {output_path.name}\n", encoding="ascii")
    print(json.dumps({
        "output": output_path.relative_to(repo_root).as_posix(),
        "sha256": digest,
        "overall_status": report["overall_status"],
        "request_count": request_count,
        "epochs": [{
            "epoch": row["epoch"],
            "sampled": row["sampled_produced_blocks"],
            "matches": row["schedule_identity_match_n"],
            "mismatches": row["schedule_identity_mismatch_n"],
            "old_faithful_index_count_matches": row["block_count_crosscheck"]["api_count_matches_old_faithful_slot_index"],
            "api_minus_old_faithful_blocks": row["block_count_crosscheck"].get("api_minus_old_faithful_in_epoch_block_slots"),
        } for row in epoch_results],
    }, indent=2))
    return 0 if all_identity_passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
