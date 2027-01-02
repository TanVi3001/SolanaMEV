#!/usr/bin/env python3
"""Confirmatory RQ2 sample (ANALYSIS_PLAN.md, 2026-12-13): 64-slot blocks, epochs 940..963 (2,000) and 964..1084 (8,000).

Equal allocation across the available epochs of each stratum, remainder to epochs drawn at random; blocks uniform without
replacement within epoch; blocks of the exploratory plans excluded. Seed 20261214.
"""
import json, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; C = ROOT / "pipeline/configs"
OLD = [C / "m2-02/tier-b-bam-122026-source-windows.json", C / "m2-02/tier-b-ext-20261213-source-windows.json"]
OUT = C / "rq2-20261213/rq2-confirm-source-windows.json"; SEED, SL, EPS = 20261214, 64, 432000
STRATA = (("pre", range(940, 964), 2000), ("post", range(964, 1085), 8000))
def cfg(e):
    for p in (C / f"m2-02/epoch-{e}.json", C / f"rq2-20261213/epoch-{e}.json"):
        if p.exists(): return p
def main():
    used = {(w["epoch"], w["start_slot"]) for f in OLD for w in json.loads(f.read_text())["windows"]}
    rng = random.Random(SEED); W = []; summary = {}
    for name, eps, n in STRATA:
        av = [e for e in eps if cfg(e)]; k, r = divmod(n, len(av)); extra = set(rng.sample(av, r))
        summary[name] = {"epochs_available": len(av), "epochs_missing": [e for e in eps if not cfg(e)], "clusters": n}
        for e in av:
            m = k + (e in extra); free = [b for b in range(EPS // SL) if (e, e * EPS + b * SL) not in used]
            for b in sorted(rng.sample(free, m)):
                W.append({"window_id": f"rq2c-e{e}-b{b:04d}", "cohort_id": "rq2-confirm-20261213", "stratum": f"rq2c-{name}-e{e}",
                          "epoch": e, "start_slot": e * EPS + b * SL, "end_slot_exclusive": e * EPS + (b + 1) * SL,
                          "source_config": cfg(e).relative_to(ROOT).as_posix(), "sampling_probability": round(m / len(free), 8),
                          "sampling_cluster_id": f"e{e}-b{b:04d}"})
    OUT.write_text(json.dumps({"schema_version": "j1.source-windows.v1", "plan_id": "rq2-confirm-20261213",
        "sampling": {"design": __doc__.strip(), "seed": SEED, "cluster_slots": SL, "strata": summary}, "windows": W}, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(W), summary)
if __name__ == "__main__": main()
