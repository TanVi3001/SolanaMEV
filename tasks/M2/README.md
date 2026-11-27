# M2 — Thu thập dữ liệu lịch sử

**Notion status snapshot (2026-11-14):** M2 remains Đang làm. M2-04 and M2-05 are Hoàn thành in Notion; M2-01, M2-02, M2-03 and M2-06 remain Chờ kiểm chứng.

This page mirrors the M2 task order in Notion. “Chờ kiểm chứng” means a local artifact exists but a research or infrastructure gate is still open; it is not a completion claim.

**Baseline acceptance checkpoint (2026-11-14, repository HEAD `9abf1e6`):** M2 was **2/6 complete** at that checkpoint. The M2-06 evidence then covered 14 bounded M2 ranges, 70 Parquets, and 421,498 registered candidate instructions across 143 protocol/product groups. These are pilot/QC results, not full Tier-A/B coverage. See the [M2 status audit](../../research/solana/pipeline/evidence/m2-acceptance/M2_STATUS_AUDIT_20261114.md) and [final GO/NO-GO](../../research/solana/pipeline/evidence/m2-acceptance/M2_FINAL_GO_NO_GO_20261114.md).

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|
| M2-03 | Lấy leader schedule mỗi epoch | Chờ kiểm chứng | Full ValidBlocks pagination: 861/861 pages, 430,364 unique producer slots, zero duplicate/conflicting identities. Compared with 430,954 Old Faithful in-epoch indexed block slots: ValidBlocks is a strict subset, with 590 Old Faithful-only slots across 125 runs; cause remains unknown. e1020/e1024 assigned-leader maps remain missing. [Evidence](../../research/solana/pipeline/evidence/m2-03/README.md) | [Open](https://app.notion.com/p/41696678cf8c81ebb0ebdf35235b094f) |
| M2-05 | J1 job array, checkpoint và manifest | Hoàn thành | Previously accepted planner/control-flow implementation; sequential regression smoke PASS (12/12 checks), 0 RPC calls and 0 Slurm jobs. [Evidence](../../research/solana/pipeline/evidence/m2-05/README.md) | [Open](https://app.notion.com/p/41696678cf8c816fb4c9d4b14cd370b5) |
| M2-01 | Thu thập tầng A: epoch đầy đủ quanh mốc giao thức | Chờ kiểm chứng | 6/6 metadata/header/range/index preflights; bounded Alpenglow and e1020 pilots independently rerun. Full Tier-A windows/completeness still missing. Current local+Drive recheck: E: 29,498,458,112 B free; one 2,000-slot chunk fits a conservative staging gate, but full retention does not; Drive permission/quota and the full-window finalizer remain unverified/missing. [Evidence](../../research/solana/pipeline/evidence/m2-01/README.md) |
| M2-02 | Thu thập tầng B: 10% slot theo cụm 64 slot | Chờ kiểm chứng | Seeded 40-epoch plan; source preflight 40/40; local pilot covers 4 sample clusters + 8 buffers, 768 slots, 12 ranges / 60 Parquet; audit PASS and RPC spot-check 4/4. Full 40-epoch dataset remains absent; S-01/S-05 open. [Evidence](../../research/solana/pipeline/evidence/m2-02/README.md) | [Open](https://app.notion.com/p/41696678cf8c81aeb2ebdce5f3776a61) |
| M2-04 | Xác minh trạng thái BAM và loại client từng validator | Hoàn thành | Giữ kết quả panel hiện tại 699 accounts (32,39% status coverage); mở rộng finalized ValidatorHistory program panel lên 3.711 accounts, 349 epochs, 28,55% coverage. E854 vẫn 0/3.711 observed; 236.971 ô chồng lắp khớp status/client; không có cohort DiD đủ điều kiện. [Evidence](../../research/solana/pipeline/evidence/m2-04/README.md) | [Open](https://app.notion.com/p/41696678cf8c812fac3be69497bfa096) |
| M2-06 | QC dữ liệu thu thập theo epoch/slot_range | Chờ kiểm chứng | Double-validated Table 2 and per-range DEX decoder QC: 14 QC rows, 13 M2 ranges, 133 DEX/product range groups, 368,783 candidate instructions, 65 Parquets verified. Only Raydium CPMM has decoded pilot rows; full Tier-A/B, DEX/pool denominator and Dune export remain missing. [Evidence](../../research/solana/pipeline/evidence/m2-06/README.md) | [Open](https://app.notion.com/p/41696678cf8c81e3a73be6e439366d52) |

## M2-02 measured plan snapshot

- Eligible frame: 349 complete epochs (736–1084), with epoch 1085 excluded as incomplete.
- Sampling seed: `20261113`; 10 epochs selected from each of four chronological quartiles.
- Cluster rate: exactly 10% within selected epochs. Realized coverage across the full eligible frame: 1.1461%.
- J1 compilation: 73,185 non-overlapping 64-slot windows, 625 units, maximum 10,000 slots and 128 ranges per unit.
- Old Faithful source preflight: 40/40 passed; no whole-CAR download; the bounded local pilot processed 768 slot positions into 60 Parquet files; Slurm submissions 0. The full 40-epoch collection is not run.

## Open gates

S-01 has not established validator-level BAM adoption dates or approved treatment windows, so the time quartiles are only a draft sampling stratum. S-05 has not verified UIT SSH/VPN, quota, Slurm, storage or GPU/MIG. M2-04 history is incomplete and cannot provide valid M4 cohorts. M2-06's latest QC includes the bounded M2-01/02 pilots, but full Tier-A/Tier-B coverage and a Dune result are absent. Keep the milestone **Đang làm** until those gates and the actual deliverables are addressed.

## M2-02 sequential double-validation (2026-11-14)

The frozen sampling plan was unchanged (seed 20261113; 40 of 349 eligible epochs). The 10% fraction applies within the selected 40 epochs; the corresponding realized coverage is 1.1461318% across the full frame. The bounded local pilot remains 4 sample clusters plus 8 buffers (768 slots, 12 ranges). Buffer slots are excluded from the sample denominator.

Two runs passed 22/22 unit tests, 12/12 synthetic checkpoint/resume checks, and idempotent verification of all 8 completed J1 units / 12 ranges. Parquet SHA-256, byte sizes, row counts, provenance/QC manifests and Tier-B metadata were checked; unchanged range-manifest fingerprints confirm the reruns did not duplicate or rewrite outputs. Existing pilot audit passed 768/768 positions with zero fetch/QC errors and zero duplicate signatures. Independent raw Solana RPC spot-check passed 4/4; this is not a Dune comparison.

M2-02 remains Chờ kiểm chứng: full 40-epoch Parquet is absent, S-01 sampling-window approval and S-05 compute/storage access are unverified, and full-sample DEX/leader coverage and design effects are unmeasured. No CAR was downloaded and no RPC/HPC job was started by these reruns. E: free space was 31,094,857,728 bytes before and 31,094,804,480 after.

Evidence: `research/solana/pipeline/evidence/m2-02/m2-02-sequential-recheck-20261114.json`, SHA-256 `c51f120b5243159096f31ae5614286d61f7fcbe08f2df1111c00bc502960e91b`. Details and reproduction command are in `research/solana/pipeline/evidence/m2-02/README.md`.

## M2-04 sequential regression note (2026-11-14)

Regression only; the completed source/coverage checklist remains complete in Notion. The saved audit passed twice and matched its committed semantic report; independent M2-06 QC matched the 28.55% observed rate, e854 0/3,711 observed, and 236,971 shared cells with zero status/client mismatches. The conclusion remains limited: RQ2 BAM is insufficient for DiD and M4 is not ready. [Regression evidence](../../research/solana/pipeline/evidence/m2-04/m2-04-regression-20261114.json), SHA-256 `711c3b2de38f756326986c663d9ee5ab9f71da348bb2d499f2721551fd26e069`.

## M2-06 sequential Table 2 and decoder QC (2026-11-14)

The saved-artifact QC was run twice and the reports are semantically identical except for generation time. The per-range QC CSV has 14 rows; all 13 bounded M2 ranges were independently reconciled against their swap Parquet rows. Table 2 has four rows so the M1 baseline, M2-01 bounded Tier-A pilot, M2-02 sample, and M2-02 buffers remain distinct. All 65 M2 Parquets passed hash, byte-size, and metadata-row-count checks.

The added DEX decoder scan verifies 368,783 registered candidate instruction rows across 13 ranges and 133 range/product groups. Only Raydium CPMM produced decoded rows in these pilots. CPMM decode yield was 176/327 (53.822630%) for M2-01, 414/795 (52.075472%) for M2-02 sample clusters, and 860/1,197 (71.846282%) for buffers. These are decoder yields on observed registered candidates, not DEX/pool-universe coverage. The decoded CPMM rows had no missing pool, mint, or amount fields. Unsupported candidates from other observed products are not evidence of no swaps.

M2-06 remains **Chờ kiểm chứng**: full Tier-A ranges/Parquets and the full 40-epoch Tier-B sample remain at zero; the DEX/pool denominator is incomplete; Dune is view-only with no export. Public RPC spot checks are not called Dune results. The unit suite passed 33/33 twice, and Table 2 and DEX outputs were byte-identical across the two runs. See the [M2-06 sequential evidence](../../research/solana/pipeline/evidence/m2-06/m2-06-sequential-verification-20261114.json) and [evidence note](../../research/solana/pipeline/evidence/m2-06/README.md).

## Earlier M2 acceptance addendum (2026-11-14)

The later local M2-06 validation reports 14 bounded M2 ranges, 70 M2 Parquets, 421,498 registered candidate instructions, and 143 protocol/product groups; both output runs were byte-identical and the 43-test suite passed twice. Full Tier-A/Tier-B data, complete DEX/pool denominator, and a Dune export are still absent. The local and GitHub branch were at `9abf1e603c5317f49fc697b4b330084a15c619c8` before this addendum; Notion's parent output still pointed at an older checkpoint. The M2 status remains 2/6, and no M2 status was changed.

The targeted e1064 metadata-only full-range RPC attempt did not return its first 10,000-slot chunk before manual cancellation. It created no dataset or completed chunk, so the `−590` ValidBlocks/Old Faithful discrepancy remains unresolved. See the [attempt report](../../research/solana/pipeline/evidence/m2-03/e1064-block-presence-attempt-20261114.md).

## e1064 ValidBlocks count-scope addendum (2026-11-14)

A bounded manual PowerShell check and scripted capture agree on the e1064 row values and the 430,364 ValidBlocks count; the `/blocks-live` page-1 payload hashes match, while the `/blocks-epochs` full-response hashes differ. The Old Faithful local index contains 430,954 in-epoch block-slot rows, so the **−590 discrepancy remains unexplained**. Only page 1 (500 of 861 pages) was inspected; no full pagination or causal classification was performed. The focused probe/sidecar tests passed 11/11. See the [M2-03 report](../../research/solana/pipeline/evidence/m2-03/validblocks-e1064-count-scope-20261114.md) and [JSON cross-check](../../research/solana/pipeline/evidence/m2-03/validblocks-e1064-recheck-crosscheck-20261114.json). M2 remains 2/6; M2-03 status and DoD are unchanged.

## M2-03 full pagination update (2026-11-14)

Full ValidBlocks pagination completed 861/861 pages: 430,364 unique slots, no duplicate slot occurrences or identity conflicts. Compared with the local Old Faithful index, ValidBlocks is a strict subset: 590 Old Faithful-only slots, 0 ValidBlocks-only slots; the cause remains unknown. Clone-portability verifier regression passed (19/19 pagination/verifier/RPC tests and 5/5 chunk tests), and an offline full replay matched Run 1/Run 2. A bounded public `getBlocks` probe received no response after three transport attempts, so it classifies none of the slots.

See the [M2-03 evidence note](../../research/solana/pipeline/evidence/m2-03/README.md), [portable independent-check report](../../research/solana/pipeline/evidence/m2-03/validblocks-e1064-full-pagination-independent-check-portable-20261114.json), and [RPC attempt report](../../research/solana/pipeline/evidence/m2-03/validblocks-e1064-public-rpc-attempt-20261114.json). M2 remains 2/6 complete and M2-03 remains Chờ kiểm chứng; e1020/e1024 leader maps and the 590-slot explanation are still missing.

## M2-03 pagination-order acceptance addendum (2026-11-15)

The existing e1064 ValidBlocks checkpoint was replayed twice offline from a byte-identical scratch copy, then independently verified. The saved page set passes the added order and boundary checks: 861/861 contiguous pages, 430,364 rows/unique slots, 860/860 strictly descending boundaries, no duplicates or identity conflicts, and the expected distribution of 860 × 500 rows plus a final 364 (the request limit is 5,000; observed effective size is 500). The original checkpoint SHA-256 is unchanged. **33/33 focused tests passed** in the pinned SIF; a null leader identity is now rejected instead of converted to the literal string `None`.

This rules out a gap or duplicate in the saved pagination as the cause of the count mismatch. It does not explain the 590 Old Faithful-only slots (430,954 vs 430,364); they remain unclassified because no independent finalized block response was obtained. The full selected-frame schedule and e1020/e1024 assignments also remain incomplete. The current Notion DoD still is not met overall; **keep M2-03 `Chờ kiểm chứng`**.

See the [acceptance report](../../research/solana/pipeline/evidence/m2-03/validblocks-e1064-pagination-order-audit-20261115.md), [machine-readable run record](../../research/solana/pipeline/evidence/m2-03/m2-03-pagination-order-audit-20261115.json), and [independent replay JSON](../../research/solana/pipeline/evidence/m2-03/validblocks-e1064-independent-check-pagination-order-20261115.json), SHA-256 `74347a72a3f4077fa1fe6a7c87a84f5cdc2304f3ebb422977e4b223736f727a5`. The M2 milestone status was not changed.

## M2-03 finalized RPC discrepancy check (2026-11-17)

The 590 `old_faithful_only` e1064 slots were checked in all 125 exact contiguous runs against official Solana mainnet `getBlocks` at finalized commitment. All **590/590** slots were returned, with zero duplicates, unlisted targets, or range mismatches. They are confirmed block slots and must not be labeled skipped. The count difference is therefore a ValidBlocks listing coverage/scope discrepancy relative to Old Faithful and mainnet RPC; the internal ValidBlocks omission cause remains unknown. The 87,606-slot envelope request timed out and is retained as a failed attempt. No CAR/block payload, snapshot, or HPC job was used.

The subtask remains **Chờ kiểm chứng** because historical leader maps for e1020/e1024 and complete slot-to-leader coverage are still missing. See the [M2-03 evidence note](../../research/solana/pipeline/evidence/m2-03/README.md) and [independent reconciliation](../../research/solana/pipeline/evidence/m2-03/validblocks-e1064-rpc-independent-check-20261117.json), SHA-256 `2ba50dee47b578b947862f412eea6560368e9839902f15b439c9c4145dc90471`. M2 remains 2/6 complete; no task status or DoD was changed.

## M2-06 supplemental source-coverage QC (2026-11-17)

M2-03 finalized RPC evidence was incorporated as a source-coverage supplement for e1064: all 590 Old Faithful-only slots across 125 runs are returned by finalized `getBlocks`, so they are confirmed blocks and not skipped slots. The 590-slot ValidBlocks omission cause remains unknown. This does not alter the 14-range/70-Parquet Table 2 or DEX pilot QC; the disputed slots are outside the existing 256-slot M2-01 e1064 pilot. M2-06 remains **Chờ kiểm chứng** because full Tier-A/B, the DEX/pool denominator, and Dune export remain absent. Evidence: [M2-06 source-reconciliation JSON](../../research/solana/pipeline/evidence/m2-06/m2-06-m2-03-e1064-slot-source-reconciliation-20261117.json), SHA-256 `8a171e96e23a1b74eacc517d776317fb8c508146f975bca3f68d80848224260d`.

## M2-03 historical source screen — 2026-11-17

A docs-only screen checked ValidBlocks, DexData, Mostly Right validator history, and the existing Marinade parser route for a small historical e1020/e1024 source. None provides a free, key-free per-slot historical leader map: ValidBlocks documents only current-epoch leader slots; DexData supports current/next epoch and requires a key; Mostly Right exposes epoch aggregates, not slot mapping, and leaves rights unstated; Marinade reconstruction still requires >110 GB snapshots. No API/RPC call or download was made. M2-03 remains **Chờ kiểm chứng**. See [source-screen JSON](../../research/solana/pipeline/evidence/m2-03/historical-leader-source-screen-20261117.json), SHA-256 98e8c02ca0b32010b201d8bfde9f31f2a77cf3d81ed6e0848b5821cf92a3385c, and [M2-03 evidence note](../../research/solana/pipeline/evidence/m2-03/README.md).

## M2-01 approved Tier-A window manifest — 2026-11-27

The Tier-A research window scope is now approved by Lê Tấn Vĩ (`APPROVED_TIER_A_WINDOW_SCOPE`): **10 full epochs** (5 adjacent pre/post pairs: `1019–1020`, `1023–1024`, `1036–1037`, `1052–1053`, `1063–1064`; 4,320,000 slots total), excluding `e854` as a BAM boundary and keeping Alpenglow adjacent-epoch (`e1063` vs `e1064`) and handoff-slot (`459,653,000`) estimands separate.

- [Approved Tier-A manifest (JSON)](../../research/solana/validation/tier-a-window-approval-20261127.json), SHA-256 `9f55106869ffe466e328767f112016d5e1337d5be6d41ea58d2ac0c9328754c4`.
- [Approved Tier-A decision record (MD)](../../research/solana/validation/tier-a-window-approval-20261127.md), SHA-256 `6378678328066b99f4cd7f20a2788238e11ecb3842923cd397ed907d512073c0`.

**Remaining M2-01 gates:** Five newly approved pre-epochs (`1019, 1023, 1036, 1052, 1063`) still need Old Faithful CAR metadata/index preflight, and full-epoch collection remains gated on `S-05` storage/compute readiness. M2-01 remains **Chờ kiểm chứng**.

### M2-01 pre-epoch metadata/index preflight — 2026-11-27

All **5/5** newly approved pre-epochs (`e1019`, `e1023`, `e1036`, `e1052`, `e1063`) passed Old Faithful HEAD, CAR header/CID, HTTP Range, and slot-index validation (`0` CAR bodies downloaded; `4,341,760` bytes consumed locally). All **10/10** approved Tier-A epochs now have verified source configs under `research/solana/pipeline/configs/m2-01/epoch-*.json`; combined raw CAR size across the 10 epochs is **8.6688 TB (7.8842 TiB)**.

- [Pre-epoch preflight report (JSON)](../../research/solana/pipeline/evidence/m2-01/source-preflight-pre-epochs-20261127.json), SHA-256 `8f348b81cc3d9d4a90dbd086dfe46b701d3438eca8bedf05c7b82f7fa78b36ba`.

**Remaining M2-01 gate:** `S-05` storage/compute readiness (and streaming Parquet collection + `M2-06` full-scope QC). M2-01 remains **Chờ kiểm chứng**.
