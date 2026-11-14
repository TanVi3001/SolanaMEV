#!/usr/bin/env python3
"""Prepare bounded source configs for S-01 slot-time boundary pilots.

Only Old Faithful sidecars, CAR HEAD/4-KiB header ranges, and slot-index text
are read. No CAR body or snapshot body is downloaded.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from car_reader import http_bytes, load_source_slots, sha256_file, verify_remote_car


SOLANA_ROOT = Path(__file__).resolve().parents[1]
PIPELINE_ROOT = SOLANA_ROOT / "pipeline"
DEFAULT_TEMPLATE = PIPELINE_ROOT / "configs" / "pilot-epoch1064.json"
DEFAULT_CONFIG_DIR = PIPELINE_ROOT / "configs" / "m2-01"
DEFAULT_EVIDENCE_DIR = PIPELINE_ROOT / "evidence" / "m2-01"
SLOTS_PER_EPOCH = 432_000
FIRST_NORMAL_EPOCH = 0
FIRST_NORMAL_SLOT = 0
MIN_FREE_BYTES = 5 * 1024**3


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def epoch_bounds(epoch: int) -> tuple[int, int]:
    start = FIRST_NORMAL_SLOT + (epoch - FIRST_NORMAL_EPOCH) * SLOTS_PER_EPOCH
    return start, start + SLOTS_PER_EPOCH


def proposal_windows(proposal: dict[str, Any]) -> list[dict[str, Any]]:
    if proposal.get("proposal_status") != "PROPOSED_NOT_APPROVED":
        raise ValueError("pilot preparation requires the unapproved S-01 proposal state")
    output: list[dict[str, Any]] = []
    for event in proposal.get("slot_time_milestones", []):
        for window in event["bounded_engineering_pilot"]:
            epoch = int(window["epoch"])
            start = int(window["start_slot_inclusive"])
            end = int(window["end_slot_exclusive"])
            epoch_start, epoch_end = epoch_bounds(epoch)
            if not (epoch_start <= start < end <= epoch_end):
                raise ValueError(f"window crosses epoch boundary: {event['milestone']} {window}")
            if end - start != 128:
                raise ValueError(f"engineering pilot side must be exactly 128 slots: {window}")
            output.append({
                "event": event["milestone"],
                "event_epoch": int(event["effect_epoch"]),
                "side": window["side"],
                "epoch": epoch,
                "start_slot_inclusive": start,
                "end_slot_exclusive": end,
                "slot_count": end - start,
                "window_id": re.sub(r"[^a-z0-9]+", "-", event["milestone"].lower()).strip("-")
                + f"-{window['side']}-e{epoch}",
            })
    if len(output) != 8:
        raise ValueError(f"expected 8 128-slot pre/post windows, got {len(output)}")
    return sorted(output, key=lambda row: (row["event_epoch"], row["side"] != "pre"))


def read_remote_identity(epoch: int, template: dict[str, Any],
                         existing_config_path: Path | None) -> dict[str, Any]:
    base = f"https://files.old-faithful.net/{epoch}"
    if existing_config_path is not None and existing_config_path.is_file():
        existing = json.loads(existing_config_path.read_text(encoding="utf-8"))
        car_cid = existing["car_cid"]
        car_sha = existing["car_sha256"]
        car_size = int(existing["car_size_bytes"])
        metadata_source = "existing-preflight-config"
    else:
        cid_payload, _, _ = http_bytes(f"{base}/epoch-{epoch}.cid", max_bytes=256)
        sha_payload, _, _ = http_bytes(f"{base}/epoch-{epoch}.sha256", max_bytes=512)
        _, status, headers = http_bytes(f"{base}/epoch-{epoch}.car", method="HEAD")
        if status != 200:
            raise ValueError(f"CAR HEAD returned HTTP {status} for epoch {epoch}")
        car_cid = cid_payload.decode("ascii").strip()
        car_sha = sha_payload.decode("ascii").strip().split()[0].lower()
        car_size = int(headers.get("Content-Length", "0"))
        metadata_source = "Old-Faithful sidecars plus CAR HEAD"
    if car_size <= 0:
        raise ValueError(f"invalid CAR content length for epoch {epoch}: {car_size}")
    config = {
        "epoch": epoch,
        "source_base_url": base,
        "car_cid": car_cid,
        "car_sha256": car_sha,
        "car_size_bytes": car_size,
        "faithful_cli": template["faithful_cli"],
    }
    verified = verify_remote_car(config)
    return {
        "metadata_source": metadata_source,
        "car_cid": car_cid,
        "car_sha256": car_sha,
        "car_size_bytes": car_size,
        "http_range_supported": bool(verified["http_range_supported"]),
        "car_header_version": verified["car_header_version"],
        "car_root_cid_matches": bool(verified["car_root_cid_matches"]),
        "published_sha256_matches_reference": verified["source_published_sha256"] == car_sha,
        "full_car_sha256_recomputed": False,
        "car_body_downloaded": False,
        "header_range_bytes": int(verified["range_probe_bytes"]),
    }


def write_json_idempotent(path: Path, payload: dict[str, Any]) -> tuple[str, str]:
    encoded = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != encoded:
            raise FileExistsError(f"refusing to overwrite different config: {path}")
        status = "already_exists"
    else:
        with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        status = "created"
    return status, sha256_bytes(encoded)


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    proposal_path = args.window_manifest.expanduser().resolve()
    data_root = args.data_root.expanduser().resolve()
    template_path = args.template.expanduser().resolve()
    config_dir = args.config_dir.expanduser().resolve()
    evidence_dir = args.evidence_dir.expanduser().resolve()
    data_root.mkdir(parents=True, exist_ok=True)
    free_before = shutil.disk_usage(data_root).free
    min_free = int(args.min_free_gib * 1024**3)
    if free_before < min_free:
        raise OSError(f"E-backed data root is below the {min_free}-byte safety floor")

    proposal = json.loads(proposal_path.read_text(encoding="utf-8"))
    template = json.loads(template_path.read_text(encoding="utf-8"))
    windows = proposal_windows(proposal)
    profile = args.profile
    epochs = sorted({int(window["epoch"]) for window in windows})
    reused_source_preflight = None
    source_checks: dict[int, dict[str, Any]] = {}
    if args.reuse_preflight is not None:
        reused_path = args.reuse_preflight.expanduser().resolve()
        reused_source_preflight = json.loads(reused_path.read_text(encoding="utf-8"))
        if reused_source_preflight.get("status") != "SOURCE_PREFLIGHT_PASS_PILOTS_ONLY":
            raise ValueError("reused source preflight did not pass")
        if reused_source_preflight.get("proposal_sha256") != sha256_file(proposal_path):
            raise ValueError("reused source preflight references a different S-01 proposal")
        source_checks = {
            int(epoch): record
            for epoch, record in reused_source_preflight.get("epoch_source_checks", {}).items()
        }
        if set(source_checks) != set(epochs):
            raise ValueError("reused source preflight does not cover all pilot epochs")
        for epoch, record in source_checks.items():
            if not (record.get("http_range_supported") and record.get("car_root_cid_matches")
                    and record.get("published_sha256_matches_reference")
                    and not record.get("car_body_downloaded")):
                raise ValueError(f"reused source preflight failed integrity checks for epoch {epoch}")
    else:
        for epoch in epochs:
            existing = config_dir / f"epoch-{epoch}.json"
            source_checks[epoch] = read_remote_identity(epoch, template, existing)

    prepared_windows = []
    for window in windows:
        epoch = int(window["epoch"])
        epoch_start, epoch_end = epoch_bounds(epoch)
        index_path = data_root / "raw" / f"epoch={epoch}" / f"epoch-{epoch}.slots.txt"
        raw_range = data_root / "raw" / f"epoch={epoch}" / f"slot_range={window['start_slot_inclusive']}-{window['end_slot_exclusive'] - 1}"
        if reused_source_preflight is not None and not index_path.is_file():
            raise FileNotFoundError(f"reused source preflight index is missing: {index_path}")
        config = dict(template)
        config.update({
            "schema_version": "1.0.0",
            "network": "mainnet",
            "epoch": epoch,
            "start_slot": int(window["start_slot_inclusive"]),
            "end_slot_exclusive": int(window["end_slot_exclusive"]),
            "expected_window_slots": int(window["slot_count"]),
            "source_base_url": f"https://files.old-faithful.net/{epoch}",
            "car_cid": source_checks[epoch]["car_cid"],
            "car_sha256": source_checks[epoch]["car_sha256"],
            "car_size_bytes": source_checks[epoch]["car_size_bytes"],
            "source_index_start_slot": epoch_start,
            "source_index_end_slot_exclusive": epoch_end,
            "source_slots_index_path": str(index_path),
            "research_window": {
                "window_id": window["window_id"],
                "event": window["event"],
                "event_epoch": window["event_epoch"],
                "side": window["side"],
                "status": "engineering_pilot_proposal_not_approved_causal_window",
            },
        })
        if profile == "low-memory":
            config.update({
                "fetch_workers": 2,
                "fetch_batch_size_slots": 2,
                "retry_attempts": 2,
                "max_cache_megabytes": 128,
                "parquet_row_group_rows": 5000,
            })
        profile_suffix = "" if profile == "standard" else f"-{profile}"
        config_path = config_dir / f"boundary-pilot-{window['window_id']}{profile_suffix}.json"
        config_status, config_sha = write_json_idempotent(config_path, config)
        _, slots_sha, actual_index_path = load_source_slots(config, raw_range)
        slots = [int(line) for line in actual_index_path.read_text(encoding="ascii").splitlines() if line.strip()]
        present_in_window = sum(int(window["start_slot_inclusive"]) <= slot < int(window["end_slot_exclusive"]) for slot in slots)
        prepared_windows.append({
            **window,
            "config_path": config_path.relative_to(SOLANA_ROOT).as_posix(),
            "config_sha256": config_sha,
            "config_status": config_status,
            "source_index_path": actual_index_path.resolve().relative_to(data_root).as_posix(),
            "source_index_sha256": slots_sha,
            "source_index_bytes": actual_index_path.stat().st_size,
            "source_index_block_slots_in_window": present_in_window,
            "index_absent_slots_not_classified_as_skips": int(window["slot_count"]) - present_in_window,
            "car_body_downloaded": False,
        })
    free_after = shutil.disk_usage(data_root).free
    if free_after < min_free:
        raise OSError(f"E-backed data root fell below the {min_free}-byte safety floor")

    report = {
        "schema_version": "solanamev.m2_01.boundary_pilot_source_preflight.v1",
        "run_label": args.run_label,
        "profile": profile,
        "status": "SOURCE_PREFLIGHT_PASS_PILOTS_ONLY",
        "proposal_status": proposal["proposal_status"],
        "proposal_path": proposal_path.name,
        "proposal_sha256": sha256_file(proposal_path),
        "reused_source_preflight": None if reused_source_preflight is None else {
            "path": args.reuse_preflight.name,
            "sha256": sha256_file(args.reuse_preflight.expanduser().resolve()),
            "source_and_index_checks_reused": True,
        },
        "commands": [
            f"python /work/solana/pipeline/prepare_m2_01_boundary_pilots.py --window-manifest /repo/research/solana/validation/research-window-proposal-20261114.json --data-root /work/solana/data --run-label {args.run_label} --profile {profile}",
            f"python /work/solana/pipeline/run_pilot.py --config /work/solana/pipeline/configs/m2-01/boundary-pilot-<window-id>{'-low-memory' if profile == 'low-memory' else ''}.json --data-root /work/solana/data",
        ],
        "epoch_source_checks": {str(epoch): source_checks[epoch] for epoch in epochs},
        "windows": prepared_windows,
        "storage": {
            "data_root_scope": "E-backed research/solana/data",
            "free_bytes_before": free_before,
            "free_bytes_after": free_after,
            "free_bytes_used": free_before - free_after,
            "minimum_free_space_guard_bytes": min_free,
        },
        "safety": {
            "full_car_bodies_downloaded": False,
            "snapshot_bodies_downloaded": False,
            "hpc_or_slurm_jobs": 0,
            "existing_pilot_outputs_overwritten": 0,
            "full_tier_a_collection_claimed": False,
        },
        "interpretation": "Eight 128-slot source windows are prepared as engineering pilots around four verified slot-time effect boundaries. They do not implement the proposed full-epoch pairs and are not approved causal windows.",
    }
    evidence_dir.mkdir(parents=True, exist_ok=True)
    profile_suffix = "" if profile == "standard" else f"-{profile}"
    report_path = evidence_dir / f"boundary-pilot-source-preflight{profile_suffix}-{args.run_label}-20261114.json"
    report["report_path"] = report_path.relative_to(SOLANA_ROOT).as_posix()
    encoded = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    report_path.write_bytes(encoded)
    report["report_sha256"] = sha256_bytes(encoded)
    report_path.with_suffix(report_path.suffix + ".sha256").write_text(
        f"{report['report_sha256']}  {report_path.name}\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window-manifest", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    parser.add_argument("--run-label", choices=("r1", "r2"), required=True)
    parser.add_argument("--profile", choices=("standard", "low-memory"), default="standard")
    parser.add_argument("--reuse-preflight", type=Path)
    parser.add_argument("--min-free-gib", type=float, default=5.0)
    args = parser.parse_args()
    try:
        report = prepare(args)
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}")
        return 1
    print(json.dumps({
        "status": report["status"],
        "run_label": report["run_label"],
        "windows": len(report["windows"]),
        "epochs": len(report["epoch_source_checks"]),
        "total_index_block_slots": sum(row["source_index_block_slots_in_window"] for row in report["windows"]),
        "full_car_bodies_downloaded": report["safety"]["full_car_bodies_downloaded"],
        "free_bytes_after": report["storage"]["free_bytes_after"],
        "report_path": report["report_path"],
        "report_sha256": report["report_sha256"],
    }, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
