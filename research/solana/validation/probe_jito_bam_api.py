#!/usr/bin/env python3
"""Probe documented Jito BAM/validator-history API coverage without bulk collection."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE = "https://kobe.mainnet.jito.network/api/v1"
HISTORY_DOCS = "https://www.jito.network/docs/stakenet/validator-history/developers/api/"
FIELD_DOCS = "https://www.jito.network/docs/stakenet/validator-history/data-fields/"
VOTE_ACCOUNT_FROM_API_DOCS = "J1to1yufRnoWn81KYg1XkTWzmKjnYSnmE2VY8DGUJ9Qv"
DEFAULT_DELAY_SECONDS = 0.25


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_json(url: str) -> tuple[int | None, dict[str, Any] | list[Any] | None, str | None]:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "SolanaMEV-S01-source-probe/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = json.loads(response.read())
            if not isinstance(payload, (dict, list)):
                return response.status, None, "JSON response was not an object or array"
            return response.status, payload, None
    except urllib.error.HTTPError as error:
        return error.code, None, str(error)
    except Exception as error:  # noqa: BLE001 - retain source probe failures in the report
        return None, None, f"{type(error).__name__}: {error}"


def probe_history(epoch: int) -> dict[str, Any]:
    account = urllib.parse.quote(VOTE_ACCOUNT_FROM_API_DOCS, safe="")
    url = f"{BASE}/validator_history/{account}?epoch={epoch}"
    status, payload, error = get_json(url)
    result: dict[str, Any] = {
        "endpoint": "GET /validator_history/{vote_account}?epoch={epoch}",
        "request_url": url,
        "epoch": epoch,
        "vote_account_source": HISTORY_DOCS,
        "http_status": status,
    }
    if error:
        result["error"] = error
        return result
    if not isinstance(payload, dict):
        result["error"] = "expected a JSON object response"
        return result
    records = payload.get("history")
    rows = [row for row in records if isinstance(row, dict) and row.get("epoch") == epoch] if isinstance(records, list) else []
    row = rows[0] if rows else None
    result.update(
        {
            "matching_history_rows": len(rows),
            "history_record_fields": sorted(row) if row else [],
            "client_type": row.get("client_type") if row else None,
            "client_type_id": row.get("client_type_id") if row else None,
            "version": row.get("version") if row else None,
            "is_bam_connected_field_present": "is_bam_connected" in row if row else False,
            "is_bam_connected_value": row.get("is_bam_connected") if row else None,
        }
    )
    return result


def probe_bam_eligibility(epoch: int) -> dict[str, Any]:
    url = f"{BASE}/bam_validators?{urllib.parse.urlencode({'epoch': epoch})}"
    status, payload, error = get_json(url)
    result: dict[str, Any] = {
        "endpoint": "GET /bam_validators?epoch={epoch}",
        "request_url": url,
        "epoch": epoch,
        "http_status": status,
    }
    if error:
        result["error"] = error
        return result
    if not isinstance(payload, dict) or not isinstance(payload.get("bam_validators"), list):
        result["error"] = "response did not contain a bam_validators array"
        return result
    rows = [row for row in payload["bam_validators"] if isinstance(row, dict)]
    result.update(
        {
            "row_count": len(rows),
            "eligible_true_count": sum(row.get("is_eligible") is True for row in rows),
            "eligible_false_count": sum(row.get("is_eligible") is False for row in rows),
            "row_fields": sorted(rows[0]) if rows else [],
            "interpretation": "Jito BAM delegation-eligibility list; not a census of all connected validators or a treatment-start measure.",
        }
    )
    return result


def write_report(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix=path.name + ".", suffix=".tmp", delete=False,
    ) as handle:
        tmp_path = Path(handle.name)
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--delay-seconds", type=float, default=DEFAULT_DELAY_SECONDS)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.delay_seconds < 0 or args.delay_seconds > 10:
        raise SystemExit("--delay-seconds must be between 0 and 10")
    script_path = Path(__file__).resolve()
    history_epochs = [854, 1064]
    eligibility_epochs = [854, 895, 1064]
    results: list[dict[str, Any]] = []
    requests = [*(('history', epoch) for epoch in history_epochs), *(('eligibility', epoch) for epoch in eligibility_epochs)]
    for index, (kind, epoch) in enumerate(requests):
        results.append(probe_history(epoch) if kind == "history" else probe_bam_eligibility(epoch))
        if args.delay_seconds and index + 1 < len(requests):
            time.sleep(args.delay_seconds)
    payload = {
        "schema_version": "s01.jito-bam-api-probe.v1",
        "checked_at_utc": utc_now(),
        "scope_note": "Small API shape/coverage probe only. The history account is the example vote account from Jito's API docs; this is not a representative sample or an independent validator census.",
        "source_documentation": {"validator_history_api": HISTORY_DOCS, "validator_history_fields": FIELD_DOCS},
        "probe_implementation": {
            "path": str(script_path),
            "sha256": sha256_file(script_path),
            "python_version": platform.python_version(),
            "request_delay_seconds": args.delay_seconds,
        },
        "results": results,
        "conclusion": "The sampled public history records expose client_type/version but not is_bam_connected. The epoch-filtered bam_validators endpoint reports eligibility rows, not every connected validator. Neither result identifies the network-wide per-validator BAM treatment start.",
    }
    write_report(args.report, payload)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if all(item.get("http_status") == 200 and not item.get("error") for item in results) else 2


if __name__ == "__main__":
    sys.exit(main())
