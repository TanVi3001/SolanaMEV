#!/usr/bin/env python3
"""Cross-check the earliest saved client_type_id=6 row with Jito's public API.

The vote account is selected from the saved panel at runtime and is never
written to the report or printed. This is a one-account label check, not a
representative sample and not a BAM-connection measurement.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE = "https://kobe.mainnet.jito.network/api/v1"
API_DOCS = "https://www.jito.network/docs/stakenet/validator-history/developers/api/"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def select_earliest_label(path: Path) -> dict[str, Any]:
    required = {"epoch", "vote_account", "bam_status", "client_type_id"}
    selected: dict[str, Any] | None = None
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Input is missing required columns: {sorted(missing)}")
        for row in reader:
            if row.get("client_type_id") != "6":
                continue
            candidate = {
                "epoch": int(row["epoch"]),
                "vote_account": row["vote_account"],
                "bam_status": row.get("bam_status") or "unknown",
                "client_type_id": 6,
            }
            if selected is None or (candidate["epoch"], candidate["vote_account"]) < (
                selected["epoch"], selected["vote_account"]
            ):
                selected = candidate
    if selected is None:
        raise ValueError("No client_type_id=6 row found in the saved panel")
    return selected


def query_history(vote_account: str, epoch: int) -> dict[str, Any]:
    encoded_account = urllib.parse.quote(vote_account, safe="")
    url = f"{BASE}/validator_history/{encoded_account}?epoch={epoch}"
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "SolanaMEV-M2-04-label-crosscheck/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            status = response.status
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        return {"http_status": error.code, "error": f"HTTPError: {error.code}"}
    except Exception as error:  # retain transport/parse failures as evidence
        return {"http_status": None, "error": f"{type(error).__name__}: {error}"}

    if not isinstance(payload, dict) or not isinstance(payload.get("history"), list):
        return {"http_status": status, "error": "response did not contain a history array"}
    matches = [
        row for row in payload["history"]
        if isinstance(row, dict) and row.get("epoch") == epoch
    ]
    row = matches[0] if matches else None
    return {
        "http_status": status,
        "matching_history_rows": len(matches),
        "api_client_type_id": row.get("client_type_id") if row else None,
        "api_client_type": row.get("client_type") if row else None,
        "api_version": row.get("version") if row else None,
        "api_exposes_is_bam_connected": "is_bam_connected" in row if row else False,
    }


def main() -> int:
    repo_root = Path(__file__).resolve().parents[3]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=repo_root / "research/solana/data/derived/m2-04/run-20261113T133819Z/validator_epoch_bam.csv.gz",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=repo_root / "research/solana/validation/jito-client-label-e832-crosscheck-20261113.json",
    )
    args = parser.parse_args()
    input_path = args.input.resolve()
    output_path = args.output.resolve()

    panel_summary_path = repo_root / "research/solana/pipeline/evidence/m2-04/m2-04-program-panel-summary-20261113.json"
    panel_summary = json.loads(panel_summary_path.read_text(encoding="utf-8-sig"))
    summary_sidecar = panel_summary_path.with_suffix(".sha256")
    expected_summary_sha = summary_sidecar.read_text(encoding="ascii").split()[0]
    if sha256_file(panel_summary_path) != expected_summary_sha:
        raise ValueError("M2-04 program-panel summary checksum mismatch")
    selected = select_earliest_label(input_path)
    if sha256_file(input_path) != panel_summary["integrity"]["derived_validator_epoch_file_sha256"]:
        raise ValueError("Input gzip differs from the M2-04 panel summary")
    if selected["epoch"] != 832 or selected["bam_status"].lower() != "unknown":
        raise ValueError("The saved panel's earliest client-type-6 row changed; review before probing")

    api = query_history(selected["vote_account"], selected["epoch"])
    report = {
        "schema_version": "solanamev.m2_04.earliest_client_label_api_crosscheck.v1",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "scope_note": "One vote-account/epoch selected from the saved current ValidatorHistory program-account panel. The public key and request URL are intentionally not stored. This checks client-label consistency only; it is not representative, does not expose BAM connection status, and does not identify network-wide adoption.",
        "input": {
            "path": input_path.relative_to(repo_root).as_posix(),
            "sha256": sha256_file(input_path),
            "selected_epoch": selected["epoch"],
            "local_client_type_id": selected["client_type_id"],
            "local_bam_status": selected["bam_status"],
            "vote_account_redacted": True,
        },
        "source_panel_summary": {
            "path": panel_summary_path.relative_to(repo_root).as_posix(),
            "sha256": sha256_file(panel_summary_path),
            "sidecar_verified": True,
        },
        "request": {
            "method": "GET",
            "endpoint": "https://kobe.mainnet.jito.network/api/v1/validator_history/{vote_account}?epoch=832",
            "documentation": API_DOCS,
        },
        "api_result": api,
        "client_type_id_matches": api.get("api_client_type_id") == selected["client_type_id"],
        "direct_bam_status_available_from_api": bool(api.get("api_exposes_is_bam_connected")),
        "interpretation_limit": "A matching BAM software label does not establish is_bam_connected or a treatment-start date; the saved direct BAM byte is unknown for this row.",
        "analysis_implementation": {
            "path": Path(__file__).resolve().relative_to(repo_root).as_posix(),
            "sha256": sha256_file(Path(__file__).resolve()),
        },
    }
    encoded = (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.name + ".tmp")
    temporary.write_bytes(encoded)
    os.replace(temporary, output_path)
    digest = hashlib.sha256(encoded).hexdigest()
    output_path.with_name(output_path.name + ".sha256").write_text(
        f"{digest}  {output_path.name}\n", encoding="ascii"
    )
    print(json.dumps({
        "output": output_path.as_posix(),
        "sha256": digest,
        "selected_epoch": selected["epoch"],
        "api_http_status": api.get("http_status"),
        "api_client_type": api.get("api_client_type"),
        "api_client_type_id": api.get("api_client_type_id"),
        "client_type_id_matches": report["client_type_id_matches"],
        "api_exposes_is_bam_connected": report["direct_bam_status_available_from_api"],
    }, sort_keys=True))
    return 0 if api.get("http_status") == 200 and report["client_type_id_matches"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
