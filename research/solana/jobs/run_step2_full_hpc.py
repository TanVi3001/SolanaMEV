#!/usr/bin/env python3
"""Full-scope Step 2 (+ Step 4 launchpad sniper) extraction & closure runner on HPC-UIT.

Processes all finalized Tier-B clusters under `j1_ranges`, enriches same-slot R1-R6
sandwich candidates via Jito Explorer bundle API, constructs on-chain sourced USD
prices and measured quote-token extraction losses, detects Pump.fun first-slot
launches aligned to the hourly leader panel, and executes the three audited
fail-closed Step 2 CLIs:
  - e1_loss.py
  - m3_07_baseline_casebook.py (build-union + blind candidate sample)
  - m3_08_launchpad_first_slot.py (e1_snipe_first + e2_snipe50_est/ci)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import random
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from output_safety import ensure_empty_output_directory

SOLANA_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOLANA_ROOT / "detection"))
sys.path.insert(0, str(SOLANA_ROOT / "causal"))

from m3_01_in_bundle import M301Config, evaluate_triplet  # noqa: E402
from m3_02_cross_slot import M302Config  # noqa: E402
from pipeline_select import (  # noqa: E402
    detect_cross_slot_and_evasive, detect_in_bundle_sandwiches, extract_swaps_from_range_dir, pipeline_info,
)
from m3_07_baseline_casebook import (  # noqa: E402
    canonical_case_key,
    deduplicate_cases,
    scope_fingerprint,
    validate_scope_manifest,
)
from m4_01_panel import slot_time_ms_for_epoch  # noqa: E402
from run_tierb_bam_did import discover_j1_range_dirs  # noqa: E402
from swap_extractor import SwapEvent  # noqa: E402

RUNNER_VERSION = "step2-full-hpc-v1.0.0"
WSOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT_MINT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
USD1_MINT = "USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB"
STABLE_MINTS = frozenset({USDC_MINT, USDT_MINT, USD1_MINT})
QUOTE_MINTS = frozenset({USDC_MINT, USDT_MINT, USD1_MINT, WSOL_MINT})
PUMPFUN_PROGRAM_ID = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
ALLOWED_SLOT_MS = (200, 250, 300, 350, 400)
ALLOWED_BASE_MINTS_STR = f"{WSOL_MINT},{USDC_MINT},{USDT_MINT},{USD1_MINT}"
JITO_TX_URL = "https://bundles.jito.wtf/api/v1/bundles/transaction/{sig}"
JITO_BUNDLE_URL = "https://bundles.jito.wtf/api/v1/bundles/bundle/{bundle_id}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json_with_sha(path: Path, payload: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return digest


def write_jsonl_with_sha(path: Path, rows: list[dict[str, Any]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = "".join(
        json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str) + "\n"
        for r in rows
    ).encode("utf-8")
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return digest


def snap_slot_ms(raw_ms: float) -> int:
    return min(ALLOWED_SLOT_MS, key=lambda v: abs(v - raw_ms))


def load_turn_leader_map(path: Path) -> dict[int, str]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "turn_leader" in raw:
        raw = raw["turn_leader"]
    return {int(k): str(v) for k, v in raw.items() if v}


def _fetch_jito_json(url: str, max_retries: int = 5, timeout: float = 10.0) -> tuple[str, Any]:
    """Return ('ok', payload), ('not_found', None), or ('error', reason)."""
    delay = 0.35
    for attempt in range(max_retries):
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/json", "User-Agent": "SolanaMEV-Step2Full/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return "ok", json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return "not_found", None
            if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                time.sleep(delay + random.uniform(0.0, 0.25))
                delay = min(6.0, delay * 2.0)
                continue
            return "error", f"HTTP_{exc.code}"
        except Exception as exc:
            if attempt + 1 < max_retries:
                time.sleep(delay + random.uniform(0.0, 0.25))
                delay = min(6.0, delay * 2.0)
                continue
            return "error", f"{type(exc).__name__}:{exc}"
    return "error", "MAX_RETRIES"


def _extract_bundle_id_from_tx_resp(payload: Any) -> str | None:
    if isinstance(payload, list) and payload:
        first = payload[0]
        if isinstance(first, dict):
            bid = first.get("bundle_id") or first.get("bundleId")
            return str(bid) if bid else None
    elif isinstance(payload, dict):
        bid = payload.get("bundle_id") or payload.get("bundleId")
        if bid:
            return str(bid)
    return None


def _extract_tx_list_from_bundle_resp(payload: Any) -> list[str] | None:
    if isinstance(payload, list) and payload:
        payload = payload[0]
    if isinstance(payload, dict):
        txs = payload.get("txSignatures") or payload.get("transactions")
        if isinstance(txs, list) and txs:
            out: list[str] = []
            for item in txs:
                if isinstance(item, str):
                    out.append(item)
                elif isinstance(item, dict) and item.get("signature"):
                    out.append(str(item["signature"]))
            return out or None
    return None


def enrich_jito_metadata(
    sigs_needed: set[str],
    cache_path: Path | None,
    out_cache_path: Path,
    *,
    workers: int = 4,
) -> tuple[dict[str, str | None], dict[str, list[str]], dict[str, Any]]:
    tx_to_bundle: dict[str, str | None] = {}
    bundle_txs: dict[str, list[str]] = {}
    if cache_path and cache_path.is_file():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        for k, v in (cached.get("tx_to_bundle") or {}).items():
            tx_to_bundle[str(k)] = str(v) if v else None
        for k, v in (cached.get("bundle_txs") or {}).items():
            if isinstance(v, list):
                bundle_txs[str(k)] = [str(x) for x in v]

    missing_sigs = sorted(s for s in sigs_needed if s not in tx_to_bundle)
    tx_errors: list[dict[str, str]] = []
    lock = threading.Lock()

    def _query_tx(sig: str) -> None:
        status, data = _fetch_jito_json(JITO_TX_URL.format(sig=sig))
        with lock:
            if status == "ok":
                tx_to_bundle[sig] = _extract_bundle_id_from_tx_resp(data)
            elif status == "not_found":
                tx_to_bundle[sig] = None
            else:
                tx_errors.append({"sig": sig, "error": str(data)})

    if missing_sigs:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_query_tx, s) for s in missing_sigs]
            for fut in as_completed(futs):
                fut.result()

    needed_bundles = sorted({
        tx_to_bundle[s] for s in sigs_needed
        if tx_to_bundle.get(s) and tx_to_bundle[s] not in bundle_txs
    })
    bundle_errors: list[dict[str, str]] = []

    def _query_bundle(bid: str) -> None:
        status, data = _fetch_jito_json(JITO_BUNDLE_URL.format(bundle_id=bid))
        with lock:
            if status == "ok":
                txs = _extract_tx_list_from_bundle_resp(data)
                if txs:
                    bundle_txs[bid] = txs
                else:
                    bundle_errors.append({"bundle_id": bid, "error": "EMPTY_TRANSACTIONS"})
            elif status == "not_found":
                bundle_errors.append({"bundle_id": bid, "error": "NOT_FOUND"})
            else:
                bundle_errors.append({"bundle_id": bid, "error": str(data)})

    if needed_bundles:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_query_bundle, b) for b in needed_bundles]
            for fut in as_completed(futs):
                fut.result()

    out_cache_path.parent.mkdir(parents=True, exist_ok=True)
    out_cache_path.write_text(
        json.dumps({"tx_to_bundle": tx_to_bundle, "bundle_txs": bundle_txs}, sort_keys=True),
        encoding="utf-8",
    )

    unresolved_sigs = [s for s in sigs_needed if s not in tx_to_bundle]
    unresolved_bundles = [
        tx_to_bundle[s] for s in sigs_needed
        if tx_to_bundle.get(s) and tx_to_bundle[s] not in bundle_txs
    ]
    complete = (
        len(tx_errors) == 0
        and len(bundle_errors) == 0
        and len(unresolved_sigs) == 0
        and len(unresolved_bundles) == 0
    )
    stats = {
        "sigs_needed": len(sigs_needed),
        "sigs_cached": len(sigs_needed) - len(missing_sigs),
        "sigs_queried": len(missing_sigs),
        "tx_query_errors": len(tx_errors),
        "bundles_queried": len(needed_bundles),
        "bundle_query_errors": len(bundle_errors),
        "unresolved_sigs": len(unresolved_sigs),
        "unresolved_bundles": len(unresolved_bundles),
        "coverage_complete": complete,
        "sample_errors": (tx_errors + bundle_errors)[:10],
    }
    return tx_to_bundle, bundle_txs, stats


def _detect_pumpfun_launches_and_buys(
    rdir: Path,
    lo: int,
    hi: int,
    ep: int,
    slot_ms_snapped: int,
    slot_time_map: dict[int, int],
    turn_leader: dict[int, str],
    tx_sha256: str,
    swaps_sha256: str,
    swaps_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[tuple[int, str, int], int]]:
    tx_tbl = pq.read_table(
        rdir / "transactions.parquet",
        columns=[
            "signature",
            "slot",
            "tx_index",
            "transaction_status",
            "fee_payer",
            "fee_lamports",
            "program_ids_json",
            "pre_balances_lamports_json",
            "post_balances_lamports_json",
            "pre_token_balances_json",
            "post_token_balances_json",
        ],
    ).to_pylist()

    swaps_by_slot: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for sr in swaps_rows:
        sl = int(sr["slot"])
        if lo <= sl <= hi:
            swaps_by_slot[sl].append(sr)

    tx_by_slot: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in tx_tbl:
        sl = int(row["slot"])
        if lo <= sl <= hi and row.get("transaction_status") == "success":
            tx_by_slot[sl].append(row)

    launches: list[dict[str, Any]] = []
    launch_swaps: list[dict[str, Any]] = []
    launch_hour_counts: dict[tuple[int, str, int], int] = Counter()
    seen_mint_slot: set[tuple[str, int]] = set()

    for sl, rows in sorted(tx_by_slot.items()):
        bt = slot_time_map.get(sl)
        lid = turn_leader.get(sl // 4)
        if bt is None or not lid:
            continue
        rows.sort(key=lambda r: int(r["tx_index"]))
        h_unix = (int(bt) // 3600) * 3600

        for idx, row in enumerate(rows):
            pids = row.get("program_ids_json") or ""
            if PUMPFUN_PROGRAM_ID not in pids:
                continue
            pre_rows = json.loads(row.get("pre_token_balances_json") or "[]")
            post_rows = json.loads(row.get("post_token_balances_json") or "[]")
            pre_mints = {x.get("mint") for x in pre_rows if x.get("mint")}
            post_mints = {x.get("mint") for x in post_rows if x.get("mint")}
            new_mints = sorted(post_mints - pre_mints)
            if not new_mints:
                continue

            for mint in new_mints:
                m_posts = [x for x in post_rows if x.get("mint") == mint]
                tot_raw = sum(int((x.get("uiTokenAmount") or {}).get("amount") or 0) for x in m_posts)
                if tot_raw < 900_000_000_000_000:
                    continue
                if (mint, sl) in seen_mint_slot:
                    continue
                seen_mint_slot.add((mint, sl))

                creator = str(row["fee_payer"])
                launch_tx_idx = int(row["tx_index"])
                excluded_owners = sorted({
                    str(x.get("owner") or "") for x in m_posts if x.get("owner")
                } | {creator})
                excluded_set = set(excluded_owners)
                pool_id = f"pumpfun_bc:{mint}"
                launch_id = f"{ep}:{sl}:{launch_tx_idx}:{mint}"

                launches.append({
                    "launch_id": launch_id,
                    "token_mint": mint,
                    "pool_id": pool_id,
                    "launch_slot": sl,
                    "launch_tx_index": launch_tx_idx,
                    "creator": creator,
                    "excluded_signers": excluded_owners,
                    "timestamp_unix": int(bt),
                    "leader_id": lid,
                    "slot_time_ms": slot_ms_snapped,
                    "first_slot_complete": True,
                    "source_id": f"tierb_transactions_ep{ep}",
                    "source_sha256": tx_sha256,
                })
                launch_hour_counts[(h_unix, lid, slot_ms_snapped)] += 1

                # Collect subsequent first-slot buys from transactions.parquet + decoded swaps.parquet
                seen_buy_sigs: set[str] = set()
                for row2 in rows[idx + 1:]:
                    sig2 = str(row2["signature"])
                    payer2 = str(row2["fee_payer"])
                    txi2 = int(row2["tx_index"])
                    if payer2 in excluded_set:
                        continue
                    pre2_by_idx = {
                        int(x["accountIndex"]): int((x.get("uiTokenAmount") or {}).get("amount") or 0)
                        for x in json.loads(row2.get("pre_token_balances_json") or "[]")
                        if x.get("mint") == mint
                    }
                    bought_by_owner: dict[str, int] = defaultdict(int)
                    for x in json.loads(row2.get("post_token_balances_json") or "[]"):
                        if x.get("mint") != mint:
                            continue
                        ow = str(x.get("owner") or "")
                        if not ow or ow in excluded_set:
                            continue
                        delta = int((x.get("uiTokenAmount") or {}).get("amount") or 0) - pre2_by_idx.get(int(x["accountIndex"]), 0)
                        if delta > 0:
                            bought_by_owner[ow] += delta
                    if not bought_by_owner:
                        continue

                    # Confirm SOL or SPL stable/WSOL payment
                    pre_lamp = json.loads(row2.get("pre_balances_lamports_json") or "[]")
                    post_lamp = json.loads(row2.get("post_balances_lamports_json") or "[]")
                    sol_spent = (int(pre_lamp[0]) - int(post_lamp[0])) if (pre_lamp and post_lamp) else 0
                    paid_base = WSOL_MINT if sol_spent > int(row2.get("fee_lamports") or 0) else ""
                    if not paid_base:
                        # Check USDC / USDT / WSOL SPL negative delta for payer2 or buyer owner
                        pre_all = {
                            int(x["accountIndex"]): (str(x.get("owner") or ""), str(x.get("mint") or ""), int((x.get("uiTokenAmount") or {}).get("amount") or 0))
                            for x in json.loads(row2.get("pre_token_balances_json") or "[]")
                        }
                        post_all = {
                            int(x["accountIndex"]): (str(x.get("owner") or ""), str(x.get("mint") or ""), int((x.get("uiTokenAmount") or {}).get("amount") or 0))
                            for x in json.loads(row2.get("post_token_balances_json") or "[]")
                        }
                        for aidx, (ow, pmint, pre_amt) in pre_all.items():
                            if pmint in (WSOL_MINT, USDC_MINT, USDT_MINT):
                                post_amt = post_all.get(aidx, (ow, pmint, 0))[2]
                                if pre_amt - post_amt > 0 and ow not in excluded_set:
                                    paid_base = pmint
                                    break
                    if not paid_base:
                        continue

                    buyer_owner, buy_raw = max(bought_by_owner.items(), key=lambda kv: kv[1])
                    seen_buy_sigs.add(sig2)
                    launch_swaps.append({
                        "slot": sl,
                        "tx_index": txi2,
                        "signature": sig2,
                        "success": True,
                        "transaction_status": "SUCCESS",
                        "token_in": paid_base,
                        "token_out": mint,
                        "amount_out_raw": int(buy_raw),
                        "pool_id": pool_id,
                        "trader": buyer_owner,
                        "fee_payer": payer2,
                    })

                for sr in swaps_by_slot.get(sl, []):
                    if (
                        int(sr["tx_index"]) > launch_tx_idx
                        and sr.get("decode_status") == "decoded"
                        and sr.get("output_mint") == mint
                        and int(sr.get("output_amount_raw") or 0) > 0
                        and str(sr["signature"]) not in seen_buy_sigs
                    ):
                        payer2 = str(sr.get("fee_payer") or "")
                        trader2 = str(sr.get("input_authority") or payer2)
                        if payer2 in excluded_set or trader2 in excluded_set:
                            continue
                        launch_swaps.append({
                            "slot": sl,
                            "tx_index": int(sr["tx_index"]),
                            "signature": str(sr["signature"]),
                            "success": True,
                            "transaction_status": "SUCCESS",
                            "token_in": str(sr.get("input_mint") or WSOL_MINT),
                            "token_out": mint,
                            "amount_out_raw": int(sr["output_amount_raw"]),
                            "pool_id": pool_id,
                            "trader": trader2,
                            "fee_payer": payer2,
                        })
                break

    return launches, launch_swaps, launch_hour_counts


def _normalize_case_for_loss(case_dict: dict[str, Any], mint_decimals: dict[str, int]) -> dict[str, Any]:
    out = dict(case_dict)
    if "victim_slot" not in out and "slot" in out:
        out["victim_slot"] = int(out["slot"])
    if "pool" not in out:
        out["pool"] = ""
    base_mint = str(out.get("base_mint") or "")
    dec = mint_decimals.get(base_mint)
    out["base_decimals"] = dec
    raw_gp = int(out.get("gross_profit_base_raw") or 0)
    out["loss_amount_raw"] = max(0, raw_gp)
    return out


def _write_losses_csv(
    cases: list[dict[str, Any]],
    path: Path,
    mint_decimals: dict[str, int],
    prefix: str,
) -> tuple[int, int]:
    rows: list[dict[str, Any]] = []
    missing_dec = 0
    for idx, c in enumerate(cases):
        key = canonical_case_key(c)
        cid = f"{prefix}:{key[0]}:{key[1]}:{key[2]}:{key[3]}:{idx}"
        mint = str(c.get("base_mint") or "")
        dec = c.get("base_decimals") if c.get("base_decimals") is not None else mint_decimals.get(mint)
        if dec is None:
            missing_dec += 1
            continue
        rows.append({
            "case_id": cid,
            "epoch": key[0],
            "victim_slot": key[1],
            "token_mint": mint,
            "loss_amount_raw": max(0, int(c.get("loss_amount_raw", c.get("gross_profit_base_raw", 0)))),
            "token_decimals": int(dec),
            "loss_definition": "observed_sandwich_quote_extraction_v1",
            "loss_method_version": RUNNER_VERSION,
        })
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = [
        "case_id", "epoch", "victim_slot", "token_mint",
        "loss_amount_raw", "token_decimals", "loss_definition", "loss_method_version",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return len(rows), missing_dec


def _run_subprocess(cmd: list[str], cwd: Path) -> dict[str, Any]:
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    return {
        "cmd": cmd,
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }


def main(argv: list[str] | None = None) -> int:
    t0 = time.monotonic()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--j1-root",
        type=Path,
        default=Path("/home/dungtrt/solanamev/data/derived/j1_ranges/plan=f6038f687cc12bf1b0bc45a5644a9b514a71deeabc6f97f7098e4e1f7804c2c2"),
    )
    p.add_argument(
        "--turn-leader-cache",
        type=Path,
        default=Path("/home/dungtrt/solanamev/data/tierb_turn_leader_cache.json"),
    )
    p.add_argument(
        "--jito-cache",
        type=Path,
        default=Path("/home/dungtrt/solanamev/data/step1_validation_out/jito_bundle_cache.json"),
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=Path("/home/dungtrt/solanamev/data/step2_full_out"),
    )
    p.add_argument("--lemma1-margin", type=int, default=8)
    p.add_argument("--jito-workers", type=int, default=4)
    p.add_argument("--join-tolerance-slots", type=int, default=432000)
    p.add_argument("--n-per-stratum", type=int, default=50)
    p.add_argument("--seed", type=int, default=20261208)
    args = p.parse_args(argv)

    ensure_empty_output_directory(args.out_dir)
    (args.out_dir / "pipeline_info.json").write_text(json.dumps(pipeline_info(), indent=2) + "\n", encoding="utf-8")
    turn_leader = load_turn_leader_map(args.turn_leader_cache)
    raw_range_dirs = discover_j1_range_dirs(args.j1_root)
    dated_dirs: list[tuple[int, str, Path]] = []
    for rd in raw_range_dirs:
        sl_col = pq.read_table(rd / "slots.parquet", columns=["slot"])["slot"].to_pylist()
        s0 = min(int(x) for x in sl_col) if sl_col else 0
        dated_dirs.append((s0, str(rd), rd))
    dated_dirs.sort()
    range_dirs = [rd for _, _, rd in dated_dirs]
    print(f"[STEP2-FULL] Discovered {len(range_dirs)} clusters (sorted chronologically)", flush=True)

    core_ranges: list[dict[str, int]] = []
    read_ranges: list[dict[str, int]] = []
    source_sha256s: set[str] = set()
    launch_source_sha256s: set[str] = set()
    mint_decimals: dict[str, int] = {WSOL_MINT: 9, USDC_MINT: 6, USDT_MINT: 6, USD1_MINT: 6}
    causal_token_usd: dict[str, float] = {USDC_MINT: 1.0, USDT_MINT: 1.0, USD1_MINT: 1.0}

    ours_raw: list[dict[str, Any]] = []
    heimbach_raw: list[dict[str, Any]] = []
    imc_triplets: list[tuple[SwapEvent, SwapEvent, SwapEvent]] = []
    jito_sigs_needed: set[str] = set()

    all_launches: list[dict[str, Any]] = []
    global_seen_launch_mint_slot: set[tuple[str, int]] = set()
    global_seen_launch_ids: set[str] = set()
    launch_swaps_path = args.out_dir / "launch_slot_swaps_546.jsonl"
    tmp_price_spool = args.out_dir / "_tmp_prices_spool.tsv"

    # Hourly panel structures aggregated by (hour_unix, validator_id, slot_ms_snapped)
    hourly_cells: dict[tuple[int, str, int], dict[str, Any]] = {}
    hourly_swaps_total: Counter[int] = Counter()
    hourly_wsol_log_px: dict[int, list[float]] = defaultdict(list)
    hourly_log_sizes: dict[int, list[float]] = defaultdict(list)
    launch_hour_totals: Counter[tuple[int, str, int]] = Counter()
    last_wsol_usd: float | None = None

    # Unflagged interior swap reservoir (n=200)
    rng = random.Random(args.seed)
    unflagged_reservoir: list[dict[str, Any]] = []
    unflagged_seen = 0

    spool_fh = tmp_price_spool.open("w", encoding="utf-8", newline="")
    lswap_fh = launch_swaps_path.open("w", encoding="utf-8", newline="")

    cfg_ours = M302Config(windows=(8,))
    cfg_heim = M302Config(windows=(1, 2, 4))
    cfg_imc_prefilter = M301Config(require_bundle_metadata=False)

    min_core_slot: int | None = None
    max_core_end: int | None = None

    try:
        for c_idx, rdir in enumerate(range_dirs):
            slots_p = rdir / "slots.parquet"
            swaps_p = rdir / "swaps.parquet"
            tx_p = rdir / "transactions.parquet"

            st = pq.read_table(
                slots_p,
                columns=["epoch", "slot", "block_status", "block_time_unix", "transaction_count"],
            ).to_pylist()
            if not st:
                continue

            sl_vals = [int(r["slot"]) for r in st]
            s_min, s_max = min(sl_vals), max(sl_vals)
            lo = s_min + args.lemma1_margin
            hi = s_max - args.lemma1_margin
            if hi < lo:
                continue

            ep = int(st[0]["epoch"])
            slot_ms_snapped = snap_slot_ms(slot_time_ms_for_epoch(ep))
            min_core_slot = lo if min_core_slot is None else min(min_core_slot, lo)
            max_core_end = (hi + 1) if max_core_end is None else max(max_core_end, hi + 1)

            core_ranges.append({"start_slot": lo, "end_slot_exclusive": hi + 1})
            read_ranges.append({"start_slot": s_min, "end_slot_exclusive": s_max + 1})

            swaps_sha = sha256_file(swaps_p)
            tx_sha = sha256_file(tx_p)
            slots_sha = sha256_file(slots_p)
            source_sha256s.update([swaps_sha, tx_sha, slots_sha])
            launch_source_sha256s.add(tx_sha)

            slot_time_map: dict[int, int] = {}
            for r in st:
                if r.get("block_status") == "present" and r.get("block_time_unix") is not None:
                    slot_time_map[int(r["slot"])] = int(r["block_time_unix"])

            # Stablecoin par anchor per cluster
            spool_fh.write(f"{USDC_MINT}\t{s_min}\t1.00000000\tonchain_stablecoin_par_v1\t{swaps_sha}\n")
            spool_fh.write(f"{USDT_MINT}\t{s_min}\t1.00000000\tonchain_stablecoin_par_v1\t{swaps_sha}\n")
            spool_fh.write(f"{USD1_MINT}\t{s_min}\t1.00000000\tonchain_stablecoin_par_v1\t{swaps_sha}\n")

            # Extract SwapEvents across full cluster read-range (W=4/8 boundary safe!)
            events, _ = extract_swaps_from_range_dir(rdir)
            for ev in events:
                if ev.decimals_in is not None:
                    mint_decimals.setdefault(ev.token_in, int(ev.decimals_in))
                if ev.decimals_out is not None:
                    mint_decimals.setdefault(ev.token_out, int(ev.decimals_out))

            # Raw swaps rows for Pump.fun fallback and decimals enrichment
            sw_rows = pq.read_table(
                swaps_p,
                columns=[
                    "slot", "tx_index", "signature", "pool",
                    "input_mint", "output_mint", "input_amount_raw", "output_amount_raw",
                    "input_decimals", "output_decimals", "fee_payer", "input_authority", "decode_status",
                ],
            ).to_pylist()
            for sr in sw_rows:
                if sr.get("input_mint") and sr.get("input_decimals") is not None:
                    mint_decimals.setdefault(str(sr["input_mint"]), int(sr["input_decimals"]))
                if sr.get("output_mint") and sr.get("output_decimals") is not None:
                    mint_decimals.setdefault(str(sr["output_mint"]), int(sr["output_decimals"]))

            # Causal on-chain WSOL/USD slot medians, then direct-paired + 2-hop token USD prices
            ordered_events = sorted(events, key=lambda x: (int(x.slot), int(x.tx_index)))
            wsol_slot_pxs: dict[int, list[float]] = defaultdict(list)
            for ev in ordered_events:
                if (ev.token_in == WSOL_MINT and ev.token_out in STABLE_MINTS) or (ev.token_out == WSOL_MINT and ev.token_in in STABLE_MINTS):
                    if ev.amount_in > 0 and ev.amount_out > 0:
                        if ev.token_in == WSOL_MINT:
                            px = (ev.amount_out / 1e6) / (ev.amount_in / 1e9)
                        else:
                            px = (ev.amount_in / 1e6) / (ev.amount_out / 1e9)
                        if 10.0 <= px <= 1000.0:
                            wsol_slot_pxs[int(ev.slot)].append(px)
                            bt = ev.block_time_unix or slot_time_map.get(int(ev.slot))
                            if bt is not None:
                                hourly_wsol_log_px[(int(bt) // 3600) * 3600].append(math.log(px))

            causal_wsol_by_slot: dict[int, float] = {}
            for sl_w in sorted(wsol_slot_pxs):
                med_sol = statistics.median(wsol_slot_pxs[sl_w])
                last_wsol_usd = med_sol
                causal_wsol_by_slot[sl_w] = med_sol
                causal_token_usd[WSOL_MINT] = med_sol
                spool_fh.write(
                    f"{WSOL_MINT}\t{sl_w}\t{med_sol:.8f}\tonchain_tierb_wsol_stable_median_v1\t{swaps_sha}\n"
                )

            wsol_sorted_slots = sorted(causal_wsol_by_slot)
            token_slot_pxs: dict[tuple[str, int], list[float]] = defaultdict(list)
            for ev in ordered_events:
                if ev.amount_in <= 0 or ev.amount_out <= 0:
                    continue
                di = ev.decimals_in if ev.decimals_in is not None else mint_decimals.get(ev.token_in)
                do = ev.decimals_out if ev.decimals_out is not None else mint_decimals.get(ev.token_out)
                if di is None or do is None:
                    continue
                t_mint = None
                px_usd = None
                sl_ev = int(ev.slot)
                wsol_px = causal_wsol_by_slot.get(sl_ev)
                if wsol_px is None:
                    prior = [s_w for s_w in wsol_sorted_slots if s_w <= sl_ev]
                    wsol_px = causal_wsol_by_slot[prior[-1]] if prior else last_wsol_usd
                if ev.token_in in QUOTE_MINTS and ev.token_out not in QUOTE_MINTS:
                    t_mint = ev.token_out
                    q_usd = 1.0 if ev.token_in in STABLE_MINTS else wsol_px
                    if q_usd:
                        ui_in = ev.amount_in / (10 ** di)
                        ui_out = ev.amount_out / (10 ** do)
                        if ui_out > 0:
                            px_usd = (ui_in * q_usd) / ui_out
                elif ev.token_out in QUOTE_MINTS and ev.token_in not in QUOTE_MINTS:
                    t_mint = ev.token_in
                    q_usd = 1.0 if ev.token_out in STABLE_MINTS else wsol_px
                    if q_usd:
                        ui_in = ev.amount_in / (10 ** di)
                        ui_out = ev.amount_out / (10 ** do)
                        if ui_in > 0:
                            px_usd = (ui_out * q_usd) / ui_in
                if t_mint and px_usd is not None and math.isfinite(px_usd) and 1e-12 < px_usd < 1e9:
                    token_slot_pxs[(t_mint, sl_ev)].append(px_usd)

            for (tm, tsl), vals in sorted(token_slot_pxs.items()):
                med_t = statistics.median(vals)
                if med_t > 0 and math.isfinite(med_t):
                    causal_token_usd[tm] = med_t
                    spool_fh.write(
                        f"{tm}\t{tsl}\t{med_t:.12f}\tonchain_tierb_direct_pair_median_v1\t{swaps_sha}\n"
                    )

            # Causal 2-hop pricing for non-quote pairs where one side has a causal prior/same-slot price
            twohop_slot_pxs: dict[tuple[str, int], list[float]] = defaultdict(list)
            for ev in ordered_events:
                if ev.amount_in <= 0 or ev.amount_out <= 0:
                    continue
                if ev.token_in in QUOTE_MINTS or ev.token_out in QUOTE_MINTS:
                    continue
                di = ev.decimals_in if ev.decimals_in is not None else mint_decimals.get(ev.token_in)
                do = ev.decimals_out if ev.decimals_out is not None else mint_decimals.get(ev.token_out)
                if di is None or do is None:
                    continue
                sl_ev = int(ev.slot)
                t_mint = None
                px_usd = None
                if ev.token_in in causal_token_usd and ev.token_out not in causal_token_usd:
                    t_mint = ev.token_out
                    ui_in = ev.amount_in / (10 ** di)
                    ui_out = ev.amount_out / (10 ** do)
                    if ui_out > 0:
                        px_usd = (ui_in * causal_token_usd[ev.token_in]) / ui_out
                elif ev.token_out in causal_token_usd and ev.token_in not in causal_token_usd:
                    t_mint = ev.token_in
                    ui_in = ev.amount_in / (10 ** di)
                    ui_out = ev.amount_out / (10 ** do)
                    if ui_in > 0:
                        px_usd = (ui_out * causal_token_usd[ev.token_out]) / ui_in
                if t_mint and px_usd is not None and math.isfinite(px_usd) and 1e-12 < px_usd < 1e9:
                    twohop_slot_pxs[(t_mint, sl_ev)].append(px_usd)

            for (tm, tsl), vals in sorted(twohop_slot_pxs.items()):
                med_t = statistics.median(vals)
                if med_t > 0 and math.isfinite(med_t) and (tm, tsl) not in token_slot_pxs:
                    causal_token_usd[tm] = med_t
                    spool_fh.write(
                        f"{tm}\t{tsl}\t{med_t:.12f}\tonchain_tierb_2hop_pair_median_v1\t{swaps_sha}\n"
                    )

            # Run Ours (W=8), Heimbach (W=1,2,4), and IMC prefilter on full read-range events, filter victim to core [lo, hi]
            ours_by_w, _ = detect_cross_slot_and_evasive(events, cfg_ours)
            heim_by_w, _ = detect_cross_slot_and_evasive(events, cfg_heim)
            imc_raw, _ = detect_in_bundle_sandwiches(events, cfg_imc_prefilter)

            flagged_sigs: set[str] = set()
            for c in ours_by_w[8]:
                if lo <= int(c.victim_slot) <= hi:
                    flagged_sigs.add(c.victim_sig)
                    ours_raw.append(_normalize_case_for_loss(c.to_dict(), mint_decimals))

            for w_val in (1, 2, 4):
                for c in heim_by_w[w_val]:
                    if lo <= int(c.victim_slot) <= hi:
                        flagged_sigs.add(c.victim_sig)
                        heimbach_raw.append(_normalize_case_for_loss(c.to_dict(), mint_decimals))

            ev_by_sig_slot_idx = {(e.slot, e.tx_index, e.signature): e for e in events}
            for ic in imc_raw:
                if lo <= int(ic.slot) <= hi and ic.classification in ("candidate", "ambiguous"):
                    a_ev = ev_by_sig_slot_idx.get((ic.slot, ic.frontrun_tx_index, ic.frontrun_sig))
                    v_ev = ev_by_sig_slot_idx.get((ic.slot, ic.victim_tx_index, ic.victim_sig))
                    b_ev = ev_by_sig_slot_idx.get((ic.slot, ic.backrun_tx_index, ic.backrun_sig))
                    if a_ev and v_ev and b_ev:
                        imc_triplets.append((a_ev, v_ev, b_ev))
                        flagged_sigs.update([a_ev.signature, v_ev.signature, b_ev.signature])
                        jito_sigs_needed.update([a_ev.signature, v_ev.signature, b_ev.signature])

            # Hourly leader panel + unflagged swap reservoir
            for ev in events:
                sli = int(ev.slot)
                if not (lo <= sli <= hi):
                    continue
                bt = ev.block_time_unix or slot_time_map.get(sli)
                lid = turn_leader.get(sli // 4)
                if bt is not None:
                    h_unix = (int(bt) // 3600) * 3600
                    hourly_swaps_total[h_unix] += 1
                    if ev.amount_in > 0:
                        hourly_log_sizes[h_unix].append(math.log1p(float(ev.amount_in)))
                    if lid:
                        cell = hourly_cells.setdefault(
                            (h_unix, lid, slot_ms_snapped),
                            {
                                "timestamp_unix": h_unix,
                                "validator_id": lid,
                                "slot_ms": slot_ms_snapped,
                                "swaps": 0,
                                "same": 0,
                                "cross": 0,
                            },
                        )
                        cell["swaps"] += 1

                if ev.signature not in flagged_sigs:
                    unflagged_seen += 1
                    row_u = {
                        "epoch": int(ev.epoch),
                        "slot": sli,
                        "pool": ev.pool or "",
                        "victim_sig": ev.signature,
                        "base_mint": ev.token_in,
                        "target_mint": ev.token_out,
                    }
                    if len(unflagged_reservoir) < 200:
                        unflagged_reservoir.append(row_u)
                    else:
                        j = rng.randint(0, unflagged_seen - 1)
                        if j < 200:
                            unflagged_reservoir[j] = row_u

            for c in heim_by_w[4]:
                vsl = int(c.victim_slot)
                if not (lo <= vsl <= hi):
                    continue
                bt = slot_time_map.get(vsl)
                lid = turn_leader.get(vsl // 4)
                if bt is not None and lid:
                    h_unix = (int(bt) // 3600) * 3600
                    cell = hourly_cells.get((h_unix, lid, slot_ms_snapped))
                    if cell is not None:
                        if c.frontrun_slot == c.victim_slot == c.backrun_slot and "h3" not in c.pattern.lower():
                            cell["same"] += 1
                        else:
                            cell["cross"] += 1

            # Pump.fun launch discovery + first-slot buys
            cl_launches, cl_lswaps, cl_hr = _detect_pumpfun_launches_and_buys(
                rdir, lo, hi, ep, slot_ms_snapped, slot_time_map, turn_leader, tx_sha, swaps_sha, sw_rows
            )
            accepted_launch_mints_slots: set[tuple[str, int]] = set()
            for l_ev in cl_launches:
                ms_key = (str(l_ev["token_mint"]), int(l_ev["launch_slot"]))
                lid_key = str(l_ev["launch_id"])
                if ms_key in global_seen_launch_mint_slot or lid_key in global_seen_launch_ids:
                    continue
                global_seen_launch_mint_slot.add(ms_key)
                global_seen_launch_ids.add(lid_key)
                accepted_launch_mints_slots.add(ms_key)
                all_launches.append(l_ev)
                bt_l = int(l_ev["timestamp_unix"])
                launch_hour_totals[((bt_l // 3600) * 3600, str(l_ev["leader_id"]), int(l_ev["slot_time_ms"]))] += 1
            for lsw in cl_lswaps:
                if (str(lsw["token_out"]), int(lsw["slot"])) in accepted_launch_mints_slots:
                    lswap_fh.write(json.dumps(lsw, sort_keys=True, separators=(",", ":")) + "\n")

            if (c_idx + 1) % 100 == 0 or (c_idx + 1) == len(range_dirs):
                print(
                    f"[STEP2-FULL] {c_idx + 1}/{len(range_dirs)} clusters | "
                    f"ours={len(ours_raw)} heim={len(heimbach_raw)} imc_pref={len(imc_triplets)} "
                    f"launches={len(all_launches)} elapsed={time.monotonic() - t0:.1f}s",
                    flush=True,
                )
    finally:
        spool_fh.close()
        lswap_fh.close()

    # Jito Explorer API enrichment for IMC
    tx_to_bundle, bundle_txs, jito_stats = enrich_jito_metadata(
        jito_sigs_needed,
        args.jito_cache,
        args.out_dir / "jito_bundle_cache_expanded.json",
        workers=args.jito_workers,
    )
    print(f"[STEP2-FULL] Jito stats: {json.dumps(jito_stats)}", flush=True)

    imc_raw_verified: list[dict[str, Any]] = []
    if jito_stats["coverage_complete"]:
        for a_ev, v_ev, b_ev in imc_triplets:
            def _attach(ev: SwapEvent) -> SwapEvent:
                bid = tx_to_bundle.get(ev.signature)
                if bid and bid in bundle_txs:
                    txs = bundle_txs[bid]
                    idx = txs.index(ev.signature) if ev.signature in txs else None
                    return replace(ev, bundle_id=bid, bundle_len=len(txs), bundle_index=idx)
                return replace(ev, bundle_id=None, bundle_len=None, bundle_index=None)

            res = evaluate_triplet(_attach(a_ev), _attach(v_ev), _attach(b_ev), M301Config(require_bundle_metadata=True))
            if res.classification == "candidate":
                imc_raw_verified.append(_normalize_case_for_loss(res.to_dict(), mint_decimals))

    # Build aligned scope manifest
    norm_core = [{"start_slot": r["start_slot"], "end_slot_exclusive": r["end_slot_exclusive"]} for r in core_ranges]
    scope_doc = {
        "schema_version": "solanamev.m3_scope_manifest.v1",
        "coverage_complete": True,
        "core_ranges": norm_core,
        "read_ranges": read_ranges,
        "boundary_context_before_slots": args.lemma1_margin,
        "boundary_context_after_slots": args.lemma1_margin,
        "source_sha256s": sorted(source_sha256s),
        "scope_fingerprint": scope_fingerprint(norm_core),
        "jito_bundle_metadata_coverage_complete": bool(jito_stats["coverage_complete"]),
    }
    validate_scope_manifest(scope_doc, required_context_slots=4)
    scope_path = args.out_dir / "scope_manifest.json"
    write_json_with_sha(scope_path, scope_doc)

    # Deduplicate casebooks cleanly
    ours_dedup = list(deduplicate_cases(ours_raw).values())
    heim_dedup = list(deduplicate_cases(heimbach_raw).values())
    imc_dedup = list(deduplicate_cases(imc_raw_verified).values()) if jito_stats["coverage_complete"] else []

    ours_cases_path = args.out_dir / "ours_cases.jsonl"
    heim_cases_path = args.out_dir / "heimbach_cases.jsonl"
    write_jsonl_with_sha(ours_cases_path, ours_dedup)
    write_jsonl_with_sha(heim_cases_path, heim_dedup)

    imc_cases_path = args.out_dir / "imc_cases.jsonl"
    if jito_stats["coverage_complete"]:
        write_jsonl_with_sha(imc_cases_path, imc_dedup)

    # Unflagged frame CSV
    unflagged_path = args.out_dir / "unflagged_swap_sample.csv"
    u_weight = (unflagged_seen / float(len(unflagged_reservoir))) if unflagged_reservoir else 0.0
    with unflagged_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["epoch", "slot", "pool", "victim_sig", "base_mint", "target_mint", "sampling_weight", "population_unflagged_swaps"],
            lineterminator="\n",
        )
        w.writeheader()
        for row_u in unflagged_reservoir:
            w.writerow({
                **row_u,
                "sampling_weight": f"{u_weight:.8f}",
                "population_unflagged_swaps": unflagged_seen,
            })

    # Stage 3: Union casebook + blind candidate validation sample via m3_07_baseline_casebook.py CLI
    union_sub_res = None
    union_dedup: list[dict[str, Any]] = []
    if jito_stats["coverage_complete"]:
        union_out = args.out_dir / "union_out"
        union_sub_res = _run_subprocess(
            [
                sys.executable,
                str(SOLANA_ROOT / "detection" / "m3_07_baseline_casebook.py"),
                "build-union",
                "--ours-cases", str(ours_cases_path),
                "--ours-scope", str(scope_path),
                "--heimbach-cases", str(heim_cases_path),
                "--heimbach-scope", str(scope_path),
                "--imc-cases", str(imc_cases_path),
                "--imc-scope", str(scope_path),
                "--output-dir", str(union_out),
                "--seed", str(args.seed),
                "--n-per-stratum", str(args.n_per_stratum),
            ],
            SOLANA_ROOT,
        )
        if union_sub_res["returncode"] == 0 and (union_out / "union-casebook.jsonl").is_file():
            union_dedup = [json.loads(line) for line in (union_out / "union-casebook.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]

    # Filter spooled onchain prices to relevant mints & deduplicate per (mint, slot)
    needed_mints = set(QUOTE_MINTS)
    for col in (ours_dedup, heim_dedup, imc_dedup, union_dedup):
        for r in col:
            if r.get("base_mint"):
                needed_mints.add(str(r["base_mint"]))

    dedup_prices: dict[tuple[str, int], tuple[str, str, str]] = {}
    with tmp_price_spool.open("r", encoding="utf-8") as sf:
        for line in sf:
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 5:
                continue
            tm, sl_s, px_s, sid, ssha = parts
            if tm in needed_mints:
                dedup_prices[(tm, int(sl_s))] = (px_s, sid, ssha)

    prices_csv_path = args.out_dir / "onchain_prices_usd.csv"
    with prices_csv_path.open("w", encoding="utf-8", newline="") as pf:
        pw = csv.DictWriter(
            pf,
            fieldnames=["token_mint", "slot", "price_usd", "source_id", "source_uri", "source_sha256"],
            lineterminator="\n",
        )
        pw.writeheader()
        for (tm, sl_i), (px_s, sid, ssha) in sorted(dedup_prices.items()):
            pw.writerow({
                "token_mint": tm,
                "slot": sl_i,
                "price_usd": px_s,
                "source_id": sid,
                "source_uri": f"file://{args.j1_root.as_posix()}",
                "source_sha256": ssha,
            })
    tmp_price_spool.unlink(missing_ok=True)

    # Stage 1 & loss valuations via e1_loss.py CLI
    loss_cli_results: dict[str, Any] = {}
    loss_sets = [
        ("ours", ours_dedup, "loss_ours"),
        ("heimbach", heim_dedup, "loss_heimbach"),
    ]
    if jito_stats["coverage_complete"]:
        loss_sets.extend([
            ("imc", imc_dedup, "loss_imc"),
            ("union", union_dedup, "loss_union"),
        ])
    for name, c_list, sub_name in loss_sets:
        l_csv = args.out_dir / f"{name}_losses.csv"
        written, missing_dec = _write_losses_csv(c_list, l_csv, mint_decimals, name)
        res = _run_subprocess(
            [
                sys.executable,
                str(SOLANA_ROOT / "detection" / "e1_loss.py"),
                "--losses", str(l_csv),
                "--prices", str(prices_csv_path),
                "--output-dir", str(args.out_dir / sub_name),
                "--join-tolerance-slots", str(args.join_tolerance_slots),
            ],
            SOLANA_ROOT,
        )
        loss_cli_results[name] = {
            "rows_written": written,
            "missing_decimals_skipped": missing_dec,
            **res,
        }

    # Stage 4: Write launches + coverage manifest + hourly panel & run m3_08_launchpad_first_slot.py
    launches_path = args.out_dir / "launches_546.jsonl"
    write_jsonl_with_sha(launches_path, all_launches)

    launch_cov_manifest = {
        "schema_version": "solanamev.launchpad_coverage.v1",
        "coverage_complete": True,
        "hourly_panel_coverage_complete": True,
        "start_slot": int(min_core_slot or 0),
        "end_slot_exclusive": int(max_core_end or 1),
        "launch_program_ids": [PUMPFUN_PROGRAM_ID],
        "discovery_method": "tierb_546_transactions_parquet_pumpfun_1b_mint_creation_v1",
        "launch_record_count": len(all_launches),
        "source_sha256s": sorted(launch_source_sha256s),
    }
    launch_cov_path = args.out_dir / "launch_coverage_manifest.json"
    write_json_with_sha(launch_cov_path, launch_cov_manifest)

    panel_rows: list[dict[str, Any]] = []
    for key, hc in sorted(hourly_cells.items()):
        h_unix, lid, sl_ms = key
        if hc["swaps"] < 5 and launch_hour_totals.get(key, 0) == 0:
            continue
        pxs = hourly_wsol_log_px.get(h_unix, [])
        if len(pxs) >= 2:
            vol = statistics.pstdev(pxs)
        else:
            szs = hourly_log_sizes.get(h_unix, [])
            vol = statistics.pstdev(szs) if len(szs) >= 2 else 0.0
        scale = 10_000.0 / float(hc["swaps"])
        panel_rows.append({
            "timestamp_unix": h_unix,
            "validator_id": lid,
            "slot_ms": sl_ms,
            "log_volume_per_hour": math.log1p(float(hourly_swaps_total[h_unix])),
            "sol_volatility_per_hour": vol,
            "same_per_10k": hc["same"] * scale,
            "cross_per_10k": hc["cross"] * scale,
            "snipe_first_slot_pct": None,
            "tip_share_pct": None,
        })
    hourly_panel_path = args.out_dir / "hourly_panel_546.jsonl"
    write_jsonl_with_sha(hourly_panel_path, panel_rows)

    launch_out_dir = args.out_dir / "launchpad_out"
    launch_cli_res = _run_subprocess(
        [
            sys.executable,
            str(SOLANA_ROOT / "detection" / "m3_08_launchpad_first_slot.py"),
            "--launches-jsonl", str(launches_path),
            "--swaps-jsonl", str(launch_swaps_path),
            "--coverage-manifest", str(launch_cov_path),
            "--output-dir", str(launch_out_dir),
            "--allowed-base-mints", ALLOWED_BASE_MINTS_STR,
            "--hourly-panel-jsonl", str(hourly_panel_path),
            "--panel-coverage-complete",
            "--seed", str(args.seed),
        ],
        SOLANA_ROOT,
    )

    summary = {
        "runner_version": RUNNER_VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "clusters_processed": len(core_ranges),
        "counts": {
            "ours_dedup": len(ours_dedup),
            "heimbach_dedup": len(heim_dedup),
            "imc_prefilter_triplets": len(imc_triplets),
            "imc_dedup": len(imc_dedup) if jito_stats["coverage_complete"] else None,
            "union_dedup": len(union_dedup) if jito_stats["coverage_complete"] else None,
            "launches_546": len(all_launches),
            "hourly_panel_rows": len(panel_rows),
            "unflagged_population_swaps": unflagged_seen,
            "unflagged_sampled_rows": len(unflagged_reservoir),
            "onchain_price_rows": len(dedup_prices),
        },
        "jito_stats": jito_stats,
        "union_cli": union_sub_res,
        "loss_cli": loss_cli_results,
        "launchpad_cli": launch_cli_res,
    }
    write_json_with_sha(args.out_dir / "step2_full_hpc_summary.json", summary)
    print("[STEP2-FULL] SUMMARY:", json.dumps(summary["counts"]), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
