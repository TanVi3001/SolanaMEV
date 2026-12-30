"""Pool-level swap extraction from compact J1 tables (extractor v2).

v1 (swap_extractor.py) looks at the *trader* and keeps a transaction only when the trader has
exactly one negative and one positive token delta. That drops multi-hop routes, arbitrage and
trades settled in native SOL, and it never fills ``pool``. v2 follows the decoding rule stated in
the paper instead: a pool is the owner of vault accounts whose balances move in opposite
directions. One SwapEvent is emitted per pool leg, so a multi-hop transaction yields several.

Only columns that survive ``compact_dex_mode`` are read: token balances, signature, status, fee,
fee payer, and the swaps table. Account keys, lamport balances and logs are not needed.

Pool identity (``pool_source`` in ``LegInfo``):
  vault_owner     the vault owner is the pool account (PumpSwap, Whirlpool, DLMM, CLMM, ...)
  decoded         pool address taken from a decoded instruction with matching mints
  shared_tracked  venue with one vault authority for all pools; vaults are followed through
                  balance continuity and the id is synthetic ("auth:<authority>:<mints>#<n>")

Known limits: legs with a native-SOL side (Pump.fun bonding curve) cannot be priced without
lamport balances and are only counted; a pool traded in both directions inside one transaction
is seen through its net change.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from swap_extractor import SwapEvent

EXTRACTOR_VERSION = "2.1.0"

# Program-wide vault authorities: owner identifies the venue, not the pool.
SHARED_AUTHORITIES: dict[str, tuple[str, str]] = {
    "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1": ("Raydium", "AMM v4"),
    "GpMZbSM2GgvTKHJirzeGfMFoaZ8UR2X7F4v8vHTvxFbL": ("Raydium", "CPMM"),
    "HLnpSz9h2S4hiLQ43rnSD9XkcUThA7B8hQMKmDaiTLcC": ("Meteora", "DAMM v2 / cp_amm"),
    "FhVo3mqL8PW5pH5U2CN4XE33DokiyZnUwuGpH2hmHLuM": ("Meteora", "Dynamic Bonding Curve (DBC)"),
    "WLHv2UAZm6z4KyaaELi5pjdbJh6RESMva1Rnn8pJVVh": ("Raydium", "LaunchLab"),
}

# A program-owned trading account identifies one trader only when few fee payers use it; router
# accounts are shared by many unrelated users.
MAX_FEE_PAYERS_PER_TRADING_ACCOUNT = 3

_P = 2**255 - 19
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_B58 = {c: i for i, c in enumerate("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")}
_curve_cache: dict[str, bool] = {}


def is_on_curve(address: str) -> bool:
    """True when the address is a valid ed25519 point (a key-pair wallet, not a program address)."""
    hit = _curve_cache.get(address)
    if hit is not None:
        return hit
    n = 0
    for ch in address:
        n = n * 58 + _B58[ch]
    y = int.from_bytes(n.to_bytes(32, "big"), "little") & ((1 << 255) - 1)
    res = False
    if y < _P:
        u, v = (y * y - 1) % _P, (_D * y * y + 1) % _P
        x2 = u * pow(v, _P - 2, _P) % _P
        res = x2 == 0 or pow(x2, (_P - 1) // 2, _P) == 1
    _curve_cache[address] = res
    return res


@dataclass(frozen=True)
class TokenAccount:
    index: int
    owner: str
    mint: str
    pre: int
    post: int
    decimals: int | None

    @property
    def delta(self) -> int:
        return self.post - self.pre


@dataclass(frozen=True)
class Leg:
    owner: str
    mint_in: str  # token received by the pool
    amount_in: int
    mint_out: str  # token paid by the pool
    amount_out: int
    accounts: tuple[int, ...]


@dataclass(frozen=True)
class LegInfo:
    pool_source: str
    vault_owner: str
    leg_index: int
    n_legs: int
    trader_source: str


def parse_accounts(pre_json: str | None, post_json: str | None) -> list[TokenAccount]:
    rows: dict[int, list[Any]] = {}
    for side, raw in ((3, pre_json), (4, post_json)):
        if not raw or raw == "[]":
            continue
        for r in json.loads(raw):
            i = int(r["accountIndex"])
            amt = r["uiTokenAmount"]
            e = rows.setdefault(i, [i, "", r["mint"], 0, 0, None])
            e[1] = e[1] or r.get("owner") or ""
            e[side] = int(amt["amount"])
            if amt.get("decimals") is not None:
                e[5] = int(amt["decimals"])
    return [TokenAccount(*e) for e in rows.values()]


def _pair_shared(accts: list[TokenAccount]) -> list[tuple[TokenAccount, TokenAccount]] | None:
    """Match receiving vaults to paying vaults of one authority; None unless the match is unique."""
    ins = [a for a in accts if a.delta > 0]
    outs = [a for a in accts if a.delta < 0]
    if len(ins) != len(outs) or not ins or len(ins) > 5:
        return None
    sols: list[list[tuple[TokenAccount, TokenAccount]]] = []

    def rec(k: int, used: frozenset[int], cur: list[tuple[TokenAccount, TokenAccount]]) -> None:
        if len(sols) > 1:
            return
        if k == len(ins):
            sols.append(cur)
            return
        for j, o in enumerate(outs):
            if j not in used and o.mint != ins[k].mint:
                rec(k + 1, used | {j}, cur + [(ins[k], o)])

    rec(0, frozenset(), [])
    return sols[0] if len(sols) == 1 else None


def find_legs(accts: Iterable[TokenAccount], fee_payer: str, stats: Counter | None = None) -> list[Leg]:
    """Pool legs of one transaction: vault owners with exactly one mint up and one mint down."""
    st = stats if stats is not None else Counter()
    by_owner: dict[str, list[TokenAccount]] = defaultdict(list)
    for a in accts:
        if a.owner and a.delta:
            by_owner[a.owner].append(a)
    legs: list[Leg] = []
    for owner, group in by_owner.items():
        if owner == fee_payer:
            continue
        if owner in SHARED_AUTHORITIES:
            pairs = _pair_shared(group)
            if pairs is None:
                st["shared_authority_unmatched"] += 1
                continue
            legs += [Leg(owner, i.mint, i.delta, o.mint, -o.delta, (i.index, o.index)) for i, o in pairs]
            continue
        net: dict[str, int] = defaultdict(int)
        for a in group:
            net[a.mint] += a.delta
        up = [(m, d) for m, d in net.items() if d > 0]
        dn = [(m, -d) for m, d in net.items() if d < 0]
        if len(up) != 1 or len(dn) != 1:
            continue
        if is_on_curve(owner):
            st["opposite_delta_wallet_skipped"] += 1
            continue
        legs.append(Leg(owner, up[0][0], up[0][1], dn[0][0], dn[0][1], tuple(a.index for a in group)))
    return legs


def order_legs(legs: list[Leg], start_mints: set[str]) -> list[Leg]:
    """Order legs along the route (output mint of one leg feeds the next) when possible."""
    rest, out = list(legs), []
    outs = {l.mint_out for l in legs}
    cur = next((l for l in rest if l.mint_in in start_mints), None) or next(
        (l for l in rest if l.mint_in not in outs), rest[0] if rest else None)
    while cur is not None:
        out.append(cur)
        rest.remove(cur)
        cur = next((l for l in rest if l.mint_in == out[-1].mint_out), rest[0] if rest else None)
    return out


class VaultTracker:
    """Follow vaults of shared-authority venues by balance continuity within a slot range."""

    def __init__(self) -> None:
        self.at: dict[tuple[str, str, int], int] = {}
        self.pools: dict[tuple[int, int], str] = {}
        self.per_pair: Counter = Counter()
        self.n = 0

    def step(self, accts: Iterable[TokenAccount]) -> dict[int, int]:
        ids: dict[int, int] = {}
        moves = []
        for a in accts:
            if a.owner not in SHARED_AUTHORITIES:
                continue
            k = (a.owner, a.mint, a.pre)
            v = self.at.get(k) if a.pre else None
            if v is None or v in ids.values():
                self.n += 1
                v = self.n
            ids[a.index] = v
            moves.append((k, (a.owner, a.mint, a.post), v))
        for k, _, v in moves:
            if self.at.get(k) == v:
                del self.at[k]
        for _, k, v in moves:
            if k[2]:
                self.at[k] = v
        return ids

    def pool_id(self, leg: Leg, ids: dict[int, int]) -> tuple[int, int]:
        a, b = sorted(ids[i] for i in leg.accounts)
        key = (a, b)
        if key not in self.pools:
            pair = "/".join(sorted((leg.mint_in, leg.mint_out)))
            base = f"auth:{leg.owner}:{pair}"
            self.per_pair[base] += 1
            self.pools[key] = f"{base}#{self.per_pair[base]}"
        return key


def _pick_trader(accts: list[TokenAccount], legs: list[Leg], fee_payer: str) -> tuple[str, str]:
    """The fee payer unless it holds no moved token and one other wallet does."""
    vaults = {l.owner for l in legs}
    mints = {m for l in legs for m in (l.mint_in, l.mint_out)}
    moved = {a.owner for a in accts if a.delta and a.mint in mints and a.owner and a.owner not in vaults}
    if fee_payer in moved:
        return fee_payer, "fee_payer"
    by: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for a in accts:
        if a.owner in moved:
            by[a.owner][a.mint] += a.delta
    both = [o for o, m in by.items() if any(d > 0 for d in m.values()) and any(d < 0 for d in m.values())]
    if len(both) == 1 and is_on_curve(both[0]):
        return both[0], "other_wallet"
    return fee_payer, "fee_payer_default"


def extract_legs_from_range_dir(
    range_dir: Path,
    bundle_map: dict[str, tuple[str, int, int]] | None = None,
    require_registry_program: bool = True,
) -> tuple[list[tuple[SwapEvent, LegInfo]], dict[str, int]]:
    """Return ((event, leg info), ...) in ledger order plus coverage counters."""
    import pyarrow.parquet as pq

    range_dir = Path(range_dir)
    tx_path, swap_path = range_dir / "transactions.parquet", range_dir / "swaps.parquet"
    venues: dict[str, Counter] = {}
    curve_sigs: set[str] = set()
    decoded: dict[str, list[tuple[str, str, str, str, str]]] = defaultdict(list)
    cols = ["signature", "protocol", "product", "program_role", "pool", "input_mint", "output_mint", "decode_status"]
    for b in pq.ParquetFile(swap_path).iter_batches(batch_size=50_000, columns=cols):
        for sig, proto, prod, role, pool, im, om, status in zip(*(b.column(i).to_pylist() for i in range(8))):
            if role == "launchpad_curve":
                curve_sigs.add(sig)
            if role == "router":
                venues.setdefault(sig, Counter())
                continue
            venues.setdefault(sig, Counter())[(proto, prod)] += 1
            if status == "decoded" and pool and im and om:
                decoded[sig].append((pool, im, om, proto, prod))

    stats: Counter = Counter()
    bmap = bundle_map or {}
    tracker = VaultTracker()
    vault_log: list[tuple[int, int, list[TokenAccount]]] = []
    tx_cols = ["epoch", "slot", "tx_index", "signature", "transaction_status", "fee_lamports",
               "fee_payer", "block_time_unix", "pre_token_balances_json", "post_token_balances_json"]
    pf = pq.ParquetFile(tx_path)
    last = (-1, -1)
    drafts: list[dict[str, Any]] = []
    for b in pf.iter_batches(batch_size=5_000, columns=tx_cols):
        for row in zip(*(b.column(i).to_pylist() for i in range(len(tx_cols)))):
            epoch, slot, txi, sig, status, fee, payer, bt, pre, post = row
            stats["transactions_total"] += 1
            if status not in ("success", "ok"):
                stats["transactions_failed"] += 1
                continue
            if (int(slot), int(txi)) < last:
                stats["out_of_order_rows"] += 1
            last = (int(slot), int(txi))
            if not pre and not post:
                continue
            accts = parse_accounts(pre, post)
            shared_accts = [a for a in accts if a.owner in SHARED_AUTHORITIES]
            if shared_accts:  # kept for every transaction, so liquidity changes do not break tracking
                vault_log.append((int(slot), int(txi), shared_accts))
            in_registry = sig in venues
            if require_registry_program and not in_registry:
                continue
            stats["dex_transactions"] += int(in_registry)
            payer = payer or ""
            legs = find_legs(accts, payer, stats)
            if not legs:
                if sig in curve_sigs:
                    stats["curve_only_native_sol"] += 1
                else:
                    stats["dex_tx_without_leg"] += int(in_registry)
                continue
            stats["transactions_with_leg"] += 1
            trader, tsrc = _pick_trader(accts, legs, payer)
            spent = {a.mint for a in accts if a.owner == trader and a.delta < 0}
            legs = order_legs(legs, spent)
            dec = {a.mint: a.decimals for a in accts}
            b_id, b_idx, b_len = bmap.get(sig, (None, None, None))
            avail = list(decoded.get(sig, ()))
            for k, leg in enumerate(legs):
                shared = leg.owner in SHARED_AUTHORITIES
                key = (-1, -1) if shared else None  # resolved below, in ledger order
                m = [x for x in avail if x[1] == leg.mint_in and x[2] == leg.mint_out
                     and (not shared or SHARED_AUTHORITIES[leg.owner][1] == x[4])]
                drafts.append(dict(
                    ev=(int(epoch), int(slot), int(txi), sig, int(bt) if bt is not None else None, payer, trader,
                        leg.mint_in, leg.amount_in, dec.get(leg.mint_in), leg.mint_out, leg.amount_out,
                        dec.get(leg.mint_out)),
                    fee=int(fee or 0), bundle=(b_id, b_idx, b_len), leg=leg, key=key,
                    addr=m[0][0] if len(m) == 1 and shared else None,
                    venue=next(iter(venues[sig])) if in_registry and len(venues[sig]) == 1 and len(legs) == 1 else None,
                    k=k, n=len(legs), tsrc=tsrc))

    # J1 writes slots in fetch-completion order, so balances are followed only after sorting.
    pending: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for d in drafts:
        if d["key"] is not None:
            pending[(d["ev"][1], d["ev"][2])].append(d)
    vault_log.sort(key=lambda x: x[:2])
    for slot, txi, accts in vault_log:
        ids = tracker.step(accts)
        for d in pending.get((slot, txi), ()):
            d["key"] = tracker.pool_id(d["leg"], ids)

    # Program-owned trading accounts (bots, routers) also show one mint up and one down. Unlike a
    # pool they touch several mint pairs, and no other wallet settles the trade when they appear.
    seen_pairs: dict[str, set[frozenset[str]]] = defaultdict(set)
    unattended: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for d in drafts:
        if d["key"] is None:
            o = d["leg"].owner
            seen_pairs[o].add(frozenset((d["leg"].mint_in, d["leg"].mint_out)))
            unattended[o][0] += int(d["tsrc"] == "fee_payer_default" and d["n"] > 1)
            unattended[o][1] += 1
    trading = {o for o, (u, t) in unattended.items() if len(seen_pairs[o]) >= 2 and 2 * u >= t}
    stats["trading_account_owners"] = len(trading)
    stats["trading_account_legs_dropped"] = sum(d["leg"].owner in trading for d in drafts)
    payers: dict[str, set[str]] = defaultdict(set)
    holders: dict[str, set[str]] = defaultdict(set)
    for d in drafts:
        if d["leg"].owner in trading:
            payers[d["leg"].owner].add(d["ev"][5])
            holders[d["ev"][3]].add(d["leg"].owner)
    drafts = [d for d in drafts if d["leg"].owner not in trading]
    for d in drafts:
        h = holders.get(d["ev"][3], ())
        if len(h) == 1 and d["tsrc"] == "fee_payer_default":
            o = next(iter(h))
            if len(payers[o]) <= MAX_FEE_PAYERS_PER_TRADING_ACCOUNT:
                d["ev"] = d["ev"][:6] + (o,) + d["ev"][7:]
                d["tsrc"] = "trading_account"
                stats["legs_with_trading_account"] += 1
    per_tx = Counter(d["ev"][3] for d in drafts)
    rank: Counter = Counter()
    for d in drafts:
        d["n"], d["k"] = per_tx[d["ev"][3]], rank[d["ev"][3]]
        rank[d["ev"][3]] += 1

    # Vault-pair -> decoded address, and owner -> venue by majority over unambiguous transactions.
    addr_votes: dict[tuple[int, int], Counter] = defaultdict(Counter)
    venue_votes: dict[str, Counter] = defaultdict(Counter)
    for d in drafts:
        if d["addr"]:
            addr_votes[d["key"]][d["addr"]] += 1
        if d["venue"] and d["key"] is None:
            venue_votes[d["leg"].owner][d["venue"]] += 1
    out: list[tuple[SwapEvent, LegInfo]] = []
    for d in drafts:
        leg, key = d["leg"], d["key"]
        if key is None:
            pool, src = leg.owner, "vault_owner"
            vote = venue_votes.get(leg.owner)
            proto, prod = vote.most_common(1)[0][0] if vote else (None, None)
        else:
            votes = addr_votes.get(key)
            pool, src = (votes.most_common(1)[0][0], "decoded") if votes else (tracker.pools[key], "shared_tracked")
            proto, prod = SHARED_AUTHORITIES[leg.owner]
        stats["legs_" + src] += 1
        stats["legs_total"] += 1
        stats["legs_multi_hop"] += int(d["n"] > 1)
        out.append((
            SwapEvent(*d["ev"], pool, proto, prod, d["fee"], "pool_vault_delta", *d["bundle"]),
            LegInfo(src, leg.owner, d["k"], d["n"], d["tsrc"]),
        ))
    out.sort(key=lambda x: x[0].order_key)  # stable: legs keep route order
    return out, dict(stats)


def extract_swaps_from_range_dir(
    range_dir: Path, bundle_map: dict[str, tuple[str, int, int]] | None = None,
) -> tuple[list[SwapEvent], dict[str, int]]:
    """Same signature as v1, so detectors can switch by changing one import."""
    pairs, stats = extract_legs_from_range_dir(range_dir, bundle_map)
    return [e for e, _ in pairs], stats
