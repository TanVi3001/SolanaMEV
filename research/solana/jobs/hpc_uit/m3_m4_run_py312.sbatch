#!/usr/bin/env bash
#SBATCH --job-name=solmev-m3-m4
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig1-18
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=12:00:00
#SBATCH --open-mode=append

# Runs M3-01/02/06 batch detection over completed J1 Parquet ranges on HPC UIT.
set -euo pipefail

PROJECT_ROOT="${SOLMEV_PROJECT_ROOT:-/datastore/dungtrt/SolanaMEV}"
DATA_ROOT="${SOLMEV_DATA_ROOT:-/datastore/dungtrt/solanamev-data}"
VENV_DIR="${SOLMEV_VENV_DIR:-/datastore/dungtrt/solmev-py312}"
OUT_DIR="${SOLMEV_M3_OUT:-$DATA_ROOT/analysis/m3-batch-${SLURM_JOB_ID:-manual}}"

export TMPDIR="$DATA_ROOT/tmp/m3-${SLURM_JOB_ID:-manual}"
mkdir -p "$TMPDIR" "$OUT_DIR"

"$VENV_DIR/bin/python" "$PROJECT_ROOT/research/solana/jobs/hpc_uit/run_m3_m4_from_j1.py" \
  --derived-root "$DATA_ROOT/derived/j1_ranges" \
  --out-dir "$OUT_DIR"
