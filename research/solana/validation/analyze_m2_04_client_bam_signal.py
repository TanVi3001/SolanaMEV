#!/usr/bin/env python3
"""Summarize direct BAM status alongside the separate client-type label.

This report is descriptive for the saved current ValidatorHistory program-
account panel. It does not turn client_type_id=6 into a BAM connection flag or
estimate a network-wide adoption date.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def analyze(path: Path) -> dict[str, Any]:
    expected_columns = {"epoch", "vote_account", "bam_status", "client_type_id"}
    total_rows = 0
    votes: set[str] = set()
    first_bam_label_by_vote: dict[str, int] = {}
    all_status_counts: Counter[str] = Counter()
    all_client_counts: Counter[str] = Counter()
    bam_client_status_counts: Counter[str] = Counter()
    connected_by_client: Counter[str] = Counter()
    by_epoch: dict[int, Counter[str]] = defaultdict(Counter)

    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = set(reader.fieldnames or [])
        missing_columns = expected_columns - columns
        if missing_columns:
            raise ValueError(f"Input is missing required columns: {sorted(missing_columns)}")
        for row in reader:
            total_rows += 1
            epoch = int(row["epoch"])
            vote = row["vote_account"]
            if vote:
                votes.add(vote)
            status = (row.get("bam_status") or "unknown").strip().lower() or "unknown"
            client_raw = (row.get("client_type_id") or "").strip()
            client = client_raw if client_raw else "unknown"
            all_status_counts[status] += 1
            all_client_counts[client] += 1
            by_epoch[epoch]["panel_rows"] += 1
            by_epoch[epoch][f"bam_status_{status}_rows"] += 1
            if client != "unknown":
                by_epoch[epoch]["client_type_observed_rows"] += 1
            if status == "connected":
                connected_by_client[client] += 1

            if client == "6":
                bam_client_status_counts[status] += 1
                by_epoch[epoch]["bam_client_type_6_rows"] += 1
                by_epoch[epoch][f"bam_client_status_{status}_rows"] += 1
                if vote:
                    prior = first_bam_label_by_vote.get(vote)
                    if prior is None or epoch < prior:
                        first_bam_label_by_vote[vote] = epoch

    first_epoch_counts = Counter(first_bam_label_by_vote.values())
    ordered_epochs = sorted(by_epoch)
    return {
        "schema_version": "solanamev.m2_04.client_bam_signal.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "input": {
            "path": path.as_posix(),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "row_count": total_rows,
            "unique_vote_accounts": len(votes),
        },
        "summary": {
            "client_type_counts": dict(sorted(all_client_counts.items())),
            "bam_status_counts": dict(sorted(all_status_counts.items())),
            "direct_connected_rows_by_client_type": dict(sorted(connected_by_client.items())),
            "client_type_6": {
                "observed_rows": sum(bam_client_status_counts.values()),
                "unique_vote_accounts": len(first_bam_label_by_vote),
                "first_observed_epoch_in_panel": min(first_bam_label_by_vote.values()) if first_bam_label_by_vote else None,
                "last_observed_epoch_in_panel": max(first_bam_label_by_vote.values()) if first_bam_label_by_vote else None,
                "direct_bam_status_cross_tab": dict(sorted(bam_client_status_counts.items())),
                "per_validator_first_observed_epoch_counts": {
                    str(epoch): count for epoch, count in sorted(first_epoch_counts.items())
                },
            },
        },
        "by_epoch": [
            {
                "epoch": epoch,
                "panel_rows": by_epoch[epoch]["panel_rows"],
                "client_type_observed_rows": by_epoch[epoch]["client_type_observed_rows"],
                "bam_client_type_6_rows": by_epoch[epoch]["bam_client_type_6_rows"],
                "bam_client_connected_rows": by_epoch[epoch]["bam_client_status_connected_rows"],
                "bam_client_not_connected_rows": by_epoch[epoch]["bam_client_status_not_connected_rows"],
                "bam_client_unknown_rows": by_epoch[epoch]["bam_client_status_unknown_rows"],
                "bam_connected_rows": by_epoch[epoch]["bam_status_connected_rows"],
                "bam_not_connected_rows": by_epoch[epoch]["bam_status_not_connected_rows"],
                "bam_unknown_rows": by_epoch[epoch]["bam_status_unknown_rows"],
            }
            for epoch in ordered_epochs
        ],
        "interpretation_limits": [
            "client_type_id=6 is a software-client label and is not the direct is_bam_connected flag.",
            "The first observed client_type_id=6 epoch is a lower bound within this saved panel, not network-wide first adoption.",
            "The panel is a finalized snapshot of initialized ValidatorHistory program accounts; exited validators and missing epoch entries limit historical representativeness.",
            "Unknown or absent BAM status remains unknown and is never recoded as not connected.",
        ],
    }


def main() -> int:
    repo_root = Path(__file__).resolve().parents[3]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=repo_root / "research/solana/data/derived/m2-04/run-20261113T133819Z/validator_epoch_bam.csv.gz",
        help="Saved identity-level ValidatorHistory gzip CSV (kept outside Git).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=repo_root / "research/solana/pipeline/evidence/m2-04/m2-04-client-bam-signal-20261113.json",
    )
    args = parser.parse_args()
    input_path = args.input.resolve()
    output_path = args.output.resolve()
    report = analyze(input_path)
    try:
        report["input"]["path"] = input_path.relative_to(repo_root).as_posix()
    except ValueError:
        report["input"]["path"] = input_path.as_posix()

    panel_summary_path = repo_root / "research/solana/pipeline/evidence/m2-04/m2-04-program-panel-summary-20261113.json"
    panel_summary = json.loads(panel_summary_path.read_text(encoding="utf-8-sig"))
    panel_summary_sidecar = panel_summary_path.with_suffix(".sha256")
    expected_panel_summary_sha = panel_summary_sidecar.read_text(encoding="ascii").split()[0]
    if sha256_file(panel_summary_path) != expected_panel_summary_sha:
        raise ValueError("M2-04 program-panel summary checksum mismatch")
    expected_input_sha = panel_summary["integrity"]["derived_validator_epoch_file_sha256"]
    if report["input"]["sha256"] != expected_input_sha:
        raise ValueError("Input gzip differs from the M2-04 program-panel summary")
    if report["input"]["row_count"] != panel_summary["integrity"]["derived_validator_epoch_rows"]:
        raise ValueError("Parsed M2-04 input row count differs from the panel summary")
    if report["input"]["unique_vote_accounts"] != panel_summary["panel"]["total_n"]:
        raise ValueError("Parsed M2-04 vote-account count differs from the panel summary")
    if len(report["by_epoch"]) != (
        panel_summary["scope"]["epoch_end_exclusive"] - panel_summary["scope"]["epoch_start_inclusive"]
    ):
        raise ValueError("Parsed M2-04 epoch count differs from the panel summary")
    coverage = panel_summary["coverage"]
    status_counts = report["summary"]["bam_status_counts"]
    expected_status_counts = {
        "connected": coverage["status_connected_n"],
        "not_connected": coverage["status_not_connected_n"],
        "unknown": coverage["status_unknown_n"],
    }
    if any(status_counts.get(key, 0) != value for key, value in expected_status_counts.items()):
        raise ValueError("Recomputed BAM status counts differ from the M2-04 panel summary")
    observed_client_rows = sum(
        count for client_id, count in report["summary"]["client_type_counts"].items() if client_id != "unknown"
    )
    if observed_client_rows != coverage["client_observed_n"]:
        raise ValueError("Recomputed client-type coverage differs from the M2-04 panel summary")
    report["source_panel_summary"] = {
        "path": panel_summary_path.relative_to(repo_root).as_posix(),
        "sha256": sha256_file(panel_summary_path),
        "sidecar_verified": True,
    }
    report["analysis_implementation"] = {
        "path": Path(__file__).resolve().relative_to(repo_root).as_posix(),
        "sha256": sha256_file(Path(__file__).resolve()),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    temporary = output_path.with_name(output_path.name + ".tmp")
    temporary.write_bytes(encoded)
    os.replace(temporary, output_path)
    digest = hashlib.sha256(encoded).hexdigest()
    output_path.with_name(output_path.name + ".sha256").write_text(
        f"{digest}  {output_path.name}\n", encoding="ascii"
    )
    summary = report["summary"]["client_type_6"]
    print(json.dumps({
        "output": output_path.as_posix(),
        "sha256": digest,
        "rows": report["input"]["row_count"],
        "unique_vote_accounts": report["input"]["unique_vote_accounts"],
        "bam_client_type_6_rows": summary["observed_rows"],
        "bam_client_type_6_accounts": summary["unique_vote_accounts"],
        "first_observed_client_type_6_epoch": summary["first_observed_epoch_in_panel"],
        "bam_client_type_6_status_cross_tab": summary["direct_bam_status_cross_tab"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
