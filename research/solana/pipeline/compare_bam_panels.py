#!/usr/bin/env python3
"""Compare saved epoch-level BAM panels and emit identity-free evidence."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OLD = "research/solana/data/derived/m2-04/run-20261113T120658Z/validator_epoch_bam.csv.gz"
DEFAULT_NEW = "research/solana/data/derived/m2-04/run-20261113T133819Z/validator_epoch_bam.csv.gz"
DEFAULT_OUTPUT = "research/solana/pipeline/evidence/m2-04/m2-04-program-panel-comparison-20261113.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_rows(path: Path) -> Iterator[tuple[tuple[str, int], str | None, str | None]]:
    previous: tuple[str, int] | None = None
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row["vote_account"], int(row["epoch"]))
            if previous is not None and key <= previous:
                raise ValueError(f"Panel CSV is not strictly sorted/unique at {key}: {path}")
            previous = key
            yield key, row["bam_status_code"] or None, row["client_type_id"] or None


def compare_panels(old_path: Path, new_path: Path) -> dict[str, Any]:
    old_iter, new_iter = iter_rows(old_path), iter_rows(new_path)
    old_row, new_row = next(old_iter, None), next(new_iter, None)
    old_n = new_n = common_n = status_match_n = client_match_n = 0
    old_only_n = new_only_n = 0
    common_accounts: set[str] = set()
    while old_row is not None and new_row is not None:
        if old_row[0] == new_row[0]:
            old_n += 1
            new_n += 1
            common_n += 1
            common_accounts.add(old_row[0][0])
            status_match_n += old_row[1] == new_row[1]
            client_match_n += old_row[2] == new_row[2]
            old_row, new_row = next(old_iter, None), next(new_iter, None)
        elif old_row[0] < new_row[0]:
            old_n += 1
            old_only_n += 1
            old_row = next(old_iter, None)
        else:
            new_n += 1
            new_only_n += 1
            new_row = next(new_iter, None)
    while old_row is not None:
        old_n += 1
        old_only_n += 1
        old_row = next(old_iter, None)
    while new_row is not None:
        new_n += 1
        new_only_n += 1
        new_row = next(new_iter, None)
    if not old_n or not new_n:
        raise ValueError("Cannot compare an empty BAM panel")
    return {
        "schema_version": "solanamev.m2_04.panel_comparison.v1",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "method": "Streaming merge join on strictly sorted unique (vote_account, epoch) keys; raw identities are not emitted.",
        "sources": [
            {"panel": "getVoteAccounts current-survivor pilot", "path": old_path.relative_to(REPO_ROOT).as_posix(), "sha256": sha256_file(old_path), "rows": old_n},
            {"panel": "finalized ValidatorHistory program-account snapshot", "path": new_path.relative_to(REPO_ROOT).as_posix(), "sha256": sha256_file(new_path), "rows": new_n},
        ],
        "comparison": {
            "common_validator_accounts_n": len(common_accounts),
            "common_validator_epoch_cells_n": common_n,
            "old_only_cells_n": old_only_n,
            "new_only_cells_n": new_only_n,
            "bam_status_equal_n": status_match_n,
            "bam_status_different_n": common_n - status_match_n,
            "bam_status_match_rate": status_match_n / common_n if common_n else None,
            "client_type_equal_n": client_match_n,
            "client_type_different_n": common_n - client_match_n,
            "client_type_match_rate": client_match_n / common_n if common_n else None,
        },
        "interpretation": "Exact overlap agreement validates consistency only for accounts and epochs present in both saved panels; it does not establish complete historical-validator coverage or BAM adoption outside observed cells.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-panel", default=DEFAULT_OLD)
    parser.add_argument("--new-panel", default=DEFAULT_NEW)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    old_path = (REPO_ROOT / args.old_panel).resolve()
    new_path = (REPO_ROOT / args.new_panel).resolve()
    output_path = (REPO_ROOT / args.output).resolve()
    report = compare_panels(old_path, new_path)
    payload = (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary.write_bytes(payload)
    temporary.replace(output_path)
    digest = hashlib.sha256(payload).hexdigest()
    output_path.with_suffix(".sha256").write_text(f"{digest}  {output_path.name}\n", encoding="ascii")
    print(json.dumps({"output": output_path.relative_to(REPO_ROOT).as_posix(), "sha256": digest, **report["comparison"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
