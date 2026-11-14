# M2 sequential acceptance review — 2026-11-14

Repository: [TanVi3001/SolanaMEV](https://github.com/TanVi3001/SolanaMEV)  
Branch: `main`  
Acceptance rule: status is based on each subtask's recorded DoD. A repeatable pilot does not substitute for a complete research frame.

## Result

M2 remains **2/6 complete**. M2-04 and M2-05 retain their accepted status. M2-01, M2-02, M2-03, and M2-06 have new or revalidated local evidence, but their full-data or research-design gates remain unmet. Keep those four pages at **Chờ kiểm chứng** and keep the M2 parent **Đang làm**. No Notion status was changed.

| Task | DoD being checked | Run 1 | Run 2 | Independent check | DoD result | Remaining blocker | Evidence commit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M2-01 Tier A | Approved Tier-A ranges, complete collection, range completeness/QC | e1020 `[440640000,440640128)`: 128/128 blocks; 187,917 transactions; 869,898 instructions; 52,715 registered DEX/curve candidates; 0 skipped/fetch/QC errors | Same requested range and counts; manifest/checkpoint/QC reconciled | Streamed semantic comparison: all five Parquets equal by stable-key row fingerprints; public RPC spot-check 3/3 blocks; 43/43 unit tests passed in each suite run | **BLOCKED** (bounded pilot PASS) | This is a 128-slot engineering pilot, not the approved/full Tier-A frame. S-01 window approval, full completeness report, full CAR-body hash, explorer/second-provider checks, and S-05 quota/access remain open. | [5ecbdc4](https://github.com/TanVi3001/SolanaMEV/commit/5ecbdc4) |
| M2-02 Tier B | Frozen seed/40-epoch frame, sample/buffer separation and weights, Parquet coverage | Two idempotent rechecks of all 8 J1 units; 12 pilot ranges / 768 requested slots, 761 present, 7 skipped, 0 fetch errors; 60 Parquets verified | Same unit fingerprints and range manifests; seed `20261113` unchanged | Public RPC sample 4/4; sample/buffer labels, weights, and checksums reconciled. 10% refers to the selected 40 epochs; 1.1461% refers to the whole eligible frame. | **BLOCKED** (bounded pilot PASS) | Full Parquet for the frozen 40 epochs / 73,185 ranges is absent; full-frame DEX/leader coverage and rare-event sensitivity are unmeasured; S-01 approval and S-05 capacity/access remain open. | [f68c8b8](https://github.com/TanVi3001/SolanaMEV/commit/f68c8b8) |
| M2-03 Leader schedule | Complete assigned `slot → leader` mapping for required epochs and explain e1064 discrepancy | Idempotent recheck of saved e1037/e1053/e1064 schedules: 1,296,000 assignments; 22/22 unit tests | Same three epochs/artifact hashes; 22/22 unit tests | Valid Blocks produced-block sample matches 849/849 leader identities; it cannot validate skipped-slot assignments | **BLOCKED** | No verified complete historical map for e1020/e1024. e1064 provider count remains 590 below the Old Faithful in-epoch index; cause unresolved. The approximately 110-GB NEARLINE snapshot bodies were not downloaded. | [fd3792e](https://github.com/TanVi3001/SolanaMEV/commit/fd3792e) |
| M2-04 Validator-history audit | Source/coverage audit and documented measurement limits | Not re-collected; existing accepted report retained | Regression checked by both M2-06 QC runs | Both QC runs rechecked the saved panel; prior overlap check reports 236,971/236,971 shared cells match | **PASS — Hoàn thành** for the accepted source/coverage audit scope | Does not establish a network-wide BAM adoption date or causal cohort; those are explicitly outside the accepted audit DoD. | [69255ae](https://github.com/TanVi3001/SolanaMEV/commit/69255ae) |
| M2-05 J1 execution | Job-array/checkpoint/resume/idempotency behavior within local smoke scope | Existing synthetic/local-only smoke evidence retained | Regression checked by both M2-06 QC runs | Saved smoke evidence and report checksums revalidated; no HPC/Slurm job claimed | **PASS — Hoàn thành** for the accepted local smoke scope | UIT SSH/VPN, quota, Slurm, GPU/MIG are still unverified and remain S-05 work. | [f3be62f](https://github.com/TanVi3001/SolanaMEV/commit/f3be62f) |
| M2-06 Data quality | QC by range, Table 2, DEX decode, coverage/missingness/provenance | 14 M2 ranges and 70 M2 Parquets checked; 15 quality rows; Table 2 has 5 groups; DEX scan covers 421,498 registered candidates / 143 protocol-product rows | Same quality CSV, Table 2, and DEX output hashes as Run 1 | 59 SHA sidecars verified; full 43-test suite passed twice; M2-04/M2-05 regression evidence checked | **BLOCKED** (bounded QC/table outputs PASS) | Full Tier-A and 40-epoch Tier-B data absent; no complete DEX/pool-universe denominator; no Dune export. Public RPC is not described as Dune. | [8d112c4](https://github.com/TanVi3001/SolanaMEV/commit/8d112c4) |

## Run and integrity evidence

- M2-01 verification: [`m2-01-boundary-pilot-verification-e1020-20261114.json`](../m2-01/m2-01-boundary-pilot-verification-e1020-20261114.json), SHA-256 `ea295c9f7500165933d8a53607563890548c328bd39a7f30d6e726db19bd1495`.
- M2-01 public RPC check: [`m2-01-rpc-spotcheck-e1020-20261114.json`](../m2-01/m2-01-rpc-spotcheck-e1020-20261114.json), SHA-256 `8e12086779e94781b7afa1ffba98ec272dfbbb19df2e661e8a1313dd1d409bd2`.
- M2-02 recheck: [`m2-02-sequential-recheck-20261114.json`](../m2-02/m2-02-sequential-recheck-20261114.json); its acceptance remains blocked because full 40-epoch Parquet is absent.
- M2-03 source review: [`m2-03-public-source-review-20261114.md`](../m2-03/m2-03-public-source-review-20261114.md); bounded-source-review verification passed while the data-source blocker remains.
- S-01 proposal: [`research-window-proposal-20261114.md`](../../../validation/research-window-proposal-20261114.md), status `PROPOSED_NOT_APPROVED`. Protocol effect boundaries at e1020/e1024/e1037/e1053 and Alpenglow handoff slot 459653000 are distinguished from unapproved causal windows. e854 is not treated as BAM adoption; validator-level start is unknown.
- M2-06 sequential QC/Table 2/DEX report: [`m2-06-sequential-validation-20261114.md`](../m2-06/m2-06-sequential-validation-20261114.md), SHA-256 `157ae6007e3f813ef34f9496bd9ba162799a57c031fdca3036d23df8e7496aa7`.

The full pinned-container unit suite command was run twice and returned exit code 0 both times (43/43 tests; 3.219 s and 2.920 s):

```bash
python -m unittest discover -s /repo/research/solana/pipeline -p 'test_*.py' -q
```

The e1020 pilot command/config and low-memory source preflight are recorded in the M2-01 verification JSON and its evidence README. M2-06 reproduction commands are in its sequential report. Reuse the existing `SolMEVBuilder` distro and pinned SIF; no rebuild is required.

## S-01, resources, and scope

S-01 has verified protocol boundaries but has not approved the paired pre/post windows, estimand, sampling frame, or exclusions. M2-03 has no verified full schedule for e1020/e1024. Thus M2-01's e1020 run remains an engineering pilot, not causal evidence.

At the final local check, E: had 30,579,482,624 bytes free (about 28.5 GiB). No full CAR or snapshot body was downloaded; no HPC/Slurm job was run; no data was deleted or moved. Raw responses, checkpoints, and Parquets remain local under ignored `research/solana/data/`. Git contains code, configs, compact reports, and checksums only.

## Next gate

Resolve S-01 window approval and S-05 capacity/access, then obtain verified e1020/e1024 leader schedules or an approved reconstruction route. Only after those gates, collect the approved Tier-A frame with a completeness report; separately complete the frozen 40-epoch Tier-B frame before claiming M2-02 or M2-06 acceptance. Do not promote the bounded pilots to full-task completion.
