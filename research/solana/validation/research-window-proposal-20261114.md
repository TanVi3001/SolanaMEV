# Proposed S-01 research windows — 2026-11-14

Status: **PROPOSED_NOT_APPROVED**. Verified protocol gates are separated from causal window choices.

## Slot-time milestones

| Milestone | Verified effect boundary | Candidate pre/post full epochs | 128-slot pilot sides | Status |
|---|---:|---|---|---|
| SIMD-0525 slot-time reduction to 350ms | 440640000 | e1019 / e1020 | [440639872,440640000) / [440640000,440640128) | verified gate; window approval pending |
| SIMD-0525 slot-time reduction to 300ms | 442368000 | e1023 / e1024 | [442367872,442368000) / [442368000,442368128) | verified gate; window approval pending |
| SIMD-0525 slot-time reduction to 250ms | 447984000 | e1036 / e1037 | [447983872,447984000) / [447984000,447984128) | verified gate; window approval pending |
| SIMD-0525 slot-time reduction to 200ms | 454896000 | e1052 / e1053 | [454895872,454896000) / [454896000,454896128) | verified gate; window approval pending |

## Alpenglow

- Feature gate: slot 459648000; consensus handoff: slot 459653000.
- Candidate full-epoch pair: e1063 / e1064.
- Existing bounded pilot: [459652872,459653128) (256 slots); already collected.
- Gate and handoff are verified; the comparison window remains unapproved.

## BAM and exclusions

- 2025-09-25 is an announcement date, not verified uniform adoption. Candidate e854 has 0 observed status cells in the checked panel.
- No BAM causal window is proposed; keep e854 out of the treated/control boundary until independent historical adoption evidence is available.

## Required decisions

- Approve or revise the adjacent pre/effect full-epoch pairs for each slot-time milestone.
- Decide whether the Alpenglow primary comparison is the adjacent-epoch pair, the verified handoff boundary, or both as separate estimands.
- Approve the sampling frame, outcome horizon, exclusions, and overlap rules before Tier-A collection.
- Obtain S-05 storage/compute/access evidence before any full-epoch CAR/Parquet collection.
- Keep BAM adoption separate from the 2025-09-25 announcement; do not mark e854 treated from the current panel.

This file is a design proposal only. It does not mark S-01 complete, authorize full Tier-A collection, or imply a causal effect.
