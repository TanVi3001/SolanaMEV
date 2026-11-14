# M2-01 local chunk + Google Drive feasibility audit

**Audit date:** 2026-11-14
**Scope:** read-only review of M2-01, S-01, M1-05 and repository evidence at `9abf1e603c5317f49fc697b4b330084a15c619c8`.
**Actions:** no CAR/HTTP collection, RPC, Drive upload, HPC job, deletion, Notion edit, or research-status change was performed. The companion JSON is a draft manifest for an already collected local pilot only.

## Decision summary

| Gate | Decision | Evidence / reason |
| --- | --- | --- |
| Old Faithful remote range source | **GO for bounded range reads** | Six source preflights passed CAR metadata/header/root, slot-index checks and HTTP range availability; the existing 256-slot e1064 pilot used remote HTTP ranges. None of this rehashes a full CAR body or proves full-epoch completeness. |
| Local processing of one 2,000-slot range | **GO, one range at a time** | M1-05 measured 1.767 GB compressed block responses + 1.265 GB Parquet per 2,000 slots. With the existing 25% planning margin, reserve about 3.791 GB (3.53 GiB) for the range. Current E: free space is 30,576,889,856 bytes (28.477 GiB). |
| Existing J1 range execution | **GO with limits** | `j1_jobs.py` plans bounded ranges, checkpoints units, retries failed units, verifies completed range manifests/QC/checksums and publishes range results atomically. The configured default is 10,000 slots/range, which is not the conservative size recommended here. |
| Automatic Drive transfer and resume | **NO-GO today** | No Drive uploader, OAuth/token configuration, destination folder, quota check, or upload journal is present in the project. No upload permission was tested. |
| Full-epoch completeness/QC aggregation | **NO-GO today** | QC is produced and verified per range. The J1 CLI has `plan`, `count`, `pending-ids`, and `run-unit`; it does not provide a final six-epoch/full-epoch aggregator that checks all expected ranges, global duplicates and final completeness/provenance. `audit_m2_02_pilot.py` is specific to its fixed 768-slot Tier-B pilot and is not a full Tier-A finalizer. |
| End-to-end full Tier-A on local E: + Drive | **NO-GO until the operational gaps are closed** | Per-range local execution is feasible, but the uploader, storage/quota evidence, range-retention workflow and final full-epoch QC are missing. This is an engineering/data-capacity gate, not an additional administrative research-approval step. |

M2-01 remains `Chá» kiá»ƒm chá»©ng`. The two original Notion DoDs are unchanged and neither is met for the full Tier-A collection.

## Scope and research record

M2-01 lists six Tier-A candidates: e854, e1020, e1024, e1037, e1053 and e1064. S-01 verifies the four SIMD-0525 effect boundaries (e1020/e1024/e1037/e1053) and Alpenglow consensus beginning at slot 459,653,000 in e1064. e854 maps the 2025-09-25 announcement into an epoch; validator-level BAM adoption remains **unknown**, so e854 must not be described as a treated/control boundary. That uncertainty is provenance/context, not a reason to insert another administrative approval gate.

Use **Research Design Approval v1** as the record of the selected technical window/estimand choices, as requested. This audit does not reopen those choices. Before generating the executable full-epoch job plan, copy the recorded windows into the machine-readable source plan and retain a hash/reference to that version. The repository's `tier-a-draft-alternatives-20261114.json` still says `selected_option: null`; reconcile that config record to Research Design Approval v1 as a technical synchronization step, not as a request for another approval.

## What must be retained versus the remote source

The M2-01 DoDs require real Tier-A data for the exact milestone windows plus a completeness/provenance report. The durable research dataset should therefore contain, for every selected window and range:

- all five derived Parquet tables produced by the current parser (`slots`, `transactions`, `instructions`, `swaps`, `errors`), with schema/parser version, row counts and SHA-256;
- the per-range manifest and QC, source-index digest, requested/present/skipped/error counts, and the raw-response hashes/checkpoint summary;
- a full-window/full-epoch completeness report that reconciles all ranges and flags gaps, skips and errors;
- the code/config/version references and the upload/restore checksums.

The multi-hundred-GB Old Faithful CAR body need not be copied to E: or Drive for this plan. Keep its stable source URL, epoch, CAR CID, published SHA-256, size/ETag when available, header/root check, slot-index URL/hash, exact range and retrieval timestamp in each manifest. The six published CAR sizes total 4,445,303,523,157 bytes (4.445 TB); they were measured from metadata, not downloaded or locally rehashed. Remote referencing preserves the original M2-01 dataset DoD while avoiding a local CAR mirror. If later requirements explicitly demand independent raw-response retention, budget that as a separate storage scenario rather than silently changing the dataset scope.

Raw compressed `getBlock` responses are useful as short-lived checkpoints and for retrying the current range. The current pipeline stores and hashes them locally. A later Drive retention policy may either archive these compressed responses (larger quota requirement) or retain their checksums and regenerate them from the content-addressed Old Faithful source. Do not delete any current artifacts as part of this audit.

## Pipeline capability audit

| Capability | Current implementation | Full Tier-A implication |
| --- | --- | --- |
| Chunk/range planning | `j1_jobs.py` compiles source windows into deterministic bounded ranges; default `unit_slots=10,000`, configurable. | Supports partitioning; use 2,000-slot units initially to match the measured storage pilot and reduce risk on E:. |
| Per-slot checkpoint and replay | `run_pilot.py` appends/fsyncs checkpoint records, verifies compressed and uncompressed response hashes, skips valid cached responses, and processes each decompressed response one at a time. | Supports restarting an interrupted range when its range-specific raw checkpoint is retained. |
| Retry | Per-block requests use bounded exponential backoff (default four attempts); `j1_jobs.py run-unit` has a resumable unit checkpoint and default three attempts. | Failures are visible and retryable; retry exhaustion must remain a failed/incomplete range in final QC. |
| Idempotency | J1 plan is content-hashed; an existing complete range is verified and returned as `already_complete`; locks prevent duplicate unit workers; staged range output is atomically published. | Good at range level. It does not itself make a Drive upload idempotent. Completed raw checkpoints and Parquet ranges stay on E:, so range chunking alone does not bound steady-state disk use. |
| Range QC | Requested slots, produced/skipped slots, fetch errors, block-index agreement, unique signatures, Parquet row counts/schema/hash and logs are checked per range. | Proven in pilots, not yet aggregated across all full-epoch ranges. Global duplicate checks and final coverage reconciliation are still needed. |
| Drive uploader | No project code or credentials/config found. | Implement later as a separate bounded uploader with resumable transfer and a durable local upload journal. |
| Full-epoch finalizer | No final aggregate command in the current J1 CLI. | Add before claiming DoD 2: exactly cover the Research Design Approval v1 windows, no gaps/overlaps, reconcile all range QC, and publish a final completeness/provenance report. |

## Measured resource data versus projections

### Measured locally (M1-05)

The audited M1-05 pilot covered 2,000 slots in e1064. It retained 1,767,291,423 bytes of gzip block responses and wrote 1,265,436,164 bytes across five Parquets. It processed 1,988 blocks and accounted for 12 skipped slots. Fetch/decode took 4,392.34 seconds (73.206 min; 27.32 requested slots/min) with eight fetch workers. Cached replay took 949.15 seconds (15.82 min), used 612.29 CPU-seconds and reached 1,075,204 KiB peak RSS (1.0254 GiB). These are measurements from one pilot, not a full epoch.

The separate existing 256-slot M2-01 e1064 pilot has 150,822,787 bytes of raw-range/checkpoint artifacts and a 106,097,531-byte derived run directory. Its rerun evidence records 256 requested slots, 244 produced blocks, 12 indexed skips, zero fetch errors, and five Parquets whose hashes/row counts reconciled. It is the source for the draft rehearsal manifest; it is not a newly collected or sliced dataset.

### Planning estimates (not measurements)

Use the measured 2,000-slot pilot as the initial chunk envelope:

| Resource for a 2,000-slot range | Bytes | Meaning |
| --- | ---: | --- |
| Compressed raw responses | 1,767,291,423 | Measured on the M1-05 pilot |
| Five Parquets | 1,265,436,164 | Measured on the M1-05 pilot |
| Raw + Parquet | 3,032,727,587 | Measured combined pilot outputs |
| With 25% planning margin | 3,790,909,484 (~3.53 GiB) | Estimate; margin is not measured variance |
| RAM reserve per concurrent lane | 2.0508 GiB | Planning reserve = 2 Ã— measured cached-replay peak RSS; use one lane initially |

The decompressed pilot JSON total was 8,886,614,570 bytes over all responses; `run_pilot.py` does not persist that as a second full-window temporary dataset. It processes cached responses one at a time. Temporary Parquet staging and filesystem overhead were not separately benchmarked, so keep additional free space rather than treating 3.791 GB as an exact upper bound.

For six full epochs (2,592,000 requested slots), linear pilot extrapolation gives:

| Retention scenario | Six-epoch estimate | Status |
| --- | ---: | --- |
| Derived Parquet + manifests only, with 25% margin | 2.050 TB | Projection; requires enough Drive quota and independent raw-source retrievability |
| Compressed raw responses + Parquet, with 25% margin | 4.913 TB | Projection; one retained copy |
| Full CAR body mirror alone | 4.445 TB | Measured metadata `Content-Length` sum; no body download |

The current E: free space is 30,576,889,856 bytes (28.477 GiB), measured read-only during this audit. It can stage one conservative 2,000-slot range by the pilot estimate, but it cannot retain full Tier-A Parquet or all raw+Parquet outputs. A 10,000-slot range, the J1 default, extrapolates to about 18.96 GB including 25% margin; that has not been benchmarked and leaves less room for temporary files. Use `unit_slots=2,000`, `max_ranges_per_unit=1`, and one active range initially. For a future run, a conservative space gate is at least two chunk envelopes plus a 10-GiB fixed reserve; the current free space passes that planning gate, but it must be rechecked before each run.

J1 currently publishes a range into its final local directory and retains both raw checkpoints and Parquet output. To make the full run fit over time, a later bounded orchestrator must process one range, upload and remotely verify it, write the receipt to its local resume journal, and only then apply the agreed retention rule to that newly produced range. No existing data should be removed as part of this audit.

### Drive object layout and integrity plan

For a later authorized run, use one immutable Drive folder per epoch/range, e.g. `SolanaMEV/M2-01/design-v1/epoch=1064/range=459652872-459653128/`. Upload five Parquets, `manifest.json`, `qc.json` and a checksum file after the local range audit succeeds. With 2,000-slot chunks this means about 1,296 range folders and 10,368 objects for six full epochs; a single archive per range would reduce object count but add roughly one Parquet chunk of local packaging space. Keep the Old Faithful CAR as a remote source reference; do not upload its CAR body.

1. Generate deterministic names from design version, epoch, `[start,end)`, parser/schema version and table. Calculate local SHA-256 and MD5/size before transfer; write an atomic local upload-state record under `research/solana/data/tmp` (ignored by Git) with Drive file IDs and transfer progress. Never store OAuth tokens or resumable session URLs in Git.
2. Use Drive API resumable upload for each large file, with byte chunks aligned to 256 KiB. Persist the session URI only in the local ignored state file; Drive sessions expire after one week, so re-query/resume and restart a new session if expired.
3. On retry, look up the deterministic object name in the target folder. If size and checksum match, mark it already complete; if the name exists with a different checksum, stop and report a conflict instead of overwriting silently.
4. Verify the returned Drive file ID, size and checksum metadata (`sha256Checksum` when available; otherwise compare Drive MD5 to the locally computed MD5). Upload the SHA-256 sidecar. For the small pilot rehearsal, download the files back as a stream and recompute SHA-256, then compare row counts/schema by reopening the restored Parquets.
5. Keep the current local chunk until the remote file checks and a restore check pass. Any later pruning of generated scratch must follow an explicitly documented retention policy; this audit does not delete data.
6. After all ranges upload, download/reopen a deterministic sample and run the new full-window aggregator over the remote range manifests and QC. Publish the final report and a Drive inventory containing file IDs, bytes, hashes and coverage.

Google Drive's official API recommends resumable upload for large files and describes status-query/resume after interrupted transfers. Its file metadata exposes size and checksum fields for binary content. These are design references only; no credentials or writes were tested: [Drive resumable uploads](https://developers.google.com/workspace/drive/api/guides/manage-uploads), [Drive files metadata](https://developers.google.com/workspace/drive/api/reference/rest/v3/files).

## Conditions to establish before the full run

| Condition | Current state | Evidence needed |
| --- | --- | --- |
| Research window input | Research Design Approval v1 is the technical-choice record; no extra administrative gate is introduced. The repository's draft alternatives still have `selected_option: null`. | Sync the exact chosen window list/version/hash into the executable source plan. Keep e854 labelled as announcement-era candidate; BAM adoption remains unknown. |
| Source | 6/6 Old Faithful metadata/range preflights passed; one 256-slot pilot successfully read the source. Full CAR bodies were not downloaded/rehashed. | During collection, record source/index hash and per-range block/skip/error accounting; stop if range reads or index checks diverge. |
| Drive identity/permission | Unknown; no project OAuth setup or test upload. | Name the account and target folder, verify create/upload/read permissions without exposing credentials in chat or Git. |
| Drive quota | Unknown. | Verify available quota against at least the 2.050 TB derived-only Tier-A projection plus operational headroom. If retaining compressed raw responses, compare against 4.913 TB; no CAR mirror is included. |
| Upload bandwidth | Unknown. | Measure the existing 256-slot pilot transfer on the actual account/network; estimate end-to-end upload time before full collection. For scale, 2.050 TB takes a theoretical 45.6 hours at 100 Mbit/s (before protocol/availability overhead). |
| E: scratch | 30,576,889,856 bytes free now; one 2,000-slot chunk estimate fits. | Recheck before each run; enforce single active chunk and halt before the configured free-space reserve is crossed. |
| Upload recovery | No uploader or upload journal exists. | Implement resumable transfer, idempotent remote names, local state recovery, checksum validation and a small restore test. |
| Full-epoch completeness | Range QC exists; final aggregator does not. | Implement and independently verify no gaps/overlaps, complete requested-slot coverage, produced/skipped/error reconciliation, row totals, schema/parser consistency, global duplicate checks and provenance. |

## Original M2-01 DoDs

| Original Definition of Done | Status | What closes it |
| --- | --- | --- |
| Real Tier-A dataset and precise window for every milestone | **NOT MET** | Collect complete Tier-A data for every window recorded by Research Design Approval v1, including all six listed M2-01 candidate epochs as scoped. Current source preflight and bounded pilots are not full Tier-A. Do not classify e854 as BAM treated without validator-level adoption evidence. |
| Completeness and provenance report, flagging missing periods | **NOT MET for full Tier-A** | Run every chunk; aggregate manifests/QC; account for all requested slots as produced, indexed skips or unresolved errors; publish source, schema, parser, checksum and gap evidence. Pilot-level completeness only is already demonstrated. |

## Reproduction and evidence references

Read-only local checks used the existing repository and saved evidence; no tests or collection were run for this audit. Relevant files/commits:

- The draft JSON parsed successfully; the existing pilot manifest, QC and all five Parquet SHA-256 values matched the M2-01 rerun evidence. The evidence package's own `SHA256SUMS.txt` also verified successfully.

- `research/solana/pipeline/run_pilot.py`, `car_reader.py`, and `j1_jobs.py` at commit `9abf1e603c5317f49fc697b4b330084a15c619c8`.
- `research/solana/pipeline/evidence/m2-01/capacity-recheck-20261114.json` â€” current earlier capacity gate and M1-05 projections.
- `research/solana/pipeline/evidence/m2-01/alpenglow-boundary-pilot-20261113.json` and `m2-01-rerun-verification-20261114.json` â€” existing pilot/QC/rerun evidence.
- `research/solana/validation/m1-05-storage-measurement-20261113.json`, `m1-05-resource-benchmark.json`, `m1-05-m2-resource-estimate.json`, and `m1-05-tier-a-car-sizes-20261113.json`.
- `research/solana/validation/protocol-timeline-20261113.json` and `m2-01-research-design-decision-sheet-20261114.md`.
- Notion pages: [M2-01](https://app.notion.com/p/41696678cf8c81a1b6aafe6454935450), [S-01](https://app.notion.com/p/41696678cf8c81009aa6e46365d04491), [M1-05](https://app.notion.com/p/41696678cf8c8165820fe59d35c43456).

Companion draft: [`streaming_backup_chunk_trial_draft.json`](streaming_backup_chunk_trial_draft.json). Its paths are relative to the repository. It is not an upload command and does not authorize collection.

## Current capacity and Drive recheck — 2026-11-14

This is an additive read-only recheck after the original plan. It does not replace the earlier capacity snapshot or rerun any pilot.

| Item | Current evidence | Decision |
|---|---|---|
| Free space | C: 3,235,594,240 B; D: 22,800,986,112 B; E: 29,498,458,112 B (27.47 GiB) | The planning gate `2 × 3.791 GB + 10 GiB` requires 18,319,237,208 B; E passes for staging a bounded range with headroom. Temporary Parquet staging overhead was not measured, so this is not a peak-disk guarantee. |
| 2,000-slot chunk | M1-05 measured 1,767,291,423 B compressed block responses + 1,265,436,164 B Parquet = 3,032,727,587 B. The 25% margin envelope is 3,790,909,484 B. Cached replay peaked at 1.0254 GiB RSS; use a 2.0508 GiB planning reserve for one concurrent lane. | **GO for bounded single-range local staging**, after a fresh free-space check and one active range at a time. |
| Full Tier-A footprint | Six-epoch projection: 2,050,006,585,680 B Parquet-only with margin, or 4,913,018,690,940 B with compressed responses retained. Six CAR `Content-Length` values sum to 4,445,303,523,157 B; those CAR bodies remain remote. | **NO-GO for local full-epoch retention**. Remote CAR references preserve provenance without copying the full CAR; they do not replace the required Parquet dataset or completeness report. |
| Drive folder access | A metadata-only lookup through the currently connected Drive connector returned HTTP 404 for the configured folder. | **Not verified**. This may be a different account or an invalid/inaccessible ID; it does not prove the folder was deleted. No upload or folder write was attempted. |
| Drive quota / bandwidth | No storage-quota value or transfer measurement is available from the read-only checks. | **Unknown**; do not infer from account type or previous test-file upload. |
| Existing backup utility | A sibling backup workspace exists, but its present filter policy excludes `.car`, `.parquet`, and `research/solana/data/raw` / `derived`. It is not an M2 uploader. | **Not usable for this M2 data path as configured**; a scoped uploader and upload journal are still needed. |
| Design record | No dedicated `Research Design Approval v1` artifact was found in the repository or scoped Notion/Drive title searches. The tracked alternatives file still has `selected_option: null`; the S-01 decision sheet leaves the primary outcome/window choices unresolved. | No extra administrative approval step is introduced. If the group already chose these technical values elsewhere, sync that exact version/hash into the executable manifest instead of guessing. |

### GO / NO-GO summary

- **GO:** Old Faithful remote HTTP-range reads and the existing J1 per-range planner/checkpoint/retry/idempotency path, limited initially to one 2,000-slot range at a time.
- **NO-GO:** Full Tier-A collection with the current implementation. The 6-epoch Parquet forecast is far above E: capacity; the M2-specific Drive permission/quota and uploader are unverified/missing; the full-window completeness finalizer is absent; and the exact technical design record is not synchronized into the executable source plan.
- **Can local + Drive meet the two original M2-01 DoDs?** Potentially, by processing and remotely verifying one range at a time, but **not demonstrated yet**. The real full Tier-A dataset and full-window completeness/provenance report remain missing. Both original DoDs remain **NOT MET**, and Notion remains `Chờ kiểm chứng`.

The six candidate epoch CARs can remain remote inputs identified by stable URL/CID, published checksum, size, slot-index hash, and exact retrieval ranges. The durable output still needs all five Parquet tables per range plus per-range manifest/QC/checksums and a full-window report. The raw-response retention scenario remains a separate quota/retention decision; this audit does not assume deletion of any existing or future output.

No collection, full CAR read, RPC call, HPC job, Drive upload, deletion, or Notion status change was performed. Machine-readable figures and the lookup boundary are in [`capacity-drive-recheck-20261114.json`](capacity-drive-recheck-20261114.json).
