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
