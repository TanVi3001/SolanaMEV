#!/usr/bin/env python3
"""Fetch, validate, and export public historical Solana leader schedules.

Schedule rows are sourced from Marinade's public epoch snapshot bucket. The
associated Old Faithful slots index is used only to distinguish canonical
slots with an archived block from assigned slots without one. Neither source
is treated as evidence of BAM adoption.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import platform
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Iterator

BUCKET = "https://storage.googleapis.com/marinade-solana-snapshot-mainnet"
PARSER_REPO = "https://github.com/marinade-finance/solana-snapshot-parser"
PARSER_COMMIT = "80676f563d29e43216ea15fe0eb69be65c36c4ce"
OLDF_BASENAME = "https://files.old-faithful.net"
MAINNET_RPC = "https://api.mainnet-beta.solana.com"
EXPECTED_SLOTS_PER_EPOCH = 432_000
JSON_CHUNK_BYTES = 1 << 20
PARQUET_BATCH_ROWS = 50_000

SOURCE_KEYS = {
    "epoch",
    "slot",
    "vote_pubkey",
    "node_pubkey",
    "vintage_epoch_stakes_key",
    "vintage_captured_at_epoch",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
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


def head_object(url: str) -> dict[str, Any]:
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "SolanaMEV-M2/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            headers = response.headers
            hashes = {}
            for header_value in headers.get_all("x-goog-hash", []):
                for part in header_value.split(","):
                    if "=" in part:
                        key, value = part.strip().split("=", 1)
                        hashes[key] = value
            return {
                "http_status": response.status,
                "content_length": int(headers["Content-Length"]) if headers.get("Content-Length") else None,
                "content_type": headers.get("Content-Type"),
                "last_modified": headers.get("Last-Modified"),
                "etag": headers.get("ETag", "").strip('"') or None,
                "generation": headers.get("x-goog-generation"),
                "provider_hashes": hashes,
            }
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {"http_status": 404, "availability": "not_published_at_requested_path"}
        return {"http_status": error.code, "error": str(error)}
    except Exception as error:  # noqa: BLE001 - report transport failures in the manifest
        return {"http_status": None, "error": f"{type(error).__name__}: {error}"}


def rpc_call(method: str, params: list[Any], request_id: int, include_result: bool = False) -> dict[str, Any]:
    body = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}).encode("utf-8")
    request = urllib.request.Request(
        MAINNET_RPC,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "SolanaMEV-M2/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = json.loads(response.read())
            result = payload.get("result")
            result_record = {
                "http_status": response.status,
                "rpc_error": payload.get("error"),
                "result_type": "null" if result is None else type(result).__name__,
                "result_is_null": result is None,
            }
            if include_result:
                result_record["result"] = result
            return result_record
    except urllib.error.HTTPError as error:
        return {"http_status": error.code, "error": str(error)}
    except Exception as error:  # noqa: BLE001 - record public endpoint failures
        return {"http_status": None, "error": f"{type(error).__name__}: {error}"}


def stream_download(url: str, path: Path, expected_length: int | None, expected_md5: str | None) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "SolanaMEV-M2/1.0"})
    sha = hashlib.sha256()
    md5 = hashlib.md5()  # nosec B324 - GCS publishes MD5 as a transfer-integrity check
    bytes_written = 0
    with urllib.request.urlopen(request, timeout=90) as response:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False
        ) as handle:
            tmp_path = Path(handle.name)
            try:
                while True:
                    chunk = response.read(8 << 20)
                    if not chunk:
                        break
                    handle.write(chunk)
                    sha.update(chunk)
                    md5.update(chunk)
                    bytes_written += len(chunk)
                    if bytes_written % (32 << 20) < len(chunk):
                        print(f"downloaded {bytes_written:,} bytes from {url}", file=sys.stderr, flush=True)
                handle.flush()
                os.fsync(handle.fileno())
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise
    observed_md5 = base64.b64encode(md5.digest()).decode("ascii")
    if expected_length is not None and bytes_written != expected_length:
        tmp_path.unlink(missing_ok=True)
        raise ValueError(f"download length mismatch: expected {expected_length}, received {bytes_written}")
    if expected_md5 is not None and observed_md5 != expected_md5:
        tmp_path.unlink(missing_ok=True)
        raise ValueError(f"GCS MD5 mismatch: expected {expected_md5}, received {observed_md5}")
    if path.exists():
        tmp_path.unlink(missing_ok=True)
        raise FileExistsError(f"refusing to replace an existing source file: {path}")
    os.replace(tmp_path, path)
    return {"bytes": bytes_written, "sha256": sha.hexdigest(), "md5_base64": observed_md5}


def validate_existing_download(path: Path, expected_length: int | None, expected_md5: str | None) -> dict[str, Any]:
    size = path.stat().st_size
    if expected_length is not None and size != expected_length:
        raise ValueError(f"existing file length mismatch at {path}: expected {expected_length}, got {size}")
    md5 = hashlib.md5()  # nosec B324 - GCS publishes MD5 as a transfer-integrity check
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 << 20), b""):
            md5.update(chunk)
            sha.update(chunk)
    observed_md5 = base64.b64encode(md5.digest()).decode("ascii")
    if expected_md5 is not None and observed_md5 != expected_md5:
        raise ValueError(f"existing file GCS MD5 mismatch at {path}")
    return {"bytes": size, "sha256": sha.hexdigest(), "md5_base64": observed_md5, "reused_existing_file": True}


def iter_json_array(path: Path) -> Iterator[dict[str, Any]]:
    """Iterate one compact/pretty JSON array without loading it all into RAM."""
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8") as handle:
        if handle.read(1) != "[":
            raise ValueError(f"expected a top-level JSON array: {path}")
        buffer = ""
        position = 0
        eof = False
        while True:
            if position > (JSON_CHUNK_BYTES // 2):
                buffer = buffer[position:]
                position = 0
            if position >= len(buffer) and not eof:
                addition = handle.read(JSON_CHUNK_BYTES)
                if addition:
                    buffer += addition
                else:
                    eof = True
            while position < len(buffer) and buffer[position].isspace():
                position += 1
            if position < len(buffer) and buffer[position] == ",":
                position += 1
                continue
            if position < len(buffer) and buffer[position] == "]":
                return
            if position >= len(buffer):
                if eof:
                    raise ValueError(f"unexpected end of JSON array: {path}")
                continue
            try:
                item, end = decoder.raw_decode(buffer, position)
            except json.JSONDecodeError:
                if eof:
                    raise
                addition = handle.read(JSON_CHUNK_BYTES)
                if not addition:
                    eof = True
                else:
                    buffer += addition
                continue
            if not isinstance(item, dict):
                raise ValueError("leader schedule array contains a non-object row")
            yield item
            position = end


def validate_source_rows(path: Path, epoch: int, expected_slots: int, observed_slots: set[int]) -> dict[str, Any]:
    assigned_slots: set[int] = set()
    leader_counts: dict[str, dict[str, Any]] = {}
    row_count = 0
    first_slot: int | None = None
    last_slot: int | None = None
    schema_errors: list[str] = []
    epoch_mismatches = 0
    vintage_mismatches = 0

    for row_number, row in enumerate(iter_json_array(path), start=1):
        row_count += 1
        missing = SOURCE_KEYS - row.keys()
        extra = row.keys() - SOURCE_KEYS
        if missing or extra:
            if len(schema_errors) < 5:
                schema_errors.append(f"row {row_number}: missing={sorted(missing)} extra={sorted(extra)}")
            continue
        if not isinstance(row["vote_pubkey"], str) or not isinstance(row["node_pubkey"], str):
            if len(schema_errors) < 5:
                schema_errors.append(f"row {row_number}: vote/node leader identity must be a non-null string")
            continue
        try:
            row_epoch = int(row["epoch"])
            slot = int(row["slot"])
            vote = row["vote_pubkey"]
            node = row["node_pubkey"]
            vintage_key = int(row["vintage_epoch_stakes_key"])
            captured_epoch = int(row["vintage_captured_at_epoch"])
        except (TypeError, ValueError):
            if len(schema_errors) < 5:
                schema_errors.append(f"row {row_number}: invalid field type")
            continue
        if not vote or not node:
            if len(schema_errors) < 5:
                schema_errors.append(f"row {row_number}: empty vote/node public key")
            continue
        if row_epoch != epoch:
            epoch_mismatches += 1
        if vintage_key != epoch or captured_epoch != epoch - 1:
            vintage_mismatches += 1
        if first_slot is None or slot < first_slot:
            first_slot = slot
        if last_slot is None or slot > last_slot:
            last_slot = slot
        if slot in assigned_slots:
            if len(schema_errors) < 5:
                schema_errors.append(f"duplicate assigned slot: {slot}")
        assigned_slots.add(slot)
        aggregate = leader_counts.setdefault(vote, {
            "epoch": epoch,
            "vote_pubkey": vote,
            "node_pubkey": node,
            "scheduled_slots": 0,
            "scheduled_slots_with_archived_block": 0,
            "scheduled_slots_without_archived_block": 0,
            "first_assigned_slot": slot,
            "last_assigned_slot": slot,
        })
        if aggregate["node_pubkey"] != node:
            if len(schema_errors) < 5:
                schema_errors.append(f"vote account maps to multiple node identities: {vote}")
        aggregate["scheduled_slots"] += 1
        aggregate["first_assigned_slot"] = min(aggregate["first_assigned_slot"], slot)
        aggregate["last_assigned_slot"] = max(aggregate["last_assigned_slot"], slot)
        if slot in observed_slots:
            aggregate["scheduled_slots_with_archived_block"] += 1
        else:
            aggregate["scheduled_slots_without_archived_block"] += 1
        if row_number % 100_000 == 0:
            print(f"validated {row_number:,} schedule rows for epoch {epoch}", file=sys.stderr, flush=True)

    if row_count != expected_slots:
        schema_errors.append(f"expected {expected_slots} schedule rows, received {row_count}")
    if first_slot is None or last_slot is None:
        schema_errors.append("schedule has no valid slot rows")
    elif last_slot - first_slot + 1 != expected_slots:
        schema_errors.append(
            f"schedule slot span mismatch: {first_slot}..{last_slot} contains {last_slot - first_slot + 1} slots"
        )
    if epoch_mismatches:
        schema_errors.append(f"{epoch_mismatches} rows carry a different epoch")
    if vintage_mismatches:
        schema_errors.append(f"{vintage_mismatches} rows have unexpected stake vintage")
    if schema_errors:
        raise ValueError("leader schedule QC failed: " + "; ".join(schema_errors[:8]))

    assert first_slot is not None and last_slot is not None
    outside_slots = sorted(slot for slot in observed_slots if slot < first_slot or slot > last_slot)
    observed_in_range = sum(slot in assigned_slots for slot in observed_slots)
    missing_archived_blocks = expected_slots - observed_in_range
    return {
        "row_count": row_count,
        "unique_assigned_slots": len(assigned_slots),
        "expected_slots": expected_slots,
        "first_slot": first_slot,
        "last_slot": last_slot,
        "scheduled_leader_count": len(leader_counts),
        "archived_block_slots_in_epoch": len(observed_slots),
        "archived_block_slots_in_schedule": observed_in_range,
        "archive_slot_index_outside_schedule_count": len(outside_slots),
        "archive_slot_index_outside_schedule_sample": outside_slots[:10],
        "scheduled_slots_without_archived_block": missing_archived_blocks,
        "scheduled_slots_with_archived_block": expected_slots - missing_archived_blocks,
        "schedule_gap_count": expected_slots - len(assigned_slots),
        "leaders": list(leader_counts.values()),
    }


def export_parquets(
    raw_path: Path,
    output_dir: Path,
    epoch: int,
    source_uri: str,
    source_generation: str | None,
    qc: dict[str, Any],
    observed_slots: set[int],
) -> dict[str, Any]:
    import pyarrow as pa
    import pyarrow.parquet as pq

    output_dir.mkdir(parents=True, exist_ok=True)
    schedule_path = output_dir / "leader_schedule.parquet"
    summary_path = output_dir / "leader_epoch.parquet"
    for target in (schedule_path, summary_path):
        if target.exists():
            raise FileExistsError(f"refusing to replace an existing output: {target}")

    schema = pa.schema([
        ("epoch", pa.uint32()),
        ("slot", pa.uint64()),
        ("slot_index", pa.uint32()),
        ("vote_pubkey", pa.string()),
        ("node_pubkey", pa.string()),
        ("vintage_epoch_stakes_key", pa.uint32()),
        ("vintage_captured_at_epoch", pa.uint32()),
        ("archived_block_observed", pa.bool_()),
    ], metadata={
        b"source_uri": source_uri.encode(),
        b"source_generation": (source_generation or "").encode(),
        b"semantics": b"scheduled leader assignment, not BAM adoption; archived_block_observed marks Old Faithful slot-index presence",
    })
    tmp_schedule = schedule_path.with_name(schedule_path.name + ".tmp")
    writer = pq.ParquetWriter(tmp_schedule, schema, compression="zstd", use_dictionary=True)
    batch: list[dict[str, Any]] = []
    try:
        for row_number, row in enumerate(iter_json_array(raw_path), start=1):
            slot = int(row["slot"])
            batch.append({
                "epoch": int(row["epoch"]),
                "slot": slot,
                "slot_index": slot - qc["first_slot"],
                "vote_pubkey": str(row["vote_pubkey"]),
                "node_pubkey": str(row["node_pubkey"]),
                "vintage_epoch_stakes_key": int(row["vintage_epoch_stakes_key"]),
                "vintage_captured_at_epoch": int(row["vintage_captured_at_epoch"]),
                "archived_block_observed": slot in observed_slots,
            })
            if len(batch) >= PARQUET_BATCH_ROWS:
                writer.write_table(pa.Table.from_pylist(batch, schema=schema))
                batch.clear()
            if row_number % 100_000 == 0:
                print(f"exported {row_number:,} schedule rows for epoch {epoch}", file=sys.stderr, flush=True)
        if batch:
            writer.write_table(pa.Table.from_pylist(batch, schema=schema))
    finally:
        writer.close()
    if pq.read_metadata(tmp_schedule).num_rows != qc["row_count"]:
        tmp_schedule.unlink(missing_ok=True)
        raise ValueError("Parquet row count does not match the validated source row count")
    os.replace(tmp_schedule, schedule_path)

    leader_schema = pa.schema([
        ("epoch", pa.uint32()),
        ("vote_pubkey", pa.string()),
        ("node_pubkey", pa.string()),
        ("scheduled_slots", pa.uint32()),
        ("scheduled_slots_with_archived_block", pa.uint32()),
        ("scheduled_slots_without_archived_block", pa.uint32()),
        ("first_assigned_slot", pa.uint64()),
        ("last_assigned_slot", pa.uint64()),
    ], metadata={
        b"semantics": b"counts derive from schedule rows and Old Faithful slots index; no BAM/client attribution",
    })
    tmp_summary = summary_path.with_name(summary_path.name + ".tmp")
    leaders = sorted(qc["leaders"], key=lambda item: item["vote_pubkey"])
    pq.write_table(pa.Table.from_pylist(leaders, schema=leader_schema), tmp_summary, compression="zstd")
    os.replace(tmp_summary, summary_path)
    return {
        "leader_schedule_parquet": {
            "path": str(schedule_path),
            "rows": pq.read_metadata(schedule_path).num_rows,
            "bytes": schedule_path.stat().st_size,
            "sha256": sha256_file(schedule_path),
        },
        "leader_epoch_parquet": {
            "path": str(summary_path),
            "rows": pq.read_metadata(summary_path).num_rows,
            "bytes": summary_path.stat().st_size,
            "sha256": sha256_file(summary_path),
        },
    }


def fetch_slot_index(epoch: int, raw_dir: Path) -> tuple[Path, set[int], dict[str, Any]]:
    url = f"{OLDF_BASENAME}/{epoch}/{epoch}.slots.txt"
    remote = head_object(url)
    if remote.get("http_status") != 200:
        raise RuntimeError(f"Old Faithful slots index is unavailable: {url} ({remote})")
    path = raw_dir / f"{epoch}.slots.txt"
    downloaded = (
        validate_existing_download(path, remote.get("content_length"), None)
        if path.exists()
        else stream_download(url, path, remote.get("content_length"), None)
    )
    slots: set[int] = set()
    previous: int | None = None
    with path.open("r", encoding="ascii") as handle:
        for line_number, line in enumerate(handle, start=1):
            value = line.strip()
            if not value or not value.isdecimal():
                raise ValueError(f"invalid slot-index value on line {line_number}: {value!r}")
            slot = int(value)
            if previous is not None and slot <= previous:
                raise ValueError(f"Old Faithful slot index is not strictly sorted at line {line_number}")
            slots.add(slot)
            previous = slot
    return path, slots, {**remote, **downloaded, "uri": url, "unique_archived_block_slots": len(slots)}


def verify_completed_run(data_root: Path, epoch: int, generation: str, manifest: dict[str, Any]) -> None:
    import pyarrow.parquet as pq

    version_dir = f"epoch={epoch}/generation={generation}"
    raw_dir = data_root / "raw" / "leader-schedule" / version_dir
    raw_path = raw_dir / "leader-schedule.json"
    source = manifest.get("source", {})
    if not raw_path.is_file() or raw_path.stat().st_size != source.get("bytes") or sha256_file(raw_path) != source.get("sha256"):
        raise ValueError(f"completed schedule source is missing or changed: {raw_path}")
    index_path = raw_dir / f"{epoch}.slots.txt"
    index = manifest.get("block_slot_index", {})
    if not index_path.is_file() or index_path.stat().st_size != index.get("bytes") or sha256_file(index_path) != index.get("sha256"):
        raise ValueError(f"completed Old Faithful slot index is missing or changed: {index_path}")
    for artifact in manifest.get("artifacts", {}).values():
        artifact_path = Path(artifact["path"])
        if not artifact_path.is_file() or artifact_path.stat().st_size != artifact.get("bytes"):
            raise ValueError(f"completed Parquet artifact is missing or changed: {artifact_path}")
        if sha256_file(artifact_path) != artifact.get("sha256"):
            raise ValueError(f"completed Parquet SHA-256 mismatch: {artifact_path}")
        if pq.read_metadata(artifact_path).num_rows != artifact.get("rows"):
            raise ValueError(f"completed Parquet row-count mismatch: {artifact_path}")


def fetch_epoch(epoch: int, data_root: Path, expected_slots: int) -> dict[str, Any]:
    source_uri = f"{BUCKET}/{epoch}/leader-schedule.json"
    print(f"checking leader schedule source for epoch {epoch}", file=sys.stderr, flush=True)
    source_meta = head_object(source_uri)
    if source_meta.get("http_status") != 200:
        return {
            "epoch": epoch,
            "status": "source_unavailable" if source_meta.get("http_status") == 404 else "source_error",
            "source_uri": source_uri,
            "source": source_meta,
        }
    generation = str(source_meta.get("generation") or "unknown")
    version_dir = f"epoch={epoch}/generation={generation}"
    raw_dir = data_root / "raw" / "leader-schedule" / version_dir
    output_dir = data_root / "derived" / "leader_schedule" / version_dir
    manifest_path = output_dir / "manifest.json"
    raw_path = raw_dir / "leader-schedule.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        if previous.get("source", {}).get("generation") == generation:
            verify_completed_run(data_root, epoch, generation, previous)
            return {
                "epoch": epoch,
                "status": "already_complete",
                "manifest": str(manifest_path),
                "retrieved_at_utc": previous.get("retrieved_at_utc"),
                "source": previous.get("source"),
                "block_slot_index": previous.get("block_slot_index"),
                "qc": previous.get("qc"),
                "artifacts": previous.get("artifacts"),
            }
        raise FileExistsError(f"existing manifest has a conflicting source version: {manifest_path}")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"existing derived files without a complete manifest; inspect before retry: {output_dir}")
    source_download = (
        validate_existing_download(
            raw_path,
            source_meta.get("content_length"),
            source_meta.get("provider_hashes", {}).get("md5"),
        )
        if raw_path.exists()
        else stream_download(
            source_uri,
            raw_path,
            source_meta.get("content_length"),
            source_meta.get("provider_hashes", {}).get("md5"),
        )
    )
    print(f"verified source JSON for epoch {epoch}: {source_download['bytes']:,} bytes", file=sys.stderr, flush=True)
    slot_index_path, observed_slots, slot_index_meta = fetch_slot_index(epoch, raw_dir)
    print(f"loaded {len(observed_slots):,} archived block slots for epoch {epoch}", file=sys.stderr, flush=True)
    qc = validate_source_rows(raw_path, epoch, expected_slots, observed_slots)
    artifacts = export_parquets(raw_path, output_dir, epoch, source_uri, generation, qc, observed_slots)
    qc_public = {key: value for key, value in qc.items() if key != "leaders"}
    payload = {
        "schema_version": "m2-03.leader-schedule.v1",
        "retrieved_at_utc": utc_now(),
        "epoch": epoch,
        "status": "PASS_WITH_REPORTED_BOUNDARY_OVERLAP" if qc["archive_slot_index_outside_schedule_count"] else "PASS",
        "schedule_semantics": "assigned leader per slot; schedule does not establish that a block was produced or that BAM was active",
        "block_presence_semantics": "archived_block_observed is membership in the official Old Faithful slots index; no block bodies were fetched in this task",
        "source": {
            "uri": source_uri,
            **source_meta,
            "bytes": source_download["bytes"],
            "sha256": source_download["sha256"],
            "md5_base64_verified": source_download["md5_base64"],
            "producer_repository": PARSER_REPO,
            "producer_commit": PARSER_COMMIT,
            "producer_license": "not specified in GitHub repository metadata at retrieval time",
            "producer_contract": "rows are reconstructed from epoch_stakes(epoch); vintage captured in epoch-1",
        },
        "block_slot_index": {
            "uri": slot_index_meta["uri"],
            "bytes": slot_index_meta["bytes"],
            "sha256": slot_index_meta["sha256"],
            "unique_archived_block_slots": slot_index_meta["unique_archived_block_slots"],
            "first_slot": min(observed_slots) if observed_slots else None,
            "last_slot": max(observed_slots) if observed_slots else None,
        },
        "qc": qc_public,
        "artifacts": artifacts,
    }
    atomic_json(manifest_path, payload)
    print(f"completed epoch {epoch}; manifest={manifest_path}", file=sys.stderr, flush=True)
    status = "PASS_WITH_REPORTED_BOUNDARY_OVERLAP" if qc_public["archive_slot_index_outside_schedule_count"] else "PASS"
    return {
        "epoch": epoch,
        "status": status,
        "manifest": str(manifest_path),
        "retrieved_at_utc": payload["retrieved_at_utc"],
        "source": payload["source"],
        "block_slot_index": payload["block_slot_index"],
        "qc": qc_public,
        "artifacts": artifacts,
    }


def probe(epochs: list[int], report_path: Path) -> dict[str, Any]:
    epoch_schedule_probe = rpc_call("getEpochSchedule", [], 1, include_result=True)
    epoch_schedule = epoch_schedule_probe.get("result")
    results = []
    for epoch in epochs:
        url = f"{BUCKET}/{epoch}/leader-schedule.json"
        metadata = head_object(url)
        rpc_result = {"http_status": None, "error": "epoch schedule unavailable; slot selector could not be computed"}
        if isinstance(epoch_schedule, dict):
            if not epoch_schedule.get("warmup"):
                slot = int(epoch * epoch_schedule["slotsPerEpoch"])
                rpc_result = {"selected_slot": slot, **rpc_call("getLeaderSchedule", [slot, {"commitment": "finalized"}], epoch)}
        results.append({"epoch": epoch, "source_uri": url, **metadata, "public_rpc_getLeaderSchedule": rpc_result})
    payload = {
        "schema_version": "m2-03.source-probe.v1",
        "checked_at_utc": utc_now(),
        "public_rpc": {
            "endpoint": MAINNET_RPC,
            "getEpochSchedule_probe": epoch_schedule_probe,
            "getEpochSchedule_result": epoch_schedule,
            "slot_selector_rule": "epoch * slotsPerEpoch because mainnet getEpochSchedule reports warmup=false",
        },
        "producer_repository": PARSER_REPO,
        "producer_commit": PARSER_COMMIT,
        "results": results,
    }
    atomic_json(report_path, payload)
    return payload


def implementation_metadata() -> dict[str, Any]:
    try:
        pyarrow_version = version("pyarrow")
    except PackageNotFoundError:
        pyarrow_version = None
    script_path = Path(__file__).resolve()
    return {
        "script": "research/solana/pipeline/leader_schedule.py",
        "script_sha256": sha256_file(script_path),
        "python_version": platform.python_version(),
        "pyarrow_version": pyarrow_version,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    probe_parser = subparsers.add_parser("probe", help="HEAD-check the public object paths")
    probe_parser.add_argument("--epochs", type=int, nargs="+", required=True)
    probe_parser.add_argument("--report", type=Path, required=True)
    fetch_parser = subparsers.add_parser("fetch", help="download, validate, and export selected epochs")
    fetch_parser.add_argument("--epochs", type=int, nargs="+", required=True)
    fetch_parser.add_argument("--data-root", type=Path, required=True)
    fetch_parser.add_argument("--report", type=Path, required=True)
    fetch_parser.add_argument("--expected-slots", type=int, default=EXPECTED_SLOTS_PER_EPOCH)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command == "probe":
        payload = probe(args.epochs, args.report)
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0 if all(item.get("http_status") == 200 for item in payload["results"]) else 2
    results = [fetch_epoch(epoch, args.data_root.resolve(), args.expected_slots) for epoch in args.epochs]
    report = {
        "schema_version": "m2-03.pilot-run.v1",
        "checked_at_utc": utc_now(),
        "scope": "source and conversion pilot only; not a finalized Tier A/B epoch selection",
        "implementation": implementation_metadata(),
        "verification": "each completed item is re-used only after local raw/index SHA-256, Parquet SHA-256, file sizes, and Parquet row counts verify",
        "idempotent_recheck": all(item.get("status") == "already_complete" for item in results),
        "requested_epochs": args.epochs,
        "expected_slots_per_epoch": args.expected_slots,
        "source_repository": PARSER_REPO,
        "source_commit": PARSER_COMMIT,
        "source_license": "not specified in the GitHub repository metadata at retrieval time",
        "overall_status": "PILOT_VALIDATED_NOT_TASK_COMPLETE",
        "results": results,
    }
    atomic_json(args.report, report)
    print(json.dumps(results, indent=2, sort_keys=True))
    return 0 if all(item.get("status") in {"PASS", "PASS_WITH_REPORTED_BOUNDARY_OVERLAP", "already_complete"} for item in results) else 2


if __name__ == "__main__":
    sys.exit(main())
