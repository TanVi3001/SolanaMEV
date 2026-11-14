#!/usr/bin/env python3
"""Measure decoder outcomes by protocol/product in the available M2 pilot ranges.

The denominator is registered DEX/curve instruction rows in saved pilot
Parquets. It is not the universe of on-chain swaps, DEX programs, or pools.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable


REPO_ROOT = Path(__file__).resolve().parents[3]
OUTCOMES = ("decoded", "unsupported", "failed", "unknown", "out_of_scope")
DEX_COLUMNS = (
    "dataset_role",
    "epoch",
    "range_id",
    "cluster_id",
    "cohort_id",
    "is_buffer",
    "sampling_probability",
    "protocol",
    "product",
    "program_role",
)
REQUIRED_PARQUET_COLUMNS = {
    "protocol",
    "product",
    "program_role",
    "program_id",
    "decode_status",
    "pool",
    "input_mint",
    "output_mint",
    "input_amount_raw",
    "output_amount_raw",
}
MISSINGNESS_COLUMNS = (
    ("pool", "decoded_pool_missing"),
    ("input_mint", "decoded_input_mint_missing"),
    ("output_mint", "decoded_output_mint_missing"),
    ("input_amount_raw", "decoded_input_amount_missing"),
    ("output_amount_raw", "decoded_output_amount_missing"),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sidecar(path: Path, sidecar: Path) -> str:
    if not sidecar.is_file():
        raise FileNotFoundError(f"checksum sidecar missing: {sidecar}")
    expected = sidecar.read_text(encoding="ascii").split()[0].lower()
    actual = sha256_file(path)
    if expected != actual:
        raise ValueError(f"checksum sidecar mismatch: {path}")
    return actual


def _text(value: Any) -> str:
    return "(null)" if value is None or value == "" else str(value)


def _new_counter(context: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    record = {name: context.get(name) for name in DEX_COLUMNS[:7]}
    record.update({
        "protocol": _text(row.get("protocol")),
        "product": _text(row.get("product")),
        "program_role": _text(row.get("program_role")),
        "candidate_instructions": 0,
        "program_ids": set(),
        "decoded_pools": set(),
        **{outcome: 0 for outcome in OUTCOMES},
        **{column: 0 for _, column in MISSINGNESS_COLUMNS},
    })
    return record


def accumulate_candidate(
    counters: dict[tuple[Any, ...], dict[str, Any]],
    context: dict[str, Any],
    row: dict[str, Any],
) -> None:
    status = row.get("decode_status")
    if status not in OUTCOMES:
        raise ValueError(f"unrecognized decode_status: {status!r}")
    key = (
        *(context.get(name) for name in DEX_COLUMNS[:7]),
        _text(row.get("protocol")),
        _text(row.get("product")),
        _text(row.get("program_role")),
    )
    record = counters.setdefault(key, _new_counter(context, row))
    record["candidate_instructions"] += 1
    record[status] += 1
    program_id = row.get("program_id")
    if program_id:
        record["program_ids"].add(str(program_id))
    if status == "decoded":
        pool = row.get("pool")
        if pool:
            record["decoded_pools"].add(str(pool))
        for source_name, output_name in MISSINGNESS_COLUMNS:
            if row.get(source_name) is None or row.get(source_name) == "":
                record[output_name] += 1


def finalize_counters(counters: dict[tuple[Any, ...], dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for key in sorted(counters, key=lambda item: tuple(str(value) for value in item)):
        record = counters[key]
        candidate_count = record["candidate_instructions"]
        row = {name: record[name] for name in DEX_COLUMNS}
        row.update({
            "program_ids_observed": len(record["program_ids"]),
            "candidate_instructions": candidate_count,
            **{outcome: record[outcome] for outcome in OUTCOMES},
            "decoded_candidate_percent": round(record["decoded"] * 100 / candidate_count, 6)
            if candidate_count
            else 0.0,
            "decoded_distinct_pools": len(record["decoded_pools"]),
            **{column: record[column] for _, column in MISSINGNESS_COLUMNS},
            "decode_outcomes_reconcile": sum(record[outcome] for outcome in OUTCOMES) == candidate_count,
        })
        if not row["decode_outcomes_reconcile"]:
            raise ValueError(f"decode outcomes do not reconcile for {key}")
        result.append(row)
    return result


def summarize_role_product(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counters: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = (row["dataset_role"], row["protocol"], row["product"], row["program_role"])
        summary = counters.setdefault(key, {
            "dataset_role": row["dataset_role"],
            "protocol": row["protocol"],
            "product": row["product"],
            "program_role": row["program_role"],
            "ranges": set(),
            "candidate_instructions": 0,
            **{outcome: 0 for outcome in OUTCOMES},
            **{column: 0 for _, column in MISSINGNESS_COLUMNS},
        })
        summary["ranges"].add(row["range_id"])
        summary["candidate_instructions"] += int(row["candidate_instructions"])
        for outcome in OUTCOMES:
            summary[outcome] += int(row[outcome])
        for _, column in MISSINGNESS_COLUMNS:
            summary[column] += int(row[column])

    result: list[dict[str, Any]] = []
    for key in sorted(counters):
        summary = counters[key]
        candidates = summary["candidate_instructions"]
        row = {
            **{name: summary[name] for name in ("dataset_role", "protocol", "product", "program_role")},
            "range_count": len(summary["ranges"]),
            "candidate_instructions": candidates,
            **{outcome: summary[outcome] for outcome in OUTCOMES},
            "decoded_candidate_percent": round(summary["decoded"] * 100 / candidates, 6) if candidates else 0.0,
            **{column: summary[column] for _, column in MISSINGNESS_COLUMNS},
            "decode_outcomes_reconcile": sum(summary[outcome] for outcome in OUTCOMES) == candidates,
        }
        if not row["decode_outcomes_reconcile"]:
            raise ValueError(f"role/product decode outcomes do not reconcile: {key}")
        result.append(row)
    return result


def read_range_csv(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    indexed: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        key = (row["dataset_role"], row["range_id"])
        if key in indexed:
            raise ValueError(f"duplicate quality range row: {key}")
        indexed[key] = row
    return indexed


def _repo_path(repo_root: Path, relative_path: str) -> Path:
    path = (repo_root / relative_path).resolve()
    if not path.is_relative_to(repo_root.resolve()):
        raise ValueError(f"QC artifact path escapes repository: {relative_path}")
    return path


def _swap_check(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    matches = [item for item in records if item.get("path", "").endswith("/swaps.parquet")]
    if len(matches) != 1:
        raise ValueError(f"expected one swaps.parquet check, found {len(matches)}")
    item = matches[0]
    if not item.get("sha256_match", False) or not item.get("bytes_match", False) or not item.get("row_count_match", False):
        raise ValueError(f"QC report does not verify swaps Parquet: {item.get('path')}")
    return item


def collect_range_specs(
    qc_report_path: Path,
    range_csv_path: Path,
    repo_root: Path = REPO_ROOT,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    qc_sha = verify_sidecar(qc_report_path, qc_report_path.with_suffix(".sha256"))
    range_sha = verify_sidecar(range_csv_path, Path(str(range_csv_path) + ".sha256"))
    report = json.loads(qc_report_path.read_text(encoding="utf-8-sig"))
    semantic_report = {key: value for key, value in report.items() if key != "generated_at_utc"}
    semantic_hash = hashlib.sha256(
        json.dumps(semantic_report, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    quality_rows = read_range_csv(range_csv_path)
    specs: list[dict[str, Any]] = []

    m201 = report["m2_01_bounded_pilot_qc"]
    q201 = m201["quality_row"]
    specs.append({
        "dataset_role": q201["dataset_role"],
        "epoch": int(q201["epoch"]),
        "range_id": q201["range_id"],
        "cluster_id": q201.get("cluster_id") or "",
        "cohort_id": q201.get("cohort_id") or "",
        "is_buffer": False,
        "sampling_probability": q201.get("sampling_probability"),
        "expected_candidates": int(q201["registered_pool_or_curve_candidates"]),
        "parquet_check": _swap_check(m201["parquet_checks"]),
    })

    m201_boundary = report["m2_01_boundary_pilot_qc"]
    q201_boundary = m201_boundary["quality_row"]
    specs.append({
        "dataset_role": q201_boundary["dataset_role"],
        "epoch": int(q201_boundary["epoch"]),
        "range_id": q201_boundary["range_id"],
        "cluster_id": q201_boundary.get("cluster_id") or "",
        "cohort_id": q201_boundary.get("cohort_id") or "",
        "is_buffer": False,
        "sampling_probability": q201_boundary.get("sampling_probability"),
        "expected_candidates": int(q201_boundary["registered_pool_or_curve_candidates"]),
        "parquet_check": _swap_check(m201_boundary["runs"][0]["parquet_checks"]),
    })

    for item in report["m2_02_tier_b_pilot_qc"]["ranges"]:
        quality = item["quality"]
        specs.append({
            "dataset_role": quality["dataset_role"],
            "epoch": int(item["epoch"]),
            "range_id": item["range_id"],
            "cluster_id": item.get("cluster_id") or "",
            "cohort_id": quality.get("cohort_id") or "",
            "is_buffer": bool(item["is_buffer"]),
            "sampling_probability": quality.get("sampling_probability"),
            "expected_candidates": int(quality["registered_pool_or_curve_candidates"]),
            "parquet_check": _swap_check(item["source_artifacts"]["parquet_checks"]),
        })

    if len(specs) != 14:
        raise ValueError(f"expected 14 bounded M2 ranges (2 Tier-A pilots + 12 Tier-B), found {len(specs)}")
    for spec in specs:
        key = (spec["dataset_role"], spec["range_id"])
        quality_row = quality_rows.get(key)
        if quality_row is None:
            raise ValueError(f"quality-by-range CSV does not contain {key}")
        if int(quality_row["registered_pool_or_curve_candidates"]) != spec["expected_candidates"]:
            raise ValueError(f"QC JSON/CSV candidate count mismatch for {key}")
        spec["quality_row"] = quality_row
        spec["parquet_path"] = _repo_path(repo_root, spec["parquet_check"]["path"])
    return specs, {
        "qc_report_sha256": qc_sha,
        "qc_report_semantic_sha256_without_generated_at_utc": semantic_hash,
        "quality_by_range_sha256": range_sha,
        "quality_by_range_rows": len(quality_rows),
    }


def scan_specs(specs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:  # pragma: no cover - exercised by the container runtime
        raise RuntimeError("pyarrow is required to scan swaps Parquets; use the pinned SolMEV SIF") from exc

    counters: dict[tuple[Any, ...], dict[str, Any]] = {}
    file_checks: list[dict[str, Any]] = []
    for spec in specs:
        path = spec["parquet_path"]
        check = spec["parquet_check"]
        actual_hash = sha256_file(path)
        actual_bytes = path.stat().st_size
        if actual_hash != check.get("actual_sha256") or actual_bytes != int(check.get("bytes", -1)):
            raise ValueError(f"swaps Parquet hash/size changed since QC: {path}")
        parquet = pq.ParquetFile(path)
        missing_columns = REQUIRED_PARQUET_COLUMNS - set(parquet.schema_arrow.names)
        if missing_columns:
            raise ValueError(f"swaps Parquet missing columns {sorted(missing_columns)}: {path}")
        if parquet.metadata.num_rows != int(check.get("actual_rows", -1)):
            raise ValueError(f"swaps Parquet metadata row count changed: {path}")

        context = {name: spec[name] for name in DEX_COLUMNS[:7]}
        scanned_rows = 0
        for batch in parquet.iter_batches(columns=sorted(REQUIRED_PARQUET_COLUMNS), batch_size=65536):
            records = batch.to_pylist()
            scanned_rows += len(records)
            for row in records:
                accumulate_candidate(counters, context, row)
        if scanned_rows != spec["expected_candidates"]:
            raise ValueError(
                f"candidate Parquet rows {scanned_rows} != QC candidates {spec['expected_candidates']} "
                f"for {spec['dataset_role']} / {spec['range_id']}"
            )
        file_checks.append({
            "dataset_role": spec["dataset_role"],
            "epoch": spec["epoch"],
            "range_id": spec["range_id"],
            "cluster_id": spec["cluster_id"],
            "cohort_id": spec["cohort_id"],
            "is_buffer": spec["is_buffer"],
            "path": check["path"],
            "sha256": actual_hash,
            "bytes": actual_bytes,
            "parquet_metadata_rows": parquet.metadata.num_rows,
            "registered_candidate_rows_scanned": scanned_rows,
            "qc_candidate_rows": spec["expected_candidates"],
            "row_count_matches_qc": scanned_rows == spec["expected_candidates"],
        })

    rows = finalize_counters(counters)
    for row in rows:
        spec_key = (row["dataset_role"], row["range_id"])
        spec = next(item for item in specs if (item["dataset_role"], item["range_id"]) == spec_key)
        grouped = sum(row[outcome] for outcome in OUTCOMES)
        if not row["decode_outcomes_reconcile"] or grouped != row["candidate_instructions"]:
            raise ValueError(f"decode outcome counts fail reconciliation for {spec_key}")
    return rows, file_checks


def render_markdown(rows: list[dict[str, Any]], source_hash: str, range_count: int) -> str:
    columns = (
        ("Dataset role", "dataset_role"),
        ("Epoch / range", "epoch_range"),
        ("DEX / product", "product"),
        ("Program role", "program_role"),
        ("Candidate instructions", "candidate_instructions"),
        ("Decoded", "decoded"),
        ("Unsupported / failed / unknown / out-of-scope", "decode_outcomes"),
        ("Decoded / candidates (%)", "decoded_candidate_percent"),
        ("Decoded rows missing pool / input mint / output mint", "missingness"),
        ("Programs / decoded pools observed", "observed_assets"),
    )
    lines = [
        "# M2-06 DEX decoder coverage by observed pilot range",
        "",
        f"Pilot-only scan of registered DEX/curve instruction rows in {range_count} M2 ranges. Source range manifest SHA-256: `{source_hash}`.",
        "",
        "## Decoder outcome summary by dataset role, protocol, and product",
        "",
        "| Dataset role | Protocol | Product | Program role | Ranges | Candidate instructions | Decoded | Unsupported | Failed | Unknown | Out of scope | Decoded / candidates (%) |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in summarize_role_product(rows):
        values = [
            row["dataset_role"], row["protocol"], row["product"], row["program_role"],
            f"{row['range_count']:,}", f"{row['candidate_instructions']:,}", f"{row['decoded']:,}",
            f"{row['unsupported']:,}", f"{row['failed']:,}", f"{row['unknown']:,}",
            f"{row['out_of_scope']:,}", f"{row['decoded_candidate_percent']:.6f}",
        ]
        lines.append("| " + " | ".join(str(value).replace("|", "\\|") for value in values) + " |")
    lines.extend([
        "",
        "## Detail by epoch and slot range",
        "",
        "| " + " | ".join(name for name, _ in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ])
    for row in rows:
        values = []
        for _, key in columns:
            if key == "epoch_range":
                value = f"{row['epoch']} / {row['range_id']}"
            elif key == "decode_outcomes":
                value = f"{row['unsupported']:,} / {row['failed']:,} / {row['unknown']:,} / {row['out_of_scope']:,}"
            elif key == "missingness":
                value = (
                    f"{row['decoded_pool_missing']:,} / {row['decoded_input_mint_missing']:,} / "
                    f"{row['decoded_output_mint_missing']:,}"
                )
            elif key == "observed_assets":
                value = f"{row['program_ids_observed']:,} / {row['decoded_distinct_pools']:,}"
            else:
                value = row[key]
                if isinstance(value, int):
                    value = f"{value:,}"
            values.append(str(value).replace("|", "\\|"))
        lines.append("| " + " | ".join(values) + " |")
    lines.extend([
        "",
        "Decode yield is decoded registered instruction candidates divided by all registered candidate instructions in these saved ranges. It is not a share of all Solana swaps or the DEX/pool universe. The boundary buffers are displayed separately and must not be included in the Tier-B sample denominator.",
        "",
        "The pool denominator is incomplete, so these rows do not establish protocol-wide or network-wide DEX coverage. Unsupported, failed, unknown, and out-of-scope rows remain distinct. Public RPC spot checks are not a Dune comparison; the account has no Dune query export.",
        "",
    ])
    return "\n".join(lines)


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)


def write_outputs(output_dir: Path, rows: list[dict[str, Any]], report: dict[str, Any], range_count: int) -> dict[str, dict[str, Any]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_fields = [
        *DEX_COLUMNS,
        "program_ids_observed",
        "candidate_instructions",
        *OUTCOMES,
        "decoded_candidate_percent",
        "decoded_distinct_pools",
        *(column for _, column in MISSINGNESS_COLUMNS),
        "decode_outcomes_reconcile",
    ]
    csv_path = output_dir / "m2-06-dex-decode-by-range.csv"
    csv_temp = output_dir / (csv_path.name + ".tmp")
    with csv_temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=csv_fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(csv_temp, csv_path)

    markdown_path = output_dir / "m2-06-dex-decode-by-range.md"
    atomic_write(markdown_path, render_markdown(rows, report["source_quality_by_range_sha256"], range_count).encode("utf-8"))
    json_path = output_dir / "m2-06-dex-decode-by-range.json"
    atomic_write(json_path, (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
    outputs: dict[str, dict[str, Any]] = {}
    for path in (csv_path, markdown_path, json_path):
        digest = sha256_file(path)
        sidecar = path.with_suffix(path.suffix + ".sha256")
        atomic_write(sidecar, f"{digest}  {path.name}\n".encode("ascii"))
        outputs[path.name] = {"sha256": digest, "bytes": path.stat().st_size}
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qc-report", type=Path, required=True)
    parser.add_argument("--quality-by-range", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    qc_path = args.qc_report.resolve()
    range_path = args.quality_by_range.resolve()
    specs, source_checks = collect_range_specs(qc_path, range_path)
    rows, parquet_checks = scan_specs(specs)
    total_candidates = sum(int(item["expected_candidates"]) for item in specs)
    observed_candidates = sum(int(row["candidate_instructions"]) for row in rows)
    if total_candidates != observed_candidates:
        raise ValueError(f"aggregate candidate count mismatch: QC {total_candidates} != scan {observed_candidates}")
    report = {
        "schema_version": "solanamev.m2_06.dex_decode_by_range.v1",
        "assessment": "bounded_m2_pilot_decoder_yield_only_full_dex_pool_universe_pending",
        "source_quality_by_range_sha256": source_checks["quality_by_range_sha256"],
        "source_qc_report_semantic_sha256_without_generated_at_utc": source_checks[
            "qc_report_semantic_sha256_without_generated_at_utc"
        ],
        "source_quality_by_range_rows": source_checks["quality_by_range_rows"],
        "scope": {
            "m2_01_bounded_tier_a_ranges": 2,
            "m2_02_tier_b_sample_ranges": sum(not item["is_buffer"] for item in specs if item["dataset_role"].startswith("M2-02")),
            "m2_02_tier_b_boundary_buffer_ranges": sum(item["is_buffer"] for item in specs),
            "ranges_scanned": len(specs),
            "registered_candidate_instructions_scanned": observed_candidates,
            "counts_are_unweighted": True,
            "buffers_excluded_from_tier_b_sample_denominator": True,
        },
        "limitations": [
            "The denominator is registered DEX/curve candidate instructions in the saved bounded ranges, not all swaps or all DEX instructions on Solana.",
            "No complete DEX program or pool universe is available; observed program and decoded-pool counts are not coverage percentages.",
            "Boundary buffers are reported separately and are not part of the Tier-B sample denominator.",
            "Full Tier-A and full 40-epoch Tier-B Parquets remain absent; the two M2-01 ranges are bounded pilots only.",
            "Dune is view-only with no query export; public RPC spot checks are not reported as a Dune comparison.",
        ],
        "source_parquet_checks": parquet_checks,
        "by_dataset_role_protocol_product": summarize_role_product(rows),
        "rows": rows,
    }
    outputs = write_outputs(args.output_dir.resolve(), rows, report, len(specs))
    print(json.dumps({
        "status": "PASS",
        "ranges_scanned": len(specs),
        "group_rows": len(rows),
        "registered_candidate_instructions_scanned": observed_candidates,
        "outputs": outputs,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
