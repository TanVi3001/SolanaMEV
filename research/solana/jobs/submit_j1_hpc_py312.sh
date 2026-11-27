#!/usr/bin/env bash
# Guarded Slurm array submitter for HPC UIT (Python 3.12 venv).
# Enforces GVHD rules: max 50 submitted/pending across account uit, max 3 concurrent.
# Usage:
#   SOLMEV_HPC_PROFILE_VERIFIED=1 \
#   SOLMEV_PROJECT_ROOT=/datastore/dungtrt/SolanaMEV \
#   SOLMEV_DATA_ROOT=/datastore/dungtrt/solanamev-data \
#   SOLMEV_VENV_DIR=/datastore/dungtrt/solmev-py312 \
#   SOLMEV_J1_PLAN=raw/j1/tier-a-job-plan.json \
#   bash research/solana/jobs/submit_j1_hpc_py312.sh [--max-tasks 20] [--concurrency 2]
set -euo pipefail

fail() { printf 'STOP: %s\n' "$*" >&2; exit 2; }

MAX_TASKS=20
CONCURRENCY=2
PARTITION="${SOLMEV_PARTITION:-small}"
QOS="${SOLMEV_QOS:-mig1-18}"
ACCOUNT="uit"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --max-tasks) MAX_TASKS="$2"; shift 2 ;;
    --concurrency) CONCURRENCY="$2"; shift 2 ;;
    --partition) PARTITION="$2"; shift 2 ;;
    --qos) QOS="$2"; shift 2 ;;
    *) fail "unknown argument: $1" ;;
  esac
done

[[ "${SOLMEV_HPC_PROFILE_VERIFIED:-}" == "1" ]] || fail "set SOLMEV_HPC_PROFILE_VERIFIED=1 only after S-05 setup smoke passes"
[[ -n "${SOLMEV_PROJECT_ROOT:-}" && -d "$SOLMEV_PROJECT_ROOT" ]] || fail "set SOLMEV_PROJECT_ROOT"
[[ -n "${SOLMEV_DATA_ROOT:-}" && -d "$SOLMEV_DATA_ROOT" ]] || fail "set SOLMEV_DATA_ROOT"
[[ -n "${SOLMEV_VENV_DIR:-}" && -x "$SOLMEV_VENV_DIR/bin/python" ]] || fail "set SOLMEV_VENV_DIR"
[[ -n "${SOLMEV_J1_PLAN:-}" && -f "$SOLMEV_DATA_ROOT/$SOLMEV_J1_PLAN" ]] || fail "plan missing: $SOLMEV_DATA_ROOT/${SOLMEV_J1_PLAN:-}"

if (( CONCURRENCY < 1 || CONCURRENCY > 3 )); then
  fail "concurrency must be between 1 and 3 (GVHD rule)"
fi
if [[ "$PARTITION" == "large" || "$PARTITION" == "full" ]]; then
  fail "partition $PARTITION is not permitted without explicit GVHD approval"
fi

queue="$(squeue -h -A "$ACCOUNT" -o "%i|%T")" || fail "cannot query squeue -A $ACCOUNT"
total_count="$(printf '%s\n' "$queue" | awk -F'|' 'NF >= 2 {n++} END {print n+0}')"
active_count="$(printf '%s\n' "$queue" | awk -F'|' '$2 == "RUNNING" || $2 == "COMPLETING" {n++} END {print n+0}')"
printf 'account=%s submitted_or_pending=%s running_or_completing=%s\n' "$ACCOUNT" "$total_count" "$active_count"

remaining_slots=$(( 50 - total_count ))
if (( remaining_slots <= 0 )); then
  fail "account queue is at the 50-job submitted/pending cap"
fi
if (( MAX_TASKS > remaining_slots )); then
  MAX_TASKS="$remaining_slots"
  printf 'Capping batch size to %s to stay under the 50-job limit.\n' "$MAX_TASKS"
fi

pending_csv="$("$SOLMEV_VENV_DIR/bin/python" "$SOLMEV_PROJECT_ROOT/research/solana/pipeline/j1_jobs.py" pending-ids \
  --plan "$SOLMEV_DATA_ROOT/$SOLMEV_J1_PLAN" \
  --data-root "$SOLMEV_DATA_ROOT")"

if [[ -z "$pending_csv" ]]; then
  printf 'All J1 units in %s are already completed.\n' "$SOLMEV_J1_PLAN"
  exit 0
fi

# Take at most MAX_TASKS IDs from pending_csv
batch_csv="$(printf '%s' "$pending_csv" | tr ',' '\n' | head -n "$MAX_TASKS" | paste -sd ',' -)"
batch_count="$(printf '%s' "$batch_csv" | tr ',' '\n' | wc -l | tr -d ' ')"

mkdir -p "$SOLMEV_DATA_ROOT/logs/j1"
printf 'Submitting %s pending J1 units (concurrency=%s, partition=%s): %s\n' "$batch_count" "$CONCURRENCY" "$PARTITION" "$batch_csv"

sbatch \
  --account="$ACCOUNT" \
  --partition="$PARTITION" \
  --qos="$QOS" \
  --array="${batch_csv}%${CONCURRENCY}" \
  --output="$SOLMEV_DATA_ROOT/logs/j1/j1-%A_%a.out" \
  --error="$SOLMEV_DATA_ROOT/logs/j1/j1-%A_%a.err" \
  --export=ALL \
  "$SOLMEV_PROJECT_ROOT/research/solana/jobs/j1_fetch_filter_py312.sbatch"
