#!/usr/bin/env python3
"""M3-04 Solo Annotator — Fast, Conflict-Safe Local Web UI for labels_manual.csv.

Zero external dependencies (Python 3 standard library only).
Supports BOTH:
  - Pass 1: `labels_manual.csv` (writes `annotator_vi_label`, `annotator_vi_reason`)
  - Blind Pass 2: `labels_manual_pass2_blind.csv` (writes `annotator_vi_pass2_label`,
    `annotator_vi_pass2_reason`)

Safety guards against mislabeling & CSV corruption:
  1. Auto-detects Pass 1 vs Pass 2 columns from the CSV header (refuses unknown schemas).
  2. Verifies `sample_id` + `row_index` match on every save (HTTP 409 Conflict if mismatched).
  3. Validates label against VALID_LABELS (`positive`, `negative`, `ambiguous`, `insufficient_evidence`).
  4. Atomic save (`*.tmp` -> `os.replace`) with a one-time `.bak` backup on startup.
  5. 300 ms keyboard debounce on hotkeys (`1`/`2`/`3`/`4`) + Undo (`Z`) + Solscan 1-click links.

Usage:
  python solo_annotator_app.py --csv path/to/labels_manual.csv --port 8765
  python solo_annotator_app.py --demo   # creates a 5-row synthetic demo CSV and runs safety tests
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import os
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

VALID_LABELS = ("positive", "negative", "ambiguous", "insufficient_evidence")
DEFAULT_RPC_URL = os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")

KNOWN_MINTS: dict[str, str] = {
    "So11111111111111111111111111111111111111112": "WSOL",
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
}

KNOWN_PROGRAMS: dict[str, str] = {
    "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA": "Pump.fun AMM",
    "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P": "Pump.fun",
    "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8": "Raydium V4",
    "CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK": "Raydium CLMM",
    "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C": "Raydium CPMM",
    "whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc": "Orca Whirlpools",
    "LBUZKhRxPF3XUpBCjp4YzTKgLccjZhTSDM9YuVaPwxo": "Meteora DLMM",
    "Eo7WjKq67rjJQSZxS6z3YkapzY3eMj6Xy8X5EQVn5UaB": "Meteora Pools",
    "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4": "Jupiter v6",
    "6m2CDdhRgxpH4WjvdzxAYbGxwdGUz5MziiL5jek2kBma": "OKX DEX",
}

JITO_TIP_ACCOUNTS: set[str] = {
    "96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5",
    "HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe",
    "Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY",
    "ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49",
    "DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh",
    "ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt",
    "DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL",
    "3AVi9Tg9Uo68tJfuvoKvqKNWKkC5wPdSSdeBnizKZ6jT",
}


def _short_addr(addr: str) -> str:
    if not addr:
        return ""
    if addr in KNOWN_MINTS:
        return KNOWN_MINTS[addr]
    if len(addr) <= 12:
        return addr
    return f"{addr[:6]}...{addr[-5:]}"


def _fmt_num(val: float) -> str:
    av = abs(val)
    if av == 0:
        return "0"
    if av >= 1000:
        return f"{val:+,.2f}"
    if av >= 1:
        return f"{val:+,.4f}"
    return f"{val:+.6f}"


class OnChainEvidenceFetcher:
    """Zero-dependency Solana JSON-RPC fetcher with disk + memory cache."""

    def __init__(self, cache_path: Path, rpc_url: str = DEFAULT_RPC_URL) -> None:
        self.cache_path = cache_path
        self.rpc_url = rpc_url
        self._lock = threading.Lock()
        self._tx_cache: dict[str, dict[str, Any]] = {}
        self._load_cache()

    def _load_cache(self) -> None:
        if self.cache_path.exists():
            try:
                data = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._tx_cache = data
            except Exception:
                self._tx_cache = {}

    def _save_cache(self) -> None:
        try:
            tmp = self.cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._tx_cache, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.cache_path)
        except Exception:
            pass

    def _rpc_call(self, method: str, params: list[Any], timeout: int = 18) -> Any:
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(
                    self.rpc_url,
                    data=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "SolanaMEV-SoloAnnotator/1.0"},
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                if "error" in body and body["error"]:
                    raise RuntimeError(str(body["error"]))
                return body.get("result")
            except urllib.error.HTTPError as exc:
                last_err = exc
                if exc.code == 429 and attempt < 2:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                raise
            except Exception as exc:
                last_err = exc
                if attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise
        raise RuntimeError(str(last_err))

    @staticmethod
    def _parse_tx_summary(sig: str, tx: dict[str, Any] | None, base_mint: str, target_mint: str) -> dict[str, Any]:
        if tx is None:
            return {"sig": sig, "found": False, "error": "Transaction not found on RPC"}

        meta = tx.get("meta") or {}
        msg = (tx.get("transaction") or {}).get("message") or {}
        keys_raw = msg.get("accountKeys") or []
        account_keys: list[str] = []
        signers: list[str] = []
        for k in keys_raw:
            if isinstance(k, dict):
                pk = str(k.get("pubkey", ""))
                account_keys.append(pk)
                if k.get("signer"):
                    signers.append(pk)
            else:
                account_keys.append(str(k))
        if not signers and account_keys:
            signers = [account_keys[0]]

        # Loaded addresses for v0 transactions
        loaded = meta.get("loadedAddresses") or {}
        all_accounts = account_keys + list(loaded.get("writable") or []) + list(loaded.get("readonly") or [])

        programs: list[str] = []
        for acc in all_accounts:
            if acc in KNOWN_PROGRAMS and KNOWN_PROGRAMS[acc] not in programs:
                programs.append(KNOWN_PROGRAMS[acc])
        has_jito_tip = any(acc in JITO_TIP_ACCOUNTS for acc in all_accounts)
        if has_jito_tip:
            programs.append("Jito Tip")

        # Token balance deltas by owner & mint
        signer_set = set(signers)
        pre_map: dict[tuple[str, str], float] = {}
        post_map: dict[tuple[str, str], float] = {}
        for tb in meta.get("preTokenBalances") or []:
            owner = str(tb.get("owner") or "")
            mint = str(tb.get("mint") or "")
            amt = float((tb.get("uiTokenAmount") or {}).get("uiAmount") or 0.0)
            pre_map[(owner, mint)] = pre_map.get((owner, mint), 0.0) + amt
        for tb in meta.get("postTokenBalances") or []:
            owner = str(tb.get("owner") or "")
            mint = str(tb.get("mint") or "")
            amt = float((tb.get("uiTokenAmount") or {}).get("uiAmount") or 0.0)
            post_map[(owner, mint)] = post_map.get((owner, mint), 0.0) + amt

        signer_deltas: dict[str, float] = {}
        for owner, mint in set(pre_map.keys()) | set(post_map.keys()):
            if owner in signer_set:
                delta = post_map.get((owner, mint), 0.0) - pre_map.get((owner, mint), 0.0)
                if abs(delta) > 1e-12:
                    signer_deltas[mint] = signer_deltas.get(mint, 0.0) + delta

        # Native SOL change for primary signer (excluding tiny fee if WSOL not used)
        pre_sol = meta.get("preBalances") or []
        post_sol = meta.get("postBalances") or []
        sol_delta = 0.0
        if pre_sol and post_sol:
            sol_delta = (post_sol[0] - pre_sol[0]) / 1e9

        wsol_mint = "So11111111111111111111111111111111111111112"
        # If base_mint or target_mint is WSOL and signer has no WSOL token delta, fall back to native SOL delta
        if base_mint == wsol_mint and wsol_mint not in signer_deltas and abs(sol_delta) > 0.0001:
            signer_deltas[wsol_mint] = sol_delta
        if target_mint == wsol_mint and wsol_mint not in signer_deltas and abs(sol_delta) > 0.0001:
            signer_deltas[wsol_mint] = sol_delta

        # Fallback for PDA / bot-owned token accounts when fee-payer has no direct token delta
        if not signer_deltas and (base_mint or target_mint):
            pda_deltas: dict[str, float] = {}
            for (owner, mint) in set(pre_map.keys()) | set(post_map.keys()):
                if mint in (base_mint, target_mint):
                    d = post_map.get((owner, mint), 0.0) - pre_map.get((owner, mint), 0.0)
                    if abs(d) > 1e-12:
                        # Keep the largest magnitude owner delta (pool vs trader are opposite signs)
                        if abs(d) > abs(pda_deltas.get(mint, 0.0)):
                            pda_deltas[mint] = -d  # opposite of pool = trader/bot flow
            if pda_deltas:
                signer_deltas = pda_deltas

        base_delta = signer_deltas.get(base_mint, 0.0) if base_mint else 0.0
        target_delta = signer_deltas.get(target_mint, 0.0) if target_mint else 0.0

        # Determine objective swap direction on (base_mint, target_mint)
        direction = "OTHER"
        if base_delta < -1e-12 and target_delta > 1e-12:
            direction = "BASE_TO_TARGET"
        elif base_delta > 1e-12 and target_delta < -1e-12:
            direction = "TARGET_TO_BASE"
        elif target_delta > 1e-12:
            direction = "BUY_TARGET"
        elif target_delta < -1e-12:
            direction = "SELL_TARGET"

        # Human-readable swap summary from signer's net token changes
        outs = [(m, d) for m, d in signer_deltas.items() if d < -1e-12]
        ins = [(m, d) for m, d in signer_deltas.items() if d > 1e-12]
        if outs and ins:
            out_str = ", ".join(f"{abs(d):,.6g} {_short_addr(m)}" for m, d in outs[:2])
            in_str = ", ".join(f"{d:,.6g} {_short_addr(m)}" for m, d in ins[:2])
            swap_summary = f"{out_str} → {in_str}"
        elif signer_deltas:
            swap_summary = ", ".join(f"{_fmt_num(d)} {_short_addr(m)}" for m, d in list(signer_deltas.items())[:3])
        else:
            swap_summary = f"SOL Δ={_fmt_num(sol_delta)} (no signer token delta)"

        return {
            "sig": sig,
            "found": True,
            "slot": tx.get("slot"),
            "status": "FAILED" if meta.get("err") is not None else "SUCCESS",
            "fee_sol": round((meta.get("fee") or 0) / 1e9, 7),
            "signers": signers,
            "primary_signer": signers[0] if signers else "",
            "programs": programs,
            "has_jito_tip": has_jito_tip,
            "base_delta": base_delta,
            "target_delta": target_delta,
            "direction": direction,
            "swap_summary": swap_summary,
        }

    def fetch_tx(self, sig: str, base_mint: str, target_mint: str) -> dict[str, Any]:
        if not sig:
            return {}
        cache_key = f"{sig}|{base_mint}|{target_mint}"
        with self._lock:
            if cache_key in self._tx_cache:
                return self._tx_cache[cache_key]
        try:
            raw = self._rpc_call(
                "getTransaction",
                [sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}],
            )
            parsed = self._parse_tx_summary(sig, raw, base_mint, target_mint)
        except Exception as exc:
            parsed = {"sig": sig, "found": False, "error": f"RPC error: {exc}"}
        if parsed.get("found"):
            with self._lock:
                self._tx_cache[cache_key] = parsed
                self._save_cache()
        return parsed

    def get_sample_evidence(self, row: dict[str, str]) -> dict[str, Any]:
        base_mint = row.get("base_mint", "")
        target_mint = row.get("target_mint", "")
        sigs = {
            "frontrun": row.get("frontrun_sig", "").strip(),
            "victim": row.get("victim_sig", "").strip(),
            "backrun": row.get("backrun_sig", "").strip(),
        }
        results: dict[str, Any] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            futs = {
                role: ex.submit(self.fetch_tx, sig, base_mint, target_mint)
                for role, sig in sigs.items()
                if sig
            }
            for role, fut in futs.items():
                results[role] = fut.result()

        # Objective factual checks (no auto-labeling)
        fr = results.get("frontrun") or {}
        vi = results.get("victim") or {}
        br = results.get("backrun") or {}
        checks: dict[str, Any] = {"mode": "three_tx" if (fr and br) else "single_tx_unflagged"}

        if fr.get("found") and br.get("found"):
            fr_signers = set(fr.get("signers") or [])
            br_signers = set(br.get("signers") or [])
            vi_signers = set(vi.get("signers") or [])
            checks["same_attacker_signer"] = bool(fr_signers & br_signers)
            checks["victim_distinct_signer"] = not bool((fr_signers | br_signers) & vi_signers) if vi.get("found") else None
            checks["front_same_dir_victim"] = (
                fr.get("direction") == vi.get("direction")
                and fr.get("direction") in ("BASE_TO_TARGET", "TARGET_TO_BASE")
            ) if vi.get("found") else None
            checks["back_opposite_front"] = (
                (fr.get("direction") == "BASE_TO_TARGET" and br.get("direction") == "TARGET_TO_BASE")
                or (fr.get("direction") == "TARGET_TO_BASE" and br.get("direction") == "BASE_TO_TARGET")
            )
            if fr.get("slot") is not None and vi.get("slot") is not None and br.get("slot") is not None:
                checks["delta_slot_fv"] = int(vi["slot"]) - int(fr["slot"])
                checks["delta_slot_vb"] = int(br["slot"]) - int(vi["slot"])
            f_tgt = abs(float(fr.get("target_delta") or 0.0))
            b_tgt = abs(float(br.get("target_delta") or 0.0))
            if f_tgt > 1e-12 and b_tgt > 1e-12:
                checks["close_ratio_pct"] = round(100.0 * b_tgt / f_tgt, 2)
        return {
            "sample_id": row.get("sample_id", ""),
            "base_label": _short_addr(base_mint),
            "target_label": _short_addr(target_mint),
            "txs": results,
            "checks": checks,
        }

    def get_slot_neighbors(self, row: dict[str, str]) -> dict[str, Any]:
        """On-demand check of same-mint swaps in the victim's exact slot (useful for unflagged_negative_pool)."""
        slot_str = (row.get("slot") or "").strip()
        victim_sig = (row.get("victim_sig") or "").strip()
        target_mint = (row.get("target_mint") or "").strip()
        base_mint = (row.get("base_mint") or "").strip()
        if not slot_str.isdigit():
            return {"error": "Invalid slot"}
        slot = int(slot_str)
        try:
            blk = self._rpc_call(
                "getBlock",
                [slot, {"encoding": "jsonParsed", "transactionDetails": "full", "rewards": False, "maxSupportedTransactionVersion": 1}],
                timeout=25,
            )
        except Exception as exc:
            return {"error": f"RPC getBlock({slot}) error: {exc}"}
        if not blk:
            return {"error": f"Block {slot} not returned by RPC"}

        txs = blk.get("transactions") or []
        victim_idx = -1
        matches: list[dict[str, Any]] = []
        watch_mints = {m for m in (base_mint, target_mint) if m}
        non_major = [m for m in (base_mint, target_mint) if m and m not in KNOWN_MINTS]
        key_mint = non_major[0] if non_major else target_mint

        for idx, entry in enumerate(txs):
            sigs = ((entry.get("transaction") or {}).get("signatures") or [])
            sig = sigs[0] if sigs else ""
            if sig == victim_sig:
                victim_idx = idx
            meta = entry.get("meta") or {}
            if meta.get("err") is not None and sig != victim_sig:
                continue
            mints_in_tx = {
                str(tb.get("mint") or "")
                for tb in (meta.get("preTokenBalances") or []) + (meta.get("postTokenBalances") or [])
            }
            if sig == victim_sig or (key_mint and key_mint in mints_in_tx):
                parsed = self._parse_tx_summary(sig, {"slot": slot, "meta": meta, "transaction": entry.get("transaction")}, base_mint, target_mint)
                parsed["tx_index"] = idx
                parsed["is_victim"] = (sig == victim_sig)
                matches.append(parsed)

        # Keep victim and up to 5 neighbors before/after it in tx_index order
        if victim_idx >= 0 and len(matches) > 12:
            v_pos = next((i for i, m in enumerate(matches) if m["is_victim"]), 0)
            matches = matches[max(0, v_pos - 5) : v_pos + 6]

        return {
            "slot": slot,
            "total_txs_in_block": len(txs),
            "victim_tx_index": victim_idx,
            "key_mint": _short_addr(key_mint),
            "neighbors": matches,
        }


class CsvAnnotationStore:
    """Thread-safe, atomic CSV store with row-ID conflict verification."""

    def __init__(self, csv_path: Path) -> None:
        self.csv_path = csv_path.resolve()
        if not self.csv_path.exists():
            raise FileNotFoundError(f"CSV not found: {self.csv_path}")
        self._lock = threading.Lock()
        self.fieldnames: list[str] = []
        self.rows: list[dict[str, str]] = []
        self.mode: str = ""
        self.label_col: str = ""
        self.reason_col: str = ""
        self._load()
        # One-time safety backup before any edits
        bak = self.csv_path.with_suffix(self.csv_path.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(self.csv_path, bak)

    def _load(self) -> None:
        with self.csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                raise ValueError("CSV has no header row")
            self.fieldnames = list(reader.fieldnames)
            self.rows = [dict(r) for r in reader]

        if "sample_id" not in self.fieldnames:
            raise ValueError("CSV missing required 'sample_id' column")

        if "annotator_vi_pass2_label" in self.fieldnames:
            self.mode = "pass2_blind"
            self.label_col = "annotator_vi_pass2_label"
            self.reason_col = "annotator_vi_pass2_reason"
        elif "annotator_vi_label" in self.fieldnames:
            self.mode = "pass1"
            self.label_col = "annotator_vi_label"
            self.reason_col = "annotator_vi_reason"
        else:
            raise ValueError(
                "Unrecognized CSV schema: expected 'annotator_vi_label' or 'annotator_vi_pass2_label'"
            )

        # Ensure unique sample_ids
        ids = [r["sample_id"] for r in self.rows]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate sample_id detected in CSV; aborting to prevent mislabeling")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            labeled = sum(1 for r in self.rows if (r.get(self.label_col) or "").strip() in VALID_LABELS)
            counts = {lbl: 0 for lbl in VALID_LABELS}
            for r in self.rows:
                val = (r.get(self.label_col) or "").strip()
                if val in counts:
                    counts[val] += 1
            return {
                "csv_name": self.csv_path.name,
                "mode": self.mode,
                "label_col": self.label_col,
                "reason_col": self.reason_col,
                "total": len(self.rows),
                "labeled": labeled,
                "counts": counts,
                "rows": [
                    {
                        "row_index": i,
                        "sample_id": r.get("sample_id", ""),
                        "epoch": r.get("epoch", ""),
                        "slot": r.get("slot", ""),
                        "frontrun_sig": r.get("frontrun_sig", ""),
                        "victim_sig": r.get("victim_sig", ""),
                        "backrun_sig": r.get("backrun_sig", ""),
                        "pool": r.get("pool", ""),
                        "base_mint": r.get("base_mint", ""),
                        "target_mint": r.get("target_mint", ""),
                        "stratum": r.get("stratum", ""),
                        "detector_flag": "" if self.mode == "pass2_blind" else r.get("detector_flag", ""),
                        "label": (r.get(self.label_col) or "").strip(),
                        "reason": (r.get(self.reason_col) or "").strip(),
                    }
                    for i, r in enumerate(self.rows)
                ],
            }

    def update_row(
        self,
        *,
        row_index: int,
        sample_id: str,
        label: str,
        reason: str,
    ) -> dict[str, Any]:
        clean_label = label.strip()
        if clean_label != "" and clean_label not in VALID_LABELS:
            raise ValueError(f"Invalid label {clean_label!r}; allowed={VALID_LABELS} or empty (undo)")

        with self._lock:
            if not (0 <= row_index < len(self.rows)):
                raise IndexError(f"row_index {row_index} out of range")
            row = self.rows[row_index]
            if row.get("sample_id") != sample_id:
                raise RuntimeError(
                    f"CONFLICT: row {row_index} has sample_id={row.get('sample_id')!r}, "
                    f"but request sent {sample_id!r}"
                )
            prev_label = (row.get(self.label_col) or "").strip()
            row[self.label_col] = clean_label
            if self.reason_col in self.fieldnames:
                row[self.reason_col] = reason.strip()
            self._atomic_write()
            return {
                "ok": True,
                "row_index": row_index,
                "sample_id": sample_id,
                "prev_label": prev_label,
                "new_label": clean_label,
                "reason": reason.strip(),
            }

    def _atomic_write(self) -> None:
        tmp_path = self.csv_path.with_suffix(self.csv_path.suffix + ".tmp")
        with tmp_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=self.fieldnames)
            writer.writeheader()
            for r in self.rows:
                writer.writerow(r)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, self.csv_path)


HTML_UI = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<title>SolanaMEV M3-04 — Annotator</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:20px; }
  .wrap { max-width: 960px; margin: 0 auto; }
  .bar { display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:14px; }
  .badge { background:#1e293b; border:1px solid #334155; padding:6px 12px; border-radius:8px; font-size:13px; }
  .badge.blind { background:#4c1d95; border-color:#7c3aed; }
  .card { background:#1e293b; border:1px solid #334155; border-radius:12px; padding:18px; margin-bottom:14px; }
  .grid { display:grid; grid-template-columns: 160px 1fr; gap:8px 12px; font-size:14px; }
  .lbl { color:#94a3b8; font-weight:600; }
  a { color:#38bdf8; text-decoration:none; word-break:break-all; }
  a:hover { text-decoration:underline; }
  .btns { display:grid; grid-template-columns: repeat(4, 1fr); gap:10px; margin:14px 0; }
  button { padding:12px 10px; border:none; border-radius:8px; font-weight:700; cursor:pointer; font-size:14px; color:#fff; }
  .b-pos { background:#16a34a; } .b-neg { background:#dc2626; } .b-amb { background:#d97706; } .b-ins { background:#475569; }
  .b-nav { background:#334155; padding:8px 14px; font-weight:600; }
  button:hover { filter:brightness(1.1); }
  input[type=text] { width:100%; box-sizing:border-box; padding:10px; border-radius:8px; border:1px solid #475569; background:#0f172a; color:#f8fafc; font-size:14px; }
  .status { font-size:13px; color:#34d399; min-height:20px; margin-top:6px; }
  .warn { background:#78350f; border:1px solid #f59e0b; padding:8px 12px; border-radius:8px; margin-bottom:10px; font-size:13px; display:none; }
  code { background:#0f172a; padding:2px 6px; border-radius:4px; }
  .ev-table { width:100%; border-collapse:collapse; font-size:13px; margin-top:8px; }
  .ev-table th, .ev-table td { border-bottom:1px solid #334155; padding:8px 6px; text-align:left; vertical-align:top; }
  .ev-table th { color:#94a3b8; font-weight:600; }
  .pill { display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; font-weight:700; margin-right:6px; margin-bottom:4px; }
  .p-ok { background:#14532d; color:#86efac; border:1px solid #22c55e; }
  .p-no { background:#7f1d1d; color:#fca5a5; border:1px solid #ef4444; }
  .p-neu { background:#1e293b; color:#cbd5e1; border:1px solid #475569; }
  .ev-head { display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }
</style>
</head>
<body>
<div class="wrap">
  <div class="bar">
    <h2 style="margin:0">SolanaMEV M3-04 — Annotator</h2>
    <div id="modeBadge" class="badge">Loading...</div>
    <div id="progBadge" class="badge">0 / 0</div>
  </div>
  <div class="bar">
    <div>
      <button class="b-nav" onclick="step(-1)">← Trước (A)</button>
      <button class="b-nav" onclick="step(1)">Sau (D) →</button>
      <button class="b-nav" onclick="jumpNextUnlabeled()">Chưa gán kế tiếp (N)</button>
      <button class="b-nav" onclick="openAllSolscan()" style="background:#0284c7;">Mở cả 3 Tx Solscan (O)</button>
      <button class="b-nav" onclick="undoCurrent()">Xóa nhãn (Z)</button>
      <select id="filterSel" onchange="applyFilter()" style="padding:8px 10px; border-radius:8px; background:#1e293b; color:#e2e8f0; border:1px solid #475569; font-size:13px;">
        <option value="all">Lọc: Tất cả</option>
        <option value="unlabeled">Chưa gán</option>
        <option value="positive">Positive</option>
        <option value="negative">Negative</option>
        <option value="ambiguous">Ambiguous</option>
        <option value="insufficient_evidence">Insufficient</option>
      </select>
    </div>
    <div id="counts" style="font-size:13px; color:#94a3b8;"></div>
  </div>
  <div id="overwriteWarn" class="warn"></div>
  <div class="card">
    <div class="grid" id="metaGrid"></div>
  </div>
  <div class="card" id="evidenceCard">
    <div class="ev-head">
      <div style="font-weight:700; font-size:14px;">⚡ Bằng chứng On-Chain trực tiếp (Solana RPC — khách quan)</div>
      <div>
        <button class="b-nav" id="btnSlotCtx" onclick="loadSlotContext()" style="background:#0f766e; display:none; font-size:12px; padding:6px 10px;">Quét Tx cùng token trong Block (B)</button>
        <button class="b-nav" onclick="loadEvidence(true)" style="font-size:12px; padding:6px 10px;">Tải lại RPC (R)</button>
      </div>
    </div>
    <div id="evBody" style="margin-top:8px; font-size:13px; color:#94a3b8;">Đang tải dữ liệu on-chain...</div>
    <div id="slotCtxBody" style="margin-top:10px;"></div>
  </div>
  <div class="card">
    <div style="margin-bottom:8px; font-size:13px; color:#94a3b8;">Ghi chú lý do (tùy chọn — gõ xong bấm nút nhãn bên dưới, hoặc bấm Esc để thoát ô nhập rồi nhấn phím 1/2/3/4):</div>
    <input type="text" id="reasonInput" placeholder="VD: Rõ Front-Victim-Back cùng pool, cùng attacker..." />
    <div class="btns">
      <button class="b-pos" onclick="saveLabel('positive')">[1] POSITIVE (Sandwich)</button>
      <button class="b-neg" onclick="saveLabel('negative')">[2] NEGATIVE (Không phải)</button>
      <button class="b-amb" onclick="saveLabel('ambiguous')">[3] AMBIGUOUS (Mơ hồ)</button>
      <button class="b-ins" onclick="saveLabel('insufficient_evidence')">[4] INSUFFICIENT</button>
    </div>
    <div id="statusMsg" class="status"></div>
  </div>
</div>
<script>
let STATE = null, VIEW = [], IDX = 0, LAST_KEY_TS = 0, EV_CACHE = {};
function solTx(sig){ return sig ? `<a target="_blank" href="https://solscan.io/tx/${sig}">${sig} ↗</a>` : '<span style="color:#64748b">(trống)</span>'; }
function solAcc(acc){ return acc ? `<a target="_blank" href="https://solscan.io/account/${acc}">${acc} ↗</a>` : '<span style="color:#64748b">(trống)</span>'; }
function solBlk(slot){ return slot ? `<a target="_blank" href="https://solscan.io/block/${slot}">${slot} ↗</a>` : ''; }
function shortPk(pk){ if(!pk) return '—'; return pk.length > 14 ? pk.slice(0,6)+'…'+pk.slice(-5) : pk; }
function dirBadge(d, baseLbl, tgtLbl){
  if(d === 'BASE_TO_TARGET') return `<span class="pill p-ok">${baseLbl} → ${tgtLbl}</span>`;
  if(d === 'TARGET_TO_BASE') return `<span class="pill p-no">${tgtLbl} → ${baseLbl}</span>`;
  return `<span class="pill p-neu">${d || 'OTHER'}</span>`;
}
function ynPill(label, val){
  if(val === true) return `<span class="pill p-ok">✓ ${label}: CÓ</span>`;
  if(val === false) return `<span class="pill p-no">✗ ${label}: KHÔNG</span>`;
  return `<span class="pill p-neu">• ${label}: N/A</span>`;
}
async function loadEvidence(force=false){
  if(!VIEW.length) return;
  const row = VIEW[IDX];
  const sid = row.sample_id;
  document.getElementById('slotCtxBody').innerHTML = '';
  document.getElementById('btnSlotCtx').style.display = (!row.frontrun_sig && !row.backrun_sig && row.victim_sig) ? 'inline-block' : 'none';
  if(!force && EV_CACHE[sid]){
    renderEvidence(EV_CACHE[sid]);
    prefetchNext();
    return;
  }
  document.getElementById('evBody').innerHTML = '<span style="color:#38bdf8">⏳ Đang tải thông tin Signer & Swap từ Solana RPC...</span>';
  try {
    const r = await fetch(`/api/evidence?sample_id=${encodeURIComponent(sid)}`);
    const data = await r.json();
    if(VIEW[IDX] && VIEW[IDX].sample_id === sid){
      EV_CACHE[sid] = data;
      renderEvidence(data);
      prefetchNext();
    }
  } catch(err){
    document.getElementById('evBody').innerHTML = `<span style="color:#f87171">Lỗi tải RPC: ${err}. Bạn vẫn có thể bấm O mở Solscan.</span>`;
  }
}
function prefetchNext(){
  for(let k = 1; k <= 2; k++){
    const nxt = VIEW[IDX + k];
    if(nxt && !EV_CACHE[nxt.sample_id]){
      fetch(`/api/evidence?sample_id=${encodeURIComponent(nxt.sample_id)}`)
        .then(r => r.json()).then(d => { EV_CACHE[nxt.sample_id] = d; }).catch(()=>{});
    }
  }
}
function renderEvidence(ev){
  if(!ev || ev.error){
    document.getElementById('evBody').innerHTML = `<span style="color:#f87171">${(ev && ev.error) || 'Không có dữ liệu'}</span>`;
    return;
  }
  const c = ev.checks || {};
  let badges = '';
  if(c.mode === 'three_tx'){
    badges = `
      <div style="margin-bottom:8px;">
        ${ynPill('Front & Back trùng Signer', c.same_attacker_signer)}
        ${ynPill('Front cùng chiều Victim', c.front_same_dir_victim)}
        ${ynPill('Back đảo chiều Front', c.back_opposite_front)}
        ${c.delta_slot_fv !== undefined ? `<span class="pill p-neu">Δslot F→V: ${c.delta_slot_fv}, V→B: ${c.delta_slot_vb}</span>` : ''}
        ${c.close_ratio_pct !== undefined ? `<span class="pill p-neu">Tỷ lệ Back/Front: ${c.close_ratio_pct}%</span>` : ''}
      </div>`;
  } else {
    badges = `<div style="margin-bottom:8px;"><span class="pill p-neu">Nhóm unflagged (chỉ có 1 Victim Tx) — Bấm nút "Quét Tx cùng token trong Block (B)" để kiểm tra xem có bị sandwich bỏ sót không.</span></div>`;
  }
  const roles = [['frontrun','1. Frontrun'], ['victim','2. Victim'], ['backrun','3. Backrun']];
  let rowsHtml = '';
  for(const [k, title] of roles){
    const tx = (ev.txs || {})[k];
    if(!tx || !tx.sig) continue;
    if(!tx.found){
      rowsHtml += `<tr><td><b>${title}</b></td><td colspan="5" style="color:#f87171">${tx.error || 'Not found'}</td></tr>`;
      continue;
    }
    const progs = (tx.programs || []).join(', ') || '—';
    rowsHtml += `<tr>
      <td><b>${title}</b><br/><small style="color:${tx.status==='SUCCESS'?'#4ade80':'#f87171'}">${tx.status}</small></td>
      <td><code>${tx.slot}</code></td>
      <td title="${(tx.signers||[]).join(', ')}"><a target="_blank" href="https://solscan.io/account/${tx.primary_signer}">${shortPk(tx.primary_signer)}</a></td>
      <td>${dirBadge(tx.direction, ev.base_label, ev.target_label)}</td>
      <td><b>${tx.swap_summary}</b></td>
      <td><small>${progs}</small></td>
    </tr>`;
  }
  document.getElementById('evBody').innerHTML = `${badges}
    <table class="ev-table">
      <thead><tr><th>Vai trò</th><th>Slot</th><th>Signer</th><th>Chiều</th><th>Tóm tắt Swap (Signer)</th><th>DEX / Tags</th></tr></thead>
      <tbody>${rowsHtml || '<tr><td colspan="6">Không có giao dịch</td></tr>'}</tbody>
    </table>`;
}
async function loadSlotContext(){
  if(!VIEW.length) return;
  const row = VIEW[IDX];
  const el = document.getElementById('slotCtxBody');
  el.innerHTML = '<span style="color:#38bdf8">⏳ Đang quét toàn bộ Block ' + row.slot + ' qua Solana RPC (mất ~2-3 giây)...</span>';
  try {
    const r = await fetch(`/api/slot_context?sample_id=${encodeURIComponent(row.sample_id)}`);
    const d = await r.json();
    if(d.error){ el.innerHTML = `<span style="color:#f87171">${d.error}</span>`; return; }
    let trs = '';
    for(const m of (d.neighbors || [])){
      const hl = m.is_victim ? 'background:#1e3a5f;' : '';
      trs += `<tr style="${hl}">
        <td>#${m.tx_index}${m.is_victim ? ' <b>(VICTIM)</b>' : ''}</td>
        <td><a target="_blank" href="https://solscan.io/tx/${m.sig}">${shortPk(m.sig)} ↗</a></td>
        <td>${shortPk(m.primary_signer)}</td>
        <td>${m.direction}</td>
        <td>${m.swap_summary}</td>
      </tr>`;
    }
    el.innerHTML = `<div style="font-size:12px; color:#cbd5e1; margin-bottom:4px;">Block <code>${d.slot}</code> (${d.total_txs_in_block} tx) — Các tx chạm token <code>${d.key_mint}</code> quanh Victim (#${d.victim_tx_index}):</div>
      <table class="ev-table"><thead><tr><th>Tx#</th><th>Signature</th><th>Signer</th><th>Chiều</th><th>Swap</th></tr></thead><tbody>${trs}</tbody></table>`;
  } catch(err){
    el.innerHTML = `<span style="color:#f87171">Lỗi quét block: ${err}</span>`;
  }
}
function applyFilter(keepSampleId=null){
  if(!STATE) return;
  const f = document.getElementById('filterSel').value;
  VIEW = STATE.rows.filter(r => f === 'all' ? true : (f === 'unlabeled' ? !r.label : r.label === f));
  if(keepSampleId){
    const pos = VIEW.findIndex(r => r.sample_id === keepSampleId);
    IDX = pos >= 0 ? pos : 0;
  } else {
    IDX = 0;
  }
  render();
}
function openAllSolscan(){
  if(!VIEW.length) return;
  const row = VIEW[IDX];
  [row.frontrun_sig, row.victim_sig, row.backrun_sig].filter(Boolean).forEach(sig => {
    window.open(`https://solscan.io/tx/${sig}`, '_blank', 'noopener');
  });
}
async function loadState(){
  const r = await fetch('/api/state');
  STATE = await r.json();
  const mb = document.getElementById('modeBadge');
  mb.textContent = `${STATE.csv_name} · ${STATE.mode === 'pass2_blind' ? 'BLIND PASS 2 (Intra-rater κ)' : 'PASS 1'}`;
  mb.className = 'badge' + (STATE.mode === 'pass2_blind' ? ' blind' : '');
  VIEW = STATE.rows.slice();
  jumpNextUnlabeled(true);
}
function render(){
  if(!STATE) return;
  document.getElementById('counts').textContent = `Pos: ${STATE.counts.positive} | Neg: ${STATE.counts.negative} | Amb: ${STATE.counts.ambiguous} | Insuf: ${STATE.counts.insufficient_evidence}`;
  if(!VIEW.length){
    document.getElementById('progBadge').textContent = `Đã gán: ${STATE.labeled} / ${STATE.total} (Bộ lọc: 0 mẫu)`;
    document.getElementById('overwriteWarn').style.display = 'none';
    document.getElementById('metaGrid').innerHTML = '<div class="lbl">Thông báo</div><div>Không có mẫu nào khớp bộ lọc hiện tại.</div>';
    return;
  }
  IDX = Math.max(0, Math.min(VIEW.length - 1, IDX));
  const row = VIEW[IDX];
  document.getElementById('progBadge').textContent = `Đã gán: ${STATE.labeled} / ${STATE.total} (Xem ${IDX+1}/${VIEW.length})`;
  const warn = document.getElementById('overwriteWarn');
  if(row.label){
    warn.style.display = 'block';
    warn.innerHTML = `⚠️ Mẫu <b>${row.sample_id}</b> đã được gán nhãn: <code>${row.label}</code>. Bấm phím mới sẽ cập nhật đè nhãn này.`;
  } else { warn.style.display = 'none'; }
  document.getElementById('reasonInput').value = row.reason || '';
  const g = document.getElementById('metaGrid');
  g.innerHTML = `
    <div class="lbl">Sample ID</div><div><b>${row.sample_id}</b> · Epoch <code>${row.epoch}</code> · Slot ${solBlk(row.slot)}</div>
    <div class="lbl">Stratum / Flag</div><div><code>${row.stratum || 'blind'}</code> ${row.detector_flag ? '· ' + row.detector_flag : '(ẩn để tránh bias)'}</div>
    <div class="lbl">Frontrun Tx</div><div>${solTx(row.frontrun_sig)}</div>
    <div class="lbl">Victim Tx</div><div>${solTx(row.victim_sig)}</div>
    <div class="lbl">Backrun Tx</div><div>${solTx(row.backrun_sig)}</div>
    <div class="lbl">Pool / Mints</div><div>${solAcc(row.pool)}<br/><small>Base: ${row.base_mint} → Target: ${row.target_mint}</small></div>
  `;
  loadEvidence(false);
}
async function saveLabel(label){
  if(!VIEW.length) return;
  const now = Date.now();
  if(now - LAST_KEY_TS < 300) return; // 300ms anti-double-tap guard
  LAST_KEY_TS = now;
  const row = VIEW[IDX];
  const reason = document.getElementById('reasonInput').value;
  const res = await fetch('/api/save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({row_index: row.row_index, sample_id: row.sample_id, label, reason})
  });
  const data = await res.json();
  if(!res.ok){
    document.getElementById('statusMsg').style.color = '#f87171';
    document.getElementById('statusMsg').textContent = 'LỖI LƯU: ' + (data.error || res.statusText);
    return;
  }
  const prev = row.label;
  if(prev && STATE.counts[prev] !== undefined) STATE.counts[prev]--;
  if(label && STATE.counts[label] !== undefined) STATE.counts[label]++;
  if(!prev && label) STATE.labeled++;
  if(prev && !label) STATE.labeled--;
  row.label = label; row.reason = reason;
  document.getElementById('statusMsg').style.color = '#34d399';
  document.getElementById('statusMsg').textContent = `✓ Đã lưu nguyên tử ${row.sample_id} = "${label || '(trống)'}"`;
  const f = document.getElementById('filterSel').value;
  if(f !== 'all'){
    applyFilter();
  } else {
    if(label && IDX < VIEW.length - 1){ IDX++; }
    render();
  }
}
function undoCurrent(){ saveLabel(''); }
function step(d){ IDX = Math.max(0, Math.min(VIEW.length - 1, IDX + d)); render(); }
function jumpNextUnlabeled(fromStart=false){
  if(!VIEW.length){ render(); return; }
  const start = fromStart ? 0 : IDX + 1;
  for(let i = start; i < VIEW.length; i++){ if(!VIEW[i].label){ IDX = i; render(); return; } }
  for(let i = 0; i < start; i++){ if(!VIEW[i].label){ IDX = i; render(); return; } }
  render();
}
document.addEventListener('keydown', (e)=>{
  if(document.activeElement.tagName === 'INPUT'){
    if(e.key === 'Escape') document.activeElement.blur();
    return;
  }
  if(e.key === '1') saveLabel('positive');
  else if(e.key === '2') saveLabel('negative');
  else if(e.key === '3') saveLabel('ambiguous');
  else if(e.key === '4') saveLabel('insufficient_evidence');
  else if(e.key === 'o' || e.key === 'O') openAllSolscan();
  else if(e.key === 'r' || e.key === 'R') loadEvidence(true);
  else if(e.key === 'b' || e.key === 'B') loadSlotContext();
  else if(e.key === 'a' || e.key === 'ArrowLeft') step(-1);
  else if(e.key === 'd' || e.key === 'ArrowRight') step(1);
  else if(e.key === 'n' || e.key === 'N') jumpNextUnlabeled();
  else if(e.key === 'z' || e.key === 'Z') undoCurrent();
});
loadState();
</script>
</body>
</html>
"""


def make_handler(store: CsvAnnotationStore, fetcher: OnChainEvidenceFetcher | None = None) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)
            if path in ("/", "/index.html"):
                raw = HTML_UI.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            elif path == "/api/state":
                self._send_json(HTTPStatus.OK, store.snapshot())
            elif path == "/api/evidence":
                sid = (qs.get("sample_id") or [""])[0]
                row = next((r for r in store.rows if r.get("sample_id") == sid), None)
                if not row or fetcher is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Sample {sid!r} not found"})
                    return
                self._send_json(HTTPStatus.OK, fetcher.get_sample_evidence(row))
            elif path == "/api/slot_context":
                sid = (qs.get("sample_id") or [""])[0]
                row = next((r for r in store.rows if r.get("sample_id") == sid), None)
                if not row or fetcher is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Sample {sid!r} not found"})
                    return
                self._send_json(HTTPStatus.OK, fetcher.get_slot_neighbors(row))
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:
            if self.path != "/api/save":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            try:
                res = store.update_row(
                    row_index=int(body["row_index"]),
                    sample_id=str(body["sample_id"]),
                    label=str(body.get("label", "")),
                    reason=str(body.get("reason", "")),
                )
                self._send_json(HTTPStatus.OK, res)
            except RuntimeError as exc:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
            except (ValueError, IndexError, KeyError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return Handler


def run_demo_safety_tests() -> dict[str, Any]:
    """Create a 5-row synthetic Pass-1 + Pass-2 demo and verify zero conflicts / zero mislabeling."""
    from m3_04_annotation import build_stratified_sample, write_blind_recheck_csv, write_labels_csv

    tmp_dir = Path(tempfile.mkdtemp(prefix="solmev_annotator_demo_"))
    pools = {
        "flagged_m3_01": [
            {"epoch": 1064, "slot": 459653010 + i, "frontrun_sig": f"FR_SIG_{i}", "victim_sig": f"VIC_SIG_{i}",
             "backrun_sig": f"BR_SIG_{i}", "pool": "POOL_RAYDIUM_DEMO", "base_mint": "So111...", "target_mint": "EPjFW...",
             "detector_flag": "flagged_m3_01"}
            for i in range(4)
        ],
        "unflagged_negative_pool": [
            {"epoch": 1063, "slot": 459640010 + i, "frontrun_sig": "", "victim_sig": f"NEG_SIG_{i}",
             "backrun_sig": "", "pool": "POOL_ORCA_DEMO", "base_mint": "So111...", "target_mint": "EPjFW...",
             "detector_flag": "unflagged_negative_pool"}
            for i in range(4)
        ],
    }
    items, _ = build_stratified_sample(pools, total_unique=5, cross_check_count=2, annotator_mode="solo")
    p1_csv = tmp_dir / "demo_labels_manual.csv"
    p2_csv = tmp_dir / "demo_labels_manual_pass2_blind.csv"
    write_labels_csv(items, p1_csv)
    write_blind_recheck_csv(items, p2_csv)

    # Test 1: Pass 1 store & atomic save
    s1 = CsvAnnotationStore(p1_csv)
    assert s1.mode == "pass1" and s1.label_col == "annotator_vi_label"
    r0_id = s1.rows[0]["sample_id"]
    s1.update_row(row_index=0, sample_id=r0_id, label="positive", reason="demo test ok")

    # Test 2: Row-ID mismatch MUST raise Conflict (prevents labeling the wrong row)
    conflict_caught = False
    try:
        s1.update_row(row_index=0, sample_id="WRONG-ID", label="negative", reason="should fail")
    except RuntimeError:
        conflict_caught = True
    assert conflict_caught, "Row-ID conflict guard failed!"

    # Test 3: Invalid label MUST raise ValueError
    invalid_caught = False
    try:
        s1.update_row(row_index=0, sample_id=r0_id, label="typo_label", reason="should fail")
    except ValueError:
        invalid_caught = True
    assert invalid_caught, "Invalid label guard failed!"

    # Test 4: Verify untouched rows + disk reload integrity (no mislabeling of neighbors)
    s1_reload = CsvAnnotationStore(p1_csv)
    assert s1_reload.rows[0]["annotator_vi_label"] == "positive"
    assert s1_reload.rows[0]["annotator_vi_reason"] == "demo test ok"
    assert s1_reload.rows[0]["annotator_duy_label"] == ""
    assert all(r["annotator_vi_label"] == "" for r in s1_reload.rows[1:])

    # Test 5: Pass 2 blind mode writes strictly to pass2 column and hides detector_flag
    s2 = CsvAnnotationStore(p2_csv)
    assert s2.mode == "pass2_blind" and s2.label_col == "annotator_vi_pass2_label"
    snap2 = s2.snapshot()
    assert all(r["detector_flag"] == "" for r in snap2["rows"])
    p2_id = s2.rows[0]["sample_id"]
    s2.update_row(row_index=0, sample_id=p2_id, label="positive", reason="blind pass2 ok")
    s2_reload = CsvAnnotationStore(p2_csv)
    assert s2_reload.rows[0]["annotator_vi_pass2_label"] == "positive"

    return {
        "status": "ALL_5_SAFETY_TESTS_PASS",
        "demo_dir": str(tmp_dir),
        "pass1_csv": str(p1_csv),
        "pass2_csv": str(p2_csv),
        "checks": [
            "PASS 1: Auto-detect pass1 vs pass2_blind schema",
            "PASS 2: Row-ID mismatch rejected with Conflict (cannot label wrong row)",
            "PASS 3: Invalid label rejected (strict 4-label enum)",
            "PASS 4: Atomic save + reload integrity (neighbor rows & duy cols untouched)",
            "PASS 5: Blind Pass-2 hides detector_flag & writes only pass2 columns",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Path to labels_manual.csv or labels_manual_pass2_blind.csv")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--rpc-url", type=str, default=DEFAULT_RPC_URL, help="Solana JSON-RPC URL for live on-chain evidence")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--demo", action="store_true", help="Run automated safety & conflict tests on a 5-row demo")
    args = parser.parse_args()

    if args.demo:
        print(json.dumps(run_demo_safety_tests(), indent=2, ensure_ascii=False))
        return 0

    if not args.csv:
        parser.error("Provide --csv path/to/labels_manual.csv (or use --demo)")

    store = CsvAnnotationStore(args.csv)
    cache_path = store.csv_path.with_suffix(".evidence_cache.json")
    fetcher = OnChainEvidenceFetcher(cache_path=cache_path, rpc_url=args.rpc_url)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(store, fetcher))
    url = f"http://127.0.0.1:{args.port}/"
    print(f"SolanaMEV Solo Annotator running at {url} (mode={store.mode}, rows={len(store.rows)}, rpc={args.rpc_url})")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
