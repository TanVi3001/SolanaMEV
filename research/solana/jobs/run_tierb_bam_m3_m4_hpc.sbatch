#!/usr/bin/env bash
#SBATCH --job-name=solmev_tb_m3m4
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=01:30:00
#SBATCH --output=/home/dungtrt/solanamev/data/logs/tierb_m3m4_%j.out
#SBATCH --error=/home/dungtrt/solanamev/data/logs/tierb_m3m4_%j.err

set -euo pipefail

REPO_DIR="/home/dungtrt/solanamev/repo/research/solana"
DATA_ROOT="/home/dungtrt/solanamev/data"
OUT_DIR="${DATA_ROOT}/tierb_bam_m3_m4_out"
PY_BIN="/datastore/dungtrt/solmev-py312/bin/python"

mkdir -p "${OUT_DIR}" "${DATA_ROOT}/logs"

echo "=== [solmev_tb_m3m4] job=${SLURM_JOB_ID:-local} host=$(hostname) start=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
T0=$(date +%s)
"${PY_BIN}" "${REPO_DIR}/jobs/kaggle/m3_m6_kaggle_runner.py" \
  --input-roots "${DATA_ROOT}/raw/j1" \
  --out-dir "${OUT_DIR}" \
  --annotation-total 100 \
  --annotation-cross 20 \
  --annotation-mode solo
T1=$(date +%s)
ELAPSED=$((T1 - T0))
echo "=== DONE [solmev_tb_m3m4] elapsed=${ELAPSED}s end=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
ls -lh "${OUT_DIR}" "${OUT_DIR}/paper_csv" || true
