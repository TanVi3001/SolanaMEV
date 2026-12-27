#!/usr/bin/env bash
# Submit all 4 SolMEV v2.1 full-scale HPC audit jobs in parallel.
set -euo pipefail
REPO=/home/dungtrt/solanamev/repo
OUT=/datastore/dungtrt/solmev_v2_hpc
mkdir -p "$OUT/logs"

echo "=== Pulling latest SolanaMEV main branch ==="
cd "$REPO" && git fetch origin && git pull --ff-only origin main

echo "=== Submitting HPC-1 .. HPC-4 ==="
J1=$(sbatch --parsable "$REPO/research/solana/jobs/hpc_v2/hpc1_rq1_controls_full.sbatch")
J2=$(sbatch --parsable "$REPO/research/solana/jobs/hpc_v2/hpc2_rq4_2314_full.sbatch")
J3=$(sbatch --parsable "$REPO/research/solana/jobs/hpc_v2/hpc3_simd_8k_steps.sbatch")
J4=$(sbatch --parsable "$REPO/research/solana/jobs/hpc_v2/hpc4_assump1_migration.sbatch")

echo "Submitted:"
echo "  HPC-1 (RQ1 25-draw full controls)      : job $J1"
echo "  HPC-2 (RQ4 2,314 nested CV + baselines): job $J2"
echo "  HPC-3 (RQ2 SIMD-0525 8k sep. steps)    : job $J3"
echo "  HPC-4 (RQ2 Assump. 1 + migration)      : job $J4"
echo ""
echo "Monitor with: squeue -u \$USER"
echo "Outputs will be written to: $OUT/hpc{1,2,3,4}_*.json"
