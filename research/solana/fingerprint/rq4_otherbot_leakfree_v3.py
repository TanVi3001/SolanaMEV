#!/usr/bin/env python3
"""[P25] Exact Table-XI-Aligned Proposed Models (gbdt_ctx, Hybrid, GBDT+ctx+Hybrid)
on `otherbot` (Unmasked & Flip-Masked) and `highfee` Controls.

Fixes a subtle set-construction mismatch found during audit of `hpc_v3_rq4_bot.py`:
  - Frozen `m5v2_t2_botneg.py` (which produced Table XI) defines:
      * `otherbot` negatives at WALLET level: all windows of wallets in `oth = {w: any n_other_cases > 0} - att`
        (matched by same/nearest `act_bin` within the cluster), NOT window-level `n_other_cases > 0`!
      * `highfee` negatives using PER-RANGE 90th-percentile fee AND `act_bin >= 2`, NOT global q90!
  - By matching frozen `m5v2_t2_botneg.py` verbatim (same `K=20`, `SEED=20261214`, `pick()`),
    this script evaluates `gbdt_ctx`, nested `Hybrid`, and `GBDT+ctx+Hybrid` (pooled & in-fold
    z-score scaling, 5-fold wallet-disjoint nested CV, 5 seeds/fold, 1,000-draw 330-wallet-clustered
    bootstrap CIs, exact tie-grouped weighted AP) on the EXACT Table XI sets, alongside a
    `mask_flip` ablation on `otherbot` (dropping `flip_same_pool` and `p_w_flip`) and a strict
    out-of-round-trip `otherbot_oot` sensitivity (`n_other_cases == 0` for both positives & negatives).
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "max_split_size_mb:64")

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import torch
if torch.cuda.is_available():
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "research" / "solana" / "fingerprint"))
sys.path.insert(0, str(REPO / "research" / "solana" / "jobs" / "hpc_v3"))

from m5v2_eval_baselines import META, RT, fit_gbdt  # noqa: E402
from m5v2_dual_train import Dual, Store, VARIANTS, sets_of  # noqa: E402
from hpc_2_fast_split import DEV, EPOCH_GRID, listwise_ce_vectorized  # noqa: E402
from hpc_v3_rq4_bot import (  # noqa: E402
    POOL_COLS,
    PRODUCTS,
    SEQ_COLS,
    eval_wallet_boot,
    range_context,
    zscore,
)


class CompactStore:
    """Memory-lean CSR-backed exact equivalent of `m5v2_dual_train.Store` (~25 MB RAM vs 850 MB).
    Stores only real (non-padded) swap and pool rows in contiguous flat float32 arrays,
    building dense `(B, lb, Ds)` / `(B, pb, Dp)` tensors strictly per mini-batch."""

    def __init__(self, seq_dir: Path, wids: list[str], drop_seq: list[str] = (), drop_pool: list[str] = ()):
        em = json.loads((seq_dir / "extract_meta.json").read_text())
        raw_sc, raw_pc = em["seq_cols"], em["pool_cols"]
        self.seq_cols = [c for c in raw_sc if c not in drop_seq]
        self.pool_cols = [c for c in raw_pc if c not in drop_pool]
        self.idx = {w: i for i, w in enumerate(wids)}
        n = len(wids)
        wid_set = set(wids)

        # Static 32 features
        keys = sorted(c[2:] for c in pq.read_schema(seq_dir / "static_f.parquet").names if c.startswith("f_"))
        self.static_cols = ["f_" + k for k in keys if k not in RT]
        F = pq.read_table(seq_dir / "static_f.parquet", columns=["wid"] + self.static_cols).to_pandas()
        F = F[F.wid.isin(wid_set)].set_index("wid")
        self.X = F.loc[wids, self.static_cols].to_numpy(np.float32)
        self.Xnan = np.isnan(self.X)
        del F

        # Compact CSR for sequence rows (capped at L_MAX=128 matching Store) — vectorized (<0.5s)
        seq = pq.read_table(seq_dir / "seq.parquet", columns=["wid", "t"] + self.seq_cols).to_pandas()
        seq = seq[seq.wid.isin(wid_set)].copy()
        seq["_ix"] = seq["wid"].map(self.idx).to_numpy(np.int32)
        seq.sort_values(["_ix", "t"], kind="mergesort", inplace=True)
        ix_arr = seq["_ix"].to_numpy(np.int32)
        vals = seq[self.seq_cols].to_numpy(np.float32)
        del seq
        u_ix, starts, counts = np.unique(ix_arr, return_index=True, return_counts=True)
        self.s_len = np.zeros(n, dtype=np.int32)
        keep_slices = []
        for ix, st, cnt in zip(u_ix, starts, counts):
            if cnt <= 128:
                keep_slices.append(vals[st : st + cnt])
                self.s_len[ix] = cnt
            else:
                sel = np.linspace(0, cnt - 1, 128).round().astype(int)
                keep_slices.append(vals[st + sel])
                self.s_len[ix] = 128
        self.s_off = np.zeros(n + 1, dtype=np.int64)
        np.cumsum(self.s_len, out=self.s_off[1:])
        # Place chunks in index order (u_ix is sorted ascending, non-empty slices match exact order)
        self.S_flat = np.vstack(keep_slices).astype(np.float32)
        del keep_slices, vals, ix_arr

        # Compact CSR for pool rows (capped at P_MAX=16 matching Store) — vectorized (<0.5s)
        read_pc = list(dict.fromkeys(["wid", "p_w_n"] + self.pool_cols))
        pools = pq.read_table(seq_dir / "pools.parquet", columns=read_pc).to_pandas()
        pools = pools[pools.wid.isin(wid_set)].copy()
        pools["_ix"] = pools["wid"].map(self.idx).to_numpy(np.int32)
        pools.sort_values(["_ix", "p_w_n"], ascending=[True, False], kind="mergesort", inplace=True)
        ix_arr = pools["_ix"].to_numpy(np.int32)
        vals = pools[self.pool_cols].to_numpy(np.float32)
        del pools
        u_ix, starts, counts = np.unique(ix_arr, return_index=True, return_counts=True)
        self.p_len = np.zeros(n, dtype=np.int32)
        keep_slices = []
        for ix, st, cnt in zip(u_ix, starts, counts):
            c = min(int(cnt), 16)
            keep_slices.append(vals[st : st + c])
            self.p_len[ix] = c
        self.p_off = np.zeros(n + 1, dtype=np.int64)
        np.cumsum(self.p_len, out=self.p_off[1:])
        self.P_flat = np.vstack(keep_slices).astype(np.float32)
        del keep_slices, vals, ix_arr
        gc.collect()

    def norm(self, train_idx: np.ndarray) -> dict:
        s_rows = np.concatenate([np.arange(self.s_off[i], self.s_off[i + 1]) for i in train_idx if self.s_len[i] > 0])
        p_rows = np.concatenate([np.arange(self.p_off[i], self.p_off[i + 1]) for i in train_idx if self.p_len[i] > 0])
        s = self.S_flat[s_rows]
        p = self.P_flat[p_rows]
        x = np.where(self.Xnan[train_idx], np.nan, self.X[train_idx])
        return dict(
            sm=s.mean(0).astype(np.float32), ss=(s.std(0) + 1e-4).astype(np.float32),
            pm=p.mean(0).astype(np.float32), ps=(p.std(0) + 1e-4).astype(np.float32),
            xm=np.nanmean(x, 0).astype(np.float32), xs=(np.nanstd(x, 0) + 1e-4).astype(np.float32),
        )


def listwise_ce_fast(sc: torch.Tensor, lengths: list[int]) -> torch.Tensor:
    """Single-kernel exact mean listwise cross-entropy over variable-length sets (target always index 0)."""
    bs = len(lengths)
    max_k = max(lengths)
    if all(l == max_k for l in lengths):
        return torch.nn.functional.cross_entropy(sc.view(bs, max_k), torch.zeros(bs, dtype=torch.long, device=sc.device))
    row_np = np.repeat(np.arange(bs, dtype=np.int64), lengths)
    col_np = np.concatenate([np.arange(l, dtype=np.int64) for l in lengths])
    logits = sc.new_full((bs, max_k), -1e9)
    logits[torch.from_numpy(row_np).to(sc.device), torch.from_numpy(col_np).to(sc.device)] = sc
    return torch.nn.functional.cross_entropy(logits, torch.zeros(bs, dtype=torch.long, device=sc.device))


def _pack_gpu_buckets(store: CompactStore, tr_idx: np.ndarray, used_idx: np.ndarray):
    """Pre-pack normalized windows ONCE into 4 GPU length buckets (~100 MB VRAM, zero per-batch syncs)."""
    st = store.norm(tr_idx)
    sm, ss = st["sm"], st["ss"]
    pm, ps = st["pm"], st["ps"]
    xm, xs = st["xm"], st["xs"]

    n_win = len(store.s_len)
    ds, dp = len(store.seq_cols), len(store.pool_cols)
    S_norm = np.clip((store.S_flat - sm) / ss, -6.0, 6.0).astype(np.float32)
    P_norm = np.clip((store.P_flat - pm) / ps, -6.0, 6.0).astype(np.float32)
    X_raw = np.where(store.Xnan, 0.0, np.clip((store.X - xm) / xs, -6.0, 6.0)).astype(np.float32)
    X_norm = np.concatenate([X_raw, store.Xnan.astype(np.float32)], axis=1)
    del X_raw

    win_bucket_np = np.full(n_win, -1, dtype=np.int64)
    win_local_np = np.zeros(n_win, dtype=np.int64)
    buckets = []
    edges = ((0, 8), (9, 10**9))
    for b_id, (lo, hi) in enumerate(edges):
        sl_u = store.s_len[used_idx]
        sub_ix = used_idx[(sl_u >= lo) & (sl_u <= hi)]
        if len(sub_ix) == 0:
            buckets.append(None)
            continue
        win_bucket_np[sub_ix] = b_id
        win_local_np[sub_ix] = np.arange(len(sub_ix), dtype=np.int64)
        nb = len(sub_ix)
        lb = max(1, int(store.s_len[sub_ix].max()))
        pb = max(1, int(store.p_len[sub_ix].max()))
        s_b = np.zeros((nb, lb, ds), dtype=np.float32)
        sm_b = np.zeros((nb, lb), dtype=bool)
        p_b = np.zeros((nb, pb, dp), dtype=np.float32)
        pm_b = np.zeros((nb, pb), dtype=bool)
        for r_i, ix in enumerate(sub_ix):
            ls = store.s_len[ix]
            if ls > 0:
                a, b = store.s_off[ix], store.s_off[ix + 1]
                s_b[r_i, :ls] = S_norm[a:b]
                sm_b[r_i, :ls] = True
            lp = store.p_len[ix]
            if lp > 0:
                a, b = store.p_off[ix], store.p_off[ix + 1]
                p_b[r_i, :lp] = P_norm[a:b]
                pm_b[r_i, :lp] = True
        buckets.append((
            torch.from_numpy(s_b).to(DEV),
            torch.from_numpy(sm_b).to(DEV),
            torch.from_numpy(p_b).to(DEV),
            torch.from_numpy(pm_b).to(DEV),
            torch.from_numpy(X_norm[sub_ix]).to(DEV),
        ))
    del S_norm, P_norm, X_norm
    return buckets, win_bucket_np, win_local_np


def train_eval_net_lean(store: CompactStore, tr_sets, ev_sets, kind: str, epochs_list, seed: int, lr: float = 1e-3, bs: int = 64, prepacked=None, extra_ev_sets=None):
    """Zero-sync GPU-bucketed exact replica of `hpc_2_fast_split.train_eval_net` (~100 MB VRAM)."""
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    if prepacked is None:
        tr_idx = np.unique(np.concatenate(tr_sets))
        parts = [tr_idx, np.unique(np.concatenate(ev_sets))]
        if extra_ev_sets is not None:
            parts.append(np.unique(np.concatenate(extra_ev_sets)))
        used_idx = np.unique(np.concatenate(parts))
        buckets, win_bucket_np, win_local_np = _pack_gpu_buckets(store, tr_idx, used_idx)
        owns_pack = True
    else:
        buckets, win_bucket_np, win_local_np = prepacked
        owns_pack = False

    ds, dp, dx = len(store.seq_cols), len(store.pool_cols), 2 * store.X.shape[1]
    model = Dual(ds, dp, dx, VARIANTS[kind]).to(DEV)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    E = max(epochs_list)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=lr, total_steps=max(1, E * ((len(tr_sets) + bs - 1) // bs)), pct_start=0.1
    )

    def forward_bucketed(ii_np: np.ndarray) -> torch.Tensor:
        bk = win_bucket_np[ii_np]
        out_sc = torch.empty(len(ii_np), dtype=torch.float32, device=DEV)
        for b_id, pack in enumerate(buckets):
            if pack is None:
                continue
            pos_np = np.nonzero(bk == b_id)[0]
            if len(pos_np) == 0:
                continue
            sub_ii = ii_np[pos_np]
            lb_b = max(1, int(store.s_len[sub_ii].max()))
            pb_b = max(1, int(store.p_len[sub_ii].max()))
            loc_t = torch.from_numpy(win_local_np[sub_ii]).to(DEV)
            pos_t = torch.from_numpy(pos_np).to(DEV)
            S_g, Sm_g, P_g, Pm_g, X_g = pack
            out_sc.index_copy_(0, pos_t, model(S_g[loc_t, :lb_b], Sm_g[loc_t, :lb_b], P_g[loc_t, :pb_b], Pm_g[loc_t, :pb_b], X_g[loc_t]))
        return out_sc

    def eval_sets(sets_list):
        preds = []
        with torch.no_grad():
            for j in range(0, len(sets_list), bs * 4):
                batch_sets = sets_list[j : j + bs * 4]
                ii = np.concatenate(batch_sets)
                preds.append(forward_bucketed(ii).cpu().numpy())
        return np.concatenate(preds) if preds else np.array([], dtype=np.float32)

    want = set(epochs_list)
    out = {}
    extra_out = {}
    for ep in range(1, E + 1):
        model.train()
        order = rng.permutation(len(tr_sets))
        for j in range(0, len(order), bs):
            batch_sets = [tr_sets[k] for k in order[j : j + bs]]
            ii = np.concatenate(batch_sets)
            lengths = [len(s) for s in batch_sets]
            sc = forward_bucketed(ii)
            loss = listwise_ce_fast(sc, lengths)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
        if ep in want:
            model.eval()
            out[ep] = eval_sets(ev_sets)
            if extra_ev_sets is not None:
                extra_out[ep] = eval_sets(extra_ev_sets)

    del model, opt, sched
    if owns_pack:
        del buckets
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    if extra_ev_sets is not None:
        return out, extra_out
    return out


def pick_epochs_nested_bs(store: CompactStore, tr_sets, tr_grp, kind: str, seed: int, bs: int = 16) -> int:
    """Identical 4-fold inner nested epoch selection to hpc_2_fast_split, memory-lean."""
    from sklearn.metrics import average_precision_score
    scores = {e: [] for e in EPOCH_GRID}
    gkf = GroupKFold(n_splits=4)
    for k_i, (itr, iva) in enumerate(gkf.split(np.arange(len(tr_sets)), groups=tr_grp)):
        t_in = time.time()
        va_s = [tr_sets[i] for i in iva]
        o = train_eval_net_lean(store, [tr_sets[i] for i in itr], va_s, kind, EPOCH_GRID, seed, bs=bs)
        y_va = np.concatenate([np.r_[1, np.zeros(len(s) - 1, int)] for s in va_s])
        offs = np.cumsum([0] + [len(s) for s in va_s])
        w_va = [tr_grp[i] for i in iva]
        for e in EPOCH_GRID:
            sc = o[e]
            per_w = {}
            for j, w in enumerate(w_va):
                a, b = offs[j], offs[j + 1]
                per_w.setdefault(w, []).append(float((sc[a + 1 : b] >= sc[a]).sum() == 0))
            wm = float(np.mean([np.mean(v) for v in per_w.values()]))
            ap = float(average_precision_score(y_va, sc))
            scores[e].append((wm, ap))
        print(f"    inner {k_i+1}/4 done ({time.time()-t_in:.1f}s)", flush=True)
    return max(EPOCH_GRID, key=lambda e: (np.mean([x[0] for x in scores[e]]), np.mean([x[1] for x in scores[e]])))

K_NEG = 20
SEED = 20261214


def pick_exact(cands: pd.DataFrame, act: int, k: int, rng: np.random.Generator) -> list[str]:
    """Verbatim `pick()` from frozen `m5v2_t2_botneg.py`."""
    if cands.empty:
        return []
    d = (cands.act_bin - act).abs().to_numpy()
    order = np.lexsort((rng.random(len(cands)), d))
    return list(cands.wid.to_numpy()[order[:k]])


def build_exact_table11_sets(build_dir: Path) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Memory-lean streaming replica of frozen `m5v2_t2_botneg.py` (peak RAM < 300 MB).
    Pass 1 collects attacker wallets (`att`) and otherbot wallets (`oth`) across row groups.
    Pass 2 collects per-range `q90` for `highfee` and retains only rows belonging to `att`,
    `oth`, or `highfee` candidates (~10% of 8.83M rows) before running verbatim `pick_exact()`.
    """
    pf = pq.ParquetFile(build_dir / "windows.parquet")
    cols_p1 = ["wallet", "label", "n_other_cases"]
    att: set[str] = set()
    oth_all: set[str] = set()
    for rg in range(pf.num_row_groups):
        df = pf.read_row_group(rg, columns=cols_p1).to_pandas()
        att.update(df.loc[df.label == "pos", "wallet"].tolist())
        oth_all.update(df.loc[df.n_other_cases > 0, "wallet"].tolist())
    oth = oth_all - att
    print(f"[Pass 1] att={len(att)} wallets, oth={len(oth)} wallets", flush=True)

    # Pass 2: per-range q90 on neg + keep only tgt, oth, and highfee candidate rows
    cols_p2 = META + ["f_log_fee_med"]
    tgt_parts, oth_parts, hf_parts = [], [], []
    for rg in range(pf.num_row_groups):
        df = pf.read_row_group(rg, columns=cols_p2).to_pandas()
        # Each row group may contain one or more ranges; compute exact per-range q90 on neg
        neg = df[df.label == "neg"]
        if not neg.empty:
            q90_rg = neg.groupby("range")["f_log_fee_med"].quantile(0.9)
            hf = neg[(neg.f_log_fee_med >= neg.range.map(q90_rg)) & (neg.act_bin >= 2)]
            if not hf.empty:
                hf_parts.append(hf)
        t = df[df.wallet.isin(att) & (df.n_main_cases == 0) & (df.n_other_cases == 0)]
        if not t.empty:
            tgt_parts.append(t)
        o = df[df.wallet.isin(oth)]
        if not o.empty:
            oth_parts.append(o)

    tgt = pd.concat(tgt_parts, ignore_index=True)
    pool_oth = pd.concat(oth_parts, ignore_index=True)
    pool_hf = pd.concat(hf_parts, ignore_index=True)
    del tgt_parts, oth_parts, hf_parts
    gc.collect()

    pools = {
        "otherbot": pool_oth,
        "highfee": pool_hf,
        "otherbot_oot": pool_oth[pool_oth.n_other_cases == 0],
    }

    out = {}
    for name, pool in pools.items():
        by_r = {r: g for r, g in pool.groupby("range")}
        rng = np.random.default_rng(SEED)
        rows = []
        for t in tgt.itertuples():
            p = pick_exact(by_r.get(t.range, pool.iloc[:0]), t.act_bin, K_NEG, rng)
            if not p:
                continue
            rows.append((t.wid, t.wid, 1, t.range, t.split, t.wallet))
            rows += [(t.wid, x, 0, t.range, t.split, t.wallet) for x in p]
        out[name] = pd.DataFrame(rows, columns=["set", "wid", "label", "range", "split", "tgt_wallet"])
        print(f"[Sets {name}] sets={out[name].set.nunique()}, rows={len(out[name])}, wallets={out[name].tgt_wallet.nunique()}", flush=True)

    wmeta = pd.concat([tgt[["wid", "range", "wallet"]], pool_oth[["wid", "range", "wallet"]], pool_hf[["wid", "range", "wallet"]]], ignore_index=True).drop_duplicates("wid")
    del tgt, pool_oth, pool_hf
    gc.collect()
    return out, wmeta


def extract_seq_pools_exact(build_dir: Path, event_dirs: list[Path], out_dir: Path, sets_map: dict[str, pd.DataFrame], meta: pd.DataFrame):
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in sets_map.items():
        df.to_parquet(out_dir / f"sets_{name}.parquet", index=False)

    need = set().union(*(set(df.wid) for df in sets_map.values()))
    wmeta = meta[meta.wid.isin(need)][["wid", "range", "wallet"]]
    by_range = {r: dict(zip(g.wallet, g.wid)) for r, g in wmeta.groupby("range")}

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
    print(f"[Extract] need {len(need)} windows across {len(by_rid)} ranges; matched {len(range_to_file)} on disk", flush=True)

    sw = pw = None
    n_sw = n_pw = 0
    for rg, fp in sorted(range_to_file.items()):
        want = by_rid[rg]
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
        st_tbl = pa.Table.from_pandas(seq, preserve_index=False)
        sw = sw or pq.ParquetWriter(out_dir / "seq.parquet", st_tbl.schema)
        sw.write_table(st_tbl)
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
        pt_tbl = pa.Table.from_pandas(pw_df, preserve_index=False)
        pw = pw or pq.ParquetWriter(out_dir / "pools.parquet", pt_tbl.schema)
        pw.write_table(pt_tbl)
        n_pw += len(pw_df)

    if sw:
        sw.close()
    if pw:
        pw.close()

    pf = pq.ParquetFile(build_dir / "windows.parquet")
    cols = ["wid"] + [c for c in pf.schema_arrow.names if c.startswith("f_")]
    vals = pa.array(sorted(need))
    t = pa.concat_tables([
        (g := pf.read_row_group(i, columns=cols)).filter(pc.is_in(g["wid"], value_set=vals))
        for i in range(pf.num_row_groups)
    ])
    pq.write_table(t, out_dir / "static_f.parquet")
    (out_dir / "extract_meta.json").write_text(json.dumps({"seq_cols": SEQ_COLS, "pool_cols": POOL_COLS}, indent=1))
    print(f"[Extract DONE] seq_rows={n_sw}, pool_rows={n_pw}, static_f={t.num_rows}", flush=True)


def make_masked_store(base_store: Store, drop_seq: list[str], drop_pool: list[str]) -> Store:
    keep_s = [i for i, c in enumerate(base_store.seq_cols) if c not in drop_seq]
    keep_p = [i for i, c in enumerate(base_store.pool_cols) if c not in drop_pool]

    class MaskedStore(Store):
        def __init__(self):
            self.seq_cols = [base_store.seq_cols[i] for i in keep_s]
            self.pool_cols = [base_store.pool_cols[i] for i in keep_p]
            self.static_cols = list(base_store.static_cols)
            self.idx = base_store.idx
            self.S = base_store.S[:, :, keep_s].copy()
            self.Sm = base_store.Sm
            self.P = base_store.P[:, :, keep_p].copy()
            self.Pm = base_store.Pm
            self.len = base_store.len
            self.X = base_store.X
            self.Xnan = base_store.Xnan

    return MaskedStore()


def audit_flip_rate(store: CompactStore, M: pd.DataFrame) -> dict:
    fi = store.seq_cols.index("flip_same_pool")
    pos_ix = [store.idx[w] for w in M.loc[M.label == 1, "wid"].unique() if w in store.idx]
    neg_ix = [store.idx[w] for w in M.loc[M.label == 0, "wid"].unique() if w in store.idx]
    p_fire = [float(store.S_flat[store.s_off[ix]:store.s_off[ix+1], fi].max() > 0) if store.s_len[ix] > 0 else 0.0 for ix in pos_ix]
    n_fire = [float(store.S_flat[store.s_off[ix]:store.s_off[ix+1], fi].max() > 0) if store.s_len[ix] > 0 else 0.0 for ix in neg_ix]
    nsw_i = store.static_cols.index("f_n_swaps")
    return {
        "n_pos_windows": len(pos_ix),
        "n_neg_windows": len(neg_ix),
        "pos_flip_same_pool_pct": round(100.0 * float(np.mean(p_fire)), 2),
        "neg_flip_same_pool_pct": round(100.0 * float(np.mean(n_fire)), 2),
        "pos_n_swaps_eq1_pct": round(100.0 * float((store.X[pos_ix, nsw_i] <= 1.01).mean()), 2),
        "neg_n_swaps_eq1_pct": round(100.0 * float((store.X[neg_ix, nsw_i] <= 1.01).mean()), 2),
    }


def run_cv_regime(store: CompactStore, M: pd.DataFrame, seeds: int = 5, label: str = "", ckpt_dir: Path | None = None) -> dict:
    s_sets, s_y, s_ss, s_ws = sets_of(M, store)
    grp = np.array([M.loc[M.set == s_id, "tgt_wallet"].iloc[0] for s_id in sorted(M.set.unique())])

    # Build X_ctx (32 static + seq mean/max + pool mean) and X_32 (sanity check vs Table XI)
    ds, dp = len(store.seq_cols), len(store.pool_cols)
    rows_X = []
    rows_32 = []
    for s_id, g in M.groupby("set", sort=True):
        g = g.sort_values("label", ascending=False)
        for wid in g.wid.to_numpy():
            ix = store.idx[wid]
            x32 = store.X[ix]
            if store.s_len[ix] > 0:
                sv = store.S_flat[store.s_off[ix]:store.s_off[ix+1]]
                seq_m, seq_x = sv.mean(axis=0), sv.max(axis=0)
            else:
                seq_m = seq_x = np.zeros(ds, dtype=np.float32)
            if store.p_len[ix] > 0:
                pool_m = store.P_flat[store.p_off[ix]:store.p_off[ix+1]].mean(axis=0)
            else:
                pool_m = np.zeros(dp, dtype=np.float32)
            rows_32.append(x32)
            rows_X.append(np.concatenate([x32, seq_m, seq_x, pool_m]))
    X_32 = np.nan_to_num(np.asarray(rows_32, dtype=np.float32), nan=-1.0)
    X_ctx = np.asarray(rows_X, dtype=np.float32)

    gkf = GroupKFold(n_splits=5)
    offs = np.cumsum([0] + [len(s) for s in s_sets])
    sc_32 = np.zeros(len(s_y), dtype=np.float64)
    sc_gc = np.zeros(len(s_y), dtype=np.float64)
    sc_hyb = np.zeros(len(s_y), dtype=np.float64)
    sc_ens_infold = np.zeros(len(s_y), dtype=np.float64)
    ep_hyb = [0] * 5
    done_folds: set[int] = set()

    ckpt_file = (ckpt_dir / f"ckpt_{label}.npz") if ckpt_dir is not None else None
    if ckpt_file is not None and ckpt_file.exists():
        z = np.load(ckpt_file)
        if len(z["sc_gc"]) == len(s_y):
            sc_32 = z["sc_32"].copy()
            sc_gc = z["sc_gc"].copy()
            sc_hyb = z["sc_hyb"].copy()
            sc_ens_infold = z["sc_ens_infold"].copy()
            ep_hyb = [int(x) for x in z["ep_hyb"].tolist()]
            done_folds = set(int(x) for x in z["done_folds"].tolist())
            print(f"  [{label}] resumed {len(done_folds)}/5 folds from {ckpt_file.name}", flush=True)

    for fi, (tr, te) in enumerate(gkf.split(np.arange(len(s_sets)), groups=grp)):
        if fi in done_folds:
            continue
        tf0 = time.time()
        tr_idx = np.concatenate([np.arange(offs[j], offs[j + 1]) for j in tr])
        te_idx = np.concatenate([np.arange(offs[j], offs[j + 1]) for j in te])

        # Fast 32-feat GBDT sanity check (Table XI already holds frozen m5v2_t2_botneg.py tuned GBDT)
        sc_32[te_idx] = np.mean([
            HistGradientBoostingClassifier(max_iter=200, max_depth=3, learning_rate=0.05, min_samples_leaf=20, l2_regularization=1.0, random_state=s).fit(X_32[tr_idx], s_y[tr_idx]).predict_proba(X_32[te_idx])[:, 1]
            for s in range(seeds)
        ], axis=0)

        # Proposed gbdt_ctx (matching hpc_2_fast_split)
        gc_tr_preds, gc_te_preds = [], []
        for s in range(seeds):
            clf = HistGradientBoostingClassifier(max_iter=200, max_depth=4, learning_rate=0.05, min_samples_leaf=20, l2_regularization=1.0, random_state=s)
            clf.fit(X_ctx[tr_idx], s_y[tr_idx])
            gc_tr_preds.append(clf.decision_function(X_ctx[tr_idx]))
            gc_te_preds.append(clf.decision_function(X_ctx[te_idx]))
        gc_tr_m = np.mean(gc_tr_preds, axis=0)
        gc_te_m = np.mean(gc_te_preds, axis=0)
        sc_gc[te_idx] = gc_te_m

        # Proposed nested Hybrid (5 seeds, bs=64 on GPU matching Appendix B GPU audit; prepack fold once)
        bs_use = 64 if torch.cuda.is_available() else 16
        tr_s = [s_sets[j] for j in tr]
        te_s = [s_sets[j] for j in te]
        ep = pick_epochs_nested_bs(store, tr_s, grp[tr], "hybrid", seed=fi, bs=bs_use)
        ep_hyb[fi] = int(ep)
        tr_u = np.unique(np.concatenate(tr_s))
        all_u = np.unique(np.concatenate([tr_u, np.unique(np.concatenate(te_s))]))
        fold_pack = _pack_gpu_buckets(store, tr_u, all_u)
        seed_te = []
        hyb_tr_m = None
        for s in range(seeds):
            if s == 0:
                o_te, o_tr = train_eval_net_lean(store, tr_s, te_s, "hybrid", [ep], seed=s, bs=bs_use, prepacked=fold_pack, extra_ev_sets=tr_s)
                seed_te.append(o_te[ep])
                hyb_tr_m = o_tr[ep]
            else:
                seed_te.append(train_eval_net_lean(store, tr_s, te_s, "hybrid", [ep], seed=s, bs=bs_use, prepacked=fold_pack)[ep])
        del fold_pack
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        hyb_te_m = np.mean(seed_te, axis=0)
        sc_hyb[te_idx] = hyb_te_m
        z_gc_te = (gc_te_m - gc_tr_m.mean()) / (gc_tr_m.std() + 1e-12)
        z_hyb_te = (hyb_te_m - hyb_tr_m.mean()) / (hyb_tr_m.std() + 1e-12)
        sc_ens_infold[te_idx] = z_gc_te + z_hyb_te
        done_folds.add(fi)
        if ckpt_file is not None:
            np.savez(ckpt_file, sc_32=sc_32, sc_gc=sc_gc, sc_hyb=sc_hyb, sc_ens_infold=sc_ens_infold, ep_hyb=np.array(ep_hyb), done_folds=np.array(sorted(done_folds)))
        print(f"  [{label}] fold {fi+1}/5 ep={ep} done in {time.time()-tf0:.1f}s", flush=True)

    sc_ens_pooled = zscore(sc_gc) + zscore(sc_hyb)
    return {
        "n_sets": int(len(s_sets)),
        "n_wallets": int(len(np.unique(grp))),
        "n_seq_features": len(store.seq_cols),
        "n_pool_features": len(store.pool_cols),
        "hybrid_nested_epochs": ep_hyb,
        "gbdt_32feat_table11_check": eval_wallet_boot(sc_32, s_y, s_ss, s_ws),
        "gbdt_ctx": eval_wallet_boot(sc_gc, s_y, s_ss, s_ws),
        "hybrid": eval_wallet_boot(sc_hyb, s_y, s_ss, s_ws),
        "gbdt_ctx+hybrid_pooled": eval_wallet_boot(sc_ens_pooled, s_y, s_ss, s_ws),
        "gbdt_ctx+hybrid_infold": eval_wallet_boot(sc_ens_infold, s_y, s_ss, s_ws),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--event-dirs", type=Path, nargs="+", required=True)
    ap.add_argument("--work-dir", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--seeds", type=int, default=5)
    args = ap.parse_args()

    t0 = time.time()
    if (args.work_dir / "seq.parquet").exists() and (args.work_dir / "sets_otherbot.parquet").exists():
        print("[Extract SKIP] reusing exact Table XI seq/pools in work_dir", flush=True)
    else:
        sets_map, meta = build_exact_table11_sets(args.build_dir)
        extract_seq_pools_exact(args.build_dir, args.event_dirs, args.work_dir, sets_map, meta)

    if args.out_json.exists():
        try:
            prev = json.loads(args.out_json.read_text(encoding="utf-8"))
            out = {
                "version": "rq4-otherbot-exact-table11-v3-20261229",
                "device": str(DEV),
                "audits": prev.get("audits", {}),
                "regimes": prev.get("regimes", {}),
            }
            print(f"[Resume] loaded existing regimes: {list(out['regimes'].keys())}", flush=True)
        except Exception:
            out = {"version": "rq4-otherbot-exact-table11-v3-20261229", "device": str(DEV), "audits": {}, "regimes": {}}
    else:
        out = {"version": "rq4-otherbot-exact-table11-v3-20261229", "device": str(DEV), "audits": {}, "regimes": {}}

    def save_ckpt():
        out["runtime_s"] = round(time.time() - t0, 1)
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    # 1. Exact Table XI `otherbot` (unmasked + flip-masked)
    if "otherbot_unmasked" not in out["regimes"] or "otherbot_mask_flip" not in out["regimes"]:
        M_oth = pd.read_parquet(args.work_dir / "sets_otherbot.parquet")
        if "otherbot_unmasked" not in out["regimes"]:
            st_oth = CompactStore(args.work_dir, sorted(M_oth.wid.unique().tolist()))
            M_oth_f = M_oth.groupby("set").filter(lambda g: all(w in st_oth.idx for w in g.wid)).reset_index(drop=True)
            out["audits"]["otherbot_exact_table11"] = audit_flip_rate(st_oth, M_oth_f)
            print(f"[Audit otherbot exact Table XI] {out['audits']['otherbot_exact_table11']}", flush=True)
            save_ckpt()
            out["regimes"]["otherbot_unmasked"] = run_cv_regime(st_oth, M_oth_f, seeds=args.seeds, label="otherbot_unmasked", ckpt_dir=args.work_dir)
            print("[otherbot_unmasked DONE]", {k: (v["W_hit1"], v["S_hit1"], v["raw_auprc"]) for k, v in out["regimes"]["otherbot_unmasked"].items() if isinstance(v, dict) and "W_hit1" in v}, flush=True)
            save_ckpt()
            del st_oth, M_oth_f; gc.collect()

        if "otherbot_mask_flip" not in out["regimes"]:
            st_oth_m = CompactStore(args.work_dir, sorted(M_oth.wid.unique().tolist()), drop_seq=["flip_same_pool"], drop_pool=["p_w_flip"])
            M_oth_f = M_oth.groupby("set").filter(lambda g: all(w in st_oth_m.idx for w in g.wid)).reset_index(drop=True)
            out["regimes"]["otherbot_mask_flip"] = run_cv_regime(st_oth_m, M_oth_f, seeds=args.seeds, label="otherbot_mask_flip", ckpt_dir=args.work_dir)
            print("[otherbot_mask_flip DONE]", {k: (v["W_hit1"], v["S_hit1"], v["raw_auprc"]) for k, v in out["regimes"]["otherbot_mask_flip"].items() if isinstance(v, dict) and "W_hit1" in v}, flush=True)
            save_ckpt()
            del st_oth_m, M_oth_f; gc.collect()
        del M_oth; gc.collect()

    # 2. Exact Table XI `highfee` (per-range q90 + act_bin >= 2)
    if "highfee_exact_table11" not in out["regimes"]:
        M_hf = pd.read_parquet(args.work_dir / "sets_highfee.parquet")
        st_hf = CompactStore(args.work_dir, sorted(M_hf.wid.unique().tolist()))
        M_hf = M_hf.groupby("set").filter(lambda g: all(w in st_hf.idx for w in g.wid)).reset_index(drop=True)
        out["audits"]["highfee_exact_table11"] = audit_flip_rate(st_hf, M_hf)
        out["regimes"]["highfee_exact_table11"] = run_cv_regime(st_hf, M_hf, seeds=args.seeds, label="highfee_exact", ckpt_dir=args.work_dir)
        print("[highfee_exact DONE]", {k: (v["W_hit1"], v["S_hit1"], v["raw_auprc"]) for k, v in out["regimes"]["highfee_exact_table11"].items() if isinstance(v, dict) and "W_hit1" in v}, flush=True)
        save_ckpt()
        del st_hf, M_hf; gc.collect()

    # 3. Strict out-of-round-trip `otherbot_oot` (n_other_cases == 0 for BOTH pos and neg!)
    if "otherbot_strict_oot_mask_flip" not in out["regimes"]:
        M_oot = pd.read_parquet(args.work_dir / "sets_otherbot_oot.parquet")
        st_oot_raw = CompactStore(args.work_dir, sorted(M_oot.wid.unique().tolist()))
        M_oot = M_oot.groupby("set").filter(lambda g: all(w in st_oot_raw.idx for w in g.wid)).reset_index(drop=True)
        out["audits"]["otherbot_strict_oot"] = audit_flip_rate(st_oot_raw, M_oot)
        print(f"[Audit otherbot_oot] {out['audits']['otherbot_strict_oot']}", flush=True)
        del st_oot_raw; gc.collect()
        st_oot = CompactStore(args.work_dir, sorted(M_oot.wid.unique().tolist()), drop_seq=["flip_same_pool"], drop_pool=["p_w_flip"])
        out["regimes"]["otherbot_strict_oot_mask_flip"] = run_cv_regime(st_oot, M_oot, seeds=args.seeds, label="otherbot_oot", ckpt_dir=args.work_dir)
        print("[otherbot_oot DONE]", {k: (v["W_hit1"], v["S_hit1"], v["raw_auprc"]) for k, v in out["regimes"]["otherbot_strict_oot_mask_flip"].items() if isinstance(v, dict) and "W_hit1" in v}, flush=True)
        save_ckpt()
    print(f"ALL DONE P25 in {out['runtime_s']}s -> {args.out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
