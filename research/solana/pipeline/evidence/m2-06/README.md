# M2-06 — Data-quality report by epoch and slot range

## Current status (2026-11-14)

The latest post-erratum QC includes the bounded M2-01 slice and the M2-02 Tier-B pilot: 1 M2-01 range / 5 Parquets and 12 M2-02 ranges / 60 Parquets, in addition to the M1 baseline and existing leader/BAM artifacts. It verifies the M2-02 pilot's 768 requested positions (761 present, 7 skipped, 0 fetch errors) and confirms the full 40-epoch Tier-B sample is still incomplete. Full Tier-A/B coverage, complete-sample DEX/leader analysis, and Dune comparison remain pending; M2-06 stays **Chờ kiểm chứng**. See the [latest QC report](m2-06-data-quality-20261113-post-manifest-erratum.json) and [quality-by-range table](m2-06-quality-by-range-20261113-post-manifest-erratum.csv).

## Pre-pilot QC snapshot (2026-11-13)

**Partial; M2 block-data QC is waiting for Tier-A/Tier-B collection.** This pass checked the artifacts that exist and wrote a quality table without treating planning or leader-schedule data as transaction coverage. The M1-03 CAR pilot is included as a pipeline baseline only. M2-01 and M2-02 have no collected block ranges or Tier-A/Tier-B Parquet yet, so the requested M2 sample completeness, swap/DEX coverage, decode rates, and Dune comparison cannot be computed.

## Quality table — available block-data baseline

| Dataset | Epoch / slot range | Slots processed | Blocks present / skipped | Fetch errors | Transactions | Instruction candidates | Decoded CPMM swaps | Decode results | QC errors / duplicate signatures |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|
| M1-03 pilot baseline (not M2 Tier A/B) | 1064 / 459648000–459649999 | 2,000 / 2,000 | 1,988 / 12 | 0 | 2,369,349 | 524,728 | 1,319 | 522,931 unsupported; 400 failed; 74 out-of-scope; 4 unknown | 0 / 0 |

The 400 `failed` rows join to failed transactions, so committed token movement is unavailable for them. The 4 `unknown` rows have a 40-byte payload not explained by the decoder. The 522,931 unsupported candidates are not treated as decoded swaps. The source index and `getBlocks` coverage matched, all five Parquet files passed a fresh SHA-256 and metadata row-count check, the saved raw-block audit reports 1,988/1,988 gzip and decompressed checksums matched, and three finalized public-RPC transaction spot checks passed. These checks validate the pilot pipeline only; they do not establish network-wide DEX coverage.

## Other existing research artifacts

- **M2-03 leader schedule:** three epochs (1037, 1053, 1064), 432,000 unique slot assignments per epoch and 1,296,000 total leader-slot rows. All six leader Parquet outputs passed SHA-256, byte-size, and metadata row-count verification. The external producer sample matched 849/849 identities; e1064 provider block count is 590 below the in-epoch Old Faithful index count. No schedule gaps were reported in the pilot; the archive index has 208, 107, and 1,046 scheduled slots without an archived block respectively, plus one boundary row per epoch. This is schedule/archive-index coverage, not transaction or swap coverage.
- **M2-04 validator history:** the original 699 current-snapshot panel remains at 32.39% BAM status coverage (30.42% across the 40 sampled epochs). The expanded finalized program-account panel contains 3,711 accounts × 349 epochs and has 28.55% coverage (26.77% in the 40 sample epochs); e854 is 0/3,711 observed. A fresh overlap QC confirms 236,971/236,971 shared BAM and client cells match. Neither panel has a fully observed validator; no M4 DiD cohort is eligible. See the [M2-04 report](../m2-04/README.md).
- **M2-01 Tier A:** 6/6 draft CAR metadata/index preflights passed; 0 CAR bodies, 0 collected ranges, 0 Tier-A block Parquet.
- **M2-02 Tier B:** 40/40 selected epoch source preflights passed; 0 block responses, 0 Tier-B Parquet.
- **M2-05 J1 worker:** synthetic-only checkpoint/retry/publisher smoke passed; 0 RPC calls and 0 Slurm submissions.

The machine-readable stage table preserves these distinctions. `Dune comparison` is unavailable: the account is view-only and no query result/export exists. A public-RPC comparison from M1-04 is not relabelled as a Dune result.

## Artifacts and integrity

- [`m2-06-data-quality-20261113.json`](m2-06-data-quality-20261113.json), SHA-256 `2afb116df4bb79ec7057f6ec7b5404904d18e0eebf63f728cd8d8b13c7a0d6ef`.
- [`m2-06-quality-by-range-20261113.csv`](m2-06-quality-by-range-20261113.csv), SHA-256 `102c615bb16ba9d715d3e25d99629ddf4315621c03741846df4240f90370124c`.
- M1-03 raw responses and Parquet remain local under ignored `research/solana/data/`; the report stores their relative paths and current verified checksums for the Parquet outputs.
- M2-03 raw schedule JSON, slot indexes, and Parquet are local under ignored `research/solana/data/`; compact reports and source hashes are committed separately.

## Reproduction

Use the existing SIF on `SolMEVBuilder`; this reads saved files only and does not contact RPC or submit jobs:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py
```

The script re-hashes all five M1 pilot Parquet files and the six M2-03 leader Parquet files, checks metadata row counts, verifies saved report cross-references and M2-04 aggregate checksums, then writes the JSON and CSV to this directory.

## Acceptance state and remaining work

The Notion output asks for a quality table and completeness/missing/failed/decode reporting by epoch/slot range. The available table and integrity checks are useful pilot evidence, but there are no M2 Tier-A/Tier-B transaction ranges to assess. Therefore M2-06 remains **Chờ kiểm chứng**. Re-run this QC after real Tier-A/Tier-B Parquet exists and the S-01 treatment windows and S-05 capacity gate are resolved; then add per-range coverage and compare against Dune only if an actual query result becomes available.


## Expanded-panel QC refresh — 2026-11-13

The new QC run keeps the earlier same-day report and quality table unchanged. Its `expanded-bam-panel` label writes separate artifacts and verifies the 5 M1 pilot Parquets, 6 M2-03 leader Parquets, the 849/849 external producer identity sample, both M2-04 panel summaries/coverage files/raw reports/derived gzip files, and all 35 + 186 account-batch checkpoint hashes. It recomputes the streaming panel comparison from the local identity-level gzip files and matches the committed comparison evidence exactly (679 shared accounts; 236,971 shared cells; 0 status or client mismatches).

The QC remains **partial**: the only slot-range quality row is still the 2,000-slot M1 pilot baseline. M2-01 and M2-02 have 0 collected block ranges and 0 Tier-A/Tier-B Parquets; no Dune export exists. The broader BAM panel does not substitute for M2 block data or establish an adoption cohort.

- [Expanded QC JSON](m2-06-data-quality-20261113-expanded-bam-panel.json), SHA-256 `8233e29c7961efe809d03c97e82376ebb4082179546bdf69d7763b0016397547`.
- [Expanded quality-by-range CSV](m2-06-quality-by-range-20261113-expanded-bam-panel.csv), SHA-256 `102c615bb16ba9d715d3e25d99629ddf4315621c03741846df4240f90370124c`. It has the same one M1 baseline row as the earlier CSV; it does not claim Tier-A/B data.
- [M2-04 identity-free panel comparison](../m2-04/m2-04-program-panel-comparison-20261113.json), SHA-256 `668c34bafe7e9fb0b81cdb22cbeae5bcff8d91da98f897612e34a31ddd575e1d`.

Reproduce this labeled run in the existing SIF; it reads local E-backed artifacts only, submits no Slurm job, and does not overwrite the earlier report:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py --run-label expanded-bam-panel
```

## Source-index and Jito-probe QC refresh — 2026-11-13

This labeled, offline refresh preserves the original and expanded-panel artifacts. In addition to the existing M1/M2 pilot integrity checks, it verifies the checksum sidecars, probe implementation hashes, and selected-epoch manifest hash for the two supplementary source reports.

| Source check | Verified result | Limit |
| --- | --- | --- |
| M2-03 selected-epoch object catalog | 40/40 prefix listings returned HTTP 200; 7 epochs have a published schedule, 36 have snapshot objects (7 overlap), 29 are snapshot-only, and 4 have neither; 50 snapshot objects cataloged | Metadata only: zero object bodies downloaded. The 5,080,796,402,271 compressed bytes are cataloged object sizes, not bytes transferred or a one-object-per-epoch requirement; no leader reconstruction was run. |
| S-01 Jito BAM API shape | 5/5 endpoint samples returned HTTP 200; both documentation-example history records omit `is_bam_connected`; three `bam_validators` samples are eligibility lists | Not a representative validator sample or census; the network-wide BAM treatment start remains unknown. |

The source probes do not unblock broad Tier-A/Tier-B collection. M2-01 and M2-02 still have zero collected block ranges and zero Tier-A/Tier-B Parquets, and no Dune export exists. The generated QC therefore remains **partial**, and M2-06 remains **Chờ kiểm chứng**.

- [Labeled QC JSON](m2-06-data-quality-20261113-source-index-and-jito-probe.json), SHA-256 `a643ea694571d2621bea54d91aea6da06d0716ff60b178aee429ee0737cc6a67`.
- [Labeled quality-by-range CSV](m2-06-quality-by-range-20261113-source-index-and-jito-probe.csv), SHA-256 `102c615bb16ba9d715d3e25d99629ddf4315621c03741846df4240f90370124c`. The range table remains the single M1 pilot baseline row.
- Inputs: [M2-03 40-epoch snapshot object catalog](../m2-03/snapshot-index-probe-tier-b-manifest-20261113.json) and [S-01 Jito API probe](../../validation/jito-bam-api-probe-20261113.json).

Reproduce in the existing E-backed SIF. This reads saved local artifacts only, performs no RPC calls, downloads no object bodies, and submits no Slurm job:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py --run-label source-index-and-jito-probe
```

## Client-label cross-check QC refresh — 2026-11-13

A further labeled, offline QC run preserves the prior reports and verifies the aggregate `client_type_id=6` cross-tab and the one-row e832 Jito API cross-check. It checks report sidecars, implementation hashes, source-summary and derived-input hashes, the observed aggregate counts, and the API result. No vote-account identity is present in the committed reports.

| Check | Verified result | Limit |
| --- | --- | --- |
| M2-04 client/BAM cross-tab | 74,740 client-type-6 rows across 710 accounts; 43,548 connected, 820 not connected, 30,372 unknown | Client type is not a connection bit; e832 and e854 each have one such row with unknown direct status. |
| Jito e832 API check | HTTP 200; one matching row; `BAM`, client ID 6, version `2.3.4` | The API response omits `is_bam_connected`; one row cannot identify network-wide adoption. |
| M2 Tier-A/B block data | 0 collected ranges and 0 Tier-A/Tier-B Parquets | M2 range-level completeness, decode coverage, and Dune comparison remain unassessed. |

The QC remains `partial_waiting_for_tier_a_and_tier_b_block_parquet`; M2-06 stays **Chờ kiểm chứng**. The slot-range CSV is unchanged and still contains only the M1 baseline row.

- [Labeled QC JSON](m2-06-data-quality-20261113-client-bam-jito-crosscheck.json), SHA-256 `b3310555d243bd6d88bb21600d3acdc3dce9ab93f3ef46303f18e32ba3ec7309`.
- [Labeled quality-by-range CSV](m2-06-quality-by-range-20261113-client-bam-jito-crosscheck.csv), SHA-256 `102c615bb16ba9d715d3e25d99629ddf4315621c03741846df4240f90370124c`.
- Inputs: [M2-04 aggregate cross-tab](../m2-04/m2-04-client-bam-signal-20261113.json) and [Jito e832 API cross-check](../../../validation/jito-client-label-e832-crosscheck-20261113.json).

## BAM-status semantics and source-audit QC refresh — 2026-11-13

The `bam-source-semantics` offline run also checks that the bounded M2-04 source audit records Jito's field definition, previous-epoch timing, configurable threshold, and the limits of alternate public sources. The source audit was checksum-recorded in the QC report.

Jito describes `is_bam_connected` as a thresholded per-validator BAM-rate flag, currently documented at 0.90 but configurable, and written for the previous epoch after the next epoch begins. StakeNet PR #308's description gives 95% as an example and PR #314 aligns status-coverage metrics to the previous epoch. This confirms the measure is epoch-level and its historical threshold/configuration is not established by the saved panel. StakeMap provides historical stake snapshots, not BAM connection history; BAMservatory starts in June 2026 and consumes BAM/Jito APIs, so it does not provide an independent e854 treatment record.

The QC remains partial and M2-06 remains **Chờ kiểm chứng**. No Tier-A/B block ranges or Parquets, nor a Dune export, were created by this offline verification.

- [Labeled QC JSON](m2-06-data-quality-20261113-bam-source-semantics.json), SHA-256 `07d494e41b83c71954c5d145a0d3b41cf493f91165adb02a2c7fe63a5f68d592`.
- [Labeled quality-by-range CSV](m2-06-quality-by-range-20261113-bam-source-semantics.csv), SHA-256 `102c615bb16ba9d715d3e25d99629ddf4315621c03741846df4240f90370124c`.
- [M2-04 source audit](../../../validation/m2_04_bam_status-source-audit-20261113.md), SHA-256 `c03be00034fac430ad5a0620d30c080edb0866a6058e818b925a0652124f96cc`.

Reproduce with the existing SIF, using local artifacts only:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py --run-label bam-source-semantics
```

Reproduce with the existing SIF; this reads local artifacts only and does not contact RPC, download data, or submit Slurm work:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py --run-label client-bam-jito-crosscheck
```

## M2 goal-checkpoint QC — 2026-11-13

The latest offline run rechecked the existing M1 pilot, three M2-03 leader
epochs, both M2-04 panels and their overlap, the 40-epoch Tier-B manifest, the
new M2-01 capacity gate, the Pipe endpoint probe, and the M2-05 smoke rerun.
It verifies 5 M1 Parquets and 6 leader Parquets. The M2 stage table records:

| Subtask | Latest QC evidence | Still unavailable |
| --- | --- | --- |
| M2-01 Tier A | 6/6 draft CAR/index preflights; E free 32,774,672,384 B; smallest CAR 465,879,819,491 B (14.21× free) | 0 full CAR bodies, 0 Tier-A ranges/Parquets; no local full-epoch ingest |
| M2-02 Tier B | 40/40 selected source checks; seeded manifest integrity | 0 block responses/Parquets; no Dune export |
| M2-03 leaders | 3 epochs / 1,296,000 schedule rows; 849/849 sampled producer identities match | e1020/e1024 unresolved; e1064 count delta −590; Pipe probe timed out 4/4 |
| M2-04 BAM history | 699-account panel 32.39% status coverage; 3,711-account panel 28.55% | e854 remains unknown; no eligible DiD cohort |
| M2-05 J1 | Synthetic revalidation passed; source index bounds asserted; 0 RPC / 0 Slurm | No real range or HPC job |
| M2-06 block-data QC | M1 baseline row still verified | 0 Tier-A/B ranges; M2 missingness, DEX coverage and Dune differences are not assessable |

The report remains
`partial_waiting_for_tier_a_and_tier_b_block_parquet`; this QC does not imply
M2 collection or acceptance. Its quality-by-range CSV has only the M1
2,000-slot baseline row.

- [QC JSON](m2-06-data-quality-20261113-m2-goal-checkpoint.json), SHA-256 `1e982859a51f2958cbdac875b731bedcb944c6c615f4ab805116de9176d6ac3a`.
- [Quality-by-range CSV](m2-06-quality-by-range-20261113-m2-goal-checkpoint.csv), SHA-256 `102c615bb16ba9d715d3e25d99629ddf4315621c03741846df4240f90370124c`.

Reproduce with the existing E-backed SIF; this reads local artifacts only:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py --run-label m2-goal-checkpoint
```

## Post-pilot QC refresh — 2026-11-14

This newer offline run checks the two bounded real-data pilots and refreshes the per-range table. It preserves all earlier M2-06 reports. The table has 14 rows: one M1 baseline, one M2-01 range, and 12 M2-02 ranges (four sampled clusters and eight buffers).

| Dataset | Requested positions | Present / skipped / fetch errors | Transactions | Instructions | Candidate instructions | Parquets checked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| M1-03 baseline (not M2) | 2,000 | 1,988 / 12 / 0 | 2,369,349 | 7,864,175 | 524,728 | 5 |
| M2-01 Alpenglow bounded pilot | 256 | 244 / 12 / 0 | 173,485 | 680,831 | 60,986 | 5 |
| M2-02 Tier-B bounded pilot | 768 across 12 ranges | 761 / 7 / 0 | 1,112,578 | 3,748,850 | 307,797 | 60 |

All 65 M2 pilot Parquet files matched their stored SHA-256, byte size, and metadata row count. M2-02's 12 range manifests and QC records agree with the independent audit; the 4 public-RPC block spot checks passed 4/4. This validates the bounded ranges only. The pilot is not the full six-epoch Tier-A dataset or the 40-epoch / 73,185-window Tier-B sample.

The refresh found one recorded digest discrepancy in the M2-01 evidence: its summary reports manifest SHA-256 `963d28c5c962e4ddbb51c75ed248c0e6299308aabd48e4b0082b2457ac89ea8b1`, while rehashing the saved manifest gives `963d28c5c962e4ddb51c75ed248c0e6299308aabd48e4b0082b2457ac89ea8b1`. The manifest's internal QC and all five Parquet hashes/row counts agree; the report mismatch is retained as a warning and the original evidence is unchanged.

M2-06 remains **Chờ kiểm chứng**. Full Tier-A and full Tier-B ranges are still 0; DEX/pool coverage against a complete program universe was not measured; Dune is view-only and no export exists. The quality table records supported decoder counts and limitations without treating candidate instructions as swaps or pilot ranges as network coverage.

- [QC JSON](m2-06-data-quality-20261113-post-pilot-refresh.json), SHA-256 `9c1e2d8565738b1fc426da5711863743926bb5b8cf1fb5ae32956498f5244230`.
- [Quality-by-range CSV](m2-06-quality-by-range-20261113-post-pilot-refresh.csv), SHA-256 `5b9d14a63af14bc85d84ddd5538387368e3c7f40fe0938f98b87f054315dfbff`.
- The output filename uses the UTC generation date; the run was completed on the local date shown above.

Reproduce with the existing E-backed SIF; this reads saved artifacts only and submits no Slurm job:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py --run-label post-pilot-refresh
```

## M2-01 digest-erratum follow-up — 2026-11-14

The original M2-01 pilot report remains unchanged. A separately checksummed erratum rehashes the saved manifest and verifies that its contents agree with the saved QC/audit reports and all five Parquet outputs. This reconciles the earlier summary-field mismatch while retaining both original and corrected values in the provenance chain.

| Check | Result |
| --- | --- |
| Original report digest field matches saved manifest | No; preserved as recorded |
| Erratum recomputed digest matches saved manifest | Yes |
| QC and audit report checksums/content | Match |
| Parquet checks | 5/5 hash, byte-size, and row-count checks pass |
| Unresolved manifest digest mismatch after erratum | 0 |
| Full Tier-A / Tier-B samples | 0 / 0; still pending |
| DEX/pool universe coverage / Dune export | Not assessed / unavailable |

The new QC JSON retains `manifest_digest_matches=false` to show the original report discrepancy and adds `effective_manifest_digest_matches=true` plus `manifest_digest_erratum_verified=true` for the corrected provenance. The M2-06 status remains **Chờ kiểm chứng** because bounded pilots do not satisfy the full-sample or Dune/DEX requirements.

- [M2-01 erratum](../m2-01/alpenglow-boundary-pilot-manifest-erratum-20261114.json), SHA-256 `89641adbeb64d2da276e7284715ddc14851522afb6a791b7a36ed953ea8bc8ba`.
- [QC JSON](m2-06-data-quality-20261113-post-manifest-erratum.json), SHA-256 `b043b8b1b9b3bbd379383c8771ab318e901edd24ab8fd61f89612e7a502ac9bc`.
- [Quality-by-range CSV](m2-06-quality-by-range-20261113-post-manifest-erratum.csv), SHA-256 `6567883a70f9c207faa2fcd8d7ee4f17a2c496b8732e9d64dfd4f328629a66bf`.

Reproduce with the existing E-backed SIF:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/record_m2_01_manifest_erratum.py

wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py --run-label post-manifest-erratum
```

## Sequential Table 2 and decoder QC (2026-11-14)

The final saved-artifact QC was run twice. Both reports describe the same 14 quality ranges; their content is semantically identical after excluding only `generated_at_utc`. The range CSV SHA-256 is identical across both runs. The new Table 2 separates the M1-03 baseline, the bounded M2-01 pilot, the M2-02 sample clusters, and the M2-02 boundary buffers. It records slot missingness, transaction/instruction/candidate counts, decoder outcomes, provenance, and Parquet integrity without interpreting range presence as network coverage.

| Available dataset role | Ranges | Slots requested | Candidates | Decoded | Unsupported / failed / unknown / out-of-scope | Parquets verified |
|---|---:|---:|---:|---:|---:|---:|
| M1-03 baseline (not M2) | 1 | 2,000 | 524,728 | 1,319 | 522,931 / 400 / 4 / 74 | 5 |
| M2-01 bounded Tier-A pilot | 1 | 256 | 60,986 | 176 | 60,659 / 140 / 0 / 11 | 5 |
| M2-02 sampled pilot | 4 | 256 | 97,238 | 414 | 96,443 / 246 / 77 / 58 | 20 |
| M2-02 boundary buffers | 8 | 512 | 210,559 | 860 | 209,362 / 266 / 4 / 67 | 40 |

All 65 M2 Parquet outputs matched saved hash, byte-size, and metadata row-count checks. The 13 M2 `swaps.parquet` files were separately scanned and reconciled to 368,783 registered candidate instruction rows; the outcome counts reconcile in every range. This yields a DEX/product detail table with 133 range/product groups. The observed Raydium CPMM results are:

| M2 scope | CPMM candidate instructions | Decoded | Failed / unknown / out-of-scope | Decoded / CPMM candidates |
|---|---:|---:|---:|---:|
| M2-01 bounded pilot | 327 | 176 | 140 / 0 / 11 | 53.822630% |
| M2-02 sampled pilot | 795 | 414 | 246 / 77 / 58 | 52.075472% |
| M2-02 boundary buffers | 1,197 | 860 | 266 / 4 / 67 | 71.846282% |

The saved decoded CPMM rows have zero missing pool, input/output mint, and input/output amount fields. In these ranges, Raydium CPMM is the only protocol/product with decoded rows. Meteora, Orca, Pump.fun, and non-CPMM Raydium candidates are classified as unsupported by the current decoder; that does not mean they had no swaps. The percentages above are decoder yield within observed registered candidate instructions, not protocol-wide coverage. No complete DEX/pool denominator is available. M2-02 buffers remain separate from sample clusters.

M2-06 stays **Chờ kiểm chứng**. The full Tier-A epoch ranges and full 40-epoch Tier-B sample still have zero ranges/Parquets. Dune is view-only with no query export. Public-RPC spot checks are kept distinct from Dune and were not repeated by these offline scans. No CAR/snapshot was downloaded, no RPC was called, no HPC job ran, and the existing SIF was not rebuilt.

The unit suite passed twice (**33/33 each run**) in the existing `SolMEVBuilder` SIF. The DEX scanner passed twice; the CSV, Markdown, and JSON outputs were byte-identical. An independent PowerShell reaggregation matched all 13 per-range status totals, all three M2 role totals in Table 2, and every output checksum.

Reproduce the unit tests from the pipeline directory:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  --pwd /repo/research/solana/pipeline `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python -m unittest test_m2_06_dex_decode test_m2_06_table2 test_tier_b_pilot test_leader_schedule
```

The input QC is regenerated twice with separate output directories so neither report replaces another:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py `
  --output-dir research/solana/data/tmp/m2-06-qc-run1 --run-label seq-r1-20261114

wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py `
  --output-dir research/solana/data/tmp/m2-06-qc-run2 --run-label seq-r2-20261114
```

Reproduce the final Table 2 and DEX scan using the two saved QC outputs (repeat the commands with the `run2` input paths and `run10` / `run6` output directories for the second pass):

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_table2.py `
  --input /repo/research/solana/data/tmp/m2-06-qc-run1/m2-06-quality-by-range-20261114-seq-r1-20261114.csv `
  --qc-report /repo/research/solana/data/tmp/m2-06-qc-run1/m2-06-data-quality-20261114-seq-r1-20261114.json `
  --output-dir /repo/research/solana/data/tmp/m2-06-table2-run9

wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_dex_decode.py `
  --qc-report /repo/research/solana/data/tmp/m2-06-qc-run1/m2-06-data-quality-20261114-seq-r1-20261114.json `
  --quality-by-range /repo/research/solana/data/tmp/m2-06-qc-run1/m2-06-quality-by-range-20261114-seq-r1-20261114.csv `
  --output-dir /repo/research/solana/data/tmp/m2-06-dex-run5
```

Evidence: [sequential verification JSON](m2-06-sequential-verification-20261114.json), [Table 2 Markdown](m2-06-table2-pilot-20261114.md), [Table 2 CSV](m2-06-table2-pilot-20261114.csv), [per-range DEX decode CSV](m2-06-dex-decode-by-range-20261114.csv), and [per-range DEX decode Markdown](m2-06-dex-decode-by-range-20261114.md). The sequential report SHA-256 is `dea4721e331037e50d5a6b84f2ec062aeda51e7bb1c6dae7773fa7e08d9628c6`; Table 2 Markdown is `ad656d1358fd48b8b67116b0ddb27e4f58a9b24073966d9581bed961e8b53083`; DEX CSV is `63f61459bb9d7708dc1bfe8979fa801fa3e6029e4637534567d971810072dbaf`; DEX JSON is `05974604fe2201736efcef75edd73af2eec7ab655bf94d86814cdd47bbf596ab`. The reports and sidecars are committed; raw blocks and Parquets remain outside Git under the existing E: data store.

## Sequential QC refresh with e1020 pilot — 2026-11-14

Two additional offline QC passes include the newly double-validated e1020 128-slot engineering pilot as a separate M2-01 row. The quality table has 15 rows (one M1 baseline, two M2-01 pilots, four M2-02 sample ranges and eight buffers); all M2 QC hashes and row counts cover 14 ranges / 70 M2 Parquets. Table 2 has five role groups and the DEX decoder scans 14 ranges / 421,498 registered candidates. Run 1 and Run 2 produce identical quality CSV, Table 2 outputs, and DEX outputs.

The e1020 result is not labelled Alpenglow and is not an approved causal window. On that range the decoder reports 52,715 candidates: 73 decoded, 52,629 unsupported, 11 failed, 0 unknown, and 2 out-of-scope; decoded rows have no missing pool or input/output mint. DEX/pool-universe coverage remains unassessed, full Tier-A/Tier-B data are absent, and no Dune export exists. M2-06 remains **Chờ kiểm chứng**.

See [sequential validation report](m2-06-sequential-validation-20261114.md), SHA-256 `157ae6007e3f813ef34f9496bd9ba162799a57c031fdca3036d23df8e7496aa7`, and [machine-readable verification](m2-06-sequential-validation-20261114.json), SHA-256 `5a95c451ff12275c17d240353c373d12af4425da9a9f243429b6507cf6aa9752`. Run 1/Run 2 QC, Table 2, and DEX outputs are retained in separate evidence paths under this directory with SHA-256 sidecars. Raw block data and Parquets remain ignored under `research/solana/data/`.

## Supplemental e1064 source-coverage QC — 2026-11-17

The M2-03 e1064 pagination difference was checked against official Solana mainnet finalized `getBlocks`. The 590 Old Faithful-only slots form 125 contiguous ranges; all **590/590** were returned, with no duplicate, unlisted, or range-mismatch slots. These are confirmed block slots and must not be classified as skipped. This supplements source-coverage QC only; no Parquet, Table 2, decoder output, or row counts were changed because the disputed slots lie outside the existing 256-slot e1064 M2-01 pilot.

The prior independent pagination audit counted 430,364 unique ValidBlocks slots and 430,954 Old Faithful indexed block slots. The new comparison establishes that the 590-slot gap is not a skipped-slot set. The internal ValidBlocks source/API omission cause remains unknown. `getBlocks` supplies slot indices, not transaction payloads or leader assignments.

| Source/evidence | SHA-256 | Check |
|---|---|---|
| ValidBlocks/Old Faithful difference CSV | `cebecf3abf048eabc69314280f0256108c0897d8ac0dc11fd528b039b5180455` | 590 unique target rows |
| M2-03 finalized RPC sweep | `93899b23e42f0bbf6b03b9b0e062e97b1b5272f876b781808cdee190bc84a74c` | 125/125 ranges; 590/590 confirmed slots |
| M2-03 independent offline check | `2ba50dee47b578b947862f412eea6560368e9839902f15b439c9c4145dc90471` | PASS |
| M2-06 source-reconciliation addendum | `8a171e96e23a1b74eacc517d776317fb8c508146f975bca3f68d80848224260d` | Python 3.11.9 independent recheck PASS |

See [machine-readable M2-06 reconciliation](m2-06-m2-03-e1064-slot-source-reconciliation-20261117.json) and [M2-03 evidence details](../m2-03/README.md). M2-06 remains **Chờ kiểm chứng**: full Tier-A/Tier-B, complete DEX/pool denominators, and Dune export are absent. The original M2-06 Definition of Done and task status are unchanged.

## Offline Alpenglow vote-summary cross-check — 2026-11-17

A reproducible offline checker compares the M2-01 PRE/POST vote-decomposition summary with the M2-06 quality-by-range row for the same bounded e1064 pilot. The results agree on 256 requested slots, 244 produced blocks, 12 absent slots, zero fetch errors, and 173,485 raw transactions. All 17 arithmetic, row-consistency, and checksum checks pass; a second run produced byte-identical JSON and Markdown, and an independent PowerShell aggregation confirmed the slot/block/transaction totals and classification arithmetic.

This is a cross-report consistency check, not an independent reread of Parquet, raw blocks, or RPC. No dataset, Table 2, or original M2-06 row was changed. The historical `manifest_digest_matches=false` remains recorded; the effective digest and erratum are verified. M2-06 stays **Chờ kiểm chứng** because full Tier-A/Tier-B data, the complete DEX/pool denominator, and a Dune export are still absent.

Reproduce from the repository root with Python 3.11+:

```bash
python research/solana/pipeline/evidence/m2-06/m2-06-alpenglow-vote-summary-crosscheck-20261117.py
```

Evidence: `m2-06-alpenglow-vote-summary-crosscheck-20261117.py`, `.json`, and `.md`; each has an adjacent SHA-256 sidecar.
