#!/usr/bin/env python3
"""Extension test for Tier B: 50 more 64-slot clusters in the same 40 epochs (seed 20261213).

Each new cluster is drawn uniformly, without replacement, from the 64-slot blocks of the 40 epochs that the 12/2026 plan
(14 per epoch, seed 20261127) did not use. Epochs have equal length, so every unused block has the same probability.
This is a throughput and cost test before a larger extension; it is not a new sampling design.
"""
import json, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; CFG = ROOT / "pipeline" / "configs" / "m2-02"
OLD = CFG / "tier-b-bam-122026-source-windows.json"; OUT = CFG / "tier-b-ext-20261213-source-windows.json"
SEED, N, SL = 20261213, 50, 64
def main():
    used = {(w["epoch"], (w["start_slot"])) for w in json.loads(OLD.read_text())["windows"]}
    pool = []; cfgs = {}
    for p in sorted(CFG.glob("epoch-*.json"), key=lambda p: int(p.stem.split("-")[1])):
        c = json.loads(p.read_text()); e, s0, s1 = int(c["epoch"]), int(c["start_slot"]), int(c["end_slot_exclusive"]); cfgs[e] = p
        pool += [(e, s0 + b * SL, b) for b in range((s1 - s0) // SL) if (e, s0 + b * SL) not in used]
    pick = sorted(random.Random(SEED).sample(pool, N))
    W = [{"window_id": f"tier-b-ext-e{e}-b{b:04d}", "cohort_id": "tier-b-ext-20261213", "stratum": f"tier-b-bam-e{e}", "epoch": e,
          "start_slot": s, "end_slot_exclusive": s + SL, "source_config": cfgs[e].relative_to(ROOT).as_posix(),
          "sampling_probability": round(N / len(pool), 8), "sampling_cluster_id": f"e{e}-b{b:04d}"} for e, s, b in pick]
    OUT.write_text(json.dumps({"schema_version": "j1.source-windows.v1", "plan_id": "m2-02-tier-b-ext-20261213",
        "sampling": {"design": __doc__.strip(), "seed": SEED, "clusters": N, "cluster_slots": SL, "eligible_unused_blocks": len(pool)},
        "windows": W}, indent=2) + "\n")
    print(len(W), "windows from", len(pool), "unused blocks ->", OUT)
if __name__ == "__main__": main()
