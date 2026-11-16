#!/usr/bin/env python3
"""Verify saved historical getLeaderSchedule probes without network access."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[5]
EVIDENCE = ROOT / "research/solana/pipeline/evidence/m2-03"
PROBE_SOURCE = ROOT / "research/solana/pipeline/probe_m2_03_historical_rpc.py"
DOCS_URL = "https://solana.com/docs/rpc/http/getleaderschedule"
EPOCH_STARTS = {1020: 440_640_000, 1024: 442_368_000}
REPORT_NAMES = {
    "run1": "historical-rpc-configured-r1-20261114.json",
    "run2": "historical-rpc-configured-r2-20261114.json",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sidecar_check(path: Path) -> dict[str, Any]:
    sidecar = path.with_suffix(path.suffix + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        return {"path": path.relative_to(ROOT).as_posix(), "exists": False, "matches": False}
    fields = sidecar.read_text(encoding="ascii").split()
    expected = fields[0] if fields else ""
    named_file_ok = len(fields) < 2 or fields[1] == path.name
    actual = sha256_file(path)
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "sidecar_path": sidecar.relative_to(ROOT).as_posix(),
        "actual_sha256": actual,
        "sidecar_sha256": expected,
        "sidecar_names_file": named_file_ok,
        "matches": actual == expected and named_file_ok,
    }


def source_constants() -> tuple[dict[int, int], int]:
    tree = ast.parse(PROBE_SOURCE.read_text(encoding="utf-8"), filename=str(PROBE_SOURCE))
    values: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {"EPOCHS", "SLOTS_PER_EPOCH"}:
                    values[target.id] = ast.literal_eval(node.value)
    epochs = {int(key): int(value) for key, value in values["EPOCHS"].items()}
    return epochs, int(values["SLOTS_PER_EPOCH"])


def get_epoch_row(report: dict[str, Any], key: str, epoch: int) -> dict[str, Any]:
    rows = report.get(key)
    if not isinstance(rows, list):
        raise ValueError(f"missing {key} rows")
    matches = [row for row in rows if isinstance(row, dict) and row.get("epoch") == epoch]
    if len(matches) != 1:
        raise ValueError(f"expected one {key} row for epoch {epoch}, got {len(matches)}")
    return matches[0]


def build_report() -> dict[str, Any]:
    source_hashes = {
        "probe_script": {
            "path": PROBE_SOURCE.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(PROBE_SOURCE),
        }
    }
    run_reports: dict[str, dict[str, Any]] = {}
    checks: dict[str, bool] = {}

    for run, name in REPORT_NAMES.items():
        path = EVIDENCE / name
        sidecar = sidecar_check(path)
        source_hashes[run] = sidecar
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("run_label") != f"r{run[-1]}":
            raise ValueError(f"unexpected run label in {name}")
        run_reports[run] = report
        checks[f"{run}_report_checksum_pass"] = sidecar.get("matches") is True
        checks[f"{run}_is_official_mainnet_rpc"] = (
            report.get("rpc_source", {}).get("url") == "https://api.mainnet-beta.solana.com"
            and report.get("rpc_source", {}).get("network") == "Solana mainnet-beta"
        )

    constants, slots_per_epoch = source_constants()
    checks["probe_source_slot_constants_pass"] = slots_per_epoch == 432_000 and all(
        constants.get(epoch) == slot for epoch, slot in EPOCH_STARTS.items()
    )

    epochs: list[dict[str, Any]] = []
    for epoch, slot in EPOCH_STARTS.items():
        per_run: dict[str, Any] = {}
        for run, report in run_reports.items():
            schedule = get_epoch_row(report, "getLeaderSchedule", epoch)
            slot_leaders = get_epoch_row(report, "getSlotLeaders", epoch)
            schedule_request_ok = schedule.get("params") == [slot, {"commitment": "finalized"}]
            slot_leaders_request_ok = slot_leaders.get("params") == [slot, 16]
            unavailable_error = (
                slot_leaders.get("status") == "RPC_ERROR"
                and f"leader schedule for epoch {epoch} is unavailable" in str(slot_leaders.get("message", ""))
            )
            checks[f"{run}_e{epoch}_correct_slot_selector"] = schedule_request_ok and slot_leaders_request_ok
            checks[f"{run}_e{epoch}_schedule_unavailable_response"] = (
                schedule.get("status") == "NULL" and schedule.get("identity_count") == 0
                and unavailable_error
            )
            per_run[run] = {
                "getLeaderSchedule": {
                    "params": schedule.get("params"),
                    "status": schedule.get("status"),
                    "identity_count": schedule.get("identity_count"),
                },
                "getSlotLeaders": {
                    "params": slot_leaders.get("params"),
                    "status": slot_leaders.get("status"),
                    "message": slot_leaders.get("message"),
                },
            }
        checks[f"e{epoch}_run1_run2_semantics_match"] = per_run["run1"] == per_run["run2"]
        epochs.append({"epoch": epoch, "first_slot": slot, "runs": per_run})

    checks["official_documentation_source_recorded"] = DOCS_URL.endswith("getleaderschedule")
    return {
        "schema_version": "solanamev.m2_03.historical_getleaderschedule_audit.v1",
        "task": "M2-03",
        "verification_mode": "offline_replay_of_saved_RPC_reports",
        "new_rpc_requests": 0,
        "downloaded_chain_data_bytes": 0,
        "documentation": {
            "url": DOCS_URL,
            "interpretation": (
                "The first numeric parameter selects the epoch containing that slot; "
                "null or omission selects the current epoch. A null result means the requested "
                "epoch is unavailable from that RPC response. Returned offsets are relative to "
                "the first slot of the epoch."
            ),
        },
        "inputs": source_hashes,
        "epochs": epochs,
        "checks": checks,
        "all_checks_pass": all(checks.values()),
        "interpretation": (
            "Saved Run 1 and Run 2 used the documented historical slot selector correctly, "
            "but this public mainnet RPC did not provide e1020/e1024 schedules. This is not "
            "evidence that no historical schedule exists from another source."
        ),
        "m2_03_status_recommendation": "Chờ kiểm chứng",
        "remaining_gaps": [
            "Vintage-correct slot-to-leader mappings for e1020 and e1024.",
            "Complete slot-to-leader mapping over the final M2 research frame.",
            "Cause of the 590-slot ValidBlocks omission remains unknown, although finalized RPC confirms those slots have blocks.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write JSON without overwriting an existing file")
    args = parser.parse_args()
    report = build_report()
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = args.output.resolve()
        sidecar = output.with_suffix(output.suffix + ".sha256")
        if output.exists() or sidecar.exists():
            raise FileExistsError(f"refusing to overwrite existing evidence: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8", newline="\n")
        sidecar.write_text(f"{sha256_file(output)}  {output.name}\n", encoding="ascii", newline="\n")
        print(json.dumps({"status": "written", "output": output.relative_to(ROOT).as_posix(), "sha256": sha256_file(output), "all_checks_pass": report["all_checks_pass"]}, indent=2))
    else:
        # ASCII escaping keeps this read-only check usable in Windows shells
        # whose active console code page cannot render Vietnamese text.
        print(json.dumps(report, ensure_ascii=True, indent=2, sort_keys=True) + "\n", end="")
    return 0 if report["all_checks_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
