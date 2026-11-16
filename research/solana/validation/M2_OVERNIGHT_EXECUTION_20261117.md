# M2 Overnight Execution Report — 2026-11-17

**Window:** 2026-11-17 01:35 ICT (2026-11-16 18:35 UTC)
**Repository:** TanVi3001/SolanaMEV
**State before:** M2 = 2/6 complete; M2-04 and M2-05 complete.
**State after:** M2 remains 2/6 complete, Đang làm; no subtask status or original DoD changed.
**Execution result:** PARTIAL; no safe route to full Tier-A/B collection is currently open.

## Work completed in this checkpoint

### M2-03 — e1064 source reconciliation

The saved 590-row ValidBlocks/Old Faithful difference was verified against official Solana mainnet finalized getBlocks in its 125 exact contiguous ranges. All 590/590 target slots were returned; no duplicates, unlisted targets, or range mismatches were found. This establishes that these targets are confirmed block slots, not skipped slots. It does not explain the internal ValidBlocks listing omission.

The full 87,606-slot envelope attempt had timed out earlier; it was not retried. No CAR, snapshot, or HPC job was used. e1020/e1024 historical leader maps and full-frame mapping remain missing.

### M2-06 — supplemental source coverage QC

Added an offline, checksum-pinned source-reconciliation QC note. An independent Python 3.11.9 check passed; the JSON SHA-256 sidecar matches. Existing Table 2, Parquet, row counts, and decoder outputs were left unchanged because these 590 slots are outside the existing M2-01 pilot and no transaction payload was collected.

### M2-01 / M2-02 — read-only DoD review

- M2-01: reused the saved research design sheet and accepted pilot evidence; no pilot or test was rerun. Technical pilots/preflights remain accepted, but no Tier-A window is selected in the design evidence and no full Tier-A completeness report exists.
- M2-02: reused the frozen 40-epoch manifest and sequential validation. Seed 20261113, 40 epochs, 64-slot clusters, sample/buffer separation, weighting, resume, checksums, and pilot QC are already documented. No full 40-epoch Tier-B Parquet exists; no pilot/test was rerun.
- Neither branch had a safe, non-duplicative collection action available in this checkpoint. Full CAR/Tier-A/B collection was not started.

## Checks executed now

| Check | Result |
|---|---|
| e1064 RPC sweep evidence | PASS: 125/125 ranges; 590/590 unique target slots returned |
| Independent offline verification | PASS: saved verifier report confirms input hash, exact ranges and target membership |
| M2-06 report SHA-256 sidecar | PASS: matches 8a171e96e23a1b74eacc517d776317fb8c508146f975bca3f68d80848224260d |
| Git whitespace check | PASS: git diff --check exit 0 |
| Full unit suite / data pipeline | Not rerun; no code or dataset input changed for those suites |
| New collection / HPC job | Not run |

## HPC evidence boundary

The CPU and MIG outputs below were supplied by the user in this conversation; Codex did not connect to HPC or submit jobs during this checkpoint.

- User-provided CPU smoke: job 42466, COMPLETED, exit 0, smoke_status=PASS.
- User-provided MIG smoke: job 42471, FAILED, exit 6. The output showed an allocated MIG device, while the script validator reported that no MIG device was listed. Treat as validator failure / unresolved smoke, not proof of a missing allocation.
- User-provided environment discovery: Python 3.12.13 was available; Python 3.11, uv, Apptainer/Singularity were unavailable in the current login environment. Storage quota tooling was unavailable. Shared filesystem free space is not a personal quota.
- No Slurm, GPU, or HPC activity was performed by Codex in this checkpoint.

## M2 status by subtask

| Task | Current evidence | Remaining DoD / status |
|---|---|---|
| M2-01 Tier A | 6/6 source metadata/index preflight; bounded e1064 and e1020 pilots; replay/QC evidence retained | Full selected Tier-A windows and completeness report absent; design choice and long-term storage path unresolved. Chờ kiểm chứng |
| M2-02 Tier B | Frozen 40-epoch manifest; 768-slot pilot, 12 ranges/60 Parquets; sequential double validation and independent 4/4 RPC check retained | Full 40-epoch Tier-B Parquet and full-sample coverage absent. Chờ kiểm chứng |
| M2-03 Leader mapping | Three schedule pilots; 849/849 producer identities matched; e1064 590-slot difference narrowed to confirmed block presence in mainnet RPC | e1020/e1024 historical schedules and complete selected-frame mapping absent; ValidBlocks omission cause unknown. Chờ kiểm chứng |
| M2-04 BAM/client history | Existing acceptance evidence; BAM unknown kept distinct from false | Complete validator-level historical treatment may remain limited, but Notion baseline counts this subtask complete |
| M2-05 J1 pipeline | Existing acceptance evidence for checkpoint/resume/job-array controls | No regression found or rerun needed; Notion baseline counts this subtask complete |
| M2-06 Data QC | Existing pilot QC plus new e1064 source-coverage supplement | Full Tier-A/B range QC, complete DEX/pool denominator, and Dune export absent. Chờ kiểm chứng |

## Gate decision

**NO-GO:** full Tier-A/B collection and M2 acceptance. Local E: capacity recorded in prior evidence is far below projected full-epoch / full-sample storage; current research-window selection and durable M2 dataset retention are not evidenced. The 40-epoch Tier-B projections in saved evidence are estimates, not measured M2 totals. HPC does not remove these gaps: this checkpoint did not verify personal storage quota or a pinned compatible Python 3.11 / uv / Apptainer runtime on the cluster.

**Conditional GO:** offline validation of existing evidence remains safe. A new bounded collection is only eligible after a concrete approved range is present in the frozen manifest, current resource gates pass, and the destination/retention path has been verified. No change to GVHD scope or sampling design is proposed.

## Reproducibility and evidence hashes

| Artifact | SHA-256 |
|---|---|
| M2-01 research design decision sheet | 378b19c7dd6cba5a91db3fe42ba4c5ad8d78e83b0cdec4ff3c3b6cfa54078c4a |
| Frozen M2-02 sampling manifest | 365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f |
| M2-02 sequential recheck | c51f120b5243159096f31ae5614286d61f7fcbe08f2df1111c00bc502960e91b |
| e1064 ValidBlocks/Old Faithful diff input | cebecf3abf048eabc69314280f0256108c0897d8ac0dc11fd528b039b5180455 |
| Finalized RPC sweep report | 93899b23e42f0bbf6b03b9b0e062e97b1b5272f876b781808cdee190bc84a74c |
| Independent e1064 RPC check | 2ba50dee47b578b947862f412eea6560368e9839902f15b439c9c4145dc90471 |
| M2-06 source-reconciliation report | 8a171e96e23a1b74eacc517d776317fb8c508146f975bca3f68d80848224260d |

### Commits

- M2-03 source reconciliation: https://github.com/TanVi3001/SolanaMEV/commit/428063058ddf5c8836a39302af172eae714307c2
- M2-06 QC supplement: https://github.com/TanVi3001/SolanaMEV/commit/326f275a58d5d9c63ab69dfa6805f1af77287593

## Next executable action

Continue M2-03 only if a small historical source for e1020/e1024 leader mapping is identified; do not fetch the >110 GB snapshot artifacts. Otherwise keep that branch open and continue M2-01/M2-02 only from an already approved frozen window/sample and verified storage destination. Until then, preserve pilot evidence and do not launch full collection.

## Continuation checkpoint — 2026-11-17 (after commits 7eea72c and 6590508)

This is an additive checkpoint; the earlier report remains in Git history and its text above is preserved.

### Work verified since the prior checkpoint

- **M2-03:** Commit [`7eea72c`](https://github.com/TanVi3001/SolanaMEV/commit/7eea72cd5bc291f96ae68adcd9644301bf90ab1c) adds a bounded metadata-only check of `past-validators.json` for e1020/e1024. Two GCS metadata requests returned zero object-body bytes; each object’s size and MD5 matched the already audited predecessor `validators.json` object. This same-bucket alias check supplies no distinct stake-vintage or vote-to-node mapping evidence. The saved report/checksum readback matched. e1020/e1024 maps remain missing; the e1064 omission cause remains unknown.
- **M2-02:** Commit [`6590508`](https://github.com/TanVi3001/SolanaMEV/commit/6590508ef3a9d2e2e872fe460630d3a451b1a141) adds an arithmetic audit of the unchanged frozen manifest. The script passed 9 checks and separate PowerShell readback passed 47/47. It confirms 1,728,000 sampled slots, 2,955,840 buffer slots excluded from the sample denominator, a 1.1461318% fraction of the 150,768,000-slot frame, and stratum weights 87/88 reconstructing that frame. This is design arithmetic only; it creates no Tier-B data or Parquet.
- **M2-01:** The existing vote/non-vote analysis was not rerun. Its tracked package checksum list was independently checked now: 9/9 files match. On the saved e1064 pilot, PRE totals are 80,585 vote + 40,384 non-vote + 0 unclassified = 120,969 raw transactions; POST is 0 + 52,516 + 0 = 52,516. Non-vote failure rates are 23.08% and 39.14%; non-vote transactions per produced block are 325.68 and 437.63. This remains descriptive, bounded feasibility evidence, not full Tier A or causal inference. Commit [`9abf1e6`](https://github.com/TanVi3001/SolanaMEV/commit/9abf1e603c5317f49fc697b4b330084a15c619c8) contains the analysis.
- **M2-06:** Its existing source-reconciliation evidence in commit [`326f275`](https://github.com/TanVi3001/SolanaMEV/commit/326f275a58d5d9c63ab69dfa6805f1af77287593) already records 590/590 Old Faithful-only e1064 slots as finalized blocks across 125/125 ranges, with zero duplicates/unlisted/range mismatches and zero overlap with the M2-01 pilot. Table 2/Parquet were not changed; the internal ValidBlocks omission cause remains unknown.
- **M2-04/M2-05:** Notion continues to record both as `Hoàn thành`; no regression trigger was found, so their accepted checks were not repeated.

### Notion synchronization

The M2-01 page already records the full Alpenglow feasibility report and archive commit; its evidence README now records today’s 9/9 checksum verification. M2-02 and M2-03 child pages already contain the arithmetic and sidecar-alias updates. M2-06 already contains the 590-slot source-QC addendum. The M2 parent receives this concise checkpoint; no DoD or status is changed.

### Current status and remaining gates

| Task | Status | Acceptance gap |
|---|---|---|
| M2-01 | Chờ kiểm chứng | No complete selected Tier-A windows or full-window completeness/provenance report; long-term dataset destination is not verified. |
| M2-02 | Chờ kiểm chứng | Frozen design arithmetic and bounded pilot exist; the full 40-epoch Tier-B Parquet and full-sample QC are absent. |
| M2-03 | Chờ kiểm chứng | e1020/e1024 vintage-correct leader maps and full-frame mapping are absent; ValidBlocks’ internal e1064 omission cause is unknown. |
| M2-04 | Hoàn thành | Accepted source/coverage scope remains as previously recorded; this does not establish network-wide BAM adoption or a causal cohort. |
| M2-05 | Hoàn thành | Accepted local J1 implementation scope remains as previously recorded; it does not authorize HPC or broad ingest. |
| M2-06 | Chờ kiểm chứng | Full Tier-A/B range QC, complete DEX/pool denominator and Dune export are absent. |

S-01 still has no selected executable research-window/estimand decisions; BAM adoption remains unknown. S-05 remains open for personal quota, scratch/retention and pinned compatible cluster runtime. The CPU smoke and MIG failure are user-provided HPC evidence; Codex ran no HPC, Slurm or GPU job in this checkpoint. Full Tier-A/B collection remains **NO-GO**. No raw data, checkpoints, caches or user files were deleted or moved. M2 remains **2/6 complete / Đang làm**.

### Checkpoint provenance

- M2-03 report: `research/solana/pipeline/evidence/m2-03/past-validator-sidecar-alias-20261117.md`; JSON SHA-256 `76f98ffd00af84d86a476eda8b0aeb03606b273568c9b0074461926b19c9c888`.
- M2-02 report: `research/solana/pipeline/evidence/m2-02/m2-02-manifest-weight-arithmetic-20261117.md`; JSON SHA-256 `6a97a8854b7865d8244405e6d4b82e26fa89e815f15d695b8027c611a5b2d30f`.
- M2-01 archive checksum verification: 9/9; analysis report SHA-256 `26bbc3a99b9dfabe34adc3c729b5bb8727fc291c975127c7fcfc2851d6b3e5ce`.
- M2-06 e1064 source-QC report SHA-256 `8a171e96e23a1b74eacc517d776317fb8c508146f975bca3f68d80848224260d`.
- No unit test suite, pilot, full pagination, collection, CAR download, or HPC job was rerun.

**Stopping point:** the independent safe checks available from existing files and source metadata have been used. Further material M2 progress now requires a new bounded leader-mapping source for e1020/e1024, a verified long-term storage path and sufficient scratch, and finalized research-window inputs; no remaining local evidence operation would close a DoD without those inputs.

## M2-06 offline cross-report follow-up — 2026-11-17

A focused check compared the saved M2-01 vote/non-vote summary with the M2-06 quality-by-range row for the same e1064 bounded pilot. Run 1 and Run 2 both passed 17/17 checks and generated identical JSON/Markdown hashes; an independent PowerShell aggregation also passed.

| Measure | M2-01 vote summary | M2-06 range QC | Result |
|---|---:|---:|---|
| Requested slots | 256 | 256 | Match |
| Produced blocks | 244 | 244 | Match |
| Absent slots | 12 | 12 | Match |
| Fetch errors | 0 | 0 | Match |
| Raw transactions | 173,485 | 173,485 | Match |

Vote + non-vote + unclassified transactions equal raw transactions on each side; successful + failed transactions also equal each category total. PRE: 80,585 vote + 40,384 non-vote + 0 unclassified = 120,969. POST: 0 + 52,516 + 0 = 52,516. M2-06 `failed=140` is a decoder/QC failure count, not the same measure as 29,967 failed transactions in the vote summary.

This is a consistency check between two aggregate reports derived from the same pilot, not an independent raw-data or RPC validation. No Table 2, Parquet, manifest, or task status changed. M2-06 remains `Chờ kiểm chứng`; full Tier-A/B, a complete DEX/pool denominator, and Dune export remain missing.

Evidence and reproduction: `research/solana/pipeline/evidence/m2-06/m2-06-alpenglow-vote-summary-crosscheck-20261117.{py,json,md}`.

## M2 overnight continuation — 2026-11-17 (M2-03 audit, M2-01 offline check)

### Priority 1 — M2-03 leader mapping audit

Audited the current repository head (`a5f80ef`) and the latest M2-03 evidence, including the ValidBlocks pagination audit (`25d7e3c`), finalized-RPC reconciliation (`4280630`), historical source screen (`2f4c4ad`), and predecessor-sidecar alias check (`7eea72c`). The existing evidence already resolves that all 590 Old Faithful-only e1064 slots are finalized produced-block slots (590/590 in 125/125 ranges); it does not identify why the ValidBlocks listing omits them. The source screen and metadata alias check also already test the small public-source options relevant to e1020/e1024. The historic `epoch_stakes` reconstruction route requires snapshots larger than 110 GB each, so no new source call, download, or pagination rerun was justified under the current limits.

**M2-03 remains `Chờ kiểm chứng`.** The e1020/e1024 vintage-correct leader maps and complete selected-frame mapping are still missing. The 590-slot source omission cause remains unknown. No evidence or task status was overwritten.

### M2-01 — offline transaction ordering, provenance and schema check

Used only the existing e1064 pilot Parquets, manifest, QC and tracked input hashes. Run 1 and a repeat run both passed **15/15** checks in the existing pinned SIF (Python 3.11.18, PyArrow 26.0.1, DuckDB 2.0.0). The JSON and Markdown outputs were byte-identical on the repeat run. A separate DuckDB-only script passed **7/7** checks and read the same Parquet SHA-256 values; its repeated output was also byte-identical. The existing SIF SHA-256 remains `97a5669c53f92e4b0897c2b9fcce547a05f4a724d26370759ad777195edaa834`.

| Measure | Verified result |
|---|---:|
| Range / requested slot rows | e1064 `[459652872,459653128)` / 256 |
| Produced blocks / indexed skips / fetch errors | 244 / 12 / 0 |
| Transactions / unique signatures | 173,485 / 173,485 |
| Successful / failed / unknown | 143,518 / 29,967 / 0 |
| Per-slot `tx_index` sequence violations | 0 |
| Transaction block-group reentries | 0 |
| Slot/QC/provenance mismatches | 0 / 0 / 0 |
| Input checksum bundle | 9/9 matched |

The first checker version incorrectly required global ascending `(slot, tx_index)` physical order and marked 78 transitions as failures. Source review showed `run_pilot.py` writes each completed block synchronously but consumes fetch futures using `concurrent.futures.as_completed`; global block-group order therefore follows completion order. The corrected audit treats 78 descending group transitions as descriptive/expected and validates each group's transaction order, one-time grouping, counts and provenance instead. No row-order defect remains in the saved pilot. The saved Parquet schema is 1.0.0 and current `schemas.py` is 1.1.0; all fields/types used here match, and metadata was not modified.

This is an in-scope PASS for integrity of the existing bounded pilot only. **M2-01 remains `Chờ kiểm chứng`**: there is no complete approved Tier-A dataset or full-window completeness/provenance report. No collection, RPC, CAR, or HPC job was run.

Evidence files:

- `research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-audit-20261117.py`
- `research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-audit-20261117.{json,md}`
- `research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-independent-duckdb-20261117.py`
- `research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-independent-duckdb-20261117.json`
- `research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-audit-20261117.SHA256SUMS.txt` (repository-relative hashes for all five artifacts)

Reproduction order is documented in the M2-01 report: run the independent DuckDB script, then the PyArrow/DuckDB audit in the existing pinned SIF. Both commands read the saved pilot only and write compact reports to the evidence directory.

### M2 status and remaining blockers

| Subtask | Status | Current acceptance gap |
|---|---|---|
| M2-01 | `Chờ kiểm chứng` | Full approved Tier-A windows and dataset completeness/provenance report absent; durable dataset storage remains unresolved. |
| M2-02 | `Chờ kiểm chứng` | Frozen sampling arithmetic and bounded pilot exist; complete 40-epoch Tier-B Parquet/QC absent. |
| M2-03 | `Chờ kiểm chứng` | e1020/e1024 leader mapping and full selected-frame mapping absent; 590-slot ValidBlocks omission cause unknown. |
| M2-04 | `Hoàn thành` | Existing accepted scope unchanged. |
| M2-05 | `Hoàn thành` | Existing accepted local J1 scope unchanged. |
| M2-06 | `Chờ kiểm chứng` | Full Tier-A/B QC and complete DEX/pool denominator absent; latest cross-report check covers only the bounded pilot. |

**M2 remains 2/6 complete; full M2 acceptance is NO-GO.** No M2-02/M2-06 PASS-only checks were rerun, no sampling manifest or DoD was changed, and no HPC workload was run. The current safe local evidence has reached its limit: material progress requires a small historical leader-map source, approved Tier-A inputs plus a durable storage destination, or the already-frozen Tier-B collection path with verified resources.
