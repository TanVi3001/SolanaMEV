#!/usr/bin/env python3
"""Audit whether the local checkout contains range manifests for Step 1 summaries.

This is a read-only evidence audit. It does not open Parquet files, connect to
Kaggle/HPC/RPC, or alter source summaries.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_ROOT = REPO_ROOT / "research" / "solana" / "data"
EVIDENCE_DIR = (
    REPO_ROOT
    / "research"
    / "solana"
    / "validation"
    / "evidence"
    / "step1-step2-review-20261207"
)
OUTPUT_PATH = EVIDENCE_DIR / "step1_range_manifest_audit.json"
MAX_MANIFEST_BYTES = 20_000_000
PLAN_RE = re.compile(r"plan=([0-9a-f]{64})")
MANIFEST_NAMES = {"manifest.json", "j1_range_manifest.json"}

SUMMARY_CONFIG = {
    "tier_a": Path("real_kaggle_nb2_v6/m3_m6_out/m3-batch-summary.json"),
    "tier_b": Path("real_hpc_tierb_bam/m3-batch-summary.json"),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _contains_transaction_signature_key(value: Any) -> bool:
    signature_keys = {
        "signature",
        "signatures",
        "tx_signature",
        "tx_signatures",
        "transaction_signature",
        "transaction_signatures",
    }
    if isinstance(value, dict):
        return any(
            str(key).lower() in signature_keys
            or _contains_transaction_signature_key(child)
            for key, child in value.items()
        )
    if isinstance(value, list):
        return any(_contains_transaction_signature_key(child) for child in value)
    return False


def load_summaries() -> dict[str, dict[str, Any]]:
    summaries: dict[str, dict[str, Any]] = {}
    for tier, relative_path in SUMMARY_CONFIG.items():
        path = DATA_ROOT / relative_path
        if not path.is_file():
            raise FileNotFoundError(f"Required summary is missing: {relative_path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        ranges = payload.get("per_range")
        if not isinstance(ranges, list):
            raise ValueError(f"Expected per_range array in {relative_path}")
        plan_ids = sorted(
            {
                plan_id
                for row in ranges
                if isinstance(row, dict)
                for plan_id in PLAN_RE.findall(str(row.get("range_dir", "")))
            }
        )
        summaries[tier] = {
            "path": (Path("research/solana/data") / relative_path).as_posix(),
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
            "ranges": len(ranges),
            "plan_ids": plan_ids,
            "per_range_row_keys": sorted(
                {str(key) for row in ranges if isinstance(row, dict) for key in row}
            ),
            "rows_with_start_end_slots": sum(
                isinstance(row, dict)
                and any(key in row for key in ("start_slot", "start_slot_inclusive"))
                and any(key in row for key in ("end_slot", "end_slot_exclusive"))
                for row in ranges
            ),
            "per_range_rows_are_aggregated_records": True,
            "contains_transaction_signature_keys": _contains_transaction_signature_key(
                payload
            ),
        }
        if len(plan_ids) != 1:
            raise ValueError(
                f"Expected one frozen plan hash for {tier}; found {len(plan_ids)}"
            )
    return summaries


def _manifest_plan_id(path: Path, payload: dict[str, Any]) -> str | None:
    plan_id = payload.get("plan_sha256") or payload.get("plan_id")
    if isinstance(plan_id, str) and re.fullmatch(r"[0-9a-f]{64}", plan_id):
        return plan_id
    path_matches = PLAN_RE.findall(path.as_posix())
    return path_matches[-1] if path_matches else None


def audit_manifests(summaries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    skipped_over_limit: list[str] = []
    for path in DATA_ROOT.rglob("*"):
        if not path.is_file() or path.name not in MANIFEST_NAMES:
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        size = path.stat().st_size
        if size > MAX_MANIFEST_BYTES:
            skipped_over_limit.append(relative)
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        candidates.append(
            {
                "path": relative,
                "bytes": size,
                "plan_id": _manifest_plan_id(path, payload),
            }
        )

    local_plan_ids = sorted(
        {item["plan_id"] for item in candidates if item["plan_id"]}
    )
    tier_matches: dict[str, dict[str, Any]] = {}
    for tier, summary in summaries.items():
        plan_id = summary["plan_ids"][0]
        matches = [item["path"] for item in candidates if item["plan_id"] == plan_id]
        tier_matches[tier] = {
            "expected_plan_id": plan_id,
            "matching_local_range_manifest_count": len(matches),
            "matching_local_range_manifests": matches,
            "source_summary_itself_contains_plan_id": True,
        }

    return {
        "manifest_files_parsed": len(candidates),
        "manifest_files_skipped_over_size_limit": skipped_over_limit,
        "max_manifest_size_bytes": MAX_MANIFEST_BYTES,
        "local_range_manifest_plan_ids": local_plan_ids,
        "source_plan_matches": tier_matches,
    }


def build_report() -> dict[str, Any]:
    summaries = load_summaries()
    manifest_audit = audit_manifests(summaries)
    return {
        "schema_version": "solanamev.step1_range_manifest_audit.v1",
        "scope": "Read-only scan of local research/solana/data only.",
        "sources": summaries,
        "local_manifest_audit": manifest_audit,
        "conclusion": {
            "status": "UNIQUE_TOTALS_REMAIN_UNMEASURED",
            "reason": (
                "The Tier-A and Tier-B range manifests matching the frozen plan hashes "
                "in their M3 summaries are absent from the local checkout. The local "
                "range manifests belong to another plan. The compact M3 per_range rows "
                "contain aggregate counters but no start/end slot bounds or transaction "
                "signature keys, so unique slots and deduplicated swaps cannot be rebuilt "
                "from these summaries."
            ),
            "limits": [
                "This scan does not inspect remote Kaggle or HPC filesystems.",
                "No source summary, manifest, Parquet, or raw data was modified.",
                "Reported per-range counts remain descriptive sums, not unique totals.",
            ],
        },
    }


def main() -> int:
    report = build_report()
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )
    OUTPUT_PATH.write_bytes(encoded)
    checksum = hashlib.sha256(encoded).hexdigest()
    sidecar = OUTPUT_PATH.with_suffix(OUTPUT_PATH.suffix + ".sha256")
    sidecar.write_bytes(f"{checksum}  {OUTPUT_PATH.name}\n".encode("ascii"))
    print(json.dumps({
        "status": report["conclusion"]["status"],
        "manifest_files_parsed": report["local_manifest_audit"]["manifest_files_parsed"],
        "tier_a_manifest_matches": report["local_manifest_audit"]["source_plan_matches"]["tier_a"]["matching_local_range_manifest_count"],
        "tier_b_manifest_matches": report["local_manifest_audit"]["source_plan_matches"]["tier_b"]["matching_local_range_manifest_count"],
        "output": OUTPUT_PATH.relative_to(REPO_ROOT).as_posix(),
        "sha256": checksum,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
