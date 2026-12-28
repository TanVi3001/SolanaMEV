#!/usr/bin/env bash
#SBATCH --job-name=solmev_hpc2_rq4
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1g.18gb:1
#SBATCH --mem=24G
#SBATCH --time=02:00:00
#SBATCH --output=/datastore/dungtrt/solmev_v2_hpc/logs/hpc2_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v2_hpc/logs/hpc2_%j.err
set -euo pipefail
OLD_REPO=/home/dungtrt/solanamev/repo/research/solana
CODE=/datastore/dungtrt/solmev_v2_hpc/code
PY=/datastore/dungtrt/zkfl-guard/venv/bin/python
OUT=/datastore/dungtrt/solmev_v2_hpc
mkdir -p "$OUT/logs"
cd "$OUT"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4 MKL_NUM_THREADS=1
export PYTHONPATH="$CODE:$OLD_REPO/fingerprint:${PYTHONPATH:-}"
nvidia-smi || true
$PY "$CODE/hpc_2_rq4_2314_full.py" \
  --build /datastore/dungtrt/solanamev_early/m5_pooled/build \
  --seq /datastore/dungtrt/solanamev_early/m5_pooled/seq \
  --seeds 5 \
  --out "$OUT/hpc2_rq4_2314_full.json"
