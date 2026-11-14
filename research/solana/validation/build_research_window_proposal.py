#!/usr/bin/env python3
"""Build a reproducible, explicitly unapproved S-01 window proposal."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[3]
VALIDATION_DIR = PROJECT_ROOT / "research" / "solana" / "validation"
TIMELINE_PATH = VALIDATION_DIR / "protocol-timeline-20261113.json"
EPOCH_SCHEDULE_PATH = VALIDATION_DIR / "m1-05-tier-a-car-sizes-20261113.json"
OUTPUT_JSON = VALIDATION_DIR / "research-window-proposal-20261114.json"
OUTPUT_MD = VALIDATION_DIR / "research-window-proposal-20261114.md"
SLOT_TIME_PILOT_RADIUS = 128
ALPENGLOW_PILOT_RADIUS = 128


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def epoch_range(epoch: int, slots_per_epoch: int, first_normal_epoch: int = 0,
                first_normal_slot: int = 0) -> dict[str, int]:
    start = first_normal_slot + (epoch - first_normal_epoch) * slots_per_epoch
    return {
        "epoch": epoch,
        "start_slot_inclusive": start,
        "end_slot_exclusive": start + slots_per_epoch,
        "slot_count": slots_per_epoch,
    }


def boundary_pilot(epoch: int, boundary: int, radius: int,
                   slots_per_epoch: int, first_normal_epoch: int,
                   first_normal_slot: int) -> list[dict[str, Any]]:
    pre_epoch = epoch - 1
    pre_bounds = epoch_range(pre_epoch, slots_per_epoch, first_normal_epoch, first_normal_slot)
    post_bounds = epoch_range(epoch, slots_per_epoch, first_normal_epoch, first_normal_slot)
    windows = [
        {
            "side": "pre",
            "epoch": pre_epoch,
            "start_slot_inclusive": boundary - radius,
            "end_slot_exclusive": boundary,
            "slot_count": radius,
        },
        {
            "side": "post",
            "epoch": epoch,
            "start_slot_inclusive": boundary,
            "end_slot_exclusive": boundary + radius,
            "slot_count": radius,
        },
    ]
    for window, bounds in zip(windows, (pre_bounds, post_bounds), strict=True):
        if not (
            bounds["start_slot_inclusive"] <= window["start_slot_inclusive"]
            < window["end_slot_exclusive"] <= bounds["end_slot_exclusive"]
        ):
            raise ValueError(f"pilot window crosses its epoch boundary: {window}")
    return windows


def build_proposal(timeline: dict[str, Any], epoch_schedule: dict[str, Any],
                   timeline_sha256: str, epoch_schedule_sha256: str) -> dict[str, Any]:
    schedule = epoch_schedule["epoch_schedule"]
    slots_per_epoch = int(schedule["slots_per_epoch"])
    first_normal_epoch = int(schedule["first_normal_epoch"])
    first_normal_slot = int(schedule["first_normal_slot"])
    if slots_per_epoch != 432_000:
        raise ValueError(f"unexpected mainnet slots_per_epoch: {slots_per_epoch}")

    slot_time_events = []
    for feature in timeline["feature_accounts"]:
        if not feature["name"].startswith("SIMD-0525 slot-time reduction"):
            continue
        effect_epoch = int(feature["effect_epoch"])
        effect_boundary = int(feature["effect_epoch_start_slot"])
        expected = epoch_range(effect_epoch, slots_per_epoch, first_normal_epoch, first_normal_slot)
        if effect_boundary != expected["start_slot_inclusive"]:
            raise ValueError(f"effect boundary disagrees with epoch schedule for {feature['name']}")
        slot_ms = feature["slot_time_ms"]
        slot_time_events.append({
            "milestone": feature["name"],
            "gate_status": "VERIFIED_FROM_FINALIZED_FEATURE_ACCOUNT",
            "activation_slot": int(feature["activation_slot"]),
            "runtime_effect_start_slot": effect_boundary,
            "effect_epoch": effect_epoch,
            "slot_time_ms_after_effect": slot_ms,
            "candidate_full_epoch_pair": {
                "pre": epoch_range(effect_epoch - 1, slots_per_epoch, first_normal_epoch, first_normal_slot),
                "post": epoch_range(effect_epoch, slots_per_epoch, first_normal_epoch, first_normal_slot),
            },
            "bounded_engineering_pilot": boundary_pilot(
                effect_epoch, effect_boundary, SLOT_TIME_PILOT_RADIUS, slots_per_epoch,
                first_normal_epoch, first_normal_slot,
            ),
            "causal_window_status": "PROPOSED_NOT_APPROVED",
            "interpretation_limit": "The feature gate/effect boundary is verified; paired epoch windows are a design proposal and do not establish a causal effect.",
        })
    slot_time_events.sort(key=lambda event: event["runtime_effect_start_slot"])
    if len(slot_time_events) != 4:
        raise ValueError(f"expected four verified slot-time milestones, got {len(slot_time_events)}")

    alpenglow_feature = next(
        feature for feature in timeline["feature_accounts"]
        if feature["name"] == "Alpenglow feature gate"
    )
    handoff = int(timeline["alpenglow_consensus_handoff"]["consensus_starts_at_slot"])
    feature_slot = int(alpenglow_feature["activation_slot"])
    alpenglow_event_epoch = int(alpenglow_feature["effect_epoch"])
    alpenglow = {
        "milestone": "Alpenglow consensus handoff",
        "feature_gate_status": "VERIFIED_FROM_FINALIZED_FEATURE_ACCOUNT",
        "feature_gate_slot": feature_slot,
        "consensus_handoff_slot": handoff,
        "consensus_handoff_status": "VERIFIED_FROM_FINALIZED_GET_AG_GENESIS_CERT_AND_PUBLISHED_HANDOFF",
        "candidate_full_epoch_pair": {
            "pre": epoch_range(alpenglow_event_epoch - 1, slots_per_epoch, first_normal_epoch, first_normal_slot),
            "post": epoch_range(alpenglow_event_epoch, slots_per_epoch, first_normal_epoch, first_normal_slot),
        },
        "bounded_engineering_pilot": {
            "start_slot_inclusive": handoff - ALPENGLOW_PILOT_RADIUS,
            "end_slot_exclusive": handoff + ALPENGLOW_PILOT_RADIUS,
            "slot_count": 2 * ALPENGLOW_PILOT_RADIUS,
            "already_collected": True,
            "source_report": "research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-20261113.json",
        },
        "causal_window_status": "PROPOSED_NOT_APPROVED",
        "interpretation_limit": "The handoff slot is verified; the paired epochs and local boundary pilot are not a causal design approval.",
    }
    if not (handoff - ALPENGLOW_PILOT_RADIUS >= feature_slot):
        raise ValueError("Alpenglow boundary pilot must remain after the feature-gate slot")

    bam = timeline["bam_treatment_evidence"]
    if bam["candidate_epoch_panel_status"]["bam_status_observed_n"] != 0:
        raise ValueError("the e854 BAM panel changed; re-audit before proposing this exclusion")

    return {
        "schema_version": "solanamev.s01.research_window_proposal.v1",
        "evidence_date": "2026-11-14",
        "proposal_status": "PROPOSED_NOT_APPROVED",
        "approval_owner": "Research group / S-01 review",
        "source_evidence": {
            "protocol_timeline": {
                "path": TIMELINE_PATH.relative_to(PROJECT_ROOT).as_posix(),
                "sha256": timeline_sha256,
                "role": "Finalized feature-account slots and Alpenglow handoff evidence",
            },
            "epoch_schedule": {
                "path": EPOCH_SCHEDULE_PATH.relative_to(PROJECT_ROOT).as_posix(),
                "sha256": epoch_schedule_sha256,
                "slots_per_epoch": slots_per_epoch,
                "first_normal_epoch": first_normal_epoch,
                "first_normal_slot": first_normal_slot,
            },
        },
        "slot_time_milestones": slot_time_events,
        "alpenglow": alpenglow,
        "bam": {
            "announcement_date": bam["announcement"]["date"],
            "candidate_epoch_from_date_mapping": int(bam["candidate_epoch_from_project_date_mapping"]),
            "treatment_start_status": "UNKNOWN_NOT_VERIFIED",
            "candidate_epoch_observed_status_count": int(bam["candidate_epoch_panel_status"]["bam_status_observed_n"]),
            "window_proposed": False,
            "decision": "Exclude e854 as a BAM treated/control boundary until independent historical per-validator evidence establishes adoption timing.",
        },
        "decisions_required_before_freezing_windows": [
            "Approve or revise the adjacent pre/effect full-epoch pairs for each slot-time milestone.",
            "Decide whether the Alpenglow primary comparison is the adjacent-epoch pair, the verified handoff boundary, or both as separate estimands.",
            "Approve the sampling frame, outcome horizon, exclusions, and overlap rules before Tier-A collection.",
            "Obtain S-05 storage/compute/access evidence before any full-epoch CAR/Parquet collection.",
            "Keep BAM adoption separate from the 2025-09-25 announcement; do not mark e854 treated from the current panel.",
        ],
        "collection_state": "Proposal only; no new full-epoch collection is authorized or represented by this manifest.",
    }


def render_markdown(proposal: dict[str, Any]) -> str:
    lines = [
        "# Proposed S-01 research windows — 2026-11-14",
        "",
        "Status: **PROPOSED_NOT_APPROVED**. Verified protocol gates are separated from causal window choices.",
        "",
        "## Slot-time milestones",
        "",
        "| Milestone | Verified effect boundary | Candidate pre/post full epochs | 128-slot pilot sides | Status |",
        "|---|---:|---|---|---|",
    ]
    for event in proposal["slot_time_milestones"]:
        pre, post = event["bounded_engineering_pilot"]
        pair = event["candidate_full_epoch_pair"]
        lines.append(
            f"| {event['milestone']} | {event['runtime_effect_start_slot']} "
            f"| e{pair['pre']['epoch']} / e{pair['post']['epoch']} "
            f"| [{pre['start_slot_inclusive']},{pre['end_slot_exclusive']}) / "
            f"[{post['start_slot_inclusive']},{post['end_slot_exclusive']}) "
            f"| verified gate; window approval pending |"
        )
    alp = proposal["alpenglow"]
    pair = alp["candidate_full_epoch_pair"]
    pilot = alp["bounded_engineering_pilot"]
    lines.extend([
        "",
        "## Alpenglow",
        "",
        f"- Feature gate: slot {alp['feature_gate_slot']}; consensus handoff: slot {alp['consensus_handoff_slot']}.",
        f"- Candidate full-epoch pair: e{pair['pre']['epoch']} / e{pair['post']['epoch']}.",
        f"- Existing bounded pilot: [{pilot['start_slot_inclusive']},{pilot['end_slot_exclusive']}) ({pilot['slot_count']} slots); already collected.",
        "- Gate and handoff are verified; the comparison window remains unapproved.",
        "",
        "## BAM and exclusions",
        "",
        f"- 2025-09-25 is an announcement date, not verified uniform adoption. Candidate e{proposal['bam']['candidate_epoch_from_date_mapping']} has {proposal['bam']['candidate_epoch_observed_status_count']} observed status cells in the checked panel.",
        "- No BAM causal window is proposed; keep e854 out of the treated/control boundary until independent historical adoption evidence is available.",
        "",
        "## Required decisions",
        "",
    ])
    lines.extend(f"- {decision}" for decision in proposal["decisions_required_before_freezing_windows"])
    lines.extend([
        "",
        "This file is a design proposal only. It does not mark S-01 complete, authorize full Tier-A collection, or imply a causal effect.",
        "",
    ])
    return "\n".join(lines)


def write_idempotent(path: Path, payload: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != payload:
            raise FileExistsError(f"refusing to overwrite different evidence: {path}")
        return "already_exists"
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    return "created"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeline", type=Path, default=TIMELINE_PATH)
    parser.add_argument("--epoch-schedule", type=Path, default=EPOCH_SCHEDULE_PATH)
    parser.add_argument("--output-json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=OUTPUT_MD)
    args = parser.parse_args()
    timeline_path = args.timeline.resolve()
    schedule_path = args.epoch_schedule.resolve()
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    epoch_schedule = json.loads(schedule_path.read_text(encoding="utf-8"))
    proposal = build_proposal(
        timeline, epoch_schedule, sha256_file(timeline_path), sha256_file(schedule_path)
    )
    json_bytes = (json.dumps(proposal, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    md_bytes = render_markdown(proposal).encode("utf-8")
    json_path = args.output_json.resolve()
    md_path = args.output_md.resolve()
    json_status = write_idempotent(json_path, json_bytes)
    md_status = write_idempotent(md_path, md_bytes)
    json_sha = sha256_bytes(json_bytes)
    md_sha = sha256_bytes(md_bytes)
    write_idempotent(Path(str(json_path) + ".sha256"), f"{json_sha}  {json_path.name}\n".encode())
    write_idempotent(Path(str(md_path) + ".sha256"), f"{md_sha}  {md_path.name}\n".encode())
    print(json.dumps({
        "status": proposal["proposal_status"],
        "slot_time_milestones": len(proposal["slot_time_milestones"]),
        "alpenglow_handoff_slot": proposal["alpenglow"]["consensus_handoff_slot"],
        "bam_window_proposed": proposal["bam"]["window_proposed"],
        "json_status": json_status,
        "json_sha256": json_sha,
        "markdown_status": md_status,
        "markdown_sha256": md_sha,
    }, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
