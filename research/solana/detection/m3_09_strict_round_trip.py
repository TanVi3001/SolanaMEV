"""Strict same-wallet sandwich candidates: round trips of one wallet inside one pool.

A round trip is a run of swaps of one wallet in one direction followed by its next run in the other
direction. Every run is the entry of at most one round trip, so a busy wallet cannot produce many
cases from the same swaps (the M3-02 rule tries every pair). A round trip is a candidate if other
wallets traded in the entry direction between entry and exit, and the thresholds below hold.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

RULE_VERSION = "m3-09-strict-v1.0.0"  # thresholds chosen on the dev split only, then frozen
RATIO_MIN, RATIO_MAX = 0.95, 1.000001
MAX_VICTIM_GAP = 5  # transactions between the last entry swap and the first victim
WSOL = "So11111111111111111111111111111111111111112"
QUOTES = {WSOL, "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
          "USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB"}


@dataclass(frozen=True, slots=True)
class Ev:
    slot: int
    txi: int
    sig: str
    payer: str
    trader: str
    pool: str
    tin: str
    ain: int
    tout: str
    aout: int
    fee: int
    nlegs: int
    venue: str


@dataclass(frozen=True, slots=True)
class RoundTrip:
    pool: str
    wallet: str
    entry: tuple[int, ...]   # indices into the pool's event list
    exit: tuple[int, ...]
    span: int                # slots between first entry and last exit swap
    ratio: float             # tokens sold / tokens bought
    profit: int              # entry asset, before network fees
    fees: int                # lamports, both sides
    victims: tuple[int, ...]   # other wallets, entry direction, between entry and exit
    opposite: tuple[int, ...]  # other wallets, exit direction, between entry and exit


def round_trips(es: list[Ev], max_span: int) -> list[RoundTrip]:
    by: dict[str, list[int]] = defaultdict(list)
    for i, e in enumerate(es):
        by[e.trader or e.payer].append(i)
    out = []
    for w, ix in by.items():
        if len(ix) < 2:
            continue
        runs: list[list[int]] = []
        for i in ix:
            if runs and es[runs[-1][-1]].tin == es[i].tin and es[i].slot - es[runs[-1][0]].slot <= max_span:
                runs[-1].append(i)
            else:
                runs.append([i])
        k = 0
        while k + 1 < len(runs):
            a, b = runs[k], runs[k + 1]
            span = es[b[-1]].slot - es[a[0]].slot
            if es[a[0]].tin == es[b[0]].tin or span > max_span:
                k += 1
                continue
            tin, payers = es[a[0]].tin, {es[i].payer for i in a + b}
            mid = [j for j in range(a[-1] + 1, b[0])
                   if (es[j].trader or es[j].payer) != w and es[j].payer not in payers and es[j].trader not in payers]
            bought, sold = sum(es[i].aout for i in a), sum(es[i].ain for i in b)
            fees = sum({es[i].sig: es[i].fee for i in a + b}.values())
            out.append(RoundTrip(
                es[a[0]].pool, w, tuple(a), tuple(b), span, sold / bought if bought else 0.0,
                sum(es[i].aout for i in b) - sum(es[i].ain for i in a), fees,
                tuple(j for j in mid if es[j].tin == tin), tuple(j for j in mid if es[j].tin != tin)))
            k += 1
    return out


def net_profit(es: list[Ev], r: RoundTrip) -> int:
    """Profit in the entry asset; network fees are subtracted when that asset is SOL (Jito tips are not seen)."""
    return r.profit - (r.fees if es[r.entry[0]].tin == WSOL else 0)


def is_profitable_exit(es: list[Ev], r: RoundTrip) -> bool:
    """Victim present, position closed with what was bought, plain swaps only, profit left after fees."""
    return (bool(r.victims) and RATIO_MIN <= r.ratio <= RATIO_MAX and net_profit(es, r) > 0
            and all(es[i].nlegs == 1 for i in r.entry + r.exit))


def victim_gap(es: list[Ev], r: RoundTrip) -> int | None:
    a, v = es[r.entry[-1]], es[r.victims[0]]
    return v.txi - a.txi if v.slot == a.slot else None


def tier(es: list[Ev], r: RoundTrip) -> str | None:
    """"same_slot_adjacent" is the main class. The others are kept to show what the controls say about them."""
    if not is_profitable_exit(es, r):
        return None
    if r.span == 0:
        return "same_slot_adjacent" if victim_gap(es, r) <= MAX_VICTIM_GAP else "same_slot_distant"
    return "span_1" if r.span == 1 else "span_2_4" if r.span <= 4 else "span_5_8"
