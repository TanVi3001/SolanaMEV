#!/usr/bin/env python3
"""
RQ4 Same-Scale AUPRC & 330-Wallet-Clustered Bootstrap Audit (Internal + External Baselines).

Reads saved out-of-fold (OOF) scores from the full 2,314-cluster (330 unseen
attacker wallets) 5-fold nested CV run (`hpc_2_fast_split.py` and
`hpc2_ext_oof_export.py`) and computes:
  1. Same-scale AUPRC across all compared internal & external models and ensembles:
     - Raw global AUPRC (z-score global ensemble vs single models on raw scale)
     - Within-set rank-normalized AUPRC (`rank_in_sets + 1e-6 * sc`)
     - Within-set softmax AUPRC (`softmax(zscore_global(sc))` per set)
  2. Point estimates (W-hit@1, S-hit@1, Mean Rank, AUPRC) for `gbdt`, `gbdt_ctx`,
     `hybrid`, `gbdt+hybrid (z-raw)`, `gbdt_ctx+hybrid (z-raw)`,
     `gbdt+hybrid (rankavg)`, `gbdt_ctx+hybrid (rankavg)`, plus external 2026
     baselines `ext_zheng2026_rf`, `ext_zheng2026_gbdt`, and `ext_sandwatch_gnn`.
  3. 1,000-draw 330-wallet-clustered bootstrap 95% CIs for W-hit@1, S-hit@1,
     and AUPRC, plus paired two-sided wallet-clustered bootstrap p-values
     comparing `gbdt_ctx+hybrid_zraw` and `gbdt_ctx` against both internal and
     external 2026 baselines.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.metrics import average_precision_score


def rank_in_sets(sc: np.ndarray, ss: np.ndarray) -> np.ndarray:
    out = np.empty_like(sc, dtype=np.float64)
    _, idx, cnt = np.unique(ss, return_index=True, return_counts=True)
    for i, c in zip(idx, cnt):
        out[i : i + c] = rankdata(sc[i : i + c]) / c
    return out


def softmax_in_sets(sc: np.ndarray, ss: np.ndarray) -> np.ndarray:
    out = np.empty_like(sc, dtype=np.float64)
    _, idx, cnt = np.unique(ss, return_index=True, return_counts=True)
    for i, c in zip(idx, cnt):
        x = sc[i : i + c] - sc[i : i + c].max()
        ex = np.exp(np.clip(x, -50.0, 0.0))
        out[i : i + c] = ex / ex.sum()
    return out


def zscore_global(sc: np.ndarray) -> np.ndarray:
    return (sc - sc.mean()) / (sc.std() + 1e-12)


def fast_ap_weighted(y_sorted: np.ndarray, w_sorted: np.ndarray) -> float:
    yw = y_sorted * w_sorted
    tp = np.cumsum(yw)
    tot_pos = tp[-1]
    if tot_pos <= 0.0:
        return 0.0
    fp_tp = np.cumsum(w_sorted)
    prec = np.divide(tp, fp_tp, out=np.zeros_like(tp), where=fp_tp > 0.0)
    return float(np.sum(yw * prec) / tot_pos)


def audit_regime(oof_dir: Path, name: str, n_boot: int, seed: int) -> dict:
    meta = pd.read_parquet(oof_dir / f"sets_{name}.parquet")
    ys, sss, wss = [], [], []
    for s0, g in meta.groupby("set", sort=True):
        g = g.sort_values("label", ascending=False)
        ys.append(g.label.to_numpy())
        sss.append(np.full(len(g), s0))
        wss.append(np.full(len(g), g.tgt_wallet.iloc[0]))
    y = np.concatenate(ys).astype(np.float64)
    ss = np.concatenate(sss)
    ws = np.concatenate(wss)

    sc_g = np.load(oof_dir / f"oof_gbdt_{name}.npy").astype(np.float64)
    sc_gc = np.load(oof_dir / f"oof_gbdt_ctx_{name}.npy").astype(np.float64)
    sc_h = np.load(oof_dir / f"oof_hybrid_{name}.npy").astype(np.float64)

    ens_g_zraw = zscore_global(sc_g) + zscore_global(sc_h)
    ens_gc_zraw = zscore_global(sc_gc) + zscore_global(sc_h)
    ens_g_rank = rank_in_sets(sc_g, ss) + rank_in_sets(sc_h, ss) + 1e-6 * sc_g
    ens_gc_rank = rank_in_sets(sc_gc, ss) + rank_in_sets(sc_h, ss) + 1e-6 * sc_gc

    rk_g_tie = rank_in_sets(sc_g, ss) + 1e-6 * sc_g
    rk_gc_tie = rank_in_sets(sc_gc, ss) + 1e-6 * sc_gc
    rk_h_tie = rank_in_sets(sc_h, ss) + 1e-6 * sc_h

    ext_files = {
        "ext_zheng2026_rf": oof_dir / f"oof_zheng_rf_{name}.npy",
        "ext_zheng2026_gbdt": oof_dir / f"oof_zheng_gbdt_{name}.npy",
        "ext_sandwatch_gnn": oof_dir / f"oof_sandwatch_gnn_{name}.npy",
    }
    ext_scores = {k: np.load(p).astype(np.float64) for k, p in ext_files.items() if p.exists()}

    uniq_s, s_idx, s_cnt = np.unique(ss, return_index=True, return_counts=True)
    set_w = np.array([ws[i] for i in s_idx])
    uniq_w, w_inv_row = np.unique(ws, return_inverse=True)
    _, w_inv_set = np.unique(set_w, return_inverse=True)
    nW = len(uniq_w)
    w_cnt_set = np.bincount(w_inv_set, minlength=nW).astype(np.float64)

    def per_set_stats(sc: np.ndarray):
        h1 = np.empty(len(uniq_s), dtype=np.float64)
        rk = np.empty(len(uniq_s), dtype=np.float64)
        for k, (i, c) in enumerate(zip(s_idx, s_cnt)):
            p = sc[i]
            neg = sc[i + 1 : i + c]
            h1[k] = float((neg >= p).sum() == 0)
            rk[k] = 1.0 + (neg > p).sum() + 0.5 * (neg == p).sum()
        wm = np.bincount(w_inv_set, weights=h1, minlength=nW) / w_cnt_set
        return h1, rk, wm

    models = {
        "gbdt": sc_g,
        "gbdt_ctx": sc_gc,
        "hybrid": sc_h,
        "gbdt+hybrid_zraw": ens_g_zraw,
        "gbdt_ctx+hybrid_zraw": ens_gc_zraw,
        "gbdt+hybrid_rankavg": ens_g_rank,
        "gbdt_ctx+hybrid_rankavg": ens_gc_rank,
        **ext_scores,
    }

    point_table = {}
    stats_map = {}
    sm_map = {}
    for lbl, sc in models.items():
        h1, rk, wm = per_set_stats(sc)
        stats_map[lbl] = (h1, rk, wm)
        rk_norm = rank_in_sets(sc, ss) + 1e-6 * zscore_global(sc)
        sm_norm = softmax_in_sets(zscore_global(sc), ss)
        sm_map[lbl] = sm_norm
        point_table[lbl] = {
            "wallet_macro_hit1": round(float(wm.mean()), 6),
            "set_hit1": round(float(h1.mean()), 6),
            "mean_rank": round(float(rk.mean()), 6),
            "auprc_raw": round(float(average_precision_score(y, sc)), 6),
            "auprc_ranknorm_tie": round(float(average_precision_score(y, rk_norm)), 6),
            "auprc_withinset_softmax": round(float(average_precision_score(y, sm_norm)), 6),
        }

    point_table["gbdt"]["auprc_ranknorm_direct"] = round(float(average_precision_score(y, rk_g_tie)), 6)
    point_table["gbdt_ctx"]["auprc_ranknorm_direct"] = round(float(average_precision_score(y, rk_gc_tie)), 6)
    point_table["hybrid"]["auprc_ranknorm_direct"] = round(float(average_precision_score(y, rk_h_tie)), 6)
    point_table["gbdt+hybrid_rankavg"]["auprc_ranknorm_direct"] = round(float(average_precision_score(y, ens_g_rank)), 6)
    point_table["gbdt_ctx+hybrid_rankavg"]["auprc_ranknorm_direct"] = round(float(average_precision_score(y, ens_gc_rank)), 6)

    ap_scores = {
        "g_raw": sc_g,
        "gc_raw": sc_gc,
        "hyb_raw": sc_h,
        "g_zr_raw": ens_g_zraw,
        "gc_zr_raw": ens_gc_zraw,
        "gc_rk": rk_gc_tie,
        "ens_rk": ens_gc_rank,
        "gc_sm": sm_map["gbdt_ctx"],
        "gc_zr_sm": sm_map["gbdt_ctx+hybrid_zraw"],
    }
    for ek, esc in ext_scores.items():
        ap_scores[f"{ek}_raw"] = esc
        ap_scores[f"{ek}_sm"] = sm_map[ek]

    ap_ys = {}
    ap_ws = {}
    for k, sc in ap_scores.items():
        ord_i = np.argsort(-sc, kind="mergesort")
        ap_ys[k] = y[ord_i]
        ap_ws[k] = w_inv_row[ord_i]

    def w_sums(lbl: str):
        h1, rk, wm = stats_map[lbl]
        return (
            wm,
            np.bincount(w_inv_set, weights=h1, minlength=nW),
            np.bincount(w_inv_set, weights=rk, minlength=nW),
        )

    wm_g, sh_g, _ = w_sums("gbdt")
    wm_gc, sh_gc, sr_gc = w_sums("gbdt_ctx")
    wm_h, sh_h, _ = w_sums("hybrid")
    wm_gzr, sh_gzr, _ = w_sums("gbdt+hybrid_zraw")
    wm_zr, sh_zr, sr_zr = w_sums("gbdt_ctx+hybrid_zraw")
    wm_ens, sh_ens, sr_ens = w_sums("gbdt_ctx+hybrid_rankavg")
    ext_wsums = {ek: w_sums(ek) for ek in ext_scores}

    rng = np.random.default_rng(seed)
    boot_keys = [
        "gbdt_W", "gbdt_S", "gbdt_AP_raw",
        "gbdt_ctx_W", "gbdt_ctx_S", "gbdt_ctx_AP_raw", "gbdt_ctx_AP_rk", "gbdt_ctx_AP_sm",
        "hybrid_W", "hybrid_S", "hybrid_AP_raw",
        "gbdt_hyb_zraw_W", "gbdt_hyb_zraw_S", "gbdt_hyb_zraw_AP_raw",
        "zraw_W", "zraw_S", "zraw_AP_raw", "zraw_AP_sm",
        "rankavg_W", "rankavg_S", "rankavg_AP_rk",
        "delta_zraw_vs_ctx_W", "delta_zraw_vs_ctx_S", "delta_zraw_vs_ctx_Rank",
        "delta_zraw_vs_ctx_AP_raw", "delta_zraw_vs_ctx_AP_sm",
        "delta_rankavg_vs_ctx_W", "delta_rankavg_vs_ctx_S", "delta_rankavg_vs_ctx_Rank",
        "delta_rankavg_vs_ctx_AP_rk",
    ]
    for ek in ext_scores:
        boot_keys += [
            f"{ek}_W", f"{ek}_S", f"{ek}_AP_raw", f"{ek}_AP_sm",
            f"delta_zraw_vs_{ek}_W", f"delta_zraw_vs_{ek}_S", f"delta_zraw_vs_{ek}_Rank",
            f"delta_zraw_vs_{ek}_AP_raw", f"delta_zraw_vs_{ek}_AP_sm",
            f"delta_ctx_vs_{ek}_W", f"delta_ctx_vs_{ek}_S", f"delta_ctx_vs_{ek}_Rank",
            f"delta_ctx_vs_{ek}_AP_raw", f"delta_ctx_vs_{ek}_AP_sm",
        ]
    buf = {k: np.empty(n_boot, dtype=np.float64) for k in boot_keys}

    for b in range(n_boot):
        mw = np.bincount(rng.integers(0, nW, size=nW), minlength=nW).astype(np.float64)
        tot_s = float(np.dot(mw, w_cnt_set))

        w_g_v = float(np.dot(mw, wm_g) / nW)
        w_gc_v = float(np.dot(mw, wm_gc) / nW)
        w_h_v = float(np.dot(mw, wm_h) / nW)
        w_gzr_v = float(np.dot(mw, wm_gzr) / nW)
        w_zr_v = float(np.dot(mw, wm_zr) / nW)
        w_ens_v = float(np.dot(mw, wm_ens) / nW)

        s_g_v = float(np.dot(mw, sh_g) / tot_s)
        s_gc_v = float(np.dot(mw, sh_gc) / tot_s)
        s_h_v = float(np.dot(mw, sh_h) / tot_s)
        s_gzr_v = float(np.dot(mw, sh_gzr) / tot_s)
        s_zr_v = float(np.dot(mw, sh_zr) / tot_s)
        s_ens_v = float(np.dot(mw, sh_ens) / tot_s)

        r_gc_v = float(np.dot(mw, sr_gc) / tot_s)
        r_zr_v = float(np.dot(mw, sr_zr) / tot_s)
        r_ens_v = float(np.dot(mw, sr_ens) / tot_s)

        ap_g_raw = fast_ap_weighted(ap_ys["g_raw"], mw[ap_ws["g_raw"]])
        ap_gc_raw = fast_ap_weighted(ap_ys["gc_raw"], mw[ap_ws["gc_raw"]])
        ap_h_raw = fast_ap_weighted(ap_ys["hyb_raw"], mw[ap_ws["hyb_raw"]])
        ap_gzr_raw = fast_ap_weighted(ap_ys["g_zr_raw"], mw[ap_ws["g_zr_raw"]])
        ap_zr_raw = fast_ap_weighted(ap_ys["gc_zr_raw"], mw[ap_ws["gc_zr_raw"]])
        ap_gc_rk = fast_ap_weighted(ap_ys["gc_rk"], mw[ap_ws["gc_rk"]])
        ap_ens_rk = fast_ap_weighted(ap_ys["ens_rk"], mw[ap_ws["ens_rk"]])
        ap_gc_sm = fast_ap_weighted(ap_ys["gc_sm"], mw[ap_ws["gc_sm"]])
        ap_zr_sm = fast_ap_weighted(ap_ys["gc_zr_sm"], mw[ap_ws["gc_zr_sm"]])

        buf["gbdt_W"][b] = w_g_v
        buf["gbdt_S"][b] = s_g_v
        buf["gbdt_AP_raw"][b] = ap_g_raw
        buf["gbdt_ctx_W"][b] = w_gc_v
        buf["gbdt_ctx_S"][b] = s_gc_v
        buf["gbdt_ctx_AP_raw"][b] = ap_gc_raw
        buf["gbdt_ctx_AP_rk"][b] = ap_gc_rk
        buf["gbdt_ctx_AP_sm"][b] = ap_gc_sm
        buf["hybrid_W"][b] = w_h_v
        buf["hybrid_S"][b] = s_h_v
        buf["hybrid_AP_raw"][b] = ap_h_raw
        buf["gbdt_hyb_zraw_W"][b] = w_gzr_v
        buf["gbdt_hyb_zraw_S"][b] = s_gzr_v
        buf["gbdt_hyb_zraw_AP_raw"][b] = ap_gzr_raw
        buf["zraw_W"][b] = w_zr_v
        buf["zraw_S"][b] = s_zr_v
        buf["zraw_AP_raw"][b] = ap_zr_raw
        buf["zraw_AP_sm"][b] = ap_zr_sm
        buf["rankavg_W"][b] = w_ens_v
        buf["rankavg_S"][b] = s_ens_v
        buf["rankavg_AP_rk"][b] = ap_ens_rk

        buf["delta_zraw_vs_ctx_W"][b] = w_zr_v - w_gc_v
        buf["delta_zraw_vs_ctx_S"][b] = s_zr_v - s_gc_v
        buf["delta_zraw_vs_ctx_Rank"][b] = r_zr_v - r_gc_v
        buf["delta_zraw_vs_ctx_AP_raw"][b] = ap_zr_raw - ap_gc_raw
        buf["delta_zraw_vs_ctx_AP_sm"][b] = ap_zr_sm - ap_gc_sm

        buf["delta_rankavg_vs_ctx_W"][b] = w_ens_v - w_gc_v
        buf["delta_rankavg_vs_ctx_S"][b] = s_ens_v - s_gc_v
        buf["delta_rankavg_vs_ctx_Rank"][b] = r_ens_v - r_gc_v
        buf["delta_rankavg_vs_ctx_AP_rk"][b] = ap_ens_rk - ap_gc_rk

        for ek, (wm_e, sh_e, sr_e) in ext_wsums.items():
            w_e_v = float(np.dot(mw, wm_e) / nW)
            s_e_v = float(np.dot(mw, sh_e) / tot_s)
            r_e_v = float(np.dot(mw, sr_e) / tot_s)
            ap_e_raw = fast_ap_weighted(ap_ys[f"{ek}_raw"], mw[ap_ws[f"{ek}_raw"]])
            ap_e_sm = fast_ap_weighted(ap_ys[f"{ek}_sm"], mw[ap_ws[f"{ek}_sm"]])

            buf[f"{ek}_W"][b] = w_e_v
            buf[f"{ek}_S"][b] = s_e_v
            buf[f"{ek}_AP_raw"][b] = ap_e_raw
            buf[f"{ek}_AP_sm"][b] = ap_e_sm

            buf[f"delta_zraw_vs_{ek}_W"][b] = w_zr_v - w_e_v
            buf[f"delta_zraw_vs_{ek}_S"][b] = s_zr_v - s_e_v
            buf[f"delta_zraw_vs_{ek}_Rank"][b] = r_zr_v - r_e_v
            buf[f"delta_zraw_vs_{ek}_AP_raw"][b] = ap_zr_raw - ap_e_raw
            buf[f"delta_zraw_vs_{ek}_AP_sm"][b] = ap_zr_sm - ap_e_sm

            buf[f"delta_ctx_vs_{ek}_W"][b] = w_gc_v - w_e_v
            buf[f"delta_ctx_vs_{ek}_S"][b] = s_gc_v - s_e_v
            buf[f"delta_ctx_vs_{ek}_Rank"][b] = r_gc_v - r_e_v
            buf[f"delta_ctx_vs_{ek}_AP_raw"][b] = ap_gc_raw - ap_e_raw
            buf[f"delta_ctx_vs_{ek}_AP_sm"][b] = ap_gc_sm - ap_e_sm

    wallet_bootstrap = {}
    for k, arr in buf.items():
        p2 = float(2.0 * min((arr <= 0.0).mean(), (arr >= 0.0).mean()))
        wallet_bootstrap[k] = {
            "mean": round(float(arr.mean()), 6),
            "ci95": [round(float(np.percentile(arr, 2.5)), 6), round(float(np.percentile(arr, 97.5)), 6)],
            "p_two_sided": round(p2, 4),
        }

    return {
        "n_sets": int(len(uniq_s)),
        "n_wallets": int(nW),
        "n_boot_wallets": int(n_boot),
        "seed": int(seed),
        "point_estimates": point_table,
        "wallet_clustered_bootstrap": wallet_bootstrap,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--oof-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261228)
    args = ap.parse_args()

    t0 = time.time()
    out = {
        "version": "rq4-samescale-wallet-ci-v2.1.3",
        "description": (
            "Same-scale AUPRC (raw, within-set rank-norm, within-set softmax) and "
            "330-wallet-clustered bootstrap CIs / paired two-sided p-values across "
            "internal models, ensembles, and external 2026 baselines on full 2,314 clusters."
        ),
        "regimes": {},
    }
    for reg in ("std", "hard"):
        print(f"[AUDIT] Running {reg} (boot={args.boot})...", flush=True)
        out["regimes"][reg] = audit_regime(args.oof_dir, reg, args.boot, args.seed)
    out["runtime_s"] = round(time.time() - t0, 2)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[DONE] Saved {args.out} in {out['runtime_s']}s", flush=True)


if __name__ == "__main__":
    main()
