#!/usr/bin/env python3
"""Build a descriptive Table 2 from the M2-06 epoch/range QC manifest.

The table summarizes only the data represented in its input manifest. It is
not an estimate of network coverage or a replacement for missing full Tier-A/B
data or a Dune export.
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


PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PROJECT_ROOT.parents[1]
GROUP_ORDER = (
    "M1-03 pilot baseline (not M2 Tier A/B)",
    "M2-01 Alpenglow bounded pilot (not full-epoch Tier A)",
    "M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window)",
    "M2-02 Tier-B sampled pilot",
    "M2-02 Tier-B boundary buffer pilot",
)
COUNT_FIELDS = (
    "requested_slots",
    "processed_slots",
    "present_blocks",
    "skipped_slots",
    "fetch_errors",
    "transactions",
    "instructions",
    "registered_pool_or_curve_candidates",
    "decoded_swaps",
    "unsupported",
    "failed",
    "unknown",
    "out_of_scope",
    "parse_or_qc_errors",
    "duplicate_signatures",
    "parquet_files_verified",
    "external_rpc_samples_passed",
)
REQUIRED_FIELDS = {"dataset_role", *COUNT_FIELDS, "slot_index_matches", "dune_comparison"}
DECODE_OUTCOME_FIELDS = ("decoded_swaps", "unsupported", "failed", "unknown", "out_of_scope")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_count(row: dict[str, str], field: str) -> int:
    value = row.get(field, "")
    count = int(value or 0)
    if count < 0:
        raise ValueError(f"negative QC count in {field}: {count}")
    return count


def load_decoder_provenance(qc_report_path: Path) -> tuple[dict[str, str], dict[str, Any], str]:
    sidecar_path = qc_report_path.with_suffix(".sha256")
    if not sidecar_path.is_file():
        raise FileNotFoundError(f"M2-06 QC JSON checksum sidecar missing: {sidecar_path}")
    expected_report_hash = sidecar_path.read_text(encoding="ascii").split()[0]
    actual_report_hash = sha256_file(qc_report_path)
    if expected_report_hash != actual_report_hash:
        raise ValueError(f"M2-06 QC JSON checksum mismatch: {qc_report_path}")
    report = json.loads(qc_report_path.read_text(encoding="utf-8-sig"))
    semantic_report = {key: value for key, value in report.items() if key != "generated_at_utc"}
    semantic_hash = hashlib.sha256(
        json.dumps(semantic_report, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    m1_entries = report["verification"]["m1_pilot"]["evidence_files"]
    m1_manifest = next(item for item in m1_entries if item["path"].endswith("/manifest.json"))
    m201_manifest = report["m2_01_bounded_pilot_qc"]["manifest"]
    m201_boundary_manifest = report["m2_01_boundary_pilot_qc"]["manifest"]
    m202_ranges = report["m2_02_tier_b_pilot_qc"]["ranges"]
    m202_sample_manifests = [item["source_artifacts"]["run_manifest"] for item in m202_ranges if not item["is_buffer"]]
    m202_buffer_manifests = [item["source_artifacts"]["run_manifest"] for item in m202_ranges if item["is_buffer"]]

    def inspect(records: list[dict[str, Any]]) -> dict[str, Any]:
        manifests = []
        for record in records:
            relative = record["path"]
            path = (REPO_ROOT / relative).resolve()
            if not path.is_file():
                raise FileNotFoundError(f"decoder provenance manifest missing: {path}")
            actual_hash = sha256_file(path)
            if actual_hash != record["sha256"]:
                raise ValueError(f"decoder provenance manifest checksum mismatch: {path}")
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            toolchain = payload.get("toolchain") or {}
            manifests.append({
                "path": path.relative_to(REPO_ROOT).as_posix(),
                "sha256": actual_hash,
                "schema_version": str(payload.get("schema_version") or "unknown"),
                "parser_version": str(payload.get("parser_version") or "not_recorded"),
                "faithful_cli_version": str(toolchain.get("faithful_cli_version") or "not_recorded"),
            })
        versions = {
            (item["schema_version"], item["parser_version"], item["faithful_cli_version"])
            for item in manifests
        }
        if len(versions) != 1:
            raise ValueError(f"decoder provenance version differs within a Table 2 group: {records[0]['path']}")
        schema, parser, cli = next(iter(versions))
        display = f"faithful-cli {cli}; manifest schema {schema}"
        if parser != "not_recorded":
            display = f"faithful-cli {cli}; {parser}; schema {schema}"
        return {
            "display": display,
            "manifest_count": len(manifests),
            "schema_version": schema,
            "parser_version": parser,
            "faithful_cli_version": cli,
            "manifests": manifests,
        }

    groups = {
        GROUP_ORDER[0]: inspect([m1_manifest]),
        GROUP_ORDER[1]: inspect([m201_manifest]),
        GROUP_ORDER[2]: inspect([m201_boundary_manifest]),
        GROUP_ORDER[3]: inspect(m202_sample_manifests),
        GROUP_ORDER[4]: inspect(m202_buffer_manifests),
    }
    return {role: item["display"] for role, item in groups.items()}, groups, semantic_hash


def aggregate_quality_rows(
    rows: Iterable[dict[str, str]], decoder_versions: dict[str, str]
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    row_count = 0
    for row in rows:
        row_count += 1
        missing = sorted(REQUIRED_FIELDS - set(row))
        if missing:
            raise ValueError(f"quality manifest is missing columns: {missing}")
        role = row["dataset_role"]
        if role not in GROUP_ORDER:
            raise ValueError(f"unexpected dataset role: {role}")
        candidates = parse_count(row, "registered_pool_or_curve_candidates")
        decoded_total = sum(parse_count(row, name) for name in DECODE_OUTCOME_FIELDS)
        if candidates != decoded_total:
            raise ValueError(
                f"decode outcome counts do not reconcile for {row.get('range_id', role)}: "
                f"{candidates} candidates vs {decoded_total} outcomes"
            )
        grouped[role].append(row)
    if row_count == 0:
        raise ValueError("quality manifest is empty")
    if set(grouped) != set(GROUP_ORDER):
        missing_roles = [role for role in GROUP_ORDER if role not in grouped]
        raise ValueError(f"quality manifest is missing expected pilot groups: {missing_roles}")
    if set(decoder_versions) != set(GROUP_ORDER) or any(not value for value in decoder_versions.values()):
        raise ValueError("decoder provenance must be present for every Table 2 group")

    result: list[dict[str, Any]] = []
    for role in GROUP_ORDER:
        group = grouped[role]
        totals = {name: sum(parse_count(row, name) for row in group) for name in COUNT_FIELDS}
        requested = totals["requested_slots"]
        present = totals["present_blocks"]
        candidates = totals["registered_pool_or_curve_candidates"]
        decoded = totals["decoded_swaps"]
        effective_digest = [row.get("effective_manifest_digest_matches", "") for row in group]
        erratum = [row.get("manifest_digest_erratum_verified", "") for row in group]
        original_digest = [row.get("manifest_digest_matches", "") for row in group]
        effective_states = {value.casefold() for value in effective_digest}
        original_states = {value.casefold() for value in original_digest}
        erratum_states = {value.casefold() for value in erratum}
        if effective_states != {"true"}:
            integrity = "fail"
        elif "false" in original_states and "true" in erratum_states:
            integrity = "original_digest_discrepancy_erratum_verified"
        else:
            integrity = "pass"
        dune_values = sorted({row.get("dune_comparison", "") for row in group if row.get("dune_comparison", "")})
        index_values = {row.get("slot_index_matches", "") for row in group}
        if index_values - {"True", "False", "", "true", "false"}:
            raise ValueError(f"unexpected slot-index status in group {role}: {index_values}")
        record: dict[str, Any] = {
            "dataset_role": role,
            "scope": "bounded pilot only; not full M2 sample or network coverage",
            "decoder_provenance": decoder_versions[role],
            "range_count": len(group),
            **totals,
            "block_presence_percent_within_requested_ranges": round(100 * present / requested, 6) if requested else None,
            "decoded_over_registered_candidates_percent": round(100 * decoded / candidates, 6) if candidates else None,
            "decode_outcomes_reconcile_to_candidate_count": True,
            "slot_index_matches": all(value.casefold() == "true" for value in index_values),
            "parquet_integrity": integrity,
            "dune_comparison": ";".join(dune_values) or "unavailable_not_provided",
            "dex_pool_universe_coverage": "not_assessed_no_complete_program_pool_denominator",
        }
        result.append(record)
    return result


def read_quality_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def render_markdown(rows: list[dict[str, Any]], input_sha256: str) -> str:
    columns = (
        ("Dataset role / scope", "dataset_role"),
        ("Pipeline / decoder", "decoder_provenance"),
        ("Ranges", "range_count"),
        ("Slots req./processed", None),
        ("Blocks present", "present_blocks"),
        ("Skipped / fetch errors", None),
        ("Transactions / instructions", None),
        ("Candidates / decoded swaps", None),
        ("Unsupported / failed / unknown / out-of-scope", None),
        ("QC errors / duplicate signatures", None),
        ("Parquet files verified", "parquet_files_verified"),
        ("Block presence in range (%)", "block_presence_percent_within_requested_ranges"),
        ("Decoded / candidates (%)", "decoded_over_registered_candidates_percent"),
        ("Provenance", "parquet_integrity"),
    )
    header = "| " + " | ".join(label for label, _ in columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    lines = [
        "# Table 2 — QC summary of available ranges (bounded pilots)",
        "",
        "This is a pilot-only descriptive table. It does not represent complete Tier-A/Tier-B coverage or the Solana network.",
        "",
        f"Source quality-by-range manifest SHA-256: `{input_sha256}`.",
        "",
        header,
        separator,
    ]
    for row in rows:
        values: list[str] = []
        for label, key in columns:
            if key == "dataset_role":
                value = row[key]
            elif key is not None:
                value = f"{row[key]:,}" if isinstance(row[key], int) else row[key]
            elif label == "Slots req./processed":
                value = f"{row['requested_slots']:,}/{row['processed_slots']:,}"
            elif label == "Skipped / fetch errors":
                value = f"{row['skipped_slots']:,}/{row['fetch_errors']:,}"
            elif label == "Transactions / instructions":
                value = f"{row['transactions']:,}/{row['instructions']:,}"
            elif label == "Candidates / decoded swaps":
                value = f"{row['registered_pool_or_curve_candidates']:,}/{row['decoded_swaps']:,}"
            elif label == "Unsupported / failed / unknown / out-of-scope":
                value = f"{row['unsupported']:,}/{row['failed']:,}/{row['unknown']:,}/{row['out_of_scope']:,}"
            elif label == "QC errors / duplicate signatures":
                value = f"{row['parse_or_qc_errors']:,}/{row['duplicate_signatures']:,}"
            else:
                raise ValueError(f"unhandled table column: {label}")
            values.append(str(value).replace("|", "\\|"))
        lines.append("| " + " | ".join(values) + " |")
    lines.extend([
        "",
        "Missingness is shown as skipped slot-index entries and fetch errors within each requested range; it is not a network-wide downtime estimate. The decoded/candidate percentage is decoder yield on registered candidate instructions, not DEX/pool-universe coverage. Candidate instructions are not swaps unless decoded.",
        "",
        "DEX/pool-universe coverage is not assessed because a complete program/pool denominator is unavailable. Dune is view-only and has no query export; no Dune comparison is reported.",
        "",
    ])
    return "\n".join(lines)


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="M2-06 quality-by-range CSV")
    parser.add_argument("--qc-report", type=Path, required=True, help="Matching M2-06 QC JSON with manifest references")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    input_path = args.input.resolve()
    output_dir = args.output_dir.resolve()
    source_hash = sha256_file(input_path)
    decoder_versions, decoder_report, qc_semantic_hash = load_decoder_provenance(args.qc_report.resolve())
    rows = aggregate_quality_rows(read_quality_csv(input_path), decoder_versions)

    csv_fields = [
        "dataset_role", "scope", "range_count", "decoder_provenance", *COUNT_FIELDS,
        "block_presence_percent_within_requested_ranges", "decoded_over_registered_candidates_percent",
        "decode_outcomes_reconcile_to_candidate_count", "slot_index_matches", "parquet_integrity",
        "dune_comparison", "dex_pool_universe_coverage",
    ]
    csv_path = output_dir / "m2-06-table2-pilot.csv"
    csv_temp = output_dir / (csv_path.name + ".tmp")
    output_dir.mkdir(parents=True, exist_ok=True)
    with csv_temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=csv_fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(csv_temp, csv_path)

    markdown_path = output_dir / "m2-06-table2-pilot.md"
    atomic_write(markdown_path, render_markdown(rows, source_hash).encode("utf-8"))
    report = {
        "schema_version": "solanamev.m2_06.table2_pilot.v1",
        "assessment": "bounded_pilot_summary_only_full_m2_and_dune_pending",
        "source_quality_by_range_sha256": source_hash,
        "source_qc_report_semantic_sha256_without_generated_at_utc": qc_semantic_hash,
        "source_quality_by_range_rows": sum(row["range_count"] for row in rows),
        "decoder_provenance": decoder_report,
        "rows": rows,
        "limits": [
            "The table contains one M1 baseline, two bounded M2-01 pilots, four M2-02 sample clusters, and eight M2-02 buffers.",
            "Block presence is measured only within requested ranges; it is not network coverage.",
            "Decoded/candidate is decoder yield, not DEX/pool-universe coverage.",
            "No Dune query result/export is available; no Dune comparison is claimed.",
            "Full Tier-A/Tier-B ranges and Parquet remain absent, so this is not the final paper Table 2.",
        ],
    }
    json_path = output_dir / "m2-06-table2-pilot.json"
    atomic_write(json_path, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    outputs = {}
    for path in (csv_path, markdown_path, json_path):
        digest = sha256_file(path)
        path.with_suffix(path.suffix + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
        outputs[path.name] = {"sha256": digest, "bytes": path.stat().st_size}
    print(json.dumps({"status": "PASS", "source_sha256": source_hash, "group_rows": len(rows), "outputs": outputs}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
