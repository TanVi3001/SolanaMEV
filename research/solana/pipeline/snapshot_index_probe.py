#!/usr/bin/env python3
"""List public Marinade snapshot-bucket objects without downloading their bodies."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BUCKET = "marinade-solana-snapshot-mainnet"
API = f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o"
USER_AGENT = "SolanaMEV-M2-snapshot-index/1.0"
FIELDS = "nextPageToken,items(name,size,generation,md5Hash,storageClass,updated)"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def list_epoch_objects(epoch: int, max_results: int) -> dict[str, Any]:
    prefix = f"{epoch}/"
    objects: list[dict[str, Any]] = []
    page_token: str | None = None
    first_url: str | None = None
    try:
        while True:
            params: dict[str, str] = {
                "maxResults": str(max_results),
                "prefix": prefix,
                "fields": FIELDS,
            }
            if page_token:
                params["pageToken"] = page_token
            url = f"{API}?{urllib.parse.urlencode(params)}"
            first_url = first_url or url
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=45) as response:
                payload = json.loads(response.read())
                if not isinstance(payload, dict):
                    raise ValueError("bucket listing response must be a JSON object")
                for item in payload.get("items", []):
                    name = str(item.get("name", ""))
                    if not name.startswith(prefix):
                        raise ValueError(f"bucket returned an object outside requested prefix: {name}")
                    objects.append(
                        {
                            "name": name,
                            "size_bytes": int(item["size"]) if item.get("size") is not None else None,
                            "generation": item.get("generation"),
                            "md5_base64": item.get("md5Hash"),
                            "storage_class": item.get("storageClass"),
                            "updated": item.get("updated"),
                        }
                    )
                page_token = payload.get("nextPageToken")
                if not page_token:
                    break
        objects.sort(key=lambda obj: obj["name"])
        schedule_name = f"{prefix}leader-schedule.json"
        return {
            "epoch": epoch,
            "http_status": 200,
            "request_url": first_url,
            "prefix": prefix,
            "object_count": len(objects),
            "leader_schedule_object_present": any(obj["name"] == schedule_name for obj in objects),
            "snapshot_objects": [
                obj for obj in objects if "/snapshot-" in obj["name"] and obj["name"].endswith(".tar.zst")
            ],
            "stake_and_validator_outputs": [
                obj for obj in objects if obj["name"] in {f"{prefix}stakes.json", f"{prefix}validators.json", f"{prefix}past-validators.json"}
            ],
            "leader_schedule_objects": [obj for obj in objects if obj["name"].endswith("/leader-schedule.json")],
            "objects": objects,
        }
    except urllib.error.HTTPError as error:
        return {
            "epoch": epoch,
            "http_status": error.code,
            "request_url": first_url,
            "prefix": prefix,
            "error": str(error),
            "objects": objects,
        }
    except Exception as error:  # noqa: BLE001 - preserve per-epoch probe failures in the report
        return {
            "epoch": epoch,
            "http_status": None,
            "request_url": first_url,
            "prefix": prefix,
            "error": f"{type(error).__name__}: {error}",
            "objects": objects,
        }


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
    parser.add_argument("--epochs", type=int, nargs="+", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--max-results", type=int, default=1000)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.max_results < 1 or args.max_results > 1000:
        raise SystemExit("--max-results must be between 1 and 1000")
    epochs = list(dict.fromkeys(args.epochs))
    if any(epoch < 0 for epoch in epochs):
        raise SystemExit("epoch values must be non-negative")
    results = [list_epoch_objects(epoch, args.max_results) for epoch in epochs]
    payload = {
        "schema_version": "m2-03.snapshot-index-probe.v1",
        "checked_at_utc": utc_now(),
        "source": "Google Cloud Storage JSON API object listing for the public Marinade snapshot bucket",
        "bucket": BUCKET,
        "scope_note": "Metadata-only object listing; no snapshot, stakes, validator, or schedule object bodies were downloaded.",
        "results": results,
    }
    write_report(args.report, payload)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if all(item.get("http_status") == 200 for item in results) else 2


if __name__ == "__main__":
    sys.exit(main())
