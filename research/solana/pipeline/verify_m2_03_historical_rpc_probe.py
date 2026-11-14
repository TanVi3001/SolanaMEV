#!/usr/bin/env python3
"""Independently check M2-03 historical RPC probe outputs against local inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
FIRST_SLOT = 459_648_000
SLOTS_PER_EPOCH = 432_000
LAST_SLOT = FIRST_SLOT + SLOTS_PER_EPOCH - 1
EPOCH_STARTS = {1020: 440_640_000, 1024: 442_368_000, 1037: 447_984_000, 1064: FIRST_SLOT}


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    content = path.read_bytes()
    if path.suffix in {".json", ".md", ".py"}:
        content = content.replace(b"\r\n", b"\n")
    digest.update(content)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def verify_input_index(path: Path) -> dict[str, Any]:
    values = [int(line.strip()) for line in path.read_text(encoding="ascii").splitlines() if line.strip()]
    in_epoch = sorted({slot for slot in values if FIRST_SLOT <= slot <= LAST_SLOT})
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "sha256": sha256_file(path),
        "raw_rows": len(values),
        "raw_unique_rows": len(set(values)),
        "in_epoch_count": len(in_epoch),
        "in_epoch_set_sha256": canonical_sha256(in_epoch),
        "out_of_epoch_rows": sum(not FIRST_SLOT <= slot <= LAST_SLOT for slot in values),
        "slots": in_epoch,
    }


def probe_summary(report: dict[str, Any], label: str) -> dict[str, Any]:
    rpc = report.get("getBlocks_e1064", {})
    old = report.get("old_faithful_slot_index_e1064", {})
    schedules = report.get("getLeaderSchedule", [])
    slot_leaders = report.get("getSlotLeaders", [])
    by_epoch_schedule = {row.get("epoch"): row for row in schedules}
    by_epoch_slot = {row.get("epoch"): row for row in slot_leaders}
    return {
        "label": label,
        "run_label_matches": report.get("run_label") == label,
        "config": report.get("config", {}),
        "getBlocks_status": rpc.get("status"),
        "getBlocks_coverage_kind": rpc.get("coverage_kind"),
        "getBlocks_sample_count": rpc.get("sample_count"),
        "getBlocks_total_requested_slots": rpc.get("total_requested_slots"),
        "samples": [
            {
                "start_inclusive": row.get("start_inclusive"),
                "end_inclusive": row.get("end_inclusive"),
                "requested_slot_count": row.get("requested_slot_count"),
                "rpc_count": row.get("unique_confirmed_block_count"),
                "rpc_hash": row.get("rpc_slot_set_sha256"),
                "old_count_recorded": row.get("old_faithful_slot_count"),
                "old_hash_recorded": row.get("old_faithful_slot_set_sha256"),
                "reported_equal": row.get("slot_sets_equal"),
            }
            for row in rpc.get("samples", [])
        ],
        "old_faithful_count_recorded": old.get("in_epoch_slot_count"),
        "old_faithful_hash_recorded": old.get("in_epoch_slot_set_sha256"),
        "getLeaderSchedule_status": {epoch: by_epoch_schedule.get(epoch, {}).get("status") for epoch in EPOCH_STARTS},
        "getSlotLeaders_status": {epoch: by_epoch_slot.get(epoch, {}).get("status") for epoch in EPOCH_STARTS},
        "validblocks": {
            "totalBlocks": report.get("validblocks_blocks_live_e1064", {}).get("totalBlocks"),
            "totalBlocksAll": report.get("validblocks_blocks_live_e1064", {}).get("totalBlocksAll"),
            "summary_sha256": report.get("validblocks_blocks_live_e1064", {}).get("summary_sha256"),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r1", type=Path, required=True)
    parser.add_argument("--r2", type=Path, required=True)
    parser.add_argument("--old-faithful-index", type=Path, required=True)
    parser.add_argument("--prior-sequential-audit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing evidence: {output}")

    r1_doc, r2_doc = load(args.r1.resolve()), load(args.r2.resolve())
    r1, r2 = probe_summary(r1_doc, "r1"), probe_summary(r2_doc, "r2")
    input_index = verify_input_index(args.old_faithful_index.resolve())
    config_info = r1_doc.get("config", {})
    config_path = ROOT / config_info.get("path", "")
    config_sha = sha256_file(config_path) if config_path.is_file() else None
    config_check = {
        "path": config_info.get("path"),
        "exists": config_path.is_file(),
        "sha256_recorded_run1": config_info.get("sha256"),
        "sha256_recomputed": config_sha,
        "sha256_recorded_run2": r2_doc.get("config", {}).get("sha256"),
        "same_config_path_run2": r2_doc.get("config", {}).get("path") == config_info.get("path"),
    }
    prior = load(args.prior_sequential_audit.resolve()).get("independent_producer_check", {})
    def check_samples(summary: dict[str, Any]) -> dict[str, Any]:
        sample_checks = []
        for sample in summary["samples"]:
            start, end = sample["start_inclusive"], sample["end_inclusive"]
            local_sample = sorted(slot for slot in input_index["slots"] if start <= slot <= end)
            local_hash = canonical_sha256(local_sample)
            sample_checks.append({
                "range": [start, end],
                "local_count": len(local_sample),
                "recorded_local_count": sample["old_count_recorded"],
                "rpc_count": sample["rpc_count"],
                "rpc_hash": sample["rpc_hash"],
                "recomputed_local_hash": local_hash,
                "reported_local_hash": sample["old_hash_recorded"],
                "pass": sample["rpc_count"] == len(local_sample)
                and sample["rpc_hash"] == local_hash
                and sample["old_count_recorded"] == len(local_sample)
                and sample["old_hash_recorded"] == local_hash
                and sample["reported_equal"] is True,
            })
        return {
            "status_is_sampled_ok": summary["getBlocks_status"] == "SAMPLED_OK",
            "is_not_full_epoch_claim": summary["getBlocks_coverage_kind"] == "three_disjoint_stratified_slot_windows; not full epoch coverage",
            "three_samples_present": len(sample_checks) == 3,
            "samples": sample_checks,
            "all_pass": len(sample_checks) == 3 and all(item["pass"] for item in sample_checks),
        }

    r1_sample_check, r2_sample_check = check_samples(r1), check_samples(r2)
    getblocks_checks = {
        "run1_samples_match_independently_recomputed_local_ranges": r1_sample_check["all_pass"],
        "run2_samples_match_independently_recomputed_local_ranges": r2_sample_check["all_pass"],
        "two_rpc_runs_same_sampled_ranges_and_digests": r1["samples"] == r2["samples"],
    }
    schedules = {
        epoch: {
            "getLeaderSchedule_status": r1["getLeaderSchedule_status"].get(epoch),
            "getSlotLeaders_status": r1["getSlotLeaders_status"].get(epoch),
            "available_from_this_rpc": r1["getLeaderSchedule_status"].get(epoch) == "COMPLETE"
            or r1["getSlotLeaders_status"].get(epoch) == "OK",
        }
        for epoch in EPOCH_STARTS
    }
    provider_count = r1["validblocks"]["totalBlocks"]
    provider_count_delta = provider_count - input_index["in_epoch_count"] if isinstance(provider_count, int) else None
    prior_sample = {
        "sampled_produced_blocks": prior.get("sampled_produced_blocks"),
        "leader_identity_matches": prior.get("leader_identity_matches"),
        "leader_identity_mismatches": prior.get("leader_identity_mismatches"),
        "e1064_count_delta_api_minus_old_faithful_in_epoch_block_slots": prior.get("epoch_1064_api_minus_old_faithful_in_epoch_block_slots"),
        "discrepancy_resolved": prior.get("discrepancy_resolved"),
        "prior_audit_sha256": sha256_file(args.prior_sequential_audit.resolve()),
    }
    checks = [
        {"check": name, "pass": passed}
        for name, passed in getblocks_checks.items()
    ]
    checks.extend([
        {"check": "pinned_config_hash_and_run_identity", "pass": config_check["exists"] and config_check["sha256_recorded_run1"] == config_sha and config_check["sha256_recorded_run2"] == config_sha and config_check["same_config_path_run2"]},
        {"check": "r1_and_r2_validblocks_aggregate_stable", "pass": r1["validblocks"] == r2["validblocks"]},
        {"check": "validblocks_count_delta_reproduced_as_minus_590", "pass": provider_count_delta == -590},
        {"check": "prior_producer_identity_sample_reproduced", "pass": prior_sample["sampled_produced_blocks"] == 849 and prior_sample["leader_identity_matches"] == 849 and prior_sample["leader_identity_mismatches"] == 0},
        {"check": "required_rpc_schedule_gaps_are_explicit_not_imputed", "pass": schedules[1020]["available_from_this_rpc"] is False and schedules[1024]["available_from_this_rpc"] is False},
    ])
    report = {
        "schema_version": "solanamev.m2_03.historical_rpc_independent_check.v1",
        "inputs": {
            "config": config_check,
            "run1": {"path": args.r1.resolve().relative_to(ROOT).as_posix(), "sha256": sha256_file(args.r1.resolve())},
            "run2": {"path": args.r2.resolve().relative_to(ROOT).as_posix(), "sha256": sha256_file(args.r2.resolve())},
            "old_faithful_index": {key: value for key, value in input_index.items() if key != "slots"},
            "prior_sequential_audit": prior_sample,
        },
        "run_summaries": [r1, r2],
        "independent_sample_check": {"run1": r1_sample_check, "run2": r2_sample_check},
        "independent_local_set_check": {
            "method": "Re-read the committed Old Faithful slot index and recompute three disjoint 128-slot range sets; compare their counts and SHA-256 values with two separate official getBlocks responses.",
            "exact_sample_slot_sets_equal": r1_sample_check["all_pass"] and r2_sample_check["all_pass"],
            "full_epoch_slot_set_compared": False,
        },
        "e1064_discrepancy": {
            "old_faithful_confirmed_block_slots": input_index["in_epoch_count"],
            "validblocks_totalBlocks": provider_count,
            "delta_validblocks_minus_old_faithful": provider_count_delta,
            "prior_validblocks_sample": prior_sample,
            "getBlocks_sampled_confirmed_block_rows": sum(row["rpc_count"] or 0 for row in r1["samples"]),
            "interpretation": "The ValidBlocks aggregate count is 590 below the independently stored Old Faithful in-epoch block-slot count. Three small getBlocks ranges cross-check their local slot sets, but do not establish full-epoch equality. This aggregate delta is a difference between produced-block slot counts, not a measure of assigned leaders or skipped slots; the precise ValidBlocks omission/API scope remains unresolved. Do not infer which 590 slots or a root cause from aggregate counts.",
            "resolved": False,
        },
        "leader_schedule_availability_from_probed_rpc": schedules,
        "checks": checks,
        "all_independent_checks_pass": all(item["pass"] for item in checks),
        "m2_03_dod": "BLOCKED: full schedule mapping for e1020/e1024 and complete source reconciliation remain unproven",
        "notion_status_change": False,
        "safety": {"full_car_downloaded": False, "snapshot_downloaded": False, "hpc_jobs": 0, "raw_rpc_response_saved": False},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": output.as_posix(),
        "all_independent_checks_pass": report["all_independent_checks_pass"],
        "old_faithful_count": input_index["in_epoch_count"],
        "sampled_rpc_blocks": sum(row["rpc_count"] or 0 for row in r1["samples"]),
        "validblocks_delta": provider_count_delta,
        "schedule_gaps": [epoch for epoch in (1020, 1024) if not schedules[epoch]["available_from_this_rpc"]],
        "m2_03_dod": report["m2_03_dod"],
    }, ensure_ascii=False, indent=2))
    return 0 if report["all_independent_checks_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
