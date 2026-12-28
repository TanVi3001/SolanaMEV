#!/bin/bash
#SBATCH --job-name=solmev_v3_rq1_patch
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=00:45:00
#SBATCH --chdir=/datastore/dungtrt/solmev_v3_hpc
#SBATCH --output=/datastore/dungtrt/solmev_v3_hpc/logs/rq1_patch_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v3_hpc/logs/rq1_patch_%j.err

set -euo pipefail
export TMPDIR=/datastore/dungtrt/solmev_v3_hpc/tmp
export TEMP=$TMPDIR
export TMP=$TMPDIR
export PIP_CACHE_DIR=$TMPDIR/pip
export UV_CACHE_DIR=$TMPDIR/uv
export HF_HOME=$TMPDIR/hf
export TORCH_HOME=$TMPDIR/torch
export TRITON_CACHE_DIR=$TMPDIR/triton
export XDG_CACHE_HOME=$TMPDIR/xdg
export MPLCONFIGDIR=$TMPDIR/mpl
mkdir -p "$TMPDIR" /datastore/dungtrt/solmev_v3_hpc/logs /datastore/dungtrt/solmev_v3_hpc/outputs

PY=/datastore/dungtrt/zkfl-guard/venv/bin/python
$PY /datastore/dungtrt/solmev_v3_hpc/code/hpc_v3_rq1_patch.py \
  --early-dir /datastore/dungtrt/solanamev_early/events \
  --rebuilt /datastore/dungtrt/solmev_v3_hpc/inputs/rebuilt.jsonl \
  --limits /datastore/dungtrt/solmev_v3_hpc/inputs/limits.json \
  --out-json /datastore/dungtrt/solmev_v3_hpc/outputs/hpc_v3_rq1_patch.json \
  --out-jito-csv /datastore/dungtrt/solmev_v3_hpc/outputs/hpc_v3_jito_short_controls_v2.csv
