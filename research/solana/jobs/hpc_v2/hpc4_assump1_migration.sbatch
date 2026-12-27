#!/usr/bin/env bash
#SBATCH --job-name=solmev_hpc4_bal
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=16
#SBATCH --mem=64G
#SBATCH --time=06:00:00
#SBATCH --output=/datastore/dungtrt/solmev_v2_hpc/logs/hpc4_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v2_hpc/logs/hpc4_%j.err
set -euo pipefail
OLD_REPO=/home/dungtrt/solanamev/repo/research/solana
CODE=/datastore/dungtrt/solmev_v2_hpc/code
PY=/datastore/dungtrt/zkfl-guard/venv/bin/python
OUT=/datastore/dungtrt/solmev_v2_hpc
mkdir -p "$OUT/logs"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONPATH="$CODE:$OLD_REPO/causal:${PYTHONPATH:-}"
$PY "$CODE/hpc_4_assump1_migration.py" \
  --confirm-events /datastore/dungtrt/solanamev_rq2c/events \
  --early-events /datastore/dungtrt/solanamev_early/events \
  --panel /datastore/dungtrt/solanamev_rq2c/panel_confirm.csv \
  --bam /datastore/dungtrt/solanamev_rq2c/leader_epoch_bam_rq2c.csv.gz \
  --launch-dir /datastore/dungtrt/solmev_exp_20261215/rq2c \
  --workers ${SLURM_CPUS_PER_TASK:-16} \
  --out "$OUT/hpc4_assump1_migration.json"
