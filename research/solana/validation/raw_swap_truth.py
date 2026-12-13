"""Ground-truth swap legs from raw getBlock JSON (instruction accounts + inner token transfers).

Used only to score detection/swap_extractor_v2.py. It reads fields that the compact J1 tables
do not retain (account keys, inner instructions), so it is independent of the extractor.
"""
from __future__ import annotations

import gzip
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

_B58 = {c: i for i, c in enumerate("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")}
TOKEN_PROGRAMS = {
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
}
PUMP_CURVE = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
# program id -> (name, candidate layouts as (pool index, vault index, vault index))
LAYOUTS: dict[str, tuple[str, list[tuple[int, int, int]]]] = {
    "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA": ("pumpswap", [(0, 7, 8)]),
    "whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc": ("whirlpool", [(2, 4, 6), (4, 8, 10)]),
    "LBUZKhRxPF3XUpBCjp4YzTKgLccjZhTSDM9YuVaPwxo": ("dlmm", [(0, 2, 3)]),
    "cpamdpZCGKUy5JxQXB4dcpGPiikHawvSWAd6mEn1sGG": ("damm_v2", [(1, 4, 5)]),
    "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C": ("raydium_cpmm", [(3, 6, 7)]),
    "CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK": ("raydium_clmm", [(2, 5, 6)]),
    "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8": ("raydium_v4", []),
    "dbcij3LWUppWqq96dh6gJWwBifmcGfLSB5D4DuSMaqN": ("meteora_dbc", [(2, 5, 6)]),
    "LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj": ("raydium_launchlab", [(4, 7, 8)]),
}


def b58decode(s: str) -> bytes:
    n = 0
    for ch in s:
        n = n * 58 + _B58[ch]
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return b"\0" * (len(s) - len(s.lstrip("1"))) + body


def _transfer(ins: dict[str, Any], keys: list[str]) -> tuple[int, int, int] | None:
    """Return (source account index, destination account index, amount) for SPL transfers."""
    if keys[ins["programIdIndex"]] not in TOKEN_PROGRAMS:
        return None
    d = b58decode(ins.get("data") or "")
    a = ins["accounts"]
    if len(d) >= 9 and d[0] == 3 and len(a) >= 3:
        return a[0], a[1], int.from_bytes(d[1:9], "little")
    if len(d) >= 9 and d[0] == 12 and len(a) >= 4:
        return a[0], a[2], int.from_bytes(d[1:9], "little")
    if len(d) >= 10 and d[0] == 26 and d[1] == 1 and len(a) >= 4:
        return a[0], a[2], int.from_bytes(d[2:10], "little")
    return None


def truth_for_tx(entry: dict[str, Any]) -> dict[str, Any]:
    """Pools swapped in one successful transaction with net vault deltas."""
    meta, msg = entry["meta"], entry["transaction"]["message"]
    keys = [k["pubkey"] if isinstance(k, dict) else k for k in msg["accountKeys"]]
    n_static = len(keys)
    loaded = meta.get("loadedAddresses") or {}
    if loaded and len(meta["preBalances"]) > n_static:
        keys = keys + list(loaded.get("writable") or []) + list(loaded.get("readonly") or [])
    signers = set(keys[: msg["header"]["numRequiredSignatures"]])
    inner = {g["index"]: g["instructions"] for g in meta.get("innerInstructions") or []}
    bal: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    info: dict[int, tuple[str, str]] = {}
    for side, field in ((0, "preTokenBalances"), (1, "postTokenBalances")):
        for r in meta.get(field) or []:
            bal[r["accountIndex"]][side] = int(r["uiTokenAmount"]["amount"])
            info[r["accountIndex"]] = (r["mint"], r.get("owner") or "")

    pools: dict[str, dict[str, Any]] = {}
    unresolved = curve_trades = 0
    callers: dict[str, set[str]] = defaultdict(set)  # token-account owner -> programs that moved its tokens
    for oi, outer in enumerate(msg["instructions"]):
        seq = [dict(outer, stackHeight=1)] + list(inner.get(oi, []))
        stack: list[str] = []
        for i, ins in enumerate(seq):
            h0 = 1 if i == 0 else (ins.get("stackHeight") or 2)
            stack = stack[: h0 - 1] + [keys[ins["programIdIndex"]]]
            mv = _transfer(ins, keys)
            if mv:
                for x in mv[:2]:
                    if x in info and info[x][1]:
                        callers[info[x][1]].add(stack[-2] if len(stack) > 1 else "direct")
            pid = keys[ins["programIdIndex"]]
            if pid not in LAYOUTS and pid != PUMP_CURVE:
                continue
            h = ins.get("stackHeight") or (1 if i == 0 else 2)
            moves = []
            for ch in seq[i + 1:]:
                if (ch.get("stackHeight") or 2) <= h:
                    break
                tr = _transfer(ch, keys)
                if tr:
                    moves.append(tr)
            if not moves:
                continue
            acc = ins["accounts"]
            if pid == PUMP_CURVE:
                curve_trades += 1
                continue
            name, layouts = LAYOUTS[pid]
            if name == "raydium_v4":
                # swapBaseIn/Out: 18 accounts with target orders, 17 without, 8 in the V2 variant
                layouts = {18: [(1, 5, 6)], 17: [(1, 4, 5)], 8: [(1, 3, 4)]}.get(len(acc), [])
            srcs, dsts = {m[0] for m in moves}, {m[1] for m in moves}
            hit = None
            for p, v1, v2 in layouts:
                if len(acc) <= max(p, v1, v2):
                    continue
                a, b = acc[v1], acc[v2]
                if (a in dsts and b in srcs) or (b in dsts and a in srcs):
                    both_in = a in dsts and b in dsts and not (a in srcs or b in srcs)
                    if not both_in and a in info and b in info:
                        hit = (keys[acc[p]], a, b)
                        break
            if hit is None:
                # one-sided or same-direction transfers are liquidity/fee operations, not swaps
                user_side = len(srcs) >= 2 and len(moves) >= 2
                unresolved += int(user_side)
                continue
            pool, a, b = hit
            rec = pools.setdefault(pool, {"venue": name, "n": 0, "a": a, "b": b, "t_a": 0, "t_b": 0})
            rec["n"] += 1
            for s, i in (("t_a", rec["a"]), ("t_b", rec["b"])):  # transfer-instruction amounts, independent of balances
                rec[s] += sum(m[2] for m in moves if m[1] == i) - sum(m[2] for m in moves if m[0] == i)
    for rec in pools.values():
        for s in ("a", "b"):
            i = rec[s]
            rec["mint_" + s], rec["owner_" + s] = info[i]
            rec["d_" + s] = bal[i][1] - bal[i][0]
            rec["key_" + s] = keys[i]
    return {"pools": pools, "unresolved": unresolved, "curve": curve_trades, "signers": signers, "callers": callers}


def load_truth(raw_dir: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for f in sorted(raw_dir.glob("*.json.gz")):
        with gzip.open(f) as fh:
            d = json.load(fh)
        d = d.get("result", d)
        if not d:
            continue
        for e in d["transactions"]:
            if e["meta"] is None or e["meta"]["err"] is not None:
                continue
            t = truth_for_tx(e)
            if t["pools"] or t["unresolved"] or t["curve"] or t["callers"]:
                out[e["transaction"]["signatures"][0]] = t
        del d  # free the parsed block before the next one is loaded
    return out
