#!/usr/bin/env bash
#SBATCH --job-name=solmev_m5_cpu_shard
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=2-00:00:00
#SBATCH --output=/home/dungtrt/solanamev/data/logs/m5_cpu_shard_%j.out
#SBATCH --error=/home/dungtrt/solanamev/data/logs/m5_cpu_shard_%j.err

set -euo pipefail

MODEL_NAME="${MODEL_NAME:?Set MODEL_NAME (e.g. GAT, R_GCN, HGT_SeqTransformer, HGT_no_pool, HGT_no_seq, Seq_only, GBDT)}"
REPO_DIR="${REPO_DIR:-/home/dungtrt/solanamev/repo/research/solana}"
DATA_ROOT="${DATA_ROOT:-/home/dungtrt/solanamev/data}"
OUT_DIR="${OUT_DIR:-${DATA_ROOT}/closure_remaining_20261208/m5_cpu_shards/${MODEL_NAME}}"
BUNDLE="${BUNDLE:-${DATA_ROOT}/m5_graph_bundle.json.gz}"
PY_BIN="${PY_BIN:-/datastore/dungtrt/zkfl-guard/venv/bin/python}"

mkdir -p "${OUT_DIR}" "${DATA_ROOT}/logs"

echo "=== [solmev_m5_cpu_shard] model=${MODEL_NAME} job=${SLURM_JOB_ID:-local} host=$(hostname) start=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
T0=$(date +%s)
"${PY_BIN}" "${REPO_DIR}/jobs/kaggle/m5_gpu_trainer.py" \
  --bundle "${BUNDLE}" \
  --out-dir "${OUT_DIR}" \
  --models "${MODEL_NAME}" \
  --device cpu \
  --epochs 120 \
  --hidden 128 \
  --patience 20
T1=$(date +%s)
echo "=== DONE [solmev_m5_cpu_shard] model=${MODEL_NAME} elapsed=$((T1 - T0))s end=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
