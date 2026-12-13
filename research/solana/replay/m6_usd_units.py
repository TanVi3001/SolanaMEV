"""Express a replay slot in micro-USD so that losses can be added across pools.

Raw token units differ in decimals and price, so summing raw losses lets a few tokens decide the
total. A constant-product pool is unchanged by rescaling either reserve: after scaling, every
output and min-out is in USD at the pool's own price before the slot. One side must be SOL or a
dollar stablecoin; the other side is valued through the initial reserve ratio.
"""
from __future__ import annotations

from dataclasses import replace

from m6_pool_math import CPMMPool
from m6_replay_r0_r4 import ReplaySlot

UNITS_VERSION = "m6-usd-units-v1.0.0"
MICRO_USD = 1e6
WSOL_MINT = "So11111111111111111111111111111111111111112"
STABLES_6DP = frozenset({
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",  # USDT
    "USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB",  # USD1
})


def slot_in_micro_usd(slot: ReplaySlot, base_mint: str, quote_mint: str, sol_usd: float | None) -> ReplaySlot | None:
    """Return the slot in micro-USD, or None when neither token has a known dollar price."""
    def unit(mint: str) -> float | None:  # micro-USD per raw unit
        if mint in STABLES_6DP:
            return MICRO_USD / 1e6
        return sol_usd * MICRO_USD / 1e9 if mint == WSOL_MINT and sol_usd else None

    p, ub, uq = slot.initial_pool, unit(base_mint), unit(quote_mint)
    if base_mint in STABLES_6DP or uq is None:  # prefer the stablecoin side as the anchor
        if ub is None:
            return None
        uq = ub * p.reserve_base / p.reserve_quote
    else:
        ub = uq * p.reserve_quote / p.reserve_base
    swaps = []
    for s in slot.swaps:
        i, o = (ub, uq) if s.direction == "base_to_quote" else (uq, ub)
        swaps.append(replace(s, amount_in=s.amount_in * i, min_amount_out=s.min_amount_out * o))
    return replace(slot, initial_pool=CPMMPool(p.reserve_base * ub, p.reserve_quote * uq, p.fee_bps), swaps=swaps)
