#!/bin/bash
#SBATCH --job-name=solmev_v6_blind80
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=00:25:00
#SBATCH --chdir=/datastore/dungtrt/solmev_v3_hpc
#SBATCH --output=/datastore/dungtrt/solmev_v3_hpc/logs/%x_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v3_hpc/logs/%x_%j.err

set -euo pipefail

PROJ="/datastore/dungtrt/solmev_v3_hpc"
CACHE_ROOT="${PROJ}/.cache"
JOB_TMP="${PROJ}/tmp/job_${SLURM_JOB_ID:-local}"
OUT_DIR="${PROJ}/outputs_v6_blind80"
mkdir -p "${PROJ}/logs" "${CACHE_ROOT}" "${JOB_TMP}" "${OUT_DIR}"

# Redirect all temp and caches strictly to /datastore (0 bytes written to /home)
export TMPDIR="${JOB_TMP}" TEMP="${JOB_TMP}" TMP="${JOB_TMP}"
export XDG_CACHE_HOME="${CACHE_ROOT}/xdg"
export PIP_CACHE_DIR="${CACHE_ROOT}/pip"
export UV_CACHE_DIR="${CACHE_ROOT}/uv"
export HF_HOME="${CACHE_ROOT}/hf"
export TORCH_HOME="${CACHE_ROOT}/torch"
export TRITON_CACHE_DIR="${CACHE_ROOT}/triton"
export MPLCONFIGDIR="${CACHE_ROOT}/matplotlib"
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1

PY="/datastore/dungtrt/solmev-py312/bin/python"
CODE="${PROJ}/code_v6"

echo "=== START job=${SLURM_JOB_ID:-local} host=$(hostname) pwd=$(pwd) time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

"${PY}" "${CODE}/validation/rq1_v6_build_samepool_blind80.py" \
  --early-events "/datastore/dungtrt/solanamev_early/events" \
  --confirm-events "/datastore/dungtrt/solanamev_rq2c/events" \
  --panel-confirm "/datastore/dungtrt/solanamev_rq2c/panel_confirm.csv" \
  --trillium-json "${CODE}/trillium_940_1084.json" \
  --pda-bam-gz "/datastore/dungtrt/solanamev_rq2c/leader_epoch_bam_rq2c.csv.gz" \
  --out-dir "${OUT_DIR}" \
  --workers 4 \
  --seed 20270101

rm -rf "${JOB_TMP}"
echo "=== DONE time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
