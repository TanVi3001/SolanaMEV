#!/usr/bin/env python3
"""Independent consistency checks for S-01 audit Run 1 and Run 2."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
SLOTS_PER_EPOCH = 432_000


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    content = path.read_bytes()
    if path.suffix in {".json", ".md", ".py"}:
        content = content.replace(b"\r\n", b"\n")
    digest.update(content)
    return digest.hexdigest()


def verify_report(path: Path, expected_label: str) -> dict[str, Any]:
    report = load(path)
    results: list[dict[str, Any]] = []
    results.append({"check": f"{expected_label}_label", "pass": report.get("run_label") == expected_label})
    results.append({"check": f"{expected_label}_status_remains_unapproved", "pass": report.get("proposal_status") == "PROPOSED_NOT_APPROVED" and report.get("approval", {}).get("research_design_self_approved") is False})
    checks = report.get("source_evidence", {}).get("hash_checks", [])
    recomputed = []
    for item in checks:
        source_path = ROOT / item["path"]
        exists = source_path.is_file()
        actual = hash_file(source_path) if exists else None
        recomputed.append({
            "path": item["path"],
            "exists": exists,
            "expected": item.get("expected_sha256"),
            "recorded": item.get("actual_sha256"),
            "recomputed": actual,
            "pass": exists and item.get("actual_sha256") == actual and item.get("matches") is True
            and (item.get("expected_sha256") is None or item.get("expected_sha256") == actual),
        })
    results.append({"check": f"{expected_label}_all_source_hashes_recomputed", "pass": bool(recomputed) and all(item["pass"] for item in recomputed), "sources": recomputed})

    source_evidence = report.get("source_evidence", {})
    timeline_path = ROOT / source_evidence["protocol_timeline"]["path"]
    timeline_md_path = ROOT / source_evidence["protocol_timeline_markdown"]["path"]
    timeline = load(timeline_path)
    has_table = "| Feature | Epoch / slot | Source | Confidence |" in timeline_md_path.read_text(encoding="utf-8") and len(timeline.get("feature_accounts", [])) == 5
    results.append({"check": f"{expected_label}_feature_epoch_slot_source_confidence_table", "pass": has_table})
    coverage_path = ROOT / source_evidence["m2_04_epoch_coverage"]["path"]
    with coverage_path.open("r", encoding="utf-8-sig", newline="") as handle:
        coverage = list(csv.DictReader(handle))
    e854 = [row for row in coverage if row.get("epoch") == "854"]
    e854_unknown = len(e854) == 1 and e854[0].get("bam_unknown_n") == e854[0].get("panel_n")
    results.append({"check": f"{expected_label}_e854_unknown_rechecked_from_csv", "pass": e854_unknown, "row": e854[0] if e854 else None})
    pilot_path = ROOT / source_evidence["m2_01_alpenglow_pilot"]["path"]
    pilot = load(pilot_path)
    pilot_window = pilot.get("bounded_real_collection", {}).get("window", {})
    pilot_ok = pilot_window.get("start_inclusive") == 459_652_872 and pilot_window.get("end_exclusive") == 459_653_128 and pilot_window.get("slot_count") == 256 and pilot_window.get("protocol_boundary_slot") == 459_653_000
    results.append({"check": f"{expected_label}_alpenglow_pilot_verified_from_source", "pass": pilot_ok, "window": pilot_window})

    for item in report.get("verified_protocol_milestones", []):
        pre, post = item["pre_epoch"], item["post_epoch"]
        assertions = {
            "pre_is_432000": pre["slot_count"] == SLOTS_PER_EPOCH,
            "post_is_432000": post["slot_count"] == SLOTS_PER_EPOCH,
            "epochs_adjacent": pre["end_slot_exclusive"] == post["start_slot_inclusive"],
            "effect_slot_at_post_start": item["runtime_effect_start_slot"] == post["start_slot_inclusive"],
            "not_approved": item["window_status"] == "PROPOSED_NOT_APPROVED",
        }
        results.extend({"check": f"{item['milestone']}::{name}", "pass": ok} for name, ok in assertions.items())

    alpenglow = report["alpenglow"]
    results.append({"check": "Alpenglow_gate_handoff_distinct", "pass": alpenglow["gate_slot"] + 5_000 == alpenglow["consensus_handoff_slot"]})
    results.append({"check": "BAM_treatment_unknown", "pass": report["bam"]["treatment_start_status"] == "UNKNOWN_NOT_VERIFIED" and not report["bam"]["window_proposed"]})
    results.append({"check": "estimand_not_approved", "pass": report["estimand_review"]["status"] == "NOT_APPROVED_AND_NOT_FULLY_SPECIFIED"})
    results.append({"check": "M2_03_leader_gaps_explicit", "pass": report["m2_03_dependency"]["epochs_without_verified_full_schedule"] == [1020, 1024]})
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "file_sha256": hash_file(path),
        "checks": results,
        "all_pass": all(item["pass"] for item in results),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r1", type=Path, required=True)
    parser.add_argument("--r2", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing evidence: {output}")
    r1 = verify_report(args.r1.resolve(), "r1")
    r2 = verify_report(args.r2.resolve(), "r2")
    first, second = load(args.r1.resolve()), load(args.r2.resolve())
    fields = (
        "verified_protocol_milestones", "alpenglow", "bam", "estimand_review", "exclusion_rules",
        "m2_03_dependency", "acceptance", "blockers",
    )
    repeatability = {field: first.get(field) == second.get(field) for field in fields}
    report = {
        "schema_version": "solanamev.s01.window_design_independent_check.v1",
        "run_reports": [r1, r2],
        "repeatability": repeatability,
        "independent_decision": "PASS_PROPOSAL_ARITHMETIC_AND_PROVENANCE_BLOCKED_ON_RESEARCH_APPROVAL",
        "definition_of_done": {
            "protocol_table_and_provenance": "PASS" if all(check.get("pass") for check in r1["checks"] if "feature_epoch_slot_source_confidence_table" in check["check"] or "all_source_hashes_recomputed" in check["check"]) else "FAIL",
            "verified_boundaries_bam_unknown_and_pilot": "PASS" if all(check.get("pass") for check in r1["checks"] if "BAM_treatment_unknown" in check["check"] or "Alpenglow_gate_handoff_distinct" in check["check"] or "alpenglow_pilot_verified_from_source" in check["check"]) else "FAIL",
            "research_design_decisions_and_approval": "BLOCKED",
        },
        "notion_status_change": False,
    }
    report["all_checks_pass"] = r1["all_pass"] and r2["all_pass"] and all(repeatability.values())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "independent_report": output.as_posix(),
        "all_checks_pass": report["all_checks_pass"],
        "repeatability": repeatability,
        "s01_dod": "BLOCKED_APPROVAL_AND_ESTIMAND_DECISIONS_PENDING",
    }, ensure_ascii=False, indent=2))
    return 0 if report["all_checks_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
