# M2 status audit — 2026-11-14

## Audit basis

- Repository: `TanVi3001/SolanaMEV`, branch `main`.
- HEAD at audit start: `9abf1e603c5317f49fc697b4b330084a15c619c8`; remote `refs/heads/main` matched this SHA.
- Notion M2 parent was `Đang làm`; M2-01, M2-02, M2-03, M2-06 were `Chờ kiểm chứng`; M2-04 and M2-05 were `Hoàn thành`. No status was changed.
- Notion output fields were last edited earlier on 2026-11-14 than repository HEAD. The M2-06 Notion/README summary still reports 13 ranges/65 Parquets, while later checked-in validation reports 14 ranges/70 Parquets/421,498 candidate instructions. This audit uses the later repository evidence and records the stale Notion fields for additive update.
- Existing user-owned untracked paths were preserved. No HPC/Slurm job, full CAR/snapshot download, new Parquet collection, or deletion was performed.

## Task-by-task audit

| Task | Notion status | Verified evidence | DoD still missing | Classification / next action |
|---|---|---|---|---|
| M2-01 Tier A | Chờ kiểm chứng | 6/6 source metadata/index preflights; bounded e1020 and e1064 pilots; two e1020 pilot runs reconcile; three public RPC block spot-checks match. The Alpenglow vote/non-vote decomposition is in the evidence committed at HEAD `9abf1e6`. | Approved full Tier-A windows, complete epoch data and completeness report. Local full-epoch capacity is insufficient; S-05 quota/access is unknown. Protocol boundaries are documented, but research windows/estimand are not approved in S-01. | **BLOCKED (bounded engineering evidence passes).** Record/resolve the research-window choice and storage/access route before collection. |
| M2-02 Tier B | Chờ kiểm chứng | Frozen seed `20261113`; 40 selected epochs and 73,185 planned windows reproducibly rebuilt; bounded 768-slot pilot: 12 ranges/60 Parquets, 761 present, 7 source-index-absent, zero fetch/QC errors; two idempotent unit rechecks and independent public RPC spot checks. 10% is within the selected 40 epochs; 1.1461% is the whole eligible frame. | Full approved Tier-B Parquet, complete QC/coverage, and full-frame DEX/leader and rare-event analysis. | **BLOCKED (design/pilot checks pass).** Obtain the required capacity and collection authorization; preserve the seed/manifest. |
| M2-03 Leader schedule | Chờ kiểm chứng | e1037/e1053/e1064 pilot schedules total 1,296,000 assignments; sampled producer identity check 849/849. Three small 128-slot `getBlocks` windows matched the local index in two runs. | Complete verified mapping for required e1020/e1024 epochs, full completeness/mismatch report, and explanation of e1064’s −590 block-count difference. A new full-range 10k-chunk request did not return before manual cancellation; it produced no data. | **BLOCKED.** Find historical stake/vote-to-node inputs or a provider with checkable schedules; retry full block-presence reconciliation only when a stable RPC is available. |
| M2-04 Validator-history audit | Hoàn thành | Accepted source/coverage audit; 236,971/236,971 overlapping cells match; e854 remains 0/3,711 observed and BAM treatment unknown. | No unmet item in the accepted Notion DoD. This is not network-wide BAM adoption or a causal cohort. | **VERIFIED_COMPLETE within accepted audit scope.** Do not reopen. |
| M2-05 J1 execution | Hoàn thành | Accepted local smoke covers idempotent planning/rerun, checkpoint/resume, done-unit skip, retry/failed states; 8 units/12 ranges/60 Parquets audited; saved regression evidence remains in repo. | No unmet item in the accepted local DoD. UIT SSH/VPN/quota/Slurm/GPU remain S-05, outside this completion. | **VERIFIED_COMPLETE within local smoke scope.** Do not reopen. |
| M2-06 Data quality | Chờ kiểm chứng | Latest local sequential evidence checks 14 bounded M2 ranges, 70 M2 Parquets and 421,498 registered candidates across 143 protocol/product groups; Table 2 and DEX outputs match across runs; 59 checksum sidecars and 43/43 test suite checks pass twice. | QC over complete approved Tier-A/Tier-B data; complete DEX/pool denominator and external Dune export/comparison. | **BLOCKED (bounded QC passes).** Re-run full-scope QC only after upstream datasets exist; never call public RPC a Dune result. |

## M2-01 Alpenglow vote/non-vote feasibility result

The saved pilot covers 128 requested slots on each side: PRE has 124 produced blocks and 120,969 raw transactions; POST has 120 produced blocks and 52,516 raw transactions. On a produced-block denominator, raw transactions fall from 975.556 to 437.633 per block (**−55.140%**). The vote-bearing group falls from 649.879 to 0 per produced block, while non-vote transactions rise from 325.677 to 437.633 (**+34.376%**). On the requested-slot denominator, raw totals are 945.070 to 410.281 per slot (**−56.587%**), and non-vote totals are 315.500 to 410.281 per slot (**+30.042%**).

PRE has 80,585 observed legacy Vote Program vote-bearing transactions (80,493 successful, 92 failed) and 40,384 non-vote transactions (31,064 successful, 9,320 failed). POST has 52,516 non-vote transactions (31,961 successful, 20,555 failed) and no observed vote-bearing transactions. Non-vote failure rate rises from **23.078%** to **39.140%**. The rule recognizes legacy Tower-vote discriminants 2, 6, 8, 9, 12, 13, 14, and 15; this pilot observed only variant 14. It found zero unknown, inner-only, or mixed vote-bearing cases. The direction of the raw and non-vote results remains after removing the one or five largest raw-transaction blocks on each side. Top non-vote failure categories are custom 6001/7/6042 before and 7/6001/3/13/7002 after; error-code labels alone do not establish a causal mechanism.

This supports the narrow feasibility explanation that removal of observed legacy vote transactions accounts for most of the raw-count decline, while non-vote activity rises in this bounded sample. It does **not** establish Alpenglow-caused changes, all consensus-message movement, MEV changes, or a population effect. The rule is transaction-level and based on top-level Vote Program instructions; it does not observe off-chain consensus traffic. See the committed [vote/non-vote evidence](../m2-01/alpenglow-vote-decomposition/README.md).

## Scope and resource observations

- Full Tier-A collection is not ready. The local benchmark projects roughly 818.8 GB raw plus Parquet for one full epoch before any backup, against about 29.5 GB free on E at this audit. The estimate is linear from a single measured pilot; it is not a new measurement or HPC capacity claim.
- S-05 does not establish UIT VPN/SSH, account, storage quota, Slurm access, or GPU/MIG allocation. No HPC job was submitted.
- `research/solana/pipeline/evidence/m2-03/e1064-block-presence-attempt-20261114.md` records the incomplete targeted RPC attempt. There is no Run 2 or full-range independent check because Run 1 did not complete.
- Research Design Approval v1 remains a record of choices, not a separate administrative ceremony. The actual window/outcome/denominator choice still needs to be set in the research record before a full Tier-A collection can claim the Notion DoD.

## Overall

**M2 = 2/6 complete.** M2-04 and M2-05 are the only fully accepted subtasks. M2-01, M2-02, M2-03, and M2-06 remain `Chờ kiểm chứng`. The task tracker remains `Đang làm`. No M3 work is authorized by this audit.
