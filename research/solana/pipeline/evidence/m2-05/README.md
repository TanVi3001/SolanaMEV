# M2-05 — J1 job array, checkpoint and manifest

## Result

**Implementation and offline control-flow smoke: passed. M2-05 acceptance: waiting for verification.**

The planner and worker now support reviewed source windows, deterministic
approximately 10,000-slot units, an array-index-to-unit mapping, source/config
hash pinning, cross-window overlap rejection, per-unit locks and atomic JSON
checkpoints. A range is marked `done` only after the child manifest/QC are
complete and every Parquet file's SHA-256, byte count and metadata row count
match. The worker publishes a staged range directory by same-filesystem atomic
rename. Completed outputs are verified and skipped on rerun; failed staging
directories remain available for diagnosis. Failures are marked `retry` until
the configured attempt threshold and `failed` at the threshold; a deliberate
rerun can resume either state.

`jobs/submit_j1.sh` compiles the pending task IDs from checkpoints and limits
array concurrency. Both it and `jobs/j1_fetch_filter.sbatch` refuse Slurm work
unless `SOLMEV_HPC_PROFILE_VERIFIED=1`. This is a software gate; it does not
mean S-05 is verified. It must only be set after recording the real HPC
filesystem/quota, Slurm and Apptainer profile. Cache and temporary paths are
parameterized under the chosen HPC data root; no UIT host, quota or resource
assumption is hard-coded.

## Offline smoke evidence

The dated report
[`smoke-run-20261113.json`](smoke-run-20261113.json) was produced with the
existing `solmev.sif` on `SolMEVBuilder`, Python 3.11 / PyArrow 26.0.1. It
replaced only the worker subprocess with a deterministic synthetic stub, while
exercising the actual plan compiler, checkpoint code, file lock, `run_one_range`
publisher, Parquet verifier, atomic directory rename, and resume path. The
smoke covered:

- plan creation and identical rerun;
- 25,000 requested slots split into 10,000 / 10,000 / 5,000 units;
- cross-cohort overlap rejection;
- retry and attempt-limit `failed` states;
- successful independent unit despite another unit's failure;
- retry/resume, Parquet checksum/row-count verification and done-unit skip;
- preservation of failed `.tmp` staging directories for inspection.

The harness used a temporary directory under `research/solana/data/derived`,
made zero RPC calls, submitted zero Slurm jobs, and removed its own synthetic
files after recording the compact JSON result. The report is control-flow
evidence only; it contains no Solana observations and does not establish runtime
performance or HPC capacity.

## Revalidation — 2026-11-13

A fresh run first exposed a stale synthetic source config: it omitted
`start_slot` and `end_slot_exclusive`, which the current range-config builder
uses to retain the source index bounds. The worker correctly refused to proceed
with that invalid fixture. The smoke harness was fixed to provide valid source
bounds and now asserts that each generated range config preserves them; the J1
production path was not changed. The follow-up run passed all control-flow
checks with Python 3.11.18 and PyArrow 26.0.1 in the existing `solmev.sif`.

The new [rerun report](smoke-rerun-20261113.json) has SHA-256
`228e8c07df644d4f90ac780d55df81bae903b953b3436aec401d53716524b633`.
It confirms 25,000 synthetic slots split into 10,000/10,000/5,000 units,
source-index bounds preserved, idempotent planning, overlap rejection,
checkpoint retry/failed/resume, independent-unit completion, Parquet metadata
and checksum verification, atomic publish, and done-unit skipping. It again
made zero RPC calls and submitted zero Slurm jobs; it does not satisfy the
real-range or S-05 acceptance gates.

## Gates and remaining work

- **S-01 open:** final protocol dates, eligible epochs and Tier A/B windows have
  not been frozen. The supplied template is not an ingestible research plan.
- **S-05 open:** UIT SSH/VPN access, storage quota, Slurm array limits, scheduler
  resource requests and Apptainer/GPU profile have not been verified.
- No real CAR range has been run through the array worker, and no Slurm job has
  been submitted. The next evidence step is to resolve S-01, write/review the
  versioned source-window manifest, then complete S-05 and run one real range
  before expanding the array.

Accordingly, M2-05 is **Chờ kiểm chứng**, not complete.
