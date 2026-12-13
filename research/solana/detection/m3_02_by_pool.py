"""Run the unchanged M3-02 rules inside each pool (paper, Algorithm 1: "swaps on pool P").

m3_02_cross_slot groups swaps by token pair because extractor v1 rarely knew the pool. With pool
ids from extractor v2 that grouping loses cases: the rule examines only the earliest victim of the
pair and gives up when that victim traded in another pool. Grouping by pool removes the problem
without touching any threshold. Events without a pool are ignored and counted.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict

from m3_02_cross_slot import HEURISTIC_VERSION, CrossSlotCase, M302Config, detect_for_window
from swap_extractor import SwapEvent

BY_POOL_VERSION = "m3-02-by-pool-v1.0.0"


def group_by_pool(events: list[SwapEvent]) -> tuple[dict[str, list[SwapEvent]], int]:
    pools: dict[str, list[SwapEvent]] = defaultdict(list)
    missing = 0
    for e in events:
        if e.pool:
            pools[e.pool].append(e)
        else:
            missing += 1
    return pools, missing


def detect_cross_slot_and_evasive_by_pool(
    events: list[SwapEvent], cfg: M302Config | None = None,
) -> tuple[dict[int, list[CrossSlotCase]], dict]:
    """Same return shape as m3_02_cross_slot.detect_cross_slot_and_evasive."""
    cfg = cfg or M302Config()
    pools, missing = group_by_pool(events)
    out: dict[int, list[CrossSlotCase]] = {w: [] for w in cfg.windows}
    for pevs in pools.values():
        if len(pevs) < 3:
            continue
        for w in cfg.windows:
            out[w] += detect_for_window(pevs, w, cfg)
    for cases in out.values():
        cases.sort(key=lambda c: (c.victim_slot, c.frontrun_slot, c.victim_sig, c.frontrun_sigs, c.backrun_sigs))
    return out, {
        "heuristic_version": HEURISTIC_VERSION, "grouping_version": BY_POOL_VERSION, "config": asdict(cfg),
        "input_swap_events": len(events), "events_without_pool": missing, "pools": len(pools),
        "by_window": {f"W={w}": {"total": len(c), **{p: sum(x.pattern == p for x in c) for p in
                      ("H1_same_wallet", "H2_split_leg", "H3_evasive_multi_wallet")}} for w, c in out.items()},
    }
