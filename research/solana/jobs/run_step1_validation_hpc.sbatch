#!/usr/bin/env bash
#SBATCH --job-name=solmev_step1_val
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --output=/home/dungtrt/solanamev/data/logs/step1_val_%j.out
#SBATCH --error=/home/dungtrt/solanamev/data/logs/step1_val_%j.err

set -euo pipefail

REPO_DIR="/home/dungtrt/solanamev/repo/research/solana"
DATA_ROOT="/home/dungtrt/solanamev/data"
OUT_DIR="${DATA_ROOT}/step1_validation_out"
PY_BIN="/datastore/dungtrt/solmev-py312/bin/python"

mkdir -p "${OUT_DIR}/rpc_e1020" "${OUT_DIR}/rpc_e1064_c2" "${DATA_ROOT}/logs"

echo "=== [solmev_step1_val] job=${SLURM_JOB_ID:-local} host=$(hostname) start=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

echo "=== 1. DENSE GAP (e1064 60k slots) + IMC 2025 JITO API (109 Tier-B clusters) ==="
"${PY_BIN}" "${REPO_DIR}/validation/run_step1_dense_and_imc.py" \
  --nb2-summary "${DATA_ROOT}/nb2_v6_m3-batch-summary.json" \
  --out-dir "${OUT_DIR}" \
  --workers 4

echo "=== 2. TIER-A DUNE PREFLIGHT ==="
"${PY_BIN}" "${REPO_DIR}/pipeline/validation/compare_tier_a_dune.py" \
  --nb2-summary "${DATA_ROOT}/nb2_v6_m3-batch-summary.json" \
  --out-json "${OUT_DIR}/tier_a_dune_preflight.json"

echo "=== 3A. INDEPENDENT PUBLIC RPC CHECK: EPOCH 1020 [440640000, 440640128) ==="
if [ -f "${DATA_ROOT}/e1020_pilot/swaps.parquet" ]; then
  "${PY_BIN}" "${REPO_DIR}/pipeline/validation/compare_public_rpc.py" \
    --local-slots "${DATA_ROOT}/e1020_pilot/slots.parquet" \
    --local-swaps "${DATA_ROOT}/e1020_pilot/swaps.parquet" \
    --output-dir "${OUT_DIR}/rpc_e1020" \
    --start-slot 440640000 --end-slot-exclusive 440640128 \
    --workers 1 --interval-seconds 2.0 --timeout-seconds 60 --retries 6 \
    --rpc-url https://api.mainnet.solana.com \
    --rpc-url https://api.mainnet-beta.solana.com || true
  if [ -f "${OUT_DIR}/rpc_e1020/comparison.json" ]; then
    "${PY_BIN}" "${REPO_DIR}/pipeline/validation/finalize_public_rpc.py" \
      --output-dir "${OUT_DIR}/rpc_e1020" \
      --local-slots "${DATA_ROOT}/e1020_pilot/slots.parquet" \
      --local-swaps "${DATA_ROOT}/e1020_pilot/swaps.parquet" \
      --comparator "${REPO_DIR}/pipeline/validation/compare_public_rpc.py" || true
  fi
fi

echo "=== 3B. INDEPENDENT PUBLIC RPC CHECK: EPOCH 1064 WINDOW 2 [459888000, 459888128) ==="
E1064_C="/datastore/dungtrt/solanamev-data/derived/j1_ranges/plan=8b502f0f5a4091237e53bfc103405ce348ca5e6d4a9e4779be8706a082d9acb7/stratum=tier-a-alpenglow-post/epoch=1064/range=r-10f821e1dd809c8a"
if [ -f "${E1064_C}/swaps.parquet" ]; then
  "${PY_BIN}" "${REPO_DIR}/pipeline/validation/compare_public_rpc.py" \
    --local-slots "${E1064_C}/slots.parquet" \
    --local-swaps "${E1064_C}/swaps.parquet" \
    --output-dir "${OUT_DIR}/rpc_e1064_c2" \
    --start-slot 459888000 --end-slot-exclusive 459888128 \
    --workers 1 --interval-seconds 2.0 --timeout-seconds 60 --retries 6 \
    --rpc-url https://api.mainnet.solana.com \
    --rpc-url https://api.mainnet-beta.solana.com || true
  if [ -f "${OUT_DIR}/rpc_e1064_c2/comparison.json" ]; then
    "${PY_BIN}" "${REPO_DIR}/pipeline/validation/finalize_public_rpc.py" \
      --output-dir "${OUT_DIR}/rpc_e1064_c2" \
      --local-slots "${E1064_C}/slots.parquet" \
      --local-swaps "${E1064_C}/swaps.parquet" \
      --comparator "${REPO_DIR}/pipeline/validation/compare_public_rpc.py" || true
  fi
fi

echo "=== DONE [solmev_step1_val] end=$(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
ls -lh "${OUT_DIR}"
