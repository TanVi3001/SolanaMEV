#!/usr/bin/env python3
"""M5 v2, step 3 data: per-swap sequences and wallet-pool neighbourhoods for the T2 benchmark.

Rebuilds the two T2 set tables exactly as step 2 did (m5v2_eval_baselines.build_t2 for the standard sets;
range + activity bin + median-fee bin for the hard sets, same seed and order as m5v2_t2_hardneg.py) and, for every
window in them, writes
  seq.parquet  : one row per swap of the window, with per-swap context that the window features only summarise
                 (fee rank inside its slot and pool, position in the slot, neighbours in the same slot and pool,
                 gap to the wallet's previous swap, direction change in the same pool, ...);
  pools.parquet: one row per (window, pool) with pool-level context (activity, distinct traders, median fee,
                 share of swaps whose fee payer differs from the trader, the wallet's share of the pool);
  sets_std.parquet, sets_hard.parquet: the set tables.
No label information is used to compute these features: T2 targets have no strict case in their cluster.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).parent))
from m5v2_eval_baselines import META, build_t2  # noqa: E402

SOL = "So11111111111111111111111111111111111111112"
PRODUCTS = ["Raydium AMM v4", "PumpSwap AMM", "DAMM v2 / cp_amm", "Raydium CPMM", "Raydium LaunchLab",
            "Meteora DLMM", "Orca Whirlpool", "Raydium CLMM"]
VERSION = "m5v2-seq-1.0.0"


def hard_sets(meta: pd.DataFrame) -> pd.DataFrame:
    """Same construction as m5v2_t2_hardneg.py (seed 20261214, K=20, iteration order of tgt)."""
    meta = meta.copy()
    meta["fee_bin"] = np.floor(meta.f_log_fee_med * 2).astype(int)
    att = set(meta.loc[meta.label == "pos", "wallet"])
    tgt = meta[meta.wallet.isin(att) & (meta.n_main_cases == 0) & (meta.n_other_cases == 0)]
    neg = meta[meta.label == "neg"]
    pool = {k: g.wid.to_numpy() for k, g in neg.groupby(["range", "act_bin", "fee_bin"])}
    rng = np.random.default_rng(20261214)
    rows = []
    for t in tgt.itertuples():
        c = pool.get((t.range, t.act_bin, t.fee_bin), np.array([]))
        if len(c) == 0:
            continue
        p = rng.choice(c, size=min(20, len(c)), replace=False)
        rows.append((t.wid, t.wid, 1, t.range, t.split, t.wallet))
        rows += [(t.wid, x, 0, t.range, t.split, t.wallet) for x in p]
    return pd.DataFrame(rows, columns=["set", "wid", "label", "range", "split", "tgt_wallet"])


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
    # same-slot same-pool swaps by others between this wallet's consecutive swaps (sandwich-like bracketing)
    ev["slot_n"] = np.log1p(ev.groupby("slot").slot.transform("size").astype(float))
    ev["pool_busy"] = np.log1p(ev.groupby(ev.pool.astype(str)).slot.transform("size").astype(float))
    for i, p in enumerate(PRODUCTS):
        ev[f"prod{i}"] = (ev["product"].astype(str) == p).astype(np.float32)
    ev["prod_other"] = 1.0 - ev[[f"prod{i}" for i in range(len(PRODUCTS))]].sum(axis=1)
    return ev


SEQ_COLS = ["buy", "sol_side", "log_sol", "log_fee", "payer_diff", "multileg", "log_legs", "fee_rk_slot", "fee_rk_pool",
            "fee_rk_range", "txi_rk_slot", "log_txi", "slot_rel", "sp_n", "prev_other", "next_other", "prev_none",
            "next_none", "slot_n", "pool_busy"] + [f"prod{i}" for i in range(len(PRODUCTS))] + ["prod_other",
            "log_dslot", "same_slot_prev", "same_pool_prev", "flip_same_pool", "w_slot_n"]
POOL_COLS = ["p_busy", "p_traders", "p_fee_med", "p_payer_diff", "p_multileg", "p_w_share", "p_w_n", "p_w_flip",
             "p_w_fee_rk"] + [f"prod{i}" for i in range(len(PRODUCTS))] + ["prod_other"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", type=Path, required=True)
    ap.add_argument("--data", type=Path, required=True, help="build_v1 dir with windows.parquet")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    meta = pq.read_table(a.data / "windows.parquet", columns=META + ["f_log_fee_med"]).to_pandas()
    S = build_t2(meta.drop(columns=["f_log_fee_med"]), 20, 20261214)
    H = hard_sets(meta)
    S.to_parquet(a.out / "sets_std.parquet", index=False)
    H.to_parquet(a.out / "sets_hard.parquet", index=False)
    need = set(S.wid) | set(H.wid)
    wmeta = meta[meta.wid.isin(need)][["wid", "range", "wallet"]]
    by_range = {r: dict(zip(g.wallet, g.wid)) for r, g in wmeta.groupby("range")}
    man = json.loads((a.events / "manifest.json").read_text())
    sw = pw = None
    n_sw = n_pw = 0
    for r in man["ranges"]:
        want = by_range.get(r["range"])
        if not want:
            continue
        ev = pq.read_table(a.events / r["file"]).to_pandas()
        for c in ["fee_payer", "trader", "pool", "product", "token_in", "token_out"]:
            ev[c] = ev[c].astype(str)
        ev = range_context(ev)
        pool_stats = ev.groupby("pool").agg(p_busy=("slot", "size"), p_traders=("trader", "nunique"),
                                            p_fee_med=("log_fee", "median"), p_payer_diff=("payer_diff", "mean"),
                                            p_multileg=("multileg", "mean"))
        sub = ev[ev.trader.isin(want.keys())].copy()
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
        sw = sw or pq.ParquetWriter(a.out / "seq.parquet", st.schema)
        sw.write_table(st)
        n_sw += len(seq)
        pw_df = sub.groupby(["wid", "pool"]).agg(p_w_n=("slot", "size"), p_w_flip=("flip_same_pool", "mean"),
                                                 p_w_fee_rk=("fee_rk_pool", "mean"),
                                                 **{f"prod{i}": (f"prod{i}", "max") for i in range(len(PRODUCTS))},
                                                 prod_other=("prod_other", "max")).reset_index()
        pw_df = pw_df.join(pool_stats, on="pool")
        pw_df["p_w_share"] = pw_df.p_w_n / pw_df.p_busy
        pw_df["p_busy"] = np.log1p(pw_df.p_busy)
        pw_df["p_traders"] = np.log1p(pw_df.p_traders)
        pw_df["p_w_n"] = np.log1p(pw_df.p_w_n)
        pw_df = pw_df[["wid", "pool"] + POOL_COLS]
        pw_df[POOL_COLS] = pw_df[POOL_COLS].astype(np.float32)
        pt = pa.Table.from_pandas(pw_df, preserve_index=False)
        pw = pw or pq.ParquetWriter(a.out / "pools.parquet", pt.schema)
        pw.write_table(pt)
        n_pw += len(pw_df)
    sw.close()
    pw.close()
    meta_out = {"version": VERSION, "windows_needed": len(need), "seq_rows": n_sw, "pool_rows": n_pw,
                "std_sets": int(S.set.nunique()), "hard_sets": int(H.set.nunique()), "seq_cols": SEQ_COLS,
                "pool_cols": POOL_COLS,
                "events_manifest_sha256": hashlib.sha256((a.events / "manifest.json").read_bytes()).hexdigest()}
    (a.out / "extract_meta.json").write_text(json.dumps(meta_out, indent=1))
    print(json.dumps({k: v for k, v in meta_out.items() if not k.endswith("cols")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
