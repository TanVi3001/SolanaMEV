#!/usr/bin/env python3
"""Early extension sample (validation/EARLY_SAMPLE_PLAN.md, 2026-12-15): 2,000 blocks of 64 slots, epochs 741..919.

Equal allocation across all 179 epochs (11 each, 12 in 31 epochs drawn at random); blocks uniform without replacement
within epoch; blocks of every earlier source-window plan excluded. Seed 20261215. No outcome data is read.
"""
import json, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; C = ROOT / "pipeline/configs"
OLD = [C / "m2-02/tier-b-bam-122026-source-windows.json", C / "m2-02/tier-b-ext-20261213-source-windows.json",
       C / "rq2-20261213/rq2-confirm-source-windows.json"]
OUT = C / "early-20261215/early-source-windows.json"; SEED, SL, EPS, N = 20261215, 64, 432000, 2000
def cfg(e):
    p = C / f"m2-02/epoch-{e}.json"
    return p if p.exists() else C / f"early-20261215/epoch-{e}.json"
def main():
    used = set()
    for f in OLD:
        for w in json.loads(f.read_text())["windows"]:
            for b in range((w["start_slot"] - w["epoch"] * EPS) // SL, (w["end_slot_exclusive"] - 1 - w["epoch"] * EPS) // SL + 1): used.add((w["epoch"], b))
    eps = list(range(741, 920)); assert all(cfg(e).exists() for e in eps)
    rng = random.Random(SEED); k, r = divmod(N, len(eps)); extra = set(rng.sample(eps, r)); W = []
    for e in eps:
        m = k + (e in extra); free = [b for b in range(EPS // SL) if (e, b) not in used]
        for b in sorted(rng.sample(free, m)):
            s = e * EPS + b * SL
            W.append({"window_id": f"early-e{e}-b{b:04d}", "cohort_id": "early-ext-20261215", "stratum": f"early-e{e}", "epoch": e,
                      "start_slot": s, "end_slot_exclusive": s + SL, "source_config": cfg(e).relative_to(ROOT).as_posix(),
                      "sampling_probability": round(m / len(free), 8), "sampling_cluster_id": f"e{e}-b{b:04d}"})
    txt = json.dumps({"schema_version": "j1.source-windows.v1", "plan_id": "early-ext-20261215", "sampling": {"design": __doc__.strip(),
        "seed": SEED, "cluster_slots": SL, "epochs": len(eps), "clusters": len(W), "excluded_blocks_in_range": sum(741 <= e <= 919 for e, _ in used)},
        "windows": W}, indent=1) + "\n"
    if OUT.exists() and OUT.read_text() != txt: raise SystemExit(f"different plan exists: {OUT}")
    OUT.write_text(txt, newline="\n"); print(len(W), "blocks;", len(eps), "epochs;", r, "epochs with", k + 1)
if __name__ == "__main__": main()
