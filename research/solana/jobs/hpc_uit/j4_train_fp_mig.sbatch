#!/usr/bin/env bash
#SBATCH --job-name=solmev-j4-fp
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --gres=gpu:1g.18gb:1
#SBATCH --time=24:00:00
#SBATCH --signal=B:USR1@600
#SBATCH --requeue
#SBATCH --open-mode=append

# M5 (J4): HGT + Transformer bot fingerprinting training harness for MIG 1g.18gb.
# Respects GVHD rules: small partition, 1g.18gb MIG, max 3 concurrent (--array=...%3),
# checkpoint/resume on USR1 preemption, all storage under /datastore/dungtrt/.
set -euo pipefail

PROJECT_ROOT="${SOLMEV_PROJECT_ROOT:-/datastore/dungtrt/SolanaMEV}"
DATA_ROOT="${SOLMEV_DATA_ROOT:-/datastore/dungtrt/solanamev-data}"
VENV_DIR="${SOLMEV_VENV_DIR:-/datastore/dungtrt/solmev-py312}"
CKPT_DIR="${SOLMEV_FP_CKPT_DIR:-$DATA_ROOT/checkpoints/j4_fp}"

mkdir -p "$CKPT_DIR" "$DATA_ROOT/tmp/j4-${SLURM_JOB_ID:-manual}"
export TMPDIR="$DATA_ROOT/tmp/j4-${SLURM_JOB_ID:-manual}"

echo "=== J4 MIG TRAINING HARNESS ==="
echo "hostname=$(hostname) job_id=${SLURM_JOB_ID:-manual} task_id=${SLURM_ARRAY_TASK_ID:-0}"
echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
nvidia-smi -L || true

if [[ -f "$PROJECT_ROOT/research/solana/fingerprint/train_j4.py" ]]; then
  "$VENV_DIR/bin/python" "$PROJECT_ROOT/research/solana/fingerprint/train_j4.py" \
    --data-root "$DATA_ROOT" \
    --checkpoint-dir "$CKPT_DIR" \
    --task-id "${SLURM_ARRAY_TASK_ID:-0}" \
    --resume auto
else
  echo "HARNESS READY: train_j4.py will be invoked here once M3-04 labels_manual.csv is populated."
fi
