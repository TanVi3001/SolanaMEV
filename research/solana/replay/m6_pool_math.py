"""M6-01: Constant-Product AMM (CPMM) & Bonding Curve pool-state simulator.

Reconstructs pre-slot vault reserves and executes ordered swaps with fee bps
and slippage protection, plus R0 baseline validation (target relative price
error < 0.1% = 0.001).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MATH_VERSION = "m6-01-pool-math-v1.1.0"


@dataclass
class CPMMPool:
    """Constant-product AMM x * y = k with fee in basis points."""
    reserve_base: float
    reserve_quote: float
    fee_bps: float = 25.0  # 0.25% typical Raydium/Orca CPMM fee

    def __post_init__(self) -> None:
        if self.reserve_base <= 0 or self.reserve_quote <= 0:
            raise ValueError("pool reserves must be positive")
        if not 0 <= self.fee_bps < 10_000:
            raise ValueError("fee_bps must be in [0, 10000)")

    def clone(self) -> CPMMPool:
        return CPMMPool(self.reserve_base, self.reserve_quote, self.fee_bps)

    @property
    def spot_price_quote_per_base(self) -> float:
        return self.reserve_quote / self.reserve_base

    def swap(
        self,
        direction: str,  # "base_to_quote" | "quote_to_base"
        amount_in: float,
        min_amount_out: float = 0.0,
    ) -> tuple[bool, float, float]:
        """Execute swap; returns (succeeded, amount_out, exec_price_quote_per_base)."""
        if amount_in <= 0:
            return (False, 0.0, self.spot_price_quote_per_base)
        eff_in = amount_in * (1.0 - self.fee_bps / 10_000.0)
        if direction == "base_to_quote":
            amount_out = (self.reserve_quote * eff_in) / (self.reserve_base + eff_in)
            if amount_out < min_amount_out or amount_out >= self.reserve_quote:
                return (False, 0.0, self.spot_price_quote_per_base)
            self.reserve_base += amount_in
            self.reserve_quote -= amount_out
            return (True, amount_out, amount_out / amount_in)
        if direction == "quote_to_base":
            amount_out = (self.reserve_base * eff_in) / (self.reserve_quote + eff_in)
            if amount_out < min_amount_out or amount_out >= self.reserve_base:
                return (False, 0.0, self.spot_price_quote_per_base)
            self.reserve_quote += amount_in
            self.reserve_base -= amount_out
            return (True, amount_out, amount_in / amount_out)
        raise ValueError(f"unknown direction: {direction!r}")


def validate_r0_price_accuracy(
    observed_outputs: list[float],
    replayed_outputs: list[float],
    max_rel_error: float = 0.001,  # 0.1% target per todo.docx M6-01
) -> dict[str, object]:
    """Check R0 replay accuracy against on-chain observed swap outputs."""
    if len(observed_outputs) != len(replayed_outputs) or not observed_outputs:
        raise ValueError("observed and replayed lists must be non-empty and equal length")
    if any(not math.isfinite(x) or x <= 0 for x in observed_outputs):
        raise ValueError("observed outputs must be finite and positive")
    if any(not math.isfinite(x) or x <= 0 for x in replayed_outputs):
        raise ValueError("replayed outputs must be finite and positive")
    rel_errors = [
        abs(rep - obs) / obs for obs, rep in zip(observed_outputs, replayed_outputs)
    ]
    max_err = max(rel_errors)
    mean_err = sum(rel_errors) / len(rel_errors)
    return {
        "math_version": MATH_VERSION,
        "swaps_checked": len(rel_errors),
        "mean_rel_error": round(mean_err, 8),
        "max_rel_error": round(max_err, 8),
        "threshold": max_rel_error,
        "r0_pass": max_err < max_rel_error,
    }


def fba_uniform_clearing_price(
    pool: CPMMPool,
    *,
    base_to_quote_in: float,
    quote_to_base_in: float,
) -> float:
    """Return the one-price FBA clearing price for two-sided exact-input flow.

    Opposing orders cross internally. Any unmatched quantity is routed through
    the CPMM and the price is the average price of that residual pool trade.
    Inside the CPMM fee spread, all flow crosses internally at the net order
    ratio. This is an explicit simplified batch model; it does not infer an
    order-book demand curve from ``minimum_amount_out``.
    """
    x, y = pool.reserve_base, pool.reserve_quote
    if base_to_quote_in < 0 or quote_to_base_in < 0:
        raise ValueError("batch inputs cannot be negative")
    if base_to_quote_in == 0 and quote_to_base_in == 0:
        return pool.spot_price_quote_per_base

    gamma = 1.0 - pool.fee_bps / 10_000.0
    if base_to_quote_in == 0:
        # Quote-only residual is executed as one aggregate quote_to_base swap.
        return (y + gamma * quote_to_base_in) / (gamma * x)
    if quote_to_base_in == 0:
        # Base-only residual is executed as one aggregate base_to_quote swap.
        return gamma * y / (x + gamma * base_to_quote_in)

    net_order_ratio = quote_to_base_in / base_to_quote_in
    base_supply_price = gamma * (y + quote_to_base_in) / (x + gamma * base_to_quote_in)
    quote_supply_price = (y + gamma * quote_to_base_in) / (gamma * (x + base_to_quote_in))

    if net_order_ratio < base_supply_price:
        return base_supply_price
    if net_order_ratio > quote_supply_price:
        return quote_supply_price
    # Both sides clear without touching the AMM inside its fee spread.
    return net_order_ratio


def fba_swap_output(direction: str, amount_in: float, clearing_price: float) -> float:
    """Return a swap's output at a single quote-per-base clearing price.

    Fees on internally matched orders are intentionally excluded here: the
    model isolates the pre-fee uniform-price proposition. CPMM fees apply only
    to the unmatched net flow routed to the pool.
    """
    if amount_in < 0 or clearing_price <= 0:
        raise ValueError("amount_in must be nonnegative and clearing price positive")
    if direction == "base_to_quote":
        return amount_in * clearing_price
    if direction == "quote_to_base":
        return amount_in / clearing_price
    raise ValueError(f"unknown direction: {direction!r}")


def apply_fba_unmatched_net_flow(
    pool: CPMMPool,
    *,
    base_to_quote_in: float,
    quote_to_base_in: float,
    clearing_price: float,
    tolerance: float = 1e-7,
) -> None:
    """Apply only the unmatched batch flow to the CPMM pool state.

    The clearing-price construction makes the residual CPMM's average
    execution price equal ``clearing_price``. A mismatch raises instead of
    silently publishing a batch with inconsistent accounting.
    """
    if clearing_price <= 0:
        raise ValueError("clearing price must be positive")
    residual_base = base_to_quote_in - quote_to_base_in / clearing_price
    if residual_base > tolerance:
        ok, amount_out, _ = pool.swap("base_to_quote", residual_base)
        if not ok:
            raise ArithmeticError("unmatched base flow could not execute")
        realized = amount_out / residual_base
    else:
        residual_quote = quote_to_base_in - base_to_quote_in * clearing_price
        if residual_quote <= tolerance:
            return
        ok, amount_out, _ = pool.swap("quote_to_base", residual_quote)
        if not ok:
            raise ArithmeticError("unmatched quote flow could not execute")
        realized = residual_quote / amount_out
    if abs(realized - clearing_price) > max(tolerance, abs(clearing_price) * tolerance):
        raise ArithmeticError(
            f"batch clearing price {clearing_price} does not match residual CPMM price {realized}"
        )
