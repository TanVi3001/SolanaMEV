#!/usr/bin/env python3
"""Check Tier-A CAR/index availability without downloading CAR bodies."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from car_reader import load_source_slots, verify_remote_car


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MEASUREMENT = PROJECT_ROOT / "validation" / "m1-05-tier-a-car-sizes-20261113.json"
DEFAULT_TEMPLATE_CONFIG = PROJECT_ROOT / "pipeline" / "configs" / "pilot-epoch1064.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "pipeline" / "evidence" / "m2-01" / "source-preflight-20261113.json"
EXPECTED_EPOCHS = [854, 1020, 1024, 1037, 1053, 1064]
DRAFT_LABELS = {
    854: "Epoch containing 2025-09-25 in the M1-05 finalized-RPC date mapping; not a validator-level BAM treatment date.",
    1020: "Candidate listed in the Todo/M2 draft; exact protocol role and treatment date remain unverified.",
    1024: "Candidate listed in the Todo/M2 draft; exact protocol role and treatment date remain unverified.",
    1037: "Candidate listed in the Todo/M2 draft; exact protocol role and treatment date remain unverified.",
    1053: "Candidate listed in the Todo/M2 draft; exact protocol role and treatment date remain unverified.",
    1064: "Candidate listed for Alpenglow in the Todo/M2 draft; activation and treatment timing remain unverified.",
}
MAX_INDEX_BYTES = 32 * 1024 * 1024
MIN_FREE_BYTES = 1 * 1024 * 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
        temp = Path(handle.name)
        handle.write((json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def locate_existing_index(data_root: Path, epoch: int) -> Path | None:
    standard = data_root / "raw" / f"epoch={epoch}" / f"epoch-{epoch}.slots.txt"
    if standard.is_file():
        return standard
    m1_pilot = data_root / "raw" / f"epoch={epoch}" / "slot_range=459648000-459649999" / f"epoch-{epoch}.slots.txt"
    if m1_pilot.is_file():
        return m1_pilot
    schedule_root = data_root / "raw" / "leader-schedule" / f"epoch={epoch}"
    if schedule_root.is_dir():
        for generation in sorted(schedule_root.glob("generation=*")):
            candidate = generation / f"{epoch}.slots.txt"
            if candidate.is_file():
                return candidate
    return None


def place_shared_index(source: Path, target: Path) -> tuple[Path, bool]:
    if target.is_file():
        return target, False
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + f".{os.getpid()}.tmp")
    with source.open("rb") as src, temp.open("xb") as dst:
        shutil.copyfileobj(src, dst, 8 << 20)
        dst.flush()
        os.fsync(dst.fileno())
    os.replace(temp, target)
    if sha256_file(source) != sha256_file(target):
        raise ValueError(f"copied slot-index checksum mismatch: {source} -> {target}")
    return target, True


def write_source_config(
    *, epoch: int, car_entry: dict[str, Any], template: dict[str, Any],
    start_slot: int, end_slot_exclusive: int, target: Path,
) -> str:
    payload = dict(template)
    payload.update({
        "schema_version": "1.0.0",
        "network": "mainnet",
        "epoch": epoch,
        "start_slot": start_slot,
        "end_slot_exclusive": end_slot_exclusive,
        "source_base_url": f"https://files.old-faithful.net/{epoch}",
        "car_cid": car_entry["cid"],
        "car_sha256": car_entry["published_sha256"],
        "car_size_bytes": int(car_entry["content_length_bytes"]),
    })
    # The epoch config selects no M2 window. The J1 planner fills each bounded
    # range only after the source-window manifest has been reviewed.
    payload.pop("expected_window_slots", None)
    if target.exists():
        if json.loads(target.read_text(encoding="utf-8")) != payload:
            raise FileExistsError(f"refusing to replace different epoch source config: {target}")
    else:
        atomic_json(target, payload)
    return sha256_file(target)


def run(args: argparse.Namespace) -> dict[str, Any]:
    data_root = args.data_root.expanduser().resolve()
    measurement_path = args.measurement.expanduser().resolve()
    template_path = args.template_config.expanduser().resolve()
    output_path = args.output.expanduser().resolve()
    data_root.mkdir(parents=True, exist_ok=True)
    free_before = shutil.disk_usage(data_root).free
    min_free = int(args.min_free_gib * 1024**3)
    if free_before < min_free:
        raise OSError(f"data filesystem free space {free_before} bytes is below the {min_free}-byte safety floor")

    measurement = json.loads(measurement_path.read_text(encoding="utf-8"))
    template = json.loads(template_path.read_text(encoding="utf-8"))
    epoch_schedule = measurement["epoch_schedule"]
    slots_per_epoch = int(epoch_schedule["slots_per_epoch"])
    first_normal_epoch = int(epoch_schedule["first_normal_epoch"])
    first_normal_slot = int(epoch_schedule["first_normal_slot"])
    template_cli = template["faithful_cli"]
    entries = {int(row["epoch"]): row for row in measurement["car_measurements"]}
    missing = sorted(set(EXPECTED_EPOCHS) - set(entries))
    if missing:
        raise ValueError(f"Tier-A measurement is missing candidate epochs: {missing}")

    results: list[dict[str, Any]] = []
    configs_written: list[dict[str, Any]] = []
    for epoch in EXPECTED_EPOCHS:
        entry = entries[epoch]
        start_slot = first_normal_slot + (epoch - first_normal_epoch) * slots_per_epoch
        end_slot_exclusive = start_slot + slots_per_epoch
        config = {
            "epoch": epoch,
            "start_slot": start_slot,
            "end_slot_exclusive": end_slot_exclusive,
            "source_base_url": f"https://files.old-faithful.net/{epoch}",
            "car_cid": entry["cid"],
            "car_sha256": entry["published_sha256"],
            "car_size_bytes": int(entry["content_length_bytes"]),
            "faithful_cli": template_cli,
        }
        record: dict[str, Any] = {
            "epoch": epoch,
            "candidate_label_from_m1_05_or_todo": DRAFT_LABELS[epoch],
            "slot_range": {"start_inclusive": start_slot, "end_exclusive": end_slot_exclusive, "slot_count": slots_per_epoch},
            "car_url": f"https://files.old-faithful.net/{epoch}/epoch-{epoch}.car",
            "car_size_bytes_from_head_reference": int(entry["content_length_bytes"]),
            "full_car_body_downloaded": False,
        }
        try:
            metadata = verify_remote_car(config)
            record["car_metadata_and_header_check"] = {
                "status": "passed",
                "http_range_supported": metadata["http_range_supported"],
                "car_header_version": metadata["car_header_version"],
                "car_root_cid_matches": metadata["car_root_cid_matches"],
                "car_size_bytes_observed": metadata["car_size_bytes"],
                "published_sha256_matches_reference": metadata["source_published_sha256"] == entry["published_sha256"],
                "full_sha256_recomputed": False,
                "etag": metadata.get("source_etag"),
                "last_modified": metadata.get("source_last_modified"),
            }
            standard_path = data_root / "raw" / f"epoch={epoch}" / f"epoch-{epoch}.slots.txt"
            source_path = locate_existing_index(data_root, epoch)
            copied = False
            if source_path is not None and source_path.resolve() != standard_path.resolve():
                standard_path, copied = place_shared_index(source_path, standard_path)
            config["source_slots_index_path"] = str(standard_path)
            raw_dir = data_root / "raw" / f"epoch={epoch}" / f"slot_range={start_slot}-{end_slot_exclusive - 1}"
            slots, slots_sha, index_path = load_source_slots(config, raw_dir)
            index_bytes = index_path.stat().st_size
            if index_bytes > MAX_INDEX_BYTES:
                raise ValueError(f"slot index exceeds the {MAX_INDEX_BYTES}-byte preflight size limit")
            inside = [slot for slot in slots if start_slot <= slot < end_slot_exclusive]
            outside = [slot for slot in slots if slot < start_slot or slot >= end_slot_exclusive]
            if not inside or len(inside) > slots_per_epoch:
                raise ValueError(f"slot index has an implausible in-epoch row count: {len(inside)}")
            if len(slots) != len(set(slots)) or slots != sorted(slots):
                raise ValueError("slot index is not sorted and unique")
            record["slot_index"] = {
                "status": "format_and_range_validated",
                "path_relative_to_data_root": index_path.resolve().relative_to(data_root).as_posix(),
                "sha256": slots_sha,
                "bytes": index_bytes,
                "rows_total": len(slots),
                "rows_in_epoch": len(inside),
                "rows_outside_epoch_boundary": outside,
                "slots_without_archive_index_entry": slots_per_epoch - len(inside),
                "existing_index_reused_or_copied": source_path is not None,
                "copied_to_shared_j1_path": copied,
                "coverage_limit": "Index format/range verified; absence from this index is not distinguished between a skipped slot and an archive omission.",
            }
            config_path = PROJECT_ROOT / "pipeline" / "configs" / "m2-01" / f"epoch-{epoch}.json"
            config_sha = write_source_config(
                epoch=epoch, car_entry=entry, template=template,
                start_slot=start_slot, end_slot_exclusive=end_slot_exclusive,
                target=config_path,
            )
            config_relpath = config_path.relative_to(PROJECT_ROOT).as_posix()
            record["source_config"] = {"path": config_relpath, "sha256": config_sha}
            configs_written.append({"epoch": epoch, "path": config_relpath, "sha256": config_sha})
            record["status"] = "preflight_passed_candidate_only"
        except Exception as error:
            record["status"] = "preflight_failed"
            record["error"] = f"{type(error).__name__}: {error}"
        results.append(record)

    free_after = shutil.disk_usage(data_root).free
    passed = sum(record["status"] == "preflight_passed_candidate_only" for record in results)
    return {
        "schema_version": "m2-01.source-preflight.v1",
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": "candidate_sources_preflighted_not_collected" if passed == len(EXPECTED_EPOCHS) else "partial_source_preflight",
        "candidate_epoch_list": EXPECTED_EPOCHS,
        "candidate_list_source": {
            "path": measurement_path.relative_to(PROJECT_ROOT).as_posix()
            if measurement_path.is_relative_to(PROJECT_ROOT)
            else measurement_path.name,
            "sha256": sha256_file(measurement_path),
            "role": "M1-05 draft cost/source inventory; not final M2 window approval",
        },
        "epoch_schedule_source": {
            "slots_per_epoch": slots_per_epoch,
            "first_normal_epoch": first_normal_epoch,
            "first_normal_slot": first_normal_slot,
            "source_path": measurement_path.relative_to(PROJECT_ROOT).as_posix(),
        },
        "storage": {
            "filesystem_path": "project data root (machine path omitted)",
            "free_bytes_before": free_before,
            "free_bytes_after": free_after,
            "free_bytes_consumed": free_before - free_after,
            "minimum_free_space_guard_bytes": min_free,
            "CAR_bodies_downloaded": 0,
        },
        "full_epoch_cars_downloaded": False,
        "final_research_windows_selected": False,
        "requires_s01_scope_gate": True,
        "requires_s05_capacity_gate_before_full_collection": True,
        "source_configs": configs_written,
        "results": results,
        "interpretation": "Public CAR metadata/header and slot-index source preflight only. This does not establish protocol treatment dates, full CAR completeness, validator BAM adoption, or Tier-A scope; no epoch is marked collected.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True, help="project data root on the intended filesystem (E locally)")
    parser.add_argument("--measurement", type=Path, default=DEFAULT_MEASUREMENT)
    parser.add_argument("--template-config", type=Path, default=DEFAULT_TEMPLATE_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--min-free-gib", type=float, default=1.0)
    args = parser.parse_args()
    try:
        report = run(args)
        atomic_json(args.output.expanduser().resolve(), report)
        print(json.dumps({
            "status": report["status"],
            "passed_candidates": sum(row["status"] == "preflight_passed_candidate_only" for row in report["results"]),
            "candidate_count": len(report["results"]),
            "report": str(args.output.expanduser().resolve()),
            "free_bytes_after": report["storage"]["free_bytes_after"],
            "full_epoch_cars_downloaded": False,
        }, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "candidate_sources_preflighted_not_collected" else 2
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
