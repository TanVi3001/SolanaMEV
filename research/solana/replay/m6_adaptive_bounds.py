"""Explicit adaptive attacker bounds for R1 (random permutation) and R3 (leader penalty).

Pure-stdlib module (no pyarrow/numpy) imported by both `run_step245_hpc_closure.py`
and unit tests without modifying `m6_replay_r0_r4.py`.
"""
from __future__ import annotations

import random

from m6_replay_r0_r4 import ReplaySlot, _execute_sequence


def evaluate_r1_adaptive(
    s: ReplaySlot,
    rng: random.Random,
) -> tuple[float, int, int]:
    """Adaptive attacker under R1 spreads legs across adjacent slots (t-1, t+1).

    Front-run executes in slot t-1 (before slot t) and back-run executes in slot
    t+1 (after slot t), while only interior victim/benign swaps are randomly
    permuted within slot t.
    """
    front = [sw for sw in s.swaps if sw.role == "attacker_front"]
    back = [sw for sw in s.swaps if sw.role == "attacker_back"]
    interior = [sw for sw in s.swaps if sw.role not in ("attacker_front", "attacker_back")]
    rng.shuffle(interior)
    return _execute_sequence(s.initial_pool, front + interior + back)


def evaluate_r3_adaptive(
    r3_static_red: float | None,
    anomalous_swap_share: float,
) -> float | None:
    """Adaptive attacker under R3 reroutes away from penalized top-decile leaders.

    If a fraction `1 - anomalous_swap_share` of retail order flow is hosted by
    non-penalized leaders, an operator routing across multiple leaders shifts
    its penalized capacity onto non-penalized leaders, leaving residual loss
    reduction `r3_static_red * anomalous_swap_share` (bounded in [0, r3_static_red]).
    """
    if r3_static_red is None:
        return None
    share = max(0.0, min(1.0, float(anomalous_swap_share)))
    return round(min(r3_static_red, r3_static_red * share), 2)
