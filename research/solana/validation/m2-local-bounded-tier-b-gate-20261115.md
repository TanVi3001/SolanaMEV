# M2 LOCAL_BOUNDED Tier-B chunk preflight

**Date:** 2026-11-15
**Decision:** **NO-GO — no ingest was started.**
**Scope:** Prepare at most one 64-slot range from the frozen Tier-B sample. No research scope, sampling manifest, Notion DoD, or task status was changed.

## Gate summary

| Gate | Observation | Result |
|---|---|---|
| C: available space | 261,226,496 B (0.243 GiB); Windows temp is on C: unless a process sources the helper. | **FAIL** — critically low for a new Windows/runtime workload. No files were removed. |
| E: available space | 29,311,541,248 B (27.299 GiB), versus the 5 GiB minimum. | **PASS** for one estimated chunk; not a full-collection destination. |
| RAM | 1,393,188,864 B free (1.298 GiB), below the 2.05 GiB minimum. `vmmemWSL` was about 1,519.9 MiB in the process sample. | **FAIL**. No process was stopped. |
| Ingest process collision | No other `run_pilot`, J1 worker, `faithful-cli`, Apptainer, or M2 ingest process was found. | **PASS**. |
| Process-scoped E: temp/cache | `activate-solana-env.ps1` routed this PowerShell process and its children to `research/solana/.cache/{uv,pip,pycache,pytest,tmp/windows}`. | **PASS** for a future command that sources the helper in its own process. User/system environment was not changed. |
| Pinned Python / lock | `uv 0.13.5`; Python `3.11.9`; `uv lock --check --python 3.11 --offline` exited 0 and resolved 36 locked packages. | **PASS** for lock consistency only. |
| Pinned dependencies | No project `.venv` was found; `pyarrow`, `polars`, `duckdb`, `torch`, and `torch-geometric` are not installed in Windows Python. | **FAIL** for executing the pipeline/tests in this runtime. No sync/download was attempted. |
| WSL / Apptainer route | Existing SIF retained; Windows host has no `apptainer` command. WSL/SIF was not started, reset, or rebuilt; the previous builder inspection issue is recorded in the readiness report. | **UNVERIFIED**; not needed to explain the current no-go. |
| Required fetch limit | Frozen epoch config sets `fetch_workers=8`; it omits `fetch_batch_size_slots`, whose runtime default is 16. J1 currently copies this config and exposes no per-run worker/batch override. | **FAIL** against this task's one-worker / 2–4-slot requirement. The pinned source config was not changed. |

All mandatory conditional-run gates are not met. The RAM and C: failures alone require stopping before ingest; the Windows dependency environment and worker cap also need resolution. No test, RPC, CAR download, collection, or pipeline run was performed.

## Frozen candidate and collision checks

The candidate was selected from the existing seed-`20261113`, 40-epoch, clustered-10% Tier-B manifest. The sample, buffers, weights, and manifest were not altered.

| Field | Value |
|---|---|
| Epoch | `741` |
| Half-open range | `[320113280, 320113344)` — 64 requested slots |
| Cohort / sampling cluster / stratum | `tier-b-sampled` / `tier-b:e741:c20` / `tier-b-time-q1` |
| Frozen range id | `r-455441b9302193db` |
| Inclusion probability recorded in range item | `0.01149425287356322` |
| Source config | `research/solana/pipeline/configs/m2-02/epoch-741.json` |
| Candidate-only source preflight | `preflight_passed_candidate_only`; CAR header/root and HTTP range capability were checked. The 787,590,537,464-byte CAR was not downloaded. |
| Local slot-index check | 64 index rows exist for the requested range. This is not evidence that all 64 slots are produced blocks or that RPC fetch will succeed. |
| Existing checkpoint / derived output | Exact range checkpoint, ordinary derived output, and J1 output directory are absent. It does not overlap the 12 earlier pilot ranges. |

An independent read-only lookup in the actual frozen files confirms cluster 20 is in `sampled_cluster_runs`, not `buffer_cluster_runs`. The epoch-741 weights are `p_epoch=0.11494252873563218`, `p_cluster=0.1`, and `p_sample=0.01149425287356322`; their product matches the source-window value. The old J1 range item omits `cluster_id`, `is_buffer`, and the two component probabilities. The source window and sampling manifest provide those fields. The new runner enriches an in-memory copy from those hashed inputs and records the mapping provenance; the frozen plan and window files remain unchanged.

The J1 plan's embedded digest is `5330cf8f104a94b96ea07ecb5dddaf6b1893cf41310b728b5084a44ef75cec6b`. If later authorized and all gates pass, expected artifacts are the per-slot raw/checkpoint records plus `slots.parquet`, `transactions.parquet`, `instructions.parquet`, `swaps.parquet`, `errors.parquet`, manifests, QC, and hashes under the E:-based data root. These outputs do **not** exist for this attempt.

### Input checksums

| Input | Bytes | SHA-256 |
|---|---:|---|
| Frozen Tier-B manifest `research/solana/pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json` | 10,996,376 | `365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f` |
| Source windows `research/solana/data/raw/m2-02/tier-b-source-windows.json` | 21,877,404 | `b14de7a0fbab358ef23d091a902609f7a51f7e0c2e0f991c8205b78c8ac39a62` |
| J1 plan `research/solana/data/raw/m2-02/tier-b-job-plan.json` | 32,748,600 | `7c8a48e42bf496fabb8954bad5fed61f480ee5a5121f337d962bd455d536b04b` |
| Epoch 741 source config | 879 | `d6f36f80091b529a5d7d2af6d5c25452d590462c371c811b7ab0d6e8a1f6ceb6` |
| Epoch 741 source preflight | 1,390 | `8f39b9d3b7e4db49a20382cf8a880df603e81b6e52e863f11bdc489bd90e2cda` |

## Storage estimate and C: recovery options

M1-05 measured 3,032,727,587 B of raw response plus Parquet for 2,000 slots. Linear scaling with its 25% planning margin estimates about **121 MB (116 MiB)** for 64 slots. This is an estimate, not a bound; block sizes and output density vary. E: has ample space for that estimate, but the other gates fail.

No C: cache, temporary file, research data, checkpoint, WSL/VHDX, or SIF was deleted or moved. Measured recreatable cache candidates are:

| Candidate, not deleted | Size | Note |
|---|---:|---|
| `C:\Users\Le Tan Vi\AppData\Local\uv\cache` | 1,318,662,001 B | Deleting would require future downloads; ask first. |
| `C:\Users\Le Tan Vi\AppData\Local\pip\cache` | 457,413,938 B | Deleting would require future downloads; ask first. |
| `C:\TEMP` | 537,550,895 B | Contains about 535 MB under `DiagOutputDir` with recent Remote Desktop diagnostic traces; not a safe cleanup target in this audit. |

Even removing both package caches would yield only about 1.90 GiB free on C: at the observed baseline, and would not address the RAM or pinned-dependency gates. No cleanup is recommended as an automatic step.

## Runtime and reproducibility notes

- The helper can be applied to a future command from the repository root with `. .\research\solana\environment\activate-solana-env.ps1`; it is process-scoped.
- Lock check used: `uv lock --check --python 3.11 --offline` from `research/solana/environment`.
- No `uv sync`, package download, focused test, WSL startup, or SIF rebuild was run.
- At the initial preflight, `run_pilot.py` defaulted to twice the worker count and J1 had no runtime override. The follow-up below adds an isolated one-range command that fixes the worker count and allows only batch sizes 2–4 while retaining the frozen source-config hash.
- Before a future run: recover C: headroom and RAM, verify a usable pinned dependency runtime without a large rebuild, then repeat only the resource gates. Do not refetch or overwrite a completed range; use the existing completion verification for idempotency.

## M2 impact

- **M2-01:** continue LOCAL_DEV source/manifest work and reuse passing pilots. No new Tier-A collection; full collection still needs its approved windows and durable storage.
- **M2-02:** the frozen Tier-B sample remains unchanged. This range is prepared but not processed; no sample-level collection claim is made.
- **M2-03:** offline leader-source work can continue independently; this chunk does not resolve e1020/e1024 or the e1064 discrepancy.
- **M2-06:** offline schema/QC work can continue; no new rows are available to include.

M2 task status and Notion DoD remain unchanged. No real candidate raw data, checkpoint, Parquet, or QC output was created. Focused runner tests used disposable temporary fixtures.

## Reproduction

From `E:\BlockChain\NCKH_BlockChain` in PowerShell:

```powershell
. .\research\solana\environment\activate-solana-env.ps1
uv --version
python --version
Push-Location .\research\solana\environment
uv lock --check --python 3.11 --offline
Pop-Location
```

The environment helper is process-scoped; open a new process and source it there before any future project temp/cache writes.

## Follow-up: one-range runner preparation

Latest read-only checks found C: at 263,143,424 B (0.245 GiB), E: at 29,308,690,432 B (27.296 GiB), and free RAM at 1,193,648,128 B (1.112 GiB). Free RAM varied between 1.112 and 1.905 GiB across follow-up samples; every sample is below the 2.05 GiB minimum. The latest top process sample showed `vmmemWSL` at 1,517.5 MiB, VS Code at 741.5 MiB, and Chrome at 499.8 MiB. No separate ingest process was found. C: and RAM still fail the conditional-run gates; ingest remains stopped.

`research/solana/pipeline/j1_jobs.py` now has a focused `run-range` command. It requires expected SHA-256 values for the frozen J1 plan and sampling manifest, verifies the source-window plan against the digest embedded in the J1 plan, and derives the missing row-level Tier-B fields from the manifest's selected cluster ranges. The live candidate was read-only validated as `cluster_id=e741:c20`, `is_buffer=false`, `p_epoch=0.11494252873563218`, and `p_cluster=0.1`. The command accepts only one sampled range of exactly 64 slots; fixes workers at 1; restricts batch size to 2–4 (default 4); writes a range-specific atomic checkpoint; locks the parent J1 unit to prevent concurrency; preserves the source-config hash; records runtime settings and metadata provenance; and reuses the staged atomic Parquet publication and output verifier. The verifier checks runtime-config SHA-256 against the saved config when present. Resume rejects changed plan/runtime config; a completed output is verified without refetch or overwrite.

Validation performed with process-scoped E: temp/cache and system Python 3.11.9:

- `py_compile` for `j1_jobs.py` and its focused test module: **PASS**.
- `python -m unittest research.solana.pipeline.tests.test_j1_local_range_runtime -v`: **4/4 PASS** (worker/batch limits, unique range lookup, frozen-manifest metadata enrichment, immutable/idempotent runtime config, and mocked checkpoint/retry/idempotency flow).
- `python j1_jobs.py run-range --help`: **PASS**.
- Full pinned pipeline dependencies remain absent on Windows. The focused tests cover the stdlib orchestration path; they do not verify RPC, CAR decode, Parquet production, or the full pinned pipeline runtime.

No collection, RPC request, CAR download, Parquet output, or pipeline QC was performed. The tested command shape for a later run is:

```powershell
python .\research\solana\pipeline\j1_jobs.py run-range `
  --plan .\research\solana\data\raw\m2-02\tier-b-job-plan.json `
  --expected-plan-sha256 5330cf8f104a94b96ea07ecb5dddaf6b1893cf41310b728b5084a44ef75cec6b `
  --sampling-manifest .\research\solana\pipeline\evidence\m2-02\tier-b-sampling-manifest-20261113.json `
  --expected-sampling-manifest-sha256 365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f `
  --range-id r-455441b9302193db `
  --data-root .\research\solana\data `
  --max-attempts 3 `
  --fetch-batch-size-slots 4
```

This command was **not** run. It remains gated on C: recovery, at least 2.05 GiB free RAM, and verification of the pinned dependency runtime.
