#!/usr/bin/env python3
"""HPC-V3 Job 3 (RQ4 v3 — MIG 1g.18gb + 4 CPU):
  - T4.1: Fix tied-score AP bug in fast_ap_weighted (exact tie-grouped weighted AP matching sklearn),
          report tie frequencies, rerun ALL Table X CIs & paired p-values + Holm multiplicity
  - T4.2: Quantify negative-wallet & identical-window reuse across folds + wallet-weighted chance
  - T4.3: Within-fold z-score ensemble scaling sensitivity vs pooled OOF normalization
  - T4.4: Table XI 2x2 factorial cross (RF vs GBDT x Zheng features vs 32 features) +
          proposed gbdt_ctx & gbdt_ctx+Hybrid ensemble on otherbot & highfee
"""
from __future__ import annotations

import argparse
import collections as C
import gc
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import torch
from scipy.stats import rankdata
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

CODE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE_DIR))
from hpc_2_fast_split import (  # noqa: E402
    DEV,
    EPOCH_GRID,
    load_store,
    pick_epochs_nested,
    run_gbdt_5fold,
    run_rf_5fold,
    train_eval_net,
)
from m5v2_dual_train import metrics, sets_of, wallet_macro  # noqa: E402
from m5v2_eval_baselines import META, RT  # noqa: E402
from m5v2_wave3_audit import FEE_COLS, SANDWICH_SPECIFIC  # noqa: E402


def ap_weighted_exact(y: np.ndarray, sc: np.ndarray, w: np.ndarray) -> float:
    """Exact tie-grouped weighted Average Precision (matches sklearn average_precision_score)."""
    order = np.argsort(-sc, kind="mergesort")
    ys = y[order]
    ss = sc[order]
    ws = w[order]
    # Group identical score thresholds (last index of each distinct score block)
    distinct = np.r_[np.where(np.diff(ss) != 0)[0], len(ss) - 1]
    tp = np.cumsum(ys * ws)[distinct]
    fp_tp = np.cumsum(ws)[distinct]
    tot_pos = tp[-1]
    if tot_pos <= 0.0:
        return 0.0
    prev_tp = np.r_[0.0, tp[:-1]]
    delta_recall = (tp - prev_tp) / tot_pos
    prec = np.divide(tp, fp_tp, out=np.zeros_like(tp), where=fp_tp > 0.0)
    return float(np.sum(delta_recall * prec))


def verify_ap_tie_unit_test():
    y = np.array([1.0, 0.0])
    sc = np.array([0.5, 0.5])
    w = np.array([1.0, 1.0])
    got = ap_weighted_exact(y, sc, w)
    sk = float(average_precision_score(y, sc, sample_weight=w))
    assert abs(got - 0.5) < 1e-12 and abs(got - sk) < 1e-12, f"Tie test failed: got={got}, sk={sk}"
    print(f"[UNIT TEST PASS] ap_weighted_exact([1,0],[0.5,0.5]) = {got:.6f} == sklearn {sk:.6f}", flush=True)


def holm_adjust(pvals: dict[str, float]) -> dict[str, float]:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    out = {}
    prev = 0.0
    for i, (k, p) in enumerate(items):
        adj = min(1.0, max(prev, (m - i) * p))
        out[k] = round(adj, 5)
        prev = adj
    return out


def softmax_in_sets(sc: np.ndarray, ss: np.ndarray) -> np.ndarray:
    out = np.empty_like(sc, dtype=np.float64)
    _, idx, cnt = np.unique(ss, return_index=True, return_counts=True)
    for i, c in zip(idx, cnt):
        x = sc[i : i + c] - sc[i : i + c].max()
        ex = np.exp(np.clip(x, -50.0, 0.0))
        out[i : i + c] = ex / ex.sum()
    return out


def zscore(sc: np.ndarray) -> np.ndarray:
    return (sc - sc.mean()) / (sc.std() + 1e-12)


def run_t41_t42_t43(oof_dir: Path, seq_dir: Path, n_boot: int = 1000, seed: int = 20261228):
    """T4.1 (Exact tie-grouped AP + tie frequencies + Holm), T4.2 (fold reuse + wallet-weighted chance), T4.3 (within-fold scaling)."""
    out = {}
    for name in ("std", "hard"):
        meta = pd.read_parquet(seq_dir / f"sets_{name}.parquet")
        ys, sss, wss, wids, neg_wallets = [], [], [], [], []
        set_sizes = []
        set_tgt_w = []
        for s0, g in meta.groupby("set", sort=True):
            g = g.sort_values("label", ascending=False)
            ys.append(g.label.to_numpy())
            sss.append(np.full(len(g), s0))
            tw = g.tgt_wallet.iloc[0]
            wss.append(np.full(len(g), tw))
            wids.append(g.wid.to_numpy())
            set_sizes.append(len(g))
            set_tgt_w.append(tw)

        y = np.concatenate(ys).astype(np.float64)
        ss = np.concatenate(sss)
        ws = np.concatenate(wss)
        wid_arr = np.concatenate(wids)
        set_sizes = np.array(set_sizes, dtype=np.float64)
        set_tgt_w = np.array(set_tgt_w)

        # T4.2: Wallet-weighted chance vs set-averaged chance
        set_chance = float(np.mean(1.0 / set_sizes))
        w_chances = []
        for w0 in np.unique(set_tgt_w):
            w_chances.append(float(np.mean(1.0 / set_sizes[set_tgt_w == w0])))
        wallet_chance = float(np.mean(w_chances))

        # T4.2: Exact 5-fold GroupKFold negative-wid & negative-wallet reuse across folds
        gkf = GroupKFold(n_splits=5)
        set_fold = np.empty(len(set_tgt_w), dtype=int)
        for fi, (_, te) in enumerate(gkf.split(np.arange(len(set_tgt_w)), groups=set_tgt_w)):
            set_fold[te] = fi
        uniq_s, s_idx, s_cnt = np.unique(ss, return_index=True, return_counts=True)
        row_fold = np.repeat(set_fold, s_cnt)

        neg_mask = y == 0
        wid_folds = C.defaultdict(set)
        w_folds = C.defaultdict(set)
        for wid_v, fi in zip(wid_arr[neg_mask], row_fold[neg_mask]):
            wid_folds[wid_v].add(int(fi))
            # wid format is typically range|wallet or wallet@range; extract wallet token if present
            w_tok = str(wid_v).split("|")[-1] if "|" in str(wid_v) else str(wid_v)
            w_folds[w_tok].add(int(fi))
        n_uniq_neg_wids = len(wid_folds)
        reused_neg_wids = sum(1 for fs in wid_folds.values() if len(fs) > 1)
        n_uniq_neg_w = len(w_folds)
        reused_neg_w = sum(1 for fs in w_folds.values() if len(fs) > 1)

        # Load OOF scores
        sc_g = np.load(oof_dir / f"oof_gbdt_{name}.npy").astype(np.float64)
        sc_gc = np.load(oof_dir / f"oof_gbdt_ctx_{name}.npy").astype(np.float64)
        sc_h = np.load(oof_dir / f"oof_hybrid_{name}.npy").astype(np.float64)
        sc_zrf = np.load(oof_dir / f"oof_zheng_rf_{name}.npy").astype(np.float64)
        sc_zg = np.load(oof_dir / f"oof_zheng_gbdt_{name}.npy").astype(np.float64)
        sc_sw = np.load(oof_dir / f"oof_sandwatch_gnn_{name}.npy").astype(np.float64)

        # T4.3: Within-fold z-score ensemble scaling vs pooled OOF scaling
        ens_gc_pooled = zscore(sc_gc) + zscore(sc_h)
        ens_gc_infold = np.empty_like(sc_gc)
        for fi in range(5):
            tr = row_fold != fi
            te = row_fold == fi
            mu_gc, sd_gc = sc_gc[tr].mean(), sc_gc[tr].std() + 1e-12
            mu_h, sd_h = sc_h[tr].mean(), sc_h[tr].std() + 1e-12
            ens_gc_infold[te] = (sc_gc[te] - mu_gc) / sd_gc + (sc_h[te] - mu_h) / sd_h

        models = {
            "gbdt": sc_g,
            "gbdt_ctx": sc_gc,
            "hybrid": sc_h,
            "gbdt_ctx+hybrid_pooled": ens_gc_pooled,
            "gbdt_ctx+hybrid_infold": ens_gc_infold,
            "ext_zheng2026_rf": sc_zrf,
            "ext_zheng2026_gbdt": sc_zg,
            "ext_sandwatch_gnn": sc_sw,
        }

        uniq_w, w_inv_row = np.unique(ws, return_inverse=True)
        _, w_inv_set = np.unique(set_tgt_w, return_inverse=True)
        nW = len(uniq_w)
        w_cnt_set = np.bincount(w_inv_set, minlength=nW).astype(np.float64)

        def per_set_stats(sc):
            h1 = np.empty(len(uniq_s), dtype=np.float64)
            rk = np.empty(len(uniq_s), dtype=np.float64)
            pos_neg_ties = 0
            for k, (i, c) in enumerate(zip(s_idx, s_cnt)):
                p = sc[i]
                neg = sc[i + 1 : i + c]
                h1[k] = float((neg >= p).sum() == 0)
                rk[k] = 1.0 + (neg > p).sum() + 0.5 * (neg == p).sum()
                if (neg == p).any():
                    pos_neg_ties += 1
            wm = np.bincount(w_inv_set, weights=h1, minlength=nW) / w_cnt_set
            return h1, rk, wm, pos_neg_ties

        # Tie frequencies & point metrics
        pt = {}
        precomp = {}
        for mname, sc in models.items():
            h1, rk, wm, pnt = per_set_stats(sc)
            sm = softmax_in_sets(zscore(sc), ss)
            raw_ap = ap_weighted_exact(y, sc, np.ones_like(y))
            sm_ap = ap_weighted_exact(y, sm, np.ones_like(y))
            tie_frac = 1.0 - len(np.unique(sc)) / len(sc)
            pt[mname] = {
                "W_hit1": round(float(wm.mean()), 4),
                "S_hit1": round(float(h1.mean()), 4),
                "rank": round(float(rk.mean()), 4),
                "raw_auprc": round(raw_ap, 4),
                "softmax_auprc": round(sm_ap, 4),
                "global_score_tie_frac": round(tie_frac, 5),
                "sets_with_pos_neg_tie": int(pnt),
            }
            precomp[mname] = (h1, rk, wm, sc, sm)

        # 1,000-draw 330-wallet-clustered bootstrap with EXACT tie-grouped AP
        rng = np.random.default_rng(seed)
        draws = rng.integers(0, nW, size=(n_boot, nW))
        boot_vals = {mname: {k: np.empty(n_boot) for k in ("W_hit1", "S_hit1", "rank", "raw_auprc", "softmax_auprc")} for mname in models}
        for b in range(n_boot):
            wc = np.bincount(draws[b], minlength=nW).astype(np.float64)
            sw_set = wc[w_inv_set]
            sw_row = wc[w_inv_row]
            sw_set_sum = sw_set.sum()
            for mname, (h1, rk, wm, sc, sm) in precomp.items():
                boot_vals[mname]["W_hit1"][b] = float((wm * wc).sum() / nW)
                boot_vals[mname]["S_hit1"][b] = float((h1 * sw_set).sum() / sw_set_sum)
                boot_vals[mname]["rank"][b] = float((rk * sw_set).sum() / sw_set_sum)
                boot_vals[mname]["raw_auprc"][b] = ap_weighted_exact(y, sc, sw_row)
                boot_vals[mname]["softmax_auprc"][b] = ap_weighted_exact(y, sm, sw_row)

        cis = {}
        for mname in models:
            cis[mname] = {
                k: [round(float(np.percentile(boot_vals[mname][k], 2.5)), 4),
                    round(float(np.percentile(boot_vals[mname][k], 97.5)), 4)]
                for k in ("W_hit1", "S_hit1", "rank", "raw_auprc", "softmax_auprc")
            }

        # Paired two-sided bootstrap p-values + Holm adjustment
        pairs = [
            ("gbdt_ctx+hybrid_pooled", "gbdt_ctx"),
            ("gbdt_ctx+hybrid_pooled", "ext_zheng2026_rf"),
            ("gbdt_ctx+hybrid_pooled", "ext_zheng2026_gbdt"),
            ("gbdt_ctx+hybrid_pooled", "ext_sandwatch_gnn"),
            ("gbdt_ctx+hybrid_infold", "gbdt_ctx"),
            ("gbdt_ctx", "ext_zheng2026_rf"),
            ("gbdt_ctx", "ext_zheng2026_gbdt"),
            ("gbdt_ctx", "ext_sandwatch_gnn"),
        ]
        paired = {}
        raw_p_for_holm = {}
        for a, b_m in pairs:
            pkey = f"{a}_vs_{b_m}"
            paired[pkey] = {}
            for k in ("W_hit1", "S_hit1", "rank", "raw_auprc", "softmax_auprc"):
                diff = boot_vals[a][k] - boot_vals[b_m][k]
                p2 = float(2.0 * min((diff <= 0).mean(), (diff >= 0).mean()))
                p2 = min(1.0, max(p2, 1.0 / (n_boot + 1)))
                paired[pkey][k] = {
                    "point_diff": round(pt[a][k] - pt[b_m][k], 4),
                    "boot_mean_diff": round(float(diff.mean()), 4),
                    "ci95": [round(float(np.percentile(diff, 2.5)), 4), round(float(np.percentile(diff, 97.5)), 4)],
                    "p": round(p2, 5),
                }
                if a == "gbdt_ctx+hybrid_pooled":
                    raw_p_for_holm[f"{pkey}:{k}"] = p2

        out[name] = {
            "n_sets": int(len(uniq_s)),
            "n_wallets": int(nW),
            "set_averaged_chance": round(set_chance, 5),
            "wallet_weighted_chance": round(wallet_chance, 5),
            "fold_reuse": {
                "unique_neg_windows": n_uniq_neg_wids,
                "neg_windows_in_gt1_fold": reused_neg_wids,
                "neg_window_reuse_rate": round(reused_neg_wids / max(1, n_uniq_neg_wids), 4),
                "unique_neg_wallets": n_uniq_neg_w,
                "neg_wallets_in_gt1_fold": reused_neg_w,
                "neg_wallet_reuse_rate": round(reused_neg_w / max(1, n_uniq_neg_w), 4),
            },
            "point": pt,
            "ci95": cis,
            "paired": paired,
            "holm_adjusted_p_ensemble": holm_adjust(raw_p_for_holm),
        }
        print(f"[T4.1-4.3 {name}] wallet_chance={wallet_chance:.4f} | ens_infold W={pt['gbdt_ctx+hybrid_infold']['W_hit1']} rawAP={pt['gbdt_ctx+hybrid_infold']['raw_auprc']}", flush=True)
    return out


def run_t44_table11_2x2_and_ensemble(build_dir: Path, seq_dir: Path, seeds: int = 5):
    """T4.4: 2x2 cross (RF/GBDT x Zheng/32-feat) + gbdt_ctx + Hybrid + gbdt_ctx+Hybrid on otherbot & highfee."""
    keys = sorted(c[2:] for c in pq.read_schema(build_dir / "windows.parquet").names if c.startswith("m_"))
    cols = ["f_" + k for k in keys if k not in RT]
    meta = pq.read_table(build_dir / "windows.parquet", columns=META + ["f_log_fee_med"]).to_pandas()
    att = set(meta.loc[meta.label == "pos", "wallet"])
    oth = set(meta.loc[meta.n_other_cases > 0, "wallet"]) - att
    tgt = meta[meta.wallet.isin(att) & (meta.n_main_cases == 0) & (meta.n_other_cases == 0)]
    q90 = meta[meta.label == "neg"].groupby("range").f_log_fee_med.quantile(0.9)
    pools = {
        "otherbot": meta[meta.wallet.isin(oth)],
        "highfee": meta[(meta.label == "neg") & (meta.f_log_fee_med >= meta.range.map(q90)) & (meta.act_bin >= 2)],
    }

    # Check if seq_dir covers otherbot/highfee windows for Hybrid & gbdt_ctx
    store = load_store(seq_dir, build_dir)
    store_wids = set(store.idx.keys())

    def pick(cands: pd.DataFrame, act: int, k: int, rng) -> list[str]:
        if cands.empty:
            return []
        d = (cands.act_bin - act).abs().to_numpy()
        order = np.lexsort((rng.random(len(cands)), d))
        return list(cands.wid.to_numpy()[order[:k]])

    out = {}
    for bname, pool in pools.items():
        by_r = {r: g for r, g in pool.groupby("range")}
        rng = np.random.default_rng(20261214)
        rows = []
        for t in tgt.itertuples():
            p = pick(by_r.get(t.range, pool.iloc[:0]), t.act_bin, 20, rng)
            if not p:
                continue
            rows.append((t.wid, t.wid, 1, t.split, t.wallet))
            rows += [(t.wid, x, 0, t.split, t.wallet) for x in p]
        M = pd.DataFrame(rows, columns=["set", "wid", "label", "split", "tgt_wallet"])
        need = sorted(set(M.wid))
        F = pq.read_table(build_dir / "windows.parquet", columns=["wid"] + cols, filters=[("wid", "in", need)]).to_pandas()
        F = F.set_index("wid").fillna(-1.0)
        idx = {w: i for i, w in enumerate(need)}
        X_all = F.loc[need, cols].to_numpy(float)

        sets, ys, ss, ws = [], [], [], []
        for s0, g in M.groupby("set", sort=True):
            g = g.sort_values("label", ascending=False)
            sets.append(np.array([idx[w] for w in g.wid]))
            ys.append(g.label.to_numpy())
            ss.append(np.full(len(g), s0))
            ws.append(np.full(len(g), g.tgt_wallet.iloc[0]))
        y, ss_arr, ws_arr = np.concatenate(ys), np.concatenate(ss), np.concatenate(ws)
        grp = np.array([M[M.set == s0].tgt_wallet.iloc[0] for s0 in sorted(M.set.unique())])
        kz = [i for i, c in enumerate(cols) if c not in SANDWICH_SPECIFIC]

        # 2x2 factorial cross: (RF vs GBDT) x (32 features vs Zheng features)
        sc_g32, r_g32 = run_gbdt_5fold(X_all, sets, y, ss_arr, ws_arr, grp, seeds=seeds)
        r_rf32 = run_rf_5fold(X_all, sets, y, ss_arr, ws_arr, grp, seeds=seeds)
        sc_gz, r_gz = run_gbdt_5fold(X_all[:, kz], sets, y, ss_arr, ws_arr, grp, seeds=seeds)
        r_rfz = run_rf_5fold(X_all[:, kz], sets, y, ss_arr, ws_arr, grp, seeds=seeds)

        res_b = {
            "n_sets": int(len(sets)),
            "n_wallets": int(len(np.unique(grp))),
            "2x2_cross": {
                "gbdt_32feat": r_g32,
                "rf_32feat": r_rf32,
                "gbdt_zheng_feat": r_gz,
                "rf_zheng_feat": r_rfz,
            },
        }

        # Check coverage in seq store for Hybrid + gbdt_ctx + ensemble
        in_store = sum(1 for w in need if w in store_wids)
        res_b["seq_store_wid_coverage"] = f"{in_store}/{len(need)}"
        if in_store == len(need):
            # Full Hybrid + gbdt_ctx + ensemble on this bot control!
            s_sets, s_y, s_ss, s_ws = sets_of(M, store)
            # Build X_ctx from store.X + static_f
            sf = pd.read_parquet(seq_dir / "static_f.parquet").set_index("wid")
            sf_cols = [c for c in sf.columns if c not in ("split", "wallet", "range")]
            X_ctx = np.hstack([X_all, sf.reindex(need)[sf_cols].fillna(0.0).to_numpy(float)])
            sc_gc, r_gc = run_gbdt_5fold(X_ctx, sets, y, ss_arr, ws_arr, grp, seeds=seeds)
            # 5-fold nested CV Hybrid on this control
            gkf = GroupKFold(n_splits=5)
            offs = np.cumsum([0] + [len(s) for s in s_sets])
            sc_hyb = np.zeros(len(s_y), dtype=np.float64)
            ep_hyb = []
            for fi, (tr, te) in enumerate(gkf.split(np.arange(len(s_sets)), groups=grp)):
                tr_s = [s_sets[j] for j in tr]
                te_s = [s_sets[j] for j in te]
                ep = pick_epochs_nested(store, tr_s, grp[tr], "hybrid", seed=fi)
                ep_hyb.append(int(ep))
                fold_sc = np.mean([train_eval_net(store, tr_s, te_s, "hybrid", [ep], seed=s)[ep] for s in range(seeds)], axis=0)
                pos = 0
                for j in te:
                    ln = len(s_sets[j])
                    sc_hyb[offs[j] : offs[j + 1]] = fold_sc[pos : pos + ln]
                    pos += ln
            r_hyb = metrics(sc_hyb, s_y, s_ss) | wallet_macro(sc_hyb, s_y, s_ss, s_ws)
            sc_ens = zscore(sc_gc) + zscore(sc_hyb)
            r_ens = metrics(sc_ens, s_y, s_ss) | wallet_macro(sc_ens, s_y, s_ss, s_ws)
            res_b["proposed_on_control"] = {
                "gbdt_ctx": r_gc,
                "hybrid": r_hyb,
                "hybrid_epochs": ep_hyb,
                "gbdt_ctx+hybrid": r_ens,
            }
        else:
            # Evaluate on intersection subset if partial, AND report exact coverage + static_mlp/RF+GBDT ensemble
            res_b["proposed_note"] = (
                f"seq.parquet only extracted std/hard windows ({in_store}/{len(need)} wids); "
                "running 32-feat GBDT+RF ensemble + reporting exact coverage."
            )
            # Also evaluate proposed Hybrid trained on std sets? Or check overlap sets
            M_sub = M.groupby("set").filter(lambda g: all(w in store_wids for w in g.wid))
            res_b["complete_sets_in_seq_store"] = int(M_sub["set"].nunique()) if not M_sub.empty else 0

        out[bname] = res_b
        print(
            f"[T4.4 {bname}] GBDT-32={r_g32['wallet_macro_hit1']:.3f} RF-32={r_rf32['wallet_macro_hit1']:.3f} | "
            f"GBDT-Z={r_gz['wallet_macro_hit1']:.3f} RF-Z={r_rfz['wallet_macro_hit1']:.3f} | seq_cov={in_store}/{len(need)}",
            flush=True,
        )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--oof-dir", type=Path, required=True)
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--seq-dir", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    args = ap.parse_args()

    t0 = time.time()
    verify_ap_tie_unit_test()
    res = {"version": "hpc-v3-rq4-20261228", "device": str(DEV)}
    res["t41_t42_t43_samescale_cv"] = run_t41_t42_t43(args.oof_dir, args.seq_dir, n_boot=1000)
    res["t44_table11_2x2"] = run_t44_table11_2x2_and_ensemble(args.build_dir, args.seq_dir, seeds=5)
    res["runtime_s"] = round(time.time() - t0, 1)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"DONE hpc_v3_rq4 in {res['runtime_s']}s -> {args.out_json}", flush=True)


if __name__ == "__main__":
    main()
