#!/usr/bin/env bash
#SBATCH --job-name=solmev_extoof
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1g.18gb:1
#SBATCH --mem=24G
#SBATCH --time=01:00:00
#SBATCH --chdir=/datastore/dungtrt/solmev_v2_hpc
#SBATCH --output=/datastore/dungtrt/solmev_v2_hpc/logs/hpc2_ext_oof_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v2_hpc/logs/hpc2_ext_oof_%j.err
set -euo pipefail
ROOT=/datastore/dungtrt/solmev_v2_hpc
JOB_TMP="$ROOT/tmp/job_${SLURM_JOB_ID:-local}"
mkdir -p "$ROOT/logs" "$JOB_TMP" "$ROOT/cache" "$ROOT/hpc2_split"
export TMPDIR="$JOB_TMP" TEMP="$JOB_TMP" TMP="$JOB_TMP"
export PIP_CACHE_DIR="$ROOT/cache/pip" UV_CACHE_DIR="$ROOT/cache/uv"
export HF_HOME="$ROOT/cache/hf" TORCH_HOME="$ROOT/cache/torch"
export TRITON_CACHE_DIR="$ROOT/cache/triton" XDG_CACHE_HOME="$ROOT/cache/xdg"
export MPLCONFIGDIR="$ROOT/cache/mpl" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4 MKL_NUM_THREADS=1
export PYTHONPATH="$ROOT/code:${PYTHONPATH:-}"
echo "=== START job=${SLURM_JOB_ID:-local} host=$(hostname) pwd=$(pwd) time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
nvidia-smi || true
/datastore/dungtrt/zkfl-guard/venv/bin/python "$ROOT/code/hpc2_ext_oof_export.py" \
  --build /datastore/dungtrt/solanamev_early/m5_pooled/build \
  --seq /datastore/dungtrt/solanamev_early/m5_pooled/seq \
  --out-dir "$ROOT/hpc2_split" --seeds 5
rm -rf "$JOB_TMP"
echo "=== DONE time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
