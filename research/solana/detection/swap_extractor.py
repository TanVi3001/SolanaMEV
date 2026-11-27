"""DEX-agnostic swap extraction from J1 Parquet tables (transactions + swaps).

Extracts canonical SwapEvent objects from token balance deltas in
transactions.parquet, enriched with decoded pool/protocol fields from
swaps.parquet when available. Preserves unparseable/unknown counts so
downstream M3-01/M3-02 detectors can report coverage honestly.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

EXTRACTOR_VERSION = "1.0.0"

WSOL_MINT = "So11111111111111111111111111111111111111112"

# Canonical Jito mainnet tip accounts (public documentation).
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


@dataclass(frozen=True)
class SwapEvent:
    epoch: int
    slot: int
    tx_index: int
    signature: str
    block_time_unix: int | None
    fee_payer: str
    trader: str
    token_in: str
    amount_in: int
    decimals_in: int | None
    token_out: str
    amount_out: int
    decimals_out: int | None
    pool: str | None
    protocol: str | None
    product: str | None
    fee_lamports: int
    decode_source: str  # "decoded_swap" | "token_balance_delta"
    bundle_id: str | None = None
    bundle_index: int | None = None
    bundle_len: int | None = None
    jito_tip_present: bool = False

    @property
    def pair_key(self) -> tuple[str, str]:
        return (self.token_in, self.token_out) if self.token_in <= self.token_out else (self.token_out, self.token_in)

    @property
    def order_key(self) -> tuple[int, int]:
        return (self.slot, self.tx_index)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _owner_mint_deltas(pre_json: str | None, post_json: str | None) -> tuple[dict[str, dict[str, int]], dict[str, int]]:
    """Compute net integer token-amount deltas per (owner, mint)."""
    pre_list = json.loads(pre_json) if pre_json and pre_json != "[]" else []
    post_list = json.loads(post_json) if post_json and post_json != "[]" else []

    by_acct: dict[int, dict[str, Any]] = {}
    decimals_by_mint: dict[str, int] = {}

    for row in pre_list:
        idx = int(row["accountIndex"])
        amt = int(row["uiTokenAmount"]["amount"])
        dec = row["uiTokenAmount"].get("decimals")
        mint = row["mint"]
        if dec is not None:
            decimals_by_mint[mint] = int(dec)
        by_acct[idx] = {
            "owner": row.get("owner") or "",
            "mint": mint,
            "pre": amt,
            "post": 0,
        }

    for row in post_list:
        idx = int(row["accountIndex"])
        amt = int(row["uiTokenAmount"]["amount"])
        dec = row["uiTokenAmount"].get("decimals")
        mint = row["mint"]
        if dec is not None:
            decimals_by_mint[mint] = int(dec)
        if idx in by_acct:
            by_acct[idx]["post"] = amt
            if not by_acct[idx]["owner"] and row.get("owner"):
                by_acct[idx]["owner"] = row["owner"]
        else:
            by_acct[idx] = {
                "owner": row.get("owner") or "",
                "mint": mint,
                "pre": 0,
                "post": amt,
            }

    deltas: dict[str, dict[str, int]] = {}
    for entry in by_acct.values():
        owner = entry["owner"]
        if not owner:
            continue
        diff = entry["post"] - entry["pre"]
        if diff == 0:
            continue
        owner_map = deltas.setdefault(owner, {})
        owner_map[entry["mint"]] = owner_map.get(entry["mint"], 0) + diff

    # Remove zero-sum entries after aggregating multiple token accounts of same owner/mint
    cleaned: dict[str, dict[str, int]] = {}
    for owner, mmap in deltas.items():
        nz = {m: d for m, d in mmap.items() if d != 0}
        if nz:
            cleaned[owner] = nz
    return cleaned, decimals_by_mint


def extract_swaps_from_range_dir(
    range_dir: Path,
    bundle_map: dict[str, tuple[str, int, int]] | None = None,
) -> tuple[list[SwapEvent], dict[str, int]]:
    """Load transactions.parquet + swaps.parquet from a J1 range directory.

    Parameters
    ----------
    range_dir : Path
        Directory containing transactions.parquet and swaps.parquet.
    bundle_map : dict[signature, (bundle_id, bundle_index, bundle_len)] | None
        Optional verified Jito bundle metadata keyed by transaction signature.

    Returns
    -------
    (events, stats)
        Sorted list of SwapEvent objects and coverage/unparseable counters.
    """
    import pyarrow.parquet as pq

    tx_path = range_dir / "transactions.parquet"
    swap_path = range_dir / "swaps.parquet"
    if not tx_path.is_file():
        raise FileNotFoundError(f"missing transactions.parquet: {tx_path}")

    # Index decoded/candidate swaps by signature for enrichment
    decoded_by_sig: dict[str, list[dict[str, Any]]] = {}
    dex_sigs: set[str] = set()
    if swap_path.is_file():
        sw_tbl = pq.read_table(
            swap_path,
            columns=[
                "signature", "protocol", "product", "pool",
                "input_mint", "output_mint", "input_amount_raw", "output_amount_raw",
                "input_decimals", "output_decimals", "input_authority", "decode_status",
            ],
        )
        for row in sw_tbl.to_pylist():
            sig = row["signature"]
            dex_sigs.add(sig)
            if row["decode_status"] == "decoded" and row["input_mint"] and row["output_mint"]:
                decoded_by_sig.setdefault(sig, []).append(row)

    tx_tbl = pq.read_table(
        tx_path,
        columns=[
            "epoch", "slot", "tx_index", "signature", "transaction_status",
            "fee_lamports", "fee_payer", "block_time_unix",
            "pre_token_balances_json", "post_token_balances_json",
        ],
    )

    stats = {
        "transactions_total": tx_tbl.num_rows,
        "transactions_failed_skipped": 0,
        "transactions_non_dex_skipped": 0,
        "swaps_from_decoded": 0,
        "swaps_from_token_delta": 0,
        "dex_tx_unparseable_or_multi_hop": 0,
    }
    events: list[SwapEvent] = []
    bmap = bundle_map or {}

    for row in tx_tbl.to_pylist():
        if row["transaction_status"] not in ("success", "ok"):
            stats["transactions_failed_skipped"] += 1
            continue
        sig = row["signature"]
        if dex_sigs and sig not in dex_sigs:
            stats["transactions_non_dex_skipped"] += 1
            continue

        b_id, b_idx, b_len = bmap.get(sig, (None, None, None))
        epoch = int(row["epoch"])
        slot = int(row["slot"])
        tx_index = int(row["tx_index"])
        fee_payer = row["fee_payer"] or ""
        fee_lamports = int(row["fee_lamports"] or 0)
        block_time = int(row["block_time_unix"]) if row["block_time_unix"] is not None else None

        # Prefer explicitly decoded swaps when present
        if sig in decoded_by_sig:
            for dec in decoded_by_sig[sig]:
                try:
                    amt_in = int(dec["input_amount_raw"])
                    amt_out = int(dec["output_amount_raw"])
                except (TypeError, ValueError):
                    stats["dex_tx_unparseable_or_multi_hop"] += 1
                    continue
                if amt_in <= 0 or amt_out <= 0:
                    stats["dex_tx_unparseable_or_multi_hop"] += 1
                    continue
                events.append(
                    SwapEvent(
                        epoch=epoch,
                        slot=slot,
                        tx_index=tx_index,
                        signature=sig,
                        block_time_unix=block_time,
                        fee_payer=fee_payer,
                        trader=dec.get("input_authority") or fee_payer,
                        token_in=dec["input_mint"],
                        amount_in=amt_in,
                        decimals_in=int(dec["input_decimals"]) if dec["input_decimals"] is not None else None,
                        token_out=dec["output_mint"],
                        amount_out=amt_out,
                        decimals_out=int(dec["output_decimals"]) if dec["output_decimals"] is not None else None,
                        pool=dec.get("pool"),
                        protocol=dec.get("protocol"),
                        product=dec.get("product"),
                        fee_lamports=fee_lamports,
                        decode_source="decoded_swap",
                        bundle_id=b_id,
                        bundle_index=b_idx,
                        bundle_len=b_len,
                    )
                )
                stats["swaps_from_decoded"] += 1
            continue

        # Fallback: DEX-agnostic token balance delta for fee_payer
        deltas_by_owner, dec_map = _owner_mint_deltas(
            row.get("pre_token_balances_json"),
            row.get("post_token_balances_json"),
        )
        owner_deltas = deltas_by_owner.get(fee_payer)
        trader = fee_payer
        if not owner_deltas and len(deltas_by_owner) >= 1:
            # Pick single non-pool owner with 1 negative and 1 positive delta if fee_payer is a relayer
            for cand_owner, cmap in deltas_by_owner.items():
                negs = [m for m, d in cmap.items() if d < 0]
                poss = [m for m, d in cmap.items() if d > 0]
                if len(negs) == 1 and len(poss) == 1:
                    owner_deltas = cmap
                    trader = cand_owner
                    break

        if not owner_deltas:
            stats["dex_tx_unparseable_or_multi_hop"] += 1
            continue

        negs = [(m, -d) for m, d in owner_deltas.items() if d < 0]
        poss = [(m, d) for m, d in owner_deltas.items() if d > 0]
        if len(negs) == 1 and len(poss) == 1 and negs[0][0] != poss[0][0]:
            t_in, a_in = negs[0]
            t_out, a_out = poss[0]
            events.append(
                SwapEvent(
                    epoch=epoch,
                    slot=slot,
                    tx_index=tx_index,
                    signature=sig,
                    block_time_unix=block_time,
                    fee_payer=fee_payer,
                    trader=trader,
                    token_in=t_in,
                    amount_in=a_in,
                    decimals_in=dec_map.get(t_in),
                    token_out=t_out,
                    amount_out=a_out,
                    decimals_out=dec_map.get(t_out),
                    pool=None,
                    protocol=None,
                    product=None,
                    fee_lamports=fee_lamports,
                    decode_source="token_balance_delta",
                    bundle_id=b_id,
                    bundle_index=b_idx,
                    bundle_len=b_len,
                )
            )
            stats["swaps_from_token_delta"] += 1
        else:
            stats["dex_tx_unparseable_or_multi_hop"] += 1

    events.sort(key=lambda e: e.order_key)
    return events, stats
