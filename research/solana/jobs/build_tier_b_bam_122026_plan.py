#!/usr/bin/env python3
"""Build Tier-B BAM 12/2026 source-windows manifest (14 x 64-slot clusters per epoch).

Implements Bước 1 of todo.docx (12/2026 spec):
- 40 verified Tier-B epochs in `pipeline/configs/m2-02/epoch-*.json` (e741..e1072)
- 14 non-overlapping 64-slot clusters per epoch (= 896 slots/epoch, ~0.207% of 432,000)
- Deterministic seed = 20261127 (recorded in VERSIONS.md)
- Compatible with `j1_jobs.py plan --unit-slots 64 --max-ranges-per-unit 14` -> 40 Slurm array tasks (1 epoch/task).
"""

from __future__ import annotations

import json
import random
from pathlib import Path

SOLANA_ROOT = Path(__file__).resolve().parents[1]
M202_DIR = SOLANA_ROOT / "pipeline" / "configs" / "m2-02"
OUT_PATH = M202_DIR / "tier-b-bam-122026-source-windows.json"

SEED = 20261127
CLUSTERS_PER_EPOCH = 14
CLUSTER_SLOTS = 64


def main() -> int:
    rng = random.Random(SEED)
    cfg_files = sorted(M202_DIR.glob("epoch-*.json"), key=lambda p: int(p.stem.split("-")[1]))
    assert cfg_files, f"No epoch-*.json found in {M202_DIR}"

    windows = []
    for cfg_path in cfg_files:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        epoch = int(cfg["epoch"])
        start = int(cfg["start_slot"])
        end = int(cfg["end_slot_exclusive"])
        n_blocks = (end - start) // CLUSTER_SLOTS
        chosen_blocks = sorted(rng.sample(range(n_blocks), CLUSTERS_PER_EPOCH))
        prob = round((CLUSTERS_PER_EPOCH * CLUSTER_SLOTS) / (end - start), 6)
        rel_cfg = cfg_path.relative_to(SOLANA_ROOT).as_posix()

        for idx, blk in enumerate(chosen_blocks):
            c_start = start + blk * CLUSTER_SLOTS
            c_end = c_start + CLUSTER_SLOTS
            windows.append({
                "window_id": f"tier-b-bam-e{epoch}-c{idx:02d}",
                "cohort_id": "tier-b-bam-122026",
                "stratum": f"tier-b-bam-e{epoch}",
                "epoch": epoch,
                "start_slot": c_start,
                "end_slot_exclusive": c_end,
                "source_config": rel_cfg,
                "sampling_probability": prob,
                "sampling_cluster_id": f"e{epoch}-b{blk:04d}",
            })

    payload = {
        "schema_version": "j1.source-windows.v1",
        "plan_id": "m2-02-tier-b-bam-122026",
        "sampling": {
            "design": "Tier-B BAM 12/2026 spec: 14 non-overlapping 64-slot clusters (896 slots) per epoch across 40 epochs (e741..e1072) for staggered DiD (Fig. 2). Interior slots [8..55] per Lemma 1.",
            "seed": SEED,
            "clusters_per_epoch": CLUSTERS_PER_EPOCH,
            "cluster_slots": CLUSTER_SLOTS,
            "epochs_count": len(cfg_files),
            "total_slots": len(windows) * CLUSTER_SLOTS,
        },
        "windows": windows,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(windows)} cluster windows ({len(cfg_files)} epochs, {len(windows)*CLUSTER_SLOTS:,} slots) -> {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
