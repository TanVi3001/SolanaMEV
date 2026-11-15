# S-05 Storage and HPC Readiness

**Check date:** 2026-11-15 (UTC checks between 04:00 and 04:22). **S-05 status remains Chờ kiểm chứng.**

## Decision

**NO-GO for full M2 collection and retention today.** Local E: can stage one bounded 2,000-slot pilot-sized unit by the M1-05 estimate, but C: has only 95 MiB free, current Windows TMP/TEMP point to C:, current free RAM is about 0.98 GiB, and the E-backed WSL builder did not launch during the read-only check. HPC account access, quota, scratch, Slurm and GPU/MIG remain unverified. The existing Google Drive backup engine is not an M2 data store because it excludes CAR, Parquet and raw/derived research data.

No CAR, snapshot or full dataset was downloaded; no HPC command/job was run; no M2 data was uploaded; no cache, VHDX, checkpoint or artifact was deleted, moved or rebuilt. The Task Scheduler entry remains Disabled.

## Local capacity and current footprint

| Volume | Total | Free at check | Readiness note |
|---|---:|---:|---|
| C: | 247,578,226,688 B | 99,717,120 B (95.1 MiB) | Critically low for any new temporary output. Do not use for project temp/cache. |
| D: | 52,596,568,064 B | 22,800,986,112 B (21.24 GiB) | Not selected for SolanaMEV research staging. |
| E: | 102,171,144,192 B | 29,312,208,896 B (27.30 GiB) | Preferred project volume; sufficient for a single bounded unit only, not a full epoch or M2. |

| Project resource | Current size / state | Evidence boundary |
|---|---:|---|
| research/solana/data/raw | 3,381,619,418 B | Existing local data; untouched. |
| research/solana/data/derived | 6,419,224,748 B | Existing local data; untouched. |
| research/solana/data/tmp | 183,120,552 B, 142 files | Includes SQLite/checkpoint files; untouched. |
| research/solana/data/analysis | 39,524 B, 7 files | Untracked user output; measured only, untouched. |
| Research data by extension | 0 CAR; 3,935 gzip files / 5,496,269,285 B; 166 Parquet files / 3,721,927,342 B; 3 SQLite3 files / 180,338,688 B | Counts include the current local research/data tree; no file was opened or changed by this inventory. |
| research/solana/environment/build | 583,759,620 B | Contains the retained build products. Existing solmev.sif is 431,628,288 B, SHA-256 97a5669c53f92e4b0897c2b9fcce547a05f4a724d26370759ad777195edaa834; not rebuilt. |

## Cache, temporary paths and local runtime

| Item | Observed state | Consequence |
|---|---|---|
| UV cache | UV_CACHE_DIR is unset; default cache on C: is 1,407,082,612 B (1.31 GiB). | Do not install/download packages to the default cache while C: is this full. Redirect project work to E: before a later install. No cache was cleaned. |
| pip cache | Default cache on C: is 457,413,938 B (0.43 GiB). | Left unchanged. |
| Windows TMP/TEMP | Both are C:\TEMP. | No global setting was changed. Future project processes need a process/project-scoped temp path on E: before writing. |
| WSL distros | Ubuntu is Running with an 8,356,102,144 B VHDX on C:. SolMEVBuilder is Stopped with a 5,682,233,344 B VHDX on E:. docker-desktop is Stopped with a 100,663,296 B VHDX on C:. | VHDX figures are host file lengths, not free bytes inside Linux filesystems. No distro was moved, reset, unregistered or deleted. |
| SolMEVBuilder / Apptainer | The retained SIF is present on E:. A read-only attempt to inspect the stopped builder returned WSL/E_UNEXPECTED; Apptainer cache path/size and builder TMPDIR could not be confirmed in this check. | Do not rebuild the SIF or alter the distro. Local runtime readiness is not established until the existing builder can start safely. |
| Docker | The project runtime uses Apptainer; Docker Desktop is stopped. | Docker cache was not queried or changed because this project does not use Docker for its pipeline. |
| Task Scheduler | SolanaMEV-Drive-Backup is Disabled. | Preserved Disabled; no schedule change. |

## M1-05 measured pilot versus M2 projections

These are existing M1-05 measurements; no pilot was rerun.

| Measure | Observed on one 2,000-slot e1064 pilot | Meaning |
|---|---:|---|
| Compressed block responses | 1,767,291,423 B | Measured response data, not CAR size. |
| Five Parquets | 1,265,436,164 B | Measured output for the pilot. |
| Raw + Parquet | 3,032,727,587 B; planning envelope with 25% margin 3,790,909,484 B | One such range fits current E: free space with about 25.52 GB left (decimal GB), before other activity. This does not prove staging peak or runtime availability. |
| Fetch/decode | 4,392 s (73.2 min), 27.32 slots/min, eight configured workers | One-pilot measurement; no linear scaling claim. |
| Cached replay | 949 s elapsed, 612 CPU s, 126.43 slots/min; peak RSS 1.0254 GiB | Existing cached-replay measurement. A 2.0508 GiB lane reserve is a planning assumption. |
| Current Windows RAM | 12,578,578,432 B total; 1,049,899,008 B free (0.98 GiB) at this check | Current free RAM is below the 2.0508 GiB planning reserve. Do not start a processing smoke test now. |

| M2 scenario | M1-05 linear projection with 25% margin | Readiness |
|---|---:|---|
| Six Tier-A epochs: Parquet only | 2,050,006,585,680 B (~2.05 TB) | Cannot retain locally on E:. |
| Six Tier-A epochs: compressed raw + Parquet | 4,913,018,690,940 B (~4.91 TB) | Cannot retain locally on E:. Six remote CAR Content-Length values total 4,445,303,523,157 B; CAR bodies were not downloaded or fully rehashed. |
| Full M2 frame: 6 Tier-A + 40-epoch 10% Tier-B equivalent, raw + Parquet | 8,188,364,484,900 B (~8.19 TB) for one copy; 16,376,728,969,800 B (~16.38 TB) with one backup copy | Exceeds local capacity and the last recorded Drive free-quota reading. |
| Conditional full M2 Parquet-only | 3,416,677,642,800 B (~3.42 TB) for one copy; 6,833,355,285,600 B (~6.83 TB) with one backup copy | Numerically could fit one copy in the last recorded Drive quota, but is not an approved retention policy. This report does not reduce the DoD or authorize discarding raw data. |

The 25% margin and extrapolations are planning assumptions. They are not full-epoch measurements, a quota grant, or an HPC performance forecast.

## HPC, Drive and M2-specific storage

| Gate | Result | Evidence / what remains |
|---|---|---|
| UIT account/VPN/SSH | **NO-GO / not verified.** Current OpenVPN DCO and TAP adapters are Disconnected. | Existing public UIT guidance and the prior off-VPN TCP/22 timeout do not prove account access or policy. No VPN, SSH authentication or remote command was attempted. |
| UIT quota/scratch | **UNKNOWN.** | No account-level home/project/scratch quota or inode limit. Require approved access plus written/current quota output. |
| Slurm/partition/GRES/MIG | **UNKNOWN.** No job submitted. | Need approved login method, allowed partition and limits, CPU/RAM/wall time, array concurrency, GPU/GRES/MIG names and allocation. The Todo’s 48–60 MIG GPU-hour figure is a planning estimate, not a measurement. |
| Apptainer on UIT | **UNKNOWN.** | No cluster runtime or job check was performed. Existing local SIF remains intact. |
| General Google Drive backup | The prior local OAuth run recorded 594/594 manifest entries matching remote metadata/checksums, and kept both identical epoch-855.json copies. The scheduled task remains Disabled. | The backup policy excludes .car, .parquet and research/solana/data/raw/derived. It therefore backs code/docs, not M2 datasets. The current connected Drive identity returned 404 for the backup config’s folder, while the prior local OAuth report recorded it accessible; resolve that access-context discrepancy before relying on the folder. |
| Drive quota | The last recorded local-OAuth read on 2026-11-15 03:24 UTC reported 5,489,619,526,472 B available (~5.49 TB); not freshly reconfirmed for the M2 target. | This is less than the ~8.19 TB raw+Parquet one-copy estimate. The M2-specific folder, upload permission, quota and retention are not verified. No upload was attempted. |
| Old Faithful CAR | Remote object references and bounded HTTP range access are feasible in principle. | Keep URL/CID/index/source hash and requested ranges in manifests. A remote CAR reference does not replace the required Parquet outputs or full completeness/provenance report. No CAR body was fetched. |
| M2 uploader / final QC | **NO-GO with current end-to-end path.** | Existing J1 range planning/checkpoint/retry/idempotency supports bounded work, but the current feasibility audit found no M2 upload journal/restore path and no full-window completeness finalizer. The general backup utility deliberately excludes M2 data. |

### Storage path recommendation

Keep raw CAR bodies remote as immutable, checksum-identified source references. For generated range artifacts, use a separate approved M2 storage root and a dedicated per-chunk uploader with deterministic object names, resumable transfer state outside Git, local SHA-256/size/schema/row-count verification, provider checksum check, download-and-rehash restore sampling, and a full-window aggregator for gaps/overlaps/produced/skipped/error counts. Keep each local chunk until its remote checksum and restore sample pass. This is a proposed design only; no destination has been approved and no upload occurred.

Before full collection, obtain (1) a technical window record covering all three RQs and interventions, (2) an approved durable retention target with enough space for the chosen raw/Parquet policy, (3) verified account permissions/quota/bandwidth, (4) a functioning local or UIT runtime and scratch path that does not write to C:, and (5) the missing upload-recovery and full-range QC components. Do not use a Parquet-only path unless the research owner approves that retention choice and the DoD remains demonstrably satisfied.

## GO / NO-GO summary

| Work item | Decision |
|---|---|
| Full Tier-A / full Tier-B collection | **NO-GO.** Storage, current RAM/temp, runtime, BAM windows and complete source/leader coverage are not ready. |
| One bounded 2,000-slot E: staging unit | **Conditional GO only after a fresh free-space and RAM check, project temp/cache routing to E:, and a successful safe start of the existing WSL builder.** Current free RAM is below the measured planning reserve; no new processing is recommended at this snapshot. |
| Full CAR/snapshot download or local CAR mirror | **NO-GO.** Each target archive object is hundreds of GB; no download was needed for this audit. |
| UIT HPC/Slurm/GPU | **NO-GO pending verified access and allocation.** No connection or job attempted. |
| M2 upload to Drive | **NO-GO pending a named, accessible M2 folder, permissions, quota and retention decision.** Do not use the general backup engine’s code/docs source as a substitute. |
| M2 status changes | **None.** M2-01, M2-02 and M2-06 remain Chờ kiểm chứng; S-05 remains Chờ kiểm chứng. |

No cache, temp file, checkpoint, raw data, Parquet, VHDX or accepted artifact was deleted or moved. No environment variable, system TEMP setting, Scheduler setting, retention policy or M2 scope was changed.
