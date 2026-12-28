#!/usr/bin/env python3
"""HPC-V3 Job 4 Patch (T4.4 Proposed gbdt_ctx + Hybrid on otherbot & highfee):
  1. Rebuilds exact otherbot & highfee T2 sets from m5_pooled/windows.parquet.
  2. Extracts seq.parquet, pools.parquet, and static_f.parquet for ALL windows in otherbot & highfee
     into /datastore/dungtrt/solmev_v3_hpc/seq_bot/ (zero touch to original m5_pooled/seq_v1).
  3. Runs 5-fold wallet-disjoint nested CV on otherbot & highfee for:
     - gbdt_ctx (32 window + sequence/pool context summaries)
     - Hybrid neural ranker (5 seeds/fold, inner 4-fold nested epoch selection on GPU)
     - gbdt_ctx + Hybrid z-score ensemble (BOTH pooled and within-fold z-score scaling!)
  4. Computes exact tie-grouped weighted AP + 1,000-draw 330-wallet-clustered 95% CIs.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

CODE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE_DIR))
from m5v2_eval_baselines import META  # noqa: E402
from m5v2_dual_train import Store, sets_of  # noqa: E402
from hpc_2_fast_split import DEV, pick_epochs_nested, train_eval_net  # noqa: E402

SOL = "So11111111111111111111111111111111111111112"
PRODUCTS = [
    "Raydium AMM v4", "PumpSwap AMM", "DAMM v2 / cp_amm", "Raydium CPMM",
    "Raydium LaunchLab", "Meteora DLMM", "Orca Whirlpool", "Raydium CLMM",
]
SEQ_COLS = [
    "buy", "sol_side", "log_sol", "log_fee", "payer_diff", "multileg", "log_legs",
    "fee_rk_slot", "fee_rk_pool", "fee_rk_range", "txi_rk_slot", "log_txi", "slot_rel",
    "sp_n", "prev_other", "next_other", "prev_none", "next_none", "slot_n", "pool_busy",
] + [f"prod{i}" for i in range(len(PRODUCTS))] + [
    "prod_other", "log_dslot", "same_slot_prev", "same_pool_prev", "flip_same_pool", "w_slot_n",
]
POOL_COLS = [
    "p_busy", "p_traders", "p_fee_med", "p_payer_diff", "p_multileg", "p_w_share",
    "p_w_n", "p_w_flip", "p_w_fee_rk",
] + [f"prod{i}" for i in range(len(PRODUCTS))] + ["prod_other"]


def pct_rank(s: pd.Series, by: pd.Series) -> pd.Series:
    return s.groupby(by).rank(pct=True, method="average")


def range_context(ev: pd.DataFrame) -> pd.DataFrame:
    ev = ev.sort_values(["slot", "tx_index"]).reset_index(drop=True)
    ev["buy"] = (ev.token_in == SOL).astype(np.float32)
    sol_in = pd.to_numeric(ev.amount_in, errors="coerce").fillna(0)
    sol_out = pd.to_numeric(ev.amount_out, errors="coerce").fillna(0)
    ev["sol_side"] = ((ev.token_in == SOL) | (ev.token_out == SOL)).astype(np.float32)
    ev["log_sol"] = np.log1p(np.where(ev.token_in == SOL, sol_in, np.where(ev.token_out == SOL, sol_out, 0)) / 1e6)
    ev["log_fee"] = np.log1p(ev.fee_lamports.astype(float))
    ev["payer_diff"] = (ev.fee_payer.astype(str) != ev.trader.astype(str)).astype(np.float32)
    ev["multileg"] = (ev.n_legs > 1).astype(np.float32)
    ev["log_legs"] = np.log1p(ev.n_legs.astype(float))
    sp = ev.slot.astype(str) + "|" + ev.pool.astype(str)
    ev["fee_rk_slot"] = pct_rank(ev.fee_lamports, ev.slot)
    ev["fee_rk_pool"] = pct_rank(ev.fee_lamports, ev.pool.astype(str))
    ev["fee_rk_range"] = ev.fee_lamports.rank(pct=True)
    ev["txi_rk_slot"] = pct_rank(ev.tx_index, ev.slot)
    ev["log_txi"] = np.log1p(ev.tx_index.astype(float))
    ev["slot_rel"] = (ev.slot - ev.slot.min()) / max(1, ev.slot.max() - ev.slot.min())
    g = ev.groupby(sp, sort=False)
    tr = ev.trader.astype(str)
    prev_tr, next_tr = g.trader.shift(1).astype(str), g.trader.shift(-1).astype(str)
    ev["sp_n"] = np.log1p(g.trader.transform("size").astype(float))
    ev["prev_other"] = ((prev_tr != "nan") & (prev_tr != tr)).astype(np.float32)
    ev["next_other"] = ((next_tr != "nan") & (next_tr != tr)).astype(np.float32)
    ev["prev_none"] = (prev_tr == "nan").astype(np.float32)
    ev["next_none"] = (next_tr == "nan").astype(np.float32)
    ev["slot_n"] = np.log1p(ev.groupby("slot").slot.transform("size").astype(float))
    ev["pool_busy"] = np.log1p(ev.groupby(ev.pool.astype(str)).slot.transform("size").astype(float))
    for i, p in enumerate(PRODUCTS):
        ev[f"prod{i}"] = (ev["product"].astype(str) == p).astype(np.float32)
    ev["prod_other"] = 1.0 - ev[[f"prod{i}" for i in range(len(PRODUCTS))]].sum(axis=1)
    return ev


def build_bot_sets(meta: pd.DataFrame, mode: str, K: int = 20, seed: int = 20261214) -> pd.DataFrame:
    """Exact replica of m5v2_t2_botneg.py set construction for otherbot and highfee."""
    att = set(meta.loc[meta.label == "pos", "wallet"])
    tgt = meta[meta.wallet.isin(att) & (meta.n_main_cases == 0) & (meta.n_other_cases == 0)]
    if mode == "otherbot":
        neg_all = meta[(~meta.wallet.isin(att)) & (meta.n_other_cases > 0)]
    else:
        q90 = float(meta["f_log_fee_med"].quantile(0.90))
        neg_all = meta[(~meta.wallet.isin(att)) & (meta.n_main_cases == 0) & (meta.n_other_cases == 0) & (meta.f_log_fee_med >= q90)]

    by_r = {r: g for r, g in neg_all.groupby("range")}
    rng = np.random.default_rng(seed)
    rows = []
    for t in tgt.itertuples():
        cands = by_r.get(t.range)
        if cands is None or len(cands) == 0:
            continue
        same_bin = cands[cands.act_bin == t.act_bin]
        if len(same_bin) >= K:
            pick = rng.choice(same_bin.wid.to_numpy(), size=K, replace=False)
        else:
            d = np.abs(cands.act_bin.to_numpy() - t.act_bin)
            order = np.argsort(d + rng.uniform(0, 1e-6, len(d)))
            pick = cands.wid.to_numpy()[order[: min(K, len(cands))]]
        rows.append((t.wid, t.wid, 1, t.range, t.split, t.wallet))
        rows += [(t.wid, str(x), 0, t.range, t.split, t.wallet) for x in pick]
    return pd.DataFrame(rows, columns=["set", "wid", "label", "range", "split", "tgt_wallet"])


def extract_seq_pools(build_dir: Path, event_dirs: list[Path], out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = pq.read_table(build_dir / "windows.parquet", columns=META + ["f_log_fee_med"]).to_pandas()
    O = build_bot_sets(meta, "otherbot")
    H = build_bot_sets(meta, "highfee")
    O.to_parquet(out_dir / "sets_otherbot.parquet", index=False)
    H.to_parquet(out_dir / "sets_highfee.parquet", index=False)

    need = set(O.wid) | set(H.wid)
    wmeta = meta[meta.wid.isin(need)][["wid", "range", "wallet"]]
    by_range = {r: dict(zip(g.wallet, g.wid)) for r, g in wmeta.groupby("range")}
    print(f"[Extract] need {len(need)} windows across {len(by_range)} ranges", flush=True)

    # Normalize range keys to bare 'r-...' (handles 'early/range=r-...', 'x546/range=r-...', 'range=r-...')
    by_rid = {}
    for rg, wmap in by_range.items():
        rid = rg.split("range=")[-1]
        by_rid.setdefault(rid, {}).update(wmap)

    range_to_file = {}
    for ed in event_dirs:
        if not ed.exists():
            continue
        for fp in ed.rglob("*.parquet"):
            parts = fp.stem.split("_", 1)
            if len(parts) == 2 and parts[1] in by_rid and parts[1] not in range_to_file:
                range_to_file[parts[1]] = fp
    if not range_to_file:
        raise RuntimeError(f"Matched 0/{len(by_rid)} ranges; sample={list(by_rid.keys())[:5]}")
    by_range = by_rid

    print(f"[Extract] matched {len(range_to_file)}/{len(by_range)} ranges on disk", flush=True)
    sw = pw = None
    n_sw = n_pw = 0
    for rg, fp in sorted(range_to_file.items()):
        want = by_range[rg]
        ev = pq.read_table(fp).to_pandas()
        for c in ["fee_payer", "trader", "pool", "product", "token_in", "token_out"]:
            if c in ev.columns:
                ev[c] = ev[c].astype(str)
        ev = range_context(ev)
        pool_stats = ev.groupby("pool").agg(
            p_busy=("slot", "size"), p_traders=("trader", "nunique"),
            p_fee_med=("log_fee", "median"), p_payer_diff=("payer_diff", "mean"),
            p_multileg=("multileg", "mean"),
        )
        sub = ev[ev.trader.isin(want.keys())].copy()
        if sub.empty:
            continue
        sub["wid"] = sub.trader.map(want)
        sub = sub.sort_values(["wid", "slot", "tx_index"])
        gw = sub.groupby("wid", sort=False)
        dslot = gw.slot.diff()
        sub["log_dslot"] = np.log1p(dslot.fillna(-1).clip(lower=0)).where(dslot.notna(), -1.0)
        sub["same_slot_prev"] = (dslot == 0).astype(np.float32)
        sub["same_pool_prev"] = (gw.pool.shift(1) == sub.pool).astype(np.float32)
        gwp = sub.groupby(["wid", "pool"], sort=False)
        sub["flip_same_pool"] = ((gwp.buy.shift(1).notna()) & (gwp.buy.shift(1) != sub.buy)).astype(np.float32)
        sub["w_slot_n"] = np.log1p(sub.groupby(["wid", "slot"]).slot.transform("size").astype(float))
        sub["t"] = gw.cumcount()
        seq = sub[["wid", "t", "slot", "pool"] + SEQ_COLS].copy()
        seq[SEQ_COLS] = seq[SEQ_COLS].astype(np.float32)
        st = pa.Table.from_pandas(seq, preserve_index=False)
        sw = sw or pq.ParquetWriter(out_dir / "seq.parquet", st.schema)
        sw.write_table(st)
        n_sw += len(seq)

        pw_df = sub.groupby(["wid", "pool"]).agg(
            p_w_n=("slot", "size"), p_w_flip=("flip_same_pool", "mean"),
            p_w_fee_rk=("fee_rk_pool", "mean"),
            **{f"prod{i}": (f"prod{i}", "max") for i in range(len(PRODUCTS))},
            prod_other=("prod_other", "max"),
        ).reset_index()
        pw_df = pw_df.join(pool_stats, on="pool")
        pw_df["p_w_share"] = pw_df.p_w_n / pw_df.p_busy
        pw_df["p_busy"] = np.log1p(pw_df.p_busy)
        pw_df["p_traders"] = np.log1p(pw_df.p_traders)
        pw_df["p_w_n"] = np.log1p(pw_df.p_w_n)
        pw_df = pw_df[["wid", "pool"] + POOL_COLS]
        pw_df[POOL_COLS] = pw_df[POOL_COLS].astype(np.float32)
        pt = pa.Table.from_pandas(pw_df, preserve_index=False)
        pw = pw or pq.ParquetWriter(out_dir / "pools.parquet", pt.schema)
        pw.write_table(pt)
        n_pw += len(pw_df)

    if sw:
        sw.close()
    if pw:
        pw.close()

    # Build static_f.parquet
    pf = pq.ParquetFile(build_dir / "windows.parquet")
    cols = ["wid"] + [c for c in pf.schema_arrow.names if c.startswith("f_")]
    vals = pa.array(sorted(need))
    t = pa.concat_tables([
        (g := pf.read_row_group(i, columns=cols)).filter(pc.is_in(g["wid"], value_set=vals))
        for i in range(pf.num_row_groups)
    ])
    pq.write_table(t, out_dir / "static_f.parquet")
    # Write extract_meta.json required by m5v2_dual_train.Store
    (out_dir / "extract_meta.json").write_text(json.dumps({"seq_cols": SEQ_COLS, "pool_cols": POOL_COLS}, indent=1))
    print(f"[Extract DONE] seq_rows={n_sw}, pool_rows={n_pw}, static_f={t.num_rows}", flush=True)
    return O, H


def exact_ap_weighted(sc: np.ndarray, y: np.ndarray, w: np.ndarray) -> float:
    """Exact tie-grouped weighted Average Precision matching sklearn.average_precision_score."""
    order = np.argsort(-sc, kind="mergesort")
    sc_s, y_s, w_s = sc[order], y[order], w[order]
    # Group ties at identical scores
    distinct = np.r_[np.where(np.diff(sc_s) != 0)[0], len(sc_s) - 1]
    tp = np.cumsum(y_s * w_s)[distinct]
    fp_tp = np.cumsum(w_s)[distinct]
    tot_pos = tp[-1]
    if tot_pos <= 0.0:
        return 0.0
    tp_diff = np.r_[tp[0], np.diff(tp)]
    prec = np.divide(tp, fp_tp, out=np.zeros_like(tp), where=fp_tp > 0.0)
    return float(np.sum(tp_diff * prec) / tot_pos)


def eval_wallet_boot(sc: np.ndarray, y: np.ndarray, ss: np.ndarray, ws: np.ndarray, n_boot: int = 1000, seed: int = 20261228) -> dict:
    uniq_s, s_idx, s_cnt = np.unique(ss, return_index=True, return_counts=True)
    set_w = np.array([ws[i] for i in s_idx])
    uniq_w, w_inv_row = np.unique(ws, return_inverse=True)
    _, w_inv_set = np.unique(set_w, return_inverse=True)
    nW = len(uniq_w)
    w_cnt_set = np.bincount(w_inv_set, minlength=nW).astype(np.float64)

    h1 = np.empty(len(uniq_s), dtype=np.float64)
    rk = np.empty(len(uniq_s), dtype=np.float64)
    for k, (i, c) in enumerate(zip(s_idx, s_cnt)):
        p = sc[i]
        neg = sc[i + 1 : i + c]
        h1[k] = float((neg >= p).sum() == 0)
        rk[k] = 1.0 + (neg > p).sum() + 0.5 * (neg == p).sum()
    wm = np.bincount(w_inv_set, weights=h1, minlength=nW) / w_cnt_set
    ap_pt = float(average_precision_score(y, sc))

    rng = np.random.default_rng(seed)
    b_w, b_s, b_ap = np.empty(n_boot), np.empty(n_boot), np.empty(n_boot)
    for b in range(n_boot):
        draw = rng.integers(0, nW, size=nW)
        wc = np.bincount(draw, minlength=nW).astype(np.float64)
        b_w[b] = float(np.sum(wm * wc) / nW)
        sw_set = wc[w_inv_set]
        b_s[b] = float(np.sum(h1 * sw_set) / np.sum(sw_set))
        b_ap[b] = exact_ap_weighted(sc, y, wc[w_inv_row])

    return {
        "W_hit1": round(float(wm.mean()), 4),
        "W_hit1_ci95": [round(float(np.percentile(b_w, 2.5)), 4), round(float(np.percentile(b_w, 97.5)), 4)],
        "S_hit1": round(float(h1.mean()), 4),
        "S_hit1_ci95": [round(float(np.percentile(b_s, 2.5)), 4), round(float(np.percentile(b_s, 97.5)), 4)],
        "rank": round(float(rk.mean()), 4),
        "raw_auprc": round(ap_pt, 4),
        "raw_auprc_ci95": [round(float(np.percentile(b_ap, 2.5)), 4), round(float(np.percentile(b_ap, 97.5)), 4)],
    }


def zscore(a: np.ndarray) -> np.ndarray:
    return (a - a.mean()) / (a.std() + 1e-12)


def run_proposed_on_bot(build_dir: Path, seq_bot_dir: Path, regime: str, seeds: int = 5):
    M = pd.read_parquet(seq_bot_dir / f"sets_{regime}.parquet")
    wids = sorted(M.wid.unique().tolist())
    store = Store(seq_bot_dir, build_dir, wids)
    # Keep sets where all wids exist in store
    M = M.groupby("set").filter(lambda g: all(w in store.idx for w in g.wid)).reset_index(drop=True)
    s_sets, s_y, s_ss, s_ws = sets_of(M, store)
    grp = np.array([M.loc[M.set == s_id, "tgt_wallet"].iloc[0] for s_id in sorted(M.set.unique())])

    # Build X_ctx (32 static + sequence mean/max + pool mean) matching hpc_2_fast_split
    rows_X = []
    for s_id, g in M.groupby("set", sort=True):
        g = g.sort_values("label", ascending=False)
        for wid in g.wid.to_numpy():
            ix = store.idx[wid]
            x32 = store.X[ix]
            m = store.Sm[ix]
            pm = store.Pm[ix]
            seq_m = store.S[ix][m].mean(axis=0) if m.any() else np.zeros(store.S.shape[2], dtype=np.float32)
            seq_x = store.S[ix][m].max(axis=0) if m.any() else np.zeros(store.S.shape[2], dtype=np.float32)
            pool_m = store.P[ix][pm].mean(axis=0) if pm.any() else np.zeros(store.P.shape[2], dtype=np.float32)
            rows_X.append(np.concatenate([x32, seq_m, seq_x, pool_m]))
    X_ctx = np.asarray(rows_X, dtype=np.float32)

    gkf = GroupKFold(n_splits=5)
    offs = np.cumsum([0] + [len(s) for s in s_sets])
    sc_gc = np.zeros(len(s_y), dtype=np.float64)
    sc_hyb = np.zeros(len(s_y), dtype=np.float64)
    sc_ens_infold = np.zeros(len(s_y), dtype=np.float64)
    ep_hyb = []

    for fi, (tr, te) in enumerate(gkf.split(np.arange(len(s_sets)), groups=grp)):
        tr_idx = np.concatenate([np.arange(offs[j], offs[j + 1]) for j in tr])
        te_idx = np.concatenate([np.arange(offs[j], offs[j + 1]) for j in te])

        # GBDT + context (5 seeds)
        gc_tr_preds = []
        gc_te_preds = []
        for s in range(seeds):
            clf = HistGradientBoostingClassifier(max_iter=200, max_depth=6, learning_rate=0.05, random_state=s)
            clf.fit(X_ctx[tr_idx], s_y[tr_idx])
            gc_tr_preds.append(clf.decision_function(X_ctx[tr_idx]))
            gc_te_preds.append(clf.decision_function(X_ctx[te_idx]))
        gc_tr_m = np.mean(gc_tr_preds, axis=0)
        gc_te_m = np.mean(gc_te_preds, axis=0)
        sc_gc[te_idx] = gc_te_m

        # Hybrid neural (nested epoch selection + 5 seeds on GPU)
        tr_s = [s_sets[j] for j in tr]
        te_s = [s_sets[j] for j in te]
        ep = pick_epochs_nested(store, tr_s, grp[tr], "hybrid", seed=fi)
        ep_hyb.append(int(ep))
        hyb_te_m = np.mean([train_eval_net(store, tr_s, te_s, "hybrid", [ep], seed=s)[ep] for s in range(seeds)], axis=0)
        sc_hyb[te_idx] = hyb_te_m

        # Within-fold z-score scaling (fit mu/sd on train GBDT + val/train Hybrid stats)
        # Note: compute train Hybrid score once at epoch ep (seed 0) for strict in-fold standardization
        hyb_tr_m = train_eval_net(store, tr_s, tr_s, "hybrid", [ep], seed=0)[ep]
        z_gc_te = (gc_te_m - gc_tr_m.mean()) / (gc_tr_m.std() + 1e-12)
        z_hyb_te = (hyb_te_m - hyb_tr_m.mean()) / (hyb_tr_m.std() + 1e-12)
        sc_ens_infold[te_idx] = z_gc_te + z_hyb_te
        print(f"[{regime} fold {fi+1}/5] ep={ep} done", flush=True)

    sc_ens_pooled = zscore(sc_gc) + zscore(sc_hyb)
    return {
        "n_sets": int(len(s_sets)),
        "n_wallets": int(len(np.unique(grp))),
        "hybrid_nested_epochs": ep_hyb,
        "gbdt_ctx": eval_wallet_boot(sc_gc, s_y, s_ss, s_ws),
        "hybrid": eval_wallet_boot(sc_hyb, s_y, s_ss, s_ws),
        "gbdt_ctx+hybrid_pooled": eval_wallet_boot(sc_ens_pooled, s_y, s_ss, s_ws),
        "gbdt_ctx+hybrid_infold": eval_wallet_boot(sc_ens_infold, s_y, s_ss, s_ws),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--event-dirs", type=Path, nargs="+", required=True)
    ap.add_argument("--seq-bot-dir", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    args = ap.parse_args()

    t0 = time.time()
    if (args.seq_bot_dir / "seq.parquet").exists() and (args.seq_bot_dir / "static_f.parquet").exists():
        (args.seq_bot_dir / "extract_meta.json").write_text(json.dumps({"seq_cols": SEQ_COLS, "pool_cols": POOL_COLS}, indent=1))
        print("[Extract SKIP] reusing existing seq_bot parquet files", flush=True)
    else:
        extract_seq_pools(args.build_dir, args.event_dirs, args.seq_bot_dir)
    out = {"version": "hpc-v3-rq4-bot-20261228", "device": str(DEV)}
    for reg in ("otherbot", "highfee"):
        out[reg] = run_proposed_on_bot(args.build_dir, args.seq_bot_dir, reg, seeds=5)
        print(f"[{reg} SUMMARY] gbdt_ctx={out[reg]['gbdt_ctx']['W_hit1']}/{out[reg]['gbdt_ctx']['S_hit1']} | ens={out[reg]['gbdt_ctx+hybrid_infold']['W_hit1']}/{out[reg]['gbdt_ctx+hybrid_infold']['S_hit1']}", flush=True)
    out["runtime_s"] = round(time.time() - t0, 1)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"DONE hpc_v3_rq4_bot in {out['runtime_s']}s -> {args.out_json}", flush=True)


if __name__ == "__main__":
    main()
