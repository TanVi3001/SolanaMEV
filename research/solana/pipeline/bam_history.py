#!/usr/bin/env python3
"""Collect reproducible, epoch-indexed Jito Validator History BAM evidence.

This collector uses finalized Solana account state for the BAM connection bit.
The public Kobe JSON endpoint is used only for a small client-field cross-check;
its current response omits ``is_bam_connected``.

The default panel is the vote accounts returned by getVoteAccounts at the
snapshot time. An alternate program-account panel enumerates initialized Jito
ValidatorHistory accounts from a finalized snapshot. Neither is a reconstructed
complete historical Solana validator universe.
"""

from __future__ import annotations

import argparse
import base64
import csv
import gzip
import hashlib
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


PROGRAM_ID = "HistoryJTGbKQD2mRgLZ3XhqHnN811Qpez8X9kCcGHoa"
PROGRAM_ID_BYTES: bytes
SEED = b"validator-history"
PDA_MARKER = b"ProgramDerivedAddress"
EXPECTED_ACCOUNT_SIZE = 65_856
ACCOUNT_DISCRIMINATOR = hashlib.sha256(b"account:ValidatorHistory").digest()[:8]
RECORD_BASE_OFFSET = 320
RECORD_SIZE = 128
MAX_ITEMS = 512
UNKNOWN_U8 = 255
CLIENT_FAMILY_BY_ID = {0: "SolanaLabs", 1: "JitoLabs", 2: "Firedancer", 3: "Agave", 6: "BAM", 12: "FireBAM"}
DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"
DEFAULT_KOBE_API = "https://kobe.mainnet.jito.network/api/v1"
DEFAULT_START_EPOCH = 736
DEFAULT_END_EPOCH_EXCLUSIVE = 1085

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
FIELD_PRIME = 2**255 - 19
EDWARDS_D = (-121665 * pow(121666, FIELD_PRIME - 2, FIELD_PRIME)) % FIELD_PRIME


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value: Any) -> str:
    data = canonical_json_bytes(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256_bytes(data)


def write_atomic(path: Path, payload: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(payload)
    os.replace(temporary, path)
    return sha256_bytes(payload)


def export_project_evidence(report: dict[str, Any], report_path: Path, evidence_dir: Path) -> dict[str, str]:
    """Write a compact, identity-free summary and epoch-coverage table for Git."""
    report_bytes = report_path.read_bytes()
    report_hash = sha256_bytes(report_bytes)
    sidecar = report_path.with_suffix(".sha256")
    if not sidecar.is_file() or sidecar.read_text(encoding="ascii").split()[0] != report_hash:
        raise ValueError(f"Raw report checksum sidecar is absent or mismatched: {report_path}")

    captured = datetime.fromisoformat(report["captured_at_utc"].replace("Z", "+00:00"))
    date_tag = captured.strftime("%Y%m%d")
    panel_tag = "program-panel-" if report["panel"].get("panel_source") == "validator-history-program-accounts" else ""
    csv_name = f"m2-04-{panel_tag}epoch-coverage-{date_tag}.csv"
    summary_name = f"m2-04-{panel_tag}summary-{date_tag}.json"
    csv_fields = [
        "epoch", "panel_n", "bam_status_observed_n", "bam_status_observed_rate",
        "bam_connected_n", "bam_not_connected_n", "bam_unknown_n", "client_type_observed_n",
    ]
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=csv_fields, lineterminator="\n")
    writer.writeheader()
    for row in report["epoch_coverage"]:
        writer.writerow({field: row[field] for field in csv_fields})
    csv_hash = write_atomic(evidence_dir / csv_name, output.getvalue().encode("utf-8"))

    checked_clients: dict[int, str] = {}
    for check in report.get("client_type_api_crosschecks", []):
        client_id = check.get("onchain_client_type_id")
        label = check.get("api_client_type")
        if check.get("match") and isinstance(client_id, int) and isinstance(label, str):
            checked_clients[client_id] = label
    summary = {
        "schema_version": "solanamev.m2_04.project_evidence.v1",
        "captured_at_utc": report["captured_at_utc"],
        "exit_status": report["exit_status"],
        "scope": report["scope"],
        "source": {
            "rpc_host": report["source"]["rpc_host"],
            "validator_history_program_id": report["source"]["validator_history_program_id"],
            "bam_status_field": report["source"]["bam_status_field"],
            "client_field": report["source"]["client_field"],
            "finalized_account_context_slots_min": report["source"]["finalized_account_context_slots_min"],
            "finalized_account_context_slots_max": report["source"]["finalized_account_context_slots_max"],
            "crosscheck_api_response_exposes_bam_status": report["source"]["crosscheck_api_response_exposes_bam_status"],
        },
        "panel": {
            key: report["panel"].get(key)
            for key in ("panel_source", "current_n", "delinquent_n", "total_n", "vote_accounts_panel_sha256", "vote_accounts_snapshot_sha256")
        },
        "coverage": report["coverage"],
        "m2_02_selected_epoch_coverage": report["m2_02_selected_epoch_coverage"],
        "treatment_panel_summary": report["treatment_panel_summary"],
        "client_type_api_crosschecks": {
            "checked_n": len(report.get("client_type_api_crosschecks", [])),
            "matched_n": sum(bool(item.get("match")) for item in report.get("client_type_api_crosschecks", [])),
            "bam_status_field_exposed_by_api_n": sum(bool(item.get("api_exposes_is_bam_connected")) for item in report.get("client_type_api_crosschecks", [])),
            "crosschecked_client_labels": [
                {"client_type_id": client_id, "client_family": label}
                for client_id, label in sorted(checked_clients.items())
            ],
        },
        "treatment_rules": report["treatment_rules"],
        "limitations": report["limitations"],
        "integrity": {
            "raw_report_path_ignored_by_git": f"data/raw/m2-04/{report_path.parent.name}/{report_path.name}",
            "raw_report_sha256": report_hash,
            "derived_validator_epoch_file_sha256": report["artifacts"]["derived_validator_epoch_bam_sha256"],
            "derived_validator_epoch_rows": report["artifacts"]["derived_validator_epoch_bam_rows"],
            "epoch_coverage_csv": csv_name,
            "epoch_coverage_csv_sha256": csv_hash,
        },
    }
    summary_hash = write_json(evidence_dir / summary_name, summary)
    (evidence_dir / f"{summary_name[:-5]}.sha256").write_text(f"{summary_hash}  {summary_name}\n", encoding="ascii")
    (evidence_dir / f"{csv_name}.sha256").write_text(f"{csv_hash}  {csv_name}\n", encoding="ascii")
    return {"summary": summary_name, "summary_sha256": summary_hash, "epoch_coverage_csv": csv_name, "epoch_coverage_csv_sha256": csv_hash}


def b58decode(text: str) -> bytes:
    number = 0
    for char in text:
        try:
            digit = BASE58_ALPHABET.index(char)
        except ValueError as exc:
            raise ValueError(f"Invalid base58 character {char!r}") from exc
        number = number * 58 + digit
    payload = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    return b"\x00" * (len(text) - len(text.lstrip("1"))) + payload


def b58encode(data: bytes) -> str:
    number = int.from_bytes(data, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = BASE58_ALPHABET[remainder] + encoded
    return "1" * (len(data) - len(data.lstrip(b"\x00"))) + (encoded or "")


def is_ed25519_point(compressed: bytes) -> bool:
    """Return whether compressed Edwards-Y encodes a point, matching Solana PDA checks."""
    if len(compressed) != 32:
        return False
    encoded = int.from_bytes(compressed, "little")
    y = encoded & ((1 << 255) - 1)
    sign = encoded >> 255
    if y >= FIELD_PRIME:
        return False
    y_squared = y * y % FIELD_PRIME
    denominator = (EDWARDS_D * y_squared + 1) % FIELD_PRIME
    if denominator == 0:
        return False
    x_squared = ((y_squared - 1) * pow(denominator, FIELD_PRIME - 2, FIELD_PRIME)) % FIELD_PRIME
    if x_squared == 0:
        return sign == 0
    return pow(x_squared, (FIELD_PRIME - 1) // 2, FIELD_PRIME) == 1


def derive_history_pda(vote_account: str) -> tuple[str, int]:
    vote_bytes = b58decode(vote_account)
    if len(vote_bytes) != 32:
        raise ValueError(f"Vote account must decode to 32 bytes: {vote_account}")
    program_bytes = b58decode(PROGRAM_ID)
    if len(program_bytes) != 32:
        raise ValueError("Validator History program ID did not decode to 32 bytes")
    for bump in range(255, -1, -1):
        candidate = hashlib.sha256(SEED + vote_bytes + bytes([bump]) + program_bytes + PDA_MARKER).digest()
        if not is_ed25519_point(candidate):
            return b58encode(candidate), bump
    raise ValueError(f"Unable to derive a program address for {vote_account}")


def rpc_call(url: str, method: str, params: list[Any], *, timeout: int = 45, retries: int = 4) -> dict[str, Any]:
    request_body = canonical_json_bytes({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    headers = {"Content-Type": "application/json", "User-Agent": "SolanaMEV-M2-04/1.0"}
    for attempt in range(retries):
        req = urllib.request.Request(url, data=request_body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                body = response.read()
            payload = json.loads(body)
            if "error" in payload:
                error = payload["error"]
                raise RuntimeError(f"RPC {method} error {error.get('code')}: {error.get('message')}")
            return payload["result"]
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError) as exc:
            if attempt + 1 >= retries:
                raise RuntimeError(f"RPC {method} failed after {retries} attempts: {exc}") from exc
            time.sleep(min(2**attempt, 8))
    raise AssertionError("unreachable")


def get_json(url: str, *, timeout: int = 30, retries: int = 3) -> Any:
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "SolanaMEV-M2-04/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt + 1 >= retries:
                raise RuntimeError(f"GET {url} failed after {retries} attempts: {exc}") from exc
            time.sleep(min(2**attempt, 4))
    raise AssertionError("unreachable")


def write_gzip(path: Path, payload: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    compressed = gzip.compress(payload, compresslevel=6, mtime=0)
    path.write_bytes(compressed)
    return sha256_bytes(compressed)


def read_selected_epoch_manifest(path: Path) -> tuple[list[int], str]:
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    start = text.find('"selected_epochs"')
    end = text.find('"source_preflight"', start + 1)
    if start < 0 or end < 0:
        raise ValueError(f"Could not locate selected_epochs in sampling manifest: {path}")
    epoch_pattern = re.compile(r'"epoch"\s*:\s*(\d+)')
    epochs = [int(match.group(1)) for match in epoch_pattern.finditer(text, start, end)]
    if not epochs or len(set(epochs)) != len(epochs):
        raise ValueError(f"Sampling manifest has no selected epochs or duplicate epoch IDs: {path}")
    return sorted(epochs), sha256_bytes(raw)


def parse_account(
    vote_account: str,
    pda: str,
    value: dict[str, Any],
    context_slot: int,
    start_epoch: int,
    end_epoch_exclusive: int,
) -> dict[str, Any]:
    if value.get("owner") != PROGRAM_ID:
        raise ValueError(f"Unexpected owner for {pda}: {value.get('owner')}")
    encoded_data = value.get("data")
    if not isinstance(encoded_data, list) or len(encoded_data) < 1:
        raise ValueError(f"Account {pda} has no base64 data")
    raw = base64.b64decode(encoded_data[0], validate=True)
    if len(raw) != EXPECTED_ACCOUNT_SIZE:
        raise ValueError(f"Unexpected account size {len(raw)} for {pda}; expected {EXPECTED_ACCOUNT_SIZE}")
    if raw[:8] != ACCOUNT_DISCRIMINATOR:
        raise ValueError(f"Wrong ValidatorHistory discriminator for {pda}")
    if raw[12:44] != b58decode(vote_account):
        raise ValueError(f"Vote-account field mismatch in account {pda}")
    rows: dict[int, tuple[int, int, str | None]] = {}
    for index in range(MAX_ITEMS):
        offset = RECORD_BASE_OFFSET + RECORD_SIZE * index
        epoch = int.from_bytes(raw[offset + 8 : offset + 10], "little")
        if epoch == 65_535 or not start_epoch <= epoch < end_epoch_exclusive:
            continue
        if epoch in rows:
            raise ValueError(f"Duplicate epoch {epoch} inside account {pda}")
        client_type_raw = raw[offset + 17]
        major, minor, patch = raw[offset + 18], raw[offset + 19], int.from_bytes(raw[offset + 20 : offset + 22], "little")
        version = None if (major, minor, patch) == (255, 255, 65535) else f"{major}.{minor}.{patch}"
        bam_raw = raw[offset + 81]
        rows[epoch] = (bam_raw, client_type_raw, version)
    return {
        "vote_account": vote_account,
        "validator_history_pda": pda,
        "bump": raw[8 + 40],
        "account_data_slot": context_slot,
        "account_index": int.from_bytes(raw[8 + 36 : 8 + 40], "little"),
        "rows": rows,
        "account_lamports": value.get("lamports"),
    }


def read_batch(path: Path, expected_hash: str, expected_votes: list[str]) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            payload = json.load(stream)
        actual_votes = [item.get("vote_account") for item in payload.get("accounts", [])]
        if payload.get("vote_accounts_sha256") != expected_hash or actual_votes != expected_votes:
            return None
        return payload
    except (OSError, EOFError, json.JSONDecodeError, TypeError):
        return None


def build_program_account_panel(rpc_url: str, epoch_info: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Enumerate all initialized ValidatorHistory accounts at one finalized context."""
    result = rpc_call(rpc_url, "getProgramAccounts", [
        PROGRAM_ID,
        {
            "encoding": "base64",
            "commitment": "finalized",
            "withContext": True,
            "filters": [{"dataSize": EXPECTED_ACCOUNT_SIZE}],
            "dataSlice": {"offset": 12, "length": 36},
        },
    ])
    context_slot = result.get("context", {}).get("slot")
    if not isinstance(context_slot, int):
        raise ValueError("getProgramAccounts did not return a finalized context slot")
    panel: list[dict[str, Any]] = []
    for item in result.get("value", []):
        account = item.get("account", {})
        if account.get("owner") != PROGRAM_ID:
            raise ValueError(f"Unexpected program account owner for {item.get('pubkey')}: {account.get('owner')}")
        data = account.get("data")
        if not isinstance(data, list) or not data:
            raise ValueError(f"Program account {item.get('pubkey')} omitted requested data slice")
        sliced = base64.b64decode(data[0], validate=True)
        if len(sliced) != 36:
            raise ValueError(f"Program account {item.get('pubkey')} returned {len(sliced)} slice bytes; expected 36")
        vote_account = b58encode(sliced[:32])
        account_index = int.from_bytes(sliced[32:36], "little")
        expected_pda, _bump = derive_history_pda(vote_account)
        if item.get("pubkey") != expected_pda:
            raise ValueError(f"Vote-account/PDA mapping mismatch: {item.get('pubkey')} != {expected_pda}")
        panel.append({
            "vote_account": vote_account,
            "identity_account": None,
            "stake_lamports": None,
            "delinquent_at_snapshot": None,
            "commission": None,
            "validator_history_pda": expected_pda,
            "account_index": account_index,
        })
    panel.sort(key=lambda row: row["vote_account"])
    votes = [row["vote_account"] for row in panel]
    if not panel or len(set(votes)) != len(votes):
        raise ValueError("ValidatorHistory program snapshot is empty or contains duplicate vote accounts")
    snapshot = {
        "captured_at_utc": utc_now(),
        "commitment": "finalized",
        "panel_source": "validator-history-program-accounts",
        "source_rpc_host": urllib.parse.urlparse(rpc_url).hostname,
        "program_id": PROGRAM_ID,
        "account_size_filter": EXPECTED_ACCOUNT_SIZE,
        "returned_data_slice": {"offset": 12, "length": 36},
        "program_accounts_context_slot": context_slot,
        "epoch_info": epoch_info,
        "current_count": None,
        "delinquent_count": None,
        "panel_count": len(panel),
        "panel": panel,
    }
    return panel, snapshot


def add_client_api_crosschecks(
    api_base: str,
    panel: list[dict[str, Any]],
    parsed: dict[str, dict[str, Any]],
    start_epoch: int,
    end_epoch_exclusive: int,
) -> list[dict[str, Any]]:
    representatives: dict[int, tuple[str, int]] = {}
    crosscheck_ids = {0, 1, 2, 3, 6, 12}
    for vote in sorted(parsed):
        for epoch in sorted(parsed[vote]["rows"]):
            _bam_raw, client_type_raw, _version = parsed[vote]["rows"][epoch]
            client_type_id = None if client_type_raw == UNKNOWN_U8 else client_type_raw
            if start_epoch <= epoch < end_epoch_exclusive and client_type_id in crosscheck_ids:
                representatives.setdefault(client_type_id, (vote, epoch))
    checks: list[dict[str, Any]] = []
    for client_type_id, (vote, epoch) in sorted(representatives.items()):
        escaped_vote = urllib.parse.quote(vote, safe="")
        url = f"{api_base.rstrip('/')}/validator_history/{escaped_vote}?epoch={epoch}"
        result: dict[str, Any] = {
            "vote_account": vote,
            "epoch": epoch,
            "onchain_client_type_id": client_type_id,
            "source_url": url,
            "match": False,
        }
        try:
            response = get_json(url)
            entries = response.get("history", [])
            selected = next((entry for entry in entries if entry.get("epoch") == epoch), None)
            result["api_entry_found"] = selected is not None
            if selected is not None:
                result["api_client_type_id"] = selected.get("client_type_id")
                result["api_client_type"] = selected.get("client_type")
                result["api_version"] = selected.get("version")
                result["match"] = selected.get("client_type_id") == client_type_id
                result["api_exposes_is_bam_connected"] = "is_bam_connected" in selected
        except Exception as exc:  # record source failure; never convert it to a match
            result["error"] = str(exc)
        checks.append(result)
    return checks


def collect(args: argparse.Namespace) -> dict[str, Any]:
    start_epoch = args.start_epoch
    end_epoch_exclusive = args.end_epoch_exclusive
    if start_epoch < 0 or end_epoch_exclusive <= start_epoch:
        raise ValueError("Epoch interval must be non-empty and use an exclusive end")
    rpc_url = args.rpc_url
    api_base = args.kobe_api.rstrip("/")

    run_dir = Path(args.resume_dir).resolve() if args.resume_dir else Path(args.output_root).resolve() / f"run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    raw_dir = run_dir / "accounts"
    derived_dir = Path(args.derived_root).resolve() / run_dir.name
    run_dir.mkdir(parents=True, exist_ok=True)

    panel_source = args.panel_source
    saved_snapshot = run_dir / ("vote_accounts_snapshot.json" if panel_source == "vote-accounts" else "validator_history_program_snapshot.json")
    if args.resume_dir and saved_snapshot.is_file():
        panel_payload = json.loads(saved_snapshot.read_text(encoding="utf-8"))
        if panel_payload.get("panel_source", "vote-accounts") != panel_source:
            raise ValueError("Resume directory panel source does not match --panel-source")
        panel = panel_payload["panel"]
        epoch_info = panel_payload["epoch_info"]
        vote_current_count = panel_payload["current_count"]
        vote_delinquent_count = panel_payload["delinquent_count"]
    else:
        epoch_info = rpc_call(rpc_url, "getEpochInfo", [{"commitment": "finalized"}])
        if panel_source == "validator-history-program-accounts":
            panel, panel_payload = build_program_account_panel(rpc_url, epoch_info)
            vote_current_count = vote_delinquent_count = None
        else:
            vote_snapshot = rpc_call(rpc_url, "getVoteAccounts", [{"commitment": "finalized"}])
            panel = []
            for delinquent, key in ((False, "current"), (True, "delinquent")):
                for row in vote_snapshot.get(key, []):
                    panel.append({
                        "vote_account": row["votePubkey"],
                        "identity_account": row.get("nodePubkey"),
                        "stake_lamports": int(row.get("activatedStake", 0)),
                        "delinquent_at_snapshot": delinquent,
                        "commission": row.get("commission"),
                    })
            panel.sort(key=lambda item: item["vote_account"])
            vote_current_count = len(vote_snapshot.get("current", []))
            vote_delinquent_count = len(vote_snapshot.get("delinquent", []))
            if not panel or len({row["vote_account"] for row in panel}) != len(panel):
                raise ValueError("Vote-account snapshot is empty or contains duplicate vote accounts")
            panel_payload = {
                "captured_at_utc": utc_now(),
                "commitment": "finalized",
                "panel_source": "vote-accounts",
                "source_rpc_host": urllib.parse.urlparse(rpc_url).hostname,
                "epoch_info": epoch_info,
                "current_count": vote_current_count,
                "delinquent_count": vote_delinquent_count,
                "panel_count": len(panel),
                "panel": panel,
            }
        write_json(saved_snapshot, panel_payload)
    panel.sort(key=lambda item: item["vote_account"])
    if not panel or len({row["vote_account"] for row in panel}) != len(panel):
        raise ValueError("Vote-account snapshot is empty or contains duplicate vote accounts")
    snapshot_hash = sha256_bytes(saved_snapshot.read_bytes())
    panel_hash = sha256_bytes(canonical_json_bytes(panel))

    batch_size = max(1, min(int(args.batch_size), 100))
    batches = [panel[i : i + batch_size] for i in range(0, len(panel), batch_size)]
    raw_dir.mkdir(parents=True, exist_ok=True)
    account_snapshots: dict[str, dict[str, Any]] = {}
    batch_context_slots: list[int] = []
    batch_file_hashes: list[dict[str, str]] = []
    missing_accounts: list[str] = []

    for batch_index, batch in enumerate(batches):
        batch_path = raw_dir / f"batch-{batch_index:04d}.json.gz"
        expected_votes = [row["vote_account"] for row in batch]
        checkpoint = read_batch(batch_path, panel_hash, expected_votes) if args.resume_dir else None
        if checkpoint is None:
            addresses = [row.get("validator_history_pda") or derive_history_pda(row["vote_account"])[0] for row in batch]
            for row, address in zip(batch, addresses, strict=True):
                derived_pda, _bump = derive_history_pda(row["vote_account"])
                if address != derived_pda:
                    raise ValueError(f"Snapshot PDA mismatch for vote account {row['vote_account']}: {address} != {derived_pda}")
            account_config: dict[str, Any] = {"encoding": "base64", "commitment": "finalized"}
            roster_context = panel_payload.get("program_accounts_context_slot")
            if panel_source == "validator-history-program-accounts" and isinstance(roster_context, int):
                account_config["minContextSlot"] = roster_context
            result = rpc_call(rpc_url, "getMultipleAccounts", [addresses, account_config])
            values = result.get("value", [])
            if len(values) != len(batch):
                raise RuntimeError(f"getMultipleAccounts returned {len(values)} entries for batch size {len(batch)}")
            checkpoint = {
                "batch_index": batch_index,
                "vote_accounts_sha256": panel_hash,
                "context_slot": result.get("context", {}).get("slot"),
                "accounts": [
                    {"vote_account": row["vote_account"], "identity_account": row.get("identity_account"), "delinquent_at_snapshot": row.get("delinquent_at_snapshot"), "validator_history_pda": address, "account": value}
                    for row, address, value in zip(batch, addresses, values, strict=True)
                ],
            }
            write_gzip(batch_path, canonical_json_bytes(checkpoint))
            if args.request_delay_seconds > 0 and batch_index + 1 < len(batches):
                time.sleep(args.request_delay_seconds)
        batch_file_hashes.append({
            "path": str(batch_path.relative_to(run_dir)),
            "sha256": sha256_bytes(batch_path.read_bytes()),
        })
        context_slot = checkpoint.get("context_slot")
        if isinstance(context_slot, int):
            batch_context_slots.append(context_slot)
        for item in checkpoint["accounts"]:
            vote_account = item["vote_account"]
            account_value = item.get("account")
            if account_value is None:
                missing_accounts.append(vote_account)
                continue
            pda = item["validator_history_pda"]
            account_snapshots[vote_account] = parse_account(
                vote_account, pda, account_value, int(context_slot or 0), start_epoch, end_epoch_exclusive
            )
        if args.progress and (batch_index == 0 or (batch_index + 1) % 10 == 0 or batch_index + 1 == len(batches)):
            print(f"history account batches: {batch_index + 1}/{len(batches)}; accounts fetched: {len(account_snapshots)}; missing: {len(missing_accounts)}", flush=True)

    expected_epochs = list(range(start_epoch, end_epoch_exclusive))
    columns = [
        "validator_id", "vote_account", "identity_account_at_snapshot", "delinquent_at_snapshot", "epoch",
        "bam_status", "bam_status_code", "bam_status_reason", "client_type_id", "client_family", "client_version",
        "validator_history_pda", "source", "confidence",
    ]
    derived_path = derived_dir / "validator_epoch_bam.csv.gz"
    derived_path.parent.mkdir(parents=True, exist_ok=True)
    derived_tmp = derived_path.with_suffix(derived_path.suffix + ".tmp")
    sampling_path = Path(args.sampling_manifest) if args.sampling_manifest else None
    sample_coverage: dict[str, Any] | None = None
    sample_epochs: set[int] = set()
    sample_counts = {"connected": 0, "not_connected": 0, "unknown": 0, "client_observed": 0}
    if sampling_path:
        if sampling_path.is_file():
            sampled_epochs, sampling_hash = read_selected_epoch_manifest(sampling_path)
            sample_epochs = {epoch for epoch in sampled_epochs if start_epoch <= epoch < end_epoch_exclusive}
            sample_coverage = {
                "sampling_manifest": str(sampling_path),
                "sampling_manifest_sha256": sampling_hash,
                "selected_epochs_in_manifest_n": len(sampled_epochs),
                "selected_epochs_in_range_n": len(sample_epochs),
                "selected_epochs_in_range": sorted(sample_epochs),
                "panel_epoch_cells_denominator": len(panel) * len(sample_epochs),
            }
        else:
            sample_coverage = {"sampling_manifest": str(sampling_path), "error": "sampling manifest not found"}

    epoch_counts = {
        epoch: {"panel_n": 0, "observed": 0, "connected": 0, "not_connected": 0, "unknown": 0, "client_observed": 0}
        for epoch in expected_epochs
    }
    aggregate_counts = {
        "expected_panel_epoch_rows": len(panel) * len(expected_epochs),
        "status_connected_n": 0,
        "status_not_connected_n": 0,
        "status_unknown_n": 0,
        "client_observed_n": 0,
        "epoch_entries_available_n": 0,
        "epoch_entries_missing_n": 0,
        "history_accounts_found_n": len(account_snapshots),
        "history_accounts_missing_n": len(missing_accounts),
    }
    treatment_counts = {
        "validator_n": len(panel),
        "validator_with_any_explicit_bam_connection_n": 0,
        "validator_with_no_explicit_bam_connection_observed_n": 0,
        "fully_observed_across_window_validator_n": 0,
        "fully_observed_never_treated_candidate_n": 0,
        "prefix_complete_not_yet_treated_validator_n": 0,
        "prefix_complete_not_yet_treated_panel_epoch_cells_n": 0,
        "adjacent_known_epoch_pairs_n": 0,
        "adjacent_status_transitions": {"0_to_0": 0, "0_to_1": 0, "1_to_0": 0, "1_to_1": 0},
    }

    with derived_tmp.open("wb") as binary_output:
        gzip_stream = gzip.GzipFile(filename="", mode="wb", compresslevel=6, fileobj=binary_output, mtime=0)
        text_stream = io.TextIOWrapper(gzip_stream, encoding="utf-8", newline="")
        writer = csv.writer(text_stream, lineterminator="\n")
        writer.writerow(columns)
        for panel_row in panel:
            vote = panel_row["vote_account"]
            parsed = account_snapshots.get(vote)
            history_rows = parsed["rows"] if parsed else {}
            pda = parsed["validator_history_pda"] if parsed else derive_history_pda(vote)[0]
            statuses: list[int | None] = []
            for epoch in expected_epochs:
                history = history_rows.get(epoch)
                if parsed is None:
                    status, status_code, reason, confidence = "unknown", None, "HISTORY_ACCOUNT_MISSING", "none"
                    client_id, version = None, None
                    aggregate_counts["epoch_entries_missing_n"] += 1
                elif history is None:
                    status, status_code, reason, confidence = "unknown", None, "EPOCH_ENTRY_MISSING", "none"
                    client_id, version = None, None
                    aggregate_counts["epoch_entries_missing_n"] += 1
                else:
                    bam_raw, client_raw, version = history
                    status_code = None if bam_raw == UNKNOWN_U8 else bam_raw
                    status = "connected" if bam_raw == 1 else "not_connected" if bam_raw == 0 else "unknown"
                    reason = None if bam_raw in (0, 1) else "ONCHAIN_FIELD_UNSET" if bam_raw == UNKNOWN_U8 else "ONCHAIN_FIELD_UNRECOGNIZED"
                    confidence = "high" if status_code in (0, 1) else "none"
                    client_id = None if client_raw == UNKNOWN_U8 else client_raw
                    aggregate_counts["epoch_entries_available_n"] += 1
                statuses.append(status_code if status_code in (0, 1) else None)
                if status_code == 1:
                    aggregate_counts["status_connected_n"] += 1
                    epoch_counts[epoch]["connected"] += 1
                    epoch_counts[epoch]["observed"] += 1
                elif status_code == 0:
                    aggregate_counts["status_not_connected_n"] += 1
                    epoch_counts[epoch]["not_connected"] += 1
                    epoch_counts[epoch]["observed"] += 1
                else:
                    aggregate_counts["status_unknown_n"] += 1
                    epoch_counts[epoch]["unknown"] += 1
                if client_id is not None:
                    aggregate_counts["client_observed_n"] += 1
                    epoch_counts[epoch]["client_observed"] += 1
                epoch_counts[epoch]["panel_n"] += 1

                if epoch in sample_epochs:
                    if status_code == 1:
                        sample_counts["connected"] += 1
                    elif status_code == 0:
                        sample_counts["not_connected"] += 1
                    else:
                        sample_counts["unknown"] += 1
                    if client_id is not None:
                        sample_counts["client_observed"] += 1

                writer.writerow([
                    vote,
                    vote,
                    panel_row["identity_account"],
                    panel_row["delinquent_at_snapshot"],
                    epoch,
                    status,
                    status_code,
                    reason,
                    client_id,
                    CLIENT_FAMILY_BY_ID.get(client_id),
                    version,
                    pda,
                    "Solana finalized Validator History program account",
                    confidence,
                ])

            known_values = [value for value in statuses if value in (0, 1)]
            if len(known_values) == len(statuses):
                treatment_counts["fully_observed_across_window_validator_n"] += 1
                if all(value == 0 for value in statuses):
                    treatment_counts["fully_observed_never_treated_candidate_n"] += 1
            has_observed_treatment = 1 in known_values
            if has_observed_treatment:
                treatment_counts["validator_with_any_explicit_bam_connection_n"] += 1
            else:
                treatment_counts["validator_with_no_explicit_bam_connection_observed_n"] += 1

            prefix_is_clean = True
            if has_observed_treatment:
                not_yet_cells = 0
                for value in statuses:
                    if value == 0 and prefix_is_clean:
                        not_yet_cells += 1
                    if value == 1:
                        break
                    if value is None:
                        prefix_is_clean = False
                if not_yet_cells:
                    treatment_counts["prefix_complete_not_yet_treated_validator_n"] += 1
                    treatment_counts["prefix_complete_not_yet_treated_panel_epoch_cells_n"] += not_yet_cells

            for previous, current in zip(statuses, statuses[1:]):
                if previous in (0, 1) and current in (0, 1):
                    treatment_counts["adjacent_known_epoch_pairs_n"] += 1
                    treatment_counts["adjacent_status_transitions"][f"{previous}_to_{current}"] += 1

        text_stream.flush()
        text_stream.close()
    os.replace(derived_tmp, derived_path)
    derived_hash = sha256_bytes(derived_path.read_bytes())

    epoch_summaries = []
    for epoch in expected_epochs:
        counts = epoch_counts[epoch]
        epoch_summaries.append({
            "epoch": epoch,
            "panel_n": counts["panel_n"],
            "bam_status_observed_n": counts["observed"],
            "bam_status_observed_rate": counts["observed"] / counts["panel_n"] if counts["panel_n"] else 0.0,
            "bam_connected_n": counts["connected"],
            "bam_not_connected_n": counts["not_connected"],
            "bam_unknown_n": counts["unknown"],
            "client_type_observed_n": counts["client_observed"],
        })
    status_observed_total = aggregate_counts["status_connected_n"] + aggregate_counts["status_not_connected_n"]
    aggregate = {
        **aggregate_counts,
        "status_observed_rate": status_observed_total / aggregate_counts["expected_panel_epoch_rows"] if aggregate_counts["expected_panel_epoch_rows"] else 0.0,
        "client_observed_rate": aggregate_counts["client_observed_n"] / aggregate_counts["expected_panel_epoch_rows"] if aggregate_counts["expected_panel_epoch_rows"] else 0.0,
    }
    treatment_summary = {
        **treatment_counts,
        "treatment_is_absorbing_in_observed_adjacent_pairs": treatment_counts["adjacent_status_transitions"]["1_to_0"] == 0,
        "cohort_readiness": "not_ready_for_M4_DiD: zero validators have fully observed BAM status across the entire frame, and observed transitions include both connection and disconnection",
    }
    if sample_coverage is not None and "error" not in sample_coverage:
        sample_denominator = len(panel) * len(sample_epochs)
        sample_known = sample_counts["connected"] + sample_counts["not_connected"]
        sample_coverage.update({
            "panel_epoch_cells_denominator": sample_denominator,
            "bam_status_counts": {
                "connected": sample_counts["connected"],
                "not_connected": sample_counts["not_connected"],
                "unknown": sample_counts["unknown"],
            },
            "bam_status_observed_n": sample_known,
            "bam_status_observed_rate": sample_known / sample_denominator if sample_denominator else 0.0,
            "bam_connected_share_among_observed": sample_counts["connected"] / sample_known if sample_known else None,
            "client_observed_n": sample_counts["client_observed"],
            "client_observed_rate": sample_counts["client_observed"] / sample_denominator if sample_denominator else 0.0,
        })

    crosschecks = add_client_api_crosschecks(api_base, panel, account_snapshots, start_epoch, end_epoch_exclusive) if args.api_crosscheck else []
    report = {
        "schema_version": "solanamev.m2_04.bam_history_report.v1",
        "captured_at_utc": panel_payload["captured_at_utc"],
        "scope": {
            "cluster": "mainnet-beta",
            "epoch_start_inclusive": start_epoch,
            "epoch_end_exclusive": end_epoch_exclusive,
            "panel_definition": (
                "all initialized accounts returned by finalized getProgramAccounts for the Jito ValidatorHistory program, filtered to the expected account size; this is not a complete historical validator universe"
                if panel_source == "validator-history-program-accounts"
                else "getVoteAccounts(current + delinquent) from one finalized public-RPC snapshot; current-survivor panel only"
            ),
            "panel_source": panel_source,
            "panel_is_not_historical_network_universe": True,
            "current_epoch_at_snapshot": epoch_info.get("epoch"),
            "epoch_info": epoch_info,
        },
        "source": {
            "rpc_host": urllib.parse.urlparse(rpc_url).hostname,
            "validator_history_program_id": PROGRAM_ID,
            "account_seed": "validator-history || vote_account_pubkey",
            "kobe_api_base": api_base,
            "bam_status_field": "ValidatorHistoryEntry.is_bam_connected (u8: 0=no, 1=yes, 255=unset)",
            "client_field": "ValidatorHistoryEntry.client_type plus ClientVersion; raw numeric client_type is preserved",
            "finalized_account_context_slots_min": min(batch_context_slots) if batch_context_slots else None,
            "finalized_account_context_slots_max": max(batch_context_slots) if batch_context_slots else None,
            "crosscheck_api_response_exposes_bam_status": any(check.get("api_exposes_is_bam_connected") for check in crosschecks),
        },
        "panel": {
            "current_n": vote_current_count,
            "delinquent_n": vote_delinquent_count,
            "total_n": len(panel),
            "panel_source": panel_source,
            "program_accounts_context_slot": panel_payload.get("program_accounts_context_slot"),
            "vote_accounts_panel_sha256": panel_hash,
            "vote_accounts_snapshot_sha256": snapshot_hash,
        },
        "coverage": aggregate,
        "epoch_coverage": epoch_summaries,
        "m2_02_selected_epoch_coverage": sample_coverage,
        "treatment_panel_summary": treatment_summary,
        "client_type_api_crosschecks": crosschecks,
        "artifacts": {
            "raw_run_directory": str(run_dir),
            "raw_panel_snapshot": str(saved_snapshot),
            "raw_vote_accounts_snapshot": str(saved_snapshot) if panel_source == "vote-accounts" else None,
            "raw_account_batch_checkpoints": batch_file_hashes,
            "derived_validator_epoch_bam": str(derived_path),
            "derived_validator_epoch_bam_sha256": derived_hash,
            "derived_validator_epoch_bam_rows": aggregate["expected_panel_epoch_rows"],
        },
        "treatment_rules": {
            "treated_epoch": "bam_status_code == 1; direct on-chain connection evidence only",
            "control_epoch_candidate": "bam_status_code == 0; direct non-connection evidence only",
            "unknown": "unset field (255), missing history account, missing epoch entry, or unrecognized code",
            "never_treated_candidate": "all target epochs have observed code 0 and no observed code 1; require complete panel history and an approved design window",
            "not_yet_treated_candidate": "first observed code 1 occurs after epoch t and every epoch from the design start through t is observed as code 0; this rule is descriptive until S-01/date scope is frozen",
            "caveat": (
                "An explicit later 0 after a prior 1 is a disconnection/off transition, not a never-treated control. The program-account panel is not a complete historical validator universe, and incomplete BAM coverage precludes declaring M4 cohorts ready."
                if panel_source == "validator-history-program-accounts"
                else "An explicit later 0 after a prior 1 is a disconnection/off transition, not a never-treated control. The current-survivor panel and incomplete BAM coverage preclude declaring M4 cohorts ready."
            ),
        },
        "limitations": [
            (
                "Panel enumerates initialized ValidatorHistory accounts present in one finalized program-account snapshot. It can include validators absent from current getVoteAccounts, but it does not establish a complete historical validator universe and may omit accounts never initialized or no longer present."
                if panel_source == "validator-history-program-accounts"
                else "Panel includes only vote accounts present in current finalized getVoteAccounts snapshot; it excludes validators that exited before capture and therefore has survivor bias for historical inference."
            ),
            "An unset BAM field is unknown, not evidence of non-adoption. Kobe API history currently returns client fields but omits is_bam_connected; the BAM bit is read from the finalized on-chain account.",
            "Raw client_type IDs are preserved; a Jito client version alone is not treated as BAM-connected status.",
            "S-01 protocol/treatment dates remain unverified and S-05 HPC quota remains unverified; this is a source/coverage collection, not an approved causal analysis or HPC run.",
        ],
        "exit_status": "source_history_collected_with_panel_and_coverage_limits",
    }
    report_hash = write_json(run_dir / "m2-04-history-report.json", report)
    (run_dir / "m2-04-history-report.sha256").write_text(f"{report_hash}  m2-04-history-report.json\n", encoding="ascii")
    evidence = export_project_evidence(report, run_dir / "m2-04-history-report.json", Path(__file__).parent / "evidence" / "m2-04")
    return {"run_dir": str(run_dir), "report": report, "report_sha256": report_hash, "evidence": evidence}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc-url", default=os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC_URL))
    parser.add_argument("--kobe-api", default=DEFAULT_KOBE_API)
    parser.add_argument("--output-root", default="research/solana/data/raw/m2-04")
    parser.add_argument("--derived-root", default="research/solana/data/derived/m2-04")
    parser.add_argument("--sampling-manifest", default="research/solana/pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json")
    parser.add_argument("--resume-dir", help="Reuse a prior run directory and validated account-batch checkpoints")
    parser.add_argument("--evidence-from-report", help="Rebuild compact Git evidence offline from a saved raw report; no RPC calls")
    parser.add_argument("--start-epoch", type=int, default=DEFAULT_START_EPOCH)
    parser.add_argument("--end-epoch-exclusive", type=int, default=DEFAULT_END_EPOCH_EXCLUSIVE)
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--panel-source", choices=("vote-accounts", "validator-history-program-accounts"), default="vote-accounts")
    parser.add_argument("--request-delay-seconds", type=float, default=0.75, help="Pause between uncached getMultipleAccounts batches")
    parser.add_argument("--no-api-crosscheck", dest="api_crosscheck", action="store_false")
    parser.add_argument("--quiet-progress", dest="progress", action="store_false")
    args = parser.parse_args()
    if args.evidence_from_report:
        report_path = Path(args.evidence_from_report)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        evidence = export_project_evidence(report, report_path, Path(__file__).parent / "evidence" / "m2-04")
        print(json.dumps(evidence, indent=2))
        return 0
    result = collect(args)
    checks = result["report"]["client_type_api_crosschecks"]
    print(json.dumps({
        "run_dir": result["run_dir"],
        "report_sha256": result["report_sha256"],
        "panel": result["report"]["panel"],
        "coverage": result["report"]["coverage"],
        "sample_coverage": result["report"]["m2_02_selected_epoch_coverage"],
        "treatment_panel_summary": result["report"]["treatment_panel_summary"],
        "crosschecks_n": len(checks),
        "crosschecks_passed_n": sum(bool(check.get("match")) for check in checks),
        "client_labels": [
            {"client_type_id": check.get("onchain_client_type_id"), "label": check.get("api_client_type")}
            for check in checks if check.get("match")
        ],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
