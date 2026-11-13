#!/usr/bin/env bash
#SBATCH --job-name=solmev-j1
#SBATCH --array=0-47%8
#SBATCH --open-mode=append

set -euo pipefail

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }

[[ "${SOLMEV_HPC_PROFILE_VERIFIED:-}" == "1" ]] || fail "S-05 profile is not verified; refusing to run J1 on HPC"
[[ -n "${SOLMEV_PROJECT_ROOT:-}" && -d "$SOLMEV_PROJECT_ROOT" ]] || fail "set SOLMEV_PROJECT_ROOT to the checked-out SolanaMEV repository on the HPC filesystem"
[[ -n "${SOLMEV_DATA_ROOT:-}" ]] || fail "set SOLMEV_DATA_ROOT to the approved project data filesystem"
[[ -d "$SOLMEV_DATA_ROOT" ]] || fail "SOLMEV_DATA_ROOT does not exist: $SOLMEV_DATA_ROOT"
[[ -n "${SOLMEV_SIF_PATH:-}" && -f "$SOLMEV_SIF_PATH" ]] || fail "set SOLMEV_SIF_PATH to the existing, approved SolMEV SIF"
[[ -n "${SOLMEV_J1_PLAN:-}" && -f "$SOLMEV_PROJECT_ROOT/$SOLMEV_J1_PLAN" ]] || fail "set SOLMEV_J1_PLAN to a plan path relative to SOLMEV_PROJECT_ROOT"
[[ "${SLURM_ARRAY_TASK_ID:-}" =~ ^[0-9]+$ ]] || fail "this worker must be started as a Slurm array task"

mkdir -p "$SOLMEV_DATA_ROOT"/{tmp,cache/uv,cache/apptainer,logs/j1}
JOB_TMP="$SOLMEV_DATA_ROOT/tmp/j1-${SLURM_JOB_ID:-local}-${SLURM_ARRAY_TASK_ID}"
mkdir -p "$JOB_TMP"

# Keep host-side Apptainer cache/temp files on the approved data filesystem.
export TMP="$JOB_TMP" TEMP="$JOB_TMP" TMPDIR="$JOB_TMP"
export UV_CACHE_DIR="$SOLMEV_DATA_ROOT/cache/uv"
export APPTAINER_CACHEDIR="$SOLMEV_DATA_ROOT/cache/apptainer"
export APPTAINER_TMPDIR="$JOB_TMP"

PROJECT_ROOT=$(cd "$SOLMEV_PROJECT_ROOT" && pwd -P)
DATA_ROOT=$(cd "$SOLMEV_DATA_ROOT" && pwd -P)
SIF_PATH=$(cd "$(dirname "$SOLMEV_SIF_PATH")" && printf '%s/%s' "$PWD" "$(basename "$SOLMEV_SIF_PATH")")

apptainer exec --cleanenv \
  --bind "$PROJECT_ROOT:/work/solana" \
  --bind "$DATA_ROOT:/data" \
  --env "TMP=/data/tmp/j1-${SLURM_JOB_ID:-local}-${SLURM_ARRAY_TASK_ID}" \
  --env "TEMP=/data/tmp/j1-${SLURM_JOB_ID:-local}-${SLURM_ARRAY_TASK_ID}" \
  --env "TMPDIR=/data/tmp/j1-${SLURM_JOB_ID:-local}-${SLURM_ARRAY_TASK_ID}" \
  --env "UV_CACHE_DIR=/data/cache/uv" \
  --env PYTHONDONTWRITEBYTECODE=1 \
  "$SIF_PATH" \
  /opt/venv/bin/python /work/solana/research/solana/pipeline/j1_jobs.py run-unit \
    --plan "/work/solana/$SOLMEV_J1_PLAN" \
    --task-id "$SLURM_ARRAY_TASK_ID" \
    --data-root /data \
    --max-attempts "${SOLMEV_MAX_ATTEMPTS:-3}"
