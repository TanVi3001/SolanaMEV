# M2 LOCAL-FIRST execution readiness

**Date:** 2026-11-15
**Purpose:** Set the execution mode for M2 without changing research scope, Definition of Done, or Notion task status. M2 is data collection and QC; this plan does not authorize GNN training, causal estimation, counterfactual replay, HPC jobs, or full collection.

## Readiness levels

| Level | What it covers | Current decision |
|---|---|---|
| `LOCAL_DEV` | Code/config/schema work, metadata and source audits can use existing files now. Focused unit tests are included at this level but require a verified pinned runtime. It may use existing outputs; do not repeat pilots or validations that already passed without a specific defect to check. | **GO for read-only/source/code work; tests CONDITIONAL.** HPC is not a prerequisite. Windows has uv/Python installed but no project `.venv` and the locked dependency environment is unverified; the existing SIF is present, but the WSL/Apptainer route was not verified in this snapshot. Route any future cache/temp writes to E: first. |
| `LOCAL_BOUNDED` | Ingest and QC an uncollected, manifest-defined `slot_range`, preferably 64–256 slots per range, one range at a time. Retain raw response/checkpoint, Parquet, manifest, QC and hashes on E:. | **NO-GO at this snapshot; conditional later.** Free RAM varied from 0.89 to 1.16 GiB during this audit, below the 2.05 GiB planning reserve derived from the existing replay benchmark. Windows process `TEMP/TMP` still point to C:. Do not start a chunk until the preflight below passes and a specific uncollected range has a stated verification objective. |
| `FULL_COLLECTION` | All Tier-A windows required by the approved design; the unchanged 40-epoch/10% Tier-B sample plus its buffers; required leader/BAM metadata; full completeness, provenance and QC. | **NO-GO.** Local E: cannot retain the projected full outputs. No M2-specific long-term destination, quota/access, recovery upload path, or plan-level full-window completeness finalizer is verified. This is a storage/design/source gate, not an HPC gate. |

These are operational readiness levels, not new research phases or reduced DoD. A chunked job remains part of the original full Tier-A/Tier-B collection. Keep raw CAR remote by immutable source reference and continue to produce required derived Parquet and completeness evidence; do not treat a remote CAR URL as a substitute for deliverables.

## Resource audit (read-only snapshot)

| Resource | Current observation | Impact |
|---|---:|---|
| C: free | 267,550,720 B (about 255 MiB) | Avoid new project temp/cache writes here. Do not delete existing content to make room. |
| D: free | 22,800,986,112 B (21.24 GiB) | Not selected as the project's data path. |
| E: free | 29,311,741,952 B (27.30 GiB) | Use for bounded project inputs, raw responses, Parquet and project caches. Not enough for full M2 retention. |
| Physical RAM | 12,578,578,432 B total; latest free sample 1,241,264,128 B (1.16 GiB). An earlier sample in the same audit was 0.89 GiB. | Current free RAM is below the existing 2.05 GiB planning reserve; no new ingest/replay chunk was run. |
| Windows process `TEMP` / `TMP` | Both `C:\TEMP`; directory measured at 544,257,813 B | Current shells can write more temporary files to the nearly full C: drive. Use the existing process-scoped helper before future Python/uv/pytest work; do not change user/system variables. |
| uv cache / pip cache | `UV_CACHE_DIR` unset; default uv cache on C: 1,318,662,001 B / 27,757 files; pip cache on C: 457,413,938 B / 1,110 files | Leave them untouched. Redirect future process cache writes to E:; this does not relocate or remove current C: cache content. |
| Existing project `.cache` on E: | 6,311,165 B / 300 files | Small existing cache; preserve it. |
| Existing research data on E: | raw 3,381,619,418 B; derived 6,419,224,748 B; tmp/checkpoints 183,120,552 B | Preserve existing raw, Parquet, logs and checkpoints. |
| WSL | Ubuntu is Running; `SolMEVBuilder` and `docker-desktop` are Stopped. Builder VHDX on E: is 5,682,233,344 B. | VHDX host file size does not reveal free space inside ext4. A prior read-only builder start/inspection returned `WSL/E_UNEXPECTED`; do not start, move, reset, unregister or delete it during this snapshot. |
| Apptainer | Existing `solmev.sif` on E: is 431,628,288 B and retained. The Windows host has no `apptainer` command; cache/TMP inside the stopped builder remain unknown. | Reuse the SIF; do not rebuild it. Verify builder and ext4 free space only after a later resource gate. |
| Pinned Python runtime | Windows `uv 0.13.5`; system Python `3.11.9`; no `.venv` under `research/solana/environment` or `research/solana/pipeline` was found. | The project pins Python 3.11 and dependencies in `environment/pyproject.toml` + `uv.lock`; the Windows dependency environment was not verified. Do not run `uv sync` while cache/temp would write to C:. |
| Backup scheduler | `SolanaMEV-Drive-Backup` is Disabled | Keep Disabled. The general backup excludes CAR/Parquet and research raw/derived; it is not the M2 destination. |

The local-first helpers already exist: [Windows process environment](../environment/activate-solana-env.ps1) routes uv, pip, bytecode, pytest and temp paths to `research/solana/.cache`; [WSL environment](../environment/activate-solana-wsl.sh) routes Apptainer cache/temp to Linux ext4 inside the WSL distro and project caches to E: via `/mnt/e`. Neither was sourced in this audit. The Windows helper is process-scoped and does not edit system TEMP/TMP. The WSL helper creates its directories when sourced; do not source/start it until the builder and memory gate are safe.

### Safe preflight before any new bounded run

1. Recheck E: free space, RAM, process `TEMP/TMP`, and whether the selected existing runtime is usable. Do not use an older snapshot as authorization.
2. In a fresh PowerShell session, dot-source the existing helper: `. .\research\solana\environment\activate-solana-env.ps1`; verify the printed paths point to E:. This creates/reuses only project cache directories on E: and does not clean old caches.
3. Require at least **2.05 GiB free RAM** (the prior planning reserve) and at least **5 GiB free on E:** before a 64–256-slot chunk. These are conservative operational guards, not research DoD or guarantees of fit. Recalculate if the target range/source has a larger measured envelope.
4. For unit tests, first verify access to the existing pinned runtime. If using Apptainer, verify `SolMEVBuilder` can start and inspect its ext4 free space without rebuilding/moving the distro; do not rebuild the SIF. A Windows `uv` environment is an alternative only after its locked dependencies can be verified with cache/temp on E:. Do not attempt HPC as a workaround for this small local gate.
5. Choose one **uncollected** range from the frozen Tier-B manifest or an S-01-consistent Tier-A window and write the objective before running (e.g., “complete this range with zero unresolved fetch/QC errors and verify resume without duplicate signatures”). Do not rerun the passing e1064/768-slot pilots merely to test the pipeline.

## Reuse the existing chunk/checkpoint pipeline

- `j1_jobs.py` already splits source windows into deterministic ranges (`--unit-slots`; default is 10,000, so a bounded execution can set 64, 128 or 256). This changes processing granularity only. It must not change the frozen Tier-B 64-slot sampling clusters, selected epochs, 10% fraction, seed, buffers, weights or inclusion probabilities.
- J1 uses a plan hash, per-unit lock and checkpoint; completed ranges are verified before reuse. It publishes each completed range through a staging directory and atomic rename, and checks manifest identity, source config, Parquet byte count/SHA/row count and QC. Failures preserve attempt/staging evidence for inspection; do not auto-delete it.
- `run_pilot.py` uses a per-slot checkpoint keyed by source slot-index hash, caches compressed raw block responses with raw/gzip hashes, retries failed requests, processes cached responses one at a time, and writes Parquet, manifest and QC. Its default fetch concurrency is eight; for a first local CPU chunk use one worker and a small fetch batch (2–4 slots), configured for that run. Keep retry counts bounded and preserve failed attempts.
- Use `--data-root` on E: for every run. Preserve the run's source CID/config and hashes, slot range, runtime/parser/schema versions, row counts, present/skipped/fetch-error counts, duplicate counts, DEX decode coverage, Parquet hashes and checkpoint hash. Resume only against the identical plan/config digest.
- Existing M2-06 QC can reconcile the saved pilot/range artifacts and produces a quality-by-range report. A generic finalizer that proves every slot/range in the eventual approved Tier-A windows and the complete frozen Tier-B sample is not yet evidenced. Add that narrowly to the current QC path before claiming full collection; do not create a second ingest framework.
- Long-term backup must use a separately verified M2 destination and preserve each local chunk until remote size/checksum and a restore/read-back check pass. The general Drive backup engine is not eligible. Never delete local raw data or checkpoints based on a successful upload alone.

The M1-05 pilot measured 3,032,727,587 B raw-response + Parquet for 2,000 slots; its 25% envelope was 3,790,909,484 B. Linear scaling suggests about 0.12–0.49 GB with the same margin for 64–256 slots, but content varies, so this is a planning estimate only. The full-M2 raw+Parquet projection remains about 8.19 TB with margin and is far beyond local E:. No existing pilot was rerun for this strategy review.

## M2 task readiness matrix

All four Notion tasks remain `Chờ kiểm chứng`; this review changes no status or DoD.

| Task | Can continue now at `LOCAL_DEV` | `LOCAL_BOUNDED` / long-term storage | S-01 or other blockers |
|---|---|---|---|
| **M2-01 Tier A** | Yes: source/header/index metadata audit, manifest/schema work, and checking coverage for candidate windows. Reuse the six passing metadata preflights and existing e1020/Alpenglow pilot evidence. | Once safe, ingest only uncollected chunks in the eventual Tier-A manifest. Full Tier A needs durable Parquet/raw-response retention and per-window completeness/provenance; E: cannot hold it. | **Depends on S-01 technical windows/estimands.** Preserve BAM, all four slot-time steps and Alpenglow. Exact BAM adoption remains unknown. |
| **M2-02 Tier B** | Yes: audit the unchanged seed `20261113`, selected 40 epochs, cluster/buffer list, inclusion weights and source preflights; no resampling. | Once safe, process uncollected ranges in the same frozen manifest, with per-range checkpoint/QC. Full selected sample needs long-term storage. | S-01 is needed to establish how this sample supports all RQs. The frozen selection contains only 4 of the 17 Alpenglow event-study epochs 1056–1072; keep the seed/sample intact and record the coverage gap, do not imply complete event-study coverage. Source-access gaps also remain. |
| **M2-03 leader schedule** | Yes: local source audit/reconstruction work using compact schedule and stake-vintage evidence. Existing e1037/e1053/e1064 schedule outputs and the 861-page e1064 ValidBlocks audit need no rerun. | Small leader sidecars/Parquet can be retained on E: and checksummed; no full CAR or HPC is required for the remaining source investigation. | e1020/e1024 vintage-correct mapping is still missing; 590 Old Faithful-only e1064 slots remain unexplained. Those are source/definition blockers, not a reason to block other local tasks. |
| **M2-06 QC / Table 2** | Yes: inspect/extend the current schema, report and QC code locally. Do not repeat the already passing pilot QC absent a defect. | Run incremental QC on each new chunk as it is produced. Final task acceptance needs all required Tier-A/B outputs, complete denominators/coverage and durable evidence. | Depends on upstream A/B and leader data. DEX/pool denominator is incomplete; a Dune export is still absent (public RPC is not Dune). |

`LOCAL_DEV` can proceed in parallel with the unresolved HPC account/quota because no HPC is needed for code, local metadata, small source files, or offline evidence. `LOCAL_BOUNDED` is not cleared at the current snapshot due to memory/TEMP/runtime and lack of a named uncollected range. `FULL_COLLECTION` remains blocked by design/source coverage and durable storage; HPC becomes an optional scale-out path only if measured local throughput or scratch cannot meet the collection plan.

## Reproduction and scope boundary

Read-only commands used included `Get-Volume`, `Get-CimInstance Win32_OperatingSystem`, cache/path inventory, `wsl -l -v`, `wsl --status`, and `Get-ScheduledTask`. Pipeline behavior was audited from `j1_jobs.py`, `run_pilot.py`, `tier_b_sampling.py`, `m2_06_qc.py`, and the two existing activation helpers. No package was installed, no test/pilot/ingest was rerun, no WSL distro was started, and no data/cache/checkpoint/SIF was moved or deleted. Notion status and DoD were left unchanged.
