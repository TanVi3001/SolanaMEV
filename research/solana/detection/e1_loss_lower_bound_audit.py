#!/usr/bin/env python3
"""Verify and optionally ingest explicit Step 2 priced lower bounds.

The strict ``e1_loss`` COMPLETE_PRICED gate remains unchanged. This separate
audit accepts only the three named outputs, verifies their provenance and the
single documented excluded case, and formats a conservative USD-million value
by rounding down. It does not claim complete price coverage.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import re
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
DATA_ROOT = ROOT / "research/solana/data/real_hpc_step2_full"
DEFAULT_RESULTS = ROOT / "research/solana/data/results/step2_e1_real.jsonl"
DEFAULT_AUDIT = ROOT / "research/solana/validation/evidence/closure-20261208-v2/e1_loss_lower_bound_audit.json"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
EXCLUDED = {
    "token_mint": "D2Uf9zG67cKwfFQ28ibLakLdStCoCpki2cFzBieoNEA7",
    "epoch": 744,
    "victim_slot": 321492780,
}
GROUPS = {
    "ours": {"directory": "loss_ours_v2", "key": "e1_ours_loss", "expected_cases": 6991},
    "heimbach": {"directory": "loss_heimbach_v2", "key": "e1_heim_loss", "expected_cases": 4501},
    "union": {"directory": "loss_union_v2", "key": "e1_union_loss", "expected_cases": 6991},
}
RESULT_FIELDS = ("key", "value", "run", "commit", "machine")
USD_M_QUANTUM = Decimal("0.000001")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sidecar(path: Path, expected: str | None = None) -> str:
    actual = sha256_file(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise ValueError(f"missing SHA-256 sidecar: {sidecar}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) < 1 or not SHA_RE.fullmatch(parts[0]):
        raise ValueError(f"invalid SHA-256 sidecar: {sidecar}")
    if parts[0] != actual or (expected is not None and actual != expected):
        raise ValueError(f"SHA-256 mismatch for {path}: actual={actual}, expected={expected or parts[0]}")
    return actual


def format_lower_bound_usd_m(subtotal_usd: Decimal | str | int | float) -> str:
    """Return a six-decimal USD-million value rounded downward, never upward."""
    amount = Decimal(str(subtotal_usd))
    if not amount.is_finite() or amount < 0:
        raise ValueError("USD subtotal must be finite and non-negative")
    return format((amount / Decimal(1_000_000)).quantize(USD_M_QUANTUM, rounding=ROUND_DOWN), "f")


def _resolve_input(raw_path: str, *, data_root: Path) -> Path:
    path = Path(raw_path)
    if path.is_file():
        return path
    candidate = data_root / path.name
    if candidate.is_file():
        return candidate
    raise ValueError(f"reported input is unavailable locally: {raw_path}")


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header: {path}")
        return list(reader)


def _find_unpriced_row(rows: list[dict[str, str]]) -> dict[str, Any]:
    missing = [row for row in rows if row.get("valuation_status") != "PRICED"]
    if len(missing) != 1:
        raise ValueError(f"expected exactly one unpriced case; found {len(missing)}")
    row = missing[0]
    identity = {
        "token_mint": row.get("token_mint"),
        "epoch": int(row["epoch"]),
        "victim_slot": int(row.get("victim_slot", row.get("slot", "-1"))),
    }
    if identity != EXCLUDED:
        raise ValueError(f"unexpected excluded case: {identity}")
    if row.get("valuation_status") != "NO_PRIOR_PRICE_FOR_MINT":
        raise ValueError(f"excluded case has unexpected status: {row.get('valuation_status')}")
    if row.get("price_slot") not in (None, "") or row.get("usd_loss") not in (None, ""):
        raise ValueError("excluded case unexpectedly has a price or USD loss")
    if Decimal(str(row.get("loss_amount_token"))) != Decimal("0.031671"):
        raise ValueError("excluded case token amount differs from the documented amount")
    return {**identity, "valuation_status": row["valuation_status"], "loss_amount_token": row.get("loss_amount_token")}


def audit_group(name: str, *, data_root: Path = DATA_ROOT) -> dict[str, Any]:
    spec = GROUPS[name]
    report_path = data_root / spec["directory"] / "victim-loss-report.json"
    report_sha = verify_sidecar(report_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("status") != "BLOCKED_INCOMPLETE_PRICE_COVERAGE" or report.get("paper_key_value_usd_m") is not None:
        raise ValueError(f"{name}: strict incomplete-coverage status/key must remain blocked")
    join = report.get("join", {})
    if join.get("type") != "backward_asof_by_token_mint_and_slot" or join.get("future_price_allowed") is not False:
        raise ValueError(f"{name}: valuation join is not verified backward-as-of/no-lookahead")

    input_records: dict[str, Any] = {}
    for path_field, hash_field in (("losses_path", "losses_sha256"), ("prices_path", "prices_sha256")):
        path = _resolve_input(str(report["inputs"][path_field]), data_root=data_root)
        actual = sha256_file(path)
        expected = str(report["inputs"][hash_field])
        if actual != expected:
            raise ValueError(f"{name}: input SHA mismatch for {path}")
        input_records[path_field] = {"reported_path": report["inputs"][path_field], "audit_path": path.resolve().relative_to(ROOT).as_posix(), "sha256": actual, "bytes": path.stat().st_size}

    cases_path = report_path.parent / "victim-losses-usd.csv"
    cases_sha = verify_sidecar(cases_path, str(report["output_cases_csv_sha256"]))
    rows = _read_rows(cases_path)
    expected_n = int(spec["expected_cases"])
    priced = [row for row in rows if row.get("valuation_status") == "PRICED"]
    if len(rows) != expected_n or len(rows) != int(report["case_count"]):
        raise ValueError(f"{name}: case count mismatch: CSV={len(rows)} report={report['case_count']} expected={expected_n}")
    if len(priced) != int(report["priced_case_count"]):
        raise ValueError(f"{name}: priced row count disagrees with report")
    excluded = _find_unpriced_row(rows)
    total = sum((Decimal(row["usd_loss"]) for row in priced), Decimal(0))
    subtotal = Decimal(str(report["priced_subtotal_usd"]))
    if total != subtotal:
        raise ValueError(f"{name}: recomputed CSV subtotal {total} != report {subtotal}")
    if int(report["unpriced_case_count"]) != len(rows) - len(priced):
        raise ValueError(f"{name}: unpriced count disagrees with report")
    expected_coverage = round(len(priced) * 100.0 / len(rows), 6)
    if float(report["priced_case_coverage_pct"]) != expected_coverage:
        raise ValueError(f"{name}: coverage percentage mismatch")

    price_sources = report.get("price_sources", [])
    source_hashes = {str(row.get("source_sha256", "")).lower() for row in price_sources}
    if not price_sources or any(not SHA_RE.fullmatch(value) for value in source_hashes):
        raise ValueError(f"{name}: missing/invalid price source hashes")
    if len(price_sources) != 1656 or len(source_hashes) != 551:
        raise ValueError(f"{name}: unexpected priced-source reference counts ({len(price_sources)} references / {len(source_hashes)} unique hashes)")
    return {
        "key": spec["key"], "status": "VERIFIED_PRICED_LOWER_BOUND", "strict_default_status": report["status"],
        "case_count": len(rows), "priced_case_count": len(priced), "unpriced_case_count": len(rows) - len(priced),
        "coverage_pct": expected_coverage, "priced_subtotal_usd": format(total, "f"),
        "paper_value_usd_m_lower_bound": format_lower_bound_usd_m(total), "excluded_case": excluded,
        "report": {"path": report_path.resolve().relative_to(ROOT).as_posix(), "sha256": report_sha},
        "cases_csv": {"path": cases_path.resolve().relative_to(ROOT).as_posix(), "sha256": cases_sha, "rows": len(rows)},
        "inputs": input_records,
        "price_source_reference_count": len(price_sources), "unique_price_source_sha256_count": len(source_hashes),
        "join": join,
        "interpretation": "Strict COMPLETE_PRICED gate remains blocked. This value is only the sum of priced rows and is a conservative lower bound; it excludes the single documented case.",
    }


def audit_rpc_proofs(*, data_root: Path = DATA_ROOT) -> dict[str, Any]:
    directory = data_root / "rpc_price_proofs"
    report_path = directory / "causal_rpc_prices_report.json"
    report_sha = verify_sidecar(report_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    unresolved = list(report.get("unresolved_mints", []))
    if int(report.get("target_mints", -1)) != 6 or int(report.get("resolved_mints", -1)) != 5 or unresolved != [EXCLUDED["token_mint"]]:
        raise ValueError("RPC price proof report does not have the expected 5/6 resolution and single excluded mint")
    proofs = []
    for row in report.get("emitted_rows", []):
        mint = str(row["token_mint"])
        slot = int(row["slot"])
        file_mint = "WSOL" if mint == "So11111111111111111111111111111111111111112" else mint
        matches = list(directory.glob(f"{file_mint}_{slot}.json"))
        if len(matches) != 1:
            raise ValueError(f"expected one saved raw RPC proof for {mint} at {slot}, found {len(matches)}")
        proof = matches[0]
        digest = verify_sidecar(proof, str(row["source_sha256"]))
        proofs.append({"token_mint": mint, "slot": slot, "path": proof.resolve().relative_to(ROOT).as_posix(), "sha256": digest, "bytes": proof.stat().st_size})
    if len(proofs) != 5:
        raise ValueError(f"expected 5 verified raw RPC proofs, found {len(proofs)}")
    return {
        "path": report_path.resolve().relative_to(ROOT).as_posix(), "sha256": report_sha,
        "target_mints": report["target_mints"], "resolved_mints": report["resolved_mints"],
        "verified_raw_proof_files": proofs, "unresolved_mints": unresolved,
        "limitation": "No prior USD pool observation within the configured 432,000-slot horizon for the one excluded mint; no price was imputed.",
    }


def create_audit(*, data_root: Path = DATA_ROOT) -> dict[str, Any]:
    groups = [audit_group(name, data_root=data_root) for name in ("ours", "heimbach", "union")]
    price_hash_sets = [{item["inputs"]["prices_path"]["sha256"]} for item in groups]
    return {
        "schema_version": "solanamev.e1_lower_bound_audit.v1",
        "created_on": "2026-12-08",
        "method": "independent checksum, row-count, exclusion, coverage, join-semantics and Decimal subtotal audit; conservative floor to 6 decimals USD millions",
        "audit_tool": {"path": Path(__file__).resolve().relative_to(ROOT).as_posix(), "sha256": sha256_file(Path(__file__))},
        "groups": groups,
        "rpc_price_proofs": audit_rpc_proofs(data_root=data_root),
        "shared_input_sha256_consistent": all(s == price_hash_sets[0] for s in price_hash_sets[1:]),
        "global_excluded_case": EXCLUDED,
        "strict_gate_changed": False,
        "e1_loss_source_modified": False,
        "result_rows": [
            {"key": item["key"], "value": item["paper_value_usd_m_lower_bound"], "basis": item["priced_subtotal_usd"], "unit": "USD millions, lower bound"}
            for item in groups
        ],
    }


def append_result_rows(path: Path, *, rows: list[dict[str, str]], run: str, commit: str, machine: str) -> str:
    existing: list[dict[str, str]] = []
    if path.exists():
        with path.open("r", encoding="utf-8-sig") as stream:
            for line_no, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict) or tuple(row) != RESULT_FIELDS:
                    raise ValueError(f"result schema mismatch at {path}:{line_no}")
                existing.append(row)
    by_key = {row["key"]: row for row in existing}
    if len(by_key) != len(existing):
        raise ValueError("duplicate keys already exist in result JSONL")
    additions = []
    for source in rows:
        row = {"key": source["key"], "value": source["value"], "run": run, "commit": commit, "machine": machine}
        previous = by_key.get(row["key"])
        if previous is not None:
            if previous != row:
                raise ValueError(f"refusing to overwrite existing result key {row['key']}")
            continue
        additions.append(row)
    payload = "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in existing + additions).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    digest = sha256_bytes(payload)
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return digest


def write_audit(path: Path, audit: dict[str, Any]) -> str:
    payload = (json.dumps(audit, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    digest = sha256_bytes(payload)
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=DATA_ROOT)
    parser.add_argument("--audit-output", type=Path, default=DEFAULT_AUDIT)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--append-results", action="store_true", help="Append only the 3 verified lower-bound rows")
    parser.add_argument("--run", default="e1-loss-lower-bound-audit-20261208-v2")
    parser.add_argument("--commit", default="d5cd089")
    parser.add_argument("--machine", default=f"HPC-UIT artifacts audited on {platform.node()}")
    args = parser.parse_args()
    audit = create_audit(data_root=args.data_root)
    audit_sha = write_audit(args.audit_output, audit)
    result_sha = None
    if args.append_results:
        result_sha = append_result_rows(path=args.results, rows=audit["result_rows"], run=args.run, commit=args.commit, machine=args.machine)
    print(json.dumps({"audit_path": args.audit_output.as_posix(), "audit_sha256": audit_sha, "result_rows": audit["result_rows"], "results_sha256": result_sha}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
