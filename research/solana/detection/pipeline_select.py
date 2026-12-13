"""One switch for the swap extractor and sandwich detector used by the downstream runners.

Environment:
  SOLMEV_PIPELINE  v1 (default, reproduces earlier results) or v2 (pool-vault extractor, per-pool rules)
  SOLMEV_PATTERNS  all (default) or a comma list such as H1,H2; other patterns are dropped after detection
"""
from __future__ import annotations

import os
from collections import defaultdict
from typing import Any

PIPELINE = os.environ.get("SOLMEV_PIPELINE", "v1")
_p = os.environ.get("SOLMEV_PATTERNS", "all")
PATTERNS = None if _p == "all" else frozenset(x.strip() for x in _p.split(","))
if PIPELINE not in ("v1", "v2") or (PATTERNS is not None and not (PATTERNS and PATTERNS <= {"H1", "H2", "H3"})):
    raise ValueError(f"bad SOLMEV_PIPELINE={PIPELINE!r} or SOLMEV_PATTERNS={_p!r}")

import m3_01_in_bundle as _m301  # noqa: E402
import m3_02_cross_slot as _m302  # noqa: E402

if PIPELINE == "v2":
    from m3_02_by_pool import BY_POOL_VERSION, detect_cross_slot_and_evasive_by_pool as _detect, group_by_pool
    from swap_extractor_v2 import EXTRACTOR_VERSION, extract_swaps_from_range_dir
else:
    BY_POOL_VERSION = None
    _detect = _m302.detect_cross_slot_and_evasive
    from swap_extractor import EXTRACTOR_VERSION, extract_swaps_from_range_dir

__all__ = ["extract_swaps_from_range_dir", "detect_cross_slot_and_evasive", "detect_in_bundle_sandwiches", "pipeline_info"]


def pipeline_info() -> dict[str, Any]:
    return {"pipeline": PIPELINE, "extractor": EXTRACTOR_VERSION, "rules": _m302.HEURISTIC_VERSION,
            "grouping": BY_POOL_VERSION or "mint_pair", "patterns": sorted(PATTERNS) if PATTERNS else "all"}


def detect_cross_slot_and_evasive(events, cfg=None):
    by_w, summary = _detect(events, cfg)
    if PATTERNS is not None:
        by_w = {w: [c for c in cs if c.pattern[:2] in PATTERNS] for w, cs in by_w.items()}
    return by_w, {**summary, "selection": pipeline_info()}


def detect_in_bundle_sandwiches(events, cfg=None):
    if PIPELINE == "v1":
        return _m301.detect_in_bundle_sandwiches(events, cfg)
    # Same rules, one pool at a time: triplets over different pools can only be rejected (R4).
    cases, n = [], defaultdict(int)
    for pevs in group_by_pool(events)[0].values():
        if len(pevs) < 3:
            continue
        cs, s = _m301.detect_in_bundle_sandwiches(pevs, cfg)
        cases += cs
        for k, v in s.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                n[k] += v
    cases.sort(key=lambda c: (c.slot, c.victim_tx_index, c.frontrun_tx_index, c.backrun_tx_index))
    return cases, {**n, "selection": pipeline_info()}
