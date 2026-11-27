"""M3-02: Cross-slot & evasive sandwich detector (Heimbach et al., arXiv:2609.28115).

Implements:
- H1: Same-wallet wide / cross-slot sandwich within slot window W in {1, 2, 4}.
- H2: Split-leg sandwich (multiple frontrun or backrun legs by the same entity
      around one or more victim swaps within window W).
- H3: Evasive multi-wallet sandwich (distinct frontrun/backrun signers on the
      same pair/pool within window W with matching backrun-to-frontrun target
      amount ratio and optional shared fee_payer linkage).

Strictly causal ordering: (slot(A), tx_index(A)) < (slot(V), tx_index(V)) <
(slot(B), tx_index(B)) with 0 <= slot(B) - slot(A) <= W; zero future leakage.
Cross-slot and multi-wallet detections are heuristic candidates, not proof of
identical real-world operator identity without manual adjudication (M3-04).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from swap_extractor import SwapEvent

HEURISTIC_VERSION = "m3-02-heimbach-v1.0.0"
DEFAULT_WINDOWS = (1, 2, 4)


@dataclass(frozen=True)
class M302Config:
    windows: tuple[int, ...] = DEFAULT_WINDOWS
    min_backrun_ratio: float = 0.50
    max_backrun_ratio: float = 1.05
    h3_strict_ratio_min: float = 0.90
    h3_strict_ratio_max: float = 1.02
    require_positive_gross_profit: bool = True


@dataclass(frozen=True)
class CrossSlotCase:
    heuristic_version: str
    pattern: str          # "H1_same_wallet" | "H2_split_leg" | "H3_evasive_multi_wallet"
    window_w: int
    classification: str   # "candidate" | "ambiguous"
    slot_span: int
    is_cross_slot: bool
    epoch: int
    frontrun_slot: int
    victim_slot: int
    backrun_slot: int
    frontrun_sigs: list[str]
    victim_sig: str
    backrun_sigs: list[str]
    attacker_frontrun: str
    attacker_backrun: str
    victim: str
    base_mint: str
    target_mint: str
    pool: str | None
    gross_profit_base_raw: int
    backrun_to_frontrun_ratio: float
    linkage_basis: str
    caveat: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _entity(ev: SwapEvent) -> str:
    return ev.trader or ev.fee_payer


def detect_for_window(
    events: list[SwapEvent],
    window_w: int,
    cfg: M302Config,
) -> list[CrossSlotCase]:
    """Run H1, H2, and H3 for a single slot-span window W (0 <= slot_B - slot_A <= W)."""
    ordered = sorted(events, key=lambda e: e.order_key)
    by_pair: dict[tuple[str, str], list[SwapEvent]] = {}
    for ev in ordered:
        by_pair.setdefault(ev.pair_key, []).append(ev)

    cases: list[CrossSlotCase] = []
    seen_keys: set[tuple[str, str, str, str]] = set()

    for pair_key, pevs in by_pair.items():
        n = len(pevs)
        for i in range(n):
            a = pevs[i]
            ent_a = _entity(a)
            if not ent_a or a.amount_out <= 0:
                continue

            # Collect subsequent events within [a.slot, a.slot + window_w]
            victims: list[SwapEvent] = []
            same_ent_frontruns: list[SwapEvent] = [a]

            for k in range(i + 1, n):
                ev = pevs[k]
                span = ev.slot - a.slot
                if span > window_w:
                    break

                # Same direction as A
                if ev.token_in == a.token_in and ev.token_out == a.token_out:
                    ent_ev = _entity(ev)
                    if ent_ev == ent_a or ev.fee_payer == a.fee_payer:
                        # Additional frontrun leg by same entity before backrun
                        same_ent_frontruns.append(ev)
                    else:
                        # Potential victim swap
                        victims.append(ev)
                    continue

                # Opposite direction to A -> potential backrun B
                if ev.token_in == a.token_out and ev.token_out == a.token_in and victims:
                    b = ev
                    ent_b = _entity(b)
                    if not ent_b or b.amount_in <= 0:
                        continue

                    # Pick earliest victim strictly between first A and B
                    valid_victims = [
                        v for v in victims
                        if a.order_key < v.order_key < b.order_key
                        and _entity(v) != ent_a
                        and _entity(v) != ent_b
                        and v.fee_payer != a.fee_payer
                        and v.fee_payer != b.fee_payer
                    ]
                    if not valid_victims:
                        continue
                    v = valid_victims[0]

                    # Pool compatibility check (if both decoded, must match)
                    if a.pool and b.pool and a.pool != b.pool:
                        continue
                    if a.pool and v.pool and a.pool != v.pool:
                        continue
                    verified_pool = a.pool if (a.pool and a.pool == v.pool == b.pool) else None

                    # --- H1 / H2: Same attacker wallet or same fee_payer ---
                    same_wallet = (ent_a == ent_b) or (a.fee_payer == b.fee_payer)
                    if same_wallet:
                        # Check H2 split-leg if multiple frontrun legs precede v
                        legs_before_v = [fr for fr in same_ent_frontruns if fr.order_key < v.order_key]
                        if len(legs_before_v) > 1:
                            tot_in = sum(fr.amount_in for fr in legs_before_v)
                            tot_out = sum(fr.amount_out for fr in legs_before_v)
                            ratio = round(b.amount_in / tot_out, 6)
                            profit = b.amount_out - tot_in
                            if cfg.min_backrun_ratio <= ratio <= cfg.max_backrun_ratio and (
                                not cfg.require_positive_gross_profit or profit > 0
                            ):
                                dedup = ("H2", legs_before_v[0].signature, v.signature, b.signature)
                                if dedup not in seen_keys:
                                    seen_keys.add(dedup)
                                    cases.append(
                                        CrossSlotCase(
                                            heuristic_version=HEURISTIC_VERSION,
                                            pattern="H2_split_leg",
                                            window_w=window_w,
                                            classification="candidate" if verified_pool else "ambiguous",
                                            slot_span=span,
                                            is_cross_slot=span > 0,
                                            epoch=a.epoch,
                                            frontrun_slot=a.slot,
                                            victim_slot=v.slot,
                                            backrun_slot=b.slot,
                                            frontrun_sigs=[fr.signature for fr in legs_before_v],
                                            victim_sig=v.signature,
                                            backrun_sigs=[b.signature],
                                            attacker_frontrun=ent_a,
                                            attacker_backrun=ent_b,
                                            victim=_entity(v),
                                            base_mint=a.token_in,
                                            target_mint=a.token_out,
                                            pool=verified_pool,
                                            gross_profit_base_raw=profit,
                                            backrun_to_frontrun_ratio=ratio,
                                            linkage_basis="same_signer_or_fee_payer_multi_leg",
                                            caveat="Heuristic candidate; verify split-leg attribution in M3-04.",
                                        )
                                    )

                        # Standard H1 single frontrun -> victim -> backrun
                        ratio = round(b.amount_in / a.amount_out, 6)
                        profit = b.amount_out - a.amount_in
                        if cfg.min_backrun_ratio <= ratio <= cfg.max_backrun_ratio and (
                            not cfg.require_positive_gross_profit or profit > 0
                        ):
                            dedup = ("H1", a.signature, v.signature, b.signature)
                            if dedup not in seen_keys:
                                seen_keys.add(dedup)
                                cases.append(
                                    CrossSlotCase(
                                        heuristic_version=HEURISTIC_VERSION,
                                        pattern="H1_same_wallet",
                                        window_w=window_w,
                                        classification="candidate" if verified_pool else "ambiguous",
                                        slot_span=span,
                                        is_cross_slot=span > 0,
                                        epoch=a.epoch,
                                        frontrun_slot=a.slot,
                                        victim_slot=v.slot,
                                        backrun_slot=b.slot,
                                        frontrun_sigs=[a.signature],
                                        victim_sig=v.signature,
                                        backrun_sigs=[b.signature],
                                        attacker_frontrun=ent_a,
                                        attacker_backrun=ent_b,
                                        victim=_entity(v),
                                        base_mint=a.token_in,
                                        target_mint=a.token_out,
                                        pool=verified_pool,
                                        gross_profit_base_raw=profit,
                                        backrun_to_frontrun_ratio=ratio,
                                        linkage_basis="same_signer_or_fee_payer",
                                        caveat="Cross-slot H1 candidate; does not prove bundle or operator identity.",
                                    )
                                )
                    else:
                        # --- H3: Evasive multi-wallet (distinct signers, tight amount match) ---
                        ratio = round(b.amount_in / a.amount_out, 6)
                        profit = b.amount_out - a.amount_in
                        if cfg.h3_strict_ratio_min <= ratio <= cfg.h3_strict_ratio_max and (
                            not cfg.require_positive_gross_profit or profit > 0
                        ):
                            dedup = ("H3", a.signature, v.signature, b.signature)
                            if dedup not in seen_keys:
                                seen_keys.add(dedup)
                                cases.append(
                                    CrossSlotCase(
                                        heuristic_version=HEURISTIC_VERSION,
                                        pattern="H3_evasive_multi_wallet",
                                        window_w=window_w,
                                        classification="ambiguous",  # Multi-wallet always requires linkage/adjudication
                                        slot_span=span,
                                        is_cross_slot=span > 0,
                                        epoch=a.epoch,
                                        frontrun_slot=a.slot,
                                        victim_slot=v.slot,
                                        backrun_slot=b.slot,
                                        frontrun_sigs=[a.signature],
                                        victim_sig=v.signature,
                                        backrun_sigs=[b.signature],
                                        attacker_frontrun=ent_a,
                                        attacker_backrun=ent_b,
                                        victim=_entity(v),
                                        base_mint=a.token_in,
                                        target_mint=a.token_out,
                                        pool=verified_pool,
                                        gross_profit_base_raw=profit,
                                        backrun_to_frontrun_ratio=ratio,
                                        linkage_basis="tight_target_amount_match_distinct_wallets",
                                        caveat="Evasive H3 candidate only; distinct wallets are NOT proven same operator without funding/transfer graph linkage.",
                                    )
                                )
    return cases


def detect_cross_slot_and_evasive(
    events: list[SwapEvent],
    cfg: M302Config | None = None,
) -> tuple[dict[int, list[CrossSlotCase]], dict[str, Any]]:
    """Run H1/H2/H3 across all configured windows W (default 1, 2, 4)."""
    cfg = cfg or M302Config()
    results_by_w: dict[int, list[CrossSlotCase]] = {}
    matrix: dict[str, dict[str, int]] = {}

    for w in cfg.windows:
        w_cases = detect_for_window(events, w, cfg)
        results_by_w[w] = w_cases
        matrix[f"W={w}"] = {
            "total": len(w_cases),
            "H1_same_wallet": sum(c.pattern == "H1_same_wallet" for c in w_cases),
            "H2_split_leg": sum(c.pattern == "H2_split_leg" for c in w_cases),
            "H3_evasive_multi_wallet": sum(c.pattern == "H3_evasive_multi_wallet" for c in w_cases),
            "cross_slot_only": sum(c.is_cross_slot for c in w_cases),
            "candidate": sum(c.classification == "candidate" for c in w_cases),
            "ambiguous": sum(c.classification == "ambiguous" for c in w_cases),
        }

    summary = {
        "heuristic_version": HEURISTIC_VERSION,
        "config": asdict(cfg),
        "input_swap_events": len(events),
        "by_window": matrix,
    }
    return results_by_w, summary
