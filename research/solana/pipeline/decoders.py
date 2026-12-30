"""Conservative instruction decoders for the explicitly selected MVP scope."""

from __future__ import annotations

import hashlib
import struct
from typing import Any

RAYDIUM_CPMM_ID = "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C"
TOKEN_PROGRAM_IDS = {
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
}
SWAP_BASE_INPUT_DISCRIMINATOR = hashlib.sha256(b"global:swap_base_input").digest()[:8]
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
BASE58_MAP = {char: index for index, char in enumerate(ALPHABET)}


def b58decode(value: str) -> bytes:
    number = 0
    for char in value:
        if char not in BASE58_MAP:
            raise ValueError("invalid base58 character")
        number = number * 58 + BASE58_MAP[char]
    raw = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    return b"\x00" * (len(value) - len(value.lstrip("1"))) + raw


def instruction_parts(instruction: dict[str, Any], keys: list[str]) -> dict[str, Any]:
    program_id = instruction.get("programId")
    if not program_id and isinstance(instruction.get("programIdIndex"), int):
        index = instruction["programIdIndex"]
        if 0 <= index < len(keys):
            program_id = keys[index]
    accounts = instruction.get("accounts") or []
    resolved = []
    for account in accounts:
        if isinstance(account, int):
            resolved.append(keys[account] if 0 <= account < len(keys) else None)
        elif isinstance(account, dict):
            resolved.append(account.get("pubkey"))
        else:
            resolved.append(account)
    return {
        "program_id": program_id,
        "accounts": resolved,
        "data": instruction.get("data"),
        "parsed": instruction.get("parsed"),
        "stack_height": instruction.get("stackHeight"),
    }


def _token_transfer(instruction: dict[str, Any]) -> dict[str, Any] | None:
    parsed = instruction.get("parsed")
    if isinstance(parsed, dict):
        kind = parsed.get("type")
        info = parsed.get("info") or {}
        if kind not in {"transfer", "transferChecked"}:
            return None
        token_amount = info.get("tokenAmount") or {}
        amount = token_amount.get("amount", info.get("amount"))
        decimals = token_amount.get("decimals")
        return {
            "source": info.get("source"),
            "destination": info.get("destination"),
            "authority": info.get("authority") or info.get("owner"),
            "mint": info.get("mint"),
            "amount_raw": str(amount) if amount is not None else None,
            "decimals": int(decimals) if decimals is not None else None,
        }
    program_id = instruction.get("program_id") or instruction.get("programId")
    if program_id not in TOKEN_PROGRAM_IDS:
        return None
    data = instruction.get("data")
    try:
        raw = b58decode(data) if isinstance(data, str) else b""
    except ValueError:
        return None
    accounts = instruction.get("accounts") or []
    if len(raw) == 9 and raw[0] == 3 and len(accounts) >= 3:
        return {
            "source": accounts[0], "destination": accounts[1], "authority": accounts[2],
            "mint": None, "amount_raw": str(struct.unpack_from("<Q", raw, 1)[0]), "decimals": None,
        }
    if len(raw) == 10 and raw[0] == 12 and len(accounts) >= 4:
        return {
            "source": accounts[0], "destination": accounts[2], "authority": accounts[3],
            "mint": accounts[1], "amount_raw": str(struct.unpack_from("<Q", raw, 1)[0]), "decimals": raw[9],
        }
    return None


def _descendants(target: dict[str, Any], following: list[dict[str, Any]]) -> list[dict[str, Any]]:
    depth = target.get("stack_height")
    result = []
    for item in following:
        item_depth = item.get("stack_height")
        if depth is not None and item_depth is not None and item_depth <= depth:
            break
        result.append(item)
    return result


def decode_candidate(
    *,
    instruction: dict[str, Any],
    following: list[dict[str, Any]],
    program: dict[str, Any],
    tx_context: dict[str, Any],
) -> dict[str, Any]:
    base = {
        "protocol": program.get("protocol"),
        "product": program.get("product"),
        "program_role": program.get("role"),
        "program_id": instruction.get("program_id"),
        "instruction_name": None,
        "pool": None,
        "input_mint": None,
        "output_mint": None,
        "input_token_account": None,
        "output_token_account": None,
        "input_vault": None,
        "output_vault": None,
        "fee_payer": tx_context.get("fee_payer"),
        "input_authority": None,
        "input_amount_raw": None,
        "minimum_output_amount_raw": None,
        "output_amount_raw": None,
        "input_decimals": None,
        "output_decimals": None,
        "transaction_fee_lamports": tx_context.get("fee_lamports"),
        "protocol_fee_amount_raw": None,
        "decode_status": "unsupported",
        "decode_reason": program.get("unsupported_reason") or "No protocol-specific decoder is implemented.",
        "instruction_data_base58": instruction.get("data"),
    }
    if instruction.get("program_id") != RAYDIUM_CPMM_ID:
        return base

    data = instruction.get("data")
    if not isinstance(data, str):
        base.update(decode_status="unknown", decode_reason="instruction data is absent or not base58")
        return base
    try:
        raw_data = b58decode(data)
    except ValueError:
        base.update(decode_status="unknown", decode_reason="instruction data is not valid base58")
        return base
    if len(raw_data) < 8 or raw_data[:8] != SWAP_BASE_INPUT_DISCRIMINATOR:
        base.update(decode_status="out_of_scope", decode_reason="Raydium CPMM instruction is not swap_base_input")
        return base
    base["instruction_name"] = "swap_base_input"
    if len(raw_data) != 24:
        base.update(decode_status="unknown", decode_reason=f"unexpected swap_base_input payload length {len(raw_data)}")
        return base
    if len(instruction.get("accounts") or []) < 13:
        base.update(decode_status="unknown", decode_reason="swap_base_input has fewer than 13 resolved accounts")
        return base

    accounts = instruction["accounts"]
    base.update(
        pool=accounts[3], input_token_account=accounts[4], output_token_account=accounts[5],
        input_vault=accounts[6], output_vault=accounts[7], input_mint=accounts[10], output_mint=accounts[11],
        input_amount_raw=str(struct.unpack_from("<Q", raw_data, 8)[0]),
        minimum_output_amount_raw=str(struct.unpack_from("<Q", raw_data, 16)[0]),
    )
    if not tx_context.get("transaction_succeeded", False):
        base.update(decode_status="failed", decode_reason="transaction failed; committed token movement is unavailable")
        return base

    descendants = _descendants(instruction, following)
    transfers = [transfer for item in descendants if (transfer := _token_transfer(item)) is not None]
    input_hits = [
        transfer for transfer in transfers
        if transfer["source"] == base["input_token_account"] and transfer["destination"] == base["input_vault"]
    ]
    output_hits = [
        transfer for transfer in transfers
        if transfer["source"] == base["output_vault"] and transfer["destination"] == base["output_token_account"]
    ]
    if len(input_hits) != 1 or len(output_hits) != 1:
        base.update(decode_status="unknown", decode_reason="could not identify exactly one input and output token transfer under this CPI")
        return base
    input_transfer, output_transfer = input_hits[0], output_hits[0]
    if input_transfer["mint"] not in (None, base["input_mint"]) or output_transfer["mint"] not in (None, base["output_mint"]):
        base.update(decode_status="ambiguous", decode_reason="transfer mint does not match swap instruction mint accounts")
        return base
    base.update(
        input_authority=input_transfer["authority"],
        input_amount_raw=input_transfer["amount_raw"],
        output_amount_raw=output_transfer["amount_raw"],
        input_decimals=input_transfer["decimals"],
        output_decimals=output_transfer["decimals"],
    )
    argument_amount = str(struct.unpack_from("<Q", raw_data, 8)[0])
    if input_transfer["amount_raw"] != argument_amount:
        base.update(decode_status="ambiguous", decode_reason="input token transfer amount differs from the instruction amount_in argument")
        return base
    if input_transfer["decimals"] is None or output_transfer["decimals"] is None:
        base.update(decode_status="unknown", decode_reason="token decimals are not present in the matched transfer evidence")
        return base
    if input_transfer["amount_raw"] is None or output_transfer["amount_raw"] is None:
        base.update(decode_status="unknown", decode_reason="matched transfer is missing an exact raw token amount")
        return base
    base.update(
        decode_status="decoded",
        decode_reason="swap_base_input accounts and exact input/output transfer amounts matched; protocol fee remains unknown",
    )
    return base
