#!/usr/bin/env python3
"""RQ4 v5 Cross-Upgrade Post-940 PU Triage Transfer Audit (Epochs 741--919 -> 940--1084):
Trains the exact early-epoch 40-feature Cluster-Context GBDT (and 32-feature GBDT) on all
2,314 early clusters (epochs 741--919, 8.83M windows) and transfers ZERO-SHOT (without
retraining) to a fixed-seed (20261231) epoch-stratified sample of 2,000 confirmatory clusters
spanning epochs 940--1084 (pre-BAM, BAM, SIMD-0525, and Alpenglow).

Evaluates:
  1. Cross-upgrade PU triage enrichment at Top-0.01%, Top-0.05%, Top-0.1%, Top-0.5%:
     - Confirmed post-940 `otherbot` round-trip bots (vs. post-940 background)
     - Automated bot behavioral signatures (delegated fee-payer, multi-leg CPI, top-10 slot pos.)
     - Persisting early strict-rule attackers still trading in 940--1084
  2. Cross-upgrade discrimination of post-940 strict-rule wallets (overall, persisting early
     attackers, unseen post-940 attackers, and tight `tx_span == 2` vs. wide `tx_span >= 3`)
  3. Sub-period stability across all 4 confirmatory bands (940-963, 964-999, 1000-1039, 1040-1084).
"""
from __future__ import annotations

import argparse
import collections as C
import concurrent.futures as cf
import gc
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fingerprint"))
from m5v2_build_windows import FEAT_KEYS, feats as compute_feats  # noqa: E402
from m5v2_eval_baselines import RT  # noqa: E402

CTX_COLS = [
    "f_log_fee_med", "f_n_swaps", "f_top10_share", "f_n_pools",
    "f_multileg_share", "f_swaps_per_slot", "f_log_sol_amt_med",
]
BANDS = [
    ("940-963", 940, 963),
    ("964-999", 964, 999),
    ("1000-1039", 1000, 1039),
    ("1040-1084", 1040, 1084),
]

FEAT_COLS = ["f_" + k for k in sorted(FEAT_KEYS) if k not in RT]
CTX_COL_IDX = [FEAT_COLS.index(c) for c in CTX_COLS]
I_FP = FEAT_COLS.index("f_feepayer_is_trader")
I_ML = FEAT_COLS.index("f_multileg_share")
I_T10 = FEAT_COLS.index("f_top10_share")


def build_ctx_chunk(X32: np.ndarray, mu: np.ndarray, sd: np.ndarray, logn: float) -> np.ndarray:
    vals = X32[:, CTX_COL_IDX]
    z = np.clip((vals - mu) / sd, -10.0, 10.0)
    z = np.where(np.isfinite(z), z, 0.0)
    ln = np.full((len(X32), 1), logn, dtype=np.float32)
    return np.concatenate([X32, z.astype(np.float32), ln], axis=1)


def train_early_models(early_windows_pq: Path, seeds: int = 3) -> tuple[list, list, set[str], int]:
    """Train 3-seed GBDT-32 and GBDT+cluster_ctx on ALL 2,314 early clusters (epochs 741--919)."""
    t0 = time.time()
    pf = pq.ParquetFile(early_windows_pq)

    att_wallets: set[str] = set()
    for batch in pf.iter_batches(batch_size=300_000, columns=["wallet", "label"]):
        df = batch.to_pandas()
        att_wallets.update(df.loc[df["label"] == "pos", "wallet"].tolist())

    # Pass 1: per-cluster context stats on early kept non-attack pool
    range_to_id: dict[str, int] = {}
    cl_cnt = C.defaultdict(int)
    cl_sum = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))
    cl_sq = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))
    cl_nv = C.defaultdict(lambda: np.zeros(len(CTX_COLS), dtype=np.float64))

    n_pos = 0
    n_neg = 0
    for batch in pf.iter_batches(batch_size=300_000, columns=["range", "wallet", "n_main_cases", "n_other_cases"] + CTX_COLS):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        is_tgt = w_in & (nm == 0) & (no == 0)
        is_neg = (~w_in) & (nm == 0)
        keep = is_tgt | is_neg
        n_pos += int(is_tgt.sum())
        n_neg += int(is_neg.sum())
        k_df = df.loc[keep]
        for rv, grp in k_df.groupby("range", sort=False):
            if rv not in range_to_id:
                range_to_id[rv] = len(range_to_id)
            rid = range_to_id[rv]
            arr = grp[CTX_COLS].to_numpy(dtype=np.float64)
            valid = np.isfinite(arr)
            cl_cnt[rid] += len(grp)
            cl_nv[rid] += valid.sum(axis=0)
            az = np.where(valid, arr, 0.0)
            cl_sum[rid] += az.sum(axis=0)
            cl_sq[rid] += (az ** 2).sum(axis=0)

    nr = len(range_to_id)
    cl_mu = np.zeros((nr, len(CTX_COLS)), dtype=np.float32)
    cl_sd = np.ones((nr, len(CTX_COLS)), dtype=np.float32)
    cl_logn = np.zeros(nr, dtype=np.float32)
    for rid in range(nr):
        nv = np.maximum(cl_nv[rid], 1.0)
        mu = cl_sum[rid] / nv
        sd = np.sqrt(np.maximum(0.0, cl_sq[rid] / nv - mu ** 2))
        sd = np.where(sd < 1e-6, 1.0, sd)
        cl_mu[rid] = mu.astype(np.float32)
        cl_sd[rid] = sd.astype(np.float32)
        cl_logn[rid] = np.log1p(cl_cnt[rid])

    # Pass 2: collect all positives + 200,000 uniform random early negatives
    rng = np.random.default_rng(20261231)
    p_keep_neg = min(1.0, 210_000.0 / max(1, n_neg))
    X32_parts, Xctx_parts, y_parts = [], [], []
    for batch in pf.iter_batches(batch_size=300_000, columns=["range", "wallet", "n_main_cases", "n_other_cases"] + FEAT_COLS):
        df = batch.to_pandas()
        w_in = df["wallet"].isin(att_wallets).to_numpy()
        nm = df["n_main_cases"].to_numpy()
        no = df["n_other_cases"].to_numpy()
        is_tgt = w_in & (nm == 0) & (no == 0)
        is_neg = (~w_in) & (nm == 0)
        neg_pick = is_neg & (rng.random(len(df)) < p_keep_neg)
        sel = is_tgt | neg_pick
        if not sel.any():
            continue
        sub = df.loc[sel]
        x32 = sub[FEAT_COLS].to_numpy(dtype=np.float32)
        rids = np.fromiter((range_to_id[r] for r in sub["range"]), dtype=np.int32, count=len(sub))
        vals = x32[:, CTX_COL_IDX]
        z = np.clip((vals - cl_mu[rids]) / cl_sd[rids], -10.0, 10.0)
        z = np.where(np.isfinite(z), z, 0.0)
        xctx = np.concatenate([x32, z.astype(np.float32), cl_logn[rids][:, None]], axis=1)
        X32_parts.append(x32)
        Xctx_parts.append(xctx)
        y_parts.append(is_tgt[sel].astype(np.int8))

    X_tr_32 = np.concatenate(X32_parts, axis=0)
    X_tr_ctx = np.concatenate(Xctx_parts, axis=0)
    y_tr = np.concatenate(y_parts, axis=0)
    del X32_parts, Xctx_parts, y_parts
    gc.collect()

    print(f"[Train Early 741-919] n_train={len(y_tr):,} (pos={int(y_tr.sum()):,}) in {time.time()-t0:.1f}s", flush=True)
    models_32, models_ctx = [], []
    for s in range(seeds):
        m32 = HistGradientBoostingClassifier(
            max_depth=4, learning_rate=0.05, max_iter=200, min_samples_leaf=20, l2_regularization=1.0, random_state=s
        ).fit(X_tr_32, y_tr)
        mctx = HistGradientBoostingClassifier(
            max_depth=4, learning_rate=0.05, max_iter=200, min_samples_leaf=20, l2_regularization=1.0, random_state=s
        ).fit(X_tr_ctx, y_tr)
        models_32.append(m32)
        models_ctx.append(mctx)
    print(f"[Train Early 741-919] Fit {seeds} seeds x 2 models in {time.time()-t0:.1f}s", flush=True)
    return models_32, models_ctx, att_wallets, n_pos


def extract_cluster_windows(args: tuple[str, str, int, set[str]]) -> tuple[int, list[str], np.ndarray, np.ndarray]:
    """Extract 32-feature + 8 cluster-context features for all non-attack wallet windows in one post-940 cluster."""
    pq_path_str, rng_name, epoch, attack_wallets_in_cluster = args
    tbl = pq.read_table(
        pq_path_str,
        columns=[
            "slot", "tx_index", "pool", "token_in", "token_out", "amount_in", "amount_out",
            "fee_lamports", "n_legs", "trader_source", "product", "signature", "trader",
        ],
    )
    if tbl.num_rows == 0:
        return epoch, [], np.empty((0, 32), dtype=np.float32), np.empty((0, 40), dtype=np.float32)

    ev = tbl.to_pylist()
    ev.sort(key=lambda e: (e["slot"], e["tx_index"]))

    pool_busy: dict[str, int] = C.defaultdict(int)
    for e in ev:
        pool_busy[e["pool"]] += 1

    neighbours: dict[str, tuple[str, str]] = {}
    last: dict[tuple[int, str], dict] = {}
    for e in ev:
        k = (e["slot"], e["pool"])
        pv = last.get(k)
        neighbours[e["signature"]] = (pv["trader"] if pv else "", "")
        if pv:
            neighbours[pv["signature"]] = (neighbours[pv["signature"]][0], e["trader"])
        last[k] = e

    by_w: dict[str, list[dict]] = C.defaultdict(list)
    for e in ev:
        by_w[e["trader"]].append(e)

    # Keep only non-attack windows (wallets with NO main-class attack in this specific cluster)
    wallets = []
    feats_list = []
    non_rt_keys = [c[2:] for c in FEAT_COLS]
    for w, rows in by_w.items():
        if w in attack_wallets_in_cluster:
            continue
        ff = compute_feats(rows, pool_busy, neighbours)
        wallets.append(w)
        feats_list.append([float(ff.get(k, math.nan)) for k in non_rt_keys])

    if not wallets:
        return epoch, [], np.empty((0, 32), dtype=np.float32), np.empty((0, 40), dtype=np.float32)

    X32 = np.asarray(feats_list, dtype=np.float32)
    vals = X32[:, CTX_COL_IDX].astype(np.float64)
    valid = np.isfinite(vals)
    nv = np.maximum(valid.sum(axis=0), 1.0)
    vz = np.where(valid, vals, 0.0)
    mu = (vz.sum(axis=0) / nv).astype(np.float32)
    sd = np.sqrt(np.maximum(0.0, (vz ** 2).sum(axis=0) / nv - mu.astype(np.float64) ** 2)).astype(np.float32)
    sd = np.where(sd < 1e-6, 1.0, sd)
    logn = float(np.log1p(len(wallets)))
    Xctx = build_ctx_chunk(X32, mu, sd, logn)
    return epoch, wallets, X32, Xctx


def summarize_transfer(
    scores: np.ndarray,
    epochs: np.ndarray,
    flags: np.ndarray,
    label: str,
) -> dict:
    """flags bitmask:
      b0 (1): confirmed post-940 otherbot wallet
      b1 (2): delegated fee-payer (feepayer_is_trader < 0.5)
      b2 (4): multi-leg CPI (multileg_share > 0.25)
      b3 (8): top-10 slot placement (top10_share >= 0.50)
      b4 (16): persisting early strict-rule attacker (741-919)
      b5 (32): post-940 strict-rule attacker (any tx_span)
      b6 (64): post-940 tight strict-rule attacker (tx_span == 2)
    """
    n = len(scores)
    is_oth = (flags & 1) != 0
    is_del = (flags & 2) != 0
    is_ml = (flags & 4) != 0
    is_t10 = (flags & 8) != 0
    is_botsig = (flags & 15) != 0
    is_early_att = (flags & 16) != 0
    is_p940_att = (flags & 32) != 0
    is_p940_s2 = (flags & 64) != 0

    bg = {
        "total_windows": n,
        "otherbot_pct": round(float(is_oth.mean() * 100), 2),
        "any_botsig_pct": round(float(is_botsig.mean() * 100), 2),
        "delegated_payer_pct": round(float(is_del.mean() * 100), 2),
        "multileg_cpi_pct": round(float(is_ml.mean() * 100), 2),
        "top10_slot_pct": round(float(is_t10.mean() * 100), 2),
        "persisting_early_attacker_windows": int(is_early_att.sum()),
        "post940_strict_attacker_windows": int(is_p940_att.sum()),
        "post940_span2_attacker_windows": int(is_p940_s2.sum()),
    }

    max_k = max(1, int(round(n * 0.5 / 100.0)))
    part = np.argpartition(-scores, max_k)[:max_k]
    top_ord = part[np.argsort(-scores[part])]

    topk = {}
    for pct in (0.01, 0.05, 0.1, 0.5):
        k = max(1, int(round(n * pct / 100.0)))
        idx = top_ord[:k]
        oth_p = float(is_oth[idx].mean() * 100)
        bs_p = float(is_botsig[idx].mean() * 100)
        topk[f"top_{pct}pct"] = {
            "alerts": k,
            "otherbot_pct": round(oth_p, 1),
            "otherbot_enrichment": round(oth_p / max(1e-6, bg["otherbot_pct"]), 2),
            "any_botsig_pct": round(bs_p, 1),
            "any_botsig_enrichment": round(bs_p / max(1e-6, bg["any_botsig_pct"]), 2),
            "delegated_payer_pct": round(float(is_del[idx].mean() * 100), 1),
            "multileg_cpi_pct": round(float(is_ml[idx].mean() * 100), 1),
            "persisting_early_att_hits": int(is_early_att[idx].sum()),
            "persisting_early_att_recall_pct": round(float(is_early_att[idx].sum() / max(1, is_early_att.sum()) * 100), 1),
            "post940_strict_att_hits": int(is_p940_att[idx].sum()),
            "post940_strict_att_recall_pct": round(float(is_p940_att[idx].sum() / max(1, is_p940_att.sum()) * 100), 1),
            "post940_span2_att_hits": int(is_p940_s2[idx].sum()),
            "post940_span2_att_recall_pct": round(float(is_p940_s2[idx].sum() / max(1, is_p940_s2.sum()) * 100), 1),
        }

    def disc_metrics(y_bin: np.ndarray) -> dict:
        npos = int(y_bin.sum())
        if npos == 0 or npos == len(y_bin):
            return {"n_pos": npos, "auroc": None, "auprc": None, "auprc_lift": None}
        auroc = float(roc_auc_score(y_bin, scores))
        auprc = float(average_precision_score(y_bin, scores))
        prev = npos / len(y_bin)
        return {
            "n_pos": npos,
            "prevalence": round(prev, 6),
            "auroc": round(auroc, 4),
            "auprc": round(auprc, 4),
            "auprc_lift": round(auprc / max(1e-12, prev), 1),
        }

    by_band = {}
    for bname, lo_e, hi_e in BANDS:
        m = (epochs >= lo_e) & (epochs <= hi_e)
        nb = int(m.sum())
        if nb == 0:
            continue
        sc_b = scores[m]
        fl_b = flags[m]
        kb = max(1, int(round(nb * 0.05 / 100.0)))
        kb1 = max(1, int(round(nb * 0.01 / 100.0)))
        pb = np.argpartition(-sc_b, kb)[:kb]
        pb_ord = pb[np.argsort(-sc_b[pb])]
        idx01 = pb_ord[:kb1]
        idx05 = pb_ord[:kb]
        oth_bg = float(((fl_b & 1) != 0).mean() * 100)
        bs_bg = float(((fl_b & 15) != 0).mean() * 100)
        oth_01 = float(((fl_b[idx01] & 1) != 0).mean() * 100)
        bs_01 = float(((fl_b[idx01] & 15) != 0).mean() * 100)
        oth_05 = float(((fl_b[idx05] & 1) != 0).mean() * 100)
        bs_05 = float(((fl_b[idx05] & 15) != 0).mean() * 100)
        by_band[bname] = {
            "windows": nb,
            "bg_otherbot_pct": round(oth_bg, 2),
            "bg_any_botsig_pct": round(bs_bg, 2),
            "top_0.01pct_otherbot_pct": round(oth_01, 1),
            "top_0.01pct_otherbot_lift": round(oth_01 / max(1e-6, oth_bg), 2),
            "top_0.01pct_botsig_pct": round(bs_01, 1),
            "top_0.05pct_otherbot_pct": round(oth_05, 1),
            "top_0.05pct_botsig_pct": round(bs_05, 1),
        }

    t01 = topk["top_0.01pct"]
    print(
        f"  [Transfer {label}] n={n:,} | Top-0.01% ({t01['alerts']}): otherbot={t01['otherbot_pct']}% ({t01['otherbot_enrichment']}x bg {bg['otherbot_pct']}%), "
        f"botsig={t01['any_botsig_pct']}% ({t01['any_botsig_enrichment']}x bg {bg['any_botsig_pct']}%) | "
        f"AUROC early_att={disc_metrics(is_early_att)['auroc']}, p940_att={disc_metrics(is_p940_att)['auroc']}, p940_span2={disc_metrics(is_p940_s2)['auroc']}",
        flush=True,
    )
    return {
        "background": bg,
        "global_top_pct": topk,
        "discrimination": {
            "persisting_early_attackers": disc_metrics(is_early_att),
            "post940_strict_attackers_all": disc_metrics(is_p940_att),
            "post940_strict_attackers_unseen": disc_metrics(is_p940_att & (~is_early_att)),
            "post940_tight_span2_attackers": disc_metrics(is_p940_s2),
            "post940_otherbot_roundtrip": disc_metrics(is_oth),
        },
        "by_confirmatory_band": by_band,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--early-windows", type=Path, required=True)
    ap.add_argument("--strict-dir", type=Path, required=True)
    ap.add_argument("--events-dir", type=Path, required=True)
    ap.add_argument("--cluster-list", type=Path, required=True, help="JSON list of {split, range, file, epoch} for the 2,000 stratified clusters")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    t0 = time.time()
    models_32, models_ctx, early_att_wallets, n_early_pos = train_early_models(a.early_windows, seeds=a.seeds)

    # Load post-940 strict & otherbot labels from strict/{dev,holdout}/cases.jsonl
    p940_main_wallets: set[str] = set()
    p940_span2_wallets: set[str] = set()
    p940_otherbot_wallets: set[str] = set()
    cluster_main_att: dict[str, set[str]] = C.defaultdict(set)

    # Also read tx_span for the 756 cases from rq2_confirmatory_slippage or directly via quick cluster lookup
    # Identify main attackers & otherbot wallets across all 10k clusters first
    main_cases_list = []
    for split in ("dev", "holdout"):
        with (a.strict_dir / split / "cases.jsonl").open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                c = json.loads(line)
                w = c["attacker"]
                if c["tier"] == "same_slot_adjacent":
                    p940_main_wallets.add(w)
                    cluster_main_att[c["range"]].add(w)
                    main_cases_list.append((split, c))
                else:
                    p940_otherbot_wallets.add(w)

    # Identify exact tx_span == 2 attacker wallets from downloaded main-case parquets
    man = json.loads((a.events_dir / "manifest.json").read_text(encoding="utf-8"))
    r2file = {(r["split"], r["range"]): a.events_dir / r["file"] for r in man["ranges"]}
    by_r_main: dict[tuple[str, str], list[dict]] = C.defaultdict(list)
    for sp, c in main_cases_list:
        by_r_main[(sp, c["range"])].append(c)
    for (sp, rn), clist in by_r_main.items():
        fp = r2file.get((sp, rn))
        if fp is None or not fp.exists():
            continue
        tbl = pq.read_table(fp, columns=["signature", "tx_index"])
        s2t = dict(zip(tbl["signature"].to_pylist(), tbl["tx_index"].to_pylist()))
        for c in clist:
            t0_i = s2t.get(c["entry_sigs"][0])
            t1_i = s2t.get(c["exit_sigs"][-1])
            if t0_i is not None and t1_i is not None and (int(t1_i) - int(t0_i)) == 2:
                p940_span2_wallets.add(c["attacker"])

    print(
        f"[Post-940 Labels] main_wallets={len(p940_main_wallets)} (span2_wallets={len(p940_span2_wallets)}), "
        f"otherbot_wallets={len(p940_otherbot_wallets)}, overlap_with_early={len(p940_main_wallets & early_att_wallets)}",
        flush=True,
    )

    clusters = json.loads(a.cluster_list.read_text(encoding="utf-8"))
    print(f"[Post-940 Transfer] Extracting & scoring {len(clusters)} stratified clusters (workers={a.workers})...", flush=True)

    tasks = [
        (str(a.events_dir / cl["file"]), cl["range"], int(cl["epoch"]), cluster_main_att.get(cl["range"], set()))
        for cl in clusters
    ]

    scores_32_parts: list[np.ndarray] = []
    scores_ctx_parts: list[np.ndarray] = []
    epochs_parts: list[np.ndarray] = []
    flags_parts: list[np.ndarray] = []
    seen_early_set: set[str] = set()
    seen_p940_set: set[str] = set()
    done_cl = 0

    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for epoch, wallets, X32, Xctx in ex.map(extract_cluster_windows, tasks, chunksize=8):
            done_cl += 1
            if not wallets:
                continue
            p32 = np.zeros(len(wallets), dtype=np.float64)
            pctx = np.zeros(len(wallets), dtype=np.float64)
            for m32, mctx in zip(models_32, models_ctx):
                p32 += m32.predict_proba(X32)[:, 1] / len(models_32)
                pctx += mctx.predict_proba(Xctx)[:, 1] / len(models_ctx)

            fpv = np.nan_to_num(X32[:, I_FP], nan=1.0)
            mlv = np.nan_to_num(X32[:, I_ML], nan=0.0)
            t10v = np.nan_to_num(X32[:, I_T10], nan=0.0)

            fl = (
                ((fpv < 0.5).astype(np.uint8) << 1)
                | ((mlv > 0.25).astype(np.uint8) << 2)
                | ((t10v >= 0.50).astype(np.uint8) << 3)
            )
            for j, w in enumerate(wallets):
                if w in p940_otherbot_wallets:
                    fl[j] |= 1
                if w in early_att_wallets:
                    fl[j] |= 16
                    seen_early_set.add(w)
                if w in p940_main_wallets:
                    fl[j] |= 32
                    seen_p940_set.add(w)
                if w in p940_span2_wallets:
                    fl[j] |= 64

            scores_32_parts.append(p32.astype(np.float32))
            scores_ctx_parts.append(pctx.astype(np.float32))
            epochs_parts.append(np.full(len(wallets), epoch, dtype=np.int16))
            flags_parts.append(fl)

            if done_cl % 250 == 0 or done_cl == len(tasks):
                tot_w = sum(len(x) for x in epochs_parts)
                print(f"  scored {done_cl}/{len(tasks)} clusters ({tot_w:,} windows) in {time.time()-t0:.1f}s", flush=True)

    scores_32 = np.concatenate(scores_32_parts)
    scores_ctx = np.concatenate(scores_ctx_parts)
    epochs_all = np.concatenate(epochs_parts)
    flags_all = np.concatenate(flags_parts)

    payload = {
        "version": "rq4-post940-transfer-v5-20261231",
        "runtime_s": round(time.time() - t0, 1),
        "train_scope": "2,314 early clusters (epochs 741--919, 330 attackers)",
        "eval_scope": f"{len(clusters)} epoch-stratified confirmatory clusters (epochs 940--1084, seed 20261231)",
        "total_post940_non_attack_windows": int(len(scores_ctx)),
        "unique_persisting_early_attackers_active_post940": len(seen_early_set),
        "unique_post940_strict_attackers_with_non_attack_windows": len(seen_p940_set),
        "transfer_gbdt32": summarize_transfer(scores_32, epochs_all, flags_all, "gbdt32"),
        "transfer_gbdt_cluster_ctx": summarize_transfer(scores_ctx, epochs_all, flags_all, "gbdt_cluster_ctx"),
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"[Post-940 Transfer] Saved {a.out} in {payload['runtime_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
