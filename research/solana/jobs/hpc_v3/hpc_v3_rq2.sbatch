#!/usr/bin/env bash
#SBATCH --job-name=solmev_v3_rq2
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --chdir=/datastore/dungtrt/solmev_v3_hpc
#SBATCH --output=/datastore/dungtrt/solmev_v3_hpc/logs/%x_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v3_hpc/logs/%x_%j.err

set -euo pipefail

PROJ="/datastore/dungtrt/solmev_v3_hpc"
CACHE_ROOT="${PROJ}/.cache"
JOB_TMP="${PROJ}/tmp/job_${SLURM_JOB_ID:-local}"
mkdir -p "${PROJ}/logs" "${PROJ}/outputs" "${CACHE_ROOT}" "${JOB_TMP}"

export TMPDIR="${JOB_TMP}" TEMP="${JOB_TMP}" TMP="${JOB_TMP}"
export XDG_CACHE_HOME="${CACHE_ROOT}/xdg"
export PIP_CACHE_DIR="${CACHE_ROOT}/pip"
export UV_CACHE_DIR="${CACHE_ROOT}/uv"
export HF_HOME="${CACHE_ROOT}/hf"
export TORCH_HOME="${CACHE_ROOT}/torch"
export TRITON_CACHE_DIR="${CACHE_ROOT}/triton"
export MPLCONFIGDIR="${CACHE_ROOT}/matplotlib"
export PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4 MKL_NUM_THREADS=1

PY="/datastore/dungtrt/zkfl-guard/venv/bin/python"
echo "=== START job=${SLURM_JOB_ID:-local} host=$(hostname) pwd=$(pwd) time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

"${PY}" "${PROJ}/code/hpc_v3_rq2.py" \
  --panel-confirm /datastore/dungtrt/solanamev_rq2c/panel_confirm.csv \
  --bam-gz /datastore/dungtrt/solanamev_rq2c/leader_epoch_bam_rq2c.csv.gz \
  --turn-glob "/datastore/dungtrt/solmev_exp_20261215/rq2c_turn_*.csv" \
  --launch-dir /datastore/dungtrt/solmev_exp_20261215/rq2c \
  --out-json "${PROJ}/outputs/hpc_v3_rq2.json"

rm -rf "${JOB_TMP}"
echo "=== DONE time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
