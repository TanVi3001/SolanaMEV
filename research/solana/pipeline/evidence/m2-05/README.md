# M2-05 — J1 job array, checkpoint and manifest

## Result

**Implementation, synthetic control-flow smoke, and bounded real-source local worker integration: passed. M2-05 acceptance: waiting for S-01/S-05 and HPC verification.**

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
made zero RPC calls and submitted zero Slurm jobs. This synthetic report alone
does not verify real-source behavior or HPC runtime; real-source local worker
evidence is recorded below.

## Real local range integration — 2026-11-14

The separately authorized bounded M2-02 Tier-B pilot then exercised the J1
worker against Old Faithful data without submitting Slurm work. The local
`j1_jobs.py run-unit` path processed 8 units and atomically published 12 real
sample/buffer ranges (768 requested slot positions) with 60 Parquet files. All
units finished `done`; the independent M2-02 audit re-read the checkpoints,
range manifests, schema/provenance metadata, Parquet hashes and row counts.

For the e741:c5 sample range, an intentional stop after two present blocks
preserved the checkpoint. A later resume was interrupted by the user; the next
attempt reused the checkpoint and finished the 64-slot range with 57 present
blocks, 7 source-index-absent slots, and 0 fetch errors. It took three attempts
in total. This validates real-data local resume and publication, while the
synthetic smoke remains the evidence for independent-unit failure isolation,
retry thresholds, and done-unit idempotence.

See the [M2-02 evidence note](../m2-02/README.md),
[independent pilot audit](../m2-02/tier-b-pilot-audit-20261114.json), and
[resource report](../m2-02/tier-b-pilot-resource-usage-20261114.json). The raw
responses and Parquet remain under ignored local `research/solana/data/`.
No Slurm array job was submitted, so this does not verify UIT worker runtime,
array limits, HPC quota, or scheduler behavior.

## Gates and remaining work

- **S-01 open:** final protocol dates, eligible epochs and Tier A/B windows have
  not been frozen. The supplied template is not an ingestible research plan.
- **S-05 open:** UIT SSH/VPN access, storage quota, Slurm array limits, scheduler
  resource requests and Apptainer/GPU profile have not been verified.
- A real source range has passed through the local J1 worker, but no Slurm array
  job has been submitted. Resolve S-01 and S-05 before submitting any HPC job;
  the local pilot does not replace the reviewed final window manifest or the
  cluster-capacity check.

Prior status before the local acceptance reconciliation: M2-05 was **Chờ kiểm chứng** because Slurm/HPC execution had not been evidenced.

## Notion DoD acceptance reconciliation — 2026-11-14

The two explicit Notion acceptance checks are now evidenced for the J1
implementation and its local runtime:

| Notion acceptance check | Evidence | Result |
| --- | --- | --- |
| Rerunning is idempotent and leaves traceable logs | The synthetic smoke records idempotent planning, completed-unit skip, empty pending IDs, preserved failure staging, and worker publication checks. The real local pilot records per-unit attempts/checkpoints and atomic range manifests. | PASS locally |
| One failed unit does not invalidate others; manifest distinguishes done/failed/retry | The synthetic smoke verifies independent-unit completion, retry and terminal failure states. The real local audit records 8/8 units done, including the resumed unit completed on attempt 3. | PASS locally |

On the acceptance criteria stated on the Notion task, M2-05 is **Hoàn thành**
for the J1 job-array/checkpoint/manifest implementation and local validation.
This status does not claim that the Slurm array was executed or that UIT
HPC/runtime/quota was verified. No Slurm job was submitted. S-05 remains a
separate gate before any HPC job, and the S-01/S-05 gates still prevent broad
M2 data collection.

Evidence: [synthetic smoke report](smoke-rerun-20261113.json), SHA-256
`228e8c07df644d4f90ac780d55df81bae903b953b3436aec401d53716524b633`;
[M2-02 local integration audit](../m2-02/tier-b-pilot-audit-20261114.json),
SHA-256 `19a2eb16c046950bfc92a40a4e6e33ead59d1ac545101fa98f3bef7f13497f70`;
[J1 worker](../../j1_jobs.py), [Slurm array wrapper](../../../jobs/j1_fetch_filter.sbatch),
and [submit guard](../../../jobs/submit_j1.sh). The post-erratum M2-06 QC
rechecked these source reports in [commit c034a38](https://github.com/TanVi3001/SolanaMEV/commit/c034a38).

## Regression check — 2026-11-14

The local J1 smoke was rerun once against the existing SIF after M2-05's
Notion acceptance. All 12 synthetic control-flow checks passed, including
idempotent planning, retry/resume, failed-unit isolation, atomic publication,
and completed-unit skip. It made zero RPC calls and submitted zero Slurm jobs.
Scratch was set to `research/solana/data/tmp` on E:; the smoke's temporary
`j1-smoke-*` directory was cleaned by the script, and no such directory
remained. E: had 31,307,341,824 bytes free before the run.

Command: `wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv --env TMPDIR=/work/solana/data/tmp --env TMP=/work/solana/data/tmp --env TEMP=/work/solana/data/tmp --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif /opt/venv/bin/python /work/solana/pipeline/smoke_j1_jobs.py --scratch-root /work/solana/data/tmp --report /work/solana/pipeline/evidence/m2-05/m2-05-sequential-smoke-20261114.json`

The new [regression report](m2-05-sequential-smoke-20261114.json) is 1,408
bytes, SHA-256 `9de63204552afba94241f6500b811ea017e9d947262ecb4f4ad67da7acb06505`.
This confirms the existing local implementation remains healthy; it does not
change the completed local-scope acceptance or verify UIT Slurm/HPC access.
