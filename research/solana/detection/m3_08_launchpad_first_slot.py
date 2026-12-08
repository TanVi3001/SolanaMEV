"""First-launch-slot non-creator buy measurement with explicit coverage gates.

The structural event is a successful target-token buy after pool initialization
in the same slot, excluding the launch creator and supplied funder/exclusion
addresses. This is a first-slot sniping *candidate* proxy; it does not prove a
wallet is automated or attribute common ownership.
"""

from __future__ import annotations

import hashlib
import argparse
import csv
import json
import math
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


TOOL_VERSION = "m3-launchpad-first-slot-v1.0.0"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class LaunchEvent:
    launch_id: str
    token_mint: str
    pool_id: str
    launch_slot: int
    launch_tx_index: int
    creator: str
    excluded_signers: tuple[str, ...]
    timestamp_unix: int
    leader_id: str
    slot_time_ms: int
    first_slot_complete: bool
    source_id: str
    source_sha256: str

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "LaunchEvent":
        result = cls(
            launch_id=str(row.get("launch_id", "")).strip(),
            token_mint=str(row.get("token_mint", "")).strip(),
            pool_id=str(row.get("pool_id", "")).strip(),
            launch_slot=int(row["launch_slot"]),
            launch_tx_index=int(row["launch_tx_index"]),
            creator=str(row.get("creator", "")).strip(),
            excluded_signers=tuple(sorted({str(x).strip() for x in (row.get("excluded_signers") or []) if str(x).strip()})),
            timestamp_unix=int(row["timestamp_unix"]),
            leader_id=str(row.get("leader_id", "")).strip(),
            slot_time_ms=int(row["slot_time_ms"]),
            first_slot_complete=row.get("first_slot_complete") is True,
            source_id=str(row.get("source_id", "")).strip(),
            source_sha256=str(row.get("source_sha256", "")).strip().lower(),
        )
        if not result.launch_id or not result.token_mint or not result.pool_id:
            raise ValueError("launch_id, token_mint and pool_id are required")
        if not result.creator:
            raise ValueError("creator must be resolved to apply creator exclusion")
        if result.launch_slot < 0 or result.launch_tx_index < 0 or result.timestamp_unix < 0:
            raise ValueError("launch slot/index/timestamp must be non-negative")
        if result.slot_time_ms not in (200, 250, 300, 350, 400):
            raise ValueError("slot_time_ms must be one of 200, 250, 300, 350, 400")
        if not result.leader_id or not result.source_id or not SHA256_RE.fullmatch(result.source_sha256):
            raise ValueError("leader_id, source_id and valid source_sha256 are required")
        return result


def validate_launch_discovery_coverage(
    manifest: Mapping[str, Any], launches: Sequence[LaunchEvent]
) -> dict[str, Any]:
    """Validate a frozen, source-backed launch discovery scope.

    Per-launch complete first-slot data cannot establish that every launch in
    the study window was discovered. This separate manifest is therefore
    required before the percentage can be interpreted as a window-level rate.
    """
    if manifest.get("schema_version") != "solanamev.launchpad_coverage.v1":
        raise ValueError("coverage manifest schema_version must be solanamev.launchpad_coverage.v1")
    if manifest.get("coverage_complete") is not True:
        raise ValueError("launch discovery coverage must assert coverage_complete=true")
    start = int(manifest.get("start_slot", -1))
    end = int(manifest.get("end_slot_exclusive", -1))
    if start < 0 or end <= start:
        raise ValueError("coverage manifest requires a valid [start_slot, end_slot_exclusive) range")
    programs = manifest.get("launch_program_ids")
    if not isinstance(programs, list) or not programs or any(not str(value).strip() for value in programs):
        raise ValueError("coverage manifest must list the launch programs searched")
    method = str(manifest.get("discovery_method", "")).strip()
    if not method:
        raise ValueError("coverage manifest must describe the launch discovery method")
    source_hashes = manifest.get("source_sha256s")
    if not isinstance(source_hashes, list) or not source_hashes:
        raise ValueError("coverage manifest must list source_sha256s")
    normalized_hashes = {str(value).lower() for value in source_hashes}
    if any(not SHA256_RE.fullmatch(value) for value in normalized_hashes):
        raise ValueError("coverage manifest contains an invalid source SHA-256")
    expected_count = int(manifest.get("launch_record_count", -1))
    if expected_count != len(launches):
        raise ValueError("coverage manifest launch_record_count does not match the input launch records")
    for launch in launches:
        if not start <= launch.launch_slot < end:
            raise ValueError(f"launch {launch.launch_id} falls outside the declared discovery scope")
        if launch.source_sha256 not in normalized_hashes:
            raise ValueError(f"launch {launch.launch_id} source hash is absent from the coverage manifest")
    return {
        "schema_version": manifest["schema_version"],
        "start_slot": start,
        "end_slot_exclusive": end,
        "launch_program_ids": sorted({str(value).strip() for value in programs}),
        "discovery_method": method,
        "launch_record_count": expected_count,
        "coverage_complete": True,
        "hourly_panel_coverage_complete": manifest.get("hourly_panel_coverage_complete") is True,
        "source_sha256s": sorted(normalized_hashes),
    }


def _truthy_success(row: Mapping[str, Any]) -> bool:
    value = row.get("success", row.get("transaction_status"))
    return value is True or str(value).strip().upper() in {"SUCCESS", "TRUE", "1"}


def detect_first_slot_buy_candidates(
    launches: Iterable[LaunchEvent],
    swaps: Iterable[Mapping[str, Any]],
    *,
    allowed_base_mints: set[str] | None = None,
    launch_discovery_complete: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    launch_rows = list(launches)
    swap_rows = [dict(row) for row in swaps]
    ids = [row.launch_id for row in launch_rows]
    token_slot_keys = [(row.token_mint, row.launch_slot) for row in launch_rows]
    if len(ids) != len(set(ids)) or len(token_slot_keys) != len(set(token_slot_keys)):
        raise ValueError("duplicate launch_id or token/launch-slot event")

    # Duplicate extractor rows can arise from repeated ingestion. Collapse
    # byte-equivalent rows before counting; for multi-leg transactions, combine
    # matched legs into one candidate transaction keyed by signature.
    unique_swaps: dict[str, dict[str, Any]] = {}
    for swap in swap_rows:
        identity = json.dumps(swap, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
        unique_swaps[identity] = swap
    by_launch: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for launch in launch_rows:
        if not launch.first_slot_complete:
            continue
        excluded = set(launch.excluded_signers) | {launch.creator}
        for swap in swap_rows:
            if int(swap.get("slot", -1)) != launch.launch_slot:
                continue
            if int(swap.get("tx_index", -1)) <= launch.launch_tx_index:
                continue
            if not _truthy_success(swap):
                continue
            if str(swap.get("token_out", "")) != launch.token_mint:
                continue
            if int(swap.get("amount_out_raw", 0)) <= 0:
                continue
            if launch.pool_id and str(swap.get("pool_id") or "") != launch.pool_id:
                continue
            token_in = str(swap.get("token_in", ""))
            if token_in == launch.token_mint:
                continue
            if allowed_base_mints is not None and token_in not in allowed_base_mints:
                continue
            signer = str(swap.get("trader") or swap.get("fee_payer") or "").strip()
            signature = str(swap.get("signature", "")).strip()
            if not signer or not signature or signer in excluded:
                continue
            tx_index = int(swap["tx_index"])
            amount_out = int(swap["amount_out_raw"])
            candidate = by_launch[launch.launch_id].get(signature)
            if candidate is None:
                by_launch[launch.launch_id][signature] = {
                    "signature": signature,
                    "signer": signer,
                    "slot": launch.launch_slot,
                    "tx_index": tx_index,
                    "token_in_mints": [token_in],
                    "token_amount_out_raw": amount_out,
                    "pool_id": launch.pool_id,
                }
            else:
                if candidate["signer"] != signer or candidate["tx_index"] != tx_index:
                    raise ValueError(f"conflicting signer or transaction index for signature {signature}")
                candidate["token_amount_out_raw"] += amount_out
                candidate["token_in_mints"] = sorted(set(candidate["token_in_mints"]) | {token_in})

    results: list[dict[str, Any]] = []
    for launch in sorted(launch_rows, key=lambda item: (item.launch_slot, item.launch_tx_index, item.launch_id)):
        candidates = sorted(by_launch.get(launch.launch_id, {}).values(), key=lambda row: (row["tx_index"], row["signature"]))
        complete = launch.first_slot_complete
        results.append({
            "launch_id": launch.launch_id,
            "token_mint": launch.token_mint,
            "pool_id": launch.pool_id,
            "launch_slot": launch.launch_slot,
            "launch_tx_index": launch.launch_tx_index,
            "timestamp_unix": launch.timestamp_unix,
            "leader_id": launch.leader_id,
            "slot_time_ms": launch.slot_time_ms,
            "coverage_status": "COMPLETE" if complete else "INCOMPLETE_FIRST_SLOT_SOURCE",
            "candidate_first_slot_buy": bool(candidates) if complete else None,
            "candidate_buy_count": len(candidates) if complete else None,
            "candidate_buyers": sorted({row["signer"] for row in candidates}) if complete else [],
            "candidate_buys": candidates if complete else [],
            "source_id": launch.source_id,
            "source_sha256": launch.source_sha256,
        })

    total = len(results)
    complete_rows = [row for row in results if row["coverage_status"] == "COMPLETE"]
    sniped = sum(bool(row["candidate_first_slot_buy"]) for row in complete_rows)
    first_slots_complete = total > 0 and len(complete_rows) == total
    all_complete = bool(launch_discovery_complete and first_slots_complete)
    if total == 0:
        status = "BLOCKED_NO_LAUNCH_EVENTS"
    elif not launch_discovery_complete:
        status = "BLOCKED_LAUNCH_DISCOVERY_COVERAGE_UNKNOWN"
    elif not first_slots_complete:
        status = "BLOCKED_INCOMPLETE_FIRST_SLOT_COVERAGE"
    else:
        status = "MEASURED_CANDIDATE_RATE"
    report = {
        "schema_version": "solanamev.launchpad_first_slot.v1",
        "tool_version": TOOL_VERSION,
        "status": status,
        "operational_event": "successful non-creator buy of launched token after initialization in launch slot s0",
        "creator_exclusion": "launch creator and supplied excluded_signers (e.g. verified funders) are excluded",
        "launch_records": total,
        "complete_first_slot_records": len(complete_rows),
        "incomplete_first_slot_records": total - len(complete_rows),
        "launch_discovery_coverage_complete": bool(launch_discovery_complete),
        "all_observed_first_slots_complete": first_slots_complete,
        "eligible_launch_denominator": len(complete_rows) if all_complete else None,
        "launches_with_candidate_buy": sniped,
        "candidate_launch_share_pct": round(100.0 * sniped / len(complete_rows), 6) if all_complete else None,
        "e1_snipe_first_eligible": all_complete,
        "interpretation_limit": "This is a structural first-slot buy proxy, not verified bot identity, common ownership, or intent.",
        "price_or_profit_claim": False,
    }
    return results, report


def build_hourly_first_slot_series(
    launch_results: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Aggregate only hours with complete launch observations; no false zero-fill."""
    grouped: dict[tuple[int, str, int], dict[str, Any]] = {}
    for row in launch_results:
        if row.get("coverage_status") != "COMPLETE":
            continue
        hour_start = (int(row["timestamp_unix"]) // 3600) * 3600
        key = (hour_start, str(row["leader_id"]), int(row["slot_time_ms"]))
        aggregate = grouped.setdefault(key, {"launches": 0, "sniped": 0, "source_sha256s": set()})
        aggregate["launches"] += 1
        aggregate["sniped"] += int(bool(row["candidate_first_slot_buy"]))
        aggregate["source_sha256s"].add(str(row["source_sha256"]))

    output = []
    for (hour_start, leader, slot_ms), values in sorted(grouped.items()):
        output.append({
            "timestamp_unix": hour_start,
            "validator_id": leader,
            "slot_ms": slot_ms,
            "new_launchpad_tokens": values["launches"],
            "first_slot_sniped_tokens": values["sniped"],
            "snipe_first_slot_pct": round(100.0 * values["sniped"] / values["launches"], 6),
            "launch_observation_coverage": "COMPLETE_FOR_INCLUDED_LAUNCHES_ONLY",
            "source_sha256s": sorted(values["source_sha256s"]),
        })
    return output


def audit_hourly_panel_compatibility(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    required = {
        "timestamp_unix", "validator_id", "slot_ms", "log_volume_per_hour",
        "sol_volatility_per_hour", "same_per_10k", "cross_per_10k", "snipe_first_slot_pct",
    }
    missing = sorted(set().union(*(required - set(row) for row in rows)) if rows else required)
    observed = [row.get("snipe_first_slot_pct") for row in rows]
    nonmissing: list[float] = []
    invalid_values = 0
    for value in observed:
        if value is None:
            continue
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            invalid_values += 1
            continue
        if not math.isfinite(parsed):
            invalid_values += 1
            continue
        nonmissing.append(parsed)
    clusters = {
        str(row.get("validator_id"))
        for row in rows
        if row.get("snipe_first_slot_pct") is not None
        and row.get("validator_id") is not None
    }
    return {
        "rows": len(rows),
        "missing_required_estimator_fields": missing,
        "snipe_nonmissing_rows": len(nonmissing),
        "snipe_invalid_value_rows": invalid_values,
        "snipe_all_zero": bool(nonmissing) and all(value == 0 for value in nonmissing),
        "snipe_validator_clusters": len(clusters),
        "eligible_for_m4_estimator": bool(rows) and not missing and invalid_values == 0 and len(nonmissing) > 0 and len(clusters) >= 2 and not all(value == 0 for value in nonmissing),
    }


def merge_launchpad_hourly_into_panel(
    panel_rows: Sequence[Mapping[str, Any]],
    launch_results: Sequence[Mapping[str, Any]],
    *,
    panel_coverage_complete: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Join first-slot measurements to a fully covered leader-hour panel.

    A complete source-coverage declaration is required before a no-launch panel
    row can be assigned a zero launch count. A zero-denominator snipe rate stays
    null because a percentage among newly launched tokens is undefined there.
    """
    if not panel_coverage_complete:
        return [], {"status": "BLOCKED_PANEL_COVERAGE_UNKNOWN", "reason": "launchpad discovery coverage is not certified for every panel hour"}
    if not panel_rows:
        return [], {"status": "BLOCKED_EMPTY_HOURLY_PANEL", "reason": "no aligned hourly panel rows"}
    if any(row.get("coverage_status") != "COMPLETE" for row in launch_results):
        return [], {"status": "BLOCKED_FIRST_SLOT_COVERAGE_UNKNOWN", "reason": "one or more launch first slots are incomplete"}

    by_hour_leader_slot: dict[tuple[int, str, int], list[Mapping[str, Any]]] = defaultdict(list)
    for launch in launch_results:
        hour = (int(launch["timestamp_unix"]) // 3600) * 3600
        key = (hour, str(launch["leader_id"]), int(launch["slot_time_ms"]))
        by_hour_leader_slot[key].append(launch)

    output: list[dict[str, Any]] = []
    seen: set[tuple[int, str, int]] = set()
    for raw in panel_rows:
        row = dict(raw)
        hour = (int(row["timestamp_unix"]) // 3600) * 3600
        key = (hour, str(row["validator_id"]), int(row["slot_ms"]))
        if key in seen:
            raise ValueError(f"duplicate hourly panel key: {key}")
        seen.add(key)
        launches = by_hour_leader_slot.pop(key, [])
        n = len(launches)
        s = sum(bool(item["candidate_first_slot_buy"]) for item in launches)
        row["new_launchpad_tokens"] = n
        row["first_slot_sniped_tokens"] = s
        row["snipe_first_slot_pct"] = round(100.0 * s / n, 6) if n else None
        row["launchpad_coverage"] = "COMPLETE_FOR_PANEL_WINDOW"
        output.append(row)

    if by_hour_leader_slot:
        raise ValueError(f"launch records fall outside hourly panel coverage: {len(by_hour_leader_slot)} hour/leader keys")
    audit = audit_hourly_panel_compatibility(output)
    return output, {
        "status": "JOINED_COMPLETE_PANEL",
        "panel_rows": len(output),
        "launch_records": len(launch_results),
        "panel_rows_with_launches": sum(int(row["new_launchpad_tokens"]) > 0 for row in output),
        "panel_rows_without_launches_rate_null": sum(int(row["new_launchpad_tokens"]) == 0 for row in output),
        "estimator_compatibility": audit,
    }


def estimate_snipe50_effect(
    panel_rows: Sequence[Mapping[str, Any]],
    *,
    panel_coverage_complete: bool,
    n_boot: int = 999,
    seed: int = 20261208,
) -> dict[str, Any]:
    """Call the existing M4-06 estimator only after coverage/input gates pass."""
    if not panel_coverage_complete:
        return {"status": "BLOCKED_PANEL_COVERAGE_UNKNOWN", "paper_keys": {}}
    audit = audit_hourly_panel_compatibility(panel_rows)
    if audit["missing_required_estimator_fields"]:
        return {"status": "BLOCKED_MISSING_PANEL_FIELDS", "audit": audit, "paper_keys": {}}
    if not audit["snipe_nonmissing_rows"] or audit["snipe_all_zero"]:
        return {"status": "UNMEASURED_NO_NONZERO_SNIPE_OUTCOME", "audit": audit, "paper_keys": {}}

    causal_dir = Path(__file__).resolve().parents[1] / "causal"
    sys.path.insert(0, str(causal_dir))
    from m4_02_to_06_estimators import estimate_wall_clock_dose_response

    result = estimate_wall_clock_dose_response([dict(row) for row in panel_rows], n_boot=n_boot, seed=seed)
    outcome = result.get("outcomes", {}).get("snipe_first_slot_pct", {})
    if outcome.get("status") != "ESTIMATED":
        return {"status": "BLOCKED_ESTIMATOR_UNMEASURED", "audit": audit, "estimator": result, "paper_keys": {}}
    ci = outcome.get("ci95")
    if not isinstance(ci, list) or len(ci) != 2:
        return {"status": "BLOCKED_ESTIMATOR_CI_MISSING", "audit": audit, "estimator": result, "paper_keys": {}}
    half_width = abs(float(ci[1]) - float(ci[0])) / 2.0
    return {
        "status": "ESTIMATED",
        "audit": audit,
        "estimator": result,
        "paper_keys": {
            "e2_snipe50_est": round(float(outcome["estimate_per_50ms"]), 6),
            "e2_snipe50_ci": round(half_width, 6),
        },
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"expected object at {path}:{line_number}")
            rows.append(value)
    return rows


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_immutable(path: Path, payload: bytes) -> str:
    digest = hashlib.sha256(payload).hexdigest()
    sidecar = path.with_name(path.name + ".sha256")
    for target, content in ((path, payload), (sidecar, f"{digest}  {path.name}\n".encode("ascii"))):
        if target.exists():
            if target.read_bytes() != content:
                raise FileExistsError(f"refusing to overwrite differing artifact: {target}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".tmp")
            temp.write_bytes(content)
            os.replace(temp, target)
    return digest


def _jsonl_bytes(rows: Sequence[Mapping[str, Any]]) -> bytes:
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str) + "\n" for row in rows).encode("utf-8")


def run_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launches-jsonl", required=True, type=Path)
    parser.add_argument("--swaps-jsonl", required=True, type=Path)
    parser.add_argument("--coverage-manifest", required=True, type=Path, help="source-backed launch discovery scope and coverage assertion")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--allowed-base-mints", default=None, help="comma-separated mint IDs; omit to accept any non-target input token")
    parser.add_argument("--hourly-panel-jsonl", type=Path)
    parser.add_argument("--panel-coverage-complete", action="store_true", help="assert only after source windows are verified complete")
    parser.add_argument("--bootstrap-draws", type=int, default=999)
    parser.add_argument("--seed", type=int, default=20261208)
    args = parser.parse_args(argv)

    launches = [LaunchEvent.from_mapping(row) for row in _read_jsonl(args.launches_jsonl)]
    coverage_doc = json.loads(args.coverage_manifest.read_text(encoding="utf-8"))
    coverage = validate_launch_discovery_coverage(coverage_doc, launches)
    swaps = _read_jsonl(args.swaps_jsonl)
    bases = set(args.allowed_base_mints.split(",")) if args.allowed_base_mints else None
    results, report = detect_first_slot_buy_candidates(
        launches,
        swaps,
        allowed_base_mints=bases,
        launch_discovery_complete=coverage["coverage_complete"],
    )
    report["coverage_manifest"] = coverage
    report["inputs"] = {
        "launches_path": args.launches_jsonl.as_posix(), "launches_sha256": _sha256_file(args.launches_jsonl),
        "swaps_path": args.swaps_jsonl.as_posix(), "swaps_sha256": _sha256_file(args.swaps_jsonl),
        "coverage_manifest_path": args.coverage_manifest.as_posix(), "coverage_manifest_sha256": _sha256_file(args.coverage_manifest),
    }
    hourly = build_hourly_first_slot_series(results)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    result_path = args.output_dir / "launch-first-slot-results.jsonl"
    hourly_path = args.output_dir / "launch-first-slot-hourly.csv"
    _write_immutable(result_path, _jsonl_bytes(results))
    if hourly:
        columns = list(hourly[0])
    else:
        columns = ["timestamp_unix", "validator_id", "slot_ms", "new_launchpad_tokens", "first_slot_sniped_tokens", "snipe_first_slot_pct", "launch_observation_coverage", "source_sha256s"]
    from io import StringIO
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in hourly:
        writer.writerow({**row, "source_sha256s": ";".join(row["source_sha256s"])})
    _write_immutable(hourly_path, buffer.getvalue().encode("utf-8"))

    if args.hourly_panel_jsonl:
        raw_panel = _read_jsonl(args.hourly_panel_jsonl)
        panel_coverage_complete = args.panel_coverage_complete and coverage["hourly_panel_coverage_complete"]
        merged, merge_report = merge_launchpad_hourly_into_panel(raw_panel, results, panel_coverage_complete=panel_coverage_complete)
        report["hourly_panel_merge"] = merge_report
        if merged:
            panel_path = args.output_dir / "hourly-panel-with-first-slot.jsonl"
            _write_immutable(panel_path, _jsonl_bytes(merged))
            causal_report = estimate_snipe50_effect(merged, panel_coverage_complete=args.panel_coverage_complete, n_boot=args.bootstrap_draws, seed=args.seed)
            report["snipe50_estimator"] = causal_report
            report["hourly_panel_sha256"] = _sha256_file(args.hourly_panel_jsonl)
            report["merged_panel_sha256"] = _sha256_file(panel_path)
        else:
            report["snipe50_estimator"] = {"status": merge_report["status"], "paper_keys": {}}

    report_path = args.output_dir / "launch-first-slot-report.json"
    report_bytes = (json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _write_immutable(report_path, report_bytes)
    print(json.dumps({"status": report["status"], "launches": report["launch_records"], "complete": report["complete_first_slot_records"], "e1_snipe_first": report["candidate_launch_share_pct"] if report["e1_snipe_first_eligible"] else None, "report": report_path.as_posix()}, ensure_ascii=False))
    return 0 if report["status"] == "MEASURED_CANDIDATE_RATE" else 2


if __name__ == "__main__":
    sys.exit(run_cli())
