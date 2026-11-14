#!/usr/bin/env python3
"""Cross-check bounded predecessor validator-sidecar prefix runs offline."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


IDENTITY_FIELDS = {"node_pubkey", "epoch_stake_node_pubkey", "validator_identity"}
OBSERVATION_KEYS = (
    "epoch",
    "object_name",
    "http_status",
    "bytes_received",
    "content_range",
    "stored_content_length",
    "etag",
    "generation",
    "storage_class",
    "top_level_epoch",
    "top_level_slot",
    "first_record_complete_in_prefix",
    "first_record_field_names",
)


class VerificationError(ValueError):
    """Raised when a source report or independent comparison fails."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_sha_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    try:
        declared_hash, declared_name = sidecar.read_text(encoding="ascii").strip().split(maxsplit=1)
    except (OSError, ValueError) as error:
        raise VerificationError(f"Missing or malformed checksum sidecar for {path.name}") from error
    if declared_name != path.name or declared_hash != _sha256(path):
        raise VerificationError(f"Checksum sidecar mismatch for {path.name}")
    return declared_hash


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise VerificationError(f"Cannot read JSON report {path.name}") from error
    if not isinstance(value, dict):
        raise VerificationError(f"Expected a JSON object in {path.name}")
    return value


def _observations(report: dict[str, Any], source_name: str) -> dict[int, dict[str, Any]]:
    if report.get("schema_version") != "m2-03.stake-sidecar-prefix-probe.v1":
        raise VerificationError(f"Unexpected prefix-probe schema in {source_name}")
    if report.get("max_bytes_per_object") != 8192:
        raise VerificationError(f"Unexpected byte cap in {source_name}")
    rows = report.get("results")
    if not isinstance(rows, list) or len(rows) != 2:
        raise VerificationError(f"Expected two sidecar observations in {source_name}")

    by_epoch: dict[int, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise VerificationError(f"Malformed observation in {source_name}")
        epoch = row.get("epoch")
        if epoch not in (1019, 1023) or epoch in by_epoch:
            raise VerificationError(f"Unexpected or duplicate epoch in {source_name}")
        fields = row.get("first_record_field_names")
        if not isinstance(fields, list) or not row.get("first_record_complete_in_prefix"):
            raise VerificationError(f"First record is incomplete in {source_name}, e{epoch}")
        field_set = set(fields)
        if not {"vote_account", "stake"}.issubset(field_set):
            raise VerificationError(f"Vote account/stake fields missing in {source_name}, e{epoch}")
        if field_set & IDENTITY_FIELDS:
            raise VerificationError(f"A direct node identity field appeared in {source_name}, e{epoch}")
        if row.get("object_name") != "validators.json" or row.get("record_array") != "validator_metas":
            raise VerificationError(f"Unexpected object or record type in {source_name}, e{epoch}")
        if row.get("http_status") != 206 or row.get("bytes_received") != 8192:
            raise VerificationError(f"Bounded HTTP Range response did not pass in {source_name}, e{epoch}")
        stored_size = row.get("stored_content_length")
        if not isinstance(stored_size, str) or not stored_size.isdigit():
            raise VerificationError(f"Missing total object size in {source_name}, e{epoch}")
        if row.get("content_range") != f"bytes 0-8191/{stored_size}":
            raise VerificationError(f"Content-Range does not match object size in {source_name}, e{epoch}")
        if row.get("top_level_epoch") != epoch or not row.get("generation") or not row.get("etag"):
            raise VerificationError(f"Object identity metadata is incomplete in {source_name}, e{epoch}")
        if row.get("storage_class") != "NEARLINE":
            raise VerificationError(f"Unexpected storage class in {source_name}, e{epoch}")
        by_epoch[epoch] = {key: row.get(key) for key in OBSERVATION_KEYS}
    if set(by_epoch) != {1019, 1023}:
        raise VerificationError(f"Expected epochs 1019 and 1023 in {source_name}")
    return by_epoch


def _index_objects(index_report: dict[str, Any]) -> dict[tuple[int, str], dict[str, Any]]:
    objects: dict[tuple[int, str], dict[str, Any]] = {}
    for epoch_result in index_report.get("results", []):
        epoch = epoch_result.get("epoch")
        for item in epoch_result.get("stake_and_validator_outputs", []):
            key = (epoch, item.get("name", "").split("/", 1)[-1])
            objects[key] = item
    return objects


def verify_reports(run1_path: Path, run2_path: Path, index_path: Path) -> dict[str, Any]:
    run1 = _load_json(run1_path)
    run2 = _load_json(run2_path)
    index = _load_json(index_path)
    run1_hash = _check_sha_sidecar(run1_path)
    run2_hash = _check_sha_sidecar(run2_path)
    index_hash = _check_sha_sidecar(index_path)
    probe_script = Path(__file__).resolve().with_name("inspect_stake_sidecar_prefix.py")
    repo_root = Path(__file__).resolve().parents[3]
    if not probe_script.is_file():
        raise VerificationError("Bounded HTTP Range probe script is missing")
    probe_metadata = {"path": probe_script.name, "sha256": _sha256(probe_script)}
    if run1.get("probe_implementation") != probe_metadata or run2.get("probe_implementation") != probe_metadata:
        raise VerificationError("Probe implementation path/hash does not match the checked-in source")

    first = _observations(run1, run1_path.name)
    second = _observations(run2, run2_path.name)
    if first != second:
        raise VerificationError("Run 1 and Run 2 object observations differ")
    if index.get("scope_note") != (
        "Metadata-only object listing; no snapshot, stakes, validator, or schedule object bodies were downloaded."
    ):
        raise VerificationError("Predecessor object index is not the expected metadata-only report")
    index_objects = _index_objects(index)

    observations: list[dict[str, Any]] = []
    for epoch in (1019, 1023):
        row = first[epoch]
        listed = index_objects.get((epoch, "validators.json"))
        if listed is None:
            raise VerificationError(f"Independent GCS index has no validators.json object for e{epoch}")
        if str(listed.get("generation")) != row["generation"]:
            raise VerificationError(f"Range response generation differs from GCS index for e{epoch}")
        if str(listed.get("size_bytes")) != row["stored_content_length"]:
            raise VerificationError(f"Range response size differs from GCS index for e{epoch}")
        try:
            index_md5 = base64.b64decode(str(listed.get("md5_base64", "")), validate=True).hex()
        except (ValueError, TypeError) as error:
            raise VerificationError(f"Invalid GCS index MD5 for e{epoch}") from error
        if row["etag"].strip('"') != index_md5:
            raise VerificationError(f"HTTP ETag MD5 differs from GCS index for e{epoch}")
        observations.append({
            "epoch": epoch,
            "target_schedule_epoch": epoch + 1,
            "object_name": "validators.json",
            "generation": row["generation"],
            "object_size_bytes": int(row["stored_content_length"]),
            "storage_class": row["storage_class"],
            "range_bytes_per_run": row["bytes_received"],
            "first_record_fields": row["first_record_field_names"],
            "has_vote_account_and_stake": True,
            "has_direct_node_identity_field_in_sampled_record": False,
            "independent_index_generation_and_size_match": True,
            "gcs_index_md5_base64": listed["md5_base64"],
            "http_etag_md5_matches_gcs_index": True,
        })

    return {
        "schema_version": "m2-03.predecessor-validator-prefix-crosscheck.v1",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "inputs": {
            "run_1": {"path": run1_path.as_posix(), "sha256": run1_hash},
            "run_2": {"path": run2_path.as_posix(), "sha256": run2_hash},
            "gcs_index": {"path": index_path.as_posix(), "sha256": index_hash},
            "probe_script": {
                "path": probe_script.relative_to(repo_root).as_posix(),
                "sha256": _sha256(probe_script),
            },
        },
        "independent_checks": {
            "run_1_run_2_semantic_observations_match": True,
            "run_1_checksum_sidecar_match": True,
            "run_2_checksum_sidecar_match": True,
            "gcs_json_index_generation_and_size_match_http_range": True,
            "gcs_json_index_md5_matches_http_etag": True,
            "total_bytes_received_across_two_runs": 32768,
            "full_object_bodies_requested": False,
        },
        "observations": observations,
        "interpretation": (
            "The complete first validator_metas records in the e1019/e1023 prefixes expose vote_account and stake, "
            "but not a direct node identity. This bounded prefix/schema evidence is not a leader schedule and does "
            "not certify every record in either full file. It does not support reconstructing the exact assigned "
            "slot-to-node mapping for e1020/e1024."
        ),
        "m2_03_status": "Chờ kiểm chứng",
        "dod_status": "NOT_MET",
        "blocker": "A complete, vintage-correct slot-to-leader source for required epochs is still missing.",
    }


def write_report(output: Path, report: dict[str, Any]) -> str:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    temporary.replace(output)
    digest = _sha256(output)
    with output.with_name(output.name + ".sha256").open("w", encoding="ascii", newline="\n") as stream:
        stream.write(f"{digest}  {output.name}\n")
    return digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run1", type=Path, required=True)
    parser.add_argument("--run2", type=Path, required=True)
    parser.add_argument("--index-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = verify_reports(args.run1, args.run2, args.index_report)
        digest = write_report(args.output, report)
    except (OSError, VerificationError) as error:
        parser.error(str(error))
    print(json.dumps({"status": report["dod_status"], "report": args.output.as_posix(), "sha256": digest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
