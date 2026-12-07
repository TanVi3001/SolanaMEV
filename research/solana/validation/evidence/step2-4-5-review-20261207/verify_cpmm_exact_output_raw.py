#!/usr/bin/env python3
"""Independently verify the three out-of-scope CPMM exact-output swaps.

Reads only three already-retained compressed blocks and the range checkpoint.
It does not contact RPC/CAR/HPC and writes a small deterministic JSON report.
"""
from __future__ import annotations

import gzip
import base64
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
RAW = ROOT / "research/solana/data/raw/epoch=1064/slot_range=459652872-459653127"
PROGRAM = "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C"
DISCRIMINATOR = bytes.fromhex("37d96256a34ab4ad")
SWAP_EVENT_DISCRIMINATOR = bytes.fromhex("40c6cde8260871e2")
TARGETS = [
    {
        "slot": 459652908,
        "tx_index": 1031,
        "signature": "6sg3ALo8bU6hG2cos5g282M48396oqM5oi6AZRic1EJTF8HY7wpiSG8cntU6xL4L94zgvs7zUGEoCSj9VJvLWY6",
        "max_amount_in_raw": 530065670,
        "amount_out_raw": 106305106061082,
        "input_vault": "AQrpuddRvJeVvbBbtQrUdV8YFeh3om9eyBQX2h5ojKh2",
        "output_vault": "7jzdRNd8rutdT38CKGkSeuaBmQDyucFJfbh6WEfwnDss",
    },
    {
        "slot": 459652990,
        "tx_index": 556,
        "signature": "33UPZBKrbRgKiZ18xU5r5AFopDAD6r1Y421eH3pGcLnZzDx2E1AQuwQYf1YT4d9DWkMUQxrsf737N8Ufe9iGbfZA",
        "max_amount_in_raw": 596446831,
        "amount_out_raw": 118155715493705,
        "input_vault": "AQrpuddRvJeVvbBbtQrUdV8YFeh3om9eyBQX2h5ojKh2",
        "output_vault": "7jzdRNd8rutdT38CKGkSeuaBmQDyucFJfbh6WEfwnDss",
    },
    {
        "slot": 459652999,
        "tx_index": 80,
        "signature": "pTRWCxoTJqU5Q8Zhjo4cSCNczk9PymHkZK2XFgaCLnRVqSRRHyRdhimMDzyCF1eggiFfMkckJgNf1e14TrvdFLr",
        "max_amount_in_raw": 18446744073709551615,
        "amount_out_raw": 1140865,
        "input_vault": "v3YN4d7JRhKFcwtex7qNtyg2r5hKYW96Cayb6GivSvY",
        "output_vault": "HG2WgeYsjqQhnjhwHj7QdTVvjyWpFRk6VREAQ8MURv2u",
    },
]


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


def decode_swap_event(payload: bytes) -> dict[str, Any]:
    """Decode the Raydium CPMM SwapEvent emitted in this retained block."""
    if len(payload) != 170 or payload[:8] != SWAP_EVENT_DISCRIMINATOR:
        raise ValueError("unexpected Raydium CPMM SwapEvent layout")

    def read_u64(offset: int) -> int:
        return int.from_bytes(payload[offset : offset + 8], "little")

    return {
        "pool_id": encode_base58(payload[8:40]),
        "input_vault_before": read_u64(40),
        "output_vault_before": read_u64(48),
        "input_amount": read_u64(56),
        "output_amount": read_u64(64),
        "input_transfer_fee": read_u64(72),
        "output_transfer_fee": read_u64(80),
        "base_input": payload[88] == 1,
        "input_mint": encode_base58(payload[89:121]),
        "output_mint": encode_base58(payload[121:153]),
        "trade_fee": read_u64(153),
        "creator_fee": read_u64(161),
        "creator_fee_on_input": payload[169] == 1,
        "event_sha256": sha256_bytes(payload),
    }


def token_balances(meta: dict[str, Any], keys: list[str], name: str) -> dict[str, int]:
    output: dict[str, int] = {}
    for row in meta.get(name) or []:
        index = row.get("accountIndex")
        if isinstance(index, int) and 0 <= index < len(keys):
            output[keys[index]] = int((row.get("uiTokenAmount") or {}).get("amount", "0"))
    return output


def verify_one(target: dict[str, Any], checkpoint: dict[int, dict[str, Any]]) -> dict[str, Any]:
    slot = int(target["slot"])
    block_path = RAW / "blocks" / f"slot-{slot:012d}.json.gz"
    compressed = block_path.read_bytes()
    payload = gzip.decompress(compressed)
    block_sha = sha256_bytes(payload)
    cp = checkpoint.get(slot)
    if not cp or cp.get("status") != "present":
        raise ValueError(f"slot {slot}: checkpoint row missing/not present")
    if sha256_bytes(compressed) != cp.get("gzip_sha256") or block_sha != cp.get("raw_response_sha256"):
        raise ValueError(f"slot {slot}: saved block bytes do not match checkpoint hashes")
    block = json.loads(payload).get("result") or {}
    transactions = block.get("transactions") or []
    index = int(target["tx_index"])
    if index >= len(transactions):
        raise ValueError(f"slot {slot}: tx index outside block")
    wrapped = transactions[index]
    tx = wrapped.get("transaction") or {}
    signatures = tx.get("signatures") or []
    if not signatures or signatures[0] != target["signature"]:
        raise ValueError(f"slot {slot}: signature does not match requested transaction")
    meta = wrapped.get("meta") or {}
    if meta.get("err") is not None:
        raise ValueError(f"slot {slot}: transaction failed on chain")
    message = tx.get("message") or {}
    keys = [item.get("pubkey") if isinstance(item, dict) else item for item in message.get("accountKeys") or []]
    loaded = meta.get("loadedAddresses") or {}
    keys.extend(loaded.get("writable") or [])
    keys.extend(loaded.get("readonly") or [])
    instructions = [("top_level", None, item) for item in message.get("instructions") or []]
    for group in meta.get("innerInstructions") or []:
        instructions.extend(("inner", group.get("index"), item) for item in group.get("instructions") or [])
    matches: list[tuple[str, int | None, bytes, set[str]]] = []
    for location, outer_index, instruction in instructions:
        program_index = instruction.get("programIdIndex")
        program = keys[program_index] if isinstance(program_index, int) and program_index < len(keys) else instruction.get("programId")
        if program == PROGRAM:
            raw = decode_base58(str(instruction.get("data", "")))
            if raw[:8] == DISCRIMINATOR:
                account_keys = {
                    keys[account_index]
                    for account_index in instruction.get("accounts") or []
                    if isinstance(account_index, int) and 0 <= account_index < len(keys)
                }
                matches.append((location, outer_index, raw, account_keys))
    if len(matches) != 1:
        raise ValueError(f"slot {slot}: expected exactly one matching CPMM instruction, found {len(matches)}")
    location, outer_index, raw, instruction_accounts = matches[0]
    if len(raw) != 24:
        raise ValueError(f"slot {slot}: expected 8-byte discriminator plus two u64 args, got {len(raw)} bytes")
    max_amount_in = int.from_bytes(raw[8:16], "little")
    amount_out = int.from_bytes(raw[16:24], "little")
    if (max_amount_in, amount_out) != (target["max_amount_in_raw"], target["amount_out_raw"]):
        raise ValueError(f"slot {slot}: instruction args differ from recorded values")
    pre = token_balances(meta, keys, "preTokenBalances")
    post = token_balances(meta, keys, "postTokenBalances")
    deltas = {key: post.get(key, pre.get(key, 0)) - pre.get(key, 0) for key in set(pre) | set(post)}
    output_matches = [key for key, delta in deltas.items() if key == target["output_vault"] and key in instruction_accounts and delta == -amount_out]
    input_matches = [(key, delta) for key, delta in deltas.items() if key == target["input_vault"] and key in instruction_accounts and 0 < delta <= max_amount_in]
    if len(output_matches) != 1 or len(input_matches) != 1:
        raise ValueError(f"slot {slot}: exact-output arg does not reconcile to token-account deltas")

    event_payloads = []
    for log in meta.get("logMessages") or []:
        if not log.startswith("Program data: "):
            continue
        decoded = base64.b64decode(log.split(": ", 1)[1], validate=True)
        if decoded[:8] == SWAP_EVENT_DISCRIMINATOR:
            event_payloads.append(decoded)
    if len(event_payloads) != 1:
        raise ValueError(f"slot {slot}: expected exactly one CPMM SwapEvent, found {len(event_payloads)}")
    event = decode_swap_event(event_payloads[0])
    if event["pool_id"] not in instruction_accounts:
        raise ValueError(f"slot {slot}: SwapEvent pool id is not among instruction accounts")
    if event["base_input"]:
        raise ValueError(f"slot {slot}: target is exact-output but SwapEvent marks exact-input")
    if event["output_amount"] != amount_out:
        raise ValueError(f"slot {slot}: SwapEvent output amount differs from instruction argument")
    if event["input_amount"] != input_matches[0][1] + event["input_transfer_fee"]:
        raise ValueError(f"slot {slot}: SwapEvent input amount does not reconcile to vault delta")
    if event["output_amount"] - event["output_transfer_fee"] != -deltas.get(target["output_vault"], 0):
        raise ValueError(f"slot {slot}: SwapEvent output amount does not reconcile to vault delta")
    if event["input_amount"] <= event["trade_fee"]:
        raise ValueError(f"slot {slot}: SwapEvent trade fee consumes the entire input")

    net_input = event["input_amount"] - event["trade_fee"]
    formula_output = (
        event["output_vault_before"] * net_input
        // (event["input_vault_before"] + net_input)
    )
    formula_rel_error = abs(formula_output - event["output_amount"]) / event["output_amount"]
    return {
        "slot": slot,
        "tx_index": index,
        "signature": target["signature"],
        "transaction_success": True,
        "instruction_location": location,
        "outer_instruction_index": outer_index,
        "program_id": PROGRAM,
        "discriminator_hex": raw[:8].hex(),
        "instruction_data_length": len(raw),
        "max_amount_in_raw": max_amount_in,
        "amount_out_raw": amount_out,
        "output_amount_matches_vault_delta": True,
        "cpmm_instruction_account_keys": sorted(instruction_accounts),
        "input_vault": input_matches[0][0],
        "input_vault_delta_raw": input_matches[0][1],
        "input_delta_within_max": True,
        "swap_event": event,
        "observed_trade_fee_bps": round(event["trade_fee"] * 10_000 / event["input_amount"], 8),
        "formula_reconstruction": {
            "formula": "floor(output_reserve_before * (input_amount - trade_fee) / (input_reserve_before + input_amount - trade_fee))",
            "input_after_trade_fee_raw": net_input,
            "formula_output_raw": formula_output,
            "observed_output_raw": event["output_amount"],
            "relative_error": formula_rel_error,
            "passes_0_1pct": formula_rel_error < 0.001,
        },
        "block_gzip_sha256": sha256_bytes(compressed),
        "block_payload_sha256": block_sha,
        "checkpoint_hashes_match": True,
        "status": "PASS",
    }


def main() -> int:
    checkpoint_path = RAW / "checkpoint.jsonl"
    checkpoint = {
        int(row["slot"]): row
        for row in (json.loads(line) for line in checkpoint_path.read_text(encoding="utf-8").splitlines() if line.strip())
    }
    rows = [verify_one(item, checkpoint) for item in TARGETS]
    result = {
        "check_id": "m2-step245-cpmm-exact-output-raw-v1",
        "source": "existing epoch 1064 256-slot pilot; no RPC/CAR/HPC access",
        "requested_transactions": len(TARGETS),
        "verified_transactions": sum(row["status"] == "PASS" for row in rows),
        "formula_reconstructed_transactions": sum(row["formula_reconstruction"]["passes_0_1pct"] for row in rows),
        "fee_source": "per-transaction Raydium CPMM SwapEvent in the already-retained raw block; this is observed transaction fee evidence, not a historical pool configuration or future-counterfactual fee schedule",
        "status": "PASS" if len(rows) == len(TARGETS) else "FAIL",
        "checks": rows,
    }
    output = HERE / "cpmm-exact-output-raw-check-v1.json"
    payload = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("utf-8")
    output.write_bytes(payload)
    digest = sha256_bytes(payload)
    output.with_name(output.name + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii", newline="\n")
    print(json.dumps({"output": output.relative_to(ROOT).as_posix(), "sha256": digest, "status": result["status"], "verified": result["verified_transactions"]}, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
