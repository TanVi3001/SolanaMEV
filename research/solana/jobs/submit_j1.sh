#!/usr/bin/env bash
set -euo pipefail

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }

[[ "${SOLMEV_HPC_PROFILE_VERIFIED:-}" == "1" ]] || fail "S-05 profile is not verified; refusing to submit to Slurm"
[[ -n "${SOLMEV_PROJECT_ROOT:-}" && -d "$SOLMEV_PROJECT_ROOT" ]] || fail "set SOLMEV_PROJECT_ROOT to the checked-out SolanaMEV repository on the HPC filesystem"
[[ -n "${SOLMEV_DATA_ROOT:-}" ]] || fail "set SOLMEV_DATA_ROOT to the approved project data filesystem"
[[ -d "$SOLMEV_DATA_ROOT" ]] || fail "SOLMEV_DATA_ROOT does not exist: $SOLMEV_DATA_ROOT"
[[ -n "${SOLMEV_SIF_PATH:-}" && -f "$SOLMEV_SIF_PATH" ]] || fail "set SOLMEV_SIF_PATH to the existing, approved SolMEV SIF"
[[ -n "${SOLMEV_J1_PLAN:-}" && -f "$SOLMEV_PROJECT_ROOT/$SOLMEV_J1_PLAN" ]] || fail "set SOLMEV_J1_PLAN to a plan path relative to SOLMEV_PROJECT_ROOT"
command -v sbatch >/dev/null || fail "sbatch is unavailable in the verified HPC profile"
command -v apptainer >/dev/null || fail "apptainer is unavailable in the verified HPC profile"

CONCURRENCY="${SOLMEV_ARRAY_CONCURRENCY:-8}"
[[ "$CONCURRENCY" =~ ^[1-9][0-9]*$ ]] || fail "SOLMEV_ARRAY_CONCURRENCY must be a positive integer"

mkdir -p "$SOLMEV_DATA_ROOT"/{tmp,cache/uv,cache/apptainer,logs/j1}
export TMP="$SOLMEV_DATA_ROOT/tmp/submit-$$" TEMP="$TMP" TMPDIR="$TMP"
export UV_CACHE_DIR="$SOLMEV_DATA_ROOT/cache/uv"
export APPTAINER_CACHEDIR="$SOLMEV_DATA_ROOT/cache/apptainer"
export APPTAINER_TMPDIR="$TMP"
mkdir -p "$TMP"

PROJECT_ROOT=$(cd "$SOLMEV_PROJECT_ROOT" && pwd -P)
DATA_ROOT=$(cd "$SOLMEV_DATA_ROOT" && pwd -P)
SIF_PATH=$(cd "$(dirname "$SOLMEV_SIF_PATH")" && printf '%s/%s' "$PWD" "$(basename "$SOLMEV_SIF_PATH")")

PENDING=$(apptainer exec --cleanenv \
  --bind "$PROJECT_ROOT:/work/solana" \
  --bind "$DATA_ROOT:/data" \
  "$SIF_PATH" \
  /opt/venv/bin/python /work/solana/research/solana/pipeline/j1_jobs.py pending-ids \
    --plan "/work/solana/$SOLMEV_J1_PLAN" --data-root /data)
[[ "$PENDING" =~ ^[0-9]+(,[0-9]+)*$ ]] || {
  [[ -z "$PENDING" ]] && { printf 'No pending J1 array units.\n'; exit 0; }
  fail "pending-id output is malformed: $PENDING"
}

SBATCH_ARGS=(--array="${PENDING}%${CONCURRENCY}"
  --output="$DATA_ROOT/logs/j1/%x-%A_%a.out"
  --error="$DATA_ROOT/logs/j1/%x-%A_%a.err")
if [[ -n "${SOLMEV_SBATCH_ACCOUNT:-}" ]]; then SBATCH_ARGS+=(--account="$SOLMEV_SBATCH_ACCOUNT"); fi
if [[ -n "${SOLMEV_SBATCH_PARTITION:-}" ]]; then SBATCH_ARGS+=(--partition="$SOLMEV_SBATCH_PARTITION"); fi
if [[ -n "${SOLMEV_SBATCH_CPUS:-}" ]]; then SBATCH_ARGS+=(--cpus-per-task="$SOLMEV_SBATCH_CPUS"); fi
if [[ -n "${SOLMEV_SBATCH_MEMORY:-}" ]]; then SBATCH_ARGS+=(--mem="$SOLMEV_SBATCH_MEMORY"); fi
if [[ -n "${SOLMEV_SBATCH_TIME:-}" ]]; then SBATCH_ARGS+=(--time="$SOLMEV_SBATCH_TIME"); fi

cd "$PROJECT_ROOT"
sbatch "${SBATCH_ARGS[@]}" research/solana/jobs/j1_fetch_filter.sbatch
