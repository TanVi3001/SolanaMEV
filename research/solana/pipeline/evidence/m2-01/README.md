# M2-01 — Tier A source preflight

## Status

**Candidate-source preflight: 6/6 passed. One bounded real Alpenglow-window pilot was collected and audited; full Tier A collection is not complete.**

The six draft candidate epochs from the M1-05/Todo inventory were checked
without downloading their CAR bodies. For each epoch, the preflight rechecked
the Old Faithful CAR sidecars, HTTP range support, CARv1 header/root CID, and
content length, then validated the public slot-index format, sorted uniqueness,
epoch boundaries, byte size, and SHA-256. It created one portable reader config
per candidate under `pipeline/configs/m2-01/` and put the shared index at the
path expected by the J1 worker. Existing M1/M2 indexes were reused/copied; the
three absent indexes were fetched once. Total local E-disk use for this
preflight was approximately 24.83 MiB, including those indexes and small
reports/configs. The final report records the exact filesystem free-space
snapshot.

| Draft epoch | Candidate interpretation | Slot range `[start,end)` | CAR size (bytes, HEAD) | In-epoch index rows | Slots without index entry | CAR header / root |
|---:|---|---:|---:|---:|---:|---|
| 854 | Contains 2025-09-25 by the M1-05 finalized-RPC date mapping; not a validator-level BAM treatment date | 368,928,000–369,360,000 | 603,146,347,310 | 431,763 | 237 | Pass |
| 1020 | Todo/M2 candidate; protocol role not verified | 440,640,000–441,072,000 | 1,083,582,470,456 | 431,527 | 473 | Pass |
| 1024 | Todo/M2 candidate; protocol role not verified | 442,368,000–442,800,000 | 919,599,891,804 | 431,649 | 351 | Pass |
| 1037 | Todo/M2 candidate; protocol role not verified | 447,984,000–448,416,000 | 745,801,651,345 | 431,792 | 208 | Pass |
| 1053 | Todo/M2 candidate; protocol role not verified | 454,896,000–455,328,000 | 627,293,342,751 | 431,893 | 107 | Pass |
| 1064 | Alpenglow candidate in Todo; activation timing not verified | 459,648,000–460,080,000 | 465,879,819,491 | 430,954 | 1,046 | Pass |

Every Old Faithful index had one preceding-boundary slot; it is recorded
separately and excluded from the in-epoch row count. “Slots without index
entry” is deliberately not labelled as missing block data: this preflight
cannot distinguish a legitimate skipped slot from an omission by the archive
index. The source check proves metadata/header availability, not full CAR
completeness; the published whole-file SHA-256 was matched to its sidecar but
the multi-hundred-GB CAR body was not downloaded or rehashed.

The machine-readable checksums, CAR metadata/headers, slot-index row
counts, candidate roles and configuration hashes are in
[`source-preflight-20261113.json`](source-preflight-20261113.json). The command
is reproducible in WSL with the existing SIF. These are Linux paths on the
E-backed filesystem, not Windows paths passed into a Linux shell:

```bash
export SOLMEV_SOLANA_ROOT=/mnt/e/BlockChain/NCKH_Blockchain/research/solana
export SOLMEV_DATA_ROOT="$SOLMEV_SOLANA_ROOT/data"
export SOLMEV_SIF_PATH="$SOLMEV_SOLANA_ROOT/environment/build/solmev.sif"
apptainer exec --cleanenv \
  --bind "$SOLMEV_SOLANA_ROOT:/work/solana" \
  --bind "$SOLMEV_DATA_ROOT:/data" \
  "$SOLMEV_SIF_PATH" \
  /opt/venv/bin/python /work/solana/pipeline/epoch_preflight.py \
    --data-root /data \
    --measurement /work/solana/validation/m1-05-tier-a-car-sizes-20261113.json \
    --template-config /work/solana/pipeline/configs/pilot-epoch1064.json \
    --output /work/solana/pipeline/evidence/m2-01/source-preflight-20261113.json
```

The script has a 1-GiB minimum free-space guard and a 32-MiB slot-index limit.
Do not use this source preflight as permission to collect full epochs.

## Full-collection gate recheck — 2026-11-13

A fresh local capacity read reported 32,774,672,384 bytes free on E: (PowerShell
`Get-PSDrive -Name E`). The smallest of the six candidate CARs is epoch 1064 at
465,879,819,491 bytes, about 14.21 times that free space; the other five are
larger. The earlier 6/6 result is only metadata/header/index preflight, and no
CAR body, Tier-A range, or Tier-A Parquet was downloaded or created.

The machine-readable recheck is
[`collection-gate-recheck-20261113.json`](collection-gate-recheck-20261113.json).
S-01 has not established the validator-level BAM treatment start or approved a
final Tier-A manifest, and S-05 has not verified UIT quota/runtime. The result
is therefore **NO-GO for full-epoch local ingest**; M2-01 remains
**Chờ kiểm chứng**. Do not interpret a successful preflight as permission to
start a full CAR transfer.

## Why M2-01 remains pending

- **S-01 is still partially open.** Finalized feature-account evidence now
  verifies the 350/300/250/200 ms effect epochs 1020/1024/1037/1053 and the
  Alpenglow consensus boundary at slot 459,653,000. The 2025-09-25 date maps to
  e854, but validator-level BAM adoption is still unknown; e854 is not a valid
  treated window by itself. Final causal-window rules are not approved.
- **Leader history is incomplete in the checked source.** The public
  leader-schedule source used by M2-03 did not publish epochs 1020/1024, and the
  standard historical `getLeaderSchedule` endpoint returned `null`. A second
  source or reconstruction is required before claiming full leader coverage.
- **S-05 is still open.** The M1-05 estimate is 8.188 TB for one copy of the
  raw-plus-Parquet M2 plan with its provisional margin; mirroring the six
  candidate CARs alone is about 4.445 TB. E has about 30.8 GiB free. UIT quota,
  filesystem, Slurm and Apptainer access have not been verified, so no full CAR
  or epoch-wide Parquet was downloaded.

Accordingly, M2-01 is **Chờ kiểm chứng**. The six configs are source configs,
not approved event windows or evidence that an epoch has been collected.

## Bounded Alpenglow collection and audit — 2026-11-13

The six-epoch source preflight above was reused without rerunning the full
preflight. Its 6/6 result establishes CAR metadata/header/range availability and
slot-index checks only; it still does not establish full CAR-body integrity.
S-01 now supports these draft full-epoch collection windows for verified
milestones:

| Milestone | Candidate epoch window `[start,end)` | Verified event boundary | Collection status |
|---|---:|---:|---|
| 350 ms slot time | e1020 `[440640000,441072000)` | slot 440640000 | Not collected |
| 300 ms slot time | e1024 `[442368000,442800000)` | slot 442368000 | Not collected |
| 250 ms slot time | e1037 `[447984000,448416000)` | slot 447984000 | Not collected |
| 200 ms slot time | e1053 `[454896000,455328000)` | slot 454896000 | Not collected |
| Alpenglow consensus | e1064 `[459648000,460080000)` | consensus from slot 459653000 | One bounded boundary pilot only |
| BAM announcement candidate | e854 `[368928000,369360000)` | Validator treatment start unknown | Do not classify as treated |

The verified effect epochs above are collection candidates, not finalized
causal pre/post windows. The e854 date is an announcement-to-epoch mapping;
S-01 has no validator-level BAM treatment start, so it must not be used as a
network-wide treatment boundary.

### Real bounded pilot

The pilot covers slots `[459652872,459653128)`: 128 slots before and 128 slots
from the Alpenglow consensus boundary. It used the existing `SolMEVBuilder`
WSL2 distro, existing Apptainer SIF, and pinned `faithful-cli` v0.7.34. The
pipeline read the official Old Faithful CAR and indexes through HTTP Range; it
did not download the 465,879,819,491-byte epoch CAR body or recompute its full
SHA-256.

- 256/256 requested slots were checkpointed; official `slots.txt` and local
  `faithful-cli getBlocks` both report 244 produced blocks and agree exactly.
- All 244 block responses were fetched. The other 12 slots are accounted for
  by the source index as skipped slots; there were 0 fetch errors.
- Independent structural audit passed: all 244 compressed and decompressed
  block-response hashes match the checkpoint; checkpoint coverage is exact;
  all five Parquet files have matching manifest row counts, scanned row counts,
  schema version, and SHA-256; 173,485 transaction signatures are unique.
- Outputs: 256 slot rows, 173,485 transaction rows, 680,831 instruction rows,
  60,986 registered DEX instruction candidates, 176 decoded swap rows, and 0
  pipeline parse/QC errors. Decoder status remains a major coverage limit:
  60,659 unsupported and 140 failed rows are not successful swap decodes.
- Independent public-RPC transaction-sample checks were not performed for this
  bounded run; explorer review remains pending. The structural audit does not
  claim either check passed.

Machine-readable report and hashes:
[`alpenglow-boundary-pilot-20261113.json`](alpenglow-boundary-pilot-20261113.json).
Reproducible config:
[`../../configs/m2-01/alpenglow-boundary-256.json`](../../configs/m2-01/alpenglow-boundary-256.json).
On this machine, the ignored raw range and Parquet run remain under
`research/solana/data/` and are not committed to Git.

### Acceptance and S-05 gate

- **Real Tier-A data with an accurate window for each milestone:** partial
  evidence only. One bounded slice around Alpenglow was collected; none of the
  five verified full-epoch event windows is complete, and the BAM treatment
  window remains unresolved.
- **Completeness and provenance:** independently checked for the 256-slot
  slice only; not satisfied for the complete M2-01 collection.
- **Status:** keep **Chờ kiểm chứng**. Do not label M2-01 complete.

The pilot used about 257 MB of raw/checkpoint plus derived output. E had
32,515,784,704 bytes free afterward; the smallest full candidate CAR is
465,879,819,491 bytes, so full-epoch materialization is not feasible there.
M1-05 projects 8,188.364 decimal GB of raw plus Parquet with a provisional 25%
margin for ten epoch-equivalents (six full Tier-A epochs plus four Tier-B
equivalents). Linear scaling gives about 4,913.019 decimal GB for all six
draft full epochs, or 4,094.182 decimal GB for the five verified-event epochs
if e854 remains excluded. These are planning estimates, not HPC measurements
or approved quotas. S-05 must verify VPN/SSH authorization, project allocation,
usable scratch quota, Slurm limits, Apptainer permission, and Old Faithful
network/staging policy before any HPC job is considered. No HPC job was
submitted.

## Current E: capacity recheck — 2026-11-14

After the bounded M2-02 Tier-B pilot and its compact reports were written, a
read-only `df -B1 /mnt/e` check in the existing `SolMEVBuilder` distro measured
31,309,086,720 bytes (29.159 GiB) free on E:. The existing six-epoch source
preflight was reused; it was not repeated, and no CAR body was downloaded.
Epoch 1064 remains the smallest candidate CAR at 465,879,819,491 bytes, or
14.88 times current free space. This CAR metadata is not the sole basis for the
gate because the pipeline can use HTTP Range requests.

The stronger local-output comparison is still an estimate: M1-05's measured
2,000-slot pilot projects 818,836,448,490 bytes of compressed raw responses
plus Parquet for one full epoch with its provisional 25% margin. The
Parquet-only steady-state estimate is 341,667,764,280 bytes per epoch. For the
six draft Tier-A epochs these scale to 4,913,018,690,940 and
2,050,006,585,680 bytes respectively. These are planning projections, not
measured Tier-A output or scratch peaks. Even one projected full epoch exceeds
current E: capacity; do not reinterpret the previous 256-slot pilot as a full
epoch.

The [machine-readable capacity recheck](capacity-recheck-20261114.json) records
the new free-space measurement, reused preflight checksum, projection inputs,
and gate decision. No local full-epoch ingest or HPC job is authorized: S-01
still lacks an approved final treatment/window list, and S-05 has not verified
UIT access, quota, scheduler or storage configuration. M2-01 remains **Chờ kiểm
chứng**.

## QC checksum note — 2026-11-14

The offline M2-06 refresh rehashed the saved bounded-pilot outputs. All five Parquet files matched their recorded hashes, sizes, and row counts; the saved `qc.json` and `audit_report.json` also matched the evidence report. It found that the `manifest_sha256` string in `alpenglow-boundary-pilot-20261113.json` does not match the current `manifest.json` file:

- Reported value: `963d28c5c962e4ddbb51c75ed248c0e6299308aabd48e4b0082b2457ac89ea8b1`
- Recomputed file SHA-256: `963d28c5c962e4ddb51c75ed248c0e6299308aabd48e4b0082b2457ac89ea8b1`

The `manifest.json` contents agree with the five Parquet records and QC. The original machine report is preserved; the discrepancy is recorded as a manifest-digest warning, not silently corrected. See the [post-pilot M2-06 QC report](../m2-06/m2-06-data-quality-20261113-post-pilot-refresh.json), SHA-256 `9c1e2d8565738b1fc426da5711863743926bb5b8cf1fb5ae32956498f5244230`.

## Manifest digest erratum — 2026-11-14

The source report remains unchanged. A separate erratum independently recomputed the saved manifest hash and reconciled it with the report's QC/audit hashes and all five Parquet SHA-256 values, byte sizes, and row counts. The original report value was `963d28c5c962e4ddbb51c75ed248c0e6299308aabd48e4b0082b2457ac89ea8b1`; the verified digest of the saved manifest is `963d28c5c962e4ddb51c75ed248c0e6299308aabd48e4b0082b2457ac89ea8b1`.

- [Erratum JSON](alpenglow-boundary-pilot-manifest-erratum-20261114.json), SHA-256 `89641adbeb64d2da276e7284715ddc14851522afb6a791b7a36ed953ea8bc8ba`.
- Reproduce with the E-backed SIF: `python /repo/research/solana/pipeline/record_m2_01_manifest_erratum.py`.
- The erratum only resolves the checksum record. It does not change the 256-slot pilot into a full-epoch Tier-A dataset; S-01/S-05 and full collection remain open.

## Sequential double validation — 2026-11-14

The existing six-epoch preflight and bounded pilot were reviewed first; the preflight was not repeated. The same 256-slot Alpenglow boundary pilot was then run twice into separate E:-backed output directories, reusing the saved raw checkpoint and pinned `faithful-cli`/Apptainer image. No complete CAR body was downloaded.

| Check | Run 1 | Run 2 |
| --- | --- | --- |
| Pilot range | e1064 `[459652872,459653128)` | Same |
| Requested slots / present blocks / indexed skips / fetch errors | 256 / 244 / 12 / 0 | 256 / 244 / 12 / 0 |
| Transactions / instructions / DEX candidates / decoded swaps | 173,485 / 680,831 / 60,986 / 176 | Same |
| Parse/QC errors | 0 | 0 |
| Unit tests | 22 passed, 0 failed (2.144 s) | 22 passed, 0 failed (1.617 s) |
| Derived run directory size | 106,097,531 bytes | 106,097,531 bytes |

The independent verifier re-read each manifest and QC, rehashed each Parquet and the shared raw checkpoint, checked Parquet metadata row counts, then compared records after sorting by stable keys (`slot`, `signature`, and instruction coordinates). All five Parquets were byte-identical between Run 1 and Run 2; all five also matched the prior pilot's common columns after key alignment. The saved prior pilot uses schema 1.0.0 and the reruns use 1.1.0 with six Tier-B metadata columns, so the verifier records that schema difference explicitly. This comparison confirms repeatability for the bounded pilot; it does not validate a full Tier-A epoch.

At the final audit, E: had 31,094,919,168 bytes free. Both pilot outputs and compact reports fit within the available space. The epoch 1064 CAR is 465,879,819,491 bytes, but its body was not downloaded.

A separate public Solana JSON-RPC spot-check fetched three deterministic present blocks (seed `20261114`; slots 459652888, 459652937 and 459653025). All 3/3 matched transaction count and ordered signatures, fee and execution status for every transaction in each sampled block, and block time, parent slot and block height. The first attempt used `maxSupportedTransactionVersion=0` and was rejected because these recent blocks contain version-1 transactions; that failed response is preserved. The checker was corrected to support version 1 and the same seeded sample then passed 3/3. This is a raw-chain RPC comparison, not an explorer UI review, Dune comparison, or full-window validation.

### M2-01 acceptance decision

- **Bounded pilot double validation:** PASS. The two reruns, five Parquets, manifests, QC, checkpoint hash, row counts, and repeatable pipeline tests reconcile.
- **Full M2-01 Tier-A acceptance:** BLOCKED / keep **Chờ kiểm chứng**. Only a 256-slot pilot exists; the complete approved Tier-A milestone windows and completeness reports are still missing. S-01 has not approved final causal windows; S-05 has not verified UIT access/quota/Slurm/GPU/MIG. No HPC job was run.
- The six-epoch preflight establishes source metadata, CAR header/root, range support, and slot-index checks. It does not prove full CAR-body integrity or full-epoch completeness.

### Reproduction

Run these commands inside the existing `SolMEVBuilder` distro and pinned SIF. The first two commands were executed as separate runs with their respective output paths; TMP is bound to E:.

```powershell
wsl.exe -d SolMEVBuilder -u root -- apptainer exec --cleanenv --env TMPDIR=/work/solana/data/tmp --env TMP=/work/solana/data/tmp --env TEMP=/work/solana/data/tmp --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif /opt/venv/bin/python /work/solana/pipeline/run_pilot.py --config /work/solana/pipeline/configs/m2-01/alpenglow-boundary-256.json --data-root /work/solana/data --output-dir /work/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114 --tool-path /work/solana/pipeline/build/faithful-cli
wsl.exe -d SolMEVBuilder -u root -- apptainer exec --cleanenv --env TMPDIR=/work/solana/data/tmp --env TMP=/work/solana/data/tmp --env TEMP=/work/solana/data/tmp --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif /opt/venv/bin/python /work/solana/pipeline/run_pilot.py --config /work/solana/pipeline/configs/m2-01/alpenglow-boundary-256.json --data-root /work/solana/data --output-dir /work/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r2-20261114 --tool-path /work/solana/pipeline/build/faithful-cli
wsl.exe -d SolMEVBuilder -u root -- apptainer exec --cleanenv --env TMPDIR=/work/solana/data/tmp --env TMP=/work/solana/data/tmp --env TEMP=/work/solana/data/tmp --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif /opt/venv/bin/python -m unittest discover -s /work/solana/pipeline -p 'test_*.py' -v
wsl.exe -d SolMEVBuilder -u root -- apptainer exec --cleanenv --env TMPDIR=/work/solana/data/tmp --env TMP=/work/solana/data/tmp --env TEMP=/work/solana/data/tmp --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif /opt/venv/bin/python /work/solana/pipeline/m2_01_rpc_spotcheck.py --run-dir data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r2-20261114 --output pipeline/evidence/m2-01/m2-01-rpc-spotcheck-retry-20261114.json --sample-count 3 --seed 20261114
wsl.exe -d SolMEVBuilder -u root -- apptainer exec --cleanenv --env TMPDIR=/repo/research/solana/data/tmp --env TMP=/repo/research/solana/data/tmp --env TEMP=/repo/research/solana/data/tmp --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif /opt/venv/bin/python /repo/research/solana/pipeline/verify_m2_01_pilot_reruns.py --baseline research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=20261113T163855900320Z --run1 research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r1-20261114 --run2 research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=m2-01-sequential-r2-20261114 --rpc-spotcheck research/solana/pipeline/evidence/m2-01/m2-01-rpc-spotcheck-retry-20261114.json --output research/solana/pipeline/evidence/m2-01/m2-01-rerun-verification-20261114.json
```

Machine-readable comparison: [`m2-01-rerun-verification-20261114.json`](m2-01-rerun-verification-20261114.json), SHA-256 `8df3deff0e9a002481afac7b6e09cb879f961bfa9a961e142960d1e57b981880`. It records both test runs, per-run QC/manifests/checkpoint hashes, all Parquet hashes/row counts, keyed comparisons, the independent RPC report, storage measurement, and the remaining full Tier-A blockers. The successful RPC report is [`m2-01-rpc-spotcheck-retry-20261114.json`](m2-01-rpc-spotcheck-retry-20261114.json), SHA-256 `0f02aa899e648f77fe4cef12bd344f2a357a3ce8235e2bc88221b0b0c98720a1`; the initial version-0 rejection is preserved in [`m2-01-rpc-spotcheck-20261114.json`](m2-01-rpc-spotcheck-20261114.json), SHA-256 `e564e98c177be1e31f6a4415174afc4e0e5dd5d428365ae28e90ed73d269ab0d`.

## e1020 SIMD-0525 boundary pilot — 2026-11-14

A separate 128-slot engineering pilot was collected for e1020 `[440640000,440640128)` using the pinned `faithful-cli` v0.7.34 and a locally range-assembled slot-to-blocktime index. Run 1 and Run 2 each produced 128/128 present blocks, 187,917 transactions, 869,898 instructions, 52,715 registered DEX/curve candidates, 73 decoded swaps, and zero fetch/QC errors or duplicate signatures. All five Parquets passed manifest hash/row-count checks and were semantically equal across runs. A seeded public RPC spot-check passed 3/3 blocks.

This e1020 range is **not** Alpenglow and is **not** an approved causal window; it is a bounded engineering pilot adjacent to the proposed SIMD-0525 350 ms boundary. The 1.08 TB CAR body was not downloaded or fully rehashed. M2-01 still lacks the approved full Tier-A scope and completeness report; S-01 and S-05 remain open.

See [e1020 pilot report](m2-01-e1020-boundary-pilot-20261114.md), [double-run verification](m2-01-boundary-pilot-verification-e1020-20261114.json) (SHA-256 `ea295c9f7500165933d8a53607563890548c328bd39a7f30d6e726db19bd1495`), and [public-RPC spot-check](m2-01-rpc-spotcheck-e1020-20261114.json) (SHA-256 `8e12086779e94781b7afa1ffba98ec272dfbbb19df2e661e8a1313dd1d409bd2`).

## Local chunk and Google Drive feasibility recheck — 2026-11-14

A read-only audit confirmed the M1-05 2,000-slot storage/CPU/RAM measurements and remeasured free space (E: 29,498,458,112 bytes). One bounded 2,000-slot envelope fits the conservative local staging gate; full Tier-A retention does not. A metadata-only Google Drive lookup returned 404 for the configured folder through the currently connected Drive identity, so permission and quota remain unverified. A sibling general backup utility is not an M2 uploader because it excludes CAR/Parquet and the research raw/derived directories. The full-window finalizer is also still missing.

No collection, full CAR access, RPC, HPC, upload, deletion, or status change was performed. The original two M2-01 DoDs remain unmet and the Notion status remains `Chờ kiểm chứng`. See the [GO/NO-GO and retention plan](drive-streaming-plan/README.md) and [machine-readable recheck](drive-streaming-plan/capacity-drive-recheck-20261114.json).

## Alpenglow vote/non-vote archive integrity recheck — 2026-11-17

The committed analysis package at `research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/` was verified against its repository-relative `SHA256SUMS.txt`: **9/9 tracked files matched**. The existing JSON/CSV summary reports PRE 124 produced blocks / 120,969 transactions and POST 120 / 52,516; vote + non-vote + unclassified totals reconcile on both sides (120,969 and 52,516). No source dataset or analysis pipeline was rerun.

This confirms artifact integrity only. The analysis remains a 128-requested-slot-per-side descriptive feasibility pilot, not full Tier A or causal evidence. The report’s schema-version caveat and classification limits are unchanged; M2-01 DoDs and `Chờ kiểm chứng` remain unchanged. See the detailed [`Alpenglow vote/non-vote report`](alpenglow-vote-decomposition/alpenglow_vote_nonvote.md), [`checksum list`](alpenglow-vote-decomposition/SHA256SUMS.txt), and archive commit [`9abf1e6`](https://github.com/TanVi3001/SolanaMEV/commit/9abf1e603c5317f49fc697b4b330084a15c619c8).

## Offline transaction-order and provenance audit — 2026-11-17

The existing e1064 256-slot pilot was read offline with the pinned SIF. The PyArrow audit passed **15/15** checks; a separate DuckDB-only implementation passed **7/7** checks and matched both Parquet SHA-256 inputs. Run 2 regenerated the audit JSON and Markdown byte-identically. No pilot, RPC, CAR, collection, or HPC workload was run.

The slot table covers 256/256 requested slots (244 produced blocks, 12 indexed skips, zero fetch errors). Its rows are not physically sorted by slot because `run_pilot.py` consumes concurrent futures with `as_completed`. The transaction table consequently has 78 descending block-group transitions; these are expected completion-order transitions, not within-block transaction-order errors. There are zero block-group reentries, zero `tx_index` sequence violations, 173,485/173,485 unique non-empty signatures, and zero per-slot/QC/provenance mismatches. Success/failure totals are 143,518/29,967.

The pilot uses schema metadata 1.0.0 while current `schemas.py` is 1.1.0. All fields and types used by this audit match; original metadata was not changed. This result validates the saved bounded pilot only and does not satisfy either full Tier-A DoD.

Artifacts: [`audit report`](m2-01-transaction-order-audit-20261117.md), [`audit JSON`](m2-01-transaction-order-audit-20261117.json), [`standalone DuckDB check`](m2-01-transaction-order-independent-duckdb-20261117.py) and [`DuckDB result`](m2-01-transaction-order-independent-duckdb-20261117.json). [`SHA256SUMS`](m2-01-transaction-order-audit-20261117.SHA256SUMS.txt) covers all five new artifacts with repository-relative names.

## M2-specific Drive probe security/readiness summary — 2026-11-17

A local historical probe record reports a successful create and SHA-256 read-back for one 183-byte synthetic object in `SolanaMEV-Backup/M2-Dataset`; provider MD5 also matched. It uploaded no research data, CAR, or Parquet. Its quota result applies only to that tiny object. The recorded account identity matched the backup identity, while the Drive connector profile was not the same account. Credential material may have been exposed, so the existing OAuth grant remains on hold until rotation and fresh authorization are confirmed. No Drive call was made in this checkpoint.

Research Design Approval v1 is a technical decision sheet, not an additional administrative approval process. It keeps RQ1–RQ3, BAM, all four SIMD-0525 slot-time steps, and Alpenglow in scope. Its `selected_option` fields remain unset, and BAM adoption remains `UNKNOWN`; no technical window was silently selected here. M2-01 still lacks real full-scope Tier-A data and per-window completeness/provenance. The storage limitation is a practical delivery gate, not a new approval-paperwork requirement.

The raw local probe record is intentionally not committed because it contains Drive identifiers and URLs. Its local SHA-256 is `2b45433405c70996453ee21c822d656832aaeb770f93c981f1ac37dde06224e1`; the safe field-only summary is [`m2-01-drive-storage-probe-summary-20261117.json`](m2-01-drive-storage-probe-summary-20261117.json), SHA-256 recorded in its sidecar. This is path feasibility evidence only. Current OAuth authorization, dataset-scale quota, and a restore check for research artifacts are not established; M2-01 remains `Chờ kiểm chứng`.
