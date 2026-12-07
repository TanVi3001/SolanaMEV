#!/usr/bin/env python3
"""Verify Raydium CPMM SwapEvent records in the retained epoch-1064 raw blocks.

This is an offline event-consistency audit, not a transaction replay. It reads
only the already-retained 256-slot pilot, checks each present block against its
checkpoint hashes, and reconstructs the constant-product curve amounts from
the reserves and fee amounts carried by each on-chain SwapEvent.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
RAW = ROOT / "research/solana/data/raw/epoch=1064/slot_range=459652872-459653127"
CPMM_PROGRAM = "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C"
SWAP_EVENT_DISCRIMINATOR = bytes.fromhex("40c6cde8260871e2")
UPSTREAM_SOURCE_COMMIT = "3d69122790e97cd6aff24e8ba95940793773f58c"


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def decode_base58(value: str) -> bytes:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    number = 0
    for char in value:
        number = number * 58 + alphabet.index(char)
    decoded = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    return b"\x00" * (len(value) - len(value.lstrip("1"))) + decoded


def encode_base58(payload: bytes) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    number = int.from_bytes(payload, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = alphabet[remainder] + encoded
    return "1" * (len(payload) - len(payload.lstrip(b"\x00"))) + encoded


def decode_event(payload: bytes) -> dict[str, Any]:
    if len(payload) != 170 or payload[:8] != SWAP_EVENT_DISCRIMINATOR:
        raise ValueError("unexpected CPMM SwapEvent layout")

    def u64(offset: int) -> int:
        return int.from_bytes(payload[offset : offset + 8], "little")

    return {
        "pool_id": encode_base58(payload[8:40]),
        "input_reserve_before": u64(40),
        "output_reserve_before": u64(48),
        "input_amount": u64(56),
        "output_amount": u64(64),
        "input_transfer_fee": u64(72),
        "output_transfer_fee": u64(80),
        "base_input": payload[88] == 1,
        "trade_fee": u64(153),
        "creator_fee": u64(161),
        "creator_fee_on_input": payload[169] == 1,
        "input_mint": encode_base58(payload[89:121]),
        "output_mint": encode_base58(payload[121:153]),
        "event_sha256": sha256_bytes(payload),
    }


def curve_reconstruction(event: dict[str, Any]) -> dict[str, Any]:
    reserve_in = int(event["input_reserve_before"])
    reserve_out = int(event["output_reserve_before"])
    amount_in = int(event["input_amount"])
    amount_out = int(event["output_amount"])
    trade_fee = int(event["trade_fee"])
    creator_fee = int(event["creator_fee"])
    creator_on_input = bool(event["creator_fee_on_input"])
    if min(reserve_in, reserve_out, amount_in, amount_out) <= 0:
        raise ValueError("non-positive reserve or event amount")

    if event["base_input"]:
        curve_input = amount_in - trade_fee - (creator_fee if creator_on_input else 0)
        if curve_input <= 0:
            raise ValueError("fees consume exact-input amount")
        curve_output = reserve_out * curve_input // (reserve_in + curve_input)
        expected_output = curve_output if creator_on_input else curve_output - creator_fee
        observed = amount_out
        predicted = expected_output
        formula = "output=floor(reserve_out*curve_input/(reserve_in+curve_input)); curve_input=input-trade_fee-creator_fee_if_on_input"
    else:
        curve_output = amount_out if creator_on_input else amount_out + creator_fee
        if curve_output <= 0 or curve_output >= reserve_out:
            raise ValueError("exact-output curve amount is outside reserve bounds")
        denominator = reserve_out - curve_output
        curve_input = (reserve_in * curve_output + denominator - 1) // denominator
        predicted = curve_input + trade_fee + (creator_fee if creator_on_input else 0)
        observed = amount_in
        formula = "input=ceil(reserve_in*curve_output/(reserve_out-curve_output))+trade_fee+creator_fee_if_on_input"

    if predicted < 0:
        raise ValueError("negative predicted amount")
    return {
        "formula": formula,
        "curve_input_raw": curve_input,
        "curve_output_raw": curve_output,
        "predicted_event_amount_raw": predicted,
        "observed_event_amount_raw": observed,
        "exact_integer_match": predicted == observed,
        "absolute_difference_raw": abs(predicted - observed),
    }


def account_keys_for(wrapped: dict[str, Any], meta: dict[str, Any]) -> list[str]:
    message = (wrapped.get("transaction") or {}).get("message") or {}
    keys = [item.get("pubkey") if isinstance(item, dict) else item for item in message.get("accountKeys") or []]
    loaded = meta.get("loadedAddresses") or {}
    keys.extend(loaded.get("writable") or [])
    keys.extend(loaded.get("readonly") or [])
    return [str(item) for item in keys]


def cpmm_instruction_pools(wrapped: dict[str, Any], meta: dict[str, Any], keys: list[str]) -> set[str]:
    message = (wrapped.get("transaction") or {}).get("message") or {}
    instructions = list(message.get("instructions") or [])
    for group in meta.get("innerInstructions") or []:
        instructions.extend(group.get("instructions") or [])
    pools: set[str] = set()
    for instruction in instructions:
        index = instruction.get("programIdIndex")
        program = keys[index] if isinstance(index, int) and 0 <= index < len(keys) else instruction.get("programId")
        if program != CPMM_PROGRAM:
            continue
        accounts = instruction.get("accounts") or []
        data = instruction.get("data")
        if isinstance(data, list):
            account_indexes = data
        else:
            account_indexes = accounts
        pools.update(keys[i] for i in account_indexes if isinstance(i, int) and 0 <= i < len(keys))
    return pools


def extract_events(logs: list[str]) -> tuple[list[bytes], int]:
    stack: list[str] = []
    events: list[bytes] = []
    unparseable = 0
    for log in logs:
        if log.startswith("Program ") and " invoke [" in log:
            stack.append(log.split()[1])
            continue
        if log.startswith("Program ") and (log.endswith(" success") or " failed:" in log):
            program = log.split()[1]
            for index in range(len(stack) - 1, -1, -1):
                if stack[index] == program:
                    del stack[index:]
                    break
            continue
        if not log.startswith("Program data: ") or not stack or stack[-1] != CPMM_PROGRAM:
            continue
        try:
            payload = base64.b64decode(log.split(": ", 1)[1], validate=True)
        except (ValueError, TypeError):
            unparseable += 1
            continue
        if payload[:8] == SWAP_EVENT_DISCRIMINATOR:
            events.append(payload)
    return events, unparseable


def main() -> int:
    checkpoint_path = RAW / "checkpoint.jsonl"
    checkpoint_bytes = checkpoint_path.read_bytes()
    checkpoint_rows = [json.loads(line) for line in checkpoint_bytes.decode("utf-8-sig").splitlines() if line.strip()]
    slots = [int(row["slot"]) for row in checkpoint_rows]
    expected_slots = list(range(459652872, 459653128))
    if len(slots) != 256 or len(set(slots)) != 256 or sorted(slots) != expected_slots:
        raise ValueError("checkpoint is not a unique contiguous 256-slot range")
    checkpoint = {int(row["slot"]): row for row in checkpoint_rows}
    statuses = Counter(str(row.get("status")) for row in checkpoint_rows)
    if statuses != Counter({"present": 244, "skipped": 12}):
        raise ValueError(f"checkpoint status counts differ from the audited pilot: {dict(statuses)}")
    block_dir = RAW / "blocks"
    block_paths = sorted(block_dir.glob("slot-*.json.gz"))
    expected_present = {slot for slot, row in checkpoint.items() if row.get("status") == "present"}
    actual_files = {int(path.name.removeprefix("slot-").removesuffix(".json.gz")) for path in block_paths}
    if actual_files != expected_present:
        raise ValueError("block file inventory does not match checkpoint present slots")

    summary: Counter[str] = Counter()
    summary["checkpoint_present_slots"] = statuses["present"]
    summary["checkpoint_skipped_slots"] = statuses["skipped"]
    event_rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    verified_block_hashes: list[dict[str, Any]] = []
    by_pool: dict[str, Counter[str]] = defaultdict(Counter)
    formula_errors: Counter[str] = Counter()
    for slot in sorted(expected_present):
        path = block_dir / f"slot-{slot:012d}.json.gz"
        compressed = path.read_bytes()
        payload = gzip.decompress(compressed)
        checkpoint_row = checkpoint[slot]
        if sha256_bytes(compressed) != checkpoint_row.get("gzip_sha256"):
            raise ValueError(f"slot {slot}: compressed hash differs from checkpoint")
        if sha256_bytes(payload) != checkpoint_row.get("raw_response_sha256"):
            raise ValueError(f"slot {slot}: raw response hash differs from checkpoint")
        summary["verified_present_blocks"] += 1
        verified_block_hashes.append({
            "slot": slot,
            "gzip_sha256": sha256_bytes(compressed),
            "raw_response_sha256": sha256_bytes(payload),
            "gzip_matches_checkpoint": True,
            "raw_response_matches_checkpoint": True,
        })
        block = json.loads(payload).get("result") or {}
        for tx_index, wrapped in enumerate(block.get("transactions") or []):
            summary["transactions"] += 1
            tx = wrapped.get("transaction") or {}
            signatures = tx.get("signatures") or []
            signature = signatures[0] if signatures else None
            meta = wrapped.get("meta") or {}
            if meta.get("err") is None:
                summary["successful_transactions"] += 1
            raw_events, unparseable = extract_events(meta.get("logMessages") or [])
            summary["unparseable_program_data_inside_cpmm"] += unparseable
            if not raw_events:
                continue
            summary["transactions_with_cpmm_swap_event"] += 1
            keys = account_keys_for(wrapped, meta)
            instruction_pools = cpmm_instruction_pools(wrapped, meta, keys)
            for ordinal, raw_event in enumerate(raw_events):
                event = decode_event(raw_event)
                reconstruction = curve_reconstruction(event)
                is_pass = reconstruction["exact_integer_match"]
                summary["swap_events"] += 1
                summary["exact_input_events" if event["base_input"] else "exact_output_events"] += 1
                summary["creator_fee_on_input_events" if event["creator_fee_on_input"] else "creator_fee_on_output_events"] += 1
                summary["events_with_nonzero_creator_fee"] += int(event["creator_fee"] > 0)
                summary["events_with_nonzero_transfer_fee"] += int(event["input_transfer_fee"] > 0 or event["output_transfer_fee"] > 0)
                tx_succeeded = meta.get("err") is None
                summary["events_in_failed_transactions"] += int(not tx_succeeded)
                summary["committed_swap_event_logs"] += int(tx_succeeded)
                summary["rolled_back_attempt_event_logs"] += int(not tx_succeeded)
                summary["committed_exact_input_event_logs"] += int(tx_succeeded and bool(event["base_input"]))
                summary["committed_exact_output_event_logs"] += int(tx_succeeded and not bool(event["base_input"]))
                summary["rolled_back_exact_input_event_logs"] += int((not tx_succeeded) and bool(event["base_input"]))
                pool_link = event["pool_id"] in instruction_pools
                summary["events_linked_to_cpmm_instruction_pool"] += int(pool_link)
                summary["events_unlinked_to_cpmm_instruction_pool"] += int(not pool_link)
                summary["event_logs_without_signature"] += int(signature is None)
                summary["formula_exact_matches"] += int(is_pass)
                summary["formula_mismatches"] += int(not is_pass)
                by_pool[event["pool_id"]]["events"] += 1
                by_pool[event["pool_id"]]["exact_input"] += int(bool(event["base_input"]))
                by_pool[event["pool_id"]]["exact_output"] += int(not bool(event["base_input"]))
                by_pool[event["pool_id"]]["formula_exact_matches"] += int(is_pass)
                by_pool[event["pool_id"]]["events_with_nonzero_creator_fee"] += int(event["creator_fee"] > 0)
                by_pool[event["pool_id"]]["committed_event_logs"] += int(tx_succeeded)
                by_pool[event["pool_id"]]["rolled_back_attempt_event_logs"] += int(not tx_succeeded)
                if not is_pass:
                    formula_errors[event["pool_id"]] += 1
                    failures.append({"slot": slot, "tx_index": tx_index, "signature": signature, "event_ordinal": ordinal, "pool_id": event["pool_id"], "curve_reconstruction": reconstruction})
                event_rows.append({
                    "slot": slot,
                    "tx_index": tx_index,
                    "signature": signature,
                    "event_ordinal": ordinal,
                    "pool_id": event["pool_id"],
                    "event_sha256": event["event_sha256"],
                    "base_input": event["base_input"],
                    "creator_fee_on_input": event["creator_fee_on_input"],
                    "input_amount_raw": event["input_amount"],
                    "output_amount_raw": event["output_amount"],
                    "trade_fee_raw": event["trade_fee"],
                    "creator_fee_raw": event["creator_fee"],
                    "input_transfer_fee_raw": event["input_transfer_fee"],
                    "output_transfer_fee_raw": event["output_transfer_fee"],
                    "transaction_success": tx_succeeded,
                    "cpmm_instruction_pool_match": pool_link,
                    "formula_exact_match": is_pass,
                })

    unique_signatures = len({row["signature"] for row in event_rows if row["signature"]})
    committed_unique_signatures = len({row["signature"] for row in event_rows if row["signature"] and row["transaction_success"]})
    unique_pools = len(by_pool)
    summary["unique_signatures"] = unique_signatures
    summary["committed_unique_signatures"] = committed_unique_signatures
    summary["unique_pools"] = unique_pools
    result = {
        "check_id": "m2-step245-cpmm-swap-event-formula-audit-v1",
        "status": "PASS" if (
            summary["verified_present_blocks"] == len(expected_present)
            and summary["formula_mismatches"] == 0
            and summary["events_unlinked_to_cpmm_instruction_pool"] == 0
            and summary["event_logs_without_signature"] == 0
        ) else "FAIL",
        "interpretation": "PASS means checkpoint integrity, program/pool linkage, and integer curve consistency of emitted logs. Event logs from failed transactions are explicitly rollback attempts, not committed swaps. This does not prove historical deployed binary identity, transaction-level full-block replay, victim economics, or sandwich labels.",
        "source": {
            "raw_range": "research/solana/data/raw/epoch=1064/slot_range=459652872-459653127",
            "checkpoint_sha256": sha256_bytes(checkpoint_bytes),
            "requested_slots": 256,
            "present_blocks": len(expected_present),
            "skipped_slots": len(expected_slots) - len(expected_present),
            "upstream_interpretation_reference": f"https://github.com/raydium-io/raydium-cp-swap/tree/{UPSTREAM_SOURCE_COMMIT}",
            "upstream_commit_is_historical_deployment_proof": False,
        },
        "summary": dict(sorted(summary.items())),
        "verified_block_hashes": verified_block_hashes,
        "per_pool": {pool: dict(sorted(counts.items())) for pool, counts in sorted(by_pool.items())},
        "event_rows": event_rows,
        "formula_failures": failures,
    }
    output = HERE / "cpmm-swap-event-formula-audit-v1.json"
    encoded = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    output.write_bytes(encoded)
    digest = sha256_bytes(encoded)
    output.with_name(output.name + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii", newline="\n")
    print(json.dumps({
        "output": output.resolve().relative_to(ROOT).as_posix(),
        "sha256": digest,
        "status": result["status"],
        "summary": result["summary"],
        "pool_count": unique_pools,
    }, indent=2, sort_keys=True))
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
