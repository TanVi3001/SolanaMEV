#!/usr/bin/env bash
#SBATCH --job-name=solmev_h2hrd
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1g.18gb:1
#SBATCH --mem=24G
#SBATCH --time=02:00:00
#SBATCH --chdir=/datastore/dungtrt/solmev_v2_hpc
#SBATCH --output=/datastore/dungtrt/solmev_v2_hpc/logs/hpc2_hrd_%j.out
#SBATCH --error=/datastore/dungtrt/solmev_v2_hpc/logs/hpc2_hrd_%j.err
set -euo pipefail
ROOT=/datastore/dungtrt/solmev_v2_hpc
mkdir -p "$ROOT/logs" "$ROOT/tmp" "$ROOT/cache" "$ROOT/hpc2_split"
export TMPDIR="$ROOT/tmp" TEMP="$ROOT/tmp" TMP="$ROOT/tmp"
export PIP_CACHE_DIR="$ROOT/cache/pip" UV_CACHE_DIR="$ROOT/cache/uv"
export HF_HOME="$ROOT/cache/hf" TORCH_HOME="$ROOT/cache/torch"
export TRITON_CACHE_DIR="$ROOT/cache/triton" XDG_CACHE_HOME="$ROOT/cache/xdg"
export MPLCONFIGDIR="$ROOT/cache/mpl" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4 MKL_NUM_THREADS=1
export PYTHONPATH="$ROOT/code:${PYTHONPATH:-}"
/datastore/dungtrt/zkfl-guard/venv/bin/python "$ROOT/code/hpc_2_fast_split.py" \
  --mode neural --regimes hard \
  --build /datastore/dungtrt/solanamev_early/m5_pooled/build \
  --seq /datastore/dungtrt/solanamev_early/m5_pooled/seq \
  --out-dir "$ROOT/hpc2_split" --seeds 5
