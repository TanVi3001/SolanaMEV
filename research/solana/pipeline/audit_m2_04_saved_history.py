"""Audit the saved M2-04 validator-epoch BAM table without contacting RPCs."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA = REPO_ROOT / "research/solana/data/derived/m2-04/run-20261113T133819Z/validator_epoch_bam.csv.gz"
DEFAULT_SOURCE_REPORT = REPO_ROOT / "research/solana/data/raw/m2-04/run-20261113T133819Z/m2-04-history-report.json"
DEFAULT_OUTPUT = REPO_ROOT / "research/solana/pipeline/evidence/m2-04/m2-04-acceptance-audit-20261114.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative_or_absolute(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def audit(data_path: Path, source_report_path: Path) -> dict[str, object]:
    report = json.loads(source_report_path.read_text(encoding="utf-8"))
    panel_n = int(report["panel"]["total_n"])
    expected_rows = int(report["coverage"]["expected_panel_epoch_rows"])
    status_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    confidence_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    epoch_counts: Counter[int] = Counter()
    invalid_status_codes = 0
    invalid_confidence = 0
    missing_source = 0
    row_count = 0

    with gzip.open(data_path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        required_columns = {
            "validator_id", "epoch", "bam_status", "bam_status_code",
            "bam_status_reason", "client_type_id", "client_version", "source", "confidence",
        }
        missing_columns = sorted(required_columns - set(reader.fieldnames or []))
        if missing_columns:
            raise ValueError(f"missing required columns: {missing_columns}")

        for row in reader:
            row_count += 1
            status = row["bam_status"]
            code = row["bam_status_code"]
            confidence = row["confidence"]
            source = row["source"].strip()
            status_counts[status] += 1
            reason_counts[row["bam_status_reason"] or "(empty)"] += 1
            confidence_counts[confidence] += 1
            source_counts[source or "(missing)"] += 1
            if row["epoch"]:
                epoch_counts[int(row["epoch"])] += 1

            expected_status = {"0": "not_connected", "1": "connected"}.get(code, "unknown")
            expected_confidence = "high" if code in ("0", "1") else "none"
            if status != expected_status:
                invalid_status_codes += 1
            if confidence != expected_confidence:
                invalid_confidence += 1
            if not source:
                missing_source += 1

    epochs = sorted(epoch_counts)
    frame_uniform = bool(epochs) and all(count == panel_n for count in epoch_counts.values())
    expected_status_counts = {
        "connected": int(report["coverage"]["status_connected_n"]),
        "not_connected": int(report["coverage"]["status_not_connected_n"]),
        "unknown": int(report["coverage"]["status_unknown_n"]),
    }
    status_counts_match_report = dict(status_counts) == expected_status_counts
    checks = {
        "required_columns_present": True,
        "row_count_matches_source_report": row_count == expected_rows,
        "uniform_accounts_per_epoch": frame_uniform,
        "status_counts_match_source_report": status_counts_match_report,
        "status_code_mapping_violations": invalid_status_codes,
        "confidence_mapping_violations": invalid_confidence,
        "rows_missing_source": missing_source,
    }
    passed = all(
        checks[key]
        for key in (
            "required_columns_present",
            "row_count_matches_source_report",
            "uniform_accounts_per_epoch",
            "status_counts_match_source_report",
        )
    ) and invalid_status_codes == 0 and invalid_confidence == 0 and missing_source == 0

    observed_n = status_counts["connected"] + status_counts["not_connected"]
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "audit_mode": "offline_saved_artifacts_only_no_rpc",
        "inputs": {
            "validator_epoch_table": relative_or_absolute(data_path),
            "validator_epoch_table_sha256": sha256(data_path),
            "source_report": relative_or_absolute(source_report_path),
            "source_report_sha256": sha256(source_report_path),
        },
        "frame": {
            "validator_accounts_per_epoch": panel_n,
            "epoch_count": len(epochs),
            "epoch_min": epochs[0] if epochs else None,
            "epoch_max": epochs[-1] if epochs else None,
            "row_count": row_count,
            "expected_row_count": expected_rows,
        },
        "bam_status": {
            "connected_n": status_counts["connected"],
            "not_connected_n": status_counts["not_connected"],
            "unknown_n": status_counts["unknown"],
            "observed_n": observed_n,
            "observed_rate": observed_n / row_count if row_count else 0.0,
            "reason_counts": dict(sorted(reason_counts.items())),
        },
        "confidence_counts": dict(sorted(confidence_counts.items())),
        "source_counts": dict(sorted(source_counts.items())),
        "checks": checks,
        "decision": {
            "audit_status": "PASS" if passed else "FAIL",
            "m2_04_dod": "met_for_source_and_coverage_audit_with_explicit_data_limit",
            "rq2_bam_did_eligibility": "insufficient_evidence",
            "m4_did_ready": False,
            "interpretation": (
                "This confirms the saved validator-epoch measurements, source/confidence fields, "
                "classification rules, and observed coverage. It does not identify a network-wide "
                "adoption date or establish eligible causal cohorts. Unknown remains unknown."
            ),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--source-report", type=Path, default=DEFAULT_SOURCE_REPORT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = audit(args.data, args.source_report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"output": str(args.output), **result["decision"]}, ensure_ascii=False))
    return 0 if result["decision"]["audit_status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
