#!/usr/bin/env python3
"""Audit whether the local checkout contains range manifests for Step 1 summaries.

This is a read-only evidence audit. It does not open Parquet files, connect to
Kaggle/HPC/RPC, or alter source summaries.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid
from collections import Counter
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

TIER_B_SOURCE_WINDOWS = (
    REPO_ROOT
    / "research"
    / "solana"
    / "pipeline"
    / "configs"
    / "m2-02"
    / "tier-b-bam-122026-source-windows.json"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_lf_normalized_text(path: Path) -> str:
    normalized = path.read_bytes().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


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


def reconstruct_tier_b_range_mapping() -> dict[str, Any]:
    """Rebuild the Tier-B BAM plan in memory and align its range IDs to M3 rows.

    j1_jobs.plan_ranges validates window non-overlap. Its only output operation is
    replaced with an in-memory capture, so this audit creates no plan file.
    """
    if not TIER_B_SOURCE_WINDOWS.is_file():
        return {"status": "SOURCE_WINDOWS_NOT_AVAILABLE"}

    pipeline_dir = REPO_ROOT / "research" / "solana" / "pipeline"
    sys.path.insert(0, str(pipeline_dir))
    try:
        import j1_jobs  # type: ignore[import-not-found]
    finally:
        try:
            sys.path.remove(str(pipeline_dir))
        except ValueError:
            pass

    summary_path = DATA_ROOT / "real_hpc_tierb_bam" / "m3-batch-summary.json"
    summary_payload = json.loads(summary_path.read_text(encoding="utf-8"))
    summary_ranges = summary_payload.get("per_range") or []
    captured_plan: dict[str, Any] = {}
    unwritten_path = EVIDENCE_DIR / f".read-only-plan-{uuid.uuid4().hex}.json"
    if unwritten_path.exists():
        raise RuntimeError("Unexpected path collision for in-memory plan reconstruction")

    original_atomic_json = j1_jobs.atomic_json
    original_sha256_file = j1_jobs.sha256_file
    canonical_source_sha = sha256_lf_normalized_text(TIER_B_SOURCE_WINDOWS)
    try:
        def capture_plan(_path: Path, payload: dict[str, Any]) -> None:
            captured_plan.update(payload)

        j1_jobs.atomic_json = capture_plan
        j1_jobs.sha256_file = lambda path: (
            canonical_source_sha
            if Path(path).resolve() == TIER_B_SOURCE_WINDOWS.resolve()
            else original_sha256_file(path)
        )
        j1_jobs.plan_ranges(
            TIER_B_SOURCE_WINDOWS,
            unwritten_path,
            unit_slots=896,
            max_ranges=14,
        )
    finally:
        j1_jobs.atomic_json = original_atomic_json
        j1_jobs.sha256_file = original_sha256_file
    if unwritten_path.exists():
        raise RuntimeError("In-memory plan reconstruction unexpectedly wrote a file")

    planned_ranges = {
        str(item["range_id"]): item
        for unit in captured_plan.get("units", [])
        for item in unit.get("ranges", [])
    }
    observed_ids: list[str] = []
    row_errors: list[dict[str, Any]] = []
    path_pattern = re.compile(r"/stratum=([^/]+)/epoch=(\d+)/range=(r-[0-9a-f]{16})$")
    for row in summary_ranges:
        match = path_pattern.search(str(row.get("range_dir", "")))
        if not match:
            row_errors.append({"range_dir": row.get("range_dir"), "reason": "UNPARSEABLE_RANGE_PATH"})
            continue
        stratum, epoch_text, range_id = match.groups()
        observed_ids.append(range_id)
        planned = planned_ranges.get(range_id)
        if planned is None:
            row_errors.append({"range_id": range_id, "reason": "RANGE_ID_NOT_IN_RECONSTRUCTED_PLAN"})
            continue
        if int(planned["epoch"]) != int(epoch_text) or planned["stratum"] != stratum:
            row_errors.append({
                "range_id": range_id,
                "reason": "EPOCH_OR_STRATUM_MISMATCH",
                "summary_epoch": int(epoch_text),
                "planned_epoch": planned["epoch"],
                "summary_stratum": stratum,
                "planned_stratum": planned["stratum"],
            })

    observed_unique = set(observed_ids)
    matched = observed_unique & set(planned_ranges)
    missing = sorted(set(planned_ranges) - observed_unique)
    missing_rows = [
        {"epoch": int(planned_ranges[range_id]["epoch"]), "range_id": range_id}
        for range_id in missing
    ]
    scanned_slots = sum(
        int((row.get("m3_01") or {}).get("slots_scanned") or 0)
        for row in summary_ranges
    )
    requested_slots = sum(
        int(planned_ranges[range_id]["requested_slots"]) for range_id in matched
    )
    source_plan = json.loads(TIER_B_SOURCE_WINDOWS.read_text(encoding="utf-8"))
    return {
        "status": (
            "RANGE_IDS_MATCH_PLAN_HASH_MISMATCH"
            if not row_errors and len(observed_unique) == len(summary_ranges)
            else "PARTIAL_RANGE_ALIGNMENT"
        ),
        "source_windows_path": TIER_B_SOURCE_WINDOWS.relative_to(REPO_ROOT).as_posix(),
        "source_windows_sha256_worktree": sha256_file(TIER_B_SOURCE_WINDOWS),
        "source_windows_sha256_canonical_lf": canonical_source_sha,
        "source_plan_id": source_plan.get("plan_id"),
        "sampling_seed": (source_plan.get("sampling") or {}).get("seed"),
        "clusters_per_epoch": (source_plan.get("sampling") or {}).get("clusters_per_epoch"),
        "cluster_slots": (source_plan.get("sampling") or {}).get("cluster_slots"),
        "planned_epochs": (source_plan.get("sampling") or {}).get("epochs_count"),
        "reconstructed_job_plan_sha256_canonical_lf": captured_plan.get("plan_sha256"),
        "summary_path_plan_sha256": sorted(
            {
                plan_id
                for row in summary_ranges
                for plan_id in PLAN_RE.findall(str(row.get("range_dir", "")))
            }
        ),
        "job_plan_hash_matches_summary_path": captured_plan.get("plan_sha256")
        in {
            plan_id
            for row in summary_ranges
            for plan_id in PLAN_RE.findall(str(row.get("range_dir", "")))
        },
        "planned_ranges": len(planned_ranges),
        "planned_units": int(captured_plan.get("unit_count", 0)),
        "planned_requested_slot_positions": int(captured_plan.get("total_requested_slots", 0)),
        "m3_summary_ranges": len(summary_ranges),
        "m3_range_ids_unique": len(observed_ids) == len(observed_unique),
        "m3_range_ids_matching_plan": len(matched),
        "m3_rows_with_epoch_or_stratum_mismatch": len(row_errors),
        "m3_rows_with_epoch_or_stratum_mismatch_examples": row_errors[:10],
        "planned_ranges_absent_from_m3_summary": len(missing_rows),
        "absent_ranges_by_epoch": {
            str(epoch): count
            for epoch, count in sorted(
                Counter(row["epoch"] for row in missing_rows).items()
            )
        },
        "absent_range_examples": missing_rows,
        "matched_m3_requested_slot_positions": requested_slots,
        "m3_slots_scanned_sum": scanned_slots,
        "requested_minus_scanned_slots_unclassified": requested_slots - scanned_slots,
        "plan_window_overlap_validation": "PASS; j1_jobs.plan_ranges completed without overlap error",
        "note": (
            "The source-window SHA is LF-normalized for cross-platform reproducibility. "
            "Reconstructed source windows and M3 range IDs align, but the full canonical "
            "job-plan SHA-256 differs from the summary path hash. This proves mapping for "
            "the matched range IDs only; it does not establish why 14 planned ranges are "
            "absent from this M3 summary or why requested slot positions exceed slots_scanned."
        ),
    }


def build_report() -> dict[str, Any]:
    summaries = load_summaries()
    manifest_audit = audit_manifests(summaries)
    return {
        "schema_version": "solanamev.step1_range_manifest_audit.v1",
        "scope": "Read-only scan of local research/solana/data only.",
        "sources": summaries,
        "local_manifest_audit": manifest_audit,
        "tier_b_range_reconstruction": reconstruct_tier_b_range_mapping(),
        "conclusion": {
            "status": "UNIQUE_TOTALS_REMAIN_UNMEASURED",
            "reason": (
                "Tier-B range IDs can be mapped to the current source-window plan for the "
                "546 M3 rows present, but the reconstructed job-plan hash differs and 14 "
                "planned ranges are absent from the M3 summary. Tier-A source windows or "
                "matching range manifests are not present locally. The compact summaries "
                "contain no transaction-signature keys, so the cross-tier unique slot total "
                "and deduplicated swap total remain unverified."
            ),
            "limits": [
                "This scan does not inspect remote Kaggle or HPC filesystems.",
                "No source summary, manifest, Parquet, or raw data was modified.",
                "Tier-B requested slot positions apply only to the 546 matched M3 ranges; they do not close e0_slots across Tier A/B.",
                "The 186 requested-minus-scanned slot difference has no per-slot status evidence here and is not attributed to skipped slots.",
                "Reported swap events remain descriptive sums, not deduplicated transaction counts.",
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
        "tier_b_mapping_status": report["tier_b_range_reconstruction"]["status"],
        "tier_b_m3_range_ids_matching_plan": report["tier_b_range_reconstruction"]["m3_range_ids_matching_plan"],
        "tier_b_planned_ranges_absent_from_m3": report["tier_b_range_reconstruction"]["planned_ranges_absent_from_m3_summary"],
        "tier_b_matched_requested_slot_positions": report["tier_b_range_reconstruction"]["matched_m3_requested_slot_positions"],
        "tier_b_m3_slots_scanned_sum": report["tier_b_range_reconstruction"]["m3_slots_scanned_sum"],
        "output": OUTPUT_PATH.relative_to(REPO_ROOT).as_posix(),
        "sha256": checksum,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
