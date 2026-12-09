#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SBATCH_FILE="${SCRIPT_DIR}/run_m5_cpu_shard.sbatch"

for MODEL in GBDT GAT R_GCN HGT_SeqTransformer HGT_no_pool HGT_no_seq Seq_only; do
  sbatch --job-name="m5cpu_${MODEL}" --export="ALL,MODEL_NAME=${MODEL}" "${SBATCH_FILE}"
done
