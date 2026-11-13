# J1 job-array runner

The J1 runner turns a **reviewed** source-window manifest into bounded Slurm
array units. It reads the existing CAR pipeline config, writes each output into
a unique `.tmp` staging directory, checks the child manifest/QC/Parquet hashes
and row counts, then atomically renames the directory to its final range path.
The JSON checkpoint is also replaced atomically. Completed range outputs are
verified and reused on restart; a lock prevents two workers from publishing the
same unit concurrently.

## Current readiness

The planner and runner are implemented and have a synthetic local smoke report.
No approved full M2 window set has been frozen or ingested. A bounded M2-02
Tier-B pilot has passed through the local J1 worker over 12 manifest-derived
ranges; see the [M2-02 report](../pipeline/evidence/m2-02/README.md) and
[M2-05 evidence](../pipeline/evidence/m2-05/README.md). It did not use Slurm or
verify HPC runtime. S-01 must resolve protocol dates and event windows before
preparing the final source manifest. S-05 must verify HPC access, storage/quota,
Slurm limits, and Apptainer availability before any job is submitted. The
submit script refuses to call `sbatch` unless
`SOLMEV_HPC_PROFILE_VERIFIED=1`; that flag must only be set after the S-05
evidence has been reviewed. The static `0-47%8` directive is the example from
the task brief; the submit wrapper overrides it with the actual pending IDs and
concurrency limit.

## Source-window format

Start from `../pipeline/configs/j1-source-windows.template.json`. Replace the
placeholder with a reviewed plan ID and provide one window per approved
sampling unit:

```json
{
  "schema_version": "j1.source-windows.v1",
  "plan_id": "m2-tier-a-reviewed-v1",
  "sampling": {"design": "document design and seed", "seed": 2026},
  "windows": [
    {
      "window_id": "tier-a-event-01",
      "cohort_id": "tier-a",
      "stratum": "pre-bam",
      "epoch": 1064,
      "start_slot": 459648000,
      "end_slot_exclusive": 459658000,
      "source_config": "pipeline/configs/m2-01/epoch-1064.json",
      "sampling_probability": 0.25,
      "sampling_cluster_id": "validator-or-pool-cluster-id"
    }
  ]
}
```

The numbers above only demonstrate the schema; they are not an approved M2
window. Windows may be discontinuous. The planner splits them at approximately
10,000 requested slots, groups compatible ranges into units no larger than
10,000 slots, rejects overlaps within an epoch, and pins both the source-plan
hash and source-config hashes. Keep the design, seed, inclusion probabilities,
cluster IDs, epoch rationale, and exclusions in the reviewed source manifest.

## Local plan inspection

Use the pinned SolMEV Apptainer image and an E-backed data root for the plan and
its generated outputs. Do not use a Windows drive path from a Linux shell.

```bash
apptainer exec --cleanenv \
  --bind "$SOLMEV_PROJECT_ROOT:/work/solana" \
  --bind "$SOLMEV_DATA_ROOT:/data" \
  "$SOLMEV_SIF_PATH" \
  /opt/venv/bin/python /work/solana/research/solana/pipeline/j1_jobs.py plan \
    --input /work/solana/research/solana/pipeline/configs/j1-source-windows.json \
    --output /data/raw/j1/job-plan.json
```

Inspect the array size and completed work before submission:

```bash
python research/solana/pipeline/j1_jobs.py count --plan data/raw/j1/job-plan.json
python research/solana/pipeline/j1_jobs.py pending-ids \
  --plan data/raw/j1/job-plan.json --data-root data
```

The first command form assumes the project Python environment has PyArrow
installed for workers; plan/count/pending-ids use only the Python standard
library. The research project uses `/data` on the approved HPC filesystem.

## HPC setup and submission

Only after S-05 is evidenced, set the site-specific variables in an HPC shell:

```bash
export SOLMEV_HPC_PROFILE_VERIFIED=1
export SOLMEV_PROJECT_ROOT=/shared/path/to/SolanaMEV-checkout
export SOLMEV_DATA_ROOT=/approved/project/scratch/SolanaMEV
export SOLMEV_SIF_PATH=/approved/images/solmev.sif
export SOLMEV_J1_PLAN=raw/j1/job-plan.json
export SOLMEV_ARRAY_CONCURRENCY=8
# Set optional account/partition/CPU/memory/time values only to verified site limits.
research/solana/jobs/submit_j1.sh
```

The wrapper computes pending IDs from the checkpoint, directs logs/cache/tmp to
`SOLMEV_DATA_ROOT`, and submits only those IDs. The `.sbatch` worker rechecks
the S-05 gate, sets Linux-side `TMP`, `TEMP`, `TMPDIR`, `UV_CACHE_DIR`,
`APPTAINER_CACHEDIR`, and `APPTAINER_TMPDIR`, then invokes the pinned image.
Apptainer's documented environment variables and Slurm's `%` array concurrency
syntax are linked below.

Retry the same array after inspecting its logs; failed units remain pending.
`--max-attempts` marks a checkpoint `failed` at the configured threshold but
does not delete its ranges or block an operator-triggered retry. A subsequent
attempt records the larger attempt count. `retry` means attempts remain under
the configured threshold; `done` is only written after output verification.

## Checkpoint and outputs

```text
<data-root>/raw/j1/checkpoints/plan=<sha256>/<unit-id>.json
<data-root>/raw/j1/configs/plan=<sha256>/<range-id>.json
<data-root>/derived/j1_ranges/plan=<sha256>/
  .staging/<range-id>.attempt=<n>.<pid>.<nonce>.tmp/  # preserved on failure
  stratum=<name>/epoch=<epoch>/range=<range-id>/      # atomic final directory
    *.parquet
    qc.json
    manifest.json
    worker.log
    j1_range_manifest.json
<data-root>/logs/j1/<job>-%A_%a.{out,err}
```

The wrapper manifest pins the plan, source config, run manifest/QC, worker log,
and every Parquet SHA-256/byte count/row count. A process interrupted while
writing leaves its unique staging directory for inspection; it is never
mistaken for a completed range. The next attempt uses a new staging name and
reuses only a verified final directory.

## Synthetic smoke

`pipeline/smoke_j1_jobs.py` exercises plan idempotency, overlap rejection,
independent array units, retry/failed states, output manifest verification, and
resume without making RPC requests or pretending its synthetic rows are M2
research observations. Its dated JSON result is in `pipeline/evidence/m2-05/`.

## References

- [Slurm `sbatch` and job-array concurrency](https://slurm.schedmd.com/sbatch.html)
- [Apptainer cache and temporary-directory configuration](https://apptainer.org/docs/user/latest/build_env.html)
