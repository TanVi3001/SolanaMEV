#!/usr/bin/env python3
"""CPU rule-based heuristic baseline for Table VI (`fp_heur_*`).

Evaluates a transparent, non-learned domain-heuristic bot score on the exact
same M5 graph bundle schema, 4 OOD/temporal splits, 5 seeds, and metric helpers
as `m5_gpu_trainer.py` (v3.1.0). Since v1.1.0 the train/test masks come from
`m5_gpu_trainer.make_split_masks`, so the run needs numpy and torch importable.

Outputs:
  - `table4_heuristic_results.json` (+ `.sha256`)
  - `step3_m5_heur_real.jsonl` (+ `.sha256`) with the 4 approved paper keys:
      `fp_heur_in`, `fp_heur_ood`, `fp_heur_unseen`, `fp_heur_f1`.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import platform
import random
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SOLANA_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SOLANA_ROOT.parents[1]
sys.path.insert(0, str(SOLANA_ROOT / "fingerprint"))

from m5_02_to_05_eval_harness import (  # noqa: E402
    DEFAULT_SEEDS,
    OOD_SPLITS,
    assert_temporal_split_no_leakage,
    compute_auprc,
    compute_macro_f1_and_recall,
    mean_and_ci95,
)

RUNNER_VERSION = "m5-heuristic-baseline-v1.1.0"

# Signed domain-prior weights over the 12 tabular wallet features (no ML fitting):
#   0: +log1p(seq_len)      (high tx activity)
#   1: -mean(delta_slot)    (tight inter-slot cadence)
#   2: -mean(tx_idx_norm)   (top-of-block placement)
#   3: +mean(log_fee)       (elevated priority fee)
#   9: +log1p(pool_deg)     (broad pool targeting)
#  10: +log1p(tip_deg)      (Jito tip-account interaction)
HEURISTIC_FEATURE_SIGNS: tuple[tuple[int, float], ...] = (
    (0, +1.0),
    (1, -1.0),
    (2, -1.0),
    (3, +1.0),
    (9, +1.0),
    (10, +1.0),
)


def _git_short_head() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except Exception:
        return "unknown"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(len(s) - 1, lo + 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def load_graph_bundle(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rb") as gz:
        return json.loads(gz.read().decode("utf-8"))


def make_synthetic_bundle() -> dict[str, Any]:
    """Deterministic 240-wallet synthetic bundle matching `m5_gpu_trainer.py`."""
    rng = random.Random(20261127)
    n_wallets = 240
    node_to_idx = {
        "wallet": {f"W{i:04d}": i for i in range(n_wallets)},
        "program": {f"P{i}": i for i in range(6)},
        "pool": {f"PL{i}": i for i in range(18)},
        "tip_account": {f"T{i}": i for i in range(4)},
        "funder": {f"F{i}": i for i in range(16)},
    }
    edges: dict[str, list[list[Any]]] = {
        "wallet__invoke__program": [],
        "wallet__swap__pool": [],
        "wallet__tip__tip_account": [],
        "funder__fund__wallet": [],
    }
    wallet_sequences: dict[str, list[list[float]]] = {}
    wallet_labels: dict[str, int] = {}
    wallet_min_slot: dict[str, int] = {}
    wallet_max_slot: dict[str, int] = {}

    for i in range(n_wallets):
        w = f"W{i:04d}"
        is_bot = 1 if i < 60 else 0
        wallet_labels[w] = is_bot
        base_slot = 459_648_000 + (i % 12) * 500 + (3000 if i % 4 == 0 else 0)
        wallet_min_slot[w] = base_slot
        wallet_max_slot[w] = base_slot + 20
        seq_len = rng.randint(4, 10)
        seq = []
        for s in range(seq_len):
            sl = base_slot + s * (1 if is_bot else rng.randint(3, 12))
            seq.append([
                float(1 if (is_bot and s > 0) else rng.randint(2, 15)),
                float(rng.randint(1, 50) if is_bot else rng.randint(100, 1800)) / 2000.0,
                math.log1p(rng.randint(50_000, 500_000) if is_bot else rng.randint(5_000, 20_000)),
                0.0,
                float(sl),
            ])
            edges["wallet__invoke__program"].append([i, rng.randrange(2 if is_bot else 6), sl, 1.0])
            edges["wallet__swap__pool"].append([i, rng.randrange(4 if is_bot else 18), sl, 1.0])
            if is_bot:
                edges["wallet__tip__tip_account"].append([i, rng.randrange(4), sl, 10.5])
                edges["funder__fund__wallet"].append([i % 4, i, sl, 14.0])
            elif rng.random() < 0.2:
                edges["funder__fund__wallet"].append([4 + rng.randrange(12), i, sl, 11.0])
        wallet_sequences[str(i)] = seq

    return {
        "schema_version": "solanamev.m5_graph_bundle.synthetic_smoke.v1",
        "node_to_idx": node_to_idx,
        "edges": edges,
        "wallet_sequences": wallet_sequences,
        "wallet_labels": wallet_labels,
        "wallet_min_slot": wallet_min_slot,
        "wallet_max_slot": wallet_max_slot,
    }


def extract_wallet_table(bundle: dict[str, Any], max_seq_len: int = 32) -> dict[str, Any]:
    wallet_map: dict[str, int] = bundle["node_to_idx"]["wallet"]
    n_wallets = len(wallet_map)
    idx_to_wallet = [""] * n_wallets
    for addr, idx in wallet_map.items():
        idx_to_wallet[int(idx)] = addr

    y = [int(bundle["wallet_labels"].get(idx_to_wallet[i], 0)) for i in range(n_wallets)]
    min_slots = [int(bundle["wallet_min_slot"].get(idx_to_wallet[i], 0)) for i in range(n_wallets)]
    max_slots = [int(bundle["wallet_max_slot"].get(idx_to_wallet[i], 0)) for i in range(n_wallets)]

    seq_lens = [0.0] * n_wallets
    tab_feats: list[list[float]] = [[0.0] * 12 for _ in range(n_wallets)]
    raw_seqs = bundle["wallet_sequences"]
    for i in range(n_wallets):
        rows = raw_seqs.get(str(i), [])
        if not rows:
            continue
        seq_lens[i] = float(len(rows))
        tail = rows[-max_seq_len:]
        L = len(tail)
        tab_feats[i][0] = math.log1p(len(rows))
        for c in range(4):
            vals = [float(r[c]) for r in tail]
            mu = sum(vals) / float(L)
            var = sum((v - mu) ** 2 for v in vals) / float(L)
            tab_feats[i][1 + c] = mu
            tab_feats[i][5 + c] = math.sqrt(var)

    pool_deg = [0.0] * n_wallets
    tip_deg = [0.0] * n_wallets
    fund_deg = [0.0] * n_wallets
    for s_idx, *_ in bundle["edges"].get("wallet__swap__pool", []):
        pool_deg[int(s_idx)] += 1.0
    for s_idx, *_ in bundle["edges"].get("wallet__tip__tip_account", []):
        tip_deg[int(s_idx)] += 1.0
    for _s_idx, d_idx, *_ in bundle["edges"].get("funder__fund__wallet", []):
        fund_deg[int(d_idx)] += 1.0

    for i in range(n_wallets):
        tab_feats[i][9] = math.log1p(pool_deg[i])
        tab_feats[i][10] = math.log1p(tip_deg[i])
        tab_feats[i][11] = math.log1p(fund_deg[i])

    return {
        "n_wallets": n_wallets,
        "y": y,
        "min_slots": min_slots,
        "max_slots": max_slots,
        "seq_lens": seq_lens,
        "tab_feats": tab_feats,
        "pool_deg": pool_deg,
        "tip_deg": tip_deg,
        "fund_deg": fund_deg,
    }


def _withhold_pattern_split(
    y: list[int],
    cand_mask: list[bool],
    rng: random.Random,
) -> tuple[list[int], list[int]] | None:
    n = len(y)
    cand_pos = [i for i in range(n) if cand_mask[i] and y[i] == 1]
    other_pos = [i for i in range(n) if (not cand_mask[i]) and y[i] == 1]
    if len(cand_pos) < 5 or len(other_pos) < 5:
        return None
    neg_ids = [i for i in range(n) if y[i] == 0]
    rng.shuffle(neg_ids)
    cut_neg = int(0.70 * len(neg_ids))
    tr_idx = sorted(other_pos + neg_ids[:cut_neg])
    te_idx = sorted(cand_pos + neg_ids[cut_neg:])
    return tr_idx, te_idx


def build_split_indices(
    data: dict[str, Any],
    split_name: str,
    seed: int,
) -> tuple[list[int], list[int]]:
    n = data["n_wallets"]
    y = data["y"]
    min_slots = data["min_slots"]
    max_slots = data["max_slots"]
    rng = random.Random(seed)

    if split_name in ("in_distribution_temporal", "ood_before_after_protocol_upgrade"):
        q = 0.70 if split_name == "in_distribution_temporal" else 0.75
        cutoff = int(_quantile([float(v) for v in max_slots], q))
        tr_idx = [i for i in range(n) if max_slots[i] <= cutoff]
        te_idx = [i for i in range(n) if min_slots[i] > cutoff]
        if len(tr_idx) >= 10 and len(te_idx) >= 10:
            assert_temporal_split_no_leakage(
                max(max_slots[i] for i in tr_idx),
                min(min_slots[i] for i in te_idx),
            )
            return tr_idx, te_idx
        order = sorted(range(n), key=lambda i: min_slots[i])
        cut_pos = max(10, int(q * n))
        return order[:cut_pos], order[cut_pos:]

    if split_name == "ood_leave_one_pattern_out":
        seq_lens = data["seq_lens"]
        q90 = max(5.0, _quantile(seq_lens, 0.90))
        q80 = max(2.0, _quantile(seq_lens, 0.80))
        candidates = [
            [v > 0.0 for v in data["tip_deg"]],
            [v >= q90 for v in seq_lens],
            [v >= q80 for v in seq_lens],
        ]
    else:
        pool_deg = data["pool_deg"]
        q85 = max(2.0, _quantile(pool_deg, 0.85))
        candidates = [
            [v > 0.0 for v in data["fund_deg"]],
            [v >= 3.0 for v in pool_deg],
            [v >= q85 for v in pool_deg],
        ]

    for cand in candidates:
        res = _withhold_pattern_split(y, cand, rng)
        if res is not None:
            return res

    ids = list(range(n))
    rng.shuffle(ids)
    cut = int(0.70 * n)
    return ids[:cut], ids[cut:]


def _split_train_val(tr_idx: list[int], y: list[int], seed: int, val_frac: float = 0.15) -> tuple[list[int], list[int]]:
    rng = random.Random(seed + 1009)
    pos = [i for i in tr_idx if y[i] == 1]
    neg = [i for i in tr_idx if y[i] == 0]
    rng.shuffle(pos)
    rng.shuffle(neg)
    n_vp = max(1, int(len(pos) * val_frac)) if len(pos) >= 2 else 0
    n_vn = max(1, int(len(neg) * val_frac)) if len(neg) >= 2 else 0
    val_set = set(pos[:n_vp] + neg[:n_vn])
    fit_idx = [i for i in tr_idx if i not in val_set]
    val_idx = sorted(val_set)
    if len(fit_idx) < 5 or len(val_idx) < 2:
        return tr_idx, tr_idx
    return fit_idx, val_idx


def _m5_split_api():
    """Import the exact split helpers of m5_gpu_trainer (needs numpy/torch)."""
    sys.path.insert(0, str(SOLANA_ROOT / "jobs" / "kaggle"))
    import numpy as np  # noqa: PLC0415
    from m5_gpu_trainer import _split_train_val as m5_tv  # noqa: PLC0415
    from m5_gpu_trainer import make_split_masks  # noqa: PLC0415
    return np, make_split_masks, m5_tv


def build_split_indices_m5(data: dict[str, Any], split_name: str, seed: int) -> tuple[list[int], list[int]]:
    """v1.1.0: same train/test masks as the neural models (m5_gpu_trainer.make_split_masks).

    v1.0.0 used build_split_indices(), whose held-out splits put only the group's
    positives plus 30% of all negatives in the test set; that test set differs
    from the one every other Table VI model is scored on.
    """
    np, make_split_masks, _ = _m5_split_api()
    arr = {
        "n_wallets": data["n_wallets"],
        "y": np.asarray(data["y"], dtype=np.int64),
        "min_slots": np.asarray(data["min_slots"], dtype=np.int64),
        "max_slots": np.asarray(data["max_slots"], dtype=np.int64),
        "seq_lens": np.asarray(data["seq_lens"], dtype=np.float64),
        "pool_deg": np.asarray(data["pool_deg"], dtype=np.float64),
        "tip_deg": np.asarray(data["tip_deg"], dtype=np.float64),
        "fund_deg": np.asarray(data["fund_deg"], dtype=np.float64),
    }
    tr, te = make_split_masks(arr, split_name, seed)
    return [int(i) for i in np.where(tr)[0]], [int(i) for i in np.where(te)[0]]


def _split_train_val_m5(tr_idx: list[int], y: list[int], seed: int) -> tuple[list[int], list[int]]:
    np, _, m5_tv = _m5_split_api()
    n = len(y)
    mask = np.zeros(n, dtype=bool)
    mask[tr_idx] = True
    fit, val = m5_tv(mask, np.asarray(y, dtype=np.int64), seed)
    return [int(i) for i in np.where(fit)[0]], [int(i) for i in np.where(val)[0]]


def _tune_threshold(y_val: list[int], scores_val: list[float]) -> float:
    best_thr, best_f1 = 0.5, -1.0
    for thr in (0.15, 0.25, 0.35, 0.45, 0.50, 0.60, 0.70, 0.80, 0.88, 0.94):
        preds = [1 if s >= thr else 0 for s in scores_val]
        f1 = compute_macro_f1_and_recall(y_val, preds)["macro_f1"]
        if f1 > best_f1:
            best_f1, best_thr = f1, thr
    return best_thr


def score_heuristic(
    tab_feats: list[list[float]],
    fit_idx: list[int],
) -> list[float]:
    """Compute leak-free z-scored domain heuristic probability in (0, 1)."""
    n = len(tab_feats)
    acc = [0.0] * n
    denom = float(len(fit_idx)) if fit_idx else 1.0
    for col, sign in HEURISTIC_FEATURE_SIGNS:
        mu = sum(tab_feats[i][col] for i in fit_idx) / denom if fit_idx else 0.0
        var = sum((tab_feats[i][col] - mu) ** 2 for i in fit_idx) / denom if fit_idx else 1.0
        sd = math.sqrt(var)
        if sd < 1e-8:
            sd = 1.0
        for i in range(n):
            z = (tab_feats[i][col] - mu) / sd
            if z > 6.0:
                z = 6.0
            elif z < -6.0:
                z = -6.0
            acc[i] += sign * z
    k = float(len(HEURISTIC_FEATURE_SIGNS))
    return [1.0 / (1.0 + math.exp(-(v / k))) for v in acc]


def evaluate_bundle(
    bundle: dict[str, Any],
    *,
    seeds: tuple[int, ...] = tuple(DEFAULT_SEEDS),
) -> dict[str, Any]:
    t0 = time.monotonic()
    data = extract_wallet_table(bundle)
    y = data["y"]
    tab_feats = data["tab_feats"]

    per_seed: dict[str, list[dict[str, float]]] = {}
    summary: list[dict[str, Any]] = []
    for split_name in OOD_SPLITS:
        rows: list[dict[str, float]] = []
        for seed in seeds:
            tr_idx, te_idx = build_split_indices_m5(data, split_name, seed)
            fit_idx, val_idx = _split_train_val_m5(tr_idx, y, seed)
            probs = score_heuristic(tab_feats, fit_idx)
            best_thr = _tune_threshold([y[i] for i in val_idx], [probs[i] for i in val_idx])
            y_true = [y[i] for i in te_idx]
            y_score = [probs[i] for i in te_idx]
            y_pred = [1 if s >= best_thr else 0 for s in y_score]
            m = compute_macro_f1_and_recall(y_true, y_pred)
            rows.append({
                "seed": int(seed),
                "auprc": compute_auprc(y_true, y_score),
                "macro_f1": m["macro_f1"],
                "recall": m["recall_pos"],
                "threshold": float(best_thr),
            })
        per_seed[split_name] = rows
        auprc_ci = mean_and_ci95([r["auprc"] for r in rows])
        f1_ci = mean_and_ci95([r["macro_f1"] for r in rows])
        rec_ci = mean_and_ci95([r["recall"] for r in rows])
        summary.append({
            "model": "Heuristic_RuleBased",
            "split": split_name,
            "auprc_mean": round(auprc_ci["mean"], 6),
            "auprc_lo": round(auprc_ci["lo"], 6),
            "auprc_hi": round(auprc_ci["hi"], 6),
            "macro_f1_mean": round(f1_ci["mean"], 6),
            "macro_f1_lo": round(f1_ci["lo"], 6),
            "macro_f1_hi": round(f1_ci["hi"], 6),
            "recall_mean": round(rec_ci["mean"], 6),
            "recall_lo": round(rec_ci["lo"], 6),
            "recall_hi": round(rec_ci["hi"], 6),
            "n_seeds": len(rows),
        })

    by_split = {row["split"]: row for row in summary}
    paper_keys = {
        "fp_heur_in": f"{by_split['in_distribution_temporal']['auprc_mean']:.3f}",
        "fp_heur_ood": f"{by_split['ood_before_after_protocol_upgrade']['auprc_mean']:.3f}",
        "fp_heur_unseen": f"{by_split['ood_leave_one_pattern_out']['recall_mean'] * 100.0:.1f}",
        "fp_heur_f1": f"{by_split['in_distribution_temporal']['macro_f1_mean'] * 100.0:.1f}",
    }
    elapsed = round(time.monotonic() - t0, 4)
    return {
        "runner_version": RUNNER_VERSION,
        "n_wallets": int(data["n_wallets"]),
        "n_seeds": len(seeds),
        "elapsed_seconds": elapsed,
        "feature_signs": [{"col": c, "sign": s} for c, s in HEURISTIC_FEATURE_SIGNS],
        "summary": summary,
        "per_seed": per_seed,
        "paper_keys": paper_keys,
    }


def write_outputs(
    report: dict[str, Any],
    out_dir: Path,
    *,
    run_id: str,
    commit: str,
    machine: str,
) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "table4_heuristic_results.json"
    json_bytes = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    json_path.write_bytes(json_bytes)
    json_sha = _sha256_bytes(json_bytes)
    (out_dir / "table4_heuristic_results.json.sha256").write_text(
        f"{json_sha}  {json_path.name}\n", encoding="ascii", newline="\n"
    )

    jsonl_path = out_dir / "step3_m5_heur_real.jsonl"
    lines = [
        json.dumps(
            {
                "key": key,
                "value": val,
                "run": run_id,
                "commit": commit,
                "machine": machine,
            },
            separators=(",", ":"),
        )
        for key, val in report["paper_keys"].items()
    ]
    jsonl_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    jsonl_path.write_bytes(jsonl_bytes)
    jsonl_sha = _sha256_bytes(jsonl_bytes)
    (out_dir / "step3_m5_heur_real.jsonl.sha256").write_text(
        f"{jsonl_sha}  {jsonl_path.name}\n", encoding="ascii", newline="\n"
    )
    return {
        "json_path": str(json_path),
        "json_sha256": json_sha,
        "jsonl_path": str(jsonl_path),
        "jsonl_sha256": jsonl_sha,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", type=Path, default=None, help="Path to m5_graph_bundle.json.gz")
    ap.add_argument("--synthetic", action="store_true", help="Run on synthetic smoke bundle")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--run-id", type=str, default="m5-heur-v1.1.0")
    args = ap.parse_args()

    if args.synthetic:
        bundle = make_synthetic_bundle()
    elif args.bundle is not None:
        bundle = load_graph_bundle(args.bundle)
    else:
        raise SystemExit("Provide either --bundle <path> or --synthetic")

    report = evaluate_bundle(bundle)
    meta = write_outputs(
        report,
        args.out_dir,
        run_id=args.run_id,
        commit=_git_short_head(),
        machine=platform.node() or "unknown",
    )
    print(json.dumps({"status": "PASS", "paper_keys": report["paper_keys"], "elapsed_seconds": report["elapsed_seconds"], **meta}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
