#!/usr/bin/env python3
"""Offline Run 1/Run 2 and independent-index check for M2-03 sidecar audits."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from inspect_validator_sidecar_full import AuditError, load_metadata, sha256_file


class VerificationError(ValueError):
    """Raised when report checksums, runs, or independent metadata disagree."""


def _load_checksummed(path: Path) -> tuple[dict[str, Any], str]:
    try:
        declared_hash, declared_name = path.with_name(path.name + ".sha256").read_text(
            encoding="ascii"
        ).strip().split(maxsplit=1)
        raw = path.read_bytes()
    except (OSError, ValueError) as error:
        raise VerificationError(f"Missing or unreadable report/checksum: {path.name}") from error
    actual_hash = hashlib.sha256(raw).hexdigest()
    if declared_name != path.name or actual_hash != declared_hash:
        raise VerificationError(f"SHA-256 sidecar mismatch for {path.name}")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as error:
        raise VerificationError(f"Invalid JSON in {path.name}") from error
    if not isinstance(value, dict):
        raise VerificationError(f"Expected a JSON object in {path.name}")
    return value, actual_hash


def verify(run1_path: Path, run2_path: Path, index_path: Path, implementation_path: Path) -> dict[str, Any]:
    run1, run1_hash = _load_checksummed(run1_path)
    run2, run2_hash = _load_checksummed(run2_path)
    try:
        expected, index_hash = load_metadata(index_path)
    except (AuditError, OSError, KeyError) as error:
        raise VerificationError(str(error)) from error
    implementation_hash = sha256_file(implementation_path)
    for name, report in (("Run 1", run1), ("Run 2", run2)):
        if report.get("schema_version") != "m2-03.validator-sidecar-full-audit-run.v1":
            raise VerificationError(f"{name} uses an unexpected schema")
        if report.get("implementation") != {
            "path": implementation_path.name,
            "sha256": implementation_hash,
        }:
            raise VerificationError(f"{name} implementation path/hash differs from checked source")
        if report.get("index_report", {}).get("sha256") != index_hash:
            raise VerificationError(f"{name} was not run against the checksummed independent index")
        if report.get("raw_payloads_saved") is not False:
            raise VerificationError(f"{name} claims that raw sidecars were saved")

    observations1 = run1.get("observations")
    observations2 = run2.get("observations")
    if not isinstance(observations1, list) or not isinstance(observations2, list):
        raise VerificationError("Run observations are missing")
    if observations1 != observations2:
        raise VerificationError("Run 1 and Run 2 sidecar observations differ")
    by_epoch = {item.get("epoch"): item for item in observations1 if isinstance(item, dict)}
    if set(by_epoch) != {1019, 1023}:
        raise VerificationError("Expected exactly e1019 and e1023 observations")

    for epoch, observation in by_epoch.items():
        source = expected[epoch]
        if observation.get("target_schedule_epoch") != epoch + 1:
            raise VerificationError(f"Unexpected target schedule epoch for e{epoch}")
        if observation.get("object_size_bytes") != source["size_bytes"]:
            raise VerificationError(f"Full sidecar byte count differs from GCS index for e{epoch}")
        if observation.get("response_generation") != source["generation"]:
            raise VerificationError(f"Full sidecar generation differs from GCS index for e{epoch}")
        if observation.get("object_md5_hex") != source["md5_hex"]:
            raise VerificationError(f"Full sidecar MD5 differs from GCS index for e{epoch}")
        if observation.get("etag_md5_matches_index") is not True:
            raise VerificationError(f"HTTP ETag check failed for e{epoch}")
        if observation.get("generation_and_size_match_index") is not True:
            raise VerificationError(f"Object generation/size check failed for e{epoch}")
        if observation.get("rows_with_vote_account") != observation.get("validator_meta_rows"):
            raise VerificationError(f"Not every validator row has a vote account for e{epoch}")
        if observation.get("rows_with_stake") != observation.get("validator_meta_rows"):
            raise VerificationError(f"Not every validator row has stake metadata for e{epoch}")
        if observation.get("duplicate_vote_account_rows") != 0:
            raise VerificationError(f"Duplicate vote accounts found in e{epoch}")

    rows = [by_epoch[epoch] for epoch in (1019, 1023)]
    full_identity = all(row.get("direct_identity_candidate_rows_complete") is True for row in rows)
    vintage_values = [row.get("vintage_or_schedule_root_metadata", {}) for row in rows]
    vintage_is_explicit = all(bool(value) for value in vintage_values)
    enough_for_mapping = full_identity and vintage_is_explicit
    total_bytes_per_run = sum(int(row["object_size_bytes"]) for row in rows)
    return {
        "schema_version": "m2-03.validator-sidecar-full-audit-crosscheck.v1",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "runs": {
            "run_1": {"path": run1_path.as_posix(), "sha256": run1_hash},
            "run_2": {"path": run2_path.as_posix(), "sha256": run2_hash},
        },
        "independent_index": {"path": index_path.as_posix(), "sha256": index_hash},
        "implementation": {"path": implementation_path.as_posix(), "sha256": implementation_hash},
        "checks": {
            "run1_run2_observations_identical": True,
            "object_generation_size_md5_match_independent_index": True,
            "all_validator_rows_have_vote_account_and_stake": True,
            "no_duplicate_vote_accounts": True,
            "raw_payloads_saved": False,
            "download_bytes_per_run": total_bytes_per_run,
            "download_bytes_two_runs": total_bytes_per_run * 2,
        },
        "mapping_feasibility": {
            "all_rows_have_direct_identity_candidate": full_identity,
            "explicit_root_vintage_or_schedule_metadata_present": vintage_is_explicit,
            "required_inputs_appear_sufficient_for_schedule_reconstruction": enough_for_mapping,
            "schedule_reconstructed": False,
            "dod_status": "NOT_MET",
            "reason": "A bounded sidecar schema audit is not an assigned slot-to-node schedule and does not certify the exact epoch_stakes vintage.",
        },
        "observations": rows,
    }


def write_report(path: Path, report: dict[str, Any], *, overwrite: bool = False) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not overwrite and (path.exists() or sidecar.exists()):
        raise VerificationError(f"Refusing to overwrite existing verification evidence: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    digest = sha256_file(path)
    sidecar.write_text(f"{digest}  {path.name}\n", encoding="ascii", newline="\n")
    return digest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run1", type=Path, required=True)
    parser.add_argument("--run2", type=Path, required=True)
    parser.add_argument("--index-report", type=Path, required=True)
    parser.add_argument("--implementation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = verify(args.run1, args.run2, args.index_report, args.implementation)
        digest = write_report(args.output, report, overwrite=args.overwrite)
    except (VerificationError, AuditError, OSError) as error:
        parser.error(str(error))
    print(json.dumps({"status": report["mapping_feasibility"]["dod_status"], "report": args.output.as_posix(), "sha256": digest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
