# Tier-A Research Window Approval — 2026-11-27

**Record status:** `APPROVED_TIER_A_WINDOW_SCOPE`
**Approved by:** Lê Tấn Vĩ (24521985)
**Approved at:** 2026-11-27T20:51:00+07:00 (`2026-11-27T13:51:00Z`)
**Execution gate:** Approves the Tier-A window scope and design decisions only. Full-epoch CAR/Parquet collection remains gated on `S-05` storage/compute verification.

## 1. Approved Tier-A Epoch List (10 full epochs · 4,320,000 slots)

Five adjacent pre/post full-epoch pairs around all four verified SIMD-0525 slot-time reductions and the verified Alpenglow consensus handoff:

| Milestone | Pre-epoch (slot range) | Post-epoch (slot range) | Verified boundary slot | CAR metadata preflight |
|---|---|---|---|---|
| SIMD-0525 → 350 ms | `e1019` `[440,208,000, 440,640,000)` | `e1020` `[440,640,000, 441,072,000)` | `440,640,000` | `e1020` PASS · `e1019` PENDING |
| SIMD-0525 → 300 ms | `e1023` `[441,936,000, 442,368,000)` | `e1024` `[442,368,000, 442,800,000)` | `442,368,000` | `e1024` PASS · `e1023` PENDING |
| SIMD-0525 → 250 ms | `e1036` `[447,552,000, 447,984,000)` | `e1037` `[447,984,000, 448,416,000)` | `447,984,000` | `e1037` PASS · `e1036` PENDING |
| SIMD-0525 → 200 ms | `e1052` `[454,464,000, 454,896,000)` | `e1053` `[454,896,000, 455,328,000)` | `454,896,000` | `e1053` PASS · `e1052` PENDING |
| Alpenglow (Votor) | `e1063` `[459,216,000, 459,648,000)` | `e1064` `[459,648,000, 460,080,000)` | Gate `459,648,000`; Handoff `459,653,000` | `e1064` PASS · `e1063` PENDING |

## 2. Recorded Design Decisions

1. **BAM (`e854`, 2025-09-25):** **Excluded** from Tier-A and from treated/control BAM boundary assignment because `M2-04` verified `0/3,711` observed validator `is_bam_connected` cells at `e854`. BAM staggered DiD remains separated for epochs with verified validator-level status coverage.
2. **Alpenglow (`e1063` / `e1064`):** **Both estimands retained separately** (never pooled):
   - Adjacent full-epoch contrast (`e1063` vs `e1064`), explicitly flagging the 5,000-slot pre-handoff interval `[459,648,000, 459,653,000)` inside `e1064`.
   - Slot-level consensus handoff contrast around verified slot `459,653,000` inside `e1064`.
   - The broader `todo.docx` event-study horizon (`e1056–e1072`, 200 ms regime, reference `e1063`) remains in scope for M4.
3. **Missingness, skipped slots, and denominator rules:**
   - Separate Old Faithful index-accounted skips from fetch/RPC errors; never impute missing slots.
   - Preserve failed transactions and unsupported DEX candidate instructions as measured missingness.
   - Primary MEV denominator remains eligible swaps (`Y = sandwich / 10^4 eligible swaps`), preserving transaction ordering, slot, leader, and program IDs.

## 3. Preserved Prior Drafts & Remaining Open Gates

- Prior drafts [`research-window-proposal-20261114.json`](research-window-proposal-20261114.json) and [`research-design-approval-v1-20261115.json`](research-design-approval-v1-20261115.json) are preserved untouched per `AGENTS.md`.
- **Remaining gates before full Tier-A collection / marking `M2-01` complete:**
  - `S-05`: Verify UIT HPC storage quota + Python runtime (or verified alternative storage/streaming route).
  - `M2-01` preflight: Run metadata/index preflight on the 5 newly approved pre-epochs (`e1019`, `e1023`, `e1036`, `e1052`, `e1063`).
  - `M2-03`: Resolve historical leader schedule gaps (`e1020`, `e1024`, and pre-epochs).
  - `S-01` / `M2-04`: Historical validator-level BAM adoption timing remains open; `S-01` and `M2-01` remain `Chờ kiểm chứng`.
