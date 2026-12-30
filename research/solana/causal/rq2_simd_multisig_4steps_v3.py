#!/usr/bin/env python3
"""[P18] Multi-Signature Priority-Fee-Share Bias Audit Across ALL Four SIMD-0525 Transitions
(1019->1020, 1023->1024, 1036->1037, 1052->1053) and Alpenglow (1063->1064).

Computes exact `numRequiredSignatures` multi-signature bias (`ub - exact`, where
`ub = 1 - 5000*n_ok/sum(fee)` and `exact = 1 - 5000*sum(nsig)/sum(fee)`) on THREE
transaction populations simultaneously:
  1. `all_nonvote`: all successful non-vote transactions,
  2. `dex_lp_registry`: successful transactions invoking any of the 14 DEX/launchpad/router
     programs in `programs/registry.json` (100% identical to `rq2_simd_multisig_dex_v3.json`),
  3. `compact_dex_mode`: exact `run_pilot.py` `compact_dex_mode` population
     (`has_token_balances or has_jito_tip or has_registry_key`, entering `transactions.parquet`
     and `turn_fee_extract.py` / Eq. (4)).

Combines:
  - All 3,157 local raw blocks across epochs 741, 835, 911, 1000, 1019, 1020, 1064, AND
  - Live-streamed boundary blocks from Old Faithful (`https://files.old-faithful.net`) via
    `faithful-cli` for the 7 missing transition-side epochs (end of 1023, start of 1024,
    end of 1036, start of 1037, end of 1052, start of 1053, end of 1063; 64 blocks each).
"""

from __future__ import annotations

import argparse
import collections as C
import concurrent.futures
import gzip
import json
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PIPELINE_DIR = REPO / "research" / "solana" / "pipeline"
sys.path.insert(0, str(PIPELINE_DIR))
import car_reader as cr  # noqa: E402

RAW_ROOT = REPO / "research" / "solana" / "data" / "raw"
REGISTRY_PATH = REPO / "research" / "solana" / "programs" / "registry.json"
VOTE_PROGRAM = "Vote111111111111111111111111111111111111111"
JITO_TIP_ACCOUNTS = frozenset({
    "96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5",
    "HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe",
    "Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY",
    "ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49",
    "DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh",
    "ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt",
    "DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL",
    "3AVi9Tg9Uo68tJfuvoKvqKNWKkC5wPdSSdeBnizKZ6jT",
})


def load_registry_ids() -> set[str]:
    reg = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return {p["program_id"] for p in reg.get("programs", [])}


def empty_acc() -> dict:
    return {
        "blocks": 0,
        "all_nonvote": [0, 0, 0, 0],       # [ok_tx, multisig_tx, sig_sum, fee_sum]
        "dex_lp_registry": [0, 0, 0, 0],
        "compact_dex_mode": [0, 0, 0, 0],
    }


def accumulate_block(acc: dict, blk: dict, reg_ids: set[str]) -> None:
    if not isinstance(blk, dict):
        return
    txs = blk.get("transactions")
    if not isinstance(txs, list):
        return
    acc["blocks"] += 1
    a_nv = acc["all_nonvote"]
    a_reg = acc["dex_lp_registry"]
    a_cmp = acc["compact_dex_mode"]

    for tx in txs:
        meta = tx.get("meta") or {}
        if meta.get("err") is not None:
            continue
        fee = int(meta.get("fee") or 0)
        if fee <= 0:
            continue
        tx_obj = tx.get("transaction") or {}
        msg = tx_obj.get("message") or {}
        akeys = msg.get("accountKeys") or []
        key_strs = [k if isinstance(k, str) else k.get("pubkey", "") for k in akeys]
        if VOTE_PROGRAM in key_strs and len(key_strs) <= 6:
            continue
        la = meta.get("loadedAddresses") or {}
        all_keys = key_strs + list(la.get("writable") or []) + list(la.get("readonly") or [])
        hdr = msg.get("header") or {}
        nsig = int(hdr.get("numRequiredSignatures") or len(tx_obj.get("signatures") or [1]))
        is_ms = 1 if nsig > 1 else 0

        a_nv[0] += 1
        a_nv[1] += is_ms
        a_nv[2] += nsig
        a_nv[3] += fee

        has_reg = any(k in reg_ids for k in all_keys)
        if has_reg:
            a_reg[0] += 1
            a_reg[1] += is_ms
            a_reg[2] += nsig
            a_reg[3] += fee

        has_tb = bool(meta.get("preTokenBalances")) or bool(meta.get("postTokenBalances"))
        if has_tb or has_reg or any(k in JITO_TIP_ACCOUNTS for k in all_keys):
            a_cmp[0] += 1
            a_cmp[1] += is_ms
            a_cmp[2] += nsig
            a_cmp[3] += fee


def summarize_pop(vec: list[int]) -> dict:
    ok, ms, ssum, fsum = vec
    if ok == 0 or fsum == 0:
        return {"ok_tx": 0}
    ub = 1.0 - 5000.0 * ok / fsum
    ex = 1.0 - 5000.0 * ssum / fsum
    return {
        "ok_tx": ok,
        "multisig_pct": round(100.0 * ms / ok, 2),
        "mean_sigs": round(ssum / ok, 4),
        "priority_1sig_pct": round(100.0 * ub, 3),
        "priority_exact_pct": round(100.0 * ex, 3),
        "bias_pp": round(100.0 * (ub - ex), 3),
    }


def scan_local_blocks(reg_ids: set[str]) -> dict[int, dict]:
    by_ep = C.defaultdict(empty_acc)
    for p in sorted(RAW_ROOT.rglob("blocks/slot-*.json.gz")):
        ep_part = [x for x in p.parts if x.startswith("epoch=")][0]
        ep = int(ep_part.split("=")[1])
        try:
            raw = json.loads(gzip.open(p, "rt", encoding="utf-8").read())
            blk = raw.get("result") if isinstance(raw, dict) and "result" in raw else raw
        except Exception:
            continue
        accumulate_block(by_ep[ep], blk, reg_ids)
    return dict(by_ep)


def fetch_epoch_boundary_blocks(
    epoch: int,
    side: str,
    n_blocks: int,
    faithful_bin: Path,
    reg_ids: set[str],
    work_dir: Path,
    workers: int = 6,
) -> tuple[dict, dict]:
    """Stream `n_blocks` boundary blocks (`end` or `start` of `epoch`) via Old Faithful RPC."""
    base = f"https://files.old-faithful.net/{epoch}"
    cid_bytes, _, _ = cr.http_bytes(f"{base}/epoch-{epoch}.cid", timeout=60)
    cid = cid_bytes.decode("ascii").strip()
    slots_bytes, _, _ = cr.http_bytes(f"{base}/{epoch}.slots.txt", timeout=120, max_bytes=32 * 1024 * 1024)
    all_slots = [int(ln.strip()) for ln in slots_bytes.decode("ascii").splitlines() if ln.strip().isdigit()]
    ep_lo = epoch * 432000
    ep_hi = (epoch + 1) * 432000 - 1
    in_ep = [s for s in all_slots if ep_lo <= s <= ep_hi]
    target_slots = in_ep[-n_blocks:] if side == "end" else in_ep[:n_blocks]

    cfg_path = work_dir / f"epoch-{epoch}.yaml"
    log_path = work_dir / f"faithful-e{epoch}.log"
    cr.epoch_rpc_config(
        {"epoch": epoch, "car_cid": cid, "source_base_url": base},
        cfg_path,
    )
    port = cr.choose_port("127.0.0.1")
    acc = empty_acc()
    fetched = 0
    failed = 0

    with cr.start_faithful_rpc(
        binary=faithful_bin,
        config_path=cfg_path,
        host="127.0.0.1",
        port=port,
        log_path=log_path,
        startup_timeout=240,
        request_timeout=90,
        max_cache_mb=256,
    ) as rpc:
        url = rpc["url"]

        def get_one(slot: int):
            params = [slot, {
                "encoding": "json",
                "transactionDetails": "full",
                "rewards": False,
                "maxSupportedTransactionVersion": 0,
            }]
            for attempt in range(3):
                try:
                    payload, _ = cr.rpc_request(url, "getBlock", params, timeout=60)
                    return payload.get("result")
                except Exception:
                    if attempt == 2:
                        return None
                    time.sleep(1.5 * (attempt + 1))
            return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            for blk in ex.map(get_one, target_slots):
                if isinstance(blk, dict):
                    accumulate_block(acc, blk, reg_ids)
                    fetched += 1
                else:
                    failed += 1

    meta = {
        "source": f"old_faithful_live_{side}",
        "car_cid": cid,
        "slot_range": [target_slots[0], target_slots[-1]],
        "requested_blocks": len(target_slots),
        "fetched_blocks": fetched,
        "failed_blocks": failed,
    }
    return acc, meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--faithful-bin", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--n-blocks", type=int, default=64)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    t0 = time.time()
    reg_ids = load_registry_ids()
    print(f"[P18 4-Step Multi-Sig] Scanning local raw blocks (14 registry programs)...", flush=True)
    by_ep = scan_local_blocks(reg_ids)
    meta_by_ep = {ep: {"source": "local_raw_blocks"} for ep in by_ep}
    print(f"  Local epochs: {sorted(by_ep.keys())} (total blocks={sum(v['blocks'] for v in by_ep.values())})", flush=True)

    # Fetch missing boundary epochs for SIMD steps 2, 3, 4 and pre-Alpenglow 1063
    remote_plan = [
        (1023, "end"),
        (1024, "start"),
        (1036, "end"),
        (1037, "start"),
        (1052, "end"),
        (1053, "start"),
        (1063, "end"),
    ]
    with tempfile.TemporaryDirectory(prefix="p18_faithful_") as tmp:
        wdir = Path(tmp)
        for ep, side in remote_plan:
            t1 = time.time()
            acc, meta = fetch_epoch_boundary_blocks(
                ep, side, args.n_blocks, args.faithful_bin, reg_ids, wdir, args.workers
            )
            by_ep[ep] = acc
            meta_by_ep[ep] = meta
            s_reg = summarize_pop(acc["dex_lp_registry"])
            s_cmp = summarize_pop(acc["compact_dex_mode"])
            s_nv = summarize_pop(acc["all_nonvote"])
            print(
                f"  Epoch {ep} ({side}, {acc['blocks']} blks, {time.time()-t1:.1f}s): "
                f"reg_bias={s_reg.get('bias_pp')}pp ({s_reg.get('ok_tx')} tx) | "
                f"cmp_bias={s_cmp.get('bias_pp')}pp ({s_cmp.get('ok_tx')} tx) | "
                f"nv_bias={s_nv.get('bias_pp')}pp",
                flush=True,
            )

    out_ep = {}
    pooled = empty_acc()
    for ep in sorted(by_ep.keys()):
        acc = by_ep[ep]
        pooled["blocks"] += acc["blocks"]
        for k in ("all_nonvote", "dex_lp_registry", "compact_dex_mode"):
            for i in range(4):
                pooled[k][i] += acc[k][i]
        out_ep[str(ep)] = {
            **meta_by_ep[ep],
            "blocks": acc["blocks"],
            "all_nonvote": summarize_pop(acc["all_nonvote"]),
            "dex_lp_registry": summarize_pop(acc["dex_lp_registry"]),
            "compact_dex_mode": summarize_pop(acc["compact_dex_mode"]),
        }

    transitions = {}
    for label, e_pre, e_post in [
        ("simd_step1_1019_1020", 1019, 1020),
        ("simd_step2_1023_1024", 1023, 1024),
        ("simd_step3_1036_1037", 1036, 1037),
        ("simd_step4_1052_1053", 1052, 1053),
        ("alpenglow_1063_1064", 1063, 1064),
    ]:
        pre = out_ep[str(e_pre)]
        post = out_ep[str(e_post)]
        transitions[label] = {
            "pre_epoch": e_pre,
            "post_epoch": e_post,
            "all_nonvote_bias_change_pp": round(post["all_nonvote"]["bias_pp"] - pre["all_nonvote"]["bias_pp"], 3),
            "dex_lp_registry_bias_change_pp": round(post["dex_lp_registry"]["bias_pp"] - pre["dex_lp_registry"]["bias_pp"], 3),
            "compact_dex_mode_bias_change_pp": round(post["compact_dex_mode"]["bias_pp"] - pre["compact_dex_mode"]["bias_pp"], 3),
            "dex_lp_registry_pre_post_pp": [pre["dex_lp_registry"]["bias_pp"], post["dex_lp_registry"]["bias_pp"]],
            "compact_dex_mode_pre_post_pp": [pre["compact_dex_mode"]["bias_pp"], post["compact_dex_mode"]["bias_pp"]],
        }

    simd_4 = [transitions[f"simd_step{i}_{a}_{b}"] for i, a, b in [(1, 1019, 1020), (2, 1023, 1024), (3, 1036, 1037), (4, 1052, 1053)]]
    summary_4 = {
        "mean_dex_lp_registry_change_pp": round(sum(x["dex_lp_registry_bias_change_pp"] for x in simd_4) / 4.0, 3),
        "max_abs_dex_lp_registry_change_pp": round(max(abs(x["dex_lp_registry_bias_change_pp"]) for x in simd_4), 3),
        "mean_compact_dex_mode_change_pp": round(sum(x["compact_dex_mode_bias_change_pp"] for x in simd_4) / 4.0, 3),
        "max_abs_compact_dex_mode_change_pp": round(max(abs(x["compact_dex_mode_bias_change_pp"]) for x in simd_4), 3),
        "mean_all_nonvote_change_pp": round(sum(x["all_nonvote_bias_change_pp"] for x in simd_4) / 4.0, 3),
    }

    res = {
        "version": "rq2-simd-multisig-4steps-v3-20261229",
        "n_epochs": len(out_ep),
        "total_blocks": pooled["blocks"],
        "pooled": {
            "all_nonvote": summarize_pop(pooled["all_nonvote"]),
            "dex_lp_registry": summarize_pop(pooled["dex_lp_registry"]),
            "compact_dex_mode": summarize_pop(pooled["compact_dex_mode"]),
        },
        "simd_4_transitions_summary": summary_4,
        "transitions": transitions,
        "by_epoch": out_ep,
        "runtime_s": round(time.time() - t0, 1),
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"DONE P18 in {res['runtime_s']}s -> {args.out_json}", flush=True)
    print("4-Transition Summary:", summary_4, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
