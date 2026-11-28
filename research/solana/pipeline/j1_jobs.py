#!/usr/bin/env python3
"""Create resumable J1 array plans and publish completed range outputs atomically.

Planning is local and has no network side effects. `run-unit` is intended to run
inside the pinned SolMEV SIF after S-05 has verified the target Slurm profile.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUN_PILOT = PROJECT_ROOT / "pipeline" / "run_pilot.py"
DEFAULT_UNIT_SLOTS = 10_000
DEFAULT_MAX_RANGES = 128


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_payload_hash(payload: dict[str, Any], *, hash_key: str) -> str:
    canonical = dict(payload)
    canonical.pop(hash_key, None)
    canonical.pop("created_at_utc", None)
    return sha256_bytes(json_bytes(canonical))


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False
    ) as handle:
        tmp = Path(handle.name)
        handle.write(json_bytes(payload))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def source_config_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"source config does not exist: {path}")
    return path


def relative_config_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


TIER_B_ROW_METADATA_FIELDS = (
    "cluster_id",
    "sampling_probability",
    "epoch_inclusion_probability",
    "cluster_inclusion_probability",
    "cohort_id",
    "is_buffer",
)


def tier_b_metadata_from_item(item: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(item.get("cluster_id"), str) or not isinstance(item.get("is_buffer"), bool):
        return None
    return {name: item.get(name) for name in TIER_B_ROW_METADATA_FIELDS}


def validate_local_range_settings(fetch_workers: int, fetch_batch_size_slots: int) -> None:
    if fetch_workers != 1:
        raise ValueError("LOCAL_BOUNDED run-range requires exactly one fetch worker")
    if fetch_batch_size_slots not in {2, 3, 4}:
        raise ValueError("LOCAL_BOUNDED fetch batch must be between 2 and 4 slots")


def verify_tier_b_parquet(path: Path, expected: dict[str, Any]) -> None:
    import pyarrow.parquet as pq

    parquet = pq.ParquetFile(path)
    missing = [name for name in TIER_B_ROW_METADATA_FIELDS if name not in parquet.schema_arrow.names]
    if missing:
        raise ValueError(f"Tier-B columns missing from {path.name}: {', '.join(missing)}")
    if (parquet.schema_arrow.metadata or {}).get(b"schema_version") != b"1.1.0":
        raise ValueError(f"unsupported Tier-B Parquet schema version in {path.name}")
    for batch in parquet.iter_batches(columns=list(TIER_B_ROW_METADATA_FIELDS), batch_size=65536):
        for row in batch.to_pylist():
            for name in TIER_B_ROW_METADATA_FIELDS:
                actual, wanted = row.get(name), expected.get(name)
                if isinstance(wanted, (float, int)) and isinstance(actual, (float, int)):
                    if abs(float(actual) - float(wanted)) > 1e-12:
                        raise ValueError(f"Tier-B {name} mismatch in {path.name}")
                elif actual != wanted:
                    raise ValueError(f"Tier-B {name} mismatch in {path.name}")


def plan_ranges(source_plan_path: Path, output_path: Path, unit_slots: int, max_ranges: int) -> dict[str, Any]:
    source_plan = read_json(source_plan_path)
    if source_plan.get("schema_version") != "j1.source-windows.v1":
        raise ValueError("source window plan schema_version must be 'j1.source-windows.v1'")
    windows = source_plan.get("windows")
    if not isinstance(windows, list) or not windows:
        raise ValueError("source window plan must contain a non-empty windows array")
    strict_tier_b_metadata = (
        (source_plan.get("sampling") or {}).get("tier_b_metadata_schema_version")
        == "m2-02.tier-b-row-metadata.v1"
    )
    if unit_slots < 1 or max_ranges < 1:
        raise ValueError("unit slot and range limits must be positive")

    normalized: list[dict[str, Any]] = []
    window_ids: set[str] = set()
    overlap_index: dict[int, list[tuple[int, int, str]]] = {}
    source_config_path_cache: dict[str, Path] = {}
    source_config_cache: dict[Path, tuple[int, str]] = {}
    source_config_relative_path_cache: dict[Path, str] = {}
    for index, window in enumerate(windows):
        if not isinstance(window, dict):
            raise ValueError(f"windows[{index}] must be an object")
        window_id = str(window.get("window_id") or f"window-{index:05d}")
        if window_id in window_ids:
            raise ValueError(f"duplicate window_id: {window_id}")
        window_ids.add(window_id)
        epoch = int(window["epoch"])
        start = int(window["start_slot"])
        end = int(window["end_slot_exclusive"])
        if epoch < 0 or start < 0 or end <= start:
            raise ValueError(f"invalid epoch/slot range in window {window_id}")
        cohort_id = str(window.get("cohort_id") or window.get("stratum") or "default")
        stratum = str(window.get("stratum") or cohort_id)
        is_tier_b = cohort_id in {"tier-b-sampled", "tier-b-boundary-buffer"}
        cluster_id = window.get("cluster_id")
        is_buffer = window.get("is_buffer", cohort_id == "tier-b-boundary-buffer")
        p_sample = window.get("sampling_probability")
        p_epoch = window.get("epoch_inclusion_probability")
        p_cluster = window.get("cluster_inclusion_probability")
        if strict_tier_b_metadata and is_tier_b:
            if not isinstance(cluster_id, str) or not cluster_id:
                raise ValueError(f"Tier-B window {window_id} is missing cluster_id")
            if not isinstance(is_buffer, bool) or is_buffer != (cohort_id == "tier-b-boundary-buffer"):
                raise ValueError(f"Tier-B window {window_id} has inconsistent is_buffer")
            if end - start != int((source_plan.get("sampling") or {}).get("cluster_size_slots", 64)):
                raise ValueError(f"Tier-B window {window_id} is not one full sampling cluster")
            if is_buffer:
                if any(value is not None for value in (p_sample, p_epoch, p_cluster)):
                    raise ValueError(f"Tier-B buffer {window_id} must not have inclusion probabilities")
            else:
                if any(not isinstance(value, (float, int)) or not 0 < float(value) <= 1
                       for value in (p_sample, p_epoch, p_cluster)):
                    raise ValueError(f"Tier-B sample {window_id} has invalid inclusion probabilities")
                if abs(float(p_sample) - float(p_epoch) * float(p_cluster)) > 1e-12:
                    raise ValueError(f"Tier-B sample {window_id} has inconsistent two-stage probability")
        config_value = str(window["source_config"])
        config_path = source_config_path_cache.get(config_value)
        if config_path is None:
            config_path = source_config_path(config_value)
            source_config_path_cache[config_value] = config_path
        cached = source_config_cache.get(config_path)
        if cached is None:
            config = read_json(config_path)
            config_epoch = int(config.get("epoch", -1))
            if config_epoch != epoch:
                raise ValueError(f"window {window_id} epoch does not match its source config")
            config_sha = sha256_file(config_path)
            source_config_cache[config_path] = (config_epoch, config_sha)
        else:
            config_epoch, config_sha = cached
            if config_epoch != epoch:
                raise ValueError(f"window {window_id} epoch does not match its source config")
        relative_config = source_config_relative_path_cache.get(config_path)
        if relative_config is None:
            relative_config = relative_config_path(config_path)
            source_config_relative_path_cache[config_path] = relative_config
        span = (start, end, window_id)
        overlap_index.setdefault(epoch, []).append(span)
        normalized.append({
            "window_id": window_id,
            "cohort_id": cohort_id,
            "stratum": stratum,
            "epoch": epoch,
            "start_slot": start,
            "end_slot_exclusive": end,
            "requested_slots": end - start,
            "source_config": relative_config,
            "source_config_sha256": config_sha,
            "sampling_probability": window.get("sampling_probability"),
            "sampling_cluster_id": window.get("sampling_cluster_id"),
            "cluster_id": cluster_id,
            "epoch_inclusion_probability": p_epoch,
            "cluster_inclusion_probability": p_cluster,
            "is_buffer": is_buffer if is_tier_b else None,
        })

    for epoch, spans in overlap_index.items():
        spans.sort()
        for previous, current in zip(spans, spans[1:]):
            if current[0] < previous[1]:
                raise ValueError(
                    f"overlapping windows within epoch={epoch}: "
                    f"{previous[2]} and {current[2]}"
                )

    normalized.sort(key=lambda item: (
        item["cohort_id"], item["epoch"], item["source_config"], item["start_slot"], item["window_id"]
    ))
    segments: list[dict[str, Any]] = []
    for window in normalized:
        cursor = window["start_slot"]
        while cursor < window["end_slot_exclusive"]:
            end = min(cursor + unit_slots, window["end_slot_exclusive"])
            range_seed = {
                "cohort_id": window["cohort_id"],
                "epoch": window["epoch"],
                "start_slot": cursor,
                "end_slot_exclusive": end,
                "source_config_sha256": window["source_config_sha256"],
            }
            segments.append({
                **range_seed,
                "range_id": "r-" + sha256_bytes(json_bytes(range_seed))[:16],
                "stratum": window["stratum"],
                "window_ids": [window["window_id"]],
                "sampling_probability": window["sampling_probability"],
                "sampling_cluster_id": window["sampling_cluster_id"],
                "cluster_id": window["cluster_id"],
                "epoch_inclusion_probability": window["epoch_inclusion_probability"],
                "cluster_inclusion_probability": window["cluster_inclusion_probability"],
                "is_buffer": window["is_buffer"],
                "source_config": window["source_config"],
                "requested_slots": end - cursor,
            })
            cursor = end

    units: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_key: tuple[str, str, int, str] | None = None
    current_count = 0

    def flush() -> None:
        nonlocal current, current_count
        if not current:
            return
        index = len(units)
        identity = {
            "index": index,
            "cohort_id": current[0]["cohort_id"],
            "stratum": current[0]["stratum"],
            "epoch": current[0]["epoch"],
            "source_config": current[0]["source_config"],
            "ranges": [row["range_id"] for row in current],
        }
        units.append({
            "index": index,
            "unit_id": f"u{index:05d}-" + sha256_bytes(json_bytes(identity))[:10],
            "cohort_id": identity["cohort_id"],
            "stratum": identity["stratum"],
            "epoch": identity["epoch"],
            "source_config": identity["source_config"],
            "source_config_sha256": current[0]["source_config_sha256"],
            "requested_slots": current_count,
            "ranges": current,
        })
        current = []
        current_count = 0

    for segment in segments:
        key = (segment["cohort_id"], segment["stratum"], segment["epoch"], segment["source_config"])
        if current and (key != current_key or current_count + segment["requested_slots"] > unit_slots or len(current) >= max_ranges):
            flush()
        current_key = key
        current.append(segment)
        current_count += segment["requested_slots"]
    flush()

    payload: dict[str, Any] = {
        "schema_version": "j1.job-plan.v1",
        "source_window_plan": relative_config_path(source_plan_path.resolve()),
        "source_window_plan_sha256": sha256_file(source_plan_path),
        "source_plan_id": source_plan.get("plan_id"),
        "sampling": source_plan.get("sampling", {}),
        "unit_slot_limit": unit_slots,
        "max_ranges_per_unit": max_ranges,
        "window_count": len(normalized),
        "range_count": len(segments),
        "unit_count": len(units),
        "total_requested_slots": sum(item["requested_slots"] for item in normalized),
        "units": units,
    }
    payload["plan_sha256"] = stable_payload_hash(payload, hash_key="plan_sha256")
    payload["created_at_utc"] = utc_now()
    if output_path.exists():
        existing = read_json(output_path)
        if existing.get("plan_sha256") == payload["plan_sha256"]:
            return {"status": "already_exists", "plan_sha256": payload["plan_sha256"], "unit_count": len(units)}
        raise FileExistsError(f"refusing to overwrite a different job plan: {output_path}")
    atomic_json(output_path, payload)
    return {"status": "created", "plan_sha256": payload["plan_sha256"], "unit_count": len(units), "output": str(output_path)}


def validate_plan(plan: dict[str, Any]) -> str:
    if plan.get("schema_version") != "j1.job-plan.v1":
        raise ValueError("unsupported job plan schema")
    expected_hash = stable_payload_hash(plan, hash_key="plan_sha256")
    if plan.get("plan_sha256") != expected_hash:
        raise ValueError("job plan SHA-256 does not match its contents")
    units = plan.get("units")
    if not isinstance(units, list) or int(plan.get("unit_count", -1)) != len(units):
        raise ValueError("job plan unit_count does not match units")
    return expected_hash


def safe_path_part(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._=-]+", "_", value).strip("._") or "default"


def state_paths(data_root: Path, plan_hash: str, unit_id: str) -> tuple[Path, Path]:
    checkpoint_dir = data_root / "raw" / "j1" / "checkpoints" / f"plan={plan_hash}"
    return checkpoint_dir / f"{unit_id}.json", checkpoint_dir / "locks" / f"{unit_id}.lock"


@contextmanager
def file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError(f"unit lock is held: {path}") from error
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise RuntimeError(f"unit lock is held: {path}") from error
        handle.seek(0)
        handle.truncate()
        handle.write(json_bytes({"pid": os.getpid(), "host": os.uname().nodename if hasattr(os, "uname") else os.environ.get("COMPUTERNAME"), "locked_at_utc": utc_now()}))
        handle.flush()
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def range_output_dir(data_root: Path, plan_hash: str, item: dict[str, Any]) -> Path:
    return (
        data_root / "derived" / "j1_ranges" / f"plan={plan_hash}"
        / f"stratum={safe_path_part(item['stratum'])}"
        / f"epoch={item['epoch']}" / f"range={item['range_id']}"
    )


def verify_range_output(
    path: Path, plan_hash: str, range_id: str, expected_slots: int | None = None,
    expected_tier_b_metadata: dict[str, Any] | None = None,
    expected_execution: dict[str, int] | None = None,
    expected_tier_b_metadata_source: dict[str, Any] | None = None,
    expected_runtime_config_sha256: str | None = None,
) -> dict[str, Any]:
    import pyarrow.parquet as pq

    manifest_path = path / "j1_range_manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"completed range is missing its atomic manifest: {manifest_path}")
    manifest = read_json(manifest_path)
    if manifest.get("status") != "done" or manifest.get("plan_sha256") != plan_hash or manifest.get("range_id") != range_id:
        raise ValueError(f"completed range manifest identity/status mismatch: {manifest_path}")
    if expected_execution is not None and manifest.get("execution") != expected_execution:
        raise ValueError(f"range execution settings mismatch: {manifest_path}")
    if (expected_tier_b_metadata_source is not None
            and manifest.get("tier_b_metadata_source") != expected_tier_b_metadata_source):
        raise ValueError(f"Tier-B metadata source mismatch: {manifest_path}")
    if (expected_runtime_config_sha256 is not None
            and manifest.get("runtime_config_sha256") != expected_runtime_config_sha256):
        raise ValueError(f"runtime config checksum mismatch: {manifest_path}")
    child_manifest = path / "manifest.json"
    if not child_manifest.is_file() or sha256_file(child_manifest) != manifest.get("run_pilot_manifest_sha256"):
        raise ValueError(f"run_pilot manifest missing or checksum mismatch: {child_manifest}")
    child_manifest_data = read_json(child_manifest)
    qc_path = path / "qc.json"
    if not qc_path.is_file() or sha256_file(qc_path) != manifest.get("run_pilot_qc_sha256"):
        raise ValueError(f"run_pilot QC missing or checksum mismatch: {qc_path}")
    qc = read_json(qc_path)
    expected = int(manifest.get("requested_slots", -1))
    if expected <= 0 or (expected_slots is not None and expected != expected_slots):
        raise ValueError(f"range manifest requested_slots mismatch: {manifest_path}")
    if child_manifest_data.get("status") != "complete" or qc.get("status") != "complete":
        raise ValueError(f"range child manifest/QC is not complete: {manifest_path}")
    if expected_tier_b_metadata is not None:
        if (child_manifest_data.get("schema_version") != "1.1.0"
                or child_manifest_data.get("parser_version") != "solmev-run-pilot/1.1.0"):
            raise ValueError(f"Tier-B parser/schema provenance mismatch: {child_manifest}")
        for label, payload in (("range", manifest), ("child manifest", child_manifest_data), ("child QC", qc)):
            actual = payload.get("tier_b_metadata")
            if not isinstance(actual, dict):
                raise ValueError(f"{label} is missing Tier-B metadata: {manifest_path}")
            for name in TIER_B_ROW_METADATA_FIELDS:
                wanted, value = expected_tier_b_metadata.get(name), actual.get(name)
                if isinstance(wanted, (float, int)) and isinstance(value, (float, int)):
                    if abs(float(value) - float(wanted)) > 1e-12:
                        raise ValueError(f"{label} Tier-B {name} mismatch: {manifest_path}")
                elif value != wanted:
                    raise ValueError(f"{label} Tier-B {name} mismatch: {manifest_path}")
    if int(qc.get("slot_count_requested", -1)) != expected:
        raise ValueError(f"run_pilot QC slot count mismatch: {qc_path}")
    epoch = int(manifest.get("epoch", -1))
    start = int(manifest.get("start_slot", -1))
    end = int(manifest.get("end_slot_exclusive", -1))
    child_range = child_manifest_data.get("slot_range") or {}
    if (epoch < 0 or end <= start or int(child_manifest_data.get("epoch", -1)) != epoch
            or int(child_range.get("start_inclusive", -1)) != start
            or int(child_range.get("end_inclusive", -1)) != end - 1
            or int(child_range.get("slot_count", -1)) != expected):
        raise ValueError(f"run_pilot manifest slot range does not match its J1 range: {manifest_path}")
    if (int(qc.get("epoch", -1)) != epoch
            or int(qc.get("slot_start_inclusive", -1)) != start
            or int(qc.get("slot_end_inclusive", -1)) != end - 1
            or qc.get("slots_index_getBlocks_match") is not True):
        raise ValueError(f"run_pilot QC range/source-index comparison mismatch: {qc_path}")
    if not isinstance(manifest.get("parquet"), dict) or not manifest["parquet"]:
        raise ValueError(f"range manifest has no Parquet artifacts: {manifest_path}")
    worker_log = path / "worker.log"
    if not worker_log.is_file() or sha256_file(worker_log) != manifest.get("worker_log_sha256"):
        raise ValueError(f"worker log missing or checksum mismatch: {worker_log}")
    child_parquet = child_manifest_data.get("parquet")
    if not isinstance(child_parquet, dict):
        raise ValueError(f"run_pilot manifest has no Parquet inventory: {child_manifest}")
    wrapper_names = {Path(item["path"]).name for item in manifest["parquet"].values()}
    child_names = {Path(item["path"]).name for item in child_parquet.values()}
    if wrapper_names != child_names:
        raise ValueError(f"wrapper and run_pilot Parquet inventories differ: {manifest_path}")
    for artifact in manifest.get("parquet", {}).values():
        relpath = Path(artifact["path"])
        if relpath.is_absolute() or len(relpath.parts) != 1 or relpath.name in (".", ".."):
            raise ValueError(f"range manifest contains an unsafe artifact path: {artifact['path']}")
        artifact_path = path / relpath
        if not artifact_path.is_file() or artifact_path.stat().st_size != artifact["bytes"]:
            raise ValueError(f"Parquet file missing or size mismatch: {artifact_path}")
        if sha256_file(artifact_path) != artifact["sha256"]:
            raise ValueError(f"Parquet SHA-256 mismatch: {artifact_path}")
        if pq.read_metadata(artifact_path).num_rows != artifact["rows"]:
            raise ValueError(f"Parquet row count mismatch: {artifact_path}")
        if expected_tier_b_metadata is not None:
            verify_tier_b_parquet(artifact_path, expected_tier_b_metadata)
        child_item = child_parquet.get(artifact_path.stem)
        if (not child_item or child_item.get("path") != artifact_path.name
                or int(child_item.get("rows", -1)) != artifact["rows"]
                or child_item.get("sha256") != artifact["sha256"]):
            raise ValueError(f"Parquet wrapper does not match run_pilot manifest: {artifact_path}")
    return manifest


def prepare_range_config(
    item: dict[str, Any], data_root: Path, plan_hash: str, *,
    fetch_workers: int | None = None,
    fetch_batch_size_slots: int | None = None,
) -> tuple[Path, str]:
    config_path = source_config_path(item["source_config"])
    if sha256_file(config_path) != item["source_config_sha256"]:
        raise ValueError(f"pinned source config changed after planning: {config_path}")
    config = read_json(config_path)
    if int(config.get("epoch", -1)) != int(item["epoch"]):
        raise ValueError(f"source config epoch changed for range {item['range_id']}")
    start = int(item["start_slot"])
    end = int(item["end_slot_exclusive"])
    config.setdefault("source_index_start_slot", int(config["start_slot"]))
    config.setdefault("source_index_end_slot_exclusive", int(config["end_slot_exclusive"]))
    config["start_slot"] = start
    config["end_slot_exclusive"] = end
    config["expected_window_slots"] = end - start
    config["source_slots_index_path"] = str(
        data_root / "raw" / f"epoch={item['epoch']}" / f"epoch-{item['epoch']}.slots.txt"
    )
    tier_b_metadata = tier_b_metadata_from_item(item)
    if tier_b_metadata is not None:
        config["tier_b_metadata"] = {
            **tier_b_metadata,
            "epoch": int(item["epoch"]),
            "window_start_slot": start,
            "window_end_slot_exclusive": end,
            "cluster_size_slots": int(end - start),
        }
    metadata_source = item.get("tier_b_metadata_source")
    if isinstance(metadata_source, dict):
        config["tier_b_metadata_source"] = metadata_source
    if fetch_workers is not None:
        if fetch_workers < 1:
            raise ValueError("fetch_workers must be positive")
        config["fetch_workers"] = fetch_workers
    if fetch_batch_size_slots is not None:
        if fetch_batch_size_slots < 1:
            raise ValueError("fetch_batch_size_slots must be positive")
        config["fetch_batch_size_slots"] = fetch_batch_size_slots
    config_dir = data_root / "raw" / "j1" / "configs" / f"plan={plan_hash}"
    config_file = config_dir / f"{item['range_id']}.json"
    encoded = json_bytes(config)
    if config_file.exists():
        if config_file.read_bytes() != encoded:
            raise FileExistsError(f"runtime config differs from existing pinned file: {config_file}")
    else:
        atomic_json(config_file, config)
    return config_file, sha256_bytes(encoded)


def run_one_range(
    item: dict[str, Any], *, plan_hash: str, unit_id: str, data_root: Path,
    attempt: int, max_attempts: int, max_present_blocks: int | None = None,
    fetch_workers: int | None = None,
    fetch_batch_size_slots: int | None = None,
    compact_dex_mode: bool = False,
) -> dict[str, Any]:
    import pyarrow.parquet as pq

    final_dir = range_output_dir(data_root, plan_hash, item)
    if final_dir.exists():
        runtime_config_path = (
            data_root / "raw" / "j1" / "configs" / f"plan={plan_hash}" / f"{item['range_id']}.json"
        )
        expected_runtime_config_sha256 = (
            sha256_file(runtime_config_path) if runtime_config_path.is_file() else None
        )
        expected_execution = None
        if fetch_workers is not None and fetch_batch_size_slots is not None:
            expected_execution = {
                "fetch_workers": fetch_workers,
                "fetch_batch_size_slots": fetch_batch_size_slots,
            }
        manifest = verify_range_output(
            final_dir, plan_hash, item["range_id"], item["requested_slots"],
            tier_b_metadata_from_item(item), expected_execution,
            item.get("tier_b_metadata_source"), expected_runtime_config_sha256,
        )
        return {
            "range_id": item["range_id"], "status": "already_complete",
            "manifest_sha256": sha256_file(final_dir / "j1_range_manifest.json"),
            "runtime_config_sha256": manifest.get("runtime_config_sha256"),
            "path": str(final_dir), "rows": manifest["parquet"],
        }

    config_file, config_sha = prepare_range_config(
        item, data_root, plan_hash,
        fetch_workers=fetch_workers,
        fetch_batch_size_slots=fetch_batch_size_slots,
    )
    runtime_config = read_json(config_file)
    effective_workers = max(1, int(runtime_config.get("fetch_workers", 8)))
    effective_batch_size = int(runtime_config.get(
        "fetch_batch_size_slots", max(effective_workers, effective_workers * 2)
    ))
    stage_parent = data_root / "derived" / "j1_ranges" / ".staging" / f"plan={plan_hash}"
    stage_parent.mkdir(parents=True, exist_ok=True)
    stage_dir = stage_parent / f"{item['range_id']}.attempt={attempt}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    if stage_dir.exists():
        raise FileExistsError(f"unique staging output unexpectedly exists: {stage_dir}")

    data_tool_path = data_root / "tools" / "faithful-cli"
    bundled_tool_path = PROJECT_ROOT / "pipeline" / "build" / "faithful-cli"
    tool_path = data_tool_path if data_tool_path.is_file() else bundled_tool_path
    command = [
        sys.executable, str(RUN_PILOT), "--config", str(config_file),
        "--data-root", str(data_root), "--output-dir", str(stage_dir), "--tool-path", str(tool_path),
    ]
    if max_present_blocks is not None:
        command.extend(["--max-present-blocks", str(max_present_blocks)])
    if compact_dex_mode:
        command.append("--compact-dex-mode")
    completed = subprocess.run(command, cwd=PROJECT_ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    if not stage_dir.exists():
        stage_dir.mkdir(parents=True, exist_ok=True)
    log_path = stage_dir / "worker.log"
    log_path.write_text(completed.stdout or "", encoding="utf-8")
    if completed.returncode != 0:
        atomic_json(stage_dir / "attempt-failure.json", {
            "schema_version": "j1.range-attempt.v1",
            "status": "failed" if attempt >= max_attempts else "retry",
            "plan_sha256": plan_hash,
            "unit_id": unit_id,
            "range_id": item["range_id"],
            "attempt": attempt,
            "max_attempts": max_attempts,
            "exit_code": completed.returncode,
            "command": command,
            "log_sha256": sha256_file(log_path),
            "failed_at_utc": utc_now(),
        })
        raise RuntimeError(f"run_pilot failed for {item['range_id']} with exit code {completed.returncode}; kept {stage_dir}")

    child_manifest_path = stage_dir / "manifest.json"
    child_qc_path = stage_dir / "qc.json"
    if not child_manifest_path.is_file() or not child_qc_path.is_file():
        raise RuntimeError(f"run_pilot returned success without manifest/qc for {item['range_id']}; kept {stage_dir}")
    child_manifest = read_json(child_manifest_path)
    child_qc = read_json(child_qc_path)
    if child_manifest.get("status") != "complete" or child_qc.get("status") != "complete":
        raise RuntimeError(f"run_pilot output is not complete for {item['range_id']}; kept {stage_dir}")
    if int(child_qc.get("slot_count_requested", -1)) != int(item["requested_slots"]):
        raise RuntimeError(f"run_pilot requested slot count differs for {item['range_id']}; kept {stage_dir}")

    parquet_artifacts: dict[str, Any] = {}
    for path in sorted(stage_dir.glob("*.parquet")):
        parquet_artifacts[path.name] = {
            "path": path.name,
            "rows": pq.read_metadata(path).num_rows,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
    if not parquet_artifacts:
        raise RuntimeError(f"run_pilot produced no Parquet files for {item['range_id']}; kept {stage_dir}")
    wrapper_manifest = {
        "schema_version": "j1.range-manifest.v1",
        "status": "done",
        "plan_sha256": plan_hash,
        "unit_id": unit_id,
        "range_id": item["range_id"],
        "cohort_id": item["cohort_id"],
        "stratum": item["stratum"],
        "epoch": item["epoch"],
        "start_slot": item["start_slot"],
        "end_slot_exclusive": item["end_slot_exclusive"],
        "requested_slots": item["requested_slots"],
        "window_ids": item["window_ids"],
        "sampling_probability": item["sampling_probability"],
        "sampling_cluster_id": item["sampling_cluster_id"],
        "cluster_id": item.get("cluster_id"),
        "epoch_inclusion_probability": item.get("epoch_inclusion_probability"),
        "cluster_inclusion_probability": item.get("cluster_inclusion_probability"),
        "is_buffer": item.get("is_buffer"),
        "tier_b_metadata": tier_b_metadata_from_item(item),
        "tier_b_metadata_source": item.get("tier_b_metadata_source"),
        "schema_version": child_manifest.get("schema_version"),
        "parser_version": child_manifest.get("parser_version"),
        "source_car_cid": (child_manifest.get("source") or {}).get("car_cid"),
        "source_config": item["source_config"],
        "source_config_sha256": item["source_config_sha256"],
        "runtime_config_sha256": config_sha,
        "execution": {
            "fetch_workers": effective_workers,
            "fetch_batch_size_slots": effective_batch_size,
        },
        "run_pilot_manifest_sha256": sha256_file(child_manifest_path),
        "run_pilot_qc_sha256": sha256_file(child_qc_path),
        "worker_log_sha256": sha256_file(log_path),
        "parquet": parquet_artifacts,
        "completed_at_utc": utc_now(),
    }
    atomic_json(stage_dir / "j1_range_manifest.json", wrapper_manifest)
    final_dir.parent.mkdir(parents=True, exist_ok=True)
    if final_dir.exists():
        raise FileExistsError(f"refusing to replace completed range output: {final_dir}")
    os.replace(stage_dir, final_dir)
    verified = verify_range_output(
        final_dir, plan_hash, item["range_id"], item["requested_slots"],
        tier_b_metadata_from_item(item), {
            "fetch_workers": effective_workers,
            "fetch_batch_size_slots": effective_batch_size,
        }, item.get("tier_b_metadata_source"),
        config_sha,
    )
    return {
        "range_id": item["range_id"], "status": "done",
        "manifest_sha256": sha256_file(final_dir / "j1_range_manifest.json"),
        "runtime_config_sha256": config_sha,
        "path": str(final_dir), "rows": verified["parquet"],
    }


def find_plan_range(plan: dict[str, Any], range_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    matches = [
        (unit, item)
        for unit in plan["units"]
        for item in unit["ranges"]
        if item["range_id"] == range_id
    ]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one planned range {range_id!r}; found {len(matches)}")
    return matches[0]


def enrich_sampled_tier_b_range(
    item: dict[str, Any], *, source_window_plan_path: Path,
    expected_source_window_plan_sha256: str, sampling_manifest: dict[str, Any],
    sampling_manifest_path: Path, sampling_manifest_sha256: str,
) -> dict[str, Any]:
    """Recover row-level Tier-B weights from the exact frozen manifest, without editing the plan."""
    if item.get("cohort_id") != "tier-b-sampled":
        raise ValueError("only sampled Tier-B windows can be enriched for run-range")
    source_sha = sha256_file(source_window_plan_path)
    if source_sha != expected_source_window_plan_sha256:
        raise ValueError("source-window plan SHA-256 differs from the frozen job plan")
    source_plan = read_json(source_window_plan_path)
    window_ids = item.get("window_ids")
    if not isinstance(window_ids, list) or len(window_ids) != 1:
        raise ValueError("one 64-slot Tier-B range must reference exactly one frozen source window")
    windows = [row for row in source_plan.get("windows", []) if row.get("window_id") == window_ids[0]]
    if len(windows) != 1:
        raise ValueError(f"expected exactly one source window {window_ids[0]!r}; found {len(windows)}")
    window = windows[0]
    for field in ("epoch", "start_slot", "end_slot_exclusive", "cohort_id", "stratum"):
        if window.get(field) != item.get(field):
            raise ValueError(f"frozen source window {field} differs from the J1 range")
    if window.get("sampling_cluster_id") != item.get("sampling_cluster_id"):
        raise ValueError("frozen source-window sampling_cluster_id differs from the J1 range")
    if window.get("cohort_id") != "tier-b-sampled":
        raise ValueError("frozen source window is not a sampled Tier-B window")
    if int(item.get("requested_slots", -1)) != 64 or int(item["end_slot_exclusive"]) - int(item["start_slot"]) != 64:
        raise ValueError("run-range is limited to one 64-slot source window")

    sampling_cluster_id = window.get("sampling_cluster_id")
    match = re.fullmatch(r"tier-b:e(?P<epoch>\d+):c(?P<cluster>\d+)", str(sampling_cluster_id))
    if match is None:
        raise ValueError("source window has an invalid Tier-B sampling_cluster_id")
    epoch, cluster = int(match.group("epoch")), int(match.group("cluster"))
    if epoch != int(item["epoch"]):
        raise ValueError("source window sampling_cluster_id epoch differs from the range")

    design = sampling_manifest.get("sampling_design") or {}
    selected_epochs = sampling_manifest.get("selected_epochs") or []
    if (sampling_manifest.get("schema_version") != "m2-02.tier-b-sampling.v1"
            or int(design.get("seed", -1)) != 20261113
            or design.get("seed_namespace") != "SolanaMEV-M2-02-v1"
            or int(design.get("cluster_size_slots", -1)) != 64
            or int(design.get("requested_epoch_count", -1)) != 40
            or len(selected_epochs) != 40):
        raise ValueError("sampling manifest does not match the frozen seed-20261113 / 40-epoch / 64-slot design")
    if abs(float(design.get("cluster_fraction_within_selected_epoch", -1)) - 0.1) > 1e-12:
        raise ValueError("sampling manifest cluster fraction is not the frozen 10% design")

    epoch_rows = [
        row for row in selected_epochs
        if int(row.get("epoch", -1)) == epoch and row.get("stratum_id") == item.get("stratum")
    ]
    if len(epoch_rows) != 1:
        raise ValueError("sampling manifest does not uniquely contain the selected epoch and stratum")
    epoch_row = epoch_rows[0]
    cluster_runs = epoch_row.get("sampled_cluster_runs") or []
    containing_runs = [
        run for run in cluster_runs
        if int(run["cluster_start_inclusive"]) <= cluster < int(run["cluster_end_exclusive"])
    ]
    buffer_runs = epoch_row.get("buffer_cluster_runs") or []
    if (len(containing_runs) != 1 or any(
            int(run["cluster_start_inclusive"]) <= cluster < int(run["cluster_end_exclusive"])
            for run in buffer_runs)):
        raise ValueError("cluster is not uniquely in the frozen sample or is marked as a boundary buffer")
    run = containing_runs[0]
    cluster_size = int(design["cluster_size_slots"])
    run_start = int(run["cluster_start_inclusive"])
    expected_start = int(run["slot_start_inclusive"]) + (cluster - run_start) * cluster_size
    if int(item["start_slot"]) != expected_start or int(item["end_slot_exclusive"]) != expected_start + cluster_size:
        raise ValueError("sampled cluster slot boundaries do not match the frozen manifest")

    p_epoch = float(epoch_row["epoch_inclusion_probability"])
    p_cluster = float(epoch_row["cluster_inclusion_probability_given_epoch"])
    p_sample = float(epoch_row["overall_slot_inclusion_probability"])
    p_epoch_from_counts = (
        float(epoch_row["selected_epoch_count_in_stratum"])
        / float(epoch_row["frame_epoch_count_in_stratum"])
    )
    p_cluster_from_counts = (
        float(epoch_row["selected_cluster_count"])
        / float(epoch_row["cluster_count_in_epoch"])
    )
    if (abs(p_epoch - p_epoch_from_counts) > 1e-12
            or abs(p_cluster - p_cluster_from_counts) > 1e-12
            or abs(p_sample - p_epoch * p_cluster) > 1e-12
            or abs(float(window.get("sampling_probability", -1)) - p_sample) > 1e-12
            or abs(float(item.get("sampling_probability", -1)) - p_sample) > 1e-12):
        raise ValueError("frozen two-stage inclusion probabilities do not match the source window and J1 range")

    enriched = dict(item)
    enriched.update({
        "cluster_id": f"e{epoch}:c{cluster}",
        "epoch_inclusion_probability": p_epoch,
        "cluster_inclusion_probability": p_cluster,
        "is_buffer": False,
        "tier_b_metadata_source": {
            "schema_version": "m2-02.runtime-metadata-source.v1",
            "sampling_manifest": relative_config_path(sampling_manifest_path.resolve()),
            "sampling_manifest_sha256": sampling_manifest_sha256,
            "source_window_plan": relative_config_path(source_window_plan_path.resolve()),
            "source_window_plan_sha256": source_sha,
            "window_id": window["window_id"],
            "sampling_cluster_id": sampling_cluster_id,
            "mapping_rule": "frozen sampled_cluster_runs plus source-window slot boundaries",
        },
    })
    return enriched


def run_range(
    plan_path: Path, expected_plan_sha256: str, sampling_manifest_path: Path,
    expected_sampling_manifest_sha256: str, range_id: str,
    data_root: Path, max_attempts: int,
    fetch_batch_size_slots: int = 4,
) -> int:
    """Run one frozen 64-slot Tier-B sample range with a durable range checkpoint."""
    fetch_workers = 1
    validate_local_range_settings(fetch_workers, fetch_batch_size_slots)
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least one")

    plan = read_json(plan_path)
    plan_hash = validate_plan(plan)
    if plan_hash != expected_plan_sha256:
        raise ValueError(
            f"job plan SHA-256 does not match the frozen expected plan: {plan_hash}"
        )
    unit, item = find_plan_range(plan, range_id)
    sampling_manifest_path = sampling_manifest_path.resolve()
    sampling_manifest_sha256 = sha256_file(sampling_manifest_path)
    if sampling_manifest_sha256 != expected_sampling_manifest_sha256:
        raise ValueError("sampling manifest SHA-256 differs from its frozen expected value")
    item = enrich_sampled_tier_b_range(
        item,
        source_window_plan_path=source_config_path(plan["source_window_plan"]),
        expected_source_window_plan_sha256=plan["source_window_plan_sha256"],
        sampling_manifest=read_json(sampling_manifest_path),
        sampling_manifest_path=sampling_manifest_path,
        sampling_manifest_sha256=sampling_manifest_sha256,
    )

    data_root = data_root.resolve()
    range_unit_id = f"range-{safe_path_part(range_id)}"
    range_state_path, range_lock_path = state_paths(data_root, plan_hash, range_unit_id)
    parent_state_path, parent_lock_path = state_paths(data_root, plan_hash, unit["unit_id"])
    final_dir = range_output_dir(data_root, plan_hash, item)

    # Serialize against the parent J1 unit so a range run cannot race a unit run.
    with file_lock(parent_lock_path):
        with file_lock(range_lock_path):
            previous = read_json(range_state_path) if range_state_path.exists() else {}
            if previous and (
                previous.get("schema_version") != "j1.range-checkpoint.v1"
                or previous.get("plan_sha256") != plan_hash
                or previous.get("range_id") != range_id
            ):
                raise ValueError(f"range checkpoint identity mismatch: {range_state_path}")

            parent_state = read_json(parent_state_path) if parent_state_path.exists() else {}
            if parent_state.get("status") == "running":
                raise RuntimeError(f"parent J1 unit checkpoint is still marked running: {parent_state_path}")

            if final_dir.exists():
                result = run_one_range(
                    item, plan_hash=plan_hash, unit_id=range_unit_id,
                    data_root=data_root, attempt=max(1, int(previous.get("attempts", 0))),
                    max_attempts=max_attempts, fetch_workers=fetch_workers,
                    fetch_batch_size_slots=fetch_batch_size_slots,
                )
                if previous and previous.get("runtime_config_sha256") not in (None, result.get("runtime_config_sha256")):
                    raise ValueError("completed range checkpoint runtime config does not match its output")
                if parent_state.get("status") == "done" and result.get("status") != "already_complete":
                    raise ValueError("parent unit is marked done but range output is not already complete")
                if previous:
                    previous.update({
                        "status": "done",
                        "result": result,
                        "completed_at_utc": previous.get("completed_at_utc") or utc_now(),
                        "updated_at_utc": utc_now(),
                    })
                    atomic_json(range_state_path, previous)
                print(json.dumps({"status": "already_complete", **result}, ensure_ascii=False, indent=2))
                return 0

            if parent_state.get("status") == "done":
                raise ValueError(f"parent J1 unit is done but range output is missing: {final_dir}")
            if previous.get("status") == "done":
                raise ValueError(f"range checkpoint is done but output is missing: {final_dir}")

            config_file, config_sha = prepare_range_config(
                item, data_root, plan_hash,
                fetch_workers=fetch_workers,
                fetch_batch_size_slots=fetch_batch_size_slots,
            )
            if previous.get("runtime_config_sha256") not in (None, config_sha):
                raise ValueError(f"range checkpoint runtime config changed: {range_state_path}")

            attempt = int(previous.get("attempts", 0)) + 1
            if attempt > max_attempts:
                raise RuntimeError(f"range attempt budget exhausted ({max_attempts}): {range_state_path}")
            state: dict[str, Any] = {
                "schema_version": "j1.range-checkpoint.v1",
                "plan_sha256": plan_hash,
                "parent_unit_id": unit["unit_id"],
                "range_id": range_id,
                "source_config_sha256": item["source_config_sha256"],
                "runtime_config_sha256": config_sha,
                "tier_b_metadata_source": item["tier_b_metadata_source"],
                "fetch_workers": fetch_workers,
                "fetch_batch_size_slots": fetch_batch_size_slots,
                "requested_slots": int(item["requested_slots"]),
                "status": "running",
                "attempts": attempt,
                "max_attempts": max_attempts,
                "started_at_utc": previous.get("started_at_utc") or utc_now(),
                "last_attempt_started_at_utc": utc_now(),
                "updated_at_utc": utc_now(),
            }
            atomic_json(range_state_path, state)
            try:
                result = run_one_range(
                    item, plan_hash=plan_hash, unit_id=range_unit_id,
                    data_root=data_root, attempt=attempt, max_attempts=max_attempts,
                    fetch_workers=fetch_workers,
                    fetch_batch_size_slots=fetch_batch_size_slots,
                )
            except Exception as error:
                state.update({
                    "status": "failed" if attempt >= max_attempts else "retry",
                    "failure": {"type": type(error).__name__, "message": str(error)},
                    "updated_at_utc": utc_now(),
                })
                atomic_json(range_state_path, state)
                print(json.dumps(state, ensure_ascii=False, indent=2), file=sys.stderr)
                return 2

            state.update({
                "status": "done",
                "result": result,
                "completed_at_utc": utc_now(),
                "updated_at_utc": utc_now(),
            })
            atomic_json(range_state_path, state)
            print(json.dumps(state, ensure_ascii=False, indent=2))
            return 0


def run_unit(
    plan_path: Path, task_id: int, data_root: Path, max_attempts: int,
    test_stop_after_present_blocks_on_first_attempt: int | None = None,
    compact_dex_mode: bool = False,
    fetch_workers: int | None = None,
) -> int:
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least one")
    if (test_stop_after_present_blocks_on_first_attempt is not None
            and test_stop_after_present_blocks_on_first_attempt < 1):
        raise ValueError("test interruption limit must be positive")
    plan = read_json(plan_path)
    plan_hash = validate_plan(plan)
    if task_id < 0 or task_id >= len(plan["units"]):
        raise IndexError(f"array task ID {task_id} is outside [0, {len(plan['units'])})")
    unit = plan["units"][task_id]
    if int(unit.get("index", -1)) != task_id:
        raise ValueError("array task ID does not match the unit index in the plan")
    data_root = data_root.resolve()
    state_path, lock_path = state_paths(data_root, plan_hash, unit["unit_id"])
    with file_lock(lock_path):
        previous = read_json(state_path) if state_path.exists() else {}
        if previous and previous.get("plan_sha256") != plan_hash:
            raise ValueError(f"checkpoint belongs to a different plan: {state_path}")
        if previous.get("status") == "done":
            results = [verify_range_output(
                range_output_dir(data_root, plan_hash, item), plan_hash,
                item["range_id"], item["requested_slots"], tier_b_metadata_from_item(item)
            ) for item in unit["ranges"]]
            print(json.dumps({"status": "already_complete", "unit_id": unit["unit_id"], "verified_ranges": len(results)}, indent=2))
            return 0

        attempt = int(previous.get("attempts", 0)) + 1
        state: dict[str, Any] = {
            "schema_version": "j1.unit-checkpoint.v1",
            "plan_sha256": plan_hash,
            "task_id": task_id,
            "unit_id": unit["unit_id"],
            "status": "running",
            "attempts": attempt,
            "max_attempts": max_attempts,
            "requested_slots": unit["requested_slots"],
            "range_states": [],
            "started_at_utc": previous.get("started_at_utc") or utc_now(),
            "last_attempt_started_at_utc": utc_now(),
            "updated_at_utc": utc_now(),
        }
        atomic_json(state_path, state)
        completed_ranges: list[dict[str, Any]] = []
        try:
            for item in unit["ranges"]:
                try:
                    result = run_one_range(
                        item, plan_hash=plan_hash, unit_id=unit["unit_id"],
                        data_root=data_root, attempt=attempt, max_attempts=max_attempts,
                        max_present_blocks=(test_stop_after_present_blocks_on_first_attempt if attempt == 1 else None),
                        compact_dex_mode=compact_dex_mode,
                        fetch_workers=fetch_workers,
                        fetch_batch_size_slots=(fetch_workers * 2 if fetch_workers else None),
                    )
                except Exception as error:
                    state.update({
                        "status": "failed" if attempt >= max_attempts else "retry",
                        "failure": {"type": type(error).__name__, "message": str(error), "range_id": item["range_id"]},
                        "attempts_remaining": max(0, max_attempts - attempt),
                        "range_states": completed_ranges,
                        "updated_at_utc": utc_now(),
                    })
                    atomic_json(state_path, state)
                    raise
                completed_ranges.append(result)
                state["range_states"] = completed_ranges
                state["updated_at_utc"] = utc_now()
                atomic_json(state_path, state)
        except Exception:
            print(json.dumps(read_json(state_path), ensure_ascii=False, indent=2), file=sys.stderr)
            return 2

        state.update({
            "status": "done",
            "range_states": completed_ranges,
            "completed_at_utc": utc_now(),
            "updated_at_utc": utc_now(),
        })
        atomic_json(state_path, state)
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0


def pending_ids(plan_path: Path, data_root: Path) -> list[int]:
    plan = read_json(plan_path)
    plan_hash = validate_plan(plan)
    pending = []
    for unit in plan["units"]:
        state_path, _ = state_paths(data_root, plan_hash, unit["unit_id"])
        state = read_json(state_path) if state_path.exists() else {}
        if state.get("status") != "done":
            pending.append(int(unit["index"]))
    return pending


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    plan_parser = subparsers.add_parser("plan", help="compile versioned source windows into bounded array units")
    plan_parser.add_argument("--input", type=Path, required=True)
    plan_parser.add_argument("--output", type=Path, required=True)
    plan_parser.add_argument("--unit-slots", type=int, default=DEFAULT_UNIT_SLOTS)
    plan_parser.add_argument("--max-ranges-per-unit", type=int, default=DEFAULT_MAX_RANGES)
    count_parser = subparsers.add_parser("count", help="print array unit count")
    count_parser.add_argument("--plan", type=Path, required=True)
    pending_parser = subparsers.add_parser("pending-ids", help="print array indexes not checkpointed as done")
    pending_parser.add_argument("--plan", type=Path, required=True)
    pending_parser.add_argument("--data-root", type=Path, required=True)
    run_parser = subparsers.add_parser("run-unit", help="run/resume one array task ID")
    run_parser.add_argument("--plan", type=Path, required=True)
    run_parser.add_argument("--task-id", type=int, required=True)
    run_parser.add_argument("--data-root", type=Path, required=True)
    run_parser.add_argument("--max-attempts", type=int, default=3)
    run_parser.add_argument(
        "--test-stop-after-present-blocks-on-first-attempt", type=int,
        help="test-only interruption hook used to verify checkpoint/resume; omit for real collection",
    )
    run_parser.add_argument(
        "--compact-dex-mode", action="store_true",
        help="stream blocks without raw .json.gz cache and keep only DEX/token/Jito-relevant tx rows + swaps + slots",
    )
    run_parser.add_argument("--fetch-workers", type=int, default=None, help="override fetch worker threads (batch size = 2x)")
    range_parser = subparsers.add_parser(
        "run-range", help="run/resume exactly one frozen 64-slot Tier-B sampled range locally"
    )
    range_parser.add_argument("--plan", type=Path, required=True)
    range_parser.add_argument("--expected-plan-sha256", required=True)
    range_parser.add_argument("--sampling-manifest", type=Path, required=True)
    range_parser.add_argument("--expected-sampling-manifest-sha256", required=True)
    range_parser.add_argument("--range-id", required=True)
    range_parser.add_argument("--data-root", type=Path, required=True)
    range_parser.add_argument("--max-attempts", type=int, default=3)
    range_parser.add_argument("--fetch-batch-size-slots", type=int, choices=(2, 3, 4), default=4)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.command == "plan":
            result = plan_ranges(args.input.resolve(), args.output.resolve(), args.unit_slots, args.max_ranges_per_unit)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "count":
            plan = read_json(args.plan)
            validate_plan(plan)
            print(len(plan["units"]))
            return 0
        if args.command == "pending-ids":
            print(",".join(str(value) for value in pending_ids(args.plan, args.data_root)))
            return 0
        if args.command == "run-unit":
            return run_unit(
                args.plan.resolve(), args.task_id, args.data_root, args.max_attempts,
                args.test_stop_after_present_blocks_on_first_attempt,
                compact_dex_mode=bool(args.compact_dex_mode),
                fetch_workers=args.fetch_workers,
            )
        if args.command == "run-range":
            return run_range(
                args.plan.resolve(), args.expected_plan_sha256,
                args.sampling_manifest.resolve(), args.expected_sampling_manifest_sha256,
                args.range_id, args.data_root,
                args.max_attempts, args.fetch_batch_size_slots,
            )
        raise AssertionError(args.command)
    except Exception as error:  # report a machine-readable failure to the Slurm log
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
