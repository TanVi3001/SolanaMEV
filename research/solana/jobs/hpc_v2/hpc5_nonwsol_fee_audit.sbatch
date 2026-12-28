#!/bin/bash
#SBATCH --job-name=solmev_hpc5_fee
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --chdir=/datastore/dungtrt/solmev_v2_hpc
#SBATCH --output=/datastore/dungtrt/solmev_v2_hpc/logs/%x_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v2_hpc/logs/%x_%j.err

set -euo pipefail

PROJ="/datastore/dungtrt/solmev_v2_hpc"
CODE="${PROJ}/code"
PY="/datastore/dungtrt/zkfl-guard/venv/bin/python"
CACHE_ROOT="${PROJ}/.cache"
JOB_TMP="${PROJ}/tmp/job_${SLURM_JOB_ID:-local}"
mkdir -p "${PROJ}/logs" "${CACHE_ROOT}" "${JOB_TMP}"

export TMPDIR="${JOB_TMP}" TEMP="${JOB_TMP}" TMP="${JOB_TMP}"
export XDG_CACHE_HOME="${CACHE_ROOT}/xdg"
export PIP_CACHE_DIR="${CACHE_ROOT}/pip"
export UV_CACHE_DIR="${CACHE_ROOT}/uv"
export HF_HOME="${CACHE_ROOT}/hf"
export TORCH_HOME="${CACHE_ROOT}/torch"
export TRITON_CACHE_DIR="${CACHE_ROOT}/triton"
export MPLCONFIGDIR="${CACHE_ROOT}/matplotlib"
export PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="${CODE}:${PYTHONPATH:-}"

echo "=== START job=${SLURM_JOB_ID:-local} host=$(hostname) pwd=$(pwd) time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

"${PY}" "${CODE}/hpc_5_nonwsol_fee_audit.py" \
  --explore-events /datastore/dungtrt/solanamev_tierb_events_v2 \
  --early-events /datastore/dungtrt/solanamev_early/events \
  --confirm-events /datastore/dungtrt/solanamev_rq2c/events \
  --workers "${SLURM_CPUS_PER_TASK:-8}" \
  --out "${PROJ}/hpc5_nonwsol_fee_audit.json"

rm -rf "${JOB_TMP}"
echo "=== DONE time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
