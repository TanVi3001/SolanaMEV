#!/usr/bin/env python3
"""Record a checksum erratum without modifying the original M2-01 evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq


REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCE_REPORT = Path("research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-20261113.json")
DEFAULT_OUTPUT = Path("research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-manifest-erratum-20261114.json")
PARQUET_NAMES = ("slots", "transactions", "instructions", "swaps", "errors")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def verify_sidecar(path: Path) -> dict[str, Any]:
    actual = sha256_file(path)
    sidecar = path.with_suffix(path.suffix + ".sha256")
    fields = sidecar.read_text(encoding="ascii").split()
    if not fields or fields[0] != actual:
        raise ValueError(f"Checksum sidecar mismatch: {sidecar}")
    return {"path": path.relative_to(REPO_ROOT).as_posix(), "sha256": actual, "sidecar_matches": True}


def record_erratum(output: Path) -> dict[str, Any]:
    report_path = REPO_ROOT / SOURCE_REPORT
    report = read_json(report_path)
    report_integrity = verify_sidecar(report_path)
    bounded = report["bounded_real_collection"]
    artifacts = bounded["artifacts"]
    run_dir = REPO_ROOT / artifacts["run_directory"].rstrip("/\\")
    manifest_path = run_dir / "manifest.json"
    qc_path = run_dir / "qc.json"
    audit_path = run_dir / "audit_report.json"
    manifest, qc, audit = read_json(manifest_path), read_json(qc_path), read_json(audit_path)

    actual_manifest_sha = sha256_file(manifest_path)
    original_reported_sha = artifacts["manifest_sha256"]
    if actual_manifest_sha == original_reported_sha:
        raise ValueError("The source report already matches the saved manifest; no erratum is needed")

    qc_sha = sha256_file(qc_path)
    audit_sha = sha256_file(audit_path)
    qc_matches = qc_sha == artifacts["qc_sha256"] and manifest.get("quality_control") == qc
    audit_matches = audit_sha == artifacts["audit_report_sha256"]
    parquet_checks: list[dict[str, Any]] = []
    for name in PARQUET_NAMES:
        expected = bounded["parquet"][name]
        path = run_dir / f"{name}.parquet"
        metadata = pq.read_metadata(path)
        actual_sha = sha256_file(path)
        actual_rows = int(metadata.num_rows)
        actual_bytes = path.stat().st_size
        manifest_entry = manifest["parquet"][name]
        audit_entry = audit["parquet"][name]
        check = {
            "name": name,
            "path": path.relative_to(REPO_ROOT).as_posix(),
            "sha256": actual_sha,
            "bytes": actual_bytes,
            "rows": actual_rows,
            "matches_source_report": (
                actual_sha == expected["sha256"]
                and actual_bytes == int(expected["bytes"])
                and actual_rows == int(expected["rows"])
            ),
            "matches_manifest": (
                actual_sha == manifest_entry["sha256"]
                and actual_rows == int(manifest_entry["rows"])
            ),
            "matches_audit": (
                audit_entry["sha256_matches"] is True
                and audit_entry["rows_metadata"] == audit_entry["rows_scanned"] == audit_entry["rows_manifest"] == actual_rows
            ),
        }
        if not all(check[key] for key in ("matches_source_report", "matches_manifest", "matches_audit")):
            raise ValueError(f"Parquet verification failed for {name}")
        parquet_checks.append(check)

    if not qc_matches or not audit_matches or len(parquet_checks) != len(PARQUET_NAMES):
        raise ValueError("Saved manifest/QC/audit or their recorded checksums do not reconcile")

    return {
        "schema_version": "solanamev.m2_01.manifest_digest_erratum.v1",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "purpose": "Correct the manifest digest record while preserving the original M2-01 summary unchanged.",
        "source_report": report_integrity,
        "manifest_digest_correction": {
            "manifest_path": manifest_path.relative_to(REPO_ROOT).as_posix(),
            "original_reported_sha256": original_reported_sha,
            "recomputed_manifest_sha256": actual_manifest_sha,
            "corrected_sha256": actual_manifest_sha,
            "source_report_modified": False,
            "qc_checksum_matches_report": qc_matches,
            "audit_checksum_matches_report": audit_matches,
            "manifest_quality_control_matches_saved_qc": manifest.get("quality_control") == qc,
            "parquet_count_verified": len(parquet_checks),
            "parquet_checks": parquet_checks,
            "status": "verified_erratum",
            "interpretation": "The original summary field disagrees with the saved manifest bytes. The computed digest is corroborated by the saved manifest, QC, audit report, and all five Parquet outputs; this record does not alter any collection artifact.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else REPO_ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = record_erratum(output)
    encoded = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_bytes(encoded)
    os.replace(temporary, output)
    digest = hashlib.sha256(encoded).hexdigest()
    sidecar = output.with_suffix(output.suffix + ".sha256")
    sidecar.write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(json.dumps({"report": output.relative_to(REPO_ROOT).as_posix(), "sha256": digest, "parquet_files_verified": 5}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
