"""Counterfactual replay of R4: multiple concurrent proposers (MCP).

Pure-stdlib module used by `jobs/run_step245_hpc_closure.py` (v1.1.0+).

Model, following the hiding property of MCP (Garimidi, Neuder and Roughgarden):
  * A slot has k concurrent proposers with weights w_1..w_k (empirical leader
    slot shares of the top-k validators, renormalised).
  * Every non-attacker transaction (victim or benign) is sent to one proposer,
    drawn independently with probability w_j.
  * The attacker colludes with one proposer `a` and sees only the transactions
    sent to `a` before the proposers commit. It inserts its front- and back-run
    legs into block `a` only if at least one victim was sent to `a`; otherwise
    it does not trade.
  * The executed order is the concatenation of the k blocks in a uniformly
    random block order (unpredictable at commit time); each block keeps the
    observed arrival order of its transactions.
  * The merged sequence is executed on the reconstructed CPMM pool with the
    same executor as R0, so victim loss, min-out failures and pool-state
    effects of interleaved blocks are measured, not assumed.

Static attacker: `a` is drawn with probability w_a (no choice of proposer).
Adaptive attacker: picks the proposer that maximises its expected extraction in
that slot (evaluated over the same Monte Carlo draws), which includes the
largest-weight proposer.

Latency is not modelled; callers should report it as unavailable.
"""
from __future__ import annotations

import random

from m6_replay_r0_r4 import ReplaySlot, ReplaySwap, _execute_sequence

MCP_REPLAY_VERSION = "m6-mcp-replay-v1.0.0"
ATTACKER_ROLES = ("attacker_front", "attacker_back")


def _draw(weights: list[float], rng: random.Random) -> int:
    u = rng.random()
    acc = 0.0
    for j, w in enumerate(weights):
        acc += w
        if u < acc:
            return j
    return len(weights) - 1


def _merged_sequence(
    s: ReplaySlot,
    routing: list[int],
    attacker_proposer: int,
    block_order: list[int],
) -> list[ReplaySwap]:
    """Build the executed order for one routing draw.

    `routing[i]` is the proposer of the i-th non-attacker swap of the slot.
    """
    k = len(block_order)
    blocks: list[list[ReplaySwap]] = [[] for _ in range(k)]
    victim_visible = False
    i = 0
    for sw in s.swaps:
        if sw.role in ATTACKER_ROLES:
            continue
        j = routing[i]
        i += 1
        if j == attacker_proposer and sw.role == "victim":
            victim_visible = True
    i = 0
    for sw in s.swaps:
        if sw.role in ATTACKER_ROLES:
            # Legs keep their observed position inside the attacker's block.
            if victim_visible:
                blocks[attacker_proposer].append(sw)
            continue
        blocks[routing[i]].append(sw)
        i += 1
    seq: list[ReplaySwap] = []
    for j in block_order:
        seq.extend(blocks[j])
    return seq


def evaluate_mcp_slot(
    s: ReplaySlot,
    weights: list[float],
    rng: random.Random,
    draws: int = 100,
) -> dict[str, float]:
    """Return mean victim loss under static and adaptive attackers for one slot.

    Keys: loss_static, loss_adaptive, fail, total (fail/total summed over the
    static draws), best_proposer (index chosen by the adaptive attacker).
    """
    k = len(weights)
    n_other = sum(1 for sw in s.swaps if sw.role not in ATTACKER_ROLES)
    loss_static = 0.0
    loss_by_prop = [0.0] * k
    fail = 0
    total = 0
    for _ in range(draws):
        routing = [_draw(weights, rng) for _ in range(n_other)]
        order = list(range(k))
        rng.shuffle(order)
        a = _draw(weights, rng)
        l_st, f_st, t_st = _execute_sequence(s.initial_pool, _merged_sequence(s, routing, a, order))
        loss_static += l_st
        fail += f_st
        total += t_st
        # Same routing and block order, every possible colluding proposer.
        for j in range(k):
            l_j = l_st if j == a else _execute_sequence(
                s.initial_pool, _merged_sequence(s, routing, j, order)
            )[0]
            loss_by_prop[j] += l_j
    loss_static /= float(draws)
    means = [v / float(draws) for v in loss_by_prop]
    best = max(range(k), key=lambda j: means[j])
    return {
        "loss_static": loss_static,
        "loss_adaptive": max(loss_static, means[best]),
        "fail": float(fail),
        "total": float(total),
        "best_proposer": float(best),
    }
