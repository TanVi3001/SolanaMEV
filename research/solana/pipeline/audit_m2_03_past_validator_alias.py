#!/usr/bin/env python3
"""Compare historical past-validator objects with saved predecessor sidecars.

This is metadata-only: it reads GCS object metadata, not object bodies. It is
intended to test whether ``past-validators.json`` adds a distinct source for
the e1020/e1024 leader-mapping gap.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
BUCKET = "marinade-solana-snapshot-mainnet"
BASELINE = ROOT / "research/solana/pipeline/evidence/m2-03/validator-sidecar-full-probe-20261114-r1.json"
DEFAULT_REPORT = ROOT / "research/solana/pipeline/evidence/m2-03/past-validator-sidecar-alias-20261117.json"
TARGETS = {1020: 1019, 1024: 1023}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def metadata_for(object_name: str) -> dict[str, Any]:
    quoted_name = urllib.parse.quote(object_name, safe="")
    url = f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o/{quoted_name}"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "SolanaMEV-M2-sidecar-audit/1.0"},
        method="GET",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"metadata HTTP status {response.status} for {object_name}")
        raw = json.loads(response.read())
    return {
        "object_name": raw.get("name"),
        "size_bytes": int(raw["size"]) if raw.get("size") is not None else None,
        "md5_hash_base64": raw.get("md5Hash"),
        "generation": raw.get("generation"),
        "updated": raw.get("updated"),
        "storage_class": raw.get("storageClass"),
        "metadata_url": url,
    }


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix=path.name + ".", suffix=".tmp", delete=False,
    ) as handle:
        temporary = Path(handle.name)
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def build_report(baseline_path: Path) -> dict[str, Any]:
    baseline = json.loads(baseline_path.read_text(encoding="utf-8-sig"))
    by_target = {
        int(item["target_schedule_epoch"]): item
        for item in baseline["observations"]
        if item.get("object_name", "").endswith("/validators.json")
    }
    results = []
    for target_epoch, predecessor_epoch in TARGETS.items():
        predecessor = by_target.get(target_epoch)
        if predecessor is None or int(predecessor["epoch"]) != predecessor_epoch:
            raise ValueError(f"saved baseline lacks validators.json for target epoch {target_epoch}")
        current = metadata_for(f"{target_epoch}/past-validators.json")
        matches = (
            current["size_bytes"] == int(predecessor["object_size_bytes"])
            and current["md5_hash_base64"] == predecessor["index_md5_base64"]
        )
        results.append(
            {
                "target_schedule_epoch": target_epoch,
                "past_validators_object": current,
                "predecessor_validators_object": {
                    "object_name": predecessor["object_name"],
                    "size_bytes": int(predecessor["object_size_bytes"]),
                    "md5_hash_base64": predecessor["index_md5_base64"],
                    "body_sha256_from_prior_audit": predecessor["object_sha256"],
                    "prior_audit_report": "validator-sidecar-full-probe-20261114-r1.json",
                },
                "same_size_and_gcs_md5": matches,
                "interpretation": (
                    "GCS size and MD5 metadata match the already audited predecessor validators.json; "
                    "this object adds no distinct payload evidence in this screen."
                    if matches
                    else "Metadata differs; inspect this object as a potentially distinct source before use."
                ),
            }
        )
    all_match = all(item["same_size_and_gcs_md5"] for item in results)
    return {
        "schema_version": "solanamev.m2_03.past_validator_sidecar_alias.v1",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "task": "M2-03",
        "operation": "Metadata-only comparison of past-validators.json with previously full-audited predecessor validators.json",
        "source": f"Google Cloud Storage JSON API bucket {BUCKET}",
        "baseline": {
            "path": baseline_path.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(baseline_path),
        },
        "requests_made": len(results),
        "object_payload_bytes_downloaded": 0,
        "raw_objects_saved": False,
        "results": results,
        "result": (
            "PAST_VALIDATORS_MATCH_PREDECESSOR_VALIDATORS_METADATA"
            if all_match
            else "PAST_VALIDATORS_METADATA_DIFFERS_REQUIRES_FOLLOWUP"
        ),
        "limitations": [
            "Equal object size and provider MD5 are strong metadata evidence of identical bytes, not a fresh SHA-256 read-back of past-validators.json.",
            "The comparison is within the same public bucket/provider and is not an independent data provider.",
            "This does not reconstruct the slot-to-leader schedule or explain the e1064 ValidBlocks omission.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    baseline_path = args.baseline if args.baseline.is_absolute() else ROOT / args.baseline
    report_path = args.report if args.report.is_absolute() else ROOT / args.report
    payload = build_report(baseline_path)
    atomic_json(report_path, payload)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["result"] == "PAST_VALIDATORS_MATCH_PREDECESSOR_VALIDATORS_METADATA" else 2


if __name__ == "__main__":
    raise SystemExit(main())
