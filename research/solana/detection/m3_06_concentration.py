"""M3-06: Outside-bundle share and attacker concentration (Top-10 share & HHI).

Computes Table 3 / Section 5 concentration statistics with:
- Explicit separation of confirmed_in_bundle, confirmed_out_of_bundle, and
  unknown_bundle_membership (never guessing outside-bundle share when bundle
  API metadata is absent).
- Sensitivity across two entity-clustering definitions:
  (1) wallet_level: raw frontrun wallet address (no clustering assumption)
  (2) linked_entity: union-find across (attacker_frontrun, attacker_backrun)
- Strict warning that on-chain wallet clusters do not establish real-world
  operator identity.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

STATS_VERSION = "m3-06-concentration-v1.0.0"


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def _concentration_from_counts(counts: Counter[str], top_k: int = 10) -> dict[str, Any]:
    total = sum(counts.values())
    if total == 0:
        return {
            "total_cases": 0,
            "unique_entities": 0,
            "top_10_share": None,
            "hhi_unit": None,
            "hhi_10000": None,
            "top_entities_anonymized": [],
        }
    ranked = counts.most_common()
    shares = [c / total for _, c in ranked]
    top_share = sum(shares[:top_k])
    hhi_unit = sum(s * s for s in shares)
    return {
        "total_cases": total,
        "unique_entities": len(ranked),
        "top_10_share": round(top_share, 6),
        "top_10_pct": round(top_share * 100.0, 2),
        "hhi_unit": round(hhi_unit, 6),
        "hhi_10000": round(hhi_unit * 10000.0, 2),
        "top_entities_anonymized": [
            {"rank": idx + 1, "entity_alias": f"A{idx + 1:02d}", "cases": cnt, "share_pct": round(cnt / total * 100.0, 2)}
            for idx, (_, cnt) in enumerate(ranked[:top_k])
        ],
    }


def compute_outside_bundle_and_concentration(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute outside-bundle breakdown and wallet- vs linked-entity concentration."""
    bundle_counts = Counter()
    wallet_counts: Counter[str] = Counter()
    uf = _UnionFind()

    for rec in records:
        bstat = rec.get("bundle_membership", "unknown_bundle_membership")
        if bstat not in ("confirmed_in_bundle", "confirmed_out_of_bundle", "unknown_bundle_membership"):
            bstat = "unknown_bundle_membership"
        bundle_counts[bstat] += 1

        wf = str(rec.get("attacker_frontrun") or rec.get("attacker") or "")
        wb = str(rec.get("attacker_backrun") or wf)
        if wf:
            wallet_counts[wf] += 1
            uf.find(wf)
        if wf and wb:
            uf.union(wf, wb)

    linked_counts: Counter[str] = Counter()
    for rec in records:
        wf = str(rec.get("attacker_frontrun") or rec.get("attacker") or "")
        if wf:
            linked_counts[uf.find(wf)] += 1

    known_bundle_total = bundle_counts["confirmed_in_bundle"] + bundle_counts["confirmed_out_of_bundle"]
    outside_share_known = (
        round(bundle_counts["confirmed_out_of_bundle"] / known_bundle_total, 6)
        if known_bundle_total > 0
        else None
    )

    return {
        "stats_version": STATS_VERSION,
        "total_records": len(records),
        "bundle_membership_breakdown": {
            "confirmed_in_bundle": bundle_counts["confirmed_in_bundle"],
            "confirmed_out_of_bundle": bundle_counts["confirmed_out_of_bundle"],
            "unknown_bundle_membership": bundle_counts["unknown_bundle_membership"],
            "outside_bundle_share_among_known": outside_share_known,
            "outside_bundle_pct_among_known": round(outside_share_known * 100.0, 2) if outside_share_known is not None else None,
        },
        "concentration_wallet_level": _concentration_from_counts(wallet_counts, top_k=10),
        "concentration_linked_entity": _concentration_from_counts(linked_counts, top_k=10),
        "entity_caveat": "On-chain addresses and fee/leg clusters are anonymized aliases (A01..A10), not verified real-world operator identities.",
    }
