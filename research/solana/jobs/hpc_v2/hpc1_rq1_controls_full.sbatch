#!/usr/bin/env bash
#SBATCH --job-name=solmev_hpc1_rq1
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=16
#SBATCH --mem=64G
#SBATCH --time=12:00:00
#SBATCH --output=/datastore/dungtrt/solmev_v2_hpc/logs/hpc1_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v2_hpc/logs/hpc1_%j.err
set -euo pipefail
OLD_REPO=/home/dungtrt/solanamev/repo/research/solana
CODE=/datastore/dungtrt/solmev_v2_hpc/code
PY=/datastore/dungtrt/zkfl-guard/venv/bin/python
OUT=/datastore/dungtrt/solmev_v2_hpc
mkdir -p "$OUT/logs"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="$CODE:$OLD_REPO/detection:$OLD_REPO/validation:${PYTHONPATH:-}"
TIERA_ARG=""
[ -d /datastore/dungtrt/solanamev_tier_a/events ] && TIERA_ARG="--tiera-events /datastore/dungtrt/solanamev_tier_a/events"
$PY "$CODE/hpc_1_rq1_controls_full.py" \
  --explore-events /datastore/dungtrt/solanamev_tierb_events_v2 \
  --early-events /datastore/dungtrt/solanamev_early/events \
  --confirm-events /datastore/dungtrt/solanamev_rq2c/events \
  $TIERA_ARG \
  --reps 25 --workers ${SLURM_CPUS_PER_TASK:-16} \
  --out "$OUT/hpc1_rq1_controls_full.json"
