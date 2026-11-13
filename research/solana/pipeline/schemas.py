"""Versioned Arrow schemas for the Old Faithful Solana pilot."""

from __future__ import annotations

SCHEMA_VERSION = "1.1.0"

TIER_B_FIELDS = [
    ("cluster_id", "string"),
    ("sampling_probability", "float64"),
    ("epoch_inclusion_probability", "float64"),
    ("cluster_inclusion_probability", "float64"),
    ("cohort_id", "string"),
    ("is_buffer", "bool_"),
]


def arrow_schemas(pa):
    metadata = {
        b"schema_version": SCHEMA_VERSION.encode("ascii"),
        b"source": b"Yellowstone Old Faithful CAR via faithful-cli RPC",
    }

    def schema(fields, unit):
        tier_b_fields = [
            (name, getattr(pa, type_name)())
            for name, type_name in TIER_B_FIELDS
        ]
        return pa.schema(
            [*fields, *tier_b_fields],
            metadata={**metadata, b"unit_of_observation": unit.encode("ascii")},
        )

    return {
        "slots": schema(
            [
                ("epoch", pa.uint32()),
                ("slot", pa.uint64()),
                ("block_status", pa.string()),
                ("block_time_unix", pa.int64()),
                ("parent_slot", pa.uint64()),
                ("block_height", pa.uint64()),
                ("transaction_count", pa.uint32()),
                ("successful_transaction_count", pa.uint32()),
                ("failed_transaction_count", pa.uint32()),
                ("raw_block_path", pa.string()),
                ("raw_response_sha256", pa.string()),
                ("source_car_cid", pa.string()),
                ("fetch_error", pa.string()),
            ],
            "one row per slot in the requested inclusive range, including skipped slots",
        ),
        "transactions": schema(
            [
                ("epoch", pa.uint32()),
                ("slot", pa.uint64()),
                ("tx_index", pa.uint32()),
                ("signature", pa.string()),
                ("transaction_status", pa.string()),
                ("transaction_error_json", pa.string()),
                ("fee_lamports", pa.uint64()),
                ("compute_units_consumed", pa.uint64()),
                ("fee_payer", pa.string()),
                ("block_time_unix", pa.int64()),
                ("transaction_version", pa.string()),
                ("outer_instruction_count", pa.uint32()),
                ("inner_instruction_count", pa.uint32()),
                ("program_ids_json", pa.string()),
                ("pre_balances_lamports_json", pa.string()),
                ("post_balances_lamports_json", pa.string()),
                ("pre_token_balances_json", pa.string()),
                ("post_token_balances_json", pa.string()),
                ("log_messages_json", pa.string()),
                ("raw_block_path", pa.string()),
                ("raw_response_sha256", pa.string()),
                ("source_car_cid", pa.string()),
            ],
            "one row per transaction in an unfiltered complete block",
        ),
        "instructions": schema(
            [
                ("epoch", pa.uint32()),
                ("slot", pa.uint64()),
                ("tx_index", pa.uint32()),
                ("signature", pa.string()),
                ("instruction_level", pa.string()),
                ("outer_instruction_index", pa.uint32()),
                ("inner_instruction_index", pa.uint32()),
                ("stack_height", pa.uint16()),
                ("program_id", pa.string()),
                ("accounts_json", pa.string()),
                ("data_base58", pa.string()),
                ("parsed_json", pa.string()),
                ("raw_block_path", pa.string()),
                ("raw_response_sha256", pa.string()),
            ],
            "one row per top-level or inner instruction",
        ),
        "swaps": schema(
            [
                ("epoch", pa.uint32()),
                ("slot", pa.uint64()),
                ("tx_index", pa.uint32()),
                ("signature", pa.string()),
                ("instruction_level", pa.string()),
                ("outer_instruction_index", pa.uint32()),
                ("inner_instruction_index", pa.uint32()),
                ("protocol", pa.string()),
                ("product", pa.string()),
                ("program_role", pa.string()),
                ("program_id", pa.string()),
                ("instruction_name", pa.string()),
                ("pool", pa.string()),
                ("input_mint", pa.string()),
                ("output_mint", pa.string()),
                ("input_token_account", pa.string()),
                ("output_token_account", pa.string()),
                ("input_vault", pa.string()),
                ("output_vault", pa.string()),
                ("fee_payer", pa.string()),
                ("input_authority", pa.string()),
                ("input_amount_raw", pa.string()),
                ("minimum_output_amount_raw", pa.string()),
                ("output_amount_raw", pa.string()),
                ("input_decimals", pa.uint8()),
                ("output_decimals", pa.uint8()),
                ("transaction_fee_lamports", pa.uint64()),
                ("protocol_fee_amount_raw", pa.string()),
                ("decode_status", pa.string()),
                ("decode_reason", pa.string()),
                ("instruction_data_base58", pa.string()),
                ("raw_block_path", pa.string()),
                ("raw_response_sha256", pa.string()),
            ],
            "one row per instruction targeting a registered DEX pool or launch curve",
        ),
        "errors": schema(
            [
                ("epoch", pa.uint32()),
                ("slot", pa.uint64()),
                ("tx_index", pa.uint32()),
                ("signature", pa.string()),
                ("stage", pa.string()),
                ("error_code", pa.string()),
                ("detail", pa.string()),
                ("raw_block_path", pa.string()),
            ],
            "one row per parsing or decoding issue requiring review",
        ),
    }
