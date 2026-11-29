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

    # Stream swaps.parquet in batches to avoid multi-million-row dict allocations (OOM on 10k-slot units)
    decoded_by_sig: dict[str, list[tuple[Any, ...]]] = {}
    dex_sigs: set[str] = set()
    if swap_path.is_file():
        sw_cols = [
            "signature", "protocol", "product", "pool",
            "input_mint", "output_mint", "input_amount_raw", "output_amount_raw",
            "input_decimals", "output_decimals", "input_authority", "decode_status",
        ]
        sw_pf = pq.ParquetFile(swap_path)
        for batch in sw_pf.iter_batches(batch_size=50_000, columns=sw_cols):
            sigs = batch.column(0).to_pylist()
            protos = batch.column(1).to_pylist()
            prods = batch.column(2).to_pylist()
            pools = batch.column(3).to_pylist()
            in_mints = batch.column(4).to_pylist()
            out_mints = batch.column(5).to_pylist()
            in_amts = batch.column(6).to_pylist()
            out_amts = batch.column(7).to_pylist()
            in_decs = batch.column(8).to_pylist()
            out_decs = batch.column(9).to_pylist()
            in_auths = batch.column(10).to_pylist()
            statuses = batch.column(11).to_pylist()
            dex_sigs.update(sigs)
            for idx, st in enumerate(statuses):
                if st == "decoded" and in_mints[idx] and out_mints[idx]:
                    decoded_by_sig.setdefault(sigs[idx], []).append((
                        protos[idx], prods[idx], pools[idx],
                        in_mints[idx], out_mints[idx], in_amts[idx], out_amts[idx],
                        in_decs[idx], out_decs[idx], in_auths[idx],
                    ))

    tx_cols = [
        "epoch", "slot", "tx_index", "signature", "transaction_status",
        "fee_lamports", "fee_payer", "block_time_unix",
        "pre_token_balances_json", "post_token_balances_json",
    ]
    tx_pf = pq.ParquetFile(tx_path)

    stats = {
        "transactions_total": tx_pf.metadata.num_rows,
        "transactions_failed_skipped": 0,
        "transactions_non_dex_skipped": 0,
        "swaps_from_decoded": 0,
        "swaps_from_token_delta": 0,
        "dex_tx_unparseable_or_multi_hop": 0,
    }
    events: list[SwapEvent] = []
    bmap = bundle_map or {}

    for batch in tx_pf.iter_batches(batch_size=25_000, columns=tx_cols):
        epochs = batch.column(0).to_pylist()
        slots = batch.column(1).to_pylist()
        tx_idxs = batch.column(2).to_pylist()
        sigs = batch.column(3).to_pylist()
        tx_statuses = batch.column(4).to_pylist()
        fees = batch.column(5).to_pylist()
        fee_payers = batch.column(6).to_pylist()
        block_times = batch.column(7).to_pylist()
        pre_tbs = batch.column(8).to_pylist()
        post_tbs = batch.column(9).to_pylist()

        for i in range(len(sigs)):
            if tx_statuses[i] not in ("success", "ok"):
                stats["transactions_failed_skipped"] += 1
                continue
            sig = sigs[i]
            if dex_sigs and sig not in dex_sigs:
                stats["transactions_non_dex_skipped"] += 1
                continue

            b_id, b_idx, b_len = bmap.get(sig, (None, None, None))
            epoch = int(epochs[i])
            slot = int(slots[i])
            tx_index = int(tx_idxs[i])
            fee_payer = fee_payers[i] or ""
            fee_lamports = int(fees[i] or 0)
            bt = block_times[i]
            block_time = int(bt) if bt is not None else None

            # Prefer explicitly decoded swaps when present
            if sig in decoded_by_sig:
                for (proto, prod, pool, in_mint, out_mint, in_amt_raw, out_amt_raw, in_dec, out_dec, in_auth) in decoded_by_sig[sig]:
                    try:
                        amt_in = int(in_amt_raw)
                        amt_out = int(out_amt_raw)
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
                            trader=in_auth or fee_payer,
                            token_in=in_mint,
                            amount_in=amt_in,
                            decimals_in=int(in_dec) if in_dec is not None else None,
                            token_out=out_mint,
                            amount_out=amt_out,
                            decimals_out=int(out_dec) if out_dec is not None else None,
                            pool=pool,
                            protocol=proto,
                            product=prod,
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
            deltas_by_owner, dec_map = _owner_mint_deltas(pre_tbs[i], post_tbs[i])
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
