"""M6-01: Constant-Product AMM (CPMM) & Bonding Curve pool-state simulator.

Reconstructs pre-slot vault reserves and executes ordered swaps with fee bps
and slippage protection, plus R0 baseline validation (target relative price
error < 0.1% = 0.001).
"""

from __future__ import annotations

from dataclasses import dataclass

MATH_VERSION = "m6-01-pool-math-v1.0.0"


@dataclass
class CPMMPool:
    """Constant-product AMM x * y = k with fee in basis points."""
    reserve_base: float
    reserve_quote: float
    fee_bps: float = 25.0  # 0.25% typical Raydium/Orca CPMM fee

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
    rel_errors = [
        abs(rep - obs) / obs if obs > 0 else 0.0
        for obs, rep in zip(observed_outputs, replayed_outputs)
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
