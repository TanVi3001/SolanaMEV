# M1-05 — CAR storage and HPC resource estimate

**Status: M1-05 local acceptance complete (2026-11-13).** UIT SSH/VPN, quota, Slurm and GPU/MIG verification are external checks transferred to S-05 and remain unverified.

The current scope closes the local measurement and planning deliverables. Dated entries below that say M1-05 is still in progress record the earlier scope/status at that time; they do not override this disposition. No HPC connection was attempted as part of this close-out.

## Source CAR measurement

At the recorded measurement time, an HTTP `HEAD` request to the official Old Faithful epoch-1064 CAR returned HTTP 200 and `Content-Length: 465879819491`, with byte-range support. This is **465.880 decimal GB (433.884 GiB)**. The returned CID and published SHA-256 matched the pinned pilot config. The 465.9 GB CAR was not downloaded; its full SHA-256 was not recomputed locally.

The public Solana `getEpochSchedule` response reports 432,000 slots per normal epoch. Epoch 1064 therefore covers `[459648000, 460080000)`, matching the pilot start slot.

## Observed 2,000-slot pilot storage and runtime

| Measure | Observed value |
|---|---:|
| Requested slots / present blocks | 2,000 / 1,988 |
| Raw checkpoint directory | 1,773,174,706 B (1.773 GB) |
| Gzipped block responses | 1,767,291,423 B (1.767 GB) |
| Decompressed JSON block responses | 8,886,614,570 B (8.887 GB) |
| Five Parquet outputs | 1,265,436,164 B (1.265 GB) |
| Entire derived run directory | 1,265,467,951 B (1.265 GB) |
| Transactions | 2,369,349 |
| Runtime from UTC run ID to manifest completion | 4,392.34 s (73.206 min) |
| Configured block-fetch workers | 8 |

The run ID and manifest timestamps were used to calculate elapsed time. `run.log` appends `Z` to wall-clock timestamps that are local time, so its suffix is not treated as UTC. The log does not contain peak RSS or CPU-time measurements. The container is CPU-only; GPU/MIG throughput was not measured.

## Linear full-epoch planning scenario

Scaling the contiguous 2,000-slot window by 216 to 432,000 slots gives the following **planning scenario**, not a measured full-epoch output:

| Retained data | Linear estimate per epoch | With a provisional 25% margin |
|---|---:|---:|
| Gzipped raw block responses | 381.735 GB | 477.169 GB |
| Five Parquet outputs | 273.334 GB | 341.668 GB |
| Raw responses + Parquet, with CAR accessed remotely | 655.069 GB | 818.836 GB |
| Same data plus a local copy of the CAR | 1,120.949 GB | 1,401.186 GB |

The pilot window spans about 7 minutes of chain time. Activity and response sizes vary across an epoch; one contiguous window cannot establish a safe epoch-wide quota. The 25% margin is an explicit planning assumption, not a measured uncertainty bound. The pipeline currently uses remote HTTP Range reads, so the local-CAR-copy row applies only if the source archive is mirrored onto HPC storage.

The observed pilot took about 73 minutes for 2,000 slots (27.32 slots/minute). Linear wall-time scaling would be about 10.98 days per epoch at this run's settings. Retries were present in the run log; this estimate is not an HPC benchmark or a forecast of optimized throughput.

## Cached replay resource benchmark

The first instrumented attempt exposed an implementation issue: the pipeline decompressed and retained all cached block responses in a list before decoding began. At about 205 seconds, the Python process had an observed RSS sample of 4,762,040 KiB (about 4.54 GiB), while Windows reported only about 0.3 GiB of free physical memory. The attempt was stopped to protect the machine. This sample is not a measured peak RSS; GNU `time -v` did not finish, and the run produced no valid QC or manifest. Its run directory is marked aborted and must not be treated as a dataset.

The pipeline now decodes each cached response immediately instead of retaining the entire decompressed pilot in memory. A complete cached replay then succeeded using the same 2,000-slot input, without re-downloading the full CAR:

| Measure | Result |
|---|---:|
| Run | `20261112T213943766014Z` |
| Status / processed blocks | complete; 2,000 slots, 1,988 present, 12 skipped, 0 fetch errors |
| Transactions / instructions | 2,369,349 / 7,864,175 |
| Elapsed | 949.15 s (15:49.15) |
| CPU user / system / total | 575.99 s / 36.30 s / 612.29 s |
| CPU utilization | 64% |
| GNU `time -v` maximum RSS | 1,075,204 KiB (1.025 GiB) |

The independent `audit_pilot.py` audit passed: exact slot coverage and source-index match, all 1,988 raw gzip and decompressed hashes matched the checkpoint, all Parquet counts/schemas/hashes matched the manifest, and transaction signatures were unique. The deterministic three sample signatures and slot/transaction indices matched the original run; its three finalized public-RPC checks were reused, not re-requested. See [resource benchmark JSON](m1-05-resource-benchmark.json), the run's `audit_report.json`, and the saved instrumented log. These are local CPU-only cached-replay results, not HPC measurements.

## Tier A/B capacity scenario from the todo plan

The M2 plan in `todo.docx` lists six Tier A epochs (the BAM epoch around 2025-09-25, epochs 1020, 1024, 1037, 1053 and 1064) plus 10% clustered-slot samples from about 40 Tier B epochs. With 432,000 slots per epoch and 64-slot clusters, 10% is exactly 675 clusters or 43,200 slots per epoch. This is four Tier B epoch-equivalents, for ten epoch-equivalents total.

Applying the pilot-derived 655.069 GB/epoch raw-gzip-plus-Parquet estimate gives this **preliminary planning scenario**:

| Tier | Planned scope | Before margin | With 25% margin |
|---|---:|---:|---:|
| A | 6 full epochs | 3,930.415 GB | 4,913.019 GB |
| B | 40 epochs × 10% clustered slots (4 epoch-equivalents) | 2,620.277 GB | 3,275.346 GB |
| A + B | 10 epoch-equivalents | 6,550.692 GB | 8,188.364 GB |
| A + B, plus one backup copy | 2 copies of retained raw+Parquet | 13,101.383 GB | 16,376.729 GB |

These are single-copy storage scenarios for compressed block responses plus Parquet; they exclude a local CAR mirror, temporary build files and filesystem overhead. The backup row explicitly doubles retained data before applying the provisional 25% margin. Tier B's clustered sample may differ in activity from this contiguous pilot, and the pilot's linear size estimate is not a measured full-epoch result.

The BAM target date maps to epoch 854: its observed boundary times are 2025-09-24 10:06:17 UTC and 2025-09-26 09:36:39 UTC, so 2025-09-25 is inside epoch 854. A fresh HTTP HEAD inventory measured all six planned Tier A CARs:

| Epoch | Scope label | CAR size (decimal GB) |
|---:|---|---:|
| 854 | BAM target date 2025-09-25 | 603.146 |
| 1020 | Tier A | 1,083.582 |
| 1024 | Tier A | 919.600 |
| 1037 | Tier A | 745.802 |
| 1053 | Tier A | 627.293 |
| 1064 | Alpenglow target | 465.880 |
| **Total** | 6 full CARs | **4,445.304** |

All six CAR endpoints returned HTTP 200. The exact summed Content-Length is 4,445,303,523,157 bytes. CID and published SHA-256 sidecars were recorded; the CAR bodies were not downloaded and their SHA-256 values were not recomputed locally. This measured sum replaces the earlier same-size-as-epoch-1064 proxy. If all Tier A CARs are stored beside all pilot-extrapolated raw+Parquet data, the combined estimate is 10,995.995 GB before margin, 13,744.994 GB with the provisional 25% margin, or 27,489.988 GB with one backup copy and the same margin. Keeping both CARs and extracted raw responses may be redundant; the final retention choice is not yet approved.

The dated measurements and tier calculation are machine-readable at [m1-05-storage-measurement-20261113.json](m1-05-storage-measurement-20261113.json), [m1-05-tier-a-car-sizes-20261113.json](m1-05-tier-a-car-sizes-20261113.json), and [m1-05-tier-storage-scenarios.json](m1-05-tier-storage-scenarios.json). Recreate them with:

```powershell
python research\solana\pipeline\measure_tier_a_cars.py `
  --config research\solana\pipeline\configs\pilot-epoch1064.json `
  --output research\solana\validation\m1-05-tier-a-car-sizes-20261113.json

python research\solana\pipeline\plan_storage.py `
  --measurement research\solana\validation\m1-05-storage-measurement-20261113.json `
  --car-measurements research\solana\validation\m1-05-tier-a-car-sizes-20261113.json `
  --output research\solana\validation\m1-05-tier-storage-scenarios.json
```

Both scripts make read-only RPC/HTTP calls and do not download CAR bodies or recompute their full SHA-256.

## Conditional retention fallback if the UIT quota is small

The current full-scope planning scenario is 8.188 TB for one copy of compressed raw responses plus Parquet, including a provisional 25% margin, when the CAR files remain remote. A second retained copy raises that scenario to 16.377 TB. Mirroring the six measured Tier A CARs adds 4.445 TB before margin; the combined raw+Parquet and CAR-mirror scenario is 13.745 TB with the same margin.

If the approved UIT quota cannot hold the steady-state raw+Parquet scenario, a lower steady-state option is to retain derived Parquet and manifests after each processing shard passes its independent audit, while keeping raw responses only in bounded scratch during processing. Under the same linear pilot extrapolation and margin, this is 3.417 TB for one retained copy or 6.833 TB with one backup copy. The source CARs are not mirrored in this option; the archived manifest must preserve the CAR URL, CID, published digest, and exact slot range.

This option is conditional, not an instruction to delete data. Before enabling raw cleanup, confirm that the CAR source remains retrievable, the shard audit and all checksums pass, and the research storage policy permits reconstruction from the public source. The Parquet-only figures describe steady-state storage; they do not reduce peak scratch space while a shard is running. If the quota is below 3.417 TB, this pilot-based estimate does not fit even the derived-only one-copy scenario; request more approved storage or obtain advisor approval for a documented scope change. No scope reduction is assumed here.

Recreate the scenario with `plan_storage.py`; the JSON key `parquet_only_after_audited_raw_cleanup` records the assumptions and both one-copy and backup figures. These estimates remain linear extrapolations from a contiguous 2,000-slot pilot, not full-epoch measurements.

## Capture actual UIT capacity when cluster access is available

The read-only collector `collect_hpc_capacity.py` records filesystem capacity for `$HOME`, `$SCRATCH`, `$SLURM_TMPDIR`, and any explicitly supplied approved path; it also records `quota -s`, the current user's Slurm association limits when `sacctmgr` permits it, scheduler partitions, Apptainer, and visible GPU model/memory. It omits host names and filesystem paths, and it does not submit jobs or allocate a GPU.

From the repository root on a UIT login node, run:

```bash
python3 research/solana/validation/collect_hpc_capacity.py \
  --output research/solana/validation/hpc-capacity-login.json \
  --filesystem project=/approved/project/path
```

Replace the example path only with a storage path UIT has assigned to the project. Run it again inside an already approved GPU allocation to capture GPU visibility; the script itself does not request that allocation. Preserve each JSON snapshot and compare its `available_bytes`, quota limits, and Slurm time/TRES limits against the selected retention and compute scenarios. If `quota`, `sacctmgr`, or GPU details are unavailable, the corresponding field remains explicitly unavailable and requires cluster documentation or administrator confirmation.

## HPC verification transferred to S-05

- Verify the actual UIT HPC scratch/home quota and compare it with an approved retention plan.
- Benchmark the GPU/MIG environment only after the cluster's device and scheduler allocation are known.
- Sample additional block windows to calibrate raw-response and Parquet volume before using that pilot-based scenario for a quota request.
- Confirm whether the project should retain one copy or a separate backup, then compare that selected scenario with UIT's actual quota.

These checks do not block completion of the local M1-05 deliverables. Until S-05 has evidence, this report must not be used to claim that UIT HPC has sufficient quota or that the 48–60 MIG-hour estimate has been validated.

A fresh read-only check on 2026-11-13 resolved `slurm.uit.edu.vn` to `45.122.249.78`, but TCP port 22 did not connect. No credentials were attempted and no remote quota command ran, so the HPC quota remains unknown. A public UIT forum answer says VS Code Remote-SSH is not supported and suggests WinSCP; this is not quota documentation and does not verify access from this workstation.

## Reproduction

From PowerShell at `E:\BlockChain\NCKH_BlockChain`:

```powershell
python research\solana\pipeline\measure_storage.py --output research\solana\validation\m1-05-storage-measurement.json
```

The script makes read-only HTTP requests for the CAR headers and public epoch schedule, inventories the saved raw/derived files, streams the gzipped block responses to measure their decompressed JSON size, and writes the JSON measurement artifact. It does not download the full CAR or use an API key.

## Fresh HPC route probe — 2026-11-13 04:43 UTC

- DNS resolved `slurm.uit.edu.vn` to `45.122.249.78` and `118.69.123.140`. Direct read-only TCP connection attempts to port 22 on both addresses timed out after four seconds.
- The local OpenVPN GUI process is present, but the interface inventory showed only Wi-Fi and WSL as active interfaces; it showed no active VPN interface. This supports a network-path blocker but does not establish the VPN or account policy.
- No SSH authentication was attempted and no remote command ran. The HPC collector has not run; actual quota, Slurm limits, and GPU/MIG availability remain unverified. This is historical probe evidence; these checks are now assigned to S-05.
- Probe snapshot: `research/solana/validation/m1-05-hpc-access-probe-20261113.json`.
- A UIT forum reply recommends WinSCP instead of VS Code Remote-SSH for this server. The thread is connection guidance only; it does not verify this workstation's access, the project's allocation, or any quota: [UIT forum thread](https://forum.uit.edu.vn/t/xin-ho-tro-ket-noi-voi-slurm-uit-edu-vn/161197).
- S-05 follow-up: use an UIT-approved network path or the permitted file-transfer workflow, then run `collect_hpc_capacity.py` on the login node; inspect GPU/MIG only inside an approved allocation. Do not infer quota or GPU capacity from this workstation probe.

## Local close-out: measured evidence and M2 planning projection — 2026-11-13

### Measurements from the local pilot

| Measure | Observed value | Evidence / interpretation |
|---|---:|---|
| Epoch-1064 CAR | 465,879,819,491 bytes (465.880 GB / 433.884 GiB) | HTTP `HEAD`; body was not downloaded and full SHA-256 was not recomputed |
| Pilot window | 2,000 slots; 1,988 blocks present; 12 slots empty | Existing epoch-1064 pilot |
| Compressed block responses | 1,767,291,423 bytes (1.767 GB) | Local files, 1,988 `.json.gz` responses |
| Decompressed block JSON | 8,886,614,570 bytes (8.887 GB) | Measured by streaming response bodies |
| Pilot Parquet output | 1,265,436,164 bytes (1.265 GB) | Five output files in the audited pilot |
| Fetch/decode elapsed | 4,392.34 s (73.206 min), 8 workers | Run ID to completed manifest; observed local throughput 27.32 slots/min |
| Cached replay elapsed | 949.15 s (15:49.15) | Audited replay over already-downloaded responses; no network fetch |
| Cached replay CPU | 575.99 s user + 36.30 s system = 612.29 s | 64% CPU utilization in the recorded run |
| Cached replay peak RAM | 1,075,204 KiB (1.0254 GiB) | GNU `time -v`; host exposed 11.7 GiB RAM |
| GPU/MIG | Not measured | Existing runtime is CPU-only; no GPU-hours are asserted |

### M2 demand: projections, not measurements

The planning scope is 6 full Tier A epochs plus 40 Tier B epochs sampled at 10% in 64-slot clusters, equal to 10 epoch-equivalents or 4,320,000 slots (2,160 pilot-equivalents). The following values are linear scaling from this single contiguous 2,000-slot pilot:

| Scenario | Estimate | Status |
|---|---:|---|
| Raw gzip + Parquet, one retained copy, +25% margin | 8,188.364 GB | Projection; CARs remain remote |
| Same data, two copies, +25% margin | 16,376.729 GB | Projection; backup policy not confirmed |
| Parquet-only steady state after audited raw retention decision, one copy + margin | 3,416.678 GB | Conditional projection; not permission to delete raw data |
| Conditional Parquet-only steady state, two copies + margin | 6,833.355 GB | Conditional projection |
| Raw + Parquet + local mirror of six Tier A CARs + margin | 13,744.994 GB | Projection; six CAR sizes measured by HTTP `HEAD` |
| Fetch/decode on one sequential lane | 2,635.404 hours (109.808 days) | Linear wall-time projection; not an HPC forecast |
| Cached replay on one sequential lane | 569.490 hours (23.729 days) | Linear wall-time projection over cached input |
| Aggregate cached-replay CPU | 367.374 CPU-hours | Linear CPU-time projection |
| RAM planning reserve per concurrent lane | 2.0508 GiB | 2× measured 1.0254 GiB; factor is an explicit planning assumption |
| GPU/MIG hours | Not estimated | Requires model workload and approved device/runtime evidence; S-05 |

The 25% storage margin and 2× RAM reserve are planning assumptions. A single pilot does not measure whole-epoch variation, network behavior at scale, concurrency effects, storage quota, or GPU performance. The JSON calculator records formulas and SHA-256 hashes of its input measurements in [the M2 resource estimate](m1-05-m2-resource-estimate.json); reproduce it with `python research/solana/pipeline/plan_m2_resources.py` from the repository root.

### E-drive inventory and cache/temp configuration

The final read-only inventory was collected at `2026-11-13T05:27:09Z`. Sizes below are decimal GB unless noted; global C: caches are shared defaults and were not moved or deleted.

| Volume / path | Before configuration | Final inventory | Notes |
|---|---:|---:|---|
| C: free | 1.400 GB | 2.680 GB | User previously estimated about 7.11 GB; this audit observed a different value. No cleanup command was issued, so the change's cause is unknown. |
| C: `%LOCALAPPDATA%\uv\cache` | 1.274 GB | 1.274 GB | Global default; project-scoped uv now resolves to E: |
| C: `%LOCALAPPDATA%\pip\Cache` | 0.457 GB | 0.457 GB | Global default; project-scoped pip now resolves to E: |
| D: free | 22.801 GB | 22.801 GB | No SolanaMEV files were found on D: in the scoped inventory |
| E: free | 33.440 GB | 33.433 GB | About 7.1 MB used by project-scoped cache/temp and evidence outputs during this setup |
| E: `data/raw` | 1.773 GB | 1.773 GB | Includes 1,988 gzip block responses |
| E: `data/derived` | 5.219 GB | 5.219 GB | Includes existing run data and 30 Parquet files (2.528 GB total across runs) |
| E: `environment/build` | 0.584 GB | 0.584 GB | Includes the preserved SIF (431,628,288 bytes), `smoke.json`, `versions.txt` and build files |
| E: `environment/build/uv-cache` | 0.098 GB | 0.098 GB | Nested inside `environment/build`; not additive to the preceding row |
| E: project `.cache` | 0 GB | 0.006 GB | New process-scoped cache/temp root; Python bytecode is the largest part |
| E: `validation` | 1.241 MB | 1.273 MB | Reports and inventory snapshots |
| E: logs under data/validation | 0.918 MB | 0.918 MB | 11 log files; no project-level `logs/` directory and no `.tmp`/`.partial` files |
| E: `E:\WSL\SolMEVBuilder\ext4.vhdx` | 5.683 GB file | 5.683 GB file | WSL2 builder remains registered and on E:; no move/reset/unregister occurred |

Before setup, the Windows global `TEMP` and `TMP` pointed to `C:\TEMP`, `TMPDIR` was unset, and `UV_CACHE_DIR`, `PIP_CACHE_DIR` and `PYTHONPYCACHEPREFIX` were unset; the default uv/pip caches were on C:. After setup, PowerShell resolves uv, pip, Python bytecode, pytest and temp paths under `research/solana/.cache` on E:. In WSL, `TMP`, `TEMP`, `TMPDIR`, `APPTAINER_CACHEDIR` and `APPTAINER_TMPDIR` were unset, so the default temp was `/tmp` and the default Apptainer cache was `/root/.apptainer/cache`. Now uv/pip/bytecode/pytest use the E:-mounted `/mnt/e/.../.cache`; WSL-session temp and Apptainer cache/build temp use `/root/.cache/solana-mev` on the distro's ext4 VHDX stored on E:. The container smoke explicitly bound its own temporary files to `/mnt/e/.../.cache/tmp/container`. The existing 47.6 MB WSL default Apptainer cache was left untouched; the new effective Apptainer cache and temp directories are empty. No global Windows environment values were changed.

The intermediate `m1-05-local-storage-after-20261113.json` is retained as history but labels the effective cache paths as “default.” Use `m1-05-local-storage-after-final-20261113.json` for the corrected comparison between global C: defaults and effective project paths on E:.

No Docker configuration is present in the SolanaMEV project; it uses Apptainer, so global Docker storage was not inspected. The project `.gitignore` excludes caches, Python/test bytecode, temporary files, large CAR/gzip/Parquet bodies, bulk RPC response directories and generated run directories while retaining recipes, scripts, lockfiles, manifests, reports and small audit outputs. See [the E-drive environment instructions](../environment/README.md), [before snapshot](m1-05-local-storage-before-retry-20261113.json) and [final snapshot](m1-05-local-storage-after-final-20261113.json).

The requested smoke check **passed** using the existing `solmev.sif`: Windows uv/pip/temp/bytecode paths resolved to E:, the WSL Apptainer cache/temp paths resolved to the E-resident WSL filesystem, pinned CPU packages and Polars/DuckDB/PyG smoke operations passed, and the generated reports were written under `validation/` on E:. No build, package install, SIF rewrite, data cleanup or data re-download occurred. Existing evidence: `m1-05-windows-env-smoke-20261113.json`, `m1-05-wsl-env-smoke-20261113.json` and `m1-05-container-smoke-20261113.json`.

**Completion boundary:** the local M1-05 measurements, resource projection, E-drive inventory/configuration and requested smoke verification are complete. UIT quota, network access/VPN, Slurm limits, GPU/MIG, and validation of the 48–60 MIG-hour assumption remain unknown and are assigned to S-05. No storage was deleted or moved; no M2 data collection was started.
