#!/usr/bin/env python3
"""Independently check paired e1064 RPC summaries against the local OF index."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INDEX = ROOT / "research/solana/data/raw/epoch=1064/epoch-1064.slots.txt"


def digest_ints(values: set[int] | list[int]) -> str:
    # Deliberately implemented independently of audit_m2_03_block_presence_e1064.
    encoded = json.dumps(sorted(values), ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def load_local_index(path: Path, start: int, end_exclusive: int) -> tuple[dict[int, set[int]], dict[str, Any]]:
    raw = path.read_bytes()
    by_chunk: dict[int, set[int]] = {}
    rows = 0
    for line in raw.decode("ascii").splitlines():
        text = line.strip()
        if not text:
            continue
        rows += 1
        slot = int(text)
        if start <= slot < end_exclusive:
            by_chunk.setdefault(slot, set()).add(slot)
    return by_chunk, {"sha256": hashlib.sha256(raw).hexdigest(), "raw_rows": rows}


def verify(run_a_path: Path, run_b_path: Path, index_path: Path) -> dict[str, Any]:
    run_a = json.loads(run_a_path.read_text(encoding="utf-8"))
    run_b = json.loads(run_b_path.read_text(encoding="utf-8"))
    if run_a.get("complete") is not True or run_b.get("complete") is not True:
        raise ValueError("Both RPC runs must be complete")
    start = int(run_a["range_start_inclusive"])
    end_exclusive = int(run_a["range_end_inclusive"]) + 1
    if (start, end_exclusive) != (int(run_b["range_start_inclusive"]), int(run_b["range_end_inclusive"]) + 1):
        raise ValueError("Run ranges differ")
    ranges_a = [(int(row["start"]), int(row["end"])) for row in run_a["chunks"]]
    ranges_b = [(int(row["start"]), int(row["end"])) for row in run_b["chunks"]]
    if ranges_a != ranges_b:
        raise ValueError("Run chunk boundaries differ")
    cursor = start
    for chunk_start, chunk_end in ranges_a:
        if chunk_start != cursor or chunk_end < chunk_start:
            raise ValueError("Chunk plan has a gap, overlap, or invalid range")
        cursor = chunk_end + 1
    if cursor != end_exclusive:
        raise ValueError("Chunk plan does not cover the full declared range")

    slot_to_chunk: dict[int, int] = {}
    for chunk_id, (chunk_start, chunk_end) in enumerate(ranges_a):
        for slot in range(chunk_start, chunk_end + 1):
            slot_to_chunk[slot] = chunk_id
    index_by_chunk: dict[int, set[int]] = {i: set() for i in range(len(ranges_a))}
    raw_index = index_path.read_bytes()
    raw_rows = 0
    for line in raw_index.decode("ascii").splitlines():
        if not line.strip():
            continue
        raw_rows += 1
        slot = int(line.strip())
        chunk_id = slot_to_chunk.get(slot)
        if chunk_id is not None:
            index_by_chunk[chunk_id].add(slot)

    per_chunk = []
    run_pair_equal = True
    index_equal_both = True
    for i, (a_row, b_row) in enumerate(zip(run_a["chunks"], run_b["chunks"], strict=True)):
        local_slots = index_by_chunk[i]
        local_hash = digest_ints(local_slots)
        rpc_fingerprint_a = (int(a_row["rpc_count"]), str(a_row["rpc_slots_sha256"]))
        rpc_fingerprint_b = (int(b_row["rpc_count"]), str(b_row["rpc_slots_sha256"]))
        local_fingerprint = (len(local_slots), local_hash)
        pair_equal = rpc_fingerprint_a == rpc_fingerprint_b
        local_equal_a = rpc_fingerprint_a == local_fingerprint
        local_equal_b = rpc_fingerprint_b == local_fingerprint
        run_pair_equal &= pair_equal
        index_equal_both &= local_equal_a and local_equal_b
        per_chunk.append({
            "start": ranges_a[i][0],
            "end": ranges_a[i][1],
            "local_count": len(local_slots),
            "run1_rpc_count": rpc_fingerprint_a[0],
            "run2_rpc_count": rpc_fingerprint_b[0],
            "local_index_sha256": local_hash,
            "run1_rpc_sha256": rpc_fingerprint_a[1],
            "run2_rpc_sha256": rpc_fingerprint_b[1],
            "run_pair_equal": pair_equal,
            "run1_matches_local": local_equal_a,
            "run2_matches_local": local_equal_b,
        })
    local_unique_count = sum(len(values) for values in index_by_chunk.values())
    mismatches_a = sum(not row["run1_matches_local"] for row in per_chunk)
    mismatches_b = sum(not row["run2_matches_local"] for row in per_chunk)
    return {
        "schema_version": "solanamev.m2_03.e1064_block_presence_independent_check.v1",
        "run1_file": run_a_path.name,
        "run2_file": run_b_path.name,
        "old_faithful_index_file": index_path.relative_to(ROOT).as_posix() if index_path.is_relative_to(ROOT) else str(index_path),
        "old_faithful_index_sha256": hashlib.sha256(raw_index).hexdigest(),
        "old_faithful_raw_rows": raw_rows,
        "range_start_inclusive": start,
        "range_end_inclusive": end_exclusive - 1,
        "requested_slots": end_exclusive - start,
        "chunk_count": len(ranges_a),
        "local_unique_block_slots_in_range": local_unique_count,
        "run1_rpc_block_slots": sum(int(row["rpc_count"]) for row in run_a["chunks"]),
        "run2_rpc_block_slots": sum(int(row["rpc_count"]) for row in run_b["chunks"]),
        "runs_identical_by_chunk_fingerprint": run_pair_equal,
        "run1_matches_local_index_all_chunks": mismatches_a == 0,
        "run2_matches_local_index_all_chunks": mismatches_b == 0,
        "run1_mismatched_chunk_count": mismatches_a,
        "run2_mismatched_chunk_count": mismatches_b,
        "independent_check_pass": run_pair_equal and index_equal_both,
        "raw_rpc_slot_lists_persisted": False,
        "interpretation": "Matching chunk-level counts and SHA-256 fingerprints support equality of the queried confirmed-block slot sets and the local Old Faithful index for this range; absence from getBlocks is not independently classified as a skipped slot.",
        "chunks": per_chunk,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run1", type=Path, required=True)
    parser.add_argument("--run2", type=Path, required=True)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite evidence: {args.output}")
    result = verify(args.run1, args.run2, args.index)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "independent_check_pass", "runs_identical_by_chunk_fingerprint",
        "local_unique_block_slots_in_range", "run1_rpc_block_slots", "run2_rpc_block_slots",
        "run1_mismatched_chunk_count", "run2_mismatched_chunk_count",
    )}, separators=(",", ":")))
    return 0 if result["independent_check_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
