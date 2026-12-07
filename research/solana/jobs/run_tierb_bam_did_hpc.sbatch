#!/usr/bin/env bash
#SBATCH --job-name=solmev_bam_did
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --time=01:30:00
#SBATCH --output=/home/dungtrt/solanamev/data/logs/bam_did_%j.out
#SBATCH --error=/home/dungtrt/solanamev/data/logs/bam_did_%j.err

set -euo pipefail

REPO_DIR="/home/dungtrt/solanamev/repo/research/solana"
DATA_ROOT="/home/dungtrt/solanamev/data"
OUT_DIR="${DATA_ROOT}/tierb_bam_did_out"
PY_BIN="/datastore/dungtrt/solmev-py312/bin/python"

mkdir -p "${OUT_DIR}" "${DATA_ROOT}/logs"

echo "=== [solmev_bam_did] job=${SLURM_JOB_ID:-local} host=$(hostname) start=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
T0=$(date +%s)
"${PY_BIN}" "${REPO_DIR}/causal/run_tierb_bam_did.py" \
  --j1-root "${DATA_ROOT}/derived/j1_ranges" \
  --bam-csv "${DATA_ROOT}/validator_epoch_bam.csv.gz" \
  --out-dir "${OUT_DIR}" \
  --leader-cache "${DATA_ROOT}/tierb_turn_leader_cache.json" \
  --batch-size 10 \
  --workers 2
T1=$(date +%s)
echo "=== DONE [solmev_bam_did] elapsed=$((T1 - T0))s end=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
ls -lh "${OUT_DIR}"
