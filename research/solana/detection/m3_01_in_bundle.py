"""M3-01: In-bundle / same-slot tight sandwich detector (Gerzon et al., ACM IMC 2025).

Evaluates A-V-B triplets using independent, traceable rule checks returning
pass / fail / unknown with explicit reasons. Never classifies every 3-tx
bundle as a sandwich; explicitly separates confirmed-bundle vs ledger-proxy
evidence and candidate vs ambiguous vs rejected cases.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from swap_extractor import SwapEvent

HEURISTIC_VERSION = "m3-01-imc2025-v1.0.0"


@dataclass(frozen=True)
class M301Config:
    require_bundle_metadata: bool = False
    max_tx_gap: int = 1  # 1 = strictly consecutive (A, V, B)
    min_backrun_ratio: float = 0.50
    max_backrun_ratio: float = 1.05
    strict_profit_positive: bool = True


@dataclass(frozen=True)
class RuleResult:
    status: str  # "pass" | "fail" | "unknown"
    reason: str


@dataclass(frozen=True)
class InBundleCase:
    heuristic_version: str
    classification: str  # "candidate" | "ambiguous" | "rejected"
    evidence_mode: str   # "confirmed_bundle_len3" | "ledger_tight_proxy_no_bundle_api"
    epoch: int
    slot: int
    frontrun_sig: str
    victim_sig: str
    backrun_sig: str
    frontrun_tx_index: int
    victim_tx_index: int
    backrun_tx_index: int
    attacker: str
    victim: str
    base_mint: str
    target_mint: str
    pool: str | None
    gross_profit_base_raw: int | None
    backrun_to_frontrun_ratio: float | None
    rules: dict[str, dict[str, str]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_triplet(
    a: SwapEvent,
    v: SwapEvent,
    b: SwapEvent,
    cfg: M301Config,
) -> InBundleCase:
    """Evaluate a single (A, V, B) triplet against independent IMC 2025 rules."""
    rules: dict[str, RuleResult] = {}

    # R1: Same slot and strict ordering A < V < B within max_tx_gap
    if a.slot == v.slot == b.slot and a.tx_index < v.tx_index < b.tx_index:
        gap_av = v.tx_index - a.tx_index
        gap_vb = b.tx_index - v.tx_index
        if gap_av <= cfg.max_tx_gap and gap_vb <= cfg.max_tx_gap:
            rules["R1_ordering"] = RuleResult("pass", f"same_slot_gap=({gap_av},{gap_vb})")
        else:
            rules["R1_ordering"] = RuleResult("fail", f"gap_exceeds_max({gap_av},{gap_vb}>{cfg.max_tx_gap})")
    else:
        rules["R1_ordering"] = RuleResult("fail", "slot_or_tx_index_order_violated")

    # R2: Same attacker on A and B, distinct from victim V
    attacker_a = a.trader or a.fee_payer
    attacker_b = b.trader or b.fee_payer
    victim_v = v.trader or v.fee_payer
    same_attacker = bool(attacker_a and (attacker_a == attacker_b or a.fee_payer == b.fee_payer))
    distinct_victim = bool(victim_v and victim_v != attacker_a and v.fee_payer != a.fee_payer)
    if same_attacker and distinct_victim:
        rules["R2_attacker_victim"] = RuleResult("pass", "same_attacker_distinct_victim")
    elif not same_attacker:
        rules["R2_attacker_victim"] = RuleResult("fail", "frontrun_and_backrun_different_entities")
    else:
        rules["R2_attacker_victim"] = RuleResult("fail", "victim_matches_attacker_self_trade")

    # R3: Direction pattern A: base->target, V: base->target, B: target->base
    if a.token_in == v.token_in and a.token_out == v.token_out and b.token_in == a.token_out and b.token_out == a.token_in:
        rules["R3_direction"] = RuleResult("pass", "buy_buy_sell_token_cycle_matched")
    else:
        rules["R3_direction"] = RuleResult("fail", "token_direction_cycle_mismatch")

    # R4: Pool identity match (distinguish verified pool vs mint-pair-only unknown)
    if a.pool and v.pool and b.pool:
        if a.pool == v.pool == b.pool:
            rules["R4_pool_match"] = RuleResult("pass", f"verified_same_pool={a.pool}")
        else:
            rules["R4_pool_match"] = RuleResult("fail", "different_decoded_pools")
    elif rules["R3_direction"].status == "pass":
        rules["R4_pool_match"] = RuleResult("unknown", "mint_pair_matched_but_pool_unverified")
    else:
        rules["R4_pool_match"] = RuleResult("fail", "pool_and_pair_unmatched")

    # R5: Amount consistency (B sells roughly the target amount bought by A)
    ratio: float | None = None
    if a.amount_out > 0 and b.amount_in > 0 and rules["R3_direction"].status == "pass":
        ratio = round(b.amount_in / a.amount_out, 6)
        if cfg.min_backrun_ratio <= ratio <= cfg.max_backrun_ratio:
            rules["R5_amount_ratio"] = RuleResult("pass", f"ratio={ratio}")
        else:
            rules["R5_amount_ratio"] = RuleResult("fail", f"ratio_out_of_bounds={ratio}")
    else:
        rules["R5_amount_ratio"] = RuleResult("unknown", "missing_or_mismatched_amounts")

    # R6: Gross profit sign in base token
    gross_profit: int | None = None
    if rules["R3_direction"].status == "pass":
        gross_profit = b.amount_out - a.amount_in
        if gross_profit > 0:
            rules["R6_profit"] = RuleResult("pass", f"gross_profit_raw={gross_profit}")
        elif not cfg.strict_profit_positive:
            rules["R6_profit"] = RuleResult("unknown", f"non_positive_gross_profit={gross_profit}")
        else:
            rules["R6_profit"] = RuleResult("fail", f"non_positive_gross_profit={gross_profit}")
    else:
        rules["R6_profit"] = RuleResult("unknown", "direction_mismatch")

    # R7: Jito bundle length-3 provenance
    if a.bundle_id and a.bundle_id == v.bundle_id == b.bundle_id and a.bundle_len == 3:
        if (a.bundle_index, v.bundle_index, b.bundle_index) == (0, 1, 2):
            rules["R7_bundle_len3"] = RuleResult("pass", f"bundle_id={a.bundle_id}")
            evidence_mode = "confirmed_bundle_len3"
        else:
            rules["R7_bundle_len3"] = RuleResult("fail", "bundle_indices_not_0_1_2")
            evidence_mode = "confirmed_bundle_len3"
    else:
        evidence_mode = "ledger_tight_proxy_no_bundle_api"
        if cfg.require_bundle_metadata:
            rules["R7_bundle_len3"] = RuleResult("fail", "missing_jito_bundle_metadata")
        else:
            rules["R7_bundle_len3"] = RuleResult("unknown", "no_historical_jito_bundle_metadata_on_ledger")

    # Aggregate classification
    core_keys = ("R1_ordering", "R2_attacker_victim", "R3_direction", "R5_amount_ratio", "R6_profit")
    if any(rules[k].status == "fail" for k in core_keys) or rules["R4_pool_match"].status == "fail" or rules["R7_bundle_len3"].status == "fail":
        classification = "rejected"
    elif rules["R4_pool_match"].status == "pass" and rules["R7_bundle_len3"].status == "pass":
        classification = "candidate"
    else:
        # Passes core A-V-B sandwich economics/ordering, but lacks verified pool or bundle API metadata
        classification = "ambiguous"

    return InBundleCase(
        heuristic_version=HEURISTIC_VERSION,
        classification=classification,
        evidence_mode=evidence_mode,
        epoch=a.epoch,
        slot=a.slot,
        frontrun_sig=a.signature,
        victim_sig=v.signature,
        backrun_sig=b.signature,
        frontrun_tx_index=a.tx_index,
        victim_tx_index=v.tx_index,
        backrun_tx_index=b.tx_index,
        attacker=attacker_a,
        victim=victim_v,
        base_mint=a.token_in,
        target_mint=a.token_out,
        pool=a.pool if (a.pool and a.pool == v.pool == b.pool) else None,
        gross_profit_base_raw=gross_profit,
        backrun_to_frontrun_ratio=ratio,
        rules={k: asdict(val) for k, val in rules.items()},
    )


def detect_in_bundle_sandwiches(
    events: list[SwapEvent],
    cfg: M301Config | None = None,
) -> tuple[list[InBundleCase], dict[str, Any]]:
    """Scan sorted SwapEvents for IMC 2025 length-3 in-bundle / tight same-slot sandwiches."""
    cfg = cfg or M301Config()
    by_slot: dict[int, list[SwapEvent]] = {}
    for ev in events:
        by_slot.setdefault(ev.slot, []).append(ev)

    cases: list[InBundleCase] = []
    triplets_evaluated = 0

    for slot in sorted(by_slot):
        slot_evs = sorted(by_slot[slot], key=lambda e: e.tx_index)
        n = len(slot_evs)
        for i in range(n):
            a = slot_evs[i]
            for j in range(i + 1, n):
                v = slot_evs[j]
                if v.tx_index - a.tx_index > cfg.max_tx_gap:
                    break
                if v.token_in != a.token_in or v.token_out != a.token_out:
                    continue
                for k in range(j + 1, n):
                    b = slot_evs[k]
                    if b.tx_index - v.tx_index > cfg.max_tx_gap:
                        break
                    if b.token_in != a.token_out or b.token_out != a.token_in:
                        continue
                    triplets_evaluated += 1
                    case = evaluate_triplet(a, v, b, cfg)
                    if case.classification != "rejected":
                        cases.append(case)

    summary = {
        "heuristic_version": HEURISTIC_VERSION,
        "config": asdict(cfg),
        "input_swap_events": len(events),
        "slots_scanned": len(by_slot),
        "triplets_evaluated": triplets_evaluated,
        "candidate_count": sum(c.classification == "candidate" for c in cases),
        "ambiguous_count": sum(c.classification == "ambiguous" for c in cases),
        "confirmed_bundle_cases": sum(c.evidence_mode == "confirmed_bundle_len3" for c in cases),
        "ledger_proxy_cases": sum(c.evidence_mode == "ledger_tight_proxy_no_bundle_api" for c in cases),
    }
    return cases, summary
