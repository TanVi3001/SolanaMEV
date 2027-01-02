#!/usr/bin/env python3
"""Score Completed N=30 Blinded Disagreement Audit on Overlap Epochs 946-990 (Tan Vi & Gia Bao).

Verifies SHA-256 pre-commitment of disagree_946_990_key.json before unblinding, then computes:
  1. Inter-annotator agreement (raw %, 3-class Cohen's kappa + 2,000-boot 95% CI,
     binary Cohen's kappa on decided cases + 95% CI) overall and per disagreement arm.
  2. Arm-level human confirmation rates (Tan Vi, Gia Bao, Unanimous, Wilson 95% CIs) across:
       - solmev_not_both_comparators (n = 10)
       - liu_p2_not_solmev (n = 10)
       - heimbach_h3_not_solmev (n = 10)
  3. Same-slot (slot_span == 0) vs cross-slot (slot_span > 0) human confirmation breakdown.
  4. Full row-by-row disagreement log and reason-code audit.
"""
from __future__ import annotations

import argparse
import collections as C
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import openpyxl
from scipy.stats import fisher_exact


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n <= 0:
        return None
    p = k / n
    den = 1.0 + z * z / n
    cen = (p + z * z / (2.0 * n)) / den
    rad = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / den
    return [round(max(0.0, cen - rad) * 100.0, 2), round(min(1.0, cen + rad) * 100.0, 2)]


def cohen_kappa(a: list[str], b: list[str], cats: tuple[str, ...]) -> float:
    n = len(a)
    if n == 0:
        return float("nan")
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    if abs(1.0 - pe) < 1e-12:
        return 1.0 if abs(po - 1.0) < 1e-12 else 0.0
    return (po - pe) / (1.0 - pe)


def kappa_with_ci(a: list[str], b: list[str], cats: tuple[str, ...], n_boot: int = 2000, seed: int = 20270102) -> dict:
    n = len(a)
    k0 = cohen_kappa(a, b, cats)
    raw = sum(1 for x, y in zip(a, b) if x == y)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        aa = [a[i] for i in idx]
        bb = [b[i] for i in idx]
        kv = cohen_kappa(aa, bb, cats)
        if math.isfinite(kv):
            boots.append(kv)
    ci = [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)] if boots else None
    return {
        "n": n,
        "raw_agree": f"{raw}/{n} ({100.0 * raw / max(1, n):.1f}%)",
        "kappa": round(k0, 4) if math.isfinite(k0) else None,
        "ci95": ci,
    }


def read_excel_labels(path: Path) -> dict[str, dict]:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["Cham_Mu_Bat_Dong_946_990"]
    out: dict[str, dict] = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        bid = str(row[0] or "").strip()
        if not bid.startswith("DIS_"):
            continue
        raw_lbl = row[9]
        if raw_lbl is None or str(raw_lbl).strip() == "":
            lbl = ""
        elif isinstance(raw_lbl, (int, float)) and int(raw_lbl) in (0, 1):
            lbl = str(int(raw_lbl))
        else:
            lbl = str(raw_lbl).strip()
        reason = str(row[10] or "").strip()
        notes = str(row[11] or "").strip()
        span_slots = int(row[3]) if row[3] is not None else 0
        out[bid] = {"label": lbl, "reason": reason, "notes": notes, "span_slots": span_slots}
    return out


def summarize_subset(bids: list[str], a1: dict[str, dict], a2: dict[str, dict], seed_off: int = 0) -> dict:
    n = len(bids)
    l1 = [a1[b]["label"] for b in bids]
    l2 = [a2[b]["label"] for b in bids]
    p1 = sum(x == "1" for x in l1)
    p2 = sum(x == "1" for x in l2)
    u_pos = sum(x == "1" and y == "1" for x, y in zip(l1, l2))
    u_neg = sum(x == "0" and y == "0" for x, y in zip(l1, l2))
    any_pos = sum(x == "1" or y == "1" for x, y in zip(l1, l2))
    dec_1 = [x for x, y in zip(l1, l2) if x in ("0", "1") and y in ("0", "1")]
    dec_2 = [y for x, y in zip(l1, l2) if x in ("0", "1") and y in ("0", "1")]
    return {
        "n": n,
        "a1_pos": p1,
        "a1_pos_pct": round(100.0 * p1 / max(1, n), 2),
        "a1_wilson95_pct": wilson_ci(p1, n),
        "a2_pos": p2,
        "a2_pos_pct": round(100.0 * p2 / max(1, n), 2),
        "a2_wilson95_pct": wilson_ci(p2, n),
        "unanimous_pos": u_pos,
        "unanimous_pos_pct": round(100.0 * u_pos / max(1, n), 2),
        "unanimous_pos_wilson95_pct": wilson_ci(u_pos, n),
        "unanimous_neg": u_neg,
        "unanimous_neg_pct": round(100.0 * u_neg / max(1, n), 2),
        "any_pos": any_pos,
        "kappa_3class": kappa_with_ci(l1, l2, ("0", "1", "?"), seed=20270102 + seed_off),
        "kappa_binary_decided": kappa_with_ci(dec_1, dec_2, ("0", "1"), seed=20270202 + seed_off),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Score N=30 blinded disagreement audit (946-990).")
    ap.add_argument("--tanvi-xlsx", type=Path, required=True)
    ap.add_argument("--giabao-xlsx", type=Path, required=True)
    ap.add_argument("--key-json", type=Path, required=True)
    ap.add_argument("--key-sha256", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    args = ap.parse_args()

    # 1. Verify SHA-256 pre-commitment before unblinding
    got_sha = hashlib.sha256(args.key_json.read_bytes()).hexdigest()
    exp_sha = args.key_sha256.read_text(encoding="utf-8").strip().split()[0]
    if got_sha != exp_sha:
        raise SystemExit(f"SHA-256 MISMATCH! got={got_sha} expected={exp_sha}")

    key = json.loads(args.key_json.read_text(encoding="utf-8"))
    kmap: dict[str, dict] = key["items"]
    a1 = read_excel_labels(args.tanvi_xlsx)
    a2 = read_excel_labels(args.giabao_xlsx)

    bids = sorted(kmap.keys())
    for b in bids:
        if b not in a1 or a1[b]["label"] not in ("0", "1", "?"):
            raise SystemExit(f"Invalid/missing Tan Vi label for {b}: {a1.get(b)}")
        if b not in a2 or a2[b]["label"] not in ("0", "1", "?"):
            raise SystemExit(f"Invalid/missing Gia Bao label for {b}: {a2.get(b)}")

    arms_map: dict[str, list[str]] = C.defaultdict(list)
    for b in bids:
        arms_map[kmap[b]["disagreement_arm"]].append(b)

    in_slot = [b for b in bids if a1[b]["span_slots"] == 0]
    cross_slot = [b for b in bids if a1[b]["span_slots"] > 0]

    arms_res = {}
    for i, arm in enumerate(("solmev_not_both_comparators", "liu_p2_not_solmev", "heimbach_h3_not_solmev")):
        arms_res[arm] = summarize_subset(arms_map[arm], a1, a2, seed_off=10 * (i + 1))

    # Pairwise Fisher tests (unanimous positives)
    def arm_fisher(a_name: str, b_name: str) -> float:
        x = arms_res[a_name]
        y = arms_res[b_name]
        _, p = fisher_exact([[x["unanimous_pos"], x["n"] - x["unanimous_pos"]],
                             [y["unanimous_pos"], y["n"] - y["unanimous_pos"]]])
        return round(float(p), 5)

    disagreements = []
    for b in bids:
        if a1[b]["label"] != a2[b]["label"]:
            it = kmap[b]
            disagreements.append({
                "blind_id": b,
                "arm": it["disagreement_arm"],
                "venue": it.get("venue"),
                "span_slots": a1[b]["span_slots"],
                "tx_span": it.get("tx_span"),
                "slot_pool_swaps": it.get("slot_pool_swaps"),
                "tanvi": a1[b]["label"],
                "tanvi_reason": a1[b]["reason"],
                "giabao": a2[b]["label"],
                "giabao_reason": a2[b]["reason"],
            })

    out = {
        "version": "disagree-946-990-results-v6-20270102",
        "key_sha256_verified": got_sha,
        "overall_30": summarize_subset(bids, a1, a2, seed_off=0),
        "arms": arms_res,
        "by_slot_span": {
            "in_slot_span0": summarize_subset(in_slot, a1, a2, seed_off=50),
            "cross_slot_span_gt0": summarize_subset(cross_slot, a1, a2, seed_off=60),
        },
        "fisher_unanimous_pos_p": {
            "solmev_vs_liu_p2": arm_fisher("solmev_not_both_comparators", "liu_p2_not_solmev"),
            "solmev_vs_heim_h3": arm_fisher("solmev_not_both_comparators", "heimbach_h3_not_solmev"),
            "liu_p2_vs_heim_h3": arm_fisher("liu_p2_not_solmev", "heimbach_h3_not_solmev"),
        },
        "reason_counts": {
            "tanvi": dict(C.Counter(a1[b]["reason"] for b in bids)),
            "giabao": dict(C.Counter(a2[b]["reason"] for b in bids)),
        },
        "disagreements": disagreements,
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
