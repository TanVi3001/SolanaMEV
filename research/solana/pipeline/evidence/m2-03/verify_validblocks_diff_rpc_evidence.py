"""Independently reconcile the e1064 Old Faithful-only slots against saved RPC evidence."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


REPO_RELATIVE_DIFF = Path(
    "research/solana/pipeline/evidence/m2-03/"
    "validblocks-e1064-full-pagination-diff-20261114.csv"
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_sidecar(path: Path) -> str:
    sidecar = path.with_suffix(path.suffix + ".sha256")
    expected = sidecar.read_text(encoding="ascii").strip().split()[0].lower()
    actual = sha256(path)
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path.name}")
    return actual


def contiguous_runs(slots: list[int]) -> list[tuple[int, int]]:
    if not slots:
        return []
    runs: list[tuple[int, int]] = []
    start = previous = slots[0]
    for slot in slots[1:]:
        if slot != previous + 1:
            runs.append((start, previous))
            start = slot
        previous = slot
    runs.append((start, previous))
    return runs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument(
        "--diff",
        type=Path,
        default=REPO_RELATIVE_DIFF,
        help="CSV difference artifact, relative to --repo unless absolute",
    )
    parser.add_argument(
        "--rpc-report",
        type=Path,
        default=Path(
            "research/solana/pipeline/evidence/m2-03/"
            "validblocks-e1064-diff-runs-mainnet-rpc-20261117T011628.json"
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New JSON report path, relative to --repo unless absolute",
    )
    args = parser.parse_args()

    def resolve(path: Path) -> Path:
        return path if path.is_absolute() else args.repo / path

    diff_path = resolve(args.diff)
    rpc_path = resolve(args.rpc_report)
    output_path = resolve(args.output)
    if output_path.exists() or output_path.with_suffix(output_path.suffix + ".sha256").exists():
        raise FileExistsError(f"Refusing to overwrite existing evidence: {output_path}")

    diff_sha = check_sidecar(diff_path)
    rpc_sha = check_sidecar(rpc_path)
    with diff_path.open("r", newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    targets = sorted(
        {int(row["slot"]) for row in rows if row["difference_type"] == "old_faithful_only"}
    )
    expected_runs = contiguous_runs(targets)
    rpc_report = json.loads(rpc_path.read_text(encoding="utf-8-sig"))

    checks: dict[str, bool] = {
        "diff_sha256_sidecar": True,
        "rpc_report_sha256_sidecar": True,
        "rpc_input_hash_matches_diff": rpc_report.get("input_sha256") == diff_sha,
        "rpc_endpoint_and_method": (
            rpc_report.get("endpoint") == "https://api.mainnet-beta.solana.com"
            and rpc_report.get("method") == "getBlocks"
            and rpc_report.get("commitment") == "finalized"
        ),
        "rpc_overall_status": rpc_report.get("status") == "PASS_ALL_590_FINALIZED_GETBLOCKS_MATCH",
        "target_count_590": len(targets) == 590,
        "contiguous_run_count_125": len(expected_runs) == 125,
        "rpc_scope_matches": (
            rpc_report.get("scope", {}).get("target_slot_count") == len(targets)
            and rpc_report.get("scope", {}).get("contiguous_run_count") == len(expected_runs)
        ),
    }

    results = rpc_report.get("run_results", [])
    by_range: dict[tuple[int, int], dict] = {}
    duplicate_run_keys: list[str] = []
    for record in results:
        key = (int(record["start_slot"]), int(record["end_slot_inclusive"]))
        if key in by_range:
            duplicate_run_keys.append(f"{key[0]}:{key[1]}")
        by_range[key] = record

    all_returned: list[int] = []
    run_checks: list[dict] = []
    for start, end in expected_runs:
        record = by_range.get((start, end))
        expected = list(range(start, end + 1))
        returned = [int(value) for value in record.get("returned_slots", [])] if record else []
        duplicate_count = (
            int(record["duplicate_response_count"])
            if record and record.get("duplicate_response_count") is not None
            else len(returned) - len(set(returned))
        )
        ok = bool(
            record
            and record.get("status") == "PASS"
            and int(record.get("target_count", -1)) == len(expected)
            and int(record.get("response_count", -1)) == len(expected)
            and int(record.get("unique_response_count", -1)) == len(set(returned))
            and duplicate_count == 0
            and int(record.get("matched_target_count", -1)) == len(expected)
            and int(record.get("not_listed_target_count", -1)) == 0
            and int(record.get("out_of_range_count", -1)) == 0
            and returned == expected
        )
        run_checks.append({"start_slot": start, "end_slot_inclusive": end, "target_count": len(expected), "pass": ok})
        if record:
            all_returned.extend(returned)

    returned_unique = sorted(set(all_returned))
    checks["no_duplicate_run_records"] = not duplicate_run_keys
    checks["all_125_runs_pass_exactly"] = len(run_checks) == 125 and all(item["pass"] for item in run_checks)
    checks["590_unique_rpc_slots_equal_diff_targets"] = returned_unique == targets and len(all_returned) == len(targets)
    checks["sum_of_target_rows_is_590"] = sum(item["target_count"] for item in run_checks) == 590

    passed = all(checks.values())
    report = {
        "schema": "solanamev.m2-03.validblocks-diff-rpc-independent-check.v1",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "inputs": {
            "diff_path": diff_path.relative_to(args.repo).as_posix(),
            "diff_sha256": diff_sha,
            "rpc_report_path": rpc_path.relative_to(args.repo).as_posix(),
            "rpc_report_sha256": rpc_sha,
            "rpc_report_repository_head": rpc_report.get("repository_head"),
        },
        "scope": {
            "epoch": 1064,
            "difference_type": "old_faithful_only",
            "target_slots": len(targets),
            "contiguous_runs": len(expected_runs),
            "rpc_run_records": len(results),
            "unique_rpc_slots": len(returned_unique),
        },
        "checks": checks,
        "run_check_failures": [item for item in run_checks if not item["pass"]],
        "duplicate_run_keys": duplicate_run_keys,
        "conclusion": (
            "All 590 Old Faithful-only slots are present in the saved finalized getBlocks results; "
            "they must not be labeled skipped. The evidence narrows the count difference to "
            "ValidBlocks listing coverage/scope versus Old Faithful and mainnet RPC. It does not "
            "identify ValidBlocks' internal omission/filter cause."
            if passed
            else "Independent reconciliation failed; do not interpret the slot-count discrepancy."
        ),
        "status": "PASS" if passed else "FAIL",
        "limitations": [
            "getBlocks verifies confirmed block slot indices, not block transaction payloads or leader assignment.",
            "This check addresses only the 590 e1064 count-difference slots, not full M2-03 leader mapping.",
            "Historical leader schedules for e1020/e1024 remain unresolved.",
            "A broader 87,606-slot envelope request timed out; its failed-attempt report is preserved separately.",
        ],
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    output_path.write_bytes(encoded)
    output_sha = hashlib.sha256(encoded).hexdigest()
    output_path.with_suffix(output_path.suffix + ".sha256").write_text(
        f"{output_sha}  {output_path.name}\n", encoding="ascii"
    )
    print(json.dumps({"status": report["status"], "checks": checks, "output": output_path.as_posix(), "sha256": output_sha}, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
