#!/usr/bin/env bash
#SBATCH --job-name=solmev_step2_full
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=24G
#SBATCH --time=03:00:00
#SBATCH --output=/home/dungtrt/solanamev/data/logs/step2_full_%j.out
#SBATCH --error=/home/dungtrt/solanamev/data/logs/step2_full_%j.err

set -euo pipefail

REPO_DIR="/home/dungtrt/solanamev/repo/research/solana"
DATA_ROOT="/home/dungtrt/solanamev/data"
OUT_DIR="${DATA_ROOT}/step2_full_out"
PY_BIN="/datastore/dungtrt/solmev-py312/bin/python"

if ! mkdir "${OUT_DIR}" 2>/dev/null; then
  echo "ERROR: output directory already exists; refusing to overwrite: ${OUT_DIR}" >&2
  exit 2
fi
mkdir -p "${DATA_ROOT}/logs"

echo "=== [solmev_step2_full] job=${SLURM_JOB_ID:-local} host=$(hostname) start=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

T0=$(date +%s)
"${PY_BIN}" "${REPO_DIR}/jobs/run_step2_full_hpc.py" \
  --j1-root "${DATA_ROOT}/derived/j1_ranges/plan=f6038f687cc12bf1b0bc45a5644a9b514a71deeabc6f97f7098e4e1f7804c2c2" \
  --turn-leader-cache "${DATA_ROOT}/tierb_turn_leader_cache.json" \
  --jito-cache "${DATA_ROOT}/step1_validation_out/jito_bundle_cache.json" \
  --out-dir "${OUT_DIR}" \
  --lemma1-margin 8 \
  --jito-workers 4 \
  --join-tolerance-slots 432000 \
  --n-per-stratum 50 \
  --seed 20261208
T1=$(date +%s)

echo "=== DONE [solmev_step2_full] elapsed=$((T1 - T0))s end=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
ls -lh "${OUT_DIR}"
cat "${OUT_DIR}/step2_full_hpc_summary.json"
