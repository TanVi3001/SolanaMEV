#!/usr/bin/env python3
"""Audit S-01 protocol evidence and proposed windows without approving design."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
SLOTS_PER_EPOCH = 432_000
FIRST_NORMAL_EPOCH = 0
FIRST_NORMAL_SLOT = 0
TIMELINE_PATH = ROOT / "research/solana/validation/protocol-timeline-20261113.json"
TIMELINE_MD_PATH = ROOT / "research/solana/validation/protocol-timeline-20261113.md"
PROPOSAL_PATH = ROOT / "research/solana/validation/research-window-proposal-20261114.json"
M2_04_COVERAGE_PATH = ROOT / "research/solana/pipeline/evidence/m2-04/m2-04-epoch-coverage-20261113.csv"
M2_03_REVIEW_PATH = ROOT / "research/solana/pipeline/evidence/m2-03/m2-03-public-source-review-20261114.json"
M2_01_PILOT_PATH = ROOT / "research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-20261113.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def epoch_start(epoch: int) -> int:
    if epoch < FIRST_NORMAL_EPOCH:
        raise ValueError(f"epoch before normal-epoch origin: {epoch}")
    return FIRST_NORMAL_SLOT + (epoch - FIRST_NORMAL_EPOCH) * SLOTS_PER_EPOCH


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def check_hash(path: Path, expected: str | None) -> dict[str, Any]:
    exists = path.is_file()
    actual = sha256_file(path) if exists else None
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "exists": exists,
        "expected_sha256": expected,
        "actual_sha256": actual,
        "matches": exists and (expected is None or actual == expected),
    }


def audit(run_label: str) -> dict[str, Any]:
    timeline = load_json(TIMELINE_PATH)
    proposal = load_json(PROPOSAL_PATH)
    m2_03 = load_json(M2_03_REVIEW_PATH)
    m2_01_pilot = load_json(M2_01_PILOT_PATH)
    timeline_markdown = TIMELINE_MD_PATH.read_text(encoding="utf-8")
    timeline_hash = sha256_file(TIMELINE_PATH)
    proposal_hash = sha256_file(PROPOSAL_PATH)
    source_checks = [
        check_hash(TIMELINE_PATH, "555b3ed73040054de6d3e9738f01456e2e268c32152c6645e3f3059904bb7423"),
        check_hash(TIMELINE_MD_PATH, None),
        check_hash(PROPOSAL_PATH, "e2a4f99c81c08d874ba3ac55b9fd609c5c77e50b6e7f1640c555a34161e25df5"),
        check_hash(M2_04_COVERAGE_PATH, "9363a9a1625efc3986c9ec56ae2e2d0accb08fce5bc3b189363313722f61add5"),
        check_hash(M2_03_REVIEW_PATH, None),
        check_hash(M2_01_PILOT_PATH, "802548846081c03a9989502b0264b2edb6020a5300f5619a03f0690917156c98"),
    ]
    assertions: list[dict[str, Any]] = []
    slot_time_windows: list[dict[str, Any]] = []

    milestones = proposal.get("slot_time_milestones", [])
    assertions.append({"check": "four_slot_time_milestones_present", "pass": len(milestones) == 4, "observed": len(milestones)})
    for item in milestones:
        epoch = int(item["effect_epoch"])
        start = epoch_start(epoch)
        end = start + SLOTS_PER_EPOCH
        pair = item["candidate_full_epoch_pair"]
        pre, post = pair["pre"], pair["post"]
        pre_start, pre_end = int(pre["start_slot_inclusive"]), int(pre["end_slot_exclusive"])
        post_start, post_end = int(post["start_slot_inclusive"]), int(post["end_slot_exclusive"])
        pilots = {pilot["side"]: pilot for pilot in item.get("bounded_engineering_pilot", [])}
        pre_pilot, post_pilot = pilots.get("pre", {}), pilots.get("post", {})
        checks = {
            "epoch_start_matches_effect_slot": start == int(item["runtime_effect_start_slot"]),
            "pre_epoch_is_full_and_adjacent": pre_start == start - SLOTS_PER_EPOCH and pre_end == start,
            "post_epoch_is_full": post_start == start and post_end == end,
            "gate_precedes_effect": int(item["activation_slot"]) < int(item["runtime_effect_start_slot"]),
            "pre_pilot_is_128_slots_before_boundary": int(pre_pilot.get("start_slot_inclusive", -1)) == start - 128 and int(pre_pilot.get("end_slot_exclusive", -1)) == start,
            "post_pilot_is_128_slots_after_boundary": int(post_pilot.get("start_slot_inclusive", -1)) == start and int(post_pilot.get("end_slot_exclusive", -1)) == start + 128,
            "causal_window_not_approved": item.get("causal_window_status") == "PROPOSED_NOT_APPROVED",
        }
        assertions.extend({"check": f"{item['milestone']}::{name}", "pass": value} for name, value in checks.items())
        slot_time_windows.append({
            "milestone": item["milestone"],
            "target_slot_time_ms": item["slot_time_ms_after_effect"],
            "gate_slot": item["activation_slot"],
            "runtime_effect_start_slot": item["runtime_effect_start_slot"],
            "pre_epoch": {"epoch": pre["epoch"], "start_slot_inclusive": pre_start, "end_slot_exclusive": pre_end, "slot_count": pre_end - pre_start},
            "post_epoch": {"epoch": post["epoch"], "start_slot_inclusive": post_start, "end_slot_exclusive": post_end, "slot_count": post_end - post_start},
            "pre_pilot": pre_pilot,
            "post_pilot": post_pilot,
            "window_status": "PROPOSED_NOT_APPROVED",
        })

    alpenglow = proposal["alpenglow"]
    gate = int(alpenglow["feature_gate_slot"])
    handoff = int(alpenglow["consensus_handoff_slot"])
    apair = alpenglow["candidate_full_epoch_pair"]
    apre, apost = apair["pre"], apair["post"]
    apilot = alpenglow["bounded_engineering_pilot"]
    observed_pilot = m2_01_pilot.get("bounded_real_collection", {}).get("window", {})
    checks = {
        "alpenglow_gate_matches_effect_epoch": gate == epoch_start(int(apost["epoch"])),
        "alpenglow_handoff_is_distinct_from_gate": handoff > gate,
        "handoff_follows_feature_gate_by_recorded_5000_slots": handoff - gate == 5_000,
        "pre_epoch_ends_at_gate": int(apre["end_slot_exclusive"]) == gate,
        "post_epoch_starts_at_gate": int(apost["start_slot_inclusive"]) == gate,
        "pilot_straddles_consensus_handoff": int(apilot["start_slot_inclusive"]) < handoff < int(apilot["end_slot_exclusive"]),
        "stored_pilot_artifact_matches_window": observed_pilot.get("start_inclusive") == apilot["start_slot_inclusive"] and observed_pilot.get("end_exclusive") == apilot["end_slot_exclusive"] and observed_pilot.get("slot_count") == apilot["slot_count"] and observed_pilot.get("protocol_boundary_slot") == handoff,
        "alpenglow_pair_unapproved": alpenglow.get("causal_window_status") == "PROPOSED_NOT_APPROVED",
    }
    assertions.extend({"check": f"Alpenglow::{name}", "pass": value} for name, value in checks.items())

    bam = proposal["bam"]
    bam_checks = {
        "bam_start_remains_unknown": bam.get("treatment_start_status") == "UNKNOWN_NOT_VERIFIED",
        "bam_window_not_proposed": bam.get("window_proposed") is False,
        "e854_excluded_as_treatment_boundary": "Exclude e854" in bam.get("decision", ""),
        "announcement_date_not_used_as_adoption_date": bam.get("announcement_date") == "2025-09-25" and bam.get("candidate_epoch_from_date_mapping") == 854,
    }
    assertions.extend({"check": f"BAM::{name}", "pass": value} for name, value in bam_checks.items())

    coverage_rows: list[dict[str, str]] = []
    if M2_04_COVERAGE_PATH.is_file():
        with M2_04_COVERAGE_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
            coverage_rows = list(csv.DictReader(handle))
    e854_rows = [row for row in coverage_rows if row.get("epoch") == "854"]
    e854_unknown = len(e854_rows) == 1 and e854_rows[0].get("bam_unknown_n") == e854_rows[0].get("panel_n")
    table_header = "| Feature | Epoch / slot | Source | Confidence |"
    feature_accounts = timeline.get("feature_accounts", [])
    table_present = table_header in timeline_markdown and len(feature_accounts) == 5
    assertions.append({"check": "feature_epoch_slot_source_confidence_table_present", "pass": table_present, "feature_account_count": len(feature_accounts)})
    assertions.append({"check": "e854_bam_unknown_matches_coverage_csv", "pass": e854_unknown, "row": e854_rows[0] if e854_rows else None})

    estimands = {
        "status": "NOT_APPROVED_AND_NOT_FULLY_SPECIFIED",
        "slot_time_steps": {
            "candidate_contrast": "Step-specific descriptive contrast between each adjacent pre/effect epoch pair; do not pool the four global slot-time changes as one treatment.",
            "primary_outcome": "UNSPECIFIED: event label and numerator/denominator are not yet frozen for this window manifest.",
            "unit_and_horizon": "UNSPECIFIED: slot-level versus transaction-level outcome and observation horizon require research-group decision.",
            "causal_claim": "Not supported by this proposal; adjacent epochs are candidates only and secular/time-varying confounding is unresolved.",
        },
        "alpenglow": {
            "candidate_design_a": "Adjacent full-epoch pair e1063/e1064.",
            "candidate_design_b": "Within-e1064 contrast at consensus handoff slot 459653000, keeping the 5000-slot gate-to-handoff interval distinct.",
            "decision": "UNRESOLVED: choose one primary estimand or preregister both as separate estimands; do not combine implicitly.",
        },
        "decisions_required": [
            "Freeze primary outcome and labeling rule before inspecting event-window outcomes.",
            "Choose observational unit, outcome horizon, denominator, and treatment/control interpretation.",
            "Approve whether slot-time transitions are separate step-specific contrasts and address sequential/global confounding.",
            "Choose the Alpenglow adjacent-epoch contrast, handoff discontinuity, or separately preregister both.",
            "Approve sampling frame, overlap handling, missingness rules, and exclusions before full collection.",
        ],
    }

    exclusions = [
        {"rule": "BAM e854", "decision": "Exclude from treated/control assignment; launch announcement is not verified validator-level treatment; unknown is not untreated.", "evidence": "S-01 proposal and M2-04 epoch-coverage panel; treatment start UNKNOWN_NOT_VERIFIED."},
        {"rule": "Alpenglow gate-to-handoff", "decision": f"Do not classify slots [{gate},{handoff}) as post-consensus treatment; feature gate and consensus handoff are distinct."},
        {"rule": "Skipped / absent blocks", "decision": "Retain slot coverage state; do not inherit the previous leader or silently drop absent slots. Separate assigned-leader mapping from produced-block observations."},
        {"rule": "128-slot boundary pilots", "decision": "Use only as engineering/source pilots; exclude from primary full-epoch causal estimate unless explicitly approved."},
        {"rule": "Incomplete leader schedule", "decision": "Do not impute an absent historical schedule; window is not analysis-ready until slot-to-leader coverage is verified."},
    ]

    all_source_hashes_match = all(item["matches"] for item in source_checks)
    structural_checks_pass = all(item["pass"] for item in assertions)
    m2_03_status = m2_03.get("decision", "")
    leader_schedule_gaps = [1020, 1024]
    return {
        "schema_version": "solanamev.s01.window_design_audit.v1",
        "run_label": run_label,
        "recorded_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "proposal_status": "PROPOSED_NOT_APPROVED",
        "s01_notion_status": "Chờ kiểm chứng",
        "m2_03_notion_status": "Chờ kiểm chứng",
        "approval": {"research_design_self_approved": False, "approval_owner": proposal.get("approval_owner")},
        "source_evidence": {
            "protocol_timeline": {"path": TIMELINE_PATH.relative_to(ROOT).as_posix(), "sha256": timeline_hash, "rpc_context_slot": timeline.get("get_multiple_accounts_context_slot")},
            "prior_window_proposal": {"path": PROPOSAL_PATH.relative_to(ROOT).as_posix(), "sha256": proposal_hash},
            "protocol_timeline_markdown": {"path": TIMELINE_MD_PATH.relative_to(ROOT).as_posix(), "sha256": source_checks[1]["actual_sha256"]},
            "m2_04_epoch_coverage": {"path": M2_04_COVERAGE_PATH.relative_to(ROOT).as_posix(), "sha256": source_checks[3]["actual_sha256"]},
            "m2_03_public_source_review": {"path": M2_03_REVIEW_PATH.relative_to(ROOT).as_posix(), "sha256": source_checks[4]["actual_sha256"]},
            "m2_01_alpenglow_pilot": {"path": M2_01_PILOT_PATH.relative_to(ROOT).as_posix(), "sha256": source_checks[5]["actual_sha256"], "window": observed_pilot},
            "hash_checks": source_checks,
        },
        "verified_protocol_milestones": slot_time_windows,
        "alpenglow": {
            "gate_slot": gate,
            "consensus_handoff_slot": handoff,
            "gate_to_handoff_slots": handoff - gate,
            "candidate_full_epoch_pair": {"pre": apre, "post": apost},
            "existing_pilot": apilot,
            "causal_window_status": "PROPOSED_NOT_APPROVED",
        },
        "bam": {
            "announcement_date": bam["announcement_date"],
            "candidate_epoch": bam["candidate_epoch_from_date_mapping"],
            "observed_status_count": bam["candidate_epoch_observed_status_count"],
            "treatment_start_status": bam["treatment_start_status"],
            "window_proposed": False,
            "e854_coverage_rows_in_local_csv": len(e854_rows),
            "e854_coverage_row": e854_rows[0] if e854_rows else None,
            "decision": "Keep treatment start unknown; e854 is excluded as an adoption boundary.",
        },
        "estimand_review": estimands,
        "exclusion_rules": exclusions,
        "m2_03_dependency": {
            "epochs_without_verified_full_schedule": leader_schedule_gaps,
            "public_source_review_decision": m2_03_status,
            "e1064_provider_vs_old_faithful_delta": -590,
            "window_freeze_blocked_by_leader_coverage": True,
        },
        "assertions": assertions,
        "acceptance": {
            "feature_epoch_slot_source_confidence_table_present": table_present,
            "announcement_not_misused_as_bam_treatment": all(bam_checks.values()) and e854_unknown,
            "window_arithmetic_and_source_integrity_pass": all_source_hashes_match and structural_checks_pass,
            "estimand_and_exclusion_audit_recorded": True,
            "research_design_approved": False,
            "s01_dod": "BLOCKED_APPROVAL_AND_ESTIMAND_DECISIONS_PENDING",
        },
        "blockers": [
            "Research group has not approved the estimand, primary outcome, unit/horizon, or window choice.",
            "BAM validator-level adoption start remains unknown; e854 cannot define treatment/control.",
            "M2-03 lacks complete verified leader schedules for e1020/e1024; full window readiness is not established.",
        ],
        "reproduction": {
            "command_template": "python research/solana/validation/audit_research_window_design.py --run-label r1 --output research/solana/validation/evidence/s01-window-design-r1.json",
            "inputs_read_only": True,
            "no_network_access": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-label", choices=("r1", "r2"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing evidence: {output}")
    report = audit(args.run_label)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "run_label": args.run_label,
        "report": output.as_posix(),
        "hash_checks_pass": all(item["matches"] for item in report["source_evidence"]["hash_checks"]),
        "structural_checks_pass": all(item["pass"] for item in report["assertions"]),
        "s01_dod": report["acceptance"]["s01_dod"],
        "estimand_status": report["estimand_review"]["status"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
