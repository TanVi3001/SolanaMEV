#!/usr/bin/env python3
"""Compare the epoch-1064 pilot with finalized blocks from Solana public RPC.

The independent side is derived directly from Solana JSON-RPC getBlock data.
It counts successful Raydium CPMM swap instructions, one observation per
instruction, and does not reuse the CAR reader or CPMM decoder.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
import os
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

PROGRAM_ID = "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C"
RPC_URLS = ["https://api.mainnet.solana.com", "https://api.mainnet-beta.solana.com"]
START_SLOT = 459_648_000
END_SLOT_EXCLUSIVE = 459_650_000
VARIANT_BY_DISCRIMINATOR = {
    hashlib.sha256(b"global:swap_base_input").digest()[:8]: "swap_base_input",
    hashlib.sha256(b"global:swap_base_output").digest()[:8]: "swap_base_output",
}
RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}
MAX_RECENT_BYTES = 82 * 1024 * 1024


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".part")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".part")
    with temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _csv_value(row.get(key)) for key in fieldnames})
    os.replace(temp, path)


def _csv_value(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return value


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def b58decode(value: str) -> bytes:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    lookup = {char: index for index, char in enumerate(alphabet)}
    number = 0
    for char in value:
        if char not in lookup:
            raise ValueError("invalid base58 data")
        number = number * 58 + lookup[char]
    raw = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    return b"\x00" * (len(value) - len(value.lstrip("1"))) + raw


def account_key_text(item: Any) -> str | None:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("pubkey")
    return None


def transaction_keys(message: dict[str, Any], meta: dict[str, Any]) -> list[str | None]:
    source = message.get("accountKeys") or message.get("staticAccountKeys") or []
    keys = [account_key_text(item) for item in source]
    loaded = meta.get("loadedAddresses") or {}
    keys.extend(account_key_text(item) for item in loaded.get("writable", []))
    keys.extend(account_key_text(item) for item in loaded.get("readonly", []))
    return keys


def resolve_program_id(instruction: dict[str, Any], keys: list[str | None]) -> str | None:
    program_id = instruction.get("programId")
    if isinstance(program_id, str):
        return program_id
    index = instruction.get("programIdIndex")
    if isinstance(index, int) and 0 <= index < len(keys):
        return keys[index]
    return None


def resolve_accounts(instruction: dict[str, Any], keys: list[str | None]) -> list[str | None]:
    accounts = instruction.get("accounts") or []
    result: list[str | None] = []
    for account in accounts:
        if isinstance(account, int) and 0 <= account < len(keys):
            result.append(keys[account])
        elif isinstance(account, str):
            result.append(account)
        else:
            result.append(None)
    return result


def extract_swap_rows(slot: int, block: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    counters: Counter[str] = Counter()
    unknown_discriminators: Counter[str] = Counter()
    transactions = block.get("transactions") or []
    for tx_index, entry in enumerate(transactions):
        transaction = entry.get("transaction") or {}
        message = transaction.get("message") or {}
        meta = entry.get("meta") or {}
        keys = transaction_keys(message, meta)
        signatures = transaction.get("signatures") or []
        signature = signatures[0] if signatures else None
        succeeded = meta.get("err") is None

        def observe(instruction: dict[str, Any], outer_index: int, inner_index: int | None) -> None:
            if resolve_program_id(instruction, keys) != PROGRAM_ID:
                return
            counters["cpmm_instructions_total"] += 1
            counters["cpmm_instructions_successful" if succeeded else "cpmm_instructions_failed"] += 1
            encoded = instruction.get("data")
            if not isinstance(encoded, str):
                counters["cpmm_instruction_missing_data"] += 1
                return
            try:
                raw_data = b58decode(encoded)
            except ValueError:
                counters["cpmm_instruction_invalid_base58"] += 1
                return
            variant = VARIANT_BY_DISCRIMINATOR.get(raw_data[:8])
            if variant is None:
                unknown_discriminators[raw_data[:8].hex() or "empty"] += 1
                return
            if not succeeded:
                counters[f"{variant}_failed"] += 1
            else:
                counters[f"{variant}_successful"] += 1
            accounts = resolve_accounts(instruction, keys)
            args: list[int | None] = [None, None]
            if len(raw_data) >= 24:
                args = [int.from_bytes(raw_data[8:16], "little"), int.from_bytes(raw_data[16:24], "little")]
            row = {
                "slot": slot,
                "tx_index": tx_index,
                "signature": signature,
                "outer_instruction_index": outer_index,
                "inner_instruction_index": inner_index,
                "instruction_level": "inner" if inner_index is not None else "outer",
                "variant": variant,
                "transaction_succeeded": succeeded,
                "payload_length": len(raw_data),
                "argument_1_raw": args[0],
                "argument_2_raw": args[1],
                "pool": accounts[3] if len(accounts) > 3 else None,
                "input_token_account": accounts[4] if len(accounts) > 4 else None,
                "output_token_account": accounts[5] if len(accounts) > 5 else None,
                "input_vault": accounts[6] if len(accounts) > 6 else None,
                "output_vault": accounts[7] if len(accounts) > 7 else None,
                "input_mint": accounts[10] if len(accounts) > 10 else None,
                "output_mint": accounts[11] if len(accounts) > 11 else None,
                "account_count": len(accounts),
                "raw_data_sha256": sha256(raw_data),
            }
            row["instruction_validity"] = (
                "expected_24_bytes" if len(raw_data) == 24 else
                "extended_payload_ge_24_bytes" if len(raw_data) > 24 else
                "short_payload"
            )
            rows.append(row)

        for outer_index, instruction in enumerate(message.get("instructions") or []):
            observe(instruction, outer_index, None)
        for group in meta.get("innerInstructions") or []:
            outer_index = group.get("index")
            if not isinstance(outer_index, int):
                counters["inner_groups_missing_parent_index"] += 1
                continue
            for inner_index, instruction in enumerate(group.get("instructions") or []):
                observe(instruction, outer_index, inner_index)

    summary = {
        "transaction_count": len(transactions),
        "transactions_missing_meta": sum(1 for entry in transactions if entry.get("meta") is None),
        "counters": dict(sorted(counters.items())),
        "unknown_cpmm_discriminators": dict(unknown_discriminators.most_common(20)),
    }
    return rows, summary


class RpcClient:
    def __init__(self, url: str, timeout: int, retries: int, interval: float, max_recent_bytes: int = MAX_RECENT_BYTES):
        self.url = url
        self.timeout = timeout
        self.retries = retries
        self.interval = interval
        self.max_recent_bytes = max_recent_bytes
        self.last_request_at = 0.0
        self.recent = deque()
        self.request_starts = deque()
        self.last_sizes: deque[int] = deque(maxlen=50)
        self.retry_count = 0
        self.cooldown_until = 0.0
        self._state_lock = threading.Lock()

    def _reserve_request(self, method_count: int = 1) -> list[float | int]:
        while True:
            with self._state_lock:
                now = time.monotonic()
                while self.recent and now - self.recent[0][0] >= 30:
                    self.recent.popleft()
                while self.request_starts and now - self.request_starts[0] >= 10:
                    self.request_starts.popleft()
                wait_seconds = max(0.0, self.interval - (now - self.last_request_at))
                wait_seconds = max(wait_seconds, self.cooldown_until - now)
                if len(self.request_starts) + method_count > 35 and self.request_starts:
                    wait_seconds = max(wait_seconds, 10 - (now - self.request_starts[0]) + 0.05)
                projected = sum(size for _, size in self.recent)
                default_estimate = method_count * 1_500_000
                expected_next = max(int(statistics.median(self.last_sizes)), default_estimate) if self.last_sizes else default_estimate
                if projected + expected_next > self.max_recent_bytes and self.recent:
                    wait_seconds = max(wait_seconds, 30 - (now - self.recent[0][0]) + 0.1)
                if not wait_seconds:
                    self.last_request_at = now
                    self.request_starts.extend([now] * method_count)
                    reservation: list[float | int] = [now, expected_next]
                    self.recent.append(reservation)
                    return reservation
            time.sleep(wait_seconds)

    def _record_response(self, reservation: list[float | int], size: int) -> None:
        with self._state_lock:
            reservation[1] = size
            self.last_sizes.append(size)

    def _record_retry(self, reservation: list[float | int], cooldown_seconds: float = 0.0) -> None:
        with self._state_lock:
            reservation[1] = 0
            self.retry_count += 1
            self.cooldown_until = max(self.cooldown_until, time.monotonic() + cooldown_seconds)

    def call(self, method: str, params: list[Any]) -> tuple[Any, bytes, str, int]:
        body = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            separators=(",", ":"),
        ).encode("utf-8")
        for attempt in range(self.retries + 1):
            reservation = self._reserve_request()
            request = urllib.request.Request(
                self.url,
                data=body,
                headers={"Content-Type": "application/json", "Accept-Encoding": "gzip", "User-Agent": "solanamev-public-rpc-comparator/1.0"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read()
                    content_encoding = (response.headers.get("Content-Encoding") or "identity").lower()
                decoded = gzip.decompress(raw) if content_encoding == "gzip" else raw
                payload = json.loads(decoded.decode("utf-8"))
                if payload.get("error") is not None:
                    error = payload["error"]
                    code = error.get("code") if isinstance(error, dict) else None
                    message = error.get("message") if isinstance(error, dict) else str(error)
                    delay = min(2 ** attempt, 60) if code == 429 else 0.0
                    self._record_retry(reservation, delay)
                    if code == 429 and attempt < self.retries:
                        time.sleep(delay)
                        continue
                    if code in {-32004, -32009, -32015}:
                        raise RuntimeError(f"non-retryable {method} RPC error {code}: {message}")
                    raise RuntimeError(f"{method} RPC error {code}: {message}")
                self._record_response(reservation, len(raw))
                return payload.get("result"), raw, content_encoding, len(decoded)
            except urllib.error.HTTPError as error:
                retry_after = error.headers.get("Retry-After")
                detail = error.read(1000).decode("utf-8", errors="replace")
                if error.code not in RETRYABLE_HTTP or attempt >= self.retries:
                    self._record_retry(reservation)
                    raise RuntimeError(f"HTTP {error.code} from {method}: {detail[:500]}") from None
                delay = float(retry_after) if retry_after and retry_after.isdigit() else min(2 ** attempt, 60)
                self._record_retry(reservation, delay if error.code == 429 else 0.0)
                time.sleep(delay)
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
                self._record_retry(reservation)
                if attempt >= self.retries:
                    raise RuntimeError(f"{method} failed after {attempt + 1} attempts: {error}") from None
                time.sleep(min(2 ** attempt, 60))
        raise RuntimeError(f"{method} exhausted retries")

    def call_batch(self, calls: list[tuple[int, str, list[Any]]]) -> tuple[dict[int, dict[str, Any]], bytes, str, int]:
        body = json.dumps(
            [{"jsonrpc": "2.0", "id": request_id, "method": method, "params": params} for request_id, method, params in calls],
            separators=(",", ":"),
        ).encode("utf-8")
        for attempt in range(self.retries + 1):
            reservation = self._reserve_request(method_count=len(calls))
            request = urllib.request.Request(
                self.url,
                data=body,
                headers={"Content-Type": "application/json", "Accept-Encoding": "gzip", "User-Agent": "solanamev-public-rpc-comparator/1.0"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read()
                    content_encoding = (response.headers.get("Content-Encoding") or "identity").lower()
                decoded = gzip.decompress(raw) if content_encoding == "gzip" else raw
                payload = json.loads(decoded.decode("utf-8"))
                if not isinstance(payload, list):
                    raise RuntimeError("JSON-RPC batch endpoint did not return a response array")
                results: dict[int, dict[str, Any]] = {}
                for item in payload:
                    if isinstance(item, dict) and isinstance(item.get("id"), int):
                        results[item["id"]] = item
                if set(results) != {request_id for request_id, _, _ in calls}:
                    raise RuntimeError("JSON-RPC batch response omitted or duplicated request IDs")
                rate_limited = any(
                    isinstance(item.get("error"), dict) and item["error"].get("code") == 429
                    for item in results.values()
                )
                if rate_limited:
                    delay = min(2 ** attempt, 60)
                    self._record_retry(reservation, delay)
                    if attempt < self.retries:
                        time.sleep(delay)
                        continue
                    raise RuntimeError("one or more getBlock calls in the JSON-RPC batch returned 429 after retries")
                self._record_response(reservation, len(raw))
                return results, raw, content_encoding, len(decoded)
            except urllib.error.HTTPError as error:
                retry_after = error.headers.get("Retry-After")
                detail = error.read(1000).decode("utf-8", errors="replace")
                if error.code not in RETRYABLE_HTTP or attempt >= self.retries:
                    self._record_retry(reservation)
                    raise RuntimeError(f"HTTP {error.code} from JSON-RPC batch: {detail[:500]}") from None
                delay = float(retry_after) if retry_after and retry_after.isdigit() else min(2 ** attempt, 60)
                self._record_retry(reservation, delay if error.code == 429 else 0.0)
                time.sleep(delay)
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
                self._record_retry(reservation)
                if attempt >= self.retries:
                    raise RuntimeError(f"JSON-RPC batch failed after {attempt + 1} attempts: {error}") from None
                time.sleep(min(2 ** attempt, 60))
        raise RuntimeError("JSON-RPC batch exhausted retries")


def save_rpc_body(output_path: Path, raw: bytes, content_encoding: str) -> tuple[str, str]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp = output_path.with_name(output_path.name + ".part")
    if content_encoding == "gzip":
        temp.write_bytes(raw)
        stored_format = "http_gzip_body"
    else:
        temp.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
        stored_format = "gzip_wrapped_identity_body"
    os.replace(temp, output_path)
    return sha256(raw), stored_format


def load_rpc_body(path: Path, record: dict[str, Any]) -> bytes:
    stored = path.read_bytes()
    stored_format = record.get("stored_format")
    if stored_format == "http_gzip_body":
        raw = stored
        decoded = gzip.decompress(raw)
    elif stored_format == "gzip_wrapped_identity_body":
        raw = gzip.decompress(stored)
        decoded = raw
    else:
        raise ValueError(f"unknown cached body format: {stored_format}")
    if sha256(raw) != record.get("response_body_sha256"):
        raise ValueError("cached RPC response checksum differs from checkpoint")
    return decoded


def load_checkpoint(path: Path, scope_hash: str) -> dict[int, dict[str, Any]]:
    result: dict[int, dict[str, Any]] = {}
    if not path.is_file():
        return result
    with path.open("r", encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("scope_sha256") == scope_hash and isinstance(row.get("slot"), int):
                result[row["slot"]] = row
    return result


def load_local_data(slots_path: Path, swaps_path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    import duckdb

    connection = duckdb.connect(database=":memory:")
    try:
        slots = connection.execute(
            """SELECT slot, block_status, block_time_unix, transaction_count,
                      raw_response_sha256, fetch_error
               FROM read_parquet(?) ORDER BY slot""",
            [str(slots_path)],
        ).fetchall()
        slot_rows = [
            {
                "slot": int(row[0]), "block_status": row[1], "block_time_unix": row[2],
                "transaction_count": row[3], "raw_response_sha256": row[4], "fetch_error": row[5],
            }
            for row in slots
        ]
        swap_rows = connection.execute(
            """SELECT signature, slot, tx_index, outer_instruction_index,
                      inner_instruction_index, instruction_level, instruction_name,
                      pool, input_token_account, output_token_account, input_vault,
                      output_vault, input_mint, output_mint, input_amount_raw, output_amount_raw
               FROM read_parquet(?)
               WHERE program_id = ? AND decode_status = 'decoded'
               ORDER BY slot, tx_index, outer_instruction_index, inner_instruction_index""",
            [str(swaps_path), PROGRAM_ID],
        ).fetchall()
        names = [column[0] for column in connection.description]
        decoded = [dict(zip(names, row)) for row in swap_rows]
        return slot_rows, decoded
    finally:
        connection.close()


def is_local_block_present(row: dict[str, Any]) -> bool:
    status = str(row.get("block_status") or "").strip().lower()
    if row.get("fetch_error"):
        return False
    return status not in {"skipped", "missing", "not_produced", "not_available", "fetch_error", "error"}


def row_key(row: dict[str, Any]) -> tuple[str, int, int | None] | None:
    signature = row.get("signature")
    outer = row.get("outer_instruction_index")
    inner = row.get("inner_instruction_index")
    if not signature or outer is None:
        return None
    try:
        return str(signature), int(outer), int(inner) if inner is not None else None
    except (TypeError, ValueError):
        return None


def local_in_window(rows: list[dict[str, Any]], start: int, end: int) -> list[dict[str, Any]]:
    return [row for row in rows if start <= int(row["slot"]) < end and row.get("instruction_name") == "swap_base_input"]


def compare_rows(local_rows: list[dict[str, Any]], rpc_rows: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    local_by_key: dict[tuple[str, int, int | None], list[dict[str, Any]]] = defaultdict(list)
    rpc_by_key: dict[tuple[str, int, int | None], list[dict[str, Any]]] = defaultdict(list)
    for row in local_rows:
        key = row_key(row)
        if key is not None:
            local_by_key[key].append(row)
    for row in rpc_rows:
        if row.get("variant") == "swap_base_input" and row.get("transaction_succeeded"):
            key = row_key(row)
            if key is not None:
                rpc_by_key[key].append(row)

    local_keys = set(local_by_key)
    rpc_keys = set(rpc_by_key)
    mismatches: list[dict[str, Any]] = []
    field_pairs = [
        ("pool", "pool"),
        ("input_token_account", "input_token_account"),
        ("output_token_account", "output_token_account"),
        ("input_vault", "input_vault"),
        ("output_vault", "output_vault"),
        ("input_mint", "input_mint"),
        ("output_mint", "output_mint"),
        ("input_amount_raw", "argument_1_raw"),
    ]
    compared_fields = Counter()
    compared_keys = 0
    field_mismatch_rows = 0
    for key in sorted(local_keys & rpc_keys):
        if len(local_by_key[key]) != 1 or len(rpc_by_key[key]) != 1:
            mismatches.append({"side": "duplicate_key", "signature": key[0], "outer_instruction_index": key[1], "inner_instruction_index": key[2], "note": "Join key is duplicated on at least one side."})
            continue
        local = local_by_key[key][0]
        rpc = rpc_by_key[key][0]
        compared_keys += 1
        bad_fields = []
        for local_field, rpc_field in field_pairs:
            a, b = local.get(local_field), rpc.get(rpc_field)
            if a is None or b is None:
                compared_fields[f"{local_field}:unavailable"] += 1
            elif str(a) == str(b):
                compared_fields[f"{local_field}:match"] += 1
            else:
                compared_fields[f"{local_field}:mismatch"] += 1
                bad_fields.append(local_field)
        if bad_fields:
            field_mismatch_rows += 1
            mismatches.append({
                "side": "field_mismatch", "signature": key[0],
                "outer_instruction_index": key[1], "inner_instruction_index": key[2],
                "mismatched_fields": bad_fields,
                "local": local, "public_rpc": rpc,
                "note": "Inspect index semantics and instruction/account decoding before treating the row as equivalent.",
            })
    for key in sorted(local_keys - rpc_keys):
        mismatches.append({"side": "local_only", "signature": key[0], "outer_instruction_index": key[1], "inner_instruction_index": key[2], "local": local_by_key[key][0], "public_rpc": None, "note": "Decoded local swap instruction key not found in successful public-RPC swap_base_input rows."})
    for key in sorted(rpc_keys - local_keys):
        mismatches.append({"side": "public_rpc_only", "signature": key[0], "outer_instruction_index": key[1], "inner_instruction_index": key[2], "local": None, "public_rpc": rpc_by_key[key][0], "note": "Successful public-RPC swap_base_input key is not in the local transfer-reconciled decoded set."})
    local_duplicates = sum(len(rows) - 1 for rows in local_by_key.values() if len(rows) > 1)
    rpc_duplicates = sum(len(rows) - 1 for rows in rpc_by_key.values() if len(rows) > 1)
    summary = {
        "local_decoded_swap_base_input_rows": len(local_rows),
        "local_unique_keys": len(local_keys),
        "local_duplicate_rows": local_duplicates,
        "public_rpc_successful_swap_base_input_rows": sum(len(rows) for rows in rpc_by_key.values()),
        "public_rpc_unique_keys": len(rpc_keys),
        "public_rpc_duplicate_rows": rpc_duplicates,
        "exact_key_overlap": len(local_keys & rpc_keys),
        "exact_key_agreement_pct_of_local": round(100 * len(local_keys & rpc_keys) / len(local_keys), 6) if local_keys else None,
        "exact_key_agreement_pct_of_rpc_input": round(100 * len(local_keys & rpc_keys) / len(rpc_keys), 6) if rpc_keys else None,
        "rows_compared_one_to_one": compared_keys,
        "rows_with_field_mismatch": field_mismatch_rows,
        "field_comparison_counts": dict(sorted(compared_fields.items())),
        "local_only_keys": len(local_keys - rpc_keys),
        "public_rpc_only_keys": len(rpc_keys - local_keys),
    }
    return summary, mismatches


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-slots", type=Path, required=True)
    parser.add_argument("--local-swaps", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--start-slot", type=int, default=START_SLOT)
    parser.add_argument("--end-slot-exclusive", type=int, default=END_SLOT_EXCLUSIVE)
    parser.add_argument("--rpc-url", action="append", help="May be repeated to use more than one free public RPC host.")
    parser.add_argument("--interval-seconds", type=float, default=0.0)
    parser.add_argument("--workers", type=int, default=2, help="Maximum simultaneous endpoint batches; at most one batch per endpoint is in flight.")
    parser.add_argument("--timeout-seconds", type=int, default=90)
    parser.add_argument("--retries", type=int, default=6)
    parser.add_argument("--max-blocks", type=int, help="Optional operational cap; leaves a resumable partial checkpoint.")
    args = parser.parse_args()
    if args.end_slot_exclusive <= args.start_slot:
        parser.error("--end-slot-exclusive must be greater than --start-slot")
    if args.workers < 1 or args.workers > 12:
        parser.error("--workers must be in the range 1..12")
    if not args.local_slots.is_file() or not args.local_swaps.is_file():
        parser.error("both local Parquet inputs must exist")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = args.output_dir / "rpc_batches"
    batch_size = 4
    rpc_urls = args.rpc_url or list(RPC_URLS)
    endpoint_byte_budget = MAX_RECENT_BYTES // max(1, len(rpc_urls))
    clients = {
        url: RpcClient(url, args.timeout_seconds, args.retries, args.interval_seconds, endpoint_byte_budget)
        for url in rpc_urls
    }
    client = clients[rpc_urls[0]]
    checkpoint_path = args.output_dir / "checkpoint.jsonl"
    inventory_path = args.output_dir / "block_inventory.json"
    config = {
        "rpc_urls": rpc_urls,
        "commitment": "finalized",
        "encoding": "json",
        "transaction_details": "full",
        "rewards": False,
        "max_supported_transaction_version": 1,
        "start_slot": args.start_slot,
        "end_slot_exclusive": args.end_slot_exclusive,
        "program_id": PROGRAM_ID,
        "batch_size": batch_size,
        "swap_discriminators": {name: disc.hex() for disc, name in VARIANT_BY_DISCRIMINATOR.items()},
    }
    scope_hash = sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode())
    local_slot_rows, all_local_swaps = load_local_data(args.local_slots, args.local_swaps)
    window_slots = [row for row in local_slot_rows if args.start_slot <= row["slot"] < args.end_slot_exclusive]
    local_present_rows = [row for row in window_slots if is_local_block_present(row)]
    local_present_slots = {row["slot"] for row in local_present_rows}
    local_swaps = local_in_window(all_local_swaps, args.start_slot, args.end_slot_exclusive)

    print(f"Fetching finalized block-slot inventory [{args.start_slot}, {args.end_slot_exclusive}) from {rpc_urls[0]}", flush=True)
    inventory, inventory_body, inventory_encoding, inventory_decoded_bytes = client.call(
        "getBlocks", [args.start_slot, args.end_slot_exclusive - 1, {"commitment": "finalized"}],
    )
    if not isinstance(inventory, list):
        raise RuntimeError("getBlocks did not return a slot list")
    rpc_slots = sorted({int(slot) for slot in inventory})
    inventory_body_sha = sha256(inventory_body)
    inventory_path.write_text(json.dumps({
        "fetched_at_utc": utc_now(), "rpc_url": rpc_urls[0], "commitment": "finalized",
        "start_slot": args.start_slot, "end_slot_exclusive": args.end_slot_exclusive,
        "slot_count": len(rpc_slots), "slots_sha256": sha256("\n".join(map(str, rpc_slots)).encode()),
        "response_body_sha256": inventory_body_sha, "response_body_bytes": len(inventory_body),
        "decoded_response_bytes": inventory_decoded_bytes, "content_encoding": inventory_encoding,
        "slots": rpc_slots,
    }, indent=2) + "\n", encoding="utf-8")
    rpc_slot_set = set(rpc_slots)
    missing_from_rpc = sorted(local_present_slots - rpc_slot_set)
    extra_from_rpc = sorted(rpc_slot_set - local_present_slots)
    print(f"Slot inventory: RPC={len(rpc_slots)} local-present={len(local_present_slots)}; missing={len(missing_from_rpc)} extra={len(extra_from_rpc)}", flush=True)
    checkpoint = load_checkpoint(checkpoint_path, scope_hash)
    slots_to_scan = rpc_slots
    if args.max_blocks is not None:
        if args.max_blocks < 1:
            parser.error("--max-blocks must be positive")
        slots_to_scan = slots_to_scan[:args.max_blocks]
    rpc_rows: list[dict[str, Any]] = []
    per_slot_rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    processed = 0

    def accept_block(slot: int, block: Any, record: dict[str, Any] | None, error: str | None = None) -> None:
        nonlocal processed
        if error is not None:
            failures.append({"slot": slot, "error": error})
            processed += 1
            return
        if not isinstance(block, dict):
            failures.append({"slot": slot, "error": "getBlock returned null for a slot listed by getBlocks"})
            per_slot_rows.append({"slot": slot, "status": "null_block", "transaction_count": 0, "successful_swap_base_input": 0, "successful_swap_base_output": 0})
            processed += 1
            return
        swaps, extraction = extract_swap_rows(slot, block)
        rpc_rows.extend(swaps)
        local = next((row for row in local_present_rows if row["slot"] == slot), None)
        tx_count_match = local is not None and local.get("transaction_count") == extraction["transaction_count"]
        block_time_match = local is not None and local.get("block_time_unix") == block.get("blockTime")
        slot_summary = {
            "slot": slot, "status": "ok", "blockhash": block.get("blockhash"),
            "block_time_unix": block.get("blockTime"), "parent_slot": block.get("parentSlot"),
            "transaction_count": extraction["transaction_count"],
            "local_transaction_count": local.get("transaction_count") if local else None,
            "transaction_count_match": tx_count_match,
            "block_time_match": block_time_match,
            "successful_swap_base_input": extraction["counters"].get("swap_base_input_successful", 0),
            "successful_swap_base_output": extraction["counters"].get("swap_base_output_successful", 0),
            "failed_swap_base_input": extraction["counters"].get("swap_base_input_failed", 0),
            "failed_swap_base_output": extraction["counters"].get("swap_base_output_failed", 0),
            "cpmm_instruction_total": extraction["counters"].get("cpmm_instructions_total", 0),
            "cpmm_successful_instructions": extraction["counters"].get("cpmm_instructions_successful", 0),
            "cpmm_failed_instructions": extraction["counters"].get("cpmm_instructions_failed", 0),
            "unknown_cpmm_discriminators": extraction["unknown_cpmm_discriminators"],
            "transactions_missing_meta": extraction["transactions_missing_meta"],
            "response_body_sha256": record.get("response_body_sha256") if record else None,
            "response_body_bytes": record.get("response_body_bytes") if record else None,
        }
        per_slot_rows.append(slot_summary)
        processed += 1

    def response_items(payload: Any) -> dict[int, dict[str, Any]]:
        if not isinstance(payload, list):
            raise ValueError("cached JSON-RPC response is not a batch array")
        return {int(item["id"]): item for item in payload if isinstance(item, dict) and isinstance(item.get("id"), int)}

    def accept_cached_batch(batch: list[int]) -> bool:
        records = [checkpoint.get(slot) for slot in batch]
        if not all(record and record.get("status") == "ok" for record in records):
            return False
        paths = {record.get("response_file") for record in records if record}
        hashes = {record.get("response_body_sha256") for record in records if record}
        if len(paths) != 1 or len(hashes) != 1 or None in paths:
            return False
        path = Path(next(iter(paths)))
        if not path.is_file():
            return False
        try:
            decoded = load_rpc_body(path, records[0] or {})
            items = response_items(json.loads(decoded.decode("utf-8")))
            if any(slot not in items or items[slot].get("error") or not isinstance(items[slot].get("result"), dict) for slot in batch):
                return False
        except Exception:
            return False
        for slot, record in zip(batch, records):
            accept_block(slot, items[slot]["result"], record)
        return True

    slot_batches = [slots_to_scan[i:i + batch_size] for i in range(0, len(slots_to_scan), batch_size)]
    pending_batches: list[list[int]] = []
    for batch in slot_batches:
        if not accept_cached_batch(batch):
            pending_batches.append(batch)
    cached_count = len(slots_to_scan) - sum(len(batch) for batch in pending_batches)

    def fetch_batch(url: str, batch: list[int]) -> tuple[dict[int, dict[str, Any]], bytes, str, int]:
        calls = [
            (slot, "getBlock", [slot, {
                "commitment": "finalized", "encoding": "json",
                "transactionDetails": "full", "rewards": False,
                "maxSupportedTransactionVersion": 1,
            }])
            for slot in batch
        ]
        return clients[url].call_batch(calls)

    active_urls = rpc_urls[:min(args.workers, len(rpc_urls))]
    if pending_batches:
        with ThreadPoolExecutor(max_workers=len(active_urls)) as executor:
            for wave_start in range(0, len(pending_batches), len(active_urls)):
                wave = pending_batches[wave_start:wave_start + len(active_urls)]
                future_to_info = {
                    executor.submit(fetch_batch, active_urls[index], batch): (active_urls[index], batch)
                    for index, batch in enumerate(wave)
                }
                for future in as_completed(future_to_info):
                    url, batch = future_to_info[future]
                    try:
                        items, raw_body, content_encoding, decoded_size = future.result()
                    except Exception as error:
                        message = str(error)
                        for slot in batch:
                            record = {"scope_sha256": scope_hash, "slot": slot, "status": "error", "rpc_url": url, "fetched_at_utc": utc_now(), "error": message}
                            append_jsonl(checkpoint_path, record)
                            checkpoint[slot] = record
                            accept_block(slot, None, record, message)
                        continue

                    response_path = raw_dir / f"batch-{batch[0]:012d}-{batch[-1]:012d}.response.gz"
                    response_hash, stored_format = save_rpc_body(response_path, raw_body, content_encoding)
                    for slot in batch:
                        item = items.get(slot)
                        rpc_error = item.get("error") if isinstance(item, dict) else {"message": "batch response omitted this slot ID"}
                        if rpc_error is not None:
                            message = json.dumps(rpc_error, ensure_ascii=False, sort_keys=True)
                            record = {
                                "scope_sha256": scope_hash, "slot": slot, "status": "error", "rpc_url": url,
                                "batch_slots": batch, "response_item_id": slot,
                                "fetched_at_utc": utc_now(), "response_body_sha256": response_hash,
                                "response_body_bytes": len(raw_body), "decoded_response_bytes": decoded_size,
                                "content_encoding": content_encoding, "stored_format": stored_format,
                                "response_file": str(response_path), "error": message,
                            }
                            append_jsonl(checkpoint_path, record)
                            checkpoint[slot] = record
                            accept_block(slot, None, record, message)
                            continue
                        block = item.get("result")
                        record = {
                            "scope_sha256": scope_hash, "slot": slot,
                            "status": "ok" if isinstance(block, dict) else "null_block", "rpc_url": url,
                            "batch_slots": batch, "response_item_id": slot,
                            "fetched_at_utc": utc_now(), "response_body_sha256": response_hash,
                            "response_body_bytes": len(raw_body), "decoded_response_bytes": decoded_size,
                            "content_encoding": content_encoding, "stored_format": stored_format,
                            "response_file": str(response_path),
                            "blockhash": block.get("blockhash") if isinstance(block, dict) else None,
                            "parent_slot": block.get("parentSlot") if isinstance(block, dict) else None,
                            "block_time_unix": block.get("blockTime") if isinstance(block, dict) else None,
                            "transaction_count": len(block.get("transactions") or []) if isinstance(block, dict) else 0,
                        }
                        append_jsonl(checkpoint_path, record)
                        checkpoint[slot] = record
                        accept_block(slot, block, record)
                    if processed % 25 < len(batch) or processed == len(slots_to_scan):
                        retry_count = sum(rpc_client.retry_count for rpc_client in clients.values())
                        print(f"Progress {processed}/{len(slots_to_scan)} slots; cached={cached_count}; parsed swap instructions={len(rpc_rows)}; retries={retry_count}", flush=True)

    per_slot_rows.sort(key=lambda row: row["slot"])

    completed = {row["slot"] for row in per_slot_rows if row.get("status") == "ok"}
    unresolved = sorted(rpc_slot_set - completed)
    successful_swap_rows = [row for row in rpc_rows if row.get("transaction_succeeded")]
    input_rows = [row for row in rpc_rows if row.get("variant") == "swap_base_input" and row.get("transaction_succeeded")]
    output_rows = [row for row in rpc_rows if row.get("variant") == "swap_base_output" and row.get("transaction_succeeded")]
    local_vs_rpc, mismatches = compare_rows(local_swaps, rpc_rows)
    tx_count_mismatches = [row for row in per_slot_rows if row.get("status") == "ok" and not row.get("transaction_count_match")]
    block_time_mismatches = [row for row in per_slot_rows if row.get("status") == "ok" and not row.get("block_time_match")]

    candidate_fields = [
        "slot", "tx_index", "signature", "outer_instruction_index", "inner_instruction_index",
        "instruction_level", "variant", "transaction_succeeded", "payload_length",
        "instruction_validity", "argument_1_raw", "argument_2_raw", "pool",
        "input_token_account", "output_token_account", "input_vault", "output_vault",
        "input_mint", "output_mint", "account_count", "raw_data_sha256",
    ]
    write_csv(args.output_dir / "rpc_swap_instructions.csv", rpc_rows, candidate_fields)
    write_csv(args.output_dir / "slot_comparison.csv", per_slot_rows, list(per_slot_rows[0]) if per_slot_rows else ["slot", "status"])
    write_csv(args.output_dir / "mismatches.csv", mismatches, [
        "side", "signature", "outer_instruction_index", "inner_instruction_index",
        "mismatched_fields", "local", "public_rpc", "note",
    ])
    unique_response_files: dict[str, int] = {}
    for row in checkpoint.values():
        if row.get("scope_sha256") == scope_hash and row.get("status") == "ok" and row.get("response_file"):
            unique_response_files[str(row["response_file"])] = int(row.get("response_body_bytes") or 0)
    fetched_bytes = sum(unique_response_files.values())
    total_retries = sum(rpc_client.retry_count for rpc_client in clients.values())
    complete = (
        len(completed) == len(rpc_slots)
        and not unresolved
        and not missing_from_rpc
        and not extra_from_rpc
        and not tx_count_mismatches
        and not block_time_mismatches
        and all(row.get("transactions_missing_meta", 0) == 0 for row in per_slot_rows)
    )
    report = {
        "schema_version": "1.0.0",
        "run_completed_at_utc": utc_now(),
        "status": "complete" if complete else "partial_or_mismatch",
        "source": {
            "name": "Solana Labs shared public mainnet JSON-RPC",
            "endpoints": rpc_urls,
            "method": "getBlock",
            "transport": "JSON-RPC batch requests, up to four getBlock calls per batch",
            "batch_size": batch_size,
            "commitment": "finalized",
            "encoding": "json",
            "transaction_details": "full",
            "cache_policy": "Exact HTTP response bodies are stored compressed and verified against checkpoint SHA-256 before reuse.",
        },
        "scope": {
            "cluster": "mainnet",
            "start_slot_inclusive": args.start_slot,
            "end_slot_exclusive": args.end_slot_exclusive,
            "requested_slot_count": args.end_slot_exclusive - args.start_slot,
            "program_id": PROGRAM_ID,
            "counting_unit": "one successful top-level or CPI instruction per recognized Raydium CPMM swap discriminator; multiple swaps in one transaction count as multiple rows",
            "recognized_variants": {name: disc.hex() for disc, name in VARIANT_BY_DISCRIMINATOR.items()},
        },
        "slot_coverage": {
            "local_parquet_rows": len(window_slots),
            "local_present_blocks": len(local_present_slots),
            "public_rpc_getBlocks_count": len(rpc_slots),
            "public_rpc_blocks_fetched": len(completed),
            "public_rpc_blocks_unresolved": len(unresolved),
            "missing_from_public_rpc": missing_from_rpc,
            "extra_from_public_rpc": extra_from_rpc,
            "transaction_count_mismatch_blocks": len(tx_count_mismatches),
            "block_time_mismatch_blocks": len(block_time_mismatches),
            "rpc_slots_sha256": sha256("\n".join(map(str, rpc_slots)).encode()),
            "getBlocks_response_body_sha256": inventory_body_sha,
        },
        "counts": {
            "public_rpc_successful_recognized_swap_instructions": len(successful_swap_rows),
            "public_rpc_successful_swap_base_input": len(input_rows),
            "public_rpc_successful_swap_base_output": len(output_rows),
            "public_rpc_failed_recognized_swap_instructions": sum(1 for row in rpc_rows if not row.get("transaction_succeeded")),
            "public_rpc_swap_input_extended_payloads": sum(1 for row in input_rows if row.get("instruction_validity") == "extended_payload_ge_24_bytes"),
            "public_rpc_swap_input_invalid_payloads": sum(1 for row in input_rows if row.get("instruction_validity") != "expected_24_bytes"),
            "local_vs_public_rpc_swap_base_input": local_vs_rpc,
        },
        "replay_quality": {
            "rpc_request_retry_count": total_retries,
            "rpc_response_body_bytes_total": fetched_bytes,
            "unique_cached_batch_response_files": len(unique_response_files),
            "checkpoint_records_for_scope": sum(1 for row in checkpoint.values() if row.get("scope_sha256") == scope_hash),
            "unresolved_slot_errors": failures,
            "tx_index_note": "tx_index is recorded from the getBlock transaction array order; exact row matching uses signature plus outer and inner instruction indices.",
        },
        "limitations": [
            "This is an independent RPC acquisition path and an independent instruction-level parser, not a second curated DEX indexer.",
            "Dune dex_solana.trades is a curated trade table. This comparator recognizes Raydium CPMM swap_base_input and swap_base_output instructions; any unsupported Dune model behavior or future instruction variant is reported rather than assumed equivalent.",
            "The comparison validates instruction keys, pool/token accounts, mints, and the base-input amount argument. It does not independently reconstruct token transfer output amounts or Dune USD valuation.",
            "The shared public endpoints are rate-limited and have no service-level guarantee; JSON-RPC batch requests are capped at four getBlock calls and checkpointed for safe continuation after throttling or interruption.",
        ],
        "artifacts": {
            "block_inventory": str(inventory_path),
            "checkpoint": str(checkpoint_path),
            "raw_responses_dir": str(raw_dir),
            "swap_rows_csv": str(args.output_dir / "rpc_swap_instructions.csv"),
            "slot_comparison_csv": str(args.output_dir / "slot_comparison.csv"),
            "mismatches_csv": str(args.output_dir / "mismatches.csv"),
        },
    }
    write_json(args.output_dir / "comparison.json", report)
    print(json.dumps({
        "status": report["status"],
        "slots": report["slot_coverage"],
        "counts": report["counts"],
        "retries": total_retries,
        "mismatches_rows": len(mismatches),
        "output_dir": str(args.output_dir),
    }, indent=2, ensure_ascii=False), flush=True)
    return 0 if complete else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted. Successful slot responses are checkpointed; rerun the same command to resume.", file=sys.stderr)
        raise SystemExit(130)
