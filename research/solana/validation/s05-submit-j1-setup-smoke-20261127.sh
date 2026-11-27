#!/usr/bin/env bash
# Guarded one-shot submitter for S-05 HPC J1 Python 3.12 setup & network smoke.
# Run on login01 after transferring this script and its .sbatch partner.
set -euo pipefail

ROOT=/datastore/dungtrt/solanamev-hpc-setup-20261127
ACCOUNT=uit
BATCH="$ROOT/s05-hpc-j1-setup-smoke-20261127.sbatch"
ATTEMPT="$ROOT/submission-attempted.txt"

if [[ -e "$ATTEMPT" ]]; then
  printf 'STOP: submission was already attempted. Remove %s only if explicitly rerunning.\n' "$ATTEMPT"
  cat "$ATTEMPT"
  exit 2
fi
if [[ ! -f "$BATCH" ]]; then
  printf 'STOP: batch script is missing: %s\n' "$BATCH" >&2
  exit 2
fi

if ! queue="$(squeue -h -A "$ACCOUNT" -o "%i|%T")"; then
  printf 'STOP: cannot read the account queue; no job submitted.\n' >&2
  exit 2
fi
total_count="$(printf '%s\n' "$queue" | awk -F'|' 'NF >= 2 {n++} END {print n+0}')"
active_count="$(printf '%s\n' "$queue" | awk -F'|' '$2 == "RUNNING" || $2 == "COMPLETING" {n++} END {print n+0}')"
printf 'account=%s submitted_or_pending=%s running_or_completing=%s\n' "$ACCOUNT" "$total_count" "$active_count"

if (( total_count >= 50 )); then
  printf 'STOP: account queue is at the 50-job cap; no job submitted.\n' >&2
  exit 2
fi
if (( active_count >= 3 )); then
  printf 'STOP: account has reached the 3-concurrent-job cap (GVHD rule); no job submitted.\n' >&2
  exit 2
fi

mkdir -p "$ROOT/logs"
set -o noclobber
if ! printf 'attempted_at=%s\n' "$(date -Is)" > "$ATTEMPT"; then
  printf 'STOP: submission-attempt marker already exists; no job submitted.\n' >&2
  exit 2
fi
set +o noclobber

if job_id="$(sbatch --parsable "$BATCH")"; then
  printf 'job_id=%s\n' "$job_id" >> "$ATTEMPT"
  printf 'submitted_job_id=%s\n' "$job_id"
  printf 'stdout=%s/logs/setup-%s.out\n' "$ROOT" "$job_id"
  printf 'stderr=%s/logs/setup-%s.err\n' "$ROOT" "$job_id"
else
  rc=$?
  printf 'sbatch_exit_code=%s\n' "$rc" >> "$ATTEMPT"
  printf 'STOP: sbatch rejected or failed.\n' >&2
  exit "$rc"
fi
