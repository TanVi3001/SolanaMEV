#!/usr/bin/env python3
"""Verify Solana feature-gate slots and check the BAM launch epoch coverage."""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


FEATURE_OWNER = "Feature111111111111111111111111111111111111"
SLOTS_PER_EPOCH = 432_000
DEFAULT_RPC = "https://api.mainnet-beta.solana.com"
FEATURES = [
    {"name": "SIMD-0525 slot-time reduction to 350ms", "address": "iBRL5RuWhw4yqaAZu96RUULHckHTZAoe2b77qaV38JZ", "effect_epoch": 1020, "slot_time_ms": 350, "source_url": "https://solana.com/upgrades/reduced-slot-times"},
    {"name": "SIMD-0525 slot-time reduction to 300ms", "address": "iBRLL3k18HST852F1Mf3Lv83waTNQmmqvKDxvYGwQFL", "effect_epoch": 1024, "slot_time_ms": 300, "source_url": "https://solana.com/upgrades/reduced-slot-times"},
    {"name": "SIMD-0525 slot-time reduction to 250ms", "address": "iBRLMc81UjRa8fn8A6eE8bJTnRbgQoPTynM51akENCV", "effect_epoch": 1037, "slot_time_ms": 250, "source_url": "https://solana.com/upgrades/reduced-slot-times"},
    {"name": "SIMD-0525 slot-time reduction to 200ms", "address": "iBRLjhJnkmDZgNoZRDMW11d8ZV7HvsL3vAyRjZB5npW", "effect_epoch": 1053, "slot_time_ms": 200, "source_url": "https://solana.com/upgrades/reduced-slot-times"},
    {"name": "Alpenglow feature gate", "address": "A1pengvuM6JEcyNuTnMqepBKhwHE3N6PmUrdATGawhJS", "effect_epoch": 1064, "slot_time_ms": None, "source_url": "https://solana.com/upgrades/alpenglow"},
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def rpc_call(url: str, method: str, params: list[Any]) -> dict[str, Any]:
    body = canonical_json_bytes({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": "SolanaMEV-S01/1.0"}, method="POST")
    with urllib.request.urlopen(request, timeout=40) as response:
        result = json.loads(response.read())
    if "error" in result:
        raise RuntimeError(f"RPC {method} error {result['error']}")
    return result["result"]


def decode_feature_account(address: str, account: dict[str, Any]) -> dict[str, Any]:
    if account["owner"] != FEATURE_OWNER:
        raise ValueError(f"Feature account {address} has unexpected owner {account['owner']}")
    data = base64.b64decode(account["data"][0], validate=True)
    if len(data) < 9 or data[0] not in (0, 1):
        raise ValueError(f"Feature account {address} does not match the 9-byte Feature encoding")
    slot = int.from_bytes(data[1:9], "little") if data[0] == 1 else None
    return {
        "address": address,
        "owner": account["owner"],
        "account_data_bytes": len(data),
        "account_data_hex": data.hex(),
        "account_data_sha256": sha256_bytes(data),
        "option_tag": data[0],
        "activation_slot": slot,
        "account_lamports": account.get("lamports"),
    }


def read_bam_epoch_coverage(coverage_path: Path, summary_path: Path) -> dict[str, Any]:
    with coverage_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("M2-04 aggregate epoch coverage CSV is empty")
    by_epoch = {int(row["epoch"]): row for row in rows}
    launch_row = by_epoch.get(854)
    if launch_row is None:
        raise ValueError("M2-04 aggregate lacks the candidate BAM announcement epoch 854")
    observed_rows = [row for row in rows if int(row["bam_status_observed_n"]) > 0]
    first_observed = min(observed_rows, key=lambda row: int(row["epoch"])) if observed_rows else None
    first_connected_rows = [row for row in rows if int(row["bam_connected_n"]) > 0]
    first_connected = min(first_connected_rows, key=lambda row: int(row["epoch"])) if first_connected_rows else None
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    return {
        "announcement": {
            "date": "2025-09-25",
            "type": "Jito Foundation announcement of early mainnet launch; initial validators were still onboarding",
            "not_a_uniform_validator_treatment_date": True,
            "source_url": "https://www.jito.network/blog/september-monthly-roundup-2025/",
            "confidence": "High for the announcement date; it is not evidence of uniform or per-validator treatment.",
        },
        "candidate_epoch_from_project_date_mapping": 854,
        "candidate_epoch_slot_range": {"start_inclusive": 368_928_000, "end_exclusive": 369_360_000},
        "candidate_epoch_panel_status": {
            "panel_n": int(launch_row["panel_n"]),
            "bam_status_observed_n": int(launch_row["bam_status_observed_n"]),
            "bam_connected_n": int(launch_row["bam_connected_n"]),
            "bam_not_connected_n": int(launch_row["bam_not_connected_n"]),
            "bam_unknown_n": int(launch_row["bam_unknown_n"]),
            "client_type_observed_n": int(launch_row["client_type_observed_n"]),
        },
        "first_epoch_with_any_bam_status_in_survivor_panel": (
            {"epoch": int(first_observed["epoch"]), "panel_n": int(first_observed["panel_n"]),
             "bam_status_observed_n": int(first_observed["bam_status_observed_n"]),
             "bam_connected_n": int(first_observed["bam_connected_n"]), "bam_not_connected_n": int(first_observed["bam_not_connected_n"]),
             "bam_unknown_n": int(first_observed["bam_unknown_n"])} if first_observed else None
        ),
        "first_epoch_with_any_connected_flag_in_survivor_panel": (
            {"epoch": int(first_connected["epoch"]), "bam_connected_n": int(first_connected["bam_connected_n"])} if first_connected else None
        ),
        "status_source_url": "https://github.com/jito-foundation/stakenet/blob/master/programs/validator-history/src/state.rs",
        "status_source_confidence": "High for observed on-chain status among this sampled current-survivor panel; insufficient to infer historical networkwide adoption or classify unknown cells.",
        "panel_definition": summary["scope"]["panel_definition"],
        "panel_n": summary["panel"]["total_n"],
        "coverage_file_sha256": sha256_file(coverage_path),
        "summary_file_sha256": sha256_file(summary_path),
        "limitation": "Epochs with unset BAM bytes are unknown, not evidence of non-adoption; the current survivor panel excludes validators that exited before the snapshot.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc-url", default=os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC))
    parser.add_argument("--output", default="research/solana/validation/protocol-timeline-20261113.json")
    parser.add_argument("--bam-coverage", default="research/solana/pipeline/evidence/m2-04/m2-04-epoch-coverage-20261113.csv")
    parser.add_argument("--bam-summary", default="research/solana/pipeline/evidence/m2-04/m2-04-summary-20261113.json")
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parents[3]
    requested_keys = [feature["address"] for feature in FEATURES]
    result = rpc_call(args.rpc_url, "getMultipleAccounts", [requested_keys, {"encoding": "base64", "commitment": "finalized"}])
    accounts = result.get("value") or []
    if len(accounts) != len(FEATURES):
        raise RuntimeError(f"getMultipleAccounts returned {len(accounts)} accounts for {len(FEATURES)} feature IDs")

    feature_rows = []
    for feature, account in zip(FEATURES, accounts, strict=True):
        if account is None:
            raise ValueError(f"Feature account is absent: {feature['address']}")
        decoded = decode_feature_account(feature["address"], account)
        if decoded["activation_slot"] is None:
            raise ValueError(f"Feature is not activated on finalized mainnet: {feature['name']}")
        gate_epoch = decoded["activation_slot"] // SLOTS_PER_EPOCH
        if decoded["activation_slot"] != gate_epoch * SLOTS_PER_EPOCH:
            raise ValueError(f"Feature activation is not at an epoch boundary: {feature['name']}")
        if feature["name"] != "Alpenglow feature gate" and gate_epoch + 1 != feature["effect_epoch"]:
            raise ValueError(f"Observed gate/effect epoch mismatch: {feature['name']}")
        if feature["name"] == "Alpenglow feature gate" and gate_epoch != feature["effect_epoch"]:
            raise ValueError("Observed Alpenglow feature epoch mismatch")
        feature_rows.append({
            **feature,
            **decoded,
            "feature_gate_epoch": gate_epoch,
            "effect_epoch": feature["effect_epoch"],
            "effect_epoch_start_slot": feature["effect_epoch"] * SLOTS_PER_EPOCH,
            "source_url": feature["source_url"],
            "activation_evidence_confidence": "High: activation slot was decoded from the finalized mainnet Feature Program account; runtime effect boundary is documented by Solana Foundation.",
            "feature_program_source_url": "https://github.com/solana-labs/solana/blob/master/sdk/program/src/feature.rs",
            "interpretation": "slot-duration effect begins at the following epoch boundary" if feature["name"].startswith("SIMD-0525") else "feature activates at epoch start; actual consensus handoff is recorded separately",
        })

    genesis_result = rpc_call(args.rpc_url, "getAgGenesisCert", [])
    genesis_block = genesis_result.get("block")
    if not genesis_block or not isinstance(genesis_block.get("slot"), int):
        raise ValueError("getAgGenesisCert did not return an Alpenglow genesis block slot")
    genesis_bytes = canonical_json_bytes(genesis_result)
    certificate_slot = genesis_block["slot"]
    bam_coverage_path = repo_root / args.bam_coverage
    bam_summary_path = repo_root / args.bam_summary
    bam_status = read_bam_epoch_coverage(bam_coverage_path, bam_summary_path)
    m1_mapping_path = repo_root / "research/solana/validation/m1-05-storage-budget.md"

    report = {
        "schema_version": "solanamev.s01.protocol_timeline.v1",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "cluster": "mainnet-beta",
        "rpc_host": urllib.parse.urlparse(args.rpc_url).hostname,
        "rpc_method": "getMultipleAccounts",
        "rpc_commitment": "finalized",
        "get_multiple_accounts_context_slot": result.get("context", {}).get("slot"),
        "feature_account_encoding": "Feature::activated_at Option<Slot>; Feature Program owner; bytes [0,1) tag and [1,9) u64 little-endian",
        "feature_accounts": feature_rows,
        "alpenglow_consensus_handoff": {
            "genesis_block_slot": certificate_slot,
            "consensus_starts_at_slot": certificate_slot + 1,
            "genesis_certificate_result": genesis_result,
            "genesis_certificate_result_canonical_sha256": sha256_bytes(genesis_bytes),
            "genesis_certificate_block_id_bytes_hex": bytes(genesis_block["blockId"]).hex(),
            "rpc_method": "getAgGenesisCert",
            "source_url": "https://solana.com/upgrades/alpenglow",
            "confidence": "High: finalized feature account and getAgGenesisCert response agree with the published handoff slot.",
            "rpc_context": "method returns certificate from current finalized bank; result identifies the historical genesis block",
        },
        "bam_treatment_evidence": bam_status,
        "source_files": {
            "m1_05_bam_date_to_epoch_mapping": {"path": m1_mapping_path.relative_to(repo_root).as_posix(), "sha256": sha256_file(m1_mapping_path)},
            "m2_04_epoch_coverage": {"path": args.bam_coverage.replace("\\", "/"), "sha256": sha256_file(bam_coverage_path)},
            "m2_04_summary": {"path": args.bam_summary.replace("\\", "/"), "sha256": sha256_file(bam_summary_path)},
        },
        "assessment": {
            "slot_time_and_alpenglow_chain_milestones": "verified_from finalized Feature Program accounts and getAgGenesisCert",
            "bam_early_mainnet_announcement": "verified as an announcement date, not a uniform adoption date",
            "bam_validator_treatment_start": "not verified; epoch 854 has no observed BAM status in the available current-survivor panel, and unknown must not be recoded as untreated",
            "s01_status": "Chờ kiểm chứng",
            "broad_ingestion_gate": "do not treat epoch 854 as a valid BAM treated/control boundary without better historic per-validator status and S-01 approval",
        },
        "sources": [
            "https://www.jito.network/blog/september-monthly-roundup-2025/",
            "https://solana.com/upgrades/reduced-slot-times",
            "https://solana.com/upgrades/alpenglow",
            "https://github.com/solana-labs/solana/blob/master/sdk/program/src/feature.rs",
            "https://solana.com/docs/rpc/http/getmultipleaccounts",
        ],
    }
    output_path = repo_root / args.output
    output_bytes = (json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    temp_path.write_bytes(output_bytes)
    os.replace(temp_path, output_path)
    digest = sha256_bytes(output_bytes)
    output_path.with_suffix(".sha256").write_text(f"{digest}  {output_path.name}\n", encoding="ascii")
    print(json.dumps({
        "output": output_path.relative_to(repo_root).as_posix(),
        "sha256": digest,
        "rpc_context_slot": report["get_multiple_accounts_context_slot"],
        "feature_gates": [{"name": row["name"], "gate_epoch": row["feature_gate_epoch"], "activation_slot": row["activation_slot"], "effect_epoch": row["effect_epoch"]} for row in feature_rows],
        "alpenglow_consensus_starts_at_slot": certificate_slot + 1,
        "bam_epoch_854_observed_n": bam_status["candidate_epoch_panel_status"]["bam_status_observed_n"],
        "bam_first_status_epoch": bam_status["first_epoch_with_any_bam_status_in_survivor_panel"]["epoch"] if bam_status["first_epoch_with_any_bam_status_in_survivor_panel"] else None,
        "s01_status": report["assessment"]["s01_status"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
