"""Placebo for M3-02 rules: permute swap order inside each pool and recount cases.

A rule that detects front-running must find far more cases in the real order than after the order
is randomised. Swaps keep their wallet, direction and amounts; only (slot, tx_index) positions are
reassigned among the swaps of the same pool and range.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "detection"), str(ROOT / "validation")]
from m3_02_by_pool import group_by_pool  # noqa: E402
from m3_02_cross_slot import M302Config, detect_for_window  # noqa: E402
from swap_extractor_v2 import extract_swaps_from_range_dir  # noqa: E402

WINDOWS = (0, 1, 2, 4, 8)


def count(pools: dict, cfg: M302Config) -> Counter:
    vic: dict[tuple[int, str], set] = defaultdict(set)
    for p, ev in pools.items():
        if len(ev) < 3:
            continue
        for w in WINDOWS:
            for c in detect_for_window(ev, w, cfg):
                vic[(w, c.pattern[:2])].add((p, c.victim_sig))
    return Counter({k: len(v) for k, v in vic.items()})


def main() -> None:
    from validate_swap_extractor_v2 import ranges
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261212)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    cfg, real, fake = M302Config(), Counter(), [Counter() for _ in range(a.reps)]
    for n, (ep, rd, _) in enumerate(ranges()):
        ev, _ = extract_swaps_from_range_dir(rd)
        pools, _ = group_by_pool(ev)
        real += count(pools, cfg)
        for r in range(a.reps):
            rng = random.Random(f"{a.seed}:{n}:{r}")
            sh = {}
            for p, es in pools.items():
                o = list(es)
                rng.shuffle(o)
                sh[p] = [replace(x, slot=y.slot, tx_index=y.tx_index, signature=x.signature) for x, y in zip(o, es)]
            fake[r] += count(sh, cfg)
        print(ep, flush=True)
    rows = []
    for w in WINDOWS:
        for p in ("H1", "H2", "H3"):
            f = sorted(x[(w, p)] for x in fake)
            m = sum(f) / len(f)
            rows.append({"window": w, "pattern": p, "victims_real_order": real[(w, p)], "placebo_mean": round(m, 1),
                         "placebo_min": f[0], "placebo_max": f[-1], "ratio": round(real[(w, p)] / m, 2) if m else None})
            print(rows[-1])
    if a.out:
        a.out.write_text(json.dumps({"reps": a.reps, "seed": a.seed, "rows": rows}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
