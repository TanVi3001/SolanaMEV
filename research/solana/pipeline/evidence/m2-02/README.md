# M2-02 — Tier-B sampling plan and source preflight

## State

### Current state as of 2026-11-14

The frozen sampling plan still passes its 40/40 source preflight. A bounded real-data pilot has now collected all 12 pilot windows across four time strata: 4 sampled clusters and their 8 manifest-adjacent boundary buffers, totaling 768 requested slots. The local pilot audit passed, and an independent public-RPC spot-check matched 4/4 sampled blocks. This does **not** complete M2-02: the approved 40-epoch Tier-B Parquet has not been collected, S-01 design approval is still open, and S-05 HPC quota/access is unverified. Keep the Notion status **Chờ kiểm chứng**.

### Historical state recorded on 2026-11-13

**Sampling plan and source preflight: 40/40 passed. Tier-B block/Parquet collection: not started.** The Notion task remains **Chờ kiểm chứng** because the deliverable is a Parquet sample and the S-01/S-05 gates are still open.

## Sampling frame and realized rate

The requested UTC interval is `[2025-02-01, 2026-12-01)`. On 2026-11-13 the finalized RPC reported epoch 1085. The epoch containing the start date (735) is only partially inside the interval, so the plan begins with the next complete epoch, 736. It samples from the 349 complete epochs 736–1084 and is truncated before the incomplete current epoch.

The frozen draft design uses seed `20261113`, namespace `SolanaMEV-M2-02-v1`, SHA-256 rank without replacement, and four chronological equal-epoch-count strata. Ten epochs are selected per stratum. Inside each selected epoch, 675 of 6,750 clusters are selected, where each cluster is 64 slot positions. This is exactly 10% of slot positions within the 40 selected epochs: 27,000 clusters or 1,728,000 sample slots.

Because the epoch stage selects only 40 of 349 eligible epochs, the realized coverage over the **entire eligible frame** is 1,728,000 / 150,768,000 = **1.1461%**, not 10%. The report records both the within-selected-epoch rate and the full-frame rate. Epoch-level and cluster-level inclusion probabilities are recorded separately and their product is the per-slot inclusion probability for weighting.

One adjacent 64-slot cluster is added on each side of each sampled contiguous run when it is outside the sample. These buffers total 46,185 clusters / 2,955,840 slots and are excluded from the sample denominator. The J1 plan contains 73,185 non-overlapping 64-slot windows in 625 units, capped at 10,000 slots and 128 ranges per unit.

## Source and local-storage checks

All 40 selected Old Faithful sources passed sidecar, content-length, CARv1 root CID, HTTP range, and slot-index checks. The indexes total 172,516,370 bytes; some were already present locally and reused. The retry of epoch 1059 passed after its first index request timed out. Index rows are block-presence entries; an absent slot-index row is not classified as an archive omission or skipped slot.

No CAR body or raw block response was downloaded. No Parquet was generated and no Slurm job was submitted. This run used 32,751,616 additional bytes on E; 32,852,631,552 bytes remained free at the end. The validated index total is larger than the incremental disk use because pre-existing indexes were reused.

The M1-05 linear estimate with its provisional 25% margin projects raw plus Parquet storage at 3,275,345,793,960 bytes without buffers and 8,878,006,738,184 bytes with buffers. These are projections, not measured M2 storage or proof of UIT capacity.

## Artifacts and checksums

- This source/provenance report: [`tier-b-sampling-manifest-20261113.json`](tier-b-sampling-manifest-20261113.json), SHA-256 `365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f`.
- Source-window manifest on the E-backed ignored data filesystem: `data/raw/m2-02/tier-b-source-windows.json`, SHA-256 `b14de7a0fbab358ef23d091a902609f7a51f7e0c2e0f991c8205b78c8ac39a62`.
- J1 job plan on the E-backed ignored data filesystem: `data/raw/m2-02/tier-b-job-plan.json`, plan SHA-256 `5330cf8f104a94b96ea07ecb5dddaf6b1893cf41310b728b5084a44ef75cec6b`.
- Per-epoch source configurations: `pipeline/configs/m2-02/epoch-<epoch>.json`; every path and SHA-256 is listed in the report.
- Slot indexes and per-epoch preflight checkpoints remain under ignored `data/raw/` and are not committed.

## Reproduction

From PowerShell, run the existing E-backed WSL2/Apptainer image. The command validates public sources and compiles the plan; it does not collect CAR bodies or Parquet.

```powershell
wsl -d SolMEVBuilder -- bash -lc 'apptainer exec --cleanenv --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana --env PYTHONDONTWRITEBYTECODE=1 --env TMPDIR=/work/solana/data/tmp --env TMP=/work/solana/data/tmp --env TEMP=/work/solana/data/tmp /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif python /work/solana/pipeline/tier_b_sampling.py --data-root /work/solana/data'
```

The script reuses prior source checks only when the report, source configs, and slot indexes match their checksums. Add `--refresh-source-preflight` to contact every source again.

## Remaining gates and interpretation limits

- **S-01:** the four strata are time quartiles, not verified protocol treatment windows. The partial start epoch is excluded. Do not treat this draft selection as a frozen causal design.
- **S-05:** UIT SSH/VPN, quota, Slurm, storage, and GPU/MIG capacity remain unverified. No HPC work is authorized by this local source preflight.
- There is no complete 40-epoch Tier-B dataset or DEX/leader distribution comparison yet; the 12-range / 60-file pilot is only a pipeline check. Cluster sampling can miss cross-window activity; buffers are retained for later boundary checks but are not observations in the sampling denominator.
- If the research requirement means 10% of every slot in the full 349-epoch frame, this plan does not satisfy that interpretation. It applies 10% within each of 40 sampled epochs and reports the resulting 1.1461% frame coverage explicitly.

Accordingly, M2-02 is **Chờ kiểm chứng**, not complete.

## Bounded real Tier-B pilot (2026-11-14)

### Frozen sample selection

The pilot plan is deterministically derived from the existing seed `20261113`, the unchanged 40-epoch manifest, and its checksum-pinned source-window plan. It takes the first selected epoch and first eligible sampled cluster in each time stratum, then includes both 64-slot boundary buffers already present in the manifest. The selected tuples are:

| Stratum | Epoch | Sample cluster | Buffer clusters |
|---|---:|---:|---:|
| q1 | 741 | c5 | c4, c6 |
| q2 | 835 | c9 | c8, c10 |
| q3 | 911 | c47 | c46, c48 |
| q4 | 1000 | c15 | c14, c16 |

This is a pipeline-validation subset, not an independent inferential sample. The pilot contains 4 sample clusters / 256 sample slots and 8 buffer clusters / 512 slots. Buffers have null inclusion probabilities and do not enter the sample denominator.

### Collection and QC

Old Faithful `faithful-cli` v0.7.34 served the selected CAR ranges using HTTP Range access; no whole CAR was downloaded. For each requested window, the runner checked the source CAR CID, published SHA-256 record, CAR header/root CID, source slot index against `getBlocks`, and generated the five typed Parquet outputs with checkpoint and range manifests.

| QC measure | Result |
|---|---:|
| Planned / processed slot positions | 768 / 768 |
| Present blocks / skipped slots / fetch errors | 761 / 7 / 0 |
| Transactions / unique signatures | 1,112,578 / 1,112,578 |
| Instructions | 3,748,850 |
| Registered pool/curve instruction candidates | 307,797 |
| Parse/QC errors | 0 |
| Completed J1 ranges / output Parquet files | 12 / 60 |
| Parquet rows: slots / transactions / instructions / swaps / errors | 768 / 1,112,578 / 3,748,850 / 307,797 / 0 |

All 12 range manifests were checked for schema `1.1.0`, parser version, cohort/cluster metadata, per-table row counts and SHA-256. The independent audit also re-read all 768 slot rows, all transaction signatures and indices, all 12 checkpoint files, and the compressed plus decompressed hashes of every present raw block. The seven skipped positions were absent from the source slot index; none were converted to fetch errors. There were no duplicate transaction signatures within or across pilot ranges.

### Checkpoint/resume evidence

For sample range e741:c5, the first run was intentionally stopped after two present blocks. A later user interruption stopped a resume attempt after additional responses had been checkpointed. The final J1 attempt loaded those saved responses, fetched the remaining slots, and completed the range with `status=done`, 64 requested slots, 57 present blocks, 7 skipped positions, and 0 fetch errors. J1 recorded three attempts and atomically published the validated final range. The partial attempts are preserved under the ignored `.staging` directory for audit; they are not used as dataset outputs.

### Independent public-RPC spot-check

One present block from each sampled cluster was queried with `getBlock` on `api.mainnet-beta.solana.com`. All four matched the local block's transaction count and ordered signatures; the first transaction fee and execution status also matched in all four. The public `getBlock` response did not echo a slot field, so the report records the requested slot and notes that slot identity is based on the returned block object for that requested slot. This spot-check is not a full-window comparison.

### Inclusion probabilities and interpretation

For q1–q3, epoch inclusion is `10/87`, within-epoch cluster inclusion is `0.1`, and the pilot sample cluster has overall inclusion probability `1/87` (inverse-probability weight 87). For q4, the corresponding values are `10/88`, `0.1`, and `1/88` (weight 88). These are the full-design probabilities; the purposive four-cluster pilot itself should not be used to estimate population prevalence or uncertainty.

The two-stage design estimates with inverse-probability weights over the specified eligible frame; variance estimation must retain epoch and cluster structure. Correlation among slots within a cluster affects uncertainty. Rare events, activity spanning unsampled clusters, and cross-slot MEV may be missed. The 10% rate applies within the 40 selected epochs and corresponds to 1.1461% of the 349-epoch frame. No DEX/leader coverage or event prevalence is claimed from this pilot.

### Local resources and reproducible evidence

The pilot was processed sequentially on local WSL2/Apptainer with all project data directed to E:. E: had 32,515,584,000 bytes free before the pilot and 31,309,430,784 bytes after; net change was 1,206,153,216 bytes (about 1.123 GiB). The 5 GB manual stop threshold was not reached. The measured pilot output trees used 1,205,574,190 bytes, mostly 657,275,999 bytes of raw block/checkpoint data and 542,499,366 bytes of completed J1 range outputs. An M2-specific peak RSS/CPU measurement was not captured; the existing M1-05 cached-replay measurement is reference context only. No package install, SIF rebuild, or HPC run was performed.

Evidence files:

- [`tier-b-pilot-plan-20261114.json`](tier-b-pilot-plan-20261114.json), SHA-256 `b8d18afdc3e4036fa578b088a588d5a570aaeaba2986d604b61757e0fffddfdb`.
- [`tier-b-pilot-audit-20261114.json`](tier-b-pilot-audit-20261114.json), SHA-256 `19a2eb16c046950bfc92a40a4e6e33ead59d1ac545101fa98f3bef7f13497f70`.
- [`tier-b-pilot-rpc-crosscheck-20261114.json`](tier-b-pilot-rpc-crosscheck-20261114.json), SHA-256 `e552bea54e05d51fd2fead14a1dd32df12f95a4537cf0ef404581f917095d283`.
- [`tier-b-pilot-resource-usage-20261114.json`](tier-b-pilot-resource-usage-20261114.json), SHA-256 `2c267f1ef200b1b8334b4f7ddd3630e69eebc67bb3b42a0fd927c944facba62d`.

Raw responses, checkpoint files, and Parquet remain under the ignored `research/solana/data/` tree and are not committed. Only the small deterministic plan, audit summaries, code, tests and documentation are versioned.

### Definition of Done assessment

| Criterion | Pilot result | M2-02 gate |
|---|---|---|
| Frozen plan and sampling metadata integrity | Manifest/source checksums and J1 plan hash validated; pilot plan reproduces from frozen inputs | Pilot pass |
| Approved research sampling design | S-01 approval is not evidenced | Open |
| Complete Tier-B Parquet for 40 selected epochs | Only 12 pilot windows / 768 slots collected | Open |
| Completeness, provenance and QC | Passed for the bounded pilot; not the full planned dataset | Partial |
| Weights, cluster bias and rare-event limitations | Documented for the two-stage design and this non-inferential pilot | Documented for pilot |
| Independent RPC check | 4/4 sampled block checks matched transaction count/order, fee and status | Pilot pass |
| S-05 HPC quota / access | Not verified; no job submitted | Open |

M2-02 remains **Chờ kiểm chứng**. Do not start full 40-epoch collection until the research window/design is approved and capacity is assigned; this pilot is not the full Tier-B deliverable.

## Offline revalidation addendum (2026-11-14)

The existing pilot was rechecked locally without refreshing Old Faithful preflight, calling RPC, or collecting more data.

- Added seven standard-library unit tests in [`test_tier_b_pilot.py`](../../test_tier_b_pilot.py). They cover deterministic selection across four strata, the two-stage sample probability, explicit sample/buffer metadata, and rejection of duplicate windows, missing buffers, wrong probabilities, and incorrect cohort metadata. Command: `python -m unittest discover -s /work/solana/pipeline -p "test_*.py" -v` inside the pinned Apptainer image. Result: **7/7 passed**.
- Re-ran the existing `smoke_j1_jobs.py` control-flow smoke on E:. All 12 checks passed, including retry/resume, completed-unit idempotency, independent unit completion, and atomic output checks. It used synthetic control-flow fixtures only; it made 0 RPC calls, submitted 0 Slurm jobs, and removed its temporary files.
- Re-ran `audit_m2_02_pilot.py` against the saved real pilot data. Result: **PASS**, with 768/768 slot positions, 12 ranges, 761 present blocks, 7 skipped positions, 0 fetch errors, 1,112,578 unique-signature transactions, 3,748,850 instructions, 307,797 candidates, and 0 validation errors. All summary and range-level results match the first committed audit except for the audit timestamp. The append-only repeat report is [`tier-b-pilot-audit-revalidation-20261114.json`](tier-b-pilot-audit-revalidation-20261114.json), SHA-256 `9c6ac3caef0e8199036e0f7c3091771109d76c1cd6912c7aec450ef3a04d8f27`.
- E: had **29.16 GiB** free when checked. This does not support the full planned collection: the existing M1-05 linear projection is about **3.275 TB** of raw-plus-Parquet data without buffers and **8.878 TB** with buffers. Those are projections, not M2 measurements or an HPC quota. M2 pilot peak CPU/RAM remains unmeasured.

This revalidation does not resolve S-01 design approval or S-05 capacity/access, and it does not produce the full 40-epoch Parquet. Keep M2-02 **Chờ kiểm chứng**. Full collection requires approved scope and an assigned storage/compute environment; no HPC or Slurm job was run.

### Row-metadata unit-test extension (2026-11-14)

Seven additional unit tests now exercise `run_pilot.tier_b_row_metadata`: sampled and buffer row mapping, null metadata for non-Tier-B rows, and rejection of inconsistent probability products, buffer flags, epochs, slot boundaries, and cluster lengths. The complete M2-02 unit suite now passes **14/14** in the pinned image. These are code tests only and do not add research observations or change the pilot audit.

### Full sampling-design reproducibility test (2026-11-14)

Added a no-RPC unit test that rebuilds the frozen design from the committed manifest inputs: the 349-epoch frame, seed `20261113`, four strata, 64-slot clusters, and 10% within-epoch fraction. It reproduces all 40 selected epochs, every selected/buffer cluster run, inclusion probability, and selected-cluster digest; then compiles and checks the 73,185 non-overlapping windows (27,000 sample clusters and 46,185 buffers). The complete suite now passes **15/15** in 1.553 seconds inside the pinned image.

## Sequential double-validation (2026-11-14)

The frozen M2-02 design and existing local pilot were checked twice without rebuilding the SIF, downloading CAR, fetching more blocks, calling RPC, or submitting HPC/Slurm work. All test scratch and temporary files were directed to `research/solana/data/tmp` on E:; E: had 31,094,857,728 bytes free before the checks and 31,094,804,480 bytes after.

- The frozen 40-epoch manifest remains seed `20261113`, 40 of 349 eligible epochs, four strata, and 675 of 6,750 clusters per selected epoch. **10% is the cluster fraction within the selected 40 epochs; the same design covers 1.1461318% of the complete 349-epoch frame.** The report validates the corresponding inclusion-probability products and keeps buffer inclusion probabilities null.
- The unchanged local pilot plan contains 4 sample clusters (256 slots) plus 8 adjacent buffers (512 slots), 768 slot positions total, 12 unique ranges and 8 completed J1 units. Buffer slots are excluded from the sample denominator.
- Run 1 and Run 2 each passed the complete unit suite (**22/22**), the synthetic checkpoint/resume smoke (**12/12**), and all 8 already-completed J1 unit checks covering 12 ranges. Completed-unit calls returned `already_complete`; range-manifest fingerprints stayed identical across both runs. Each range verification checked provenance/QC manifests, worker logs, every Parquet SHA-256, byte size, row count, and Tier-B metadata.
- Both deterministic plan rebuilds returned the existing frozen plan unchanged. Pilot audit and coverage remain PASS: 768/768 positions, 12 ranges, 761 present blocks, 7 source-index skips, 0 fetch/QC errors, and 0 duplicate signatures across ranges.
- Independent raw-chain RPC evidence remains 4/4 sampled blocks matched. This is a public RPC check, **not a Dune comparison**.
- The full 40-epoch Tier-B Parquet is still absent. S-01 approval and S-05 compute/storage access remain unverified, and full-sample DEX/leader coverage, design effects and rare-event sensitivity are not measured. Therefore M2-02 remains **Chờ kiểm chứng**.

Reproduction command from WSL2 (using the existing pinned image):

```bash
apptainer exec --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo \
  --pwd /repo/research/solana \
  --env TMPDIR=/repo/research/solana/data/tmp \
  --env TMP=/repo/research/solana/data/tmp \
  --env TEMP=/repo/research/solana/data/tmp \
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif \
  python /repo/research/solana/pipeline/verify_m2_02_sequential.py
```

Evidence:

- [`m2-02-sequential-recheck-20261114.json`](m2-02-sequential-recheck-20261114.json), SHA-256 `c51f120b5243159096f31ae5614286d61f7fcbe08f2df1111c00bc502960e91b`.
- Run 1 synthetic smoke, SHA-256 `093380233a94ab0c4d4aa8186e8ddb61392deff34e456c695aa53361b3998b69`; Run 2, SHA-256 `524e834333020722b1012e1129987b13ec482c9e81c988ed7f3ba5d93559e223`.
- The JSON checksum sidecar was independently recomputed with Windows `Get-FileHash`; it matches the report SHA-256. Raw pilot Parquet and block data remain local and are not committed.

## Independent frozen-manifest weight arithmetic — 2026-11-17

A standard-library-only audit of the frozen manifest passed 9 arithmetic checks; a separate PowerShell calculation passed 47/47 read-back checks. Per-slot inverse-probability weights are 87 for each of the first three strata and 88 for the fourth. Applied to the 1,728,000 sampled slots, they reconstruct the 150,768,000-slot eligible frame exactly. The 2,955,840 buffer slots remain excluded from the sample denominator. This is design arithmetic, not evidence that the full 40-epoch Parquet was collected or passed QC; M2-02 remains **Chờ kiểm chứng**.

See [`m2-02-manifest-weight-arithmetic-20261117.md`](m2-02-manifest-weight-arithmetic-20261117.md), [JSON report](m2-02-manifest-weight-arithmetic-20261117.json), and [independent audit script](../../audit_m2_02_sampling_weight_arithmetic.py). The report SHA-256 is recorded in its sidecar.

## Tier-B one-range preflight and local resource gate - 2026-11-17

### Correction to the initial plan-hash comparison

The first checkpoint compared the literal SHA-256 of the job-plan JSON file (`7c8a48e42bf496fabb8954bad5fed61f480ee5a5121f337d962bd455d536b04b`) with the frozen manifest's J1 `plan_sha256` (`5330cf8f104a94b96ea07ecb5dddaf6b1893cf41310b728b5084a44ef75cec6`). Those values use different definitions, so the reported plan mismatch was incorrect. The expected value is J1's canonical semantic hash, not a hash of the serialized JSON file. The plan was not modified.

Run 1 passed `j1_jobs.validate_plan` and `enrich_sampled_tier_b_range` against the unchanged frozen manifest and source windows. Run 2 independently recomputed the canonical plan hash and range ID with Python standard library only. The independent sample/buffer/weight check passed 6/6; a separate Windows PowerShell hash/read-back matched all three literal file hashes. The exact sample range is `sample-e741-c00020`, epoch 741, `[320113280,320113344)`, 64 sampled slots, not a boundary buffer. Its J1 range ID is valid: `r-455441b9302193db`. The enrichment assigns `cluster_id=e741:c20`, `is_buffer=false`, epoch probability `10/87`, within-epoch cluster probability `0.1`, and overall sampling probability `0.01149425287356322`, without changing the frozen manifest.

No output, checkpoint, or range lock exists for this range. No collection, CAR/RPC request, Drive upload, HPC/Slurm job, deletion, or overwrite was performed.

### Resource gate

At `2026-11-16T20:23:04Z`, E: had 27.282 GiB free and passed the 5 GiB minimum. C: had 1.881 GiB free and failed the conservative safety gate; free RAM was 1.876 GiB and failed the 2.05 GiB minimum. Process `TEMP` and `TMP` still pointed to `C:\TEMP`; the process-scoped E: helper exists. A repeated process scan excluding the checking PowerShell process found no active Solana ingest process.

**Decision: NO-GO for ingest.** The plan and sampled range are verified; the local C:, RAM, and temporary-directory gates are not. Keep the exact frozen range unchanged, and do not run it until those resource checks pass and the retention destination is ready. M2-02 remains `pending verification`.

Reproduce the frozen-input check with Python 3.11 after the git-ignored source-window and job-plan files are available locally. It is read-only and makes no RPC calls:

```powershell
py -3.11 -B research/solana/pipeline/evidence/m2-02/verify_tier_b_range_preflight.py
```

The verifier passed **9/9** checks twice with identical semantic JSON; a separate PowerShell SHA-256/read-back matched the manifest, source-window and job-plan file digests. It does not assess or override the separate resource gate.

Machine-readable record: [`m2-02-tier-b-range-preflight-gate-20261117.json`](m2-02-tier-b-range-preflight-gate-20261117.json); its SHA-256 is in the sidecar. This correction supersedes the initial hash-mismatch interpretation and does not change the sampling seed, frame, buffers, weights, or DoD.
