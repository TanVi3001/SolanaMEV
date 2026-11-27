#!/usr/bin/env python3
"""Preflight the 5 newly approved Tier-A pre-epochs (1019, 1023, 1036, 1052, 1063).

Performs metadata/HEAD, CAR header/range check, and slot-index validation only.
Never downloads CAR bodies.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

PIPELINE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PIPELINE_DIR.parent
sys.path.insert(0, str(PIPELINE_DIR))

from car_reader import load_source_slots, verify_remote_car
from epoch_preflight import (
    DEFAULT_TEMPLATE_CONFIG,
    MAX_INDEX_BYTES,
    atomic_json,
    locate_existing_index,
    place_shared_index,
    sha256_file,
    write_source_config,
)
from measure_tier_a_cars import measure_car

APPROVAL_PATH = PROJECT_ROOT / "validation" / "tier-a-window-approval-20261127.json"
PRIOR_PREFLIGHT_PATH = PIPELINE_DIR / "evidence" / "m2-01" / "source-preflight-20261113.json"
DATA_ROOT = PROJECT_ROOT / "data"
OUTPUT_PATH = PIPELINE_DIR / "evidence" / "m2-01" / "source-preflight-pre-epochs-20261127.json"
ROOT_URL = "https://files.old-faithful.net"
PRE_EPOCHS = [1019, 1023, 1036, 1052, 1063]


def main() -> int:
    approval = json.loads(APPROVAL_PATH.read_text(encoding="utf-8"))
    template = json.loads(DEFAULT_TEMPLATE_CONFIG.read_text(encoding="utf-8"))
    prior_preflight = json.loads(PRIOR_PREFLIGHT_PATH.read_text(encoding="utf-8"))
    slots_per_epoch = int(approval["source_evidence"]["epoch_schedule"]["slots_per_epoch"])
    first_normal_epoch = int(approval["source_evidence"]["epoch_schedule"]["first_normal_epoch"])
    first_normal_slot = int(approval["source_evidence"]["epoch_schedule"]["first_normal_slot"])

    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    free_before = shutil.disk_usage(DATA_ROOT).free

    results: list[dict[str, Any]] = []
    configs_written: list[dict[str, Any]] = []

    for epoch in PRE_EPOCHS:
        start_slot = first_normal_slot + (epoch - first_normal_epoch) * slots_per_epoch
        end_slot_exclusive = start_slot + slots_per_epoch
        measured = measure_car(epoch, ROOT_URL)
        record: dict[str, Any] = {
            "epoch": epoch,
            "role": "approved_tier_a_pre_epoch",
            "slot_range": {
                "start_inclusive": start_slot,
                "end_exclusive": end_slot_exclusive,
                "slot_count": slots_per_epoch,
            },
            "car_url": measured["car_url"],
            "car_size_bytes_from_head": measured["content_length_bytes"],
            "car_size_decimal_GB": measured["content_length_decimal_GB"],
            "car_size_GiB": measured["content_length_GiB"],
            "cid": measured["cid"],
            "published_sha256": measured["published_sha256"],
            "full_car_body_downloaded": False,
        }
        if measured["error"]:
            record["status"] = "preflight_failed"
            record["error"] = measured["error"]
            results.append(record)
            continue

        config = {
            "epoch": epoch,
            "start_slot": start_slot,
            "end_slot_exclusive": end_slot_exclusive,
            "source_base_url": f"{ROOT_URL}/{epoch}",
            "car_cid": measured["cid"],
            "car_sha256": measured["published_sha256"],
            "car_size_bytes": int(measured["content_length_bytes"]),
            "faithful_cli": template["faithful_cli"],
        }
        try:
            metadata = verify_remote_car(config)
            record["car_metadata_and_header_check"] = {
                "status": "passed",
                "http_range_supported": metadata["http_range_supported"],
                "car_header_version": metadata["car_header_version"],
                "car_root_cid_matches": metadata["car_root_cid_matches"],
                "car_size_bytes_observed": metadata["car_size_bytes"],
                "published_sha256_matches_reference": metadata["source_published_sha256"] == measured["published_sha256"],
                "full_sha256_recomputed": False,
                "etag": metadata.get("source_etag"),
                "last_modified": metadata.get("source_last_modified"),
            }
            standard_path = DATA_ROOT / "raw" / f"epoch={epoch}" / f"epoch-{epoch}.slots.txt"
            source_path = locate_existing_index(DATA_ROOT, epoch)
            copied = False
            if source_path is not None and source_path.resolve() != standard_path.resolve():
                standard_path, copied = place_shared_index(source_path, standard_path)
            config["source_slots_index_path"] = str(standard_path)
            raw_dir = DATA_ROOT / "raw" / f"epoch={epoch}" / f"slot_range={start_slot}-{end_slot_exclusive - 1}"
            slots, slots_sha, index_path = load_source_slots(config, raw_dir)
            index_bytes = index_path.stat().st_size
            if index_bytes > MAX_INDEX_BYTES:
                raise ValueError(f"slot index exceeds {MAX_INDEX_BYTES}-byte limit")
            inside = [s for s in slots if start_slot <= s < end_slot_exclusive]
            outside = [s for s in slots if s < start_slot or s >= end_slot_exclusive]
            if not inside or len(inside) > slots_per_epoch:
                raise ValueError(f"implausible in-epoch row count: {len(inside)}")
            if len(slots) != len(set(slots)) or slots != sorted(slots):
                raise ValueError("slot index not sorted and unique")

            record["slot_index"] = {
                "status": "format_and_range_validated",
                "path_relative_to_data_root": index_path.resolve().relative_to(DATA_ROOT.resolve()).as_posix(),
                "sha256": slots_sha,
                "bytes": index_bytes,
                "rows_total": len(slots),
                "rows_in_epoch": len(inside),
                "rows_outside_epoch_boundary": outside,
                "slots_without_archive_index_entry": slots_per_epoch - len(inside),
                "existing_index_reused_or_copied": source_path is not None,
                "copied_to_shared_j1_path": copied,
            }
            config_path = PIPELINE_DIR / "configs" / "m2-01" / f"epoch-{epoch}.json"
            config_sha = write_source_config(
                epoch=epoch,
                car_entry=measured,
                template=template,
                start_slot=start_slot,
                end_slot_exclusive=end_slot_exclusive,
                target=config_path,
            )
            config_relpath = config_path.relative_to(PROJECT_ROOT).as_posix()
            record["source_config"] = {"path": config_relpath, "sha256": config_sha}
            configs_written.append({"epoch": epoch, "path": config_relpath, "sha256": config_sha})
            record["status"] = "preflight_passed"
        except Exception as exc:
            record["status"] = "preflight_failed"
            record["error"] = f"{type(exc).__name__}: {exc}"
        results.append(record)

    free_after = shutil.disk_usage(DATA_ROOT).free
    passed = sum(r["status"] == "preflight_passed" for r in results)

    # Combine with the 5 approved post-epochs from 2026-11-13 preflight
    prior_by_epoch = {int(r["epoch"]): r for r in prior_preflight["results"]}
    combined_10: list[dict[str, Any]] = []
    for ep in approval["approved_tier_a_epochs"]:
        if ep in PRE_EPOCHS:
            r = next(x for x in results if x["epoch"] == ep)
            combined_10.append({
                "epoch": ep,
                "side": "pre",
                "status": r["status"],
                "car_size_bytes": r.get("car_size_bytes_from_head"),
                "rows_in_epoch": r.get("slot_index", {}).get("rows_in_epoch"),
                "slots_without_archive_index_entry": r.get("slot_index", {}).get("slots_without_archive_index_entry"),
                "preflight_source": "source-preflight-pre-epochs-20261127.json",
            })
        else:
            r = prior_by_epoch[ep]
            combined_10.append({
                "epoch": ep,
                "side": "post",
                "status": r["status"],
                "car_size_bytes": r.get("car_size_bytes_from_head_reference"),
                "rows_in_epoch": r.get("slot_index", {}).get("rows_in_epoch"),
                "slots_without_archive_index_entry": r.get("slot_index", {}).get("slots_without_archive_index_entry"),
                "preflight_source": "source-preflight-20261113.json",
            })

    total_car_bytes = sum(x["car_size_bytes"] for x in combined_10 if x["car_size_bytes"] is not None)
    report = {
        "schema_version": "m2-01.approved-pre-epochs-preflight.v1",
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": "all_5_pre_epochs_preflight_passed" if passed == len(PRE_EPOCHS) else "partial_preflight",
        "approval_manifest": {
            "path": APPROVAL_PATH.relative_to(PROJECT_ROOT).as_posix(),
            "sha256": sha256_file(APPROVAL_PATH),
        },
        "pre_epochs_checked": PRE_EPOCHS,
        "passed_count": passed,
        "total_checked": len(PRE_EPOCHS),
        "full_epoch_cars_downloaded": False,
        "storage": {
            "free_bytes_before": free_before,
            "free_bytes_after": free_after,
            "free_bytes_consumed": free_before - free_after,
            "car_bodies_downloaded": 0,
        },
        "source_configs": configs_written,
        "results": results,
        "combined_approved_10_epoch_summary": {
            "epochs": combined_10,
            "total_car_bytes": total_car_bytes,
            "total_car_decimal_TB": round(total_car_bytes / 1e12, 4),
            "total_car_TiB": round(total_car_bytes / (1024**4), 4),
            "all_10_preflight_passed": passed == len(PRE_EPOCHS) and all(
                x["status"] in ("preflight_passed", "preflight_passed_candidate_only") for x in combined_10
            ),
        },
    }

    atomic_json(OUTPUT_PATH, report)
    out_sha = sha256_file(OUTPUT_PATH)
    sidecar = OUTPUT_PATH.with_name(OUTPUT_PATH.name + ".sha256")
    sidecar.write_text(f"{out_sha}  {OUTPUT_PATH.name}\n", encoding="utf-8")

    print(json.dumps({
        "status": report["status"],
        "passed": passed,
        "total": len(PRE_EPOCHS),
        "output_sha256": out_sha,
        "free_bytes_consumed": free_before - free_after,
        "total_10_epoch_car_TB": report["combined_approved_10_epoch_summary"]["total_car_decimal_TB"],
        "total_10_epoch_car_TiB": report["combined_approved_10_epoch_summary"]["total_car_TiB"],
    }, indent=2))
    for x in combined_10:
        gb = round(x["car_size_bytes"] / 1e9, 2) if x["car_size_bytes"] else None
        print(f"  e{x['epoch']} ({x['side']:4s}): {gb} GB | in-epoch slots={x['rows_in_epoch']} | unindexed={x['slots_without_archive_index_entry']} | {x['status']}")
    return 0 if passed == len(PRE_EPOCHS) else 2


if __name__ == "__main__":
    raise SystemExit(main())
