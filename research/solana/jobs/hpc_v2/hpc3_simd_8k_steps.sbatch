#!/usr/bin/env bash
#SBATCH --job-name=solmev_hpc3_simd
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=/datastore/dungtrt/solmev_v2_hpc/logs/hpc3_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v2_hpc/logs/hpc3_%j.err
set -euo pipefail
REPO=/home/dungtrt/solanamev/repo/research/solana
PY=/datastore/dungtrt/zkfl-guard/venv/bin/python
OUT=/datastore/dungtrt/solmev_v2_hpc
mkdir -p "$OUT/logs"
$PY "$REPO/causal/hpc_3_simd_8k_steps.py" \
  --turn-glob "/datastore/dungtrt/solmev_exp_20261215/rq2c_turn_*.csv" \
  --launch-dir /datastore/dungtrt/solmev_exp_20261215/rq2c \
  --out "$OUT/hpc3_simd_8k_steps.json"
