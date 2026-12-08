#!/bin/bash
#SBATCH --job-name=solanamev-cpu-closure-remaining
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:00:00
#SBATCH --output=logs/cpu_closure_remaining_%j.out
#SBATCH --error=logs/cpu_closure_remaining_%j.err

# One-shot HPC-UIT CPU closure runner for remaining local-blocked keys:
#   1. fp_heur_in, fp_heur_ood, fp_heur_unseen, fp_heur_f1  (4 keys, pure stdlib CPU)
#   2. e3_rand_adapt, e3_rep_adapt                          (2 keys, R1/R3 adaptive replay)
#   3. Peak host RSS + per-stage wall-clock log via /usr/bin/time -v
#
# Usage on HPC-UIT (adjust paths if stored under /scratch or $HOME):
#   REPO_DIR="$HOME/SolanaMEV" \
#   M5_BUNDLE="$HOME/SolanaMEV/research/solana/data/real_hpc_m5_v3/m5_graph_bundle.json.gz" \
#   J1_ROOT="$HOME/SolanaMEV/research/solana/data/derived/j1_ranges" \
#   sbatch research/solana/jobs/run_remaining_cpu_closure.sbatch

set -euo pipefail

REPO_DIR="${REPO_DIR:-$PWD}"
PY_BIN="${PY_BIN:-python3}"
OUT_ROOT="${OUT_ROOT:-$REPO_DIR/research/solana/data/closure_remaining_out}"
M5_BUNDLE="${M5_BUNDLE:-$REPO_DIR/research/solana/data/real_hpc_m5_v3/m5_graph_bundle.json.gz}"
J1_ROOT="${J1_ROOT:-$REPO_DIR/research/solana/data/derived/j1_ranges}"
LEADER_CACHE="${LEADER_CACHE:-$REPO_DIR/research/solana/data/real_hpc_tierb_bam/leader_cache.json}"
BAM_CSV="${BAM_CSV:-$REPO_DIR/research/solana/data/real_hpc_tierb_bam/bam_adoption.csv}"
JITO_CACHE="${JITO_CACHE:-$REPO_DIR/research/solana/data/real_hpc_step2_full/jito_bundle_cache_expanded.json}"
DID_CSV="${DID_CSV:-$REPO_DIR/research/solana/data/real_hpc_tierb_bam/did_out/did_panel.csv}"
DID_SUMMARY="${DID_SUMMARY:-$REPO_DIR/research/solana/data/real_hpc_tierb_bam/did_out/did_summary.json}"

mkdir -p "$OUT_ROOT" logs
cd "$REPO_DIR"

echo "=== [1/2] M5 Rule-Based Heuristic Baseline (fp_heur_*) ==="
if [ -f "$M5_BUNDLE" ]; then
  /usr/bin/time -v "$PY_BIN" research/solana/jobs/run_m5_heuristic_baseline.py \
    --bundle "$M5_BUNDLE" \
    --out-dir "$OUT_ROOT/m5_heur" \
    --run-id "m5-heur-hpc-${SLURM_JOB_ID:-local}"
else
  echo "SKIP: M5 bundle not found at $M5_BUNDLE"
fi

echo "=== [2/2] Step 2/4/5 Closure with R1/R3 Adaptive Replay ==="
if [ -d "$J1_ROOT" ] && [ -f "$LEADER_CACHE" ] && [ -f "$BAM_CSV" ]; then
  /usr/bin/time -v "$PY_BIN" research/solana/jobs/run_step245_hpc_closure.py \
    --j1-root "$J1_ROOT" \
    --leader-cache "$LEADER_CACHE" \
    --bam-csv "$BAM_CSV" \
    --jito-cache "$JITO_CACHE" \
    --did-csv "$DID_CSV" \
    --did-summary "$DID_SUMMARY" \
    --out-dir "$OUT_ROOT/step245_adaptive"
else
  echo "SKIP: Tier-B closure inputs not found under $J1_ROOT"
fi

echo "=== DONE: Outputs written under $OUT_ROOT ==="
