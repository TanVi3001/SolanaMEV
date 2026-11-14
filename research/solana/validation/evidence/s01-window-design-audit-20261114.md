# S-01 window-design audit — 2026-11-14

**Outcome: BLOCKED; Notion status remains `Chờ kiểm chứng`.** The protocol timeline and candidate-window arithmetic pass the local evidence audit. The research group still needs to choose and approve the estimand, outcome, unit/horizon, and window/exclusion rules. BAM validator adoption remains unknown.

## Evidence runs

| Stage | Command / artifact | Result |
| --- | --- | --- |
| Run 1 | `python research/solana/validation/audit_research_window_design.py --run-label r1 --output research/solana/validation/evidence/s01-window-design-r1-final-20261114.json` | Source hashes and structural checks pass. SHA-256 `223f7391eea7a8525420e02b3890765c8e5855612de1c77b5dc03856cb62fda3`. |
| Run 2 | Same command with `--run-label r2` and `s01-window-design-r2-final-20261114.json` output | Same candidate windows, exclusions, estimand review, and decisions. SHA-256 `45208335ae34dafd40c94d6591d533049f3bf879c33d926a86e5fee64013e9c3`. |
| Independent check | `python research/solana/validation/verify_research_window_design_audit.py --r1 research/solana/validation/evidence/s01-window-design-r1-final-20261114.json --r2 research/solana/validation/evidence/s01-window-design-r2-final-20261114.json --output research/solana/validation/evidence/s01-window-design-independent-canonical-20261114.json` | Independently recomputed source hashes, table presence, e854 unknown count, stored Alpenglow-pilot bounds, epoch arithmetic, gate/handoff separation, and repeatability. All checks pass. SHA-256 `05a5a37aa822246b56195b0c39bd06948d06205fa95b7a192d59ef5d22c70124`. |

The audit is local and read-only. Timeline JSON SHA-256: `555b3ed73040054de6d3e9738f01456e2e268c32152c6645e3f3059904bb7423`; proposal JSON: `e2a4f99c81c08d874ba3ac55b9fd609c5c77e50b6e7f1640c555a34161e25df5`; M2-04 epoch-coverage CSV: `9363a9a1625efc3986c9ec56ae2e2d0accb08fce5bc3b189363313722f61add5`; M2-01 Alpenglow pilot JSON: `research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-20261113.json`, SHA-256 `802548846081c03a9989502b0264b2edb6020a5300f5619a03f0690917156c98`.

## Verified boundaries and candidate windows

| Protocol change | Verified gate | Runtime effect / handoff | Candidate full-epoch pair |
| --- | ---: | ---: | --- |
| SIMD-0525, 350 ms | e1019 / 440,208,000 | e1020 / 440,640,000 | e1019 → e1020 |
| SIMD-0525, 300 ms | e1023 / 441,936,000 | e1024 / 442,368,000 | e1023 → e1024 |
| SIMD-0525, 250 ms | e1036 / 447,552,000 | e1037 / 447,984,000 | e1036 → e1037 |
| SIMD-0525, 200 ms | e1052 / 454,464,000 | e1053 / 454,896,000 | e1052 → e1053 |
| Alpenglow | gate e1064 / 459,648,000 | consensus handoff / 459,653,000 | e1063 → e1064, proposed only |

The four slot-time pairs are separate, global step changes; the audit does not pool them into a single treatment. Alpenglow's gate and consensus handoff are distinct by 5,000 slots. The stored 256-slot boundary pilot `[459652872, 459653128)` straddles the handoff; its bounds, count, and boundary slot were rechecked against the M2-01 machine-readable artifact. It is engineering evidence only.

## Estimand, BAM, and exclusions

- Candidate slot-time estimand: a separate descriptive contrast for each adjacent pre/effect epoch pair. No causal interpretation is supported by this audit.
- Still unspecified and requiring group decision: primary outcome/label, denominator, slot- versus transaction-level unit, outcome horizon, and treatment/control interpretation.
- Alpenglow design choice is unresolved: adjacent full epochs or a within-e1064 contrast at the handoff; if both are retained, they must be separate estimands.
- Jito's 2025-09-25 early-mainnet announcement maps to candidate e854, but local M2-04 coverage records 699/699 BAM statuses unknown there. Do not treat the announcement as validator adoption or classify unknowns as controls.
- Exclude e854 as a treatment boundary until validator-level exposure is verified; keep `[459648000, 459653000)` distinct from post-consensus treatment; retain absent-block coverage rather than carrying a previous leader forward; keep 128-slot pilots out of a primary estimate unless approved; do not impute missing schedules.

## Acceptance and remaining blocker

The two Notion checklist items are evidenced: the feature/epoch-slot/source/confidence table exists with uncertainty notes, and the announcement date is not used as a common BAM treatment date. The broader window design is **not approved**. S-01 remains blocked until the research group approves the estimand and analysis window and BAM exposure is either verified or explicitly excluded from the target estimand.

Primary references in the underlying timeline: [Solana reduced-slot-time rollout](https://solana.com/upgrades/reduced-slot-times), [Solana Alpenglow rollout](https://solana.com/upgrades/alpenglow), and [Jito early-mainnet announcement](https://www.jito.network/blog/september-monthly-roundup-2025/). The machine-readable timeline and its source links are listed above.

No network collection, HPC, or status change was performed in this audit.
