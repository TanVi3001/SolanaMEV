"""Read-only local inventory for the Step-2 closure handoff.

This audits filenames, byte sizes, compact summary JSON/CSV, and Parquet
footers only. It never reads CAR payloads, Parquet row groups, or network data.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[5]
DATA = ROOT / "research" / "solana" / "data"
AUDIT_ROOTS = (
    "raw", "derived", "analysis", "real_hpc_tierb_bam",
    "real_kaggle_nb2_v6", "step245_real_out",
)
NAME_MARKERS = re.compile(r"price|oracle|twap|launch|pump|sniper|first.?slot|casebook|candidate|hourly|panel|swap", re.I)
PRICE_FIELD = re.compile(r"price|usd|oracle|twap|quote", re.I)
LAUNCH_FIELD = re.compile(r"launch|create|init|pump|first.?slot", re.I)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compact_file_record(repo: Path, path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {"path": path.relative_to(repo).as_posix(), "size_bytes": stat.st_size, "sha256": sha256(path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pyarrow-runtime", type=Path, help="optional local directory containing pyarrow for metadata-only Parquet checks")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.pyarrow_runtime:
        sys.path.insert(0, str(args.pyarrow_runtime.resolve()))

    inventories: dict[str, Any] = {}
    parquet_paths: list[Path] = []
    filename_matches: list[str] = []
    for name in AUDIT_ROOTS:
        base = DATA / name
        files = [path for path in base.rglob("*") if path.is_file()] if base.exists() else []
        inventories[name] = {
            "exists": base.exists(),
            "file_count": len(files),
            "total_bytes": sum(path.stat().st_size for path in files),
        }
        for path in files:
            if path.suffix.lower() == ".parquet":
                parquet_paths.append(path)
            if NAME_MARKERS.search(path.name):
                filename_matches.append(path.relative_to(ROOT).as_posix())

    parquet_result: dict[str, Any] = {
        "metadata_only": True,
        "files_seen": len(parquet_paths),
        "readable_files": 0,
        "error_files": [],
        "total_rows_from_footers": 0,
        "schema_fields_union": [],
        "price_like_fields": [],
        "launch_like_fields": [],
        "swap_schema_examples": [],
    }
    try:
        import pyarrow.parquet as pq
    except Exception as exc:  # pragma: no cover - environment-dependent fallback
        parquet_result["status"] = "PYARROW_UNAVAILABLE"
        parquet_result["import_error_type"] = type(exc).__name__
    else:
        all_fields: set[str] = set()
        for path in sorted(parquet_paths):
            try:
                metadata = pq.read_metadata(path)
                fields = sorted(metadata.schema.to_arrow_schema().names)
                parquet_result["readable_files"] += 1
                parquet_result["total_rows_from_footers"] += int(metadata.num_rows)
                all_fields.update(fields)
                if path.name == "swaps.parquet" and len(parquet_result["swap_schema_examples"]) < 8:
                    parquet_result["swap_schema_examples"].append({"path": path.relative_to(ROOT).as_posix(), "fields": fields})
            except Exception as exc:
                parquet_result["error_files"].append({"path": path.relative_to(ROOT).as_posix(), "size_bytes": path.stat().st_size, "error_type": type(exc).__name__})
        parquet_result["schema_fields_union"] = sorted(all_fields)
        parquet_result["price_like_fields"] = sorted(field for field in all_fields if PRICE_FIELD.search(field))
        parquet_result["launch_like_fields"] = sorted(field for field in all_fields if LAUNCH_FIELD.search(field))
        parquet_result["status"] = "FOOTERS_AUDITED"

    compact_paths = (
        "real_hpc_tierb_bam/m3-batch-summary.json",
        "real_hpc_tierb_bam/tierb_bam_m3_batch_summary.json",
        "step245_real_out/step2_e1_closure.json",
        "step245_real_out/step4_causal_closure.json",
        "real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json",
        "real_kaggle_nb2_v6/m3_m6_out/m3_04_05_validation_report.json",
        "real_hpc_tierb_bam/paper_csv/dose_slot.csv",
    )
    compact_inputs: list[dict[str, Any]] = []
    for rel in compact_paths:
        path = DATA / rel
        if not path.exists():
            compact_inputs.append({"path": (Path("research/solana/data") / rel).as_posix(), "exists": False})
            continue
        record = compact_file_record(ROOT, path)
        if path.suffix == ".json":
            obj = json.loads(path.read_text(encoding="utf-8"))
            if rel.endswith("m3-batch-summary.json"):
                ranges = obj.get("per_range", [])
                record["summary"] = {
                    "ranges_processed": obj.get("ranges_processed"),
                    "total_swap_events": obj.get("total_swap_events"),
                    "total_w4_candidates": obj.get("total_w4_candidates"),
                    "per_range_count": len(ranges),
                    "per_range_first_keys": sorted(ranges[0]) if ranges else [],
                    "contains_casebook_rows": any("case" in key.lower() or "candidate_rows" in key.lower() for row in ranges[:1] for key in row),
                }
            elif rel.endswith("step2_e1_closure.json"):
                record["summary"] = {"tierb_w8_dedup_cases": obj.get("tierb_w8_dedup_cases"), "keys_present": sorted(obj)}
            elif rel.endswith("step4_causal_closure.json"):
                record["summary"] = {"hourly_panel_rows": obj.get("hourly_panel_rows"), "retained_hourly_panel_rows": False}
            elif rel.endswith("m3_e1_breakdown.json"):
                paper = obj.get("paper_keys", {})
                record["summary"] = {key: paper.get(key) for key in ("e1_ours_loss", "e1_heim_n", "e1_imc_n", "e1_union_n", "e1_snipe_first")}
            elif rel.endswith("m3_04_05_validation_report.json"):
                record["summary"] = {
                    "m3_04": obj.get("task_acceptance", {}).get("m3_04"),
                    "m3_05": obj.get("task_acceptance", {}).get("m3_05"),
                    "independent_second_annotator_labels_nonempty": obj.get("m3_04_acceptance_basis", {}).get("independent_second_annotator_labels_nonempty"),
                    "adjudicated_labels_nonempty": obj.get("m3_04_acceptance_basis", {}).get("adjudicated_labels_nonempty"),
                    "pass1_n": obj.get("inputs", {}).get("pass1_n"),
                    "pass2_n": obj.get("inputs", {}).get("pass2_n"),
                }
        elif path.suffix == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            values = [row.get("snipe_first_slot_pct") for row in rows]
            record["summary"] = {
                "rows": len(rows),
                "slot_ms": [row.get("slot_ms") for row in rows],
                "snipe_first_slot_pct": values,
                "all_zero": bool(values) and all(value in ("0", "0.0", "0.00") for value in values),
            }
        compact_inputs.append(record)

    duplicate_summary = None
    first = DATA / "real_hpc_tierb_bam/m3-batch-summary.json"
    second = DATA / "real_hpc_tierb_bam/tierb_bam_m3_batch_summary.json"
    if first.exists() and second.exists():
        duplicate_summary = {"same_size": first.stat().st_size == second.stat().st_size, "same_sha256": sha256(first) == sha256(second)}

    output = {
        "schema_version": "solanamev.step2_local_source_audit.v1",
        "scope": "local read-only metadata and compact summary audit; no data ingest, row-group scan, RPC, CAR, HPC job, or write to research inputs",
        "directory_inventory": inventories,
        "filename_matches": sorted(filename_matches)[:200],
        "parquet_footer_audit": parquet_result,
        "compact_inputs": compact_inputs,
        "duplicate_batch_summary_check": duplicate_summary,
        "findings": {
            "sourced_historical_usd_series_in_local_parquet": bool(parquet_result.get("price_like_fields")),
            "launchpad_or_first_slot_fields_in_local_parquet": bool(parquet_result.get("launch_like_fields")),
            "per_range_summary_contains_case_rows": any(
                item.get("summary", {}).get("contains_casebook_rows") for item in compact_inputs if item.get("path", "").endswith("m3-batch-summary.json")
            ),
            "status": "AUDIT_COMPLETE_WITH_INPUT_GAPS",
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(output, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if args.output.exists() and args.output.read_bytes() != payload:
        raise FileExistsError(f"refusing to overwrite differing source audit: {args.output}")
    if not args.output.exists():
        temporary = args.output.with_name(args.output.name + ".tmp")
        temporary.write_bytes(payload)
        os.replace(temporary, args.output)
    print(json.dumps({"status": output["findings"]["status"], "parquet_files": parquet_result["files_seen"], "readable": parquet_result["readable_files"], "rows_from_footers": parquet_result["total_rows_from_footers"], "output": args.output.as_posix()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
