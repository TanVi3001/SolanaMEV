#!/usr/bin/env python3
"""Read a reproducible Old Faithful CAR slot window into typed Parquet tables."""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from car_reader import (
    append_checkpoint,
    choose_port,
    download_faithful_cli,
    epoch_rpc_config,
    http_bytes,
    load_checkpoint,
    load_raw_response,
    load_source_slots,
    rpc_request,
    save_raw_response,
    sha256_bytes,
    sha256_file,
    start_faithful_rpc,
    verify_remote_car,
)
from decoders import decode_candidate, instruction_parts
from schemas import SCHEMA_VERSION, arrow_schemas

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = PROJECT_ROOT / "programs" / "registry.json"
PARSER_VERSION = "solmev-run-pilot/1.1.0"
VOTE_PROGRAM_ID = "Vote111111111111111111111111111111111111111"
JITO_TIP_ACCOUNTS = frozenset({
    "96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5",
    "HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe",
    "Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY",
    "ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49",
    "DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh",
    "ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt",
    "DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL",
    "3AVi9Tg9Uo68tJfuvoKvqKNWKkC5wPdSSdeBnizKZ6jT",
})
TIER_B_ROW_FIELDS = (
    "cluster_id",
    "sampling_probability",
    "epoch_inclusion_probability",
    "cluster_inclusion_probability",
    "cohort_id",
    "is_buffer",
)


def tier_b_row_metadata(
    metadata: dict[str, Any] | None, *, epoch: int, start: int, end: int,
) -> dict[str, Any]:
    """Validate range-level Tier-B provenance and return row-level columns."""
    if metadata is None:
        return {name: None for name in TIER_B_ROW_FIELDS}
    if int(metadata.get("epoch", -1)) != epoch:
        raise ValueError("Tier-B metadata epoch does not match the range config")
    if int(metadata.get("window_start_slot", -1)) != start or int(metadata.get("window_end_slot_exclusive", -1)) != end:
        raise ValueError("Tier-B metadata slot boundaries do not match the range config")
    if int(metadata.get("cluster_size_slots", -1)) != end - start:
        raise ValueError("Tier-B range length does not match cluster_size_slots")
    cohort_id = metadata.get("cohort_id")
    if cohort_id not in {"tier-b-sampled", "tier-b-boundary-buffer"}:
        raise ValueError(f"unsupported Tier-B cohort_id: {cohort_id!r}")
    is_buffer = metadata.get("is_buffer")
    if not isinstance(is_buffer, bool) or is_buffer != (cohort_id == "tier-b-boundary-buffer"):
        raise ValueError("Tier-B is_buffer does not agree with cohort_id")
    cluster_id = metadata.get("cluster_id")
    if not isinstance(cluster_id, str) or not cluster_id:
        raise ValueError("Tier-B cluster_id is required")
    p_sample = metadata.get("sampling_probability")
    p_epoch = metadata.get("epoch_inclusion_probability")
    p_cluster = metadata.get("cluster_inclusion_probability")
    if is_buffer:
        if any(value is not None for value in (p_sample, p_epoch, p_cluster)):
            raise ValueError("boundary buffers must not carry sample inclusion probabilities")
    else:
        values = (p_sample, p_epoch, p_cluster)
        if any(not isinstance(value, (int, float)) or not 0 < float(value) <= 1 for value in values):
            raise ValueError("sample windows require valid two-stage inclusion probabilities")
        if abs(float(p_sample) - float(p_epoch) * float(p_cluster)) > 1e-12:
            raise ValueError("overall sampling probability does not equal the two-stage product")
    return {
        "cluster_id": cluster_id,
        "sampling_probability": p_sample,
        "epoch_inclusion_probability": p_epoch,
        "cluster_inclusion_probability": p_cluster,
        "cohort_id": cohort_id,
        "is_buffer": is_buffer,
    }


def manifest_relpath(path: Path, data_root: Path) -> str:
    resolved = path.resolve()
    for root in (PROJECT_ROOT.resolve(), data_root.resolve()):
        try:
            return resolved.relative_to(root).as_posix()
        except ValueError:
            continue
    return resolved.as_posix()


def json_text(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def account_key_text(item: Any) -> str | None:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("pubkey")
    return None


def transaction_account_keys(message: dict[str, Any], meta: dict[str, Any]) -> list[str | None]:
    source = message.get("accountKeys") or message.get("staticAccountKeys") or []
    keys = [account_key_text(item) for item in source]
    loaded = meta.get("loadedAddresses") or {}
    keys.extend(account_key_text(item) for item in loaded.get("writable", []))
    keys.extend(account_key_text(item) for item in loaded.get("readonly", []))
    return keys


def normalize_instruction_rows(
    *, instructions: list[dict[str, Any]], keys: list[str | None], level: str,
    slot: int, tx_index: int, signature: str | None, epoch: int,
    outer_index: int | None, raw_path: str, raw_sha: str,
) -> list[dict[str, Any]]:
    normalized = []
    for inner_index, raw_instruction in enumerate(instructions):
        parts = instruction_parts(raw_instruction, [key or "" for key in keys])
        normalized.append(parts)
        normalized[-1].update(
            instruction_level=level,
            outer_instruction_index=outer_index if level == "inner" else inner_index,
            inner_instruction_index=inner_index if level == "inner" else None,
            raw_instruction=raw_instruction,
        )
    return normalized


class ParquetSink:
    def __init__(self, path: Path, schema: pa.Schema, row_group_rows: int = 50000):
        self.path = path
        self.schema = schema
        self.row_group_rows = row_group_rows
        self.buffer: list[dict[str, Any]] = []
        self.writer = pq.ParquetWriter(path, schema, compression="zstd", compression_level=6)
        self.rows_written = 0

    def add(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        self.buffer.extend(rows)
        if len(self.buffer) >= self.row_group_rows:
            self.flush()

    def flush(self) -> None:
        if not self.buffer:
            return
        table = pa.Table.from_pylist(self.buffer, schema=self.schema)
        self.writer.write_table(table, row_group_size=self.row_group_rows)
        self.rows_written += len(self.buffer)
        self.buffer.clear()

    def close(self) -> None:
        self.flush()
        self.writer.close()


def make_error(epoch: int, slot: int, tx_index: int | None, signature: str | None,
               stage: str, code: str, detail: str, raw_path: str | None) -> dict[str, Any]:
    return {
        "epoch": epoch, "slot": slot, "tx_index": tx_index, "signature": signature,
        "stage": stage, "error_code": code, "detail": detail[:2000], "raw_block_path": raw_path,
    }


def fetch_block_with_retries(
    rpc_url: str, slot: int, request_timeout: int, max_version: int,
    attempts: int, retry_base_seconds: float,
) -> tuple[bytes | None, str | None]:
    log = logging.getLogger("solana-car-pilot")
    for attempt in range(attempts):
        try:
            payload, raw = rpc_request(
                rpc_url,
                "getBlock",
                [slot, {
                    "encoding": "json",
                    "transactionDetails": "full",
                    # Opt-in (RQ2 extension, 2026-12-13): block rewards carry the leader's fee reward.
                    "rewards": os.environ.get("SOLMEV_CAPTURE_LEADER") == "1",
                    "maxSupportedTransactionVersion": max_version,
                }],
                timeout=request_timeout,
            )
            result = payload.get("result")
            if not isinstance(result, dict):
                raise ValueError("getBlock returned no complete block result")
            if "slot" in result and int(result["slot"]) != slot:
                raise ValueError("getBlock returned a result carrying a different slot")
            return raw, None
        except Exception as error:
            detail = f"{type(error).__name__}: {error}"
            if attempt + 1 < attempts:
                delay = retry_base_seconds * (2**attempt)
                log.warning("slot=%d request attempt %d/%d failed: %s; retrying in %.1fs", slot, attempt + 1, attempts, detail, delay)
                time.sleep(delay)
            else:
                return None, detail
    return None, "request attempts exhausted without a response"


def decode_block(
    *, result: dict[str, Any], epoch: int, slot: int, raw_path: str, raw_sha: str,
    car_cid: str, registry_by_id: dict[str, dict[str, Any]],
    seen_signatures: set[str], compact_dex_mode: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    transactions = result.get("transactions")
    if not isinstance(transactions, list):
        transactions = []
    block_time = result.get("blockTime")
    tx_rows: list[dict[str, Any]] = []
    instruction_rows: list[dict[str, Any]] = []
    swap_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    succeeded = failed = 0

    for tx_index, entry in enumerate(transactions):
        transaction = entry.get("transaction") or {}
        message = transaction.get("message") or {}
        meta = entry.get("meta") or {}
        keys = transaction_account_keys(message, meta)
        signatures = transaction.get("signatures") or []
        signature = signatures[0] if signatures else None
        if not signature:
            errors.append(make_error(epoch, slot, tx_index, None, "transaction", "missing_signature", "full-block transaction has no first signature", raw_path))
        elif signature in seen_signatures:
            errors.append(make_error(epoch, slot, tx_index, signature, "quality", "duplicate_signature", "signature already appeared in this pilot window", raw_path))
        else:
            seen_signatures.add(signature)

        tx_status = "unknown" if not isinstance(entry.get("meta"), dict) else ("success" if meta.get("err") is None else "failed")
        succeeded += tx_status == "success"
        failed += tx_status == "failed"
        outer = message.get("instructions") or []
        groups = meta.get("innerInstructions") or []

        if compact_dex_mode:
            pre_tb = meta.get("preTokenBalances")
            post_tb = meta.get("postTokenBalances")
            has_token_balances = bool(pre_tb) or bool(post_tb)
            has_jito_tip = any(k in JITO_TIP_ACCOUNTS for k in keys if k)
            has_registry_key = any(k in registry_by_id for k in keys if k)
            if not (has_token_balances or has_jito_tip or has_registry_key):
                continue

        normalized_outer = normalize_instruction_rows(
            instructions=outer, keys=keys, level="outer", slot=slot, tx_index=tx_index,
            signature=signature, epoch=epoch, outer_index=None, raw_path=raw_path, raw_sha=raw_sha,
        )
        normalized_groups: dict[int, list[dict[str, Any]]] = {}
        for group in groups:
            outer_index = group.get("index")
            if not isinstance(outer_index, int):
                errors.append(make_error(epoch, slot, tx_index, signature, "instruction", "missing_outer_index", "inner instruction group has no outer instruction index", raw_path))
                continue
            normalized_groups[outer_index] = normalize_instruction_rows(
                instructions=group.get("instructions") or [], keys=keys, level="inner", slot=slot,
                tx_index=tx_index, signature=signature, epoch=epoch, outer_index=outer_index,
                raw_path=raw_path, raw_sha=raw_sha,
            )

        all_program_ids = []
        tx_swap_start = len(swap_rows)
        for outer_ix_index, outer_ix in enumerate(normalized_outer):
            outer_ix["outer_instruction_index"] = outer_ix_index
            group = normalized_groups.get(outer_ix_index, [])
            for current in [outer_ix, *group]:
                pid = current.get("program_id")
                if pid:
                    all_program_ids.append(pid)
                else:
                    errors.append(make_error(epoch, slot, tx_index, signature, "instruction", "missing_program_id", "could not resolve instruction program ID", raw_path))
                if not compact_dex_mode:
                    instruction_rows.append({
                        "epoch": epoch, "slot": slot, "tx_index": tx_index, "signature": signature,
                        "instruction_level": current["instruction_level"],
                        "outer_instruction_index": current["outer_instruction_index"],
                        "inner_instruction_index": current["inner_instruction_index"],
                        "stack_height": current.get("stack_height"), "program_id": pid,
                        "accounts_json": json_text(current.get("accounts")),
                        "data_base58": current.get("data"),
                        "parsed_json": json_text(current.get("parsed")),
                        "raw_block_path": raw_path, "raw_response_sha256": raw_sha,
                    })

            for ix_position, current in enumerate(group):
                program = registry_by_id.get(current.get("program_id"))
                if not program or program.get("role") not in {"pool_venue", "launchpad_curve"}:
                    continue
                swap = decode_candidate(
                    instruction=current,
                    following=group[ix_position + 1 :],
                    program=program,
                    tx_context={
                        "fee_payer": keys[0] if keys else None,
                        "fee_lamports": meta.get("fee"),
                        "transaction_succeeded": tx_status == "success",
                    },
                )
                swap_rows.append({
                    "epoch": epoch, "slot": slot, "tx_index": tx_index, "signature": signature,
                    "instruction_level": current["instruction_level"],
                    "outer_instruction_index": current["outer_instruction_index"],
                    "inner_instruction_index": current["inner_instruction_index"],
                    **swap,
                    "raw_block_path": raw_path, "raw_response_sha256": raw_sha,
                })

        for outer_ix_index, outer_ix in enumerate(normalized_outer):
            program = registry_by_id.get(outer_ix.get("program_id"))
            if not program or program.get("role") not in {"pool_venue", "launchpad_curve"}:
                continue
            swap = decode_candidate(
                instruction=outer_ix,
                following=normalized_groups.get(outer_ix_index, []),
                program=program,
                tx_context={
                    "fee_payer": keys[0] if keys else None,
                    "fee_lamports": meta.get("fee"),
                    "transaction_succeeded": tx_status == "success",
                },
            )
            swap_rows.append({
                "epoch": epoch, "slot": slot, "tx_index": tx_index, "signature": signature,
                "instruction_level": outer_ix["instruction_level"],
                "outer_instruction_index": outer_ix["outer_instruction_index"],
                "inner_instruction_index": None,
                **swap,
                "raw_block_path": raw_path, "raw_response_sha256": raw_sha,
            })

        if not isinstance(entry.get("meta"), dict):
            errors.append(make_error(epoch, slot, tx_index, signature, "transaction", "missing_meta", "transaction metadata is absent", raw_path))
        tx_rows.append({
            "epoch": epoch, "slot": slot, "tx_index": tx_index, "signature": signature,
            "transaction_status": tx_status, "transaction_error_json": json_text(meta.get("err")),
            "fee_lamports": meta.get("fee"), "compute_units_consumed": meta.get("computeUnitsConsumed"),
            "fee_payer": keys[0] if keys else None, "block_time_unix": block_time,
            "transaction_version": json_text(entry.get("version")),
            "outer_instruction_count": len(outer),
            "inner_instruction_count": sum(len(group.get("instructions") or []) for group in groups),
            "program_ids_json": json_text(list(dict.fromkeys(all_program_ids))),
            "pre_balances_lamports_json": None if compact_dex_mode else json_text(meta.get("preBalances")),
            "post_balances_lamports_json": None if compact_dex_mode else json_text(meta.get("postBalances")),
            "pre_token_balances_json": json_text(meta.get("preTokenBalances")),
            "post_token_balances_json": json_text(meta.get("postTokenBalances")),
            "log_messages_json": None if compact_dex_mode else json_text(meta.get("logMessages")),
            "raw_block_path": raw_path, "raw_response_sha256": raw_sha, "source_car_cid": car_cid,
        })

    block_row = {
        "epoch": epoch, "slot": slot, "block_status": "present",
        "block_time_unix": block_time, "parent_slot": result.get("parentSlot"),
        "block_height": result.get("blockHeight"), "transaction_count": len(transactions),
        "successful_transaction_count": int(succeeded), "failed_transaction_count": int(failed),
        "raw_block_path": raw_path, "raw_response_sha256": None,
        "source_car_cid": car_cid, "fetch_error": None,
    }
    return block_row, tx_rows, instruction_rows, swap_rows, errors


def write_source_config(config: dict[str, Any], path: Path) -> Path:
    return epoch_rpc_config(config, path)


def run(args: argparse.Namespace) -> int:
    config_path = args.config.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    epoch = int(config["epoch"])
    start, end = int(config["start_slot"]), int(config["end_slot_exclusive"])
    expected_window_slots = int(config.get("expected_window_slots", 2000))
    if end <= start or end - start != expected_window_slots:
        raise ValueError(f"configured slot window must contain exactly {expected_window_slots:,} slots")
    row_tier_b_metadata = tier_b_row_metadata(
        config.get("tier_b_metadata"), epoch=epoch, start=start, end=end,
    )
    data_root = args.data_root.resolve() if args.data_root else PROJECT_ROOT / "data"
    raw_dir = data_root / "raw" / f"epoch={epoch}" / f"slot_range={start}-{end - 1}"
    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output_dir = args.output_dir.resolve() if args.output_dir else (
        data_root / "derived" / f"epoch={epoch}" / f"slot_range={start}-{end - 1}" / f"run={run_id}"
    )
    output_dir.mkdir(parents=True, exist_ok=False)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)sZ %(levelname)s %(message)s",
        handlers=[logging.FileHandler(output_dir / "run.log", encoding="utf-8"), logging.StreamHandler(sys.stdout)],
    )
    log = logging.getLogger("solana-car-pilot")
    log.info("Starting M1-03 epoch=%s slots=[%s,%s), run_id=%s", epoch, start, end, run_id)
    config_sha = sha256_file(config_path)
    car_metadata = verify_remote_car(config)
    slots, slots_sha, slots_path = load_source_slots(config, raw_dir)
    slot_set = set(slots)
    in_range_blocks = sorted(slot for slot in slots if start <= slot < end)
    log.info("Verified remote CAR header/root; source slot index contains %d blocks in the %d-slot window", len(in_range_blocks), expected_window_slots)

    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    registry_rows = registry["programs"]
    registry_by_id = {row["program_id"]: row for row in registry_rows}
    registry_sha = sha256_file(REGISTRY_PATH)
    cli_path = args.tool_path.resolve() if args.tool_path else PROJECT_ROOT / "pipeline" / "build" / "faithful-cli"
    cli_sha = download_faithful_cli(config, cli_path)
    rpc_config_path = write_source_config(config, raw_dir / f"epoch-{epoch}-rpc.yaml")
    checkpoint_path = raw_dir / "checkpoint.jsonl"
    checkpoints = load_checkpoint(checkpoint_path, slots_sha)
    port = choose_port(config.get("rpc_host", "127.0.0.1"))
    schemas = arrow_schemas(pa)
    parquet_row_group_rows = int(config.get("parquet_row_group_rows", 50000))
    if parquet_row_group_rows < 1:
        raise ValueError("parquet_row_group_rows must be positive")
    sinks = {
        name: ParquetSink(output_dir / f"{name}.parquet", schema, row_group_rows=parquet_row_group_rows)
        for name, schema in schemas.items()
    }
    seen_signatures: set[str] = set()
    parse_error_count = duplicate_signature_count = 0
    status_counts: dict[str, int] = {}
    processed_slots = present_slots = skipped_slots = fetch_errors = 0
    transaction_count = instruction_count = swap_candidate_count = decoded_swap_count = 0
    block_list_match: bool | None = None
    block_list_error: str | None = None
    fetched_present = 0
    errors_sample: list[dict[str, Any]] = []
    request_timeout = int(config.get("rpc_request_timeout_seconds", 120))

    start_timeout = int(config.get("rpc_start_timeout_seconds", 180))
    if getattr(args, "compact_dex_mode", False):
        start_timeout = max(start_timeout, 360)

    try:
        with start_faithful_rpc(
            cli_path, rpc_config_path, config.get("rpc_host", "127.0.0.1"), port,
            raw_dir / "faithful-cli.log", start_timeout,
            request_timeout, int(config.get("max_cache_megabytes", 512)),
        ) as rpc:
            log.info("faithful-cli ready: %s", rpc["version_response"])
            try:
                block_payload, _ = rpc_request(rpc["url"], "getBlocks", [start, end - 1], timeout=request_timeout)
                rpc_blocks = block_payload.get("result")
                if isinstance(rpc_blocks, list):
                    expected_blocks = [slot for slot in in_range_blocks]
                    normalized_rpc_blocks = [int(slot) for slot in rpc_blocks]
                    block_list_match = normalized_rpc_blocks == expected_blocks
                    if not block_list_match:
                        block_list_error = f"getBlocks count/content mismatch: slot_index={len(expected_blocks)}, getBlocks={len(normalized_rpc_blocks)}"
                else:
                    block_list_error = "getBlocks result was not a list"
            except Exception as error:
                block_list_error = f"getBlocks comparison failed: {type(error).__name__}: {error}"
            if block_list_error:
                log.warning("Slot-index cross-check: %s", block_list_error)
            else:
                log.info("Source slots.txt and faithful-cli getBlocks agree: %d produced blocks", len(in_range_blocks))

            def record_fetch_error(slot: int, detail: str) -> None:
                nonlocal fetch_errors, processed_slots
                fetch_errors += 1
                append_checkpoint(checkpoint_path, {
                    "slot": slot, "status": "fetch_error", "source_slots_sha256": slots_sha,
                    "error": detail, "recorded_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                })
                sinks["slots"].add([{
                    "epoch": epoch, "slot": slot, "block_status": "fetch_error", "block_time_unix": None,
                    "parent_slot": None, "block_height": None, "transaction_count": None,
                    "successful_transaction_count": None, "failed_transaction_count": None,
                    "raw_block_path": None, "raw_response_sha256": None,
                    "source_car_cid": config["car_cid"], "fetch_error": detail,
                    **row_tier_b_metadata,
                }])
                processed_slots += 1

            compact_dex_mode = bool(getattr(args, "compact_dex_mode", False))

            def consume_block(slot: int, response_raw: bytes, response_sha: str, raw_path: Path | None) -> None:
                nonlocal parse_error_count, duplicate_signature_count, transaction_count
                nonlocal instruction_count, swap_candidate_count, decoded_swap_count
                nonlocal present_slots, processed_slots, fetched_present
                block_payload = json.loads(response_raw.decode("utf-8"))
                result = block_payload.get("result")
                if not isinstance(result, dict) or ("slot" in result and int(result["slot"]) != slot):
                    raise ValueError(f"saved getBlock response is inconsistent with requested slot {slot}")
                rel_raw_path = (
                    f"streamed:slot-{slot:012d}"
                    if raw_path is None
                    else manifest_relpath(raw_path, data_root)
                )
                block_row, tx_rows, instruction_rows, swap_rows, errors = decode_block(
                    result=result, epoch=epoch, slot=slot, raw_path=rel_raw_path,
                    raw_sha=response_sha, car_cid=config["car_cid"],
                    registry_by_id=registry_by_id, seen_signatures=seen_signatures,
                    compact_dex_mode=compact_dex_mode,
                )
                block_row["raw_response_sha256"] = response_sha
                if os.environ.get("SOLMEV_CAPTURE_LEADER") == "1":
                    fee = [r.get("pubkey") for r in (result.get("rewards") or []) if r.get("rewardType") == "Fee"]
                    with (output_dir / "leaders.jsonl").open("a", encoding="utf-8") as lf:
                        lf.write(json.dumps({"slot": slot, "leader": fee[0] if fee else None, "fee_rewards": len(fee)}) + "\n")
                for row in (block_row, *tx_rows, *instruction_rows, *swap_rows, *errors):
                    row.update(row_tier_b_metadata)
                sinks["slots"].add([block_row])
                sinks["transactions"].add(tx_rows)
                sinks["instructions"].add(instruction_rows)
                sinks["swaps"].add(swap_rows)
                sinks["errors"].add(errors)
                for row in swap_rows:
                    status_counts[row["decode_status"]] = status_counts.get(row["decode_status"], 0) + 1
                parse_error_count += len(errors)
                duplicate_signature_count += sum(error["error_code"] == "duplicate_signature" for error in errors)
                transaction_count += len(tx_rows)
                instruction_count += len(instruction_rows)
                swap_candidate_count += len(swap_rows)
                decoded_swap_count += sum(row["decode_status"] == "decoded" for row in swap_rows)
                present_slots += 1
                processed_slots += 1
                fetched_present += 1
                if len(errors_sample) < 100:
                    errors_sample.extend(errors[: 100 - len(errors_sample)])
                if processed_slots % 50 == 0 or processed_slots == end - start:
                    log.info("progress: %d/%d slots; blocks=%d skipped=%d fetch_errors=%d tx=%d decoded_swaps=%d", processed_slots, end - start, present_slots, skipped_slots, fetch_errors, transaction_count, decoded_swap_count)

            slots_to_process = list(range(start, end))
            if args.max_present_blocks is not None:
                if args.max_present_blocks < 1:
                    raise ValueError("--max-present-blocks must be positive")
                present_seen = 0
                cutoff = end
                for candidate in slots_to_process:
                    if candidate in slot_set:
                        present_seen += 1
                        if present_seen >= args.max_present_blocks:
                            cutoff = candidate + 1
                            break
                slots_to_process = slots_to_process[: cutoff - start]

            pending_slots: list[int] = []
            for slot in slots_to_process:
                cached = checkpoints.get(slot)
                if slot not in slot_set:
                    if not cached or cached.get("status") != "skipped":
                        append_checkpoint(checkpoint_path, {
                            "slot": slot, "status": "skipped", "source_slots_sha256": slots_sha,
                            "recorded_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                        })
                    sinks["slots"].add([{
                        "epoch": epoch, "slot": slot, "block_status": "skipped", "block_time_unix": None,
                        "parent_slot": None, "block_height": None, "transaction_count": 0,
                        "successful_transaction_count": 0, "failed_transaction_count": 0,
                        "raw_block_path": None, "raw_response_sha256": None,
                        "source_car_cid": config["car_cid"], "fetch_error": None,
                        **row_tier_b_metadata,
                    }])
                    skipped_slots += 1
                    processed_slots += 1
                    continue

                raw_path = raw_dir / "blocks" / f"slot-{slot:012d}.json.gz"
                response_raw = None
                if cached and cached.get("status") == "present":
                    response_raw = load_raw_response(
                        raw_path, cached.get("raw_response_sha256", ""), cached.get("gzip_sha256", "")
                    )
                if response_raw is None:
                    pending_slots.append(slot)
                else:
                    # Decompress and process cached block responses one at a time.
                    # Keeping every decoded response in this list can retain the
                    # entire pilot window (multiple GiB) in RAM before decoding
                    # starts, making a cached replay needlessly memory-bound.
                    consume_block(slot, response_raw, cached["raw_response_sha256"], raw_path)

            def handle_fetched_block(slot: int, response_raw: bytes) -> None:
                if compact_dex_mode:
                    response_sha = sha256_bytes(response_raw)
                    consume_block(slot, response_raw, response_sha, None)
                else:
                    raw_path, response_sha, gzip_sha = save_raw_response(raw_dir, slot, response_raw)
                    append_checkpoint(checkpoint_path, {
                        "slot": slot, "status": "present", "source_slots_sha256": slots_sha,
                        "raw_response_sha256": response_sha, "gzip_sha256": gzip_sha,
                        "recorded_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                    })
                    consume_block(slot, response_raw, response_sha, raw_path)

            workers = max(1, int(config.get("fetch_workers", 8)))
            batch_size = int(config.get("fetch_batch_size_slots", max(workers, workers * 2)))
            if batch_size < 1:
                raise ValueError("fetch_batch_size_slots must be positive")
            deferred_errors: dict[int, str] = {}
            for offset in range(0, len(pending_slots), batch_size):
                batch = pending_slots[offset : offset + batch_size]
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
                    futures = {
                        executor.submit(
                            fetch_block_with_retries,
                            rpc["url"], slot, request_timeout,
                            int(config["max_supported_transaction_version"]),
                            int(config.get("retry_attempts", 4)),
                            float(config.get("retry_base_seconds", 1.5)),
                        ): slot
                        for slot in batch
                    }
                    for future in concurrent.futures.as_completed(futures):
                        slot = futures[future]
                        response_raw, error_message = future.result()
                        if response_raw is None:
                            deferred_errors[slot] = error_message or "getBlock failed without an error message"
                            continue
                        handle_fetched_block(slot, response_raw)

            recovery_rounds = int(config.get("recovery_rounds", 2))
            recovery_cooldown = float(config.get("recovery_cooldown_seconds", 30.0))
            for round_idx in range(1, recovery_rounds + 1):
                if not deferred_errors:
                    break
                retry_targets = sorted(deferred_errors)
                log.warning(
                    "Recovery round %d/%d for %d transient failed slots (cooling down %.0fs)...",
                    round_idx, recovery_rounds, len(retry_targets), recovery_cooldown,
                )
                time.sleep(recovery_cooldown)
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(2, workers)) as executor:
                    futures = {
                        executor.submit(
                            fetch_block_with_retries,
                            rpc["url"], slot, request_timeout,
                            int(config["max_supported_transaction_version"]),
                            max(5, int(config.get("retry_attempts", 4))),
                            max(5.0, float(config.get("retry_base_seconds", 1.5))),
                        ): slot
                        for slot in retry_targets
                    }
                    for future in concurrent.futures.as_completed(futures):
                        slot = futures[future]
                        response_raw, error_message = future.result()
                        if response_raw is None:
                            deferred_errors[slot] = error_message or deferred_errors[slot]
                            continue
                        deferred_errors.pop(slot, None)
                        handle_fetched_block(slot, response_raw)

            for slot in sorted(deferred_errors):
                record_fetch_error(slot, deferred_errors[slot])

    finally:
        for sink in sinks.values():
            sink.close()

    expected_slots = expected_window_slots
    complete_window = processed_slots == expected_slots
    duplicate_free = duplicate_signature_count == 0
    block_range_consistent = block_list_match is True
    status = "complete" if complete_window and fetch_errors == 0 and duplicate_free and block_range_consistent else "partial"
    qc = {
        "schema_version": SCHEMA_VERSION,
        "parser_version": PARSER_VERSION,
        "status": status,
        "epoch": epoch,
        "slot_start_inclusive": start,
        "slot_end_inclusive": end - 1,
        "slot_count_requested": expected_slots,
        "slot_count_processed": processed_slots,
        "present_block_count": present_slots,
        "skipped_slot_count": skipped_slots,
        "fetch_error_count": fetch_errors,
        "transaction_count": transaction_count,
        "instruction_count": instruction_count,
        "registered_pool_or_curve_instruction_count": swap_candidate_count,
        "decoded_swap_count": decoded_swap_count,
        "decode_status_counts": status_counts,
        "parse_or_qc_error_count": parse_error_count,
        "duplicate_signature_count": duplicate_signature_count,
        "signature_unique": duplicate_free,
        "slots_index_getBlocks_match": block_list_match,
        "slots_index_getBlocks_error": block_list_error,
        "car_header_and_root_valid": car_metadata["car_root_cid_matches"],
        "parquet_files_re_readable": True,
        "compact_dex_mode": bool(getattr(args, "compact_dex_mode", False)),
        "explorer_crosscheck": "pending",
        "tier_b_metadata": row_tier_b_metadata,
        "errors_sample": errors_sample,
    }
    parquet_meta = {}
    for name, sink in sinks.items():
        path = output_dir / f"{name}.parquet"
        parquet = pq.ParquetFile(path)
        read_rows = parquet.metadata.num_rows
        if read_rows != sink.rows_written:
            raise RuntimeError(f"Parquet row count mismatch for {name}: wrote {sink.rows_written}, read {read_rows}")
        parquet_meta[name] = {"path": path.name, "rows": read_rows, "sha256": sha256_file(path), "schema": str(parquet.schema_arrow)}
    qc_path = output_dir / "qc.json"
    qc_path.write_text(json.dumps(qc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "parser_version": PARSER_VERSION,
        "run_id": run_id,
        "status": status,
        "network": "mainnet-beta",
        "epoch": epoch,
        "slot_range": {"start_inclusive": start, "end_inclusive": end - 1, "slot_count": expected_slots},
        "source": {
            **car_metadata,
            "slots_index_url": f"{config['source_base_url'].rstrip('/')}/{epoch}.slots.txt",
            "slots_index_sha256": slots_sha,
            "slots_index_path": manifest_relpath(slots_path, data_root),
            "slots_index_block_count_in_range": len(in_range_blocks),
            "access_mode": "faithful-cli JSON-RPC over remote HTTP Range CAR/index URIs; full epoch CAR was not downloaded",
            "source_integrity_scope": "published whole-file SHA-256 recorded; CARv1 header/root CID checked; full CAR SHA-256 not recomputed locally",
        },
        "toolchain": {
            "faithful_cli_version": config["faithful_cli"]["version"],
            "faithful_cli_sha256": cli_sha,
            "faithful_cli_url": config["faithful_cli"]["url"],
            "pipeline_config_sha256": config_sha,
            "program_registry_sha256": registry_sha,
        },
        "tier_b_metadata": row_tier_b_metadata,
        "checkpoint": {
            "path": manifest_relpath(checkpoint_path, data_root),
            "sha256": sha256_file(checkpoint_path) if checkpoint_path.exists() else None,
            "raw_blocks_directory": manifest_relpath(raw_dir / "blocks", data_root),
        },
        "rpc": {
            "version_response": rpc.get("version_response") if "rpc" in locals() else None,
            "encoding": "json",
            "transaction_details": "full",
            "max_supported_transaction_version": config["max_supported_transaction_version"],
            "getBlocks_match": block_list_match,
        },
        "quality_control": qc,
        "parquet": parquet_meta,
        "qc_path": "qc.json",
        "run_log_path": "run.log",
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log.info("M1-03 run status=%s output=%s", status, output_dir)
    log.info("Counts: slots=%d blocks=%d skips=%d tx=%d swaps decoded=%d candidates=%d errors=%d", processed_slots, present_slots, skipped_slots, transaction_count, decoded_swap_count, swap_candidate_count, parse_error_count)
    return 0 if status == "complete" else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).parent / "configs" / "pilot-epoch1064.json")
    parser.add_argument("--data-root", type=Path, help="root for raw checkpoints and derived output; defaults to project data/")
    parser.add_argument("--output-dir", type=Path, help="write one run to this directory; used by the J1 atomic publisher")
    parser.add_argument("--tool-path", type=Path, help="cached faithful-cli path; defaults to pipeline/build/faithful-cli")
    parser.add_argument("--max-present-blocks", type=int, help="stop after this many present blocks for a restartable RPC smoke run")
    parser.add_argument(
        "--compact-dex-mode", action="store_true",
        help="stream blocks without saving raw .json.gz, skip non-DEX/vote txs and instructions.parquet rows to stay within HPC disk quotas",
    )
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as error:
        logging.exception("Pilot failed: %s", error)
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
