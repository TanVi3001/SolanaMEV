#!/usr/bin/env python3
"""Fetch strictly causal prior-slot USD prices via authorized Solana Public RPC.

For any token/slot pair left unpriced in `victim-losses-usd.csv`, searches Solana
mainnet at slots `<= victim_slot` (within `--join-tolerance-slots`, default 432000):
  - For WSOL: walks backward block-by-block with `getBlock` until finding a
    successful WSOL<->{USDC, USDT, USD1} swap (`10 <= px <= 1000`).
  - For non-WSOL mints: queries `getSignaturesForAddress` + `getTransaction`
    for prior swaps pairing the mint with `{USDC, USDT, USD1, WSOL}` (including
    native SOL bonding-curve trades where only the target mint changes in SPL
    balances while fee_payer spends/receives SOL beyond fee_lamports), or a
    token already causally priced in `--prices-csv` within tolerance.

Every price row emitted cites a saved raw RPC JSON proof file and its SHA-256.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import hashlib
import http.client
import json
import math
import random
import statistics
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

WSOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT_MINT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
USD1_MINT = "USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB"
STABLE_MINTS = frozenset({USDC_MINT, USDT_MINT, USD1_MINT})
RPC_URLS = (
    "https://api.mainnet.solana.com",
    "https://api.mainnet-beta.solana.com",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rpc_call(method: str, params: list[Any], *, max_retries: int = 6) -> tuple[Any, str]:
    delay = 0.5
    last_err: Exception | None = None
    for attempt in range(max_retries):
        url = RPC_URLS[attempt % len(RPC_URLS)]
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Accept-Encoding": "gzip",
                "User-Agent": "SolanaMEV-CausalPrice/1.0",
            },
        )
        try:
            time.sleep(0.25)
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw_bytes = resp.read()
                if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
                    raw_bytes = gzip.decompress(raw_bytes)
                payload = json.loads(raw_bytes.decode("utf-8"))
            if "error" in payload and payload["error"] is not None:
                err = payload["error"]
                msg = str(err.get("message", err) if isinstance(err, dict) else err)
                if "rate" in msg.lower() or "429" in msg or "too many" in msg.lower():
                    time.sleep(delay + random.uniform(0.0, 0.4))
                    delay = min(12.0, delay * 2.0)
                    continue
                raise RuntimeError(f"RPC error {method}: {msg}")
            return payload.get("result"), url
        except (http.client.HTTPException, urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last_err = exc
            time.sleep(delay + random.uniform(0.0, 0.4))
            delay = min(12.0, delay * 2.0)
    raise RuntimeError(f"RPC failed {method} after {max_retries} attempts: {last_err}")


def _load_causal_prices(prices_csv: Path) -> dict[str, tuple[list[int], list[float]]]:
    tmp: dict[str, list[tuple[int, float]]] = defaultdict(list)
    with prices_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            tmp[row["token_mint"]].append((int(row["slot"]), float(row["price_usd"])))
    out: dict[str, tuple[list[int], list[float]]] = {}
    for m, pairs in tmp.items():
        pairs.sort(key=lambda x: x[0])
        out[m] = ([p[0] for p in pairs], [p[1] for p in pairs])
    return out


def _asof_price(prices: dict[str, tuple[list[int], list[float]]], mint: str, slot: int, tol: int) -> float | None:
    if mint in STABLE_MINTS:
        return 1.0
    series = prices.get(mint)
    if not series:
        return None
    slots, vals = series
    idx = bisect.bisect_right(slots, slot) - 1
    if idx < 0:
        return None
    if slot - slots[idx] > tol:
        return None
    return vals[idx]


def _owner_mint_net_deltas(meta: dict[str, Any]) -> tuple[dict[tuple[str, str], int], dict[str, int]]:
    pre = meta.get("preTokenBalances") or []
    post = meta.get("postTokenBalances") or []
    accts: dict[int, tuple[str, str, int]] = {}
    decimals: dict[str, int] = {WSOL_MINT: 9, USDC_MINT: 6, USDT_MINT: 6, USD1_MINT: 6}
    for r in pre:
        idx = int(r["accountIndex"])
        ui = r.get("uiTokenAmount") or {}
        if ui.get("decimals") is not None:
            decimals[r["mint"]] = int(ui["decimals"])
        accts[idx] = (r.get("owner") or "", r["mint"], int(ui.get("amount") or 0))
    by_idx_post: dict[int, int] = {}
    for r in post:
        idx = int(r["accountIndex"])
        ui = r.get("uiTokenAmount") or {}
        if ui.get("decimals") is not None:
            decimals[r["mint"]] = int(ui["decimals"])
        amt = int(ui.get("amount") or 0)
        by_idx_post[idx] = amt
        if idx not in accts:
            accts[idx] = (r.get("owner") or "", r["mint"], 0)
    deltas: dict[tuple[str, str], int] = defaultdict(int)
    for idx, (ow, mint, pre_amt) in accts.items():
        d = by_idx_post.get(idx, 0) - pre_amt
        if d != 0 and ow:
            deltas[(ow, mint)] += d
    return deltas, decimals


def _extract_wsol_usd_from_tx(tx_obj: dict[str, Any]) -> float | None:
    meta = tx_obj.get("meta") or {}
    if meta.get("err") is not None:
        return None
    deltas, _ = _owner_mint_net_deltas(meta)
    by_owner: dict[str, dict[str, int]] = defaultdict(dict)
    for (ow, mint), d in deltas.items():
        if d != 0:
            by_owner[ow][mint] = d
    for m_map in by_owner.values():
        if WSOL_MINT in m_map:
            for sm in STABLE_MINTS:
                if sm in m_map and m_map[WSOL_MINT] * m_map[sm] < 0:
                    w_ui = abs(m_map[WSOL_MINT]) / 1e9
                    s_ui = abs(m_map[sm]) / 1e6
                    if w_ui > 0:
                        px = s_ui / w_ui
                        if 10.0 <= px <= 1000.0:
                            return px
    return None


def _extract_token_usd_from_tx(
    tx_obj: dict[str, Any],
    target_mint: str,
    slot: int,
    prices: dict[str, tuple[list[int], list[float]]],
    tol: int,
) -> float | None:
    meta = tx_obj.get("meta") or {}
    if meta.get("err") is not None:
        return None
    deltas, decimals = _owner_mint_net_deltas(meta)
    t_dec = decimals.get(target_mint)
    if t_dec is None:
        return None

    # 1. Check SPL owner with opposite-sign target_mint vs known-priced counterparty mint
    by_owner: dict[str, dict[str, int]] = defaultdict(dict)
    for (ow, mint), d in deltas.items():
        if d != 0:
            by_owner[ow][mint] = d

    # Prefer trader/user owners matching opposite deltas, fallback to pool vault owners
    cands: list[float] = []
    for _, m_map in by_owner.items():
        if target_mint not in m_map:
            continue
        td = m_map[target_mint]
        for other_mint, od in m_map.items():
            if other_mint == target_mint or td * od >= 0:
                continue
            o_dec = decimals.get(other_mint)
            if o_dec is None:
                continue
            o_px = _asof_price(prices, other_mint, slot, tol)
            if o_px is None or o_px <= 0:
                continue
            t_ui = abs(td) / (10 ** t_dec)
            o_ui = abs(od) / (10 ** o_dec)
            if t_ui > 0:
                px = (o_ui * o_px) / t_ui
                if math.isfinite(px) and 1e-12 < px < 1e9:
                    cands.append(px)
    if cands:
        return statistics.median(cands)

    # 1b. Aggregator-hop fallback inside the same tx: fee_payer net target_mint vs known quote mint
    msg = (tx_obj.get("transaction") or {}).get("message") or {}
    acct_keys = [
        k.get("pubkey", k) if isinstance(k, dict) else k
        for k in (msg.get("accountKeys") or [])
    ]
    payer = str(acct_keys[0]) if acct_keys else ""
    if payer and target_mint in by_owner.get(payer, {}):
        td = by_owner[payer][target_mint]
        for other_mint, od in by_owner[payer].items():
            if other_mint == target_mint or td * od >= 0:
                continue
            o_dec = decimals.get(other_mint)
            o_px = _asof_price(prices, other_mint, slot, tol) if o_dec is not None else None
            if o_px and o_dec is not None:
                px = ((abs(od) / (10 ** o_dec)) * o_px) / (abs(td) / (10 ** t_dec))
                if math.isfinite(px) and 1e-12 < px < 1e9:
                    return px

    # 2. Native SOL buy/sell fallback (e.g., Pump.fun bonding curve)
    pre_bal = meta.get("preBalances") or []
    post_bal = meta.get("postBalances") or []
    fee = int(meta.get("fee") or 0)
    if payer and pre_bal and post_bal:
        sol_net_lamports = (int(post_bal[0]) - int(pre_bal[0])) + fee
        p_t_delta = by_owner.get(payer, {}).get(target_mint, 0)
        if p_t_delta != 0 and sol_net_lamports * p_t_delta < 0 and abs(sol_net_lamports) > 10_000:
            wsol_px = _asof_price(prices, WSOL_MINT, slot, tol)
            if wsol_px:
                sol_ui = abs(sol_net_lamports) / 1e9
                t_ui = abs(p_t_delta) / (10 ** t_dec)
                if t_ui > 0:
                    px = (sol_ui * wsol_px) / t_ui
                    if math.isfinite(px) and 1e-12 < px < 1e9:
                        return px
    return None


def _save_proof(out_dir: Path, fname: str, obj: Any) -> tuple[Path, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / fname
    raw = (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    p.write_bytes(raw)
    sha = sha256_bytes(raw)
    p.with_name(fname + ".sha256").write_text(f"{sha}  {fname}\n", encoding="ascii")
    return p, sha


def fetch_wsol_prior(
    victim_slot: int,
    proofs_dir: Path,
    tol: int = 432000,
    max_lookback_blocks: int = 30,
) -> dict[str, Any] | None:
    if proofs_dir.is_dir():
        for existing in sorted(proofs_dir.glob("WSOL_*.json"), reverse=True):
            try:
                sl_str = existing.stem.split("_", 1)[1]
                sl_i = int(sl_str)
            except Exception:
                continue
            if victim_slot - tol <= sl_i <= victim_slot:
                doc = json.loads(existing.read_text(encoding="utf-8"))
                sha = sha256_bytes(existing.read_bytes())
                return {
                    "token_mint": WSOL_MINT,
                    "slot": sl_i,
                    "price_usd": f"{float(doc['median_px']):.8f}",
                    "source_id": "solana_public_rpc_prior_swap_v1",
                    "source_uri": RPC_URLS[0],
                    "source_sha256": sha,
                }
    for sl in range(victim_slot - 1, victim_slot - 1 - max_lookback_blocks, -1):
        try:
            blk, url = rpc_call(
                "getBlock",
                [sl, {"encoding": "json", "transactionDetails": "full", "rewards": False, "maxSupportedTransactionVersion": 0}],
            )
        except RuntimeError as exc:
            if "skipped" in str(exc).lower() or "missing" in str(exc).lower():
                continue
            continue
        if not blk or not blk.get("transactions"):
            continue
        pxs: list[float] = []
        sample_tx = None
        for tx in blk["transactions"]:
            px = _extract_wsol_usd_from_tx(tx)
            if px is not None:
                pxs.append(px)
                if sample_tx is None:
                    sample_tx = tx
        if pxs and sample_tx is not None:
            med_px = statistics.median(pxs)
            _, sha = _save_proof(proofs_dir, f"WSOL_{sl}.json", {"slot": sl, "median_px": med_px, "n_txs": len(pxs), "sample_tx": sample_tx})
            return {
                "token_mint": WSOL_MINT,
                "slot": sl,
                "price_usd": f"{med_px:.8f}",
                "source_id": "solana_public_rpc_prior_swap_v1",
                "source_uri": url,
                "source_sha256": sha,
            }
    return None


def fetch_mint_prior(
    mint: str,
    earliest_slot: int,
    before_sigs: list[str],
    pool: str | None,
    prices: dict[str, tuple[list[int], list[float]]],
    tol: int,
    proofs_dir: Path,
    *,
    target_mint: str | None = None,
    max_checks: int = 12,
    allow_two_hop: bool = True,
) -> dict[str, Any] | None:
    min_slot = max(0, earliest_slot - tol)
    seen_sigs: set[str] = set()
    frontrun_tx_cache: list[tuple[int, str, dict[str, Any], str]] = []

    # 0. Check direct before_sigs (frontrun/victim/backrun) first when slot <= earliest_slot
    for sig in before_sigs[:2]:
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        try:
            tx_res, tx_url = rpc_call("getTransaction", [sig, {"encoding": "json", "maxSupportedTransactionVersion": 0}])
        except RuntimeError:
            continue
        if not tx_res:
            continue
        sl = int(tx_res.get("slot") or -1)
        if min_slot <= sl <= earliest_slot:
            frontrun_tx_cache.append((sl, sig, tx_res, tx_url))
            px = _extract_token_usd_from_tx(tx_res, mint, sl, prices, tol)
            if px is not None:
                _, sha = _save_proof(proofs_dir, f"{mint}_{sl}.json", {"slot": sl, "signature": sig, "mint": mint, "price_usd": px, "tx": tx_res})
                return {
                    "token_mint": mint,
                    "slot": sl,
                    "price_usd": f"{px:.12f}",
                    "source_id": "solana_public_rpc_prior_swap_v1",
                    "source_uri": tx_url,
                    "source_sha256": sha,
                }

    addrs = [mint] + ([pool] if pool and pool != "None" else [])
    tx_checks = 0
    for addr in addrs:
        cursors = (before_sigs[:1] if before_sigs else []) + [None]
        for cur in cursors:
            opts: dict[str, Any] = {"limit": 25}
            if cur:
                opts["before"] = cur
            try:
                sig_rows, _ = rpc_call("getSignaturesForAddress", [addr, opts])
            except RuntimeError:
                continue
            if not sig_rows:
                continue
            for sr in sig_rows:
                sl = int(sr.get("slot") or -1)
                if sr.get("err") is not None or sl > earliest_slot or sl < min_slot:
                    continue
                sig = str(sr["signature"])
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)
                tx_checks += 1
                if tx_checks > max_checks:
                    break
                tx_res, tx_url = rpc_call("getTransaction", [sig, {"encoding": "json", "maxSupportedTransactionVersion": 0}])
                if not tx_res:
                    continue
                px = _extract_token_usd_from_tx(tx_res, mint, sl, prices, tol)
                if px is not None:
                    _, sha = _save_proof(proofs_dir, f"{mint}_{sl}.json", {"slot": sl, "signature": sig, "mint": mint, "price_usd": px, "tx": tx_res})
                    return {
                        "token_mint": mint,
                        "slot": sl,
                        "price_usd": f"{px:.12f}",
                        "source_id": "solana_public_rpc_prior_swap_v1",
                        "source_uri": tx_url,
                        "source_sha256": sha,
                    }
            if tx_checks > max_checks:
                break
        if tx_checks > max_checks:
            break

    # 2-hop counterparty fallback (e.g. target_mint -> priced -> mint via cached frontrun tx)
    if allow_two_hop and target_mint and _asof_price(prices, target_mint, earliest_slot, tol) is None and frontrun_tx_cache:
        t_row = fetch_mint_prior(
            target_mint,
            earliest_slot,
            before_sigs[:1],
            None,
            prices,
            tol,
            proofs_dir,
            target_mint=None,
            max_checks=max_checks,
            allow_two_hop=False,
        )
        if t_row:
            slots_t, vals_t = prices.get(target_mint, ([], []))
            pairs_t = sorted(list(zip(slots_t, vals_t)) + [(int(t_row["slot"]), float(t_row["price_usd"]))])
            prices[target_mint] = ([x[0] for x in pairs_t], [x[1] for x in pairs_t])
            for sl, sig, tx_res, tx_url in frontrun_tx_cache:
                px = _extract_token_usd_from_tx(tx_res, mint, sl, prices, tol)
                if px is not None:
                    _, sha = _save_proof(proofs_dir, f"{mint}_{sl}.json", {"slot": sl, "signature": sig, "mint": mint, "two_hop_via": target_mint, "price_usd": px, "tx": tx_res})
                    return {
                        "token_mint": mint,
                        "slot": sl,
                        "price_usd": f"{px:.12f}",
                        "source_id": "solana_public_rpc_prior_swap_v1",
                        "source_uri": tx_url,
                        "source_sha256": sha,
                    }
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--unpriced-losses-csv", required=True, type=Path, help="victim-losses-usd.csv from baseline e1_loss run")
    p.add_argument("--cases-jsonl", required=True, type=Path, help="ours_cases.jsonl for frontrun/victim sigs and pool hints")
    p.add_argument("--prices-csv", required=True, type=Path, help="Existing onchain_prices_usd.csv")
    p.add_argument("--proofs-dir", required=True, type=Path)
    p.add_argument("--out-csv", required=True, type=Path)
    p.add_argument("--join-tolerance-slots", type=int, default=432000)
    args = p.parse_args(argv)

    prices = _load_causal_prices(args.prices_csv)
    case_hints: dict[tuple[str, int], dict[str, Any]] = {}
    with args.cases_jsonl.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            c = json.loads(line)
            k = (str(c.get("base_mint") or ""), int(c.get("victim_slot") or c.get("slot")))
            case_hints.setdefault(k, c)

    unpriced_earliest: dict[str, int] = {}
    with args.unpriced_losses_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["valuation_status"] == "PRICED":
                continue
            m = r["token_mint"]
            sl = int(r["victim_slot"])
            if m not in unpriced_earliest or sl < unpriced_earliest[m]:
                unpriced_earliest[m] = sl

    print(f"[RPC-PRICE] Target unpriced mints: {len(unpriced_earliest)}", flush=True)
    emitted: list[dict[str, Any]] = []
    unresolved: list[str] = []

    # Resolve WSOL first so non-WSOL lookups can use updated WSOL prices if needed
    if WSOL_MINT in unpriced_earliest:
        w_sl = unpriced_earliest[WSOL_MINT]
        print(f"[RPC-PRICE] Fetching WSOL at <= {w_sl}...", flush=True)
        row = fetch_wsol_prior(w_sl, args.proofs_dir)
        if row:
            emitted.append(row)
            slots_w, vals_w = prices.get(WSOL_MINT, ([], []))
            pairs_w = sorted(list(zip(slots_w, vals_w)) + [(int(row["slot"]), float(row["price_usd"]))])
            prices[WSOL_MINT] = ([x[0] for x in pairs_w], [x[1] for x in pairs_w])
            print(f"[RPC-PRICE] RESOLVED WSOL -> slot={row['slot']} px={row['price_usd']}", flush=True)
        else:
            unresolved.append(WSOL_MINT)
            print(f"[RPC-PRICE] UNRESOLVED WSOL at <= {w_sl}", flush=True)

    for mint, sl in sorted(unpriced_earliest.items(), key=lambda kv: kv[1], reverse=True):
        if mint == WSOL_MINT:
            continue
        hint = case_hints.get((mint, sl), {})
        fsigs = list(hint.get("frontrun_sigs") or [])
        vsig = hint.get("victim_sig")
        bsigs = [*(hint.get("backrun_sigs") or [])]
        before_sigs = [str(s) for s in (fsigs + ([vsig] if vsig else []) + bsigs) if s]
        pool = str(hint.get("pool") or "") or None
        target_mint = str(hint.get("target_mint") or "") or None
        print(f"[RPC-PRICE] Fetching {mint} at <= {sl} (pool={pool}, target={target_mint})...", flush=True)
        row = fetch_mint_prior(
            mint,
            sl,
            before_sigs,
            pool,
            prices,
            args.join_tolerance_slots,
            args.proofs_dir,
            target_mint=target_mint,
        )
        if row:
            emitted.append(row)
            print(f"[RPC-PRICE] RESOLVED {mint} -> slot={row['slot']} px={row['price_usd']}", flush=True)
        else:
            unresolved.append(mint)
            print(f"[RPC-PRICE] UNRESOLVED {mint} at <= {sl}", flush=True)

    args.out_csv.parent.mkdir(parents=True, exist_ok=True)
    cols = ["token_mint", "slot", "price_usd", "source_id", "source_uri", "source_sha256"]
    with args.out_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(emitted)

    report = {
        "target_mints": len(unpriced_earliest),
        "resolved_mints": len(emitted),
        "unresolved_mints": unresolved,
        "emitted_rows": emitted,
    }
    _save_proof(args.out_csv.parent, args.out_csv.stem + "_report.json", report)
    print(f"[RPC-PRICE] DONE resolved={len(emitted)}/{len(unpriced_earliest)} unresolved={unresolved}", flush=True)
    return 0 if not unresolved else 2


if __name__ == "__main__":
    raise SystemExit(main())
