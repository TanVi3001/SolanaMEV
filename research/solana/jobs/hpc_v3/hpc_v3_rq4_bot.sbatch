#!/bin/bash
#SBATCH --job-name=solmev_v3_rq4_bot
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --gres=gpu:1g.18gb:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=24G
#SBATCH --time=01:30:00
#SBATCH --chdir=/datastore/dungtrt/solmev_v3_hpc
#SBATCH --output=/datastore/dungtrt/solmev_v3_hpc/logs/rq4_bot_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v3_hpc/logs/rq4_bot_%j.err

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
mkdir -p "$TMPDIR" /datastore/dungtrt/solmev_v3_hpc/logs /datastore/dungtrt/solmev_v3_hpc/outputs /datastore/dungtrt/solmev_v3_hpc/seq_bot

PY=/datastore/dungtrt/zkfl-guard/venv/bin/python
$PY /datastore/dungtrt/solmev_v3_hpc/code/hpc_v3_rq4_bot.py \
  --build-dir /datastore/dungtrt/solanamev_early/m5_pooled/build \
  --event-dirs /datastore/dungtrt/solanamev_early/events /datastore/dungtrt/solanamev_tierb_events_v2 /datastore/dungtrt/solanamev_tierb_events_ext20261213 \
  --seq-bot-dir /datastore/dungtrt/solmev_v3_hpc/seq_bot \
  --out-json /datastore/dungtrt/solmev_v3_hpc/outputs/hpc_v3_rq4_bot.json
