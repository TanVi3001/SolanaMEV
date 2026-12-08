"""Run synthetic, offline CLI smoke tests for the Step-2 closure modules.

All inputs are test fixtures created in a temporary directory. No research
dataset, network endpoint, credential, or result JSONL is read or modified.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[5]
DETECTION = ROOT / "research" / "solana" / "detection"
sys.path.insert(0, str(DETECTION))
from test_m3_07_baseline_casebook import case, events, scope  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )


def run_twice(command: list[str], env: dict[str, str], *, expected_exit_code: int = 0) -> dict[str, Any]:
    first = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, check=False)
    if first.returncode != expected_exit_code:
        raise RuntimeError(f"CLI first run failed ({first.returncode}): {first.stderr}\n{first.stdout}")
    first_stdout = first.stdout.strip()
    second = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, check=False)
    if second.returncode != expected_exit_code:
        raise RuntimeError(f"CLI idempotent rerun failed ({second.returncode}): {second.stderr}\n{second.stdout}")
    if second.stdout.strip() != first_stdout:
        raise RuntimeError("CLI output changed between identical synthetic runs")
    parsed = json.loads(first_stdout)
    safe_summary = {key: value for key, value in parsed.items() if key not in {"report", "summary"}}
    return {"status": "PASS", "idempotent": True, "cli_summary": safe_summary}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    temp_root = Path(os.environ.get("TEMP", "E:\\TEMP"))
    temp_root.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TEMP"] = str(temp_root)
    env["TMP"] = str(temp_root)
    env["PYTHONPYCACHEPREFIX"] = str(ROOT / "research" / "solana" / ".cache" / "pycache")
    python = sys.executable
    results: dict[str, Any] = {
        "schema_version": "solanamev.step2_synthetic_cli_smokes.v1",
        "synthetic_only": True,
        "network_access": False,
        "python": sys.version,
        "runs": {},
    }

    with tempfile.TemporaryDirectory(prefix="solmev-step2-smoke-", dir=temp_root) as tmp:
        base = Path(tmp)

        losses_path = base / "losses.csv"
        with losses_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["case_id", "epoch", "victim_slot", "token_mint", "loss_amount_raw", "token_decimals", "loss_definition", "loss_method_version"])
            writer.writeheader()
            writer.writerow({"case_id": "synthetic-1", "epoch": 1, "victim_slot": 100, "token_mint": "MINT", "loss_amount_raw": 1000000, "token_decimals": 6, "loss_definition": "synthetic-test-only", "loss_method_version": "test-v1"})
        prices_path = base / "prices.csv"
        with prices_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["token_mint", "slot", "price_usd", "source_id", "source_uri", "source_sha256"])
            writer.writeheader()
            writer.writerow({"token_mint": "MINT", "slot": 99, "price_usd": "2.5", "source_id": "synthetic-test-only", "source_uri": "https://example.invalid/test.csv", "source_sha256": "a" * 64})
        loss_out = base / "loss-out"
        loss_cli = [python, str(DETECTION / "e1_loss.py"), "--losses", str(losses_path), "--prices", str(prices_path), "--output-dir", str(loss_out), "--join-tolerance-slots", "2"]
        results["runs"]["e1_loss"] = run_twice(loss_cli, env)
        loss_report = json.loads((loss_out / "victim-loss-report.json").read_text(encoding="utf-8"))
        if loss_report["status"] != "COMPLETE_PRICED" or loss_report["case_count"] != 1:
            raise RuntimeError("synthetic e1_loss smoke produced unexpected report")
        results["runs"]["e1_loss"]["report_sha256"] = sha256(loss_out / "victim-loss-report.json")

        event_path = base / "swap-events.jsonl"
        write_jsonl(event_path, [asdict(item) for item in events()])
        scope_path = base / "scope.json"
        scope_doc = scope()
        scope_path.write_text(json.dumps(scope_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        baseline_out = base / "baseline-out"
        baseline_cli = [python, str(DETECTION / "m3_07_baseline_casebook.py"), "run-baselines", "--events-jsonl", str(event_path), "--scope-manifest", str(scope_path), "--output-dir", str(baseline_out)]
        results["runs"]["baseline_detectors"] = run_twice(baseline_cli, env)

        no_bundle_scope_path = base / "scope-no-jito.json"
        no_bundle_scope = dict(scope_doc)
        no_bundle_scope["jito_bundle_metadata_coverage_complete"] = False
        no_bundle_scope_path.write_text(json.dumps(no_bundle_scope, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        blocked_baseline_out = base / "baseline-no-jito-out"
        blocked_baseline_cli = [python, str(DETECTION / "m3_07_baseline_casebook.py"), "run-baselines", "--events-jsonl", str(event_path), "--scope-manifest", str(no_bundle_scope_path), "--output-dir", str(blocked_baseline_out)]
        blocked_smoke = run_twice(blocked_baseline_cli, env, expected_exit_code=2)
        blocked_summary = json.loads((blocked_baseline_out / "baseline-summary.json").read_text(encoding="utf-8"))
        if blocked_summary["imc_status"] != "BLOCKED_MISSING_HISTORICAL_JITO_BUNDLE_METADATA" or (blocked_baseline_out / "imc-cases.jsonl").exists():
            raise RuntimeError("IMC baseline did not fail closed when Jito metadata coverage was absent")
        blocked_smoke["status"] = "BLOCKED_AS_EXPECTED"
        blocked_smoke["imc_casebook_written"] = False
        blocked_smoke["summary_sha256"] = sha256(blocked_baseline_out / "baseline-summary.json")
        results["runs"]["baseline_missing_jito_metadata"] = blocked_smoke

        ours_path = base / "ours-cases.jsonl"
        write_jsonl(ours_path, [case("V")])
        ours_scope_path = base / "ours-scope.json"
        ours_scope_path.write_text(json.dumps(scope_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        baseline_scope_path = base / "baseline-scope.json"
        baseline_scope_path.write_text(json.dumps(scope_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        union_out = base / "union-out"
        union_cli = [python, str(DETECTION / "m3_07_baseline_casebook.py"), "build-union", "--ours-cases", str(ours_path), "--ours-scope", str(ours_scope_path), "--heimbach-cases", str(baseline_out / "heimbach-cases.jsonl"), "--heimbach-scope", str(baseline_scope_path), "--imc-cases", str(baseline_out / "imc-cases.jsonl"), "--imc-scope", str(baseline_scope_path), "--output-dir", str(union_out), "--seed", "7", "--n-per-stratum", "5"]
        results["runs"]["union_builder"] = run_twice(union_cli, env)
        results["runs"]["union_builder"]["summary_sha256"] = sha256(union_out / "union-summary.json")

        launch_hash = "c" * 64
        launches_path = base / "launches.jsonl"
        write_jsonl(launches_path, [{
            "launch_id": "synthetic-launch", "token_mint": "MINT", "pool_id": "POOL",
            "launch_slot": 100, "launch_tx_index": 4, "creator": "creator",
            "excluded_signers": [], "timestamp_unix": 3601, "leader_id": "leader",
            "slot_time_ms": 200, "first_slot_complete": True, "source_id": "synthetic-test-only",
            "source_sha256": launch_hash,
        }])
        swaps_path = base / "launch-swaps.jsonl"
        write_jsonl(swaps_path, [{"slot": 100, "tx_index": 5, "signature": "synthetic-buy", "success": True, "token_in": "SOL", "token_out": "MINT", "amount_out_raw": 100, "trader": "buyer", "pool_id": "POOL"}])
        coverage_path = base / "coverage.json"
        coverage_path.write_text(json.dumps({
            "schema_version": "solanamev.launchpad_coverage.v1", "coverage_complete": True,
            "start_slot": 90, "end_slot_exclusive": 110, "launch_program_ids": ["synthetic-program"],
            "discovery_method": "synthetic fixture only", "source_sha256s": [launch_hash],
            "launch_record_count": 1, "hourly_panel_coverage_complete": False,
        }, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        launch_out = base / "launch-out"
        launch_cli = [python, str(DETECTION / "m3_08_launchpad_first_slot.py"), "--launches-jsonl", str(launches_path), "--swaps-jsonl", str(swaps_path), "--coverage-manifest", str(coverage_path), "--output-dir", str(launch_out), "--allowed-base-mints", "SOL"]
        results["runs"]["launchpad_detector"] = run_twice(launch_cli, env)
        launch_report = json.loads((launch_out / "launch-first-slot-report.json").read_text(encoding="utf-8"))
        if launch_report["status"] != "MEASURED_CANDIDATE_RATE" or launch_report["candidate_launch_share_pct"] != 100.0:
            raise RuntimeError("synthetic launchpad smoke produced unexpected report")
        results["runs"]["launchpad_detector"]["report_sha256"] = sha256(launch_out / "launch-first-slot-report.json")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(results, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if args.output.exists() and args.output.read_bytes() != payload:
        raise FileExistsError(f"refusing to overwrite differing smoke evidence: {args.output}")
    if not args.output.exists():
        temporary = args.output.with_name(args.output.name + ".tmp")
        temporary.write_bytes(payload)
        os.replace(temporary, args.output)
    print(json.dumps({"status": "PASS", "synthetic_only": True, "cli_groups": len(results["runs"]), "output": args.output.as_posix()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
