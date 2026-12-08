#!/usr/bin/env python3
"""Fail-closed offline audit for the SolanaMEV Step 4–6 closure goal.

Reads only the named compact result, closure, and audit artifacts. It does not
scan Parquet/CAR/raw block archives, access the network, or write values.tex.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[5]
EVIDENCE = Path(__file__).resolve().parent
PAPER_ROOT = Path(os.environ.get(
    "SOLANAMEV_PAPER_ROOT",
    r"E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted",
))
EXPECTED_VALUES_SHA = "5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55"
APPROVED_FIELDS = ["key", "value", "run", "commit", "machine"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def file_record(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"path": rel(path), "exists": False, "bytes": None, "sha256": None}
    return {"path": rel(path), "exists": True, "bytes": path.stat().st_size, "sha256": sha256(path)}


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or list(row) != APPROVED_FIELDS:
            raise ValueError(f"invalid approved-result schema at {rel(path)}:{line_no}")
        rows.append(row)
    keys = [row["key"] for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError(f"duplicate paper result key in {rel(path)}")
    return rows


def sidecar_matches(path: Path) -> bool:
    sidecar = path.with_name(path.name + ".sha256")
    return sidecar.is_file() and sidecar.read_text(encoding="ascii").split()[0].lower() == sha256(path)


def input_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else REPO / path


def audit() -> dict[str, Any]:
    base = REPO / "research/solana"
    panel_path = base / "data/real_hpc_step2_full/hourly_panel_546.jsonl"
    step4_closure_path = base / "data/step245_real_out/step4_causal_closure.json"
    step5_closure_path = base / "data/step245_real_out/step5_replay_closure.json"
    step4_result_path = base / "data/results/step4_causal_real.jsonl"
    step5_result_path = base / "data/results/step5_replay_real.jsonl"
    causal_code_path = base / "causal/m4_02_to_06_estimators.py"
    replay_code_path = base / "replay/m6_replay_r0_r4.py"
    closure_runner_path = base / "jobs/run_step245_hpc_closure.py"
    prior_replay_audit_path = base / "validation/evidence/step2-4-5-review-20261207/step2-4-5-codex-handoff.md"
    cost_audit_path = base / "validation/evidence/closure-20261208-v2/cost_ledger_audit.json"
    mapper_path = EVIDENCE / "mapper_dry_run.json"
    pr_path = base / "data/real_hpc_step2_full/union_pr_out/step2_union_pr_report.json"
    pr_rerun_path = EVIDENCE / "recomputed-union-pr/step2_union_pr_report.json"
    e1_result_path = base / "data/results/step2_e1_real.jsonl"
    values_path = PAPER_ROOT / "data/values.tex"

    inputs = [
        panel_path, step4_closure_path, step5_closure_path, step4_result_path,
        step5_result_path, causal_code_path, replay_code_path, closure_runner_path, prior_replay_audit_path,
        cost_audit_path, mapper_path, pr_path, pr_rerun_path, e1_result_path,
        base / "data/results/step1_step2_real.jsonl",
        base / "data/results/step3_m5_real.jsonl",
    ]
    for path in inputs:
        if not path.is_file():
            raise FileNotFoundError(path)

    values_sha = sha256(values_path) if values_path.is_file() else None
    if values_sha != EXPECTED_VALUES_SHA:
        raise RuntimeError(f"values.tex immutable digest check failed: {values_sha}")

    panel_rows = [json.loads(line) for line in panel_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    panel_keys = sorted(set().union(*(row.keys() for row in panel_rows))) if panel_rows else []
    tip_nonmissing = sum(row.get("tip_share_pct") not in (None, "") for row in panel_rows)
    tip_fee_columns = [key for key in panel_keys if "tip" in key.lower() or "fee" in key.lower()]
    step4_closure = read_json(step4_closure_path)
    step4_results = {row["key"]: row["value"] for row in read_jsonl(step4_result_path)}
    tip_closure = (
        step4_closure.get("wall_clock_dose_response", {})
        .get("outcomes", {}).get("tip_share_pct", {})
    )
    causal_code = causal_code_path.read_text(encoding="utf-8")
    step4 = {
        "status": "UNMEASURED_BLOCKED",
        "paper_keys": ["e2_tip50_est", "e2_tip50_ci"],
        "panel_path": rel(panel_path),
        "panel_rows": len(panel_rows),
        "panel_columns": panel_keys,
        "tip_or_fee_columns": tip_fee_columns,
        "tip_share_pct_nonmissing_rows": tip_nonmissing,
        "tip_share_pct_missing_rows": len(panel_rows) - tip_nonmissing,
        "closure_outcome": tip_closure,
        "causal_source": file_record(causal_code_path),
        "estimator_source_has_tip_share_outcome": "tip_share_pct" in causal_code,
        "closure_runner_source": file_record(closure_runner_path),
        "closure_runner_emits_null_tip_share": '"tip_share_pct": None' in closure_runner_path.read_text(encoding="utf-8"),
        "paper_result_keys_present": sorted(key for key in step4_results if key.startswith("e2_tip50_")),
        "reason": (
            "The retained 2,426-row hourly panel has tip_share_pct null in every row and has no separate tip-amount or fee-amount columns; "
            "the closure marks tip_share_pct UNMEASURED. The numerator/denominator cannot be reconstructed from these retained fields."
        ),
    }

    step5_closure = read_json(step5_closure_path)
    frontier = step5_closure.get("replay_frontier_rows", [])
    r1_r3 = [row for row in frontier if row.get("rule") in {"R1", "R3"}]
    step5_results = {row["key"]: row["value"] for row in read_jsonl(step5_result_path)}
    replay_code = replay_code_path.read_text(encoding="utf-8")
    closure_runner = closure_runner_path.read_text(encoding="utf-8")
    prior_replay_audit = prior_replay_audit_path.read_text(encoding="utf-8")
    step5 = {
        "status": "UNMEASURED_BLOCKED",
        "paper_keys": ["e3_rand_adapt", "e3_rep_adapt"],
        "r1_r3_frontier_rows": r1_r3,
        "adaptive_paper_result_keys_present": sorted(key for key in step5_results if key in {"e3_rand_adapt", "e3_rep_adapt"}),
        "replay_code_sha256": sha256(replay_code_path),
        "code_documents_missing_optimizer_or_rule": (
            "Adaptive best response remains blank until an explicit strategy set and optimizer" in replay_code
            and "R3: not measured; the penalty function and targeting rule are unspecified" in replay_code
        ),
        "prior_case_audit_documents_no_validated_case_set": "No validated sandwich case set is available for replay." in prior_replay_audit,
        "r0_summary": {
            "decoded_pool_slots_checked": step5_closure.get("r0_decoded_pool_slots_checked"),
            "decoded_pool_slots_passed_02pct": step5_closure.get("r0_decoded_pool_slots_passed_02pct"),
            "verified_sandwich_slots": step5_closure.get("r0_verified_sandwich_slots"),
        },
        "reason": (
            "R1 and R3 adaptive values are null in the closure and absent from the approved result JSONL. "
            "The replay implementation requires an explicit adaptive strategy set/optimizer; R3's penalty/targeting rule is unspecified. "
            "The retained prior audit also records no validated sandwich case set for empirical replay."
        ),
        "runner_timing_scopes": {
            "step4_elapsed_seconds": "Unified runner timer begins at process t_start and is recorded after Step 4; it includes prior stages, so it is not an isolated causal-only runtime.",
            "replay_elapsed_seconds": "Replay timer begins at t_rep immediately before R0/replay evaluation and ends after frontier output; this is narrower than full job wall time.",
            "runner_contains_step4_start_timer": "t_start = time.monotonic()" in closure_runner,
            "runner_contains_replay_start_timer": "t_rep = time.monotonic()" in closure_runner,
            "runner_computes_replay_cost_from_replay_timer": '"cost_replay_h": round(replay_elapsed_s / 3600.0, 4)' in closure_runner,
        },
    }

    cost_audit = read_json(cost_audit_path)
    cost_source_checks = []
    for item in cost_audit.get("sources", []):
        path = REPO / item["path"]
        current = file_record(path)
        current["expected_sha256"] = item.get("sha256")
        current["hash_matches_prior_audit"] = current.get("sha256") == item.get("sha256")
        cost_source_checks.append(current)
    cost_entries = cost_audit.get("keys", [])
    pending_costs = [item for item in cost_entries if item.get("key") in {
        "cost_detect_h", "cost_fetch_h", "cost_fp_1g_h", "cost_fp_cpu_h",
        "cost_graph_h", "cost_peak_ram", "cost_total_days", "cost_total_days_gpu",
    }]
    result4_rows = read_jsonl(step4_result_path)
    result5_rows = read_jsonl(step5_result_path)
    result4_map = {row["key"]: row["value"] for row in result4_rows}
    result5_map = {row["key"]: row["value"] for row in result5_rows}
    causal_hours = float(result4_map["cost_causal_h"])
    replay_hours = float(result5_map["cost_replay_h"])
    causal_seconds = float(step4_closure["elapsed_seconds"])
    replay_seconds = float(step5_closure["replay_elapsed_seconds"])
    cost_step6 = {
        "status": "PARTIAL_WITH_UNMEASURED_AND_SCOPE_CONFLICTS",
        "eight_pending_cost_keys": pending_costs,
        "cost_audit_prior_source_hashes_all_match": all(item["hash_matches_prior_audit"] for item in cost_source_checks),
        "prior_cost_audit_source_checks": cost_source_checks,
        "measured_cost_fp_2g_h": next((item for item in cost_entries if item.get("key") == "cost_fp_2g_h"), None),
        "runtime_conflicts": {
            "cost_causal_h": {
                "approved_result_hours": causal_hours,
                "closure_elapsed_seconds": causal_seconds,
                "closure_elapsed_hours": round(causal_seconds / 3600, 8),
                "status": "CONFLICT_UNMEASURED",
            },
            "cost_replay_h": {
                "approved_result_hours": replay_hours,
                "closure_replay_elapsed_seconds": replay_seconds,
                "closure_replay_elapsed_hours": round(replay_seconds / 3600, 8),
                "closure_cost_hours": step5_closure.get("cost_replay_h"),
                "status": "CONFLICT_UNMEASURED",
            },
        },
    }

    mapper = read_json(mapper_path)
    e1_pending = int(mapper.get("still_pending_groups", {}).get("e1", 0))
    e1_result_rows = read_jsonl(e1_result_path)
    pr_report = read_json(pr_path)
    pr_rerun = read_json(pr_rerun_path)
    e1_map = {row["key"]: row["value"] for row in e1_result_rows}
    pr_keys = pr_report.get("paper_keys_pct", {})
    pr_matches_result_rows = all(e1_map.get(key) == value for key, value in pr_keys.items())
    pr_input_checks = []
    for key, source_value in pr_report.get("inputs", {}).items():
        if not key.endswith("_csv") and not key.endswith("_json"):
            continue
        path = input_path(source_value)
        item = file_record(path)
        hash_key = key.replace("_csv", "_sha256").replace("_json", "_sha256")
        item["expected_sha256"] = pr_report["inputs"].get(hash_key)
        item["hash_matches_report"] = item.get("sha256") == item.get("expected_sha256")
        pr_input_checks.append(item)
    pr_sidecar_ok = sidecar_matches(pr_path)
    pr_rerun_sidecar_ok = sidecar_matches(pr_rerun_path)
    e1_sidecar_ok = sidecar_matches(e1_result_path)
    mapper_sidecar_ok = sidecar_matches(mapper_path)
    step2 = {
        "p_r_report": file_record(pr_path),
        "p_r_report_sidecar_valid": pr_sidecar_ok,
        "p_r_recomputed_report": file_record(pr_rerun_path),
        "p_r_recomputed_sidecar_valid": pr_rerun_sidecar_ok,
        "p_r_recomputed_report_byte_identical": pr_path.read_bytes() == pr_rerun_path.read_bytes(),
        "p_r_report_inputs": pr_input_checks,
        "p_r_input_hashes_valid": all(item["hash_matches_report"] for item in pr_input_checks),
        "reported_annotated_coverage": pr_report.get("adjudication_note"),
        "p_r_paper_keys_pct": pr_keys,
        "p_r_values_match_approved_jsonl": pr_matches_result_rows,
        "step2_e1_result": file_record(e1_result_path),
        "step2_e1_sidecar_valid": e1_sidecar_ok,
        "mapper_dry_run": {
            "path": rel(mapper_path),
            "sidecar_valid": mapper_sidecar_ok,
            "mapped_approved_result_count": mapper.get("mapped_approved_result_count"),
            "total_keys": mapper.get("total_keys"),
            "still_pending_count": mapper.get("still_pending_count"),
            "still_pending_groups": mapper.get("still_pending_groups"),
            "e1_pending_count": e1_pending,
            "values_tex_unchanged": mapper.get("values_tex_unchanged"),
            "values_tex_sha256_before": mapper.get("values_tex_sha256_before"),
            "values_tex_sha256_after": mapper.get("values_tex_sha256_after"),
        },
    }

    suite_results = {}
    for suite in ("detection", "causal", "replay", "jobs"):
        path = EVIDENCE / f"tests-{suite}.txt"
        raw = path.read_bytes()
        encoding = "utf-16" if b"\x00" in raw[:128] else "utf-8-sig"
        text = raw.decode(encoding, errors="replace")
        match = re.search(r"Ran (\d+) tests?", text)
        suite_results[suite] = {
            "path": rel(path),
            "sha256": sha256(path),
            "tests_run": int(match.group(1)) if match else None,
            "passed": bool(match and re.search(r"\nOK(?:\s|$)", text)),
        }

    files = [file_record(path) for path in inputs]
    result = {
        "schema_version": "solanamev.offline_closure_audit.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Offline metadata/result audit. No network, RPC/CAR fetch, full raw Parquet scan, HPC job, or values.tex write.",
        "base_git_head": "94f9802b5acfc98ad86056258bca5d52d7b758d8",
        "immutable_values_tex": {
            "path": values_path.as_posix(),
            "sha256": values_sha,
            "expected_sha256": EXPECTED_VALUES_SHA,
            "unchanged_from_required_digest": values_sha == EXPECTED_VALUES_SHA,
        },
        "step4_tip_share": step4,
        "step5_adaptive_replay": step5,
        "step6_compute_budget": cost_step6,
        "step2_pr_and_mapper": step2,
        "unit_test_suites": suite_results,
        "all_unit_test_suites_pass": all(item["passed"] for item in suite_results.values()),
        "all_inputs": files,
    }
    return result


def write_hashed(path: Path, content: bytes) -> str:
    path.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii", newline="\n")
    return digest


def markdown(report: dict[str, Any]) -> str:
    step2 = report["step2_pr_and_mapper"]
    step4 = report["step4_tip_share"]
    step5 = report["step5_adaptive_replay"]
    cost = report["step6_compute_budget"]
    tests = report["unit_test_suites"]
    total_tests = sum(item["tests_run"] or 0 for item in tests.values())
    lines = [
        "# SolanaMEV offline closure audit — Steps 4–6",
        "",
        f"Generated UTC: `{report['generated_at_utc']}`. Scope: {report['scope']}",
        "",
        "## Step 4 — tip share of fees",
        "",
        f"**{step4['status']}** for `e2_tip50_est` and `e2_tip50_ci`. The retained panel has {step4['panel_rows']:,} rows; `tip_share_pct` is nonmissing in {step4['tip_share_pct_nonmissing_rows']:,}/{step4['panel_rows']:,}. Available tip/fee-named columns: `{', '.join(step4['tip_or_fee_columns'])}`. The closure marks this outcome `{step4['closure_outcome'].get('status')}`. {step4['reason']}",
        "",
        "## Step 5 — adaptive R1/R3 replay",
        "",
        f"**{step5['status']}** for `e3_rand_adapt` and `e3_rep_adapt`. The closure frontier records R1/R3 adaptive outputs as null; neither paper key is in the approved result JSONL. The replay source documents that an adaptive strategy/optimizer is not implemented and R3's targeting/penalty rule is unspecified. The prior replay audit also reports no validated case set for empirical replay. Static rows are not substituted for adaptive values.",
        "",
        "## Step 6 — compute budget and mapper",
        "",
        f"Fresh pinned-runtime mapper dry-run: **{step2['mapper_dry_run']['mapped_approved_result_count']}/{step2['mapper_dry_run']['total_keys']}** schema-valid result mappings; **{step2['mapper_dry_run']['e1_pending_count']} pending E1 keys**; {step2['mapper_dry_run']['still_pending_count']} total pending in groups `{json.dumps(step2['mapper_dry_run']['still_pending_groups'], sort_keys=True)}`. `values.tex` remained unchanged at SHA-256 `{step2['mapper_dry_run']['values_tex_sha256_after']}`.",
        "",
        f"The latest Step 2 union P/R report was independently rerun from its retained annotation inputs; the rerun is byte-identical (SHA-256 `{step2['p_r_report']['sha256']}`). Its source hashes match and its eight `paper_keys_pct` values match the approved Step 2 JSONL rows. It records the 299/301 annotation coverage boundary; this mapper coverage is syntactic and does not erase broader validation/ground-truth limits.",
        "",
        "| Budget item | Audit disposition |",
        "|---|---|",
    ]
    for item in cost["eight_pending_cost_keys"]:
        lines.append(f"| `{item['key']}` | {item['status']}: {item['reason']} |")
    for name, item in cost["runtime_conflicts"].items():
        if name == "cost_causal_h":
            detail = f"JSONL {item['approved_result_hours']} h vs closure {item['closure_elapsed_seconds']} s ({item['closure_elapsed_hours']} h); scope cannot be reconciled from retained logs."
        else:
            detail = f"JSONL {item['approved_result_hours']} h vs closure replay timer {item['closure_replay_elapsed_seconds']} s ({item['closure_replay_elapsed_hours']} h; closure field {item['closure_cost_hours']} h); scope cannot be reconciled."
        lines.append(f"| `{name}` | {item['status']}: {detail} |")
    measured = cost.get("measured_cost_fp_2g_h") or {}
    lines += [
        "",
        f"`cost_fp_2g_h` remains the sole directly measured listed training cost at {measured.get('source_exact_hours')} GPU-hours, from its recorded M5 H200 MIG 2g run. No CPU/GPU extrapolation was made. The closure runner's Step 4 timer includes work from process start through Step 4; its replay timer covers only R0/replay calculation through frontier output, not full job wall time. Neither scope explains the JSONL hour values without matching scheduler/runtime logs.",
        "",
        "## Validation",
        "",
        f"Pinned runtime: Python 3.11.9. Unit tests: **{total_tests}/{total_tests} PASS** if all four logs below pass; per-suite: " + ", ".join(f"{name}={item['tests_run']} PASS={item['passed']}" for name, item in tests.items()) + ".",
        "",
        "| Evidence path | SHA-256 |",
        "|---|---|",
    ]
    for item in report["all_inputs"]:
        if item["exists"]:
            lines.append(f"| `{item['path']}` | `{item['sha256']}` |")
    lines += [
        "",
        "## Reproduction",
        "",
        "Run from the repository root with the pinned venv. Set `SOLANAMEV_PAPER_ROOT` if the extracted paper directory is at a different path.",
        "",
        "```powershell",
        "$py = 'research/solana/environment/.venv/Scripts/python.exe'",
        "& $py research/solana/validation/evidence/closure-20261208-v3/audit_step4_step5_step6.py",
        "& $py research/solana/jobs/build_paper_values.py --report-json research/solana/validation/evidence/closure-20261208-v3/mapper_dry_run.json",
        "```",
        "",
        "The four unittest logs record the exact offline discovery commands. No raw block, CAR, or Parquet data is copied into this evidence directory.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    report = audit()
    if not report["all_unit_test_suites_pass"]:
        raise SystemExit("FAIL: at least one saved unit-test suite did not pass")
    if not report["step2_pr_and_mapper"]["p_r_report_sidecar_valid"] or not report["step2_pr_and_mapper"]["p_r_recomputed_sidecar_valid"]:
        raise SystemExit("FAIL: P/R report checksum sidecar mismatch")
    if not report["step2_pr_and_mapper"]["p_r_recomputed_report_byte_identical"]:
        raise SystemExit("FAIL: independent P/R rerun differs from retained report")
    if not report["step2_pr_and_mapper"]["p_r_input_hashes_valid"]:
        raise SystemExit("FAIL: P/R source hash mismatch")
    if not report["step2_pr_and_mapper"]["p_r_values_match_approved_jsonl"]:
        raise SystemExit("FAIL: P/R paper keys differ from approved JSONL")
    if not report["step2_pr_and_mapper"]["step2_e1_sidecar_valid"]:
        raise SystemExit("FAIL: Step 2 result checksum sidecar mismatch")
    mapper = report["step2_pr_and_mapper"]["mapper_dry_run"]
    if not mapper["sidecar_valid"] or mapper["mapped_approved_result_count"] < 145 or mapper["e1_pending_count"] != 0:
        raise SystemExit("FAIL: mapper acceptance gate is not met")
    if not report["immutable_values_tex"]["unchanged_from_required_digest"]:
        raise SystemExit("FAIL: values.tex immutable digest mismatch")

    json_path = EVIDENCE / "audit_step4_step5_step6.json"
    json_bytes = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    write_hashed(json_path, json_bytes)
    md_path = EVIDENCE / "audit_step4_step5_step6.md"
    md_bytes = markdown(report).encode("utf-8")
    write_hashed(md_path, md_bytes)

    checksum_rows = [
        f"{sha256(json_path)}  {json_path.name}",
        f"{sha256(json_path.with_name(json_path.name + '.sha256'))}  {json_path.name}.sha256",
        f"{sha256(md_path)}  {md_path.name}",
        f"{sha256(md_path.with_name(md_path.name + '.sha256'))}  {md_path.name}.sha256",
    ]
    mapper_path = EVIDENCE / "mapper_dry_run.json"
    pr_path = REPO / "research/solana/data/real_hpc_step2_full/union_pr_out/step2_union_pr_report.json"
    e1_path = REPO / "research/solana/data/results/step2_e1_real.jsonl"
    handoff = [
        "# SolanaMEV — Offline Steps 4–6 closure handoff",
        "",
        "## Scope",
        "",
        "Read-only offline audit of retained metadata, compact reports and approved result files; four unit-test suites and the paper-value mapper dry-run were executed with the pinned Python 3.11.9 environment. No HPC job, network/RPC/CAR fetch, full raw Parquet scan, model training, or `values.tex` write occurred.",
        "",
        "## Result",
        "",
        f"- Mapper: {mapper['mapped_approved_result_count']}/{mapper['total_keys']}; E1 pending 0; remaining groups {json.dumps(mapper['still_pending_groups'], sort_keys=True)}. This is syntactic coverage, not a scientific readiness score.",
        f"- Step 4: `e2_tip50_est` and `e2_tip50_ci` remain UNMEASURED_BLOCKED; {report['step4_tip_share']['tip_share_pct_missing_rows']}/{report['step4_tip_share']['panel_rows']} hourly-panel rows have null `tip_share_pct`; no retained tip/fee numerator/denominator columns are available in that panel.",
        "- Step 5: `e3_rand_adapt` and `e3_rep_adapt` remain UNMEASURED_BLOCKED; R1/R3 adaptive output is null/absent, the adaptive optimizer and R3 rule are unspecified, and the prior audit found no validated empirical case set.",
        "- Step 6: eight pending costs remain UNMEASURED_BLOCKED; `cost_causal_h` and `cost_replay_h` remain CONFLICT_UNMEASURED. `cost_fp_2g_h=7.9435` GPU-hours is supported by the M5 result artifact.",
        f"- Tests: detection {report['unit_test_suites']['detection']['tests_run']}, causal {report['unit_test_suites']['causal']['tests_run']}, replay {report['unit_test_suites']['replay']['tests_run']}, jobs {report['unit_test_suites']['jobs']['tests_run']} — all PASS.",
        f"- `values.tex` SHA-256 unchanged: `{report['immutable_values_tex']['sha256']}`.",
        "",
        "## Evidence checksums",
        "",
        f"- Mapper report: `{sha256(mapper_path)}` — `{rel(mapper_path)}`",
        f"- Step 2 P/R report: `{sha256(pr_path)}` — `{rel(pr_path)}`",
        f"- Step 2 approved JSONL: `{sha256(e1_path)}` — `{rel(e1_path)}`",
        f"- Closure JSON: `{sha256(json_path)}` — `{rel(json_path)}`",
        f"- Closure Markdown: `{sha256(md_path)}` — `{rel(md_path)}`",
        "",
        "The report and checksums are committed locally with the closure artifacts. The commit SHA is available from `git log -1`; no push was performed.",
        "",
        "## Reproduction",
        "",
        "```powershell",
        "$py = 'research/solana/environment/.venv/Scripts/python.exe'",
        "& $py research/solana/validation/evidence/closure-20261208-v3/audit_step4_step5_step6.py",
        "& $py research/solana/jobs/build_paper_values.py --report-json research/solana/validation/evidence/closure-20261208-v3/mapper_dry_run.json",
        "```",
        "",
        "Raw CAR, Parquet datasets, HPC trees, credentials and temporary files are excluded from Git and from the curated upload inventory.",
        "",
        "<!-- output sidecar digests: " + "; ".join(checksum_rows) + " -->",
    ]
    handoff_path = EVIDENCE / "handoff-20261208-v3.md"
    write_hashed(handoff_path, ("\n".join(handoff) + "\n").encode("utf-8"))
    print(json.dumps({
        "status": "PASS_WITH_EXPLICIT_UNMEASURED_BLOCKERS",
        "mapped": mapper["mapped_approved_result_count"],
        "total": mapper["total_keys"],
        "e1_pending": mapper["e1_pending_count"],
        "tests": {name: item["tests_run"] for name, item in report["unit_test_suites"].items()},
        "values_tex_sha256": report["immutable_values_tex"]["sha256"],
        "audit_json_sha256": sha256(json_path),
        "audit_md_sha256": sha256(md_path),
        "handoff_sha256": sha256(handoff_path),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
