#!/usr/bin/env bash
#SBATCH --job-name=solmev_m5_h200
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:2g.35gb:1
#SBATCH --mem=24G
#SBATCH --time=24:00:00
#SBATCH --output=/home/dungtrt/solanamev/data/logs/m5_h200_%j.out
#SBATCH --error=/home/dungtrt/solanamev/data/logs/m5_h200_%j.err

set -euo pipefail

REPO_DIR="/home/dungtrt/solanamev/repo/research/solana"
DATA_ROOT="/home/dungtrt/solanamev/data"
OUT_DIR="${DATA_ROOT}/m5_out_v3"
BUNDLE="${DATA_ROOT}/m5_graph_bundle.json.gz"
PY_BIN="/datastore/dungtrt/zkfl-guard/venv/bin/python"

mkdir -p "${OUT_DIR}" "${DATA_ROOT}/logs"

echo "=== [solmev_m5_h200] job=${SLURM_JOB_ID:-local} host=$(hostname) start=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
nvidia-smi || true
"${PY_BIN}" -c "import torch; print('PyTorch:', torch.__version__, 'CUDA:', torch.cuda.is_available(), 'GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')"

if [ ! -f "${BUNDLE}" ]; then
  echo "ERROR: Missing ${BUNDLE}" >&2
  exit 2
fi

T0=$(date +%s)
"${PY_BIN}" "${REPO_DIR}/jobs/kaggle/m5_gpu_trainer.py" \
  --bundle "${BUNDLE}" \
  --out-dir "${OUT_DIR}" \
  --epochs 120 \
  --hidden 128 \
  --patience 20
T1=$(date +%s)
ELAPSED=$((T1 - T0))
echo "=== DONE [solmev_m5_h200] elapsed=${ELAPSED}s end=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
ls -lh "${OUT_DIR}"
