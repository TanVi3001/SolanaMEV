#!/bin/bash
#SBATCH --job-name=solmev_v5_cpu
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=01:30:00
#SBATCH --chdir=/datastore/dungtrt/solmev_v3_hpc
#SBATCH --output=/datastore/dungtrt/solmev_v3_hpc/logs/%x_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v3_hpc/logs/%x_%j.err

set -euo pipefail

PROJ="/datastore/dungtrt/solmev_v3_hpc"
CACHE_ROOT="${PROJ}/.cache"
JOB_TMP="${PROJ}/tmp/job_${SLURM_JOB_ID:-local}"
OUT_DIR="${PROJ}/outputs_v5"
mkdir -p "${PROJ}/logs" "${CACHE_ROOT}" "${JOB_TMP}" "${OUT_DIR}"

# Redirect all temp and caches strictly to /datastore (0 bytes in /home)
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
CODE="${PROJ}/code_v5"

echo "=== START job=${SLURM_JOB_ID:-local} host=$(hostname) pwd=$(pwd) time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

echo "--- [1/3] RQ2 SIMD-0525 Exogenous Market Controls Ladder (v5) ---"
"${PY}" "${CODE}/causal/rq2_simd_exogenous_v5.py" \
  --turn-glob "/datastore/dungtrt/solmev_exp_20261215/rq2c_turn_*.csv" \
  --launch-dir "/datastore/dungtrt/solmev_exp_20261215/rq2c" \
  --confirm-events "/datastore/dungtrt/solanamev_rq2c/events" \
  --binance-json "${CODE}/binance_solusdt_daily_2026.json" \
  --workers 8 \
  --out "${OUT_DIR}/rq2_simd_exogenous_v5.json"

echo "--- [2/3] RQ2 Confirmatory 756-Case Execution Profile (v5) ---"
"${PY}" "${CODE}/causal/rq2_confirmatory_tp_profile_v5.py" \
  --confirm-events "/datastore/dungtrt/solanamev_rq2c/events" \
  --workers 8 \
  --out "${OUT_DIR}/rq2_confirmatory_tp_profile_v5.json"

echo "--- [3/3] RQ4 PU Audit, hard+ Fee-Matched, and Context 8.83M Screening (v5) ---"
"${PY}" "${CODE}/fingerprint/rq4_v5_pu_hardplus_ctx_screen.py" \
  --build-dir "/datastore/dungtrt/solanamev_early/m5_pooled/build" \
  --seq-dir "/datastore/dungtrt/solanamev_early/m5_pooled/seq" \
  --seeds 3 \
  --out "${OUT_DIR}/rq4_v5_pu_hardplus_ctx_screen.json"

rm -rf "${JOB_TMP}"
echo "=== DONE time=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
