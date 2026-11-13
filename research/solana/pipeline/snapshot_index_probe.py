#!/usr/bin/env python3
"""List public Marinade snapshot-bucket objects without downloading their bodies."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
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
REPO_SCRIPT_PREFIX = Path("research/solana/pipeline")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--epochs", type=int, nargs="+")
    scope.add_argument("--manifest", type=Path, help="M2-02 sampling manifest with selected_epochs[].epoch")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--max-results", type=int, default=1000)
    parser.add_argument("--request-delay-seconds", type=float, default=0.25)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.max_results < 1 or args.max_results > 1000:
        raise SystemExit("--max-results must be between 1 and 1000")
    if args.request_delay_seconds < 0 or args.request_delay_seconds > 10:
        raise SystemExit("--request-delay-seconds must be between 0 and 10")
    input_manifest: dict[str, Any] | None = None
    if args.manifest:
        manifest_path = args.manifest.resolve()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        selected = manifest.get("selected_epochs")
        if not isinstance(selected, list) or not selected:
            raise SystemExit("manifest must contain a non-empty selected_epochs list")
        epochs = [int(item["epoch"]) for item in selected]
        input_manifest = {
            "path": str(manifest_path),
            "sha256": sha256_file(manifest_path),
            "selected_epoch_count": len(epochs),
        }
    else:
        epochs = list(args.epochs)
    epochs = list(dict.fromkeys(epochs))
    if any(epoch < 0 for epoch in epochs):
        raise SystemExit("epoch values must be non-negative")
    results = []
    for index, epoch in enumerate(epochs):
        results.append(list_epoch_objects(epoch, args.max_results))
        if args.request_delay_seconds and index + 1 < len(epochs):
            time.sleep(args.request_delay_seconds)
    script_path = Path(__file__).resolve()
    payload = {
        "schema_version": "m2-03.snapshot-index-probe.v1",
        "checked_at_utc": utc_now(),
        "source": "Google Cloud Storage JSON API object listing for the public Marinade snapshot bucket",
        "bucket": BUCKET,
        "scope_note": "Metadata-only object listing; no snapshot, stakes, validator, or schedule object bodies were downloaded.",
        "requested_epochs": epochs,
        "input_manifest": input_manifest,
        "probe_implementation": {
            "path": (REPO_SCRIPT_PREFIX / script_path.name).as_posix(),
            "sha256": sha256_file(script_path),
            "python_version": sys.version.split()[0],
            "request_delay_seconds": args.request_delay_seconds,
        },
        "results": results,
    }
    write_report(args.report, payload)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if all(item.get("http_status") == 200 for item in results) else 2


if __name__ == "__main__":
    sys.exit(main())
