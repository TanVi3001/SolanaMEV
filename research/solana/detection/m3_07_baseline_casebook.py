"""Canonical M3 baseline deduplication, Union casebook, and blind sampling.

The deduplication key matches the Step-2 closure implementation:
``(epoch, victim_slot, pool_id, victim_signature_or_victim_address)``.
Results are counts of heuristic cases, not verified operator identities.
"""

from __future__ import annotations

import csv
import argparse
import hashlib
import io
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from m3_01_in_bundle import M301Config, detect_in_bundle_sandwiches
from m3_02_cross_slot import M302Config, detect_cross_slot_and_evasive
from swap_extractor import SwapEvent


TOOL_VERSION = "m3-e1-baseline-casebook-v1.0.0"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DETECTORS = ("ours", "heimbach", "imc")


def _normalized_ranges(ranges: Sequence[Mapping[str, Any]]) -> list[tuple[int, int]]:
    parsed: list[tuple[int, int]] = []
    for row in ranges:
        start = int(row["start_slot"])
        end = int(row["end_slot_exclusive"])
        if start < 0 or end <= start:
            raise ValueError(f"invalid slot range: {row}")
        parsed.append((start, end))
    if not parsed:
        raise ValueError("slot ranges cannot be empty")
    parsed.sort()
    merged: list[list[int]] = []
    for start, end in parsed:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return [(start, end) for start, end in merged]


def scope_fingerprint(ranges: Sequence[Mapping[str, Any]]) -> str:
    normalized = _normalized_ranges(ranges)
    payload = json.dumps(normalized, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def validate_scope_manifest(manifest: Mapping[str, Any], *, required_context_slots: int = 4) -> str:
    """Require a complete, checksummed source manifest and W=4 boundary context."""
    if manifest.get("coverage_complete") is not True:
        raise ValueError("scope manifest must assert coverage_complete=true")
    core = _normalized_ranges(manifest.get("core_ranges") or [])
    before = int(manifest.get("boundary_context_before_slots", -1))
    after = int(manifest.get("boundary_context_after_slots", -1))
    if before < required_context_slots or after < required_context_slots:
        raise ValueError(f"baseline context must cover at least {required_context_slots} slots on both sides")
    hashes = manifest.get("source_sha256s") or []
    if not hashes or any(not SHA256_RE.fullmatch(str(value)) for value in hashes):
        raise ValueError("scope manifest must include valid source_sha256s")
    expected = scope_fingerprint([{"start_slot": s, "end_slot_exclusive": e} for s, e in core])
    supplied = manifest.get("scope_fingerprint")
    if supplied != expected:
        raise ValueError("scope_fingerprint does not match normalized core_ranges")
    return expected


def assert_same_scope(manifests: Mapping[str, Mapping[str, Any]]) -> str:
    if set(manifests) != set(DETECTORS):
        raise ValueError(f"scope manifests required for exactly {DETECTORS}")
    fingerprints = {name: validate_scope_manifest(doc) for name, doc in manifests.items()}
    if len(set(fingerprints.values())) != 1:
        raise ValueError(f"detector scopes are not aligned: {fingerprints}")
    # Matching slot bounds alone is insufficient for an apples-to-apples union:
    # every detector must refer to the same frozen source artifacts as well.
    source_sets = {
        name: tuple(sorted(set(str(value).lower() for value in doc.get("source_sha256s", []))))
        for name, doc in manifests.items()
    }
    if len(set(source_sets.values())) != 1:
        raise ValueError(f"detector source artifacts are not aligned: {source_sets}")
    if any(doc.get("jito_bundle_metadata_coverage_complete") is not True for doc in manifests.values()):
        raise ValueError("aligned Union requires complete historical Jito bundle metadata coverage for the IMC baseline")
    return next(iter(fingerprints.values()))


def canonical_case_key(case: Mapping[str, Any]) -> tuple[int, int, str, str]:
    """Return the existing project-wide Ours dedup identity for a candidate."""
    epoch = int(case["epoch"])
    victim_slot_raw = case.get("victim_slot", case.get("slot"))
    if victim_slot_raw is None:
        raise ValueError("case requires victim_slot (or same-slot slot)")
    victim_slot = int(victim_slot_raw)
    pool_id = str(case.get("pool") or case.get("pool_id") or "")
    victim_identity = str(case.get("victim_sig") or case.get("victim") or "")
    if not victim_identity:
        raise ValueError("case requires victim_sig or victim address for canonical dedup")
    if epoch < 0 or victim_slot < 0:
        raise ValueError("epoch and victim_slot must be non-negative")
    return epoch, victim_slot, pool_id, victim_identity


def _stable_row_key(row: Mapping[str, Any]) -> str:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def deduplicate_cases(rows: Iterable[Mapping[str, Any]]) -> dict[tuple[int, int, str, str], dict[str, Any]]:
    groups: dict[tuple[int, int, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        item = dict(row)
        groups[canonical_case_key(item)].append(item)
    output: dict[tuple[int, int, str, str], dict[str, Any]] = {}
    for key in sorted(groups):
        members = sorted(groups[key], key=_stable_row_key)
        representative = dict(members[0])
        windows = sorted({int(m["window_w"]) for m in members if m.get("window_w") is not None})
        patterns = sorted({str(m["pattern"]) for m in members if m.get("pattern")})
        representative["canonical_key"] = {
            "epoch": key[0], "victim_slot": key[1], "pool_id": key[2], "victim_identity": key[3],
        }
        representative["duplicate_rows_collapsed"] = len(members) - 1
        representative["observed_windows_w"] = windows
        representative["observed_patterns"] = patterns
        output[key] = representative
    return output


def _slot_in_core(slot: int, manifest: Mapping[str, Any]) -> bool:
    return any(int(r["start_slot"]) <= slot < int(r["end_slot_exclusive"]) for r in manifest["core_ranges"])


def run_baseline_detectors(
    events: Sequence[SwapEvent],
    scope_manifest: Mapping[str, Any],
    *,
    heimbach_windows: tuple[int, ...] = (1, 2, 4),
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Run existing M3-02 and M3-01 code, then apply the common victim key."""
    fingerprint = validate_scope_manifest(scope_manifest)
    read_ranges = _normalized_ranges(scope_manifest.get("read_ranges") or [])
    core_ranges = _normalized_ranges(scope_manifest["core_ranges"])
    for start, end in core_ranges:
        if not any(rs <= start - 4 and re_ >= end + 4 for rs, re_ in read_ranges):
            raise ValueError("read_ranges must include W=4 before/after context for each core range")
    for event in events:
        if not any(start <= int(event.slot) < end for start, end in read_ranges):
            raise ValueError(f"event slot {event.slot} falls outside declared read_ranges")

    heimbach_by_w, heimbach_summary = detect_cross_slot_and_evasive(
        list(events), M302Config(windows=heimbach_windows)
    )
    bundle_metadata_complete = scope_manifest.get("jito_bundle_metadata_coverage_complete") is True
    if bundle_metadata_complete:
        imc_cases, imc_summary = detect_in_bundle_sandwiches(
            list(events), M301Config(require_bundle_metadata=True)
        )
    else:
        # The ledger-only pattern is an operational heuristic, not the
        # historical off-ledger Jito length-3 bundle baseline in IMC 2025.
        imc_cases, imc_summary = [], None
    heimbach_rows = [
        case.to_dict()
        for window_cases in heimbach_by_w.values()
        for case in window_cases
        if _slot_in_core(int(case.victim_slot), scope_manifest)
    ]
    imc_rows = [
        case.to_dict() for case in imc_cases
        if _slot_in_core(int(case.slot), scope_manifest)
    ]
    deduped = {"heimbach": deduplicate_cases(heimbach_rows)}
    if bundle_metadata_complete:
        deduped["imc"] = deduplicate_cases(imc_rows)
    return (
        {name: list(rows.values()) for name, rows in deduped.items()},
        {
            "schema_version": "solanamev.m3_e1_baseline_run.v1",
            "tool_version": TOOL_VERSION,
            "scope_fingerprint": fingerprint,
            "input_swap_events": len(events),
            "heimbach_windows": list(heimbach_windows),
            "heimbach_pre_dedup_rows": len(heimbach_rows),
            "heimbach_dedup_cases": len(deduped["heimbach"]),
            "heimbach_detector_summary": heimbach_summary,
            "imc_status": "COMPLETE_BUNDLE_METADATA_COVERAGE" if bundle_metadata_complete else "BLOCKED_MISSING_HISTORICAL_JITO_BUNDLE_METADATA",
            "imc_pre_dedup_rows": len(imc_rows) if bundle_metadata_complete else None,
            "imc_dedup_cases": len(deduped["imc"]) if bundle_metadata_complete else None,
            "imc_detector_summary": imc_summary,
            "dedup_key": ["epoch", "victim_slot", "pool_id", "victim_sig_or_victim"],
            "interpretation_limit": "Detector candidates are not validated true sandwiches; run on the same complete scope as Ours before comparing counts.",
        },
    )


def build_union_casebook(
    cases_by_detector: Mapping[str, Iterable[Mapping[str, Any]]],
    scope_manifests: Mapping[str, Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if set(cases_by_detector) != set(DETECTORS):
        raise ValueError(f"case sets required for exactly {DETECTORS}")
    fingerprint = assert_same_scope(scope_manifests)
    deduped = {name: deduplicate_cases(cases_by_detector[name]) for name in DETECTORS}
    core_ranges = _normalized_ranges(scope_manifests["ours"]["core_ranges"])
    for detector, detector_cases in deduped.items():
        outside = [
            key for key in detector_cases
            if not any(start <= key[1] < end for start, end in core_ranges)
        ]
        if outside:
            raise ValueError(f"{detector} contains {len(outside)} cases outside the declared core scope")
    all_keys = sorted(set().union(*(set(rows) for rows in deduped.values())))
    output: list[dict[str, Any]] = []
    venn: Counter[str] = Counter()
    for key in all_keys:
        members = [name for name in DETECTORS if key in deduped[name]]
        venn["+".join(members)] += 1
        base = dict(deduped[members[0]][key])
        base.update({f"in_{name}": name in members for name in DETECTORS})
        base["canonical_key"] = {"epoch": key[0], "victim_slot": key[1], "pool_id": key[2], "victim_identity": key[3]}
        base["detector_membership"] = members
        output.append(base)
    counts = {name: len(deduped[name]) for name in DETECTORS}
    summary = {
        "schema_version": "solanamev.m3_e1_union.v1",
        "tool_version": TOOL_VERSION,
        "scope_fingerprint": fingerprint,
        "dedup_key": ["epoch", "victim_slot", "pool_id", "victim_sig_or_victim"],
        "detector_counts": counts,
        "union_count": len(output),
        "venn_membership_counts": dict(sorted(venn.items())),
        "p_r_status": "BLOCKED_NO_ALIGNED_HUMAN_VALIDATED_FRAME",
        "p_r_limit": "A candidate union casebook does not include a validated sample of unflagged negatives or baseline-only cases.",
    }
    return output, summary


def blind_candidate_sample(
    union_cases: Sequence[Mapping[str, Any]],
    *,
    n_per_stratum: int,
    seed: int,
    already_labeled_keys: set[tuple[int, int, str, str]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Draw a blind, stratified candidate-validation sample (precision only)."""
    if n_per_stratum <= 0:
        raise ValueError("n_per_stratum must be positive")
    already = already_labeled_keys or set()
    strata: dict[str, list[tuple[tuple[int, int, str, str], dict[str, Any]]]] = defaultdict(list)
    for raw in union_cases:
        row = dict(raw)
        key = canonical_case_key(row)
        if key in already:
            continue
        membership = [name for name in DETECTORS if bool(row.get(f"in_{name}", False))]
        if not membership:
            continue
        strata["+".join(membership)].append((key, row))

    rng = random.Random(seed)
    sample: list[dict[str, Any]] = []
    mapping: list[dict[str, Any]] = []
    stratum_counts: dict[str, dict[str, int]] = {}
    for stratum in sorted(strata):
        members = sorted(strata[stratum], key=lambda pair: pair[0])
        picked = sorted(rng.sample(members, min(n_per_stratum, len(members))), key=lambda pair: pair[0])
        stratum_counts[stratum] = {"population": len(members), "sampled": len(picked)}
        weight = len(members) / len(picked)
        for index, (key, row) in enumerate(picked):
            if not str(row.get("victim_sig") or "").strip():
                raise ValueError("blind candidate export requires a victim signature for every selected case")
            sample_id = hashlib.sha256(f"{seed}|{stratum}|{key}".encode("utf-8")).hexdigest()[:20]
            # Do not expose detector-membership information in the annotator file.
            sample.append({
                "sample_id": sample_id,
                "epoch": key[0], "slot": key[1], "pool": key[2],
                "frontrun_sig": row.get("frontrun_sig") or (row.get("frontrun_sigs") or [""])[0],
                "victim_sig": str(row["victim_sig"]),
                "backrun_sig": row.get("backrun_sig") or (row.get("backrun_sigs") or [""])[0],
                "base_mint": row.get("base_mint", ""),
                "target_mint": row.get("target_mint", ""),
                "sampling_weight": f"{weight:.8f}",
            })
            mapping.append({"sample_id": sample_id, "stratum": stratum, "canonical_key": list(key)})
    manifest = {
        "schema_version": "solanamev.m3_blind_candidate_sample.v1",
        "seed": seed,
        "design": "stratified by detector membership; without replacement",
        "purpose": "candidate verification for precision; insufficient for recall without a separately sampled unflagged frame",
        "n_per_stratum_cap": n_per_stratum,
        "strata": stratum_counts,
        "sampled_rows": len(sample),
        "private_membership_map": mapping,
    }
    return sample, manifest


def write_blind_sample(sample: Sequence[Mapping[str, Any]], path: Path) -> None:
    columns = ["sample_id", "epoch", "slot", "pool", "frontrun_sig", "victim_sig", "backrun_sig", "base_mint", "target_mint", "sampling_weight"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sample)


def blind_sample_csv_bytes(sample: Sequence[Mapping[str, Any]]) -> bytes:
    columns = ["sample_id", "epoch", "slot", "pool", "frontrun_sig", "victim_sig", "backrun_sig", "base_mint", "target_mint", "sampling_weight"]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(sample)
    return buffer.getvalue().encode("utf-8")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSONL at {path}:{line_number}: {exc}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"expected JSON object at {path}:{line_number}")
            rows.append(row)
    return rows


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_immutable(path: Path, payload: bytes) -> str:
    """Write once; permit idempotent reruns only when bytes are identical."""
    digest = hashlib.sha256(payload).hexdigest()
    sidecar = path.with_name(path.name + ".sha256")
    sidecar_payload = f"{digest}  {path.name}\n".encode("ascii")
    for target, content in ((path, payload), (sidecar, sidecar_payload)):
        if target.exists():
            if target.read_bytes() != content:
                raise FileExistsError(f"refusing to overwrite differing evidence: {target}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".tmp")
            temporary.write_bytes(content)
            os.replace(temporary, target)
    return digest


def _jsonl_bytes(rows: Sequence[Mapping[str, Any]]) -> bytes:
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str) + "\n" for row in rows).encode("utf-8")


def _scope_file(path: Path) -> dict[str, Any]:
    result = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError(f"scope manifest must be a JSON object: {path}")
    return result


def run_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    detect = subparsers.add_parser("run-baselines", help="run Heimbach and IMC on one frozen SwapEvent JSONL scope")
    detect.add_argument("--events-jsonl", required=True, type=Path)
    detect.add_argument("--scope-manifest", required=True, type=Path)
    detect.add_argument("--output-dir", required=True, type=Path)

    union_parser = subparsers.add_parser("build-union", help="deduplicate three casebooks and draw a blind validation sample")
    for name in DETECTORS:
        union_parser.add_argument(f"--{name}-cases", required=True, type=Path)
        union_parser.add_argument(f"--{name}-scope", required=True, type=Path)
    union_parser.add_argument("--output-dir", required=True, type=Path)
    union_parser.add_argument("--seed", required=True, type=int)
    union_parser.add_argument("--n-per-stratum", type=int, default=100)

    args = parser.parse_args(argv)
    if args.command == "run-baselines":
        scope_doc = _scope_file(args.scope_manifest)
        event_rows = _read_jsonl(args.events_jsonl)
        events = [SwapEvent(**row) for row in event_rows]
        outputs, summary = run_baseline_detectors(events, scope_doc)
        summary["events_path"] = args.events_jsonl.as_posix()
        summary["events_sha256"] = _sha256(args.events_jsonl)
        summary["scope_manifest_path"] = args.scope_manifest.as_posix()
        summary["scope_manifest_sha256"] = _sha256(args.scope_manifest)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        output_hashes = {}
        for name in outputs:
            case_path = args.output_dir / f"{name}-cases.jsonl"
            _write_immutable(case_path, _jsonl_bytes(outputs[name]))
            output_hashes[name] = _sha256(case_path)
        summary["casebook_sha256s"] = output_hashes
        summary_path = args.output_dir / "baseline-summary.json"
        summary_payload = (json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        _write_immutable(summary_path, summary_payload)
        overall_status = "COMPLETE" if summary["imc_status"] == "COMPLETE_BUNDLE_METADATA_COVERAGE" else "PARTIAL_IMC_BLOCKED"
        print(json.dumps({"status": overall_status, "heimbach_n": summary["heimbach_dedup_cases"], "imc_n": summary["imc_dedup_cases"], "imc_status": summary["imc_status"], "summary": summary_path.as_posix()}))
        return 0 if overall_status == "COMPLETE" else 2

    paths = {name: getattr(args, f"{name}_cases") for name in DETECTORS}
    scope_paths = {name: getattr(args, f"{name}_scope") for name in DETECTORS}
    cases = {name: _read_jsonl(path) for name, path in paths.items()}
    scopes = {name: _scope_file(path) for name, path in scope_paths.items()}
    union, summary = build_union_casebook(cases, scopes)
    sample, sample_manifest = blind_candidate_sample(union, n_per_stratum=args.n_per_stratum, seed=args.seed)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    union_path = args.output_dir / "union-casebook.jsonl"
    _write_immutable(union_path, _jsonl_bytes(union))
    summary["input_sha256"] = {name: _sha256(path) for name, path in paths.items()}
    summary["scope_manifest_sha256"] = {name: _sha256(path) for name, path in scope_paths.items()}
    sample_path = args.output_dir / "blind-candidate-validation.csv"
    sample_bytes = blind_sample_csv_bytes(sample)
    _write_immutable(sample_path, sample_bytes)
    private_map = sample_manifest.pop("private_membership_map")
    sample_manifest["sample_csv_sha256"] = hashlib.sha256(sample_bytes).hexdigest()
    sample_manifest["private_map_file"] = "blind-candidate-validation-private-map.json"
    public_payload = (json.dumps(sample_manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _write_immutable(args.output_dir / "blind-candidate-validation-manifest.json", public_payload)
    private_payload = (json.dumps(private_map, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _write_immutable(args.output_dir / "blind-candidate-validation-private-map.json", private_payload)
    summary["union_casebook_sha256"] = _sha256(union_path)
    summary["blind_sample_sha256"] = _sha256(sample_path)
    summary["blind_sample_manifest_sha256"] = _sha256(args.output_dir / "blind-candidate-validation-manifest.json")
    summary["blind_sample_private_map_sha256"] = _sha256(args.output_dir / "blind-candidate-validation-private-map.json")
    summary_path = args.output_dir / "union-summary.json"
    summary_payload = (json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _write_immutable(summary_path, summary_payload)
    print(json.dumps({"status": "COMPLETE", "union_n": summary["union_count"], "sample_n": len(sample), "summary": summary_path.as_posix()}))
    return 0


if __name__ == "__main__":
    sys.exit(run_cli())
