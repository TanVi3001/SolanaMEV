#!/usr/bin/env bash
#SBATCH --job-name=solmev-j1-py312
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=12:00:00
#SBATCH --open-mode=append

# HPC UIT Python 3.12 venv worker for J1 (no Apptainer required).
# All outputs, caches, and temporary files stay under SOLMEV_DATA_ROOT on /datastore.
set -euo pipefail

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }

[[ "${SOLMEV_HPC_PROFILE_VERIFIED:-}" == "1" ]] || fail "S-05 HPC Py3.12 setup smoke must PASS before running J1"
[[ -n "${SOLMEV_PROJECT_ROOT:-}" && -d "$SOLMEV_PROJECT_ROOT" ]] || fail "set SOLMEV_PROJECT_ROOT"
[[ -n "${SOLMEV_DATA_ROOT:-}" && -d "$SOLMEV_DATA_ROOT" ]] || fail "set SOLMEV_DATA_ROOT"
[[ -n "${SOLMEV_VENV_DIR:-}" && -x "$SOLMEV_VENV_DIR/bin/python" ]] || fail "set SOLMEV_VENV_DIR to the Python 3.12 venv"
[[ -n "${SOLMEV_J1_PLAN:-}" && -f "$SOLMEV_DATA_ROOT/$SOLMEV_J1_PLAN" ]] || fail "set SOLMEV_J1_PLAN relative to SOLMEV_DATA_ROOT"
[[ "${SLURM_ARRAY_TASK_ID:-}" =~ ^[0-9]+$ ]] || fail "must run as a Slurm array task"

mkdir -p "$SOLMEV_DATA_ROOT"/{tmp,logs/j1}
JOB_TMP="$SOLMEV_DATA_ROOT/tmp/j1-${SLURM_JOB_ID:-local}-${SLURM_ARRAY_TASK_ID}"
mkdir -p "$JOB_TMP"

export TMP="$JOB_TMP" TEMP="$JOB_TMP" TMPDIR="$JOB_TMP"
export PYTHONDONTWRITEBYTECODE=1

"$SOLMEV_VENV_DIR/bin/python" "$SOLMEV_PROJECT_ROOT/research/solana/pipeline/j1_jobs.py" run-unit \
  --plan "$SOLMEV_DATA_ROOT/$SOLMEV_J1_PLAN" \
  --task-id "$SLURM_ARRAY_TASK_ID" \
  --data-root "$SOLMEV_DATA_ROOT" \
  --max-attempts "${SOLMEV_MAX_ATTEMPTS:-3}"
