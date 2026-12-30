"""M6-02..M6-05: Counterfactual replay simulator (R0-R4) & replay_frontier.csv exporter.

Implements bounded R0/R1 sequence replay and a simplified R2 CPMM/FBA model:
- R0: Observed slot ordering (baseline)
- R1: Uniform random in-slot transaction permutation (100 permutations/slot)
- R2: Frequent Batch Auctions (FBA) with uniform clearing price at w = 50/100/200/400 ms
- R3: not measured; the penalty function and targeting rule are unspecified
- R4: not measured; proposer flow shares and merge/latency inputs are absent

Adaptive best response remains blank until an explicit strategy set and optimizer
are available. The CSV writer checks the static/adaptive bound when both values
are supplied; it never fabricates an adaptive multiplier.

Exports `replay_frontier.csv` in the EXACT row order required by todo.docx Section 2:
  R0, R1, R3, R2(w50..w400), R4(k2..k8).
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from m6_pool_math import (
    CPMMPool,
    apply_fba_unmatched_net_flow,
    fba_swap_output,
    fba_uniform_clearing_price,
)

REPLAY_VERSION = "m6-replay-r0-r4-v1.1.0"


@dataclass(frozen=True)
class ReplaySwap:
    tx_id: str
    role: str            # "attacker_front" | "victim" | "attacker_back" | "benign"
    direction: str       # "base_to_quote" | "quote_to_base"
    amount_in: float
    min_amount_out: float
    arrival_ms: float = 0.0


@dataclass(frozen=True)
class ReplaySlot:
    slot: int
    initial_pool: CPMMPool
    swaps: list[ReplaySwap]
    is_anomalous_leader: bool = False


def _execute_sequence(pool: CPMMPool, seq: list[ReplaySwap]) -> tuple[float, int, int]:
    """Execute ordered swaps; return (victim_loss_quote, failed_count, total_count)."""
    sim = pool.clone()
    clean_pool = pool.clone()

    # Counterfactual no-attacker victim outputs
    clean_victim_out: dict[str, float] = {}
    for sw in seq:
        if sw.role in ("victim", "benign"):
            ok, out, _ = clean_pool.swap(sw.direction, sw.amount_in, 0.0)
            if sw.role == "victim" and ok:
                clean_victim_out[sw.tx_id] = out

    victim_loss = 0.0
    failed = 0
    for sw in seq:
        ok, out, _ = sim.swap(sw.direction, sw.amount_in, sw.min_amount_out)
        if not ok:
            failed += 1
            continue
        if sw.role == "victim" and sw.tx_id in clean_victim_out:
            victim_loss += max(0.0, clean_victim_out[sw.tx_id] - out)
    return victim_loss, failed, len(seq)


def _execute_fba_batch(
    pool: CPMMPool,
    clean_pool: CPMMPool,
    swaps: list[ReplaySwap],
) -> tuple[float, int, int]:
    """Settle one FBA batch, mutating both actual and no-attacker pool states.

    Orders failing their min-out at the first batch clearing price are removed;
    the price is recomputed for the remaining orders. The fixed-point rule is a
    deliberately explicit cancellation policy, not a full exchange auction.
    """
    if not swaps:
        return 0.0, 0, 0
    if len({sw.tx_id for sw in swaps}) != len(swaps):
        raise ValueError("tx_id must be unique within an FBA batch")
    clean_victim_out: dict[str, float] = {}
    for sw in sorted(swaps, key=lambda x: (x.arrival_ms, x.tx_id)):
        if sw.role not in ("victim", "benign"):
            continue
        ok, out, _ = clean_pool.swap(sw.direction, sw.amount_in, 0.0)
        if ok and sw.role == "victim":
            clean_victim_out[sw.tx_id] = out

    active = list(swaps)
    clearing_price: float | None = None
    outputs: dict[str, float] = {}
    for _ in range(len(swaps) + 1):
        if not active:
            break
        net_base_in = sum(s.amount_in for s in active if s.direction == "base_to_quote")
        net_quote_in = sum(s.amount_in for s in active if s.direction == "quote_to_base")
        clearing_price = fba_uniform_clearing_price(
            pool,
            base_to_quote_in=net_base_in,
            quote_to_base_in=net_quote_in,
        )
        outputs = {s.tx_id: fba_swap_output(s.direction, s.amount_in, clearing_price) for s in active}
        next_active = [s for s in active if outputs[s.tx_id] + 1e-12 >= s.min_amount_out]
        if len(next_active) == len(active):
            break
        active = next_active
    else:
        raise ArithmeticError("FBA min-out removal did not converge")

    failed = len(swaps) - len(active)
    if not active or clearing_price is None:
        return 0.0, failed, len(swaps)

    net_base_in = sum(s.amount_in for s in active if s.direction == "base_to_quote")
    net_quote_in = sum(s.amount_in for s in active if s.direction == "quote_to_base")
    clearing_price = fba_uniform_clearing_price(
        pool,
        base_to_quote_in=net_base_in,
        quote_to_base_in=net_quote_in,
    )
    apply_fba_unmatched_net_flow(
        pool,
        base_to_quote_in=net_base_in,
        quote_to_base_in=net_quote_in,
        clearing_price=clearing_price,
    )
    victim_loss = 0.0
    for sw in active:
        if sw.role == "victim" and sw.tx_id in clean_victim_out:
            victim_loss += max(0.0, clean_victim_out[sw.tx_id] - outputs[sw.tx_id])
    return victim_loss, failed, len(swaps)


def run_counterfactual_frontier(
    slots: list[ReplaySlot],
    *,
    r1_permutations: int = 100,
    seed: int = 20261127,
) -> list[dict[str, Any]]:
    """Run R0, R1, R3, R2(w50..w400), R4(k2..k8) and return replay_frontier rows."""
    rng = random.Random(seed)

    # --- R0: Observed order ---
    r0_loss = 0.0
    r0_fail = 0
    r0_total = 0
    for s in slots:
        loss, fail, tot = _execute_sequence(s.initial_pool, s.swaps)
        r0_loss += loss
        r0_fail += fail
        r0_total += tot

    def _pct_red(loss: float) -> float | None:
        if r0_loss <= 0:
            return None
        return round((1.0 - loss / r0_loss) * 100.0, 2)

    def _fail_pct(fail: int, tot: int) -> float | None:
        return round((fail / tot) * 100.0, 2) if tot > 0 else None

    rows: list[dict[str, Any]] = [
        {
            "rule": "R0",
            "param": "observed",
            "latency_ms": 0.0,
            "loss_red_static": 0.0,
            "loss_red_adaptive": 0.0,
            "fail_rate_pct": _fail_pct(r0_fail, r0_total),
        }
    ]

    # --- R1: Random in-slot permutations (100 perms/slot) ---
    r1_losses: list[float] = []
    r1_fails = 0
    r1_tots = 0
    for _ in range(r1_permutations):
        p_loss = 0.0
        for s in slots:
            perm = list(s.swaps)
            rng.shuffle(perm)
            loss, fail, tot = _execute_sequence(s.initial_pool, perm)
            p_loss += loss
            r1_fails += fail
            r1_tots += tot
        r1_losses.append(p_loss)
    r1_static_red = _pct_red(sum(r1_losses) / len(r1_losses))
    rows.append({
        "rule": "R1",
        "param": f"perm{r1_permutations}",
        "latency_ms": 0.0,
        "loss_red_static": r1_static_red,
        "loss_red_adaptive": None,
        "fail_rate_pct": _fail_pct(r1_fails, r1_tots),
    })

    # --- R3: leader reputation rule not numerically specified in the source ---
    rows.append({
        "rule": "R3",
        "param": "unspecified_penalty",
        "latency_ms": None,
        "loss_red_static": None,
        "loss_red_adaptive": None,
        "fail_rate_pct": None,
    })

    # --- R2: Frequent Batch Auctions (w = 50, 100, 200, 400 ms) ---
    for w_ms in (50, 100, 200, 400):
        r2_loss = 0.0
        r2_fail = 0
        r2_tot = 0
        for s in slots:
            # Partition slot swaps into time buckets of width w_ms
            buckets: dict[int, list[ReplaySwap]] = {}
            for sw in s.swaps:
                b_idx = int(sw.arrival_ms // w_ms)
                buckets.setdefault(b_idx, []).append(sw)
            for b_idx in sorted(buckets):
                # Carry state forward across batches; clean state receives only
                # victim/benign swaps in the same batch.
                if b_idx == min(buckets):
                    sim_pool = s.initial_pool.clone()
                    clean_pool = s.initial_pool.clone()
                loss, fail, tot = _execute_fba_batch(sim_pool, clean_pool, buckets[b_idx])
                r2_loss += loss
                r2_fail += fail
                r2_tot += tot
        st_red = _pct_red(r2_loss)
        rows.append({
            "rule": "R2",
            "param": f"w{w_ms}",
            "latency_ms": float(w_ms) / 2.0,
            "loss_red_static": st_red,
            "loss_red_adaptive": None,
            "fail_rate_pct": _fail_pct(r2_fail, r2_tot),
        })

    # R4 cannot be evaluated without proposer flow shares and a specified merge
    # rule. Do not substitute uniform random routing or invented latency.
    for k in (2, 4, 8):
        rows.append({
            "rule": "R4",
            "param": f"k{k}",
            "latency_ms": None,
            "loss_red_static": None,
            "loss_red_adaptive": None,
            "fail_rate_pct": None,
        })

    return rows


def write_replay_frontier_csv(rows: list[dict[str, Any]], path: Path) -> None:
    cols = ["rule", "param", "latency_ms", "loss_red_static", "loss_red_adaptive", "fail_rate_pct"]
    for row in rows:
        static = row.get("loss_red_static")
        adaptive = row.get("loss_red_adaptive")
        if static is not None and adaptive is not None and adaptive > static + 1e-9:
            raise ValueError("replay bounds violated: adaptive loss reduction exceeds static reduction")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in cols})
