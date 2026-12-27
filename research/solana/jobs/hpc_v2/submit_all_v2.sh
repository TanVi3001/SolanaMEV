#!/usr/bin/env bash
# Zero-quota-overhead bootstrap: fetches ONLY the 9 small v2 scripts (<60 KB total)
# onto /datastore/dungtrt/solmev_v2_hpc/code and submits HPC-1..HPC-4 in parallel.
set -euo pipefail
BASE_URL="https://raw.githubusercontent.com/TanVi3001/SolanaMEV/main/research/solana"
OUT=/datastore/dungtrt/solmev_v2_hpc
CODE="$OUT/code"
mkdir -p "$CODE" "$OUT/logs"

echo "=== Downloading 13 lightweight v2 scripts (<100 KB) into $CODE ==="
curl -fsSL "$BASE_URL/detection/m3_09_strict_round_trip.py"  -o "$CODE/m3_09_strict_round_trip.py"
curl -fsSL "$BASE_URL/fingerprint/m5v2_eval_baselines.py"    -o "$CODE/m5v2_eval_baselines.py"
curl -fsSL "$BASE_URL/fingerprint/m5v2_dual_train.py"        -o "$CODE/m5v2_dual_train.py"
curl -fsSL "$BASE_URL/causal/rq2_confirm_analysis.py"        -o "$CODE/rq2_confirm_analysis.py"
curl -fsSL "$BASE_URL/validation/hpc_1_rq1_controls_full.py" -o "$CODE/hpc_1_rq1_controls_full.py"
curl -fsSL "$BASE_URL/fingerprint/m5v2_wave3_audit.py"       -o "$CODE/m5v2_wave3_audit.py"
curl -fsSL "$BASE_URL/fingerprint/hpc_2_rq4_2314_full.py"    -o "$CODE/hpc_2_rq4_2314_full.py"
curl -fsSL "$BASE_URL/causal/hpc_3_simd_8k_steps.py"         -o "$CODE/hpc_3_simd_8k_steps.py"
curl -fsSL "$BASE_URL/causal/hpc_4_assump1_migration.py"     -o "$CODE/hpc_4_assump1_migration.py"
curl -fsSL "$BASE_URL/jobs/hpc_v2/hpc1_rq1_controls_full.sbatch" -o "$CODE/hpc1_rq1_controls_full.sbatch"
curl -fsSL "$BASE_URL/jobs/hpc_v2/hpc2_rq4_2314_full.sbatch"     -o "$CODE/hpc2_rq4_2314_full.sbatch"
curl -fsSL "$BASE_URL/jobs/hpc_v2/hpc3_simd_8k_steps.sbatch"     -o "$CODE/hpc3_simd_8k_steps.sbatch"
curl -fsSL "$BASE_URL/jobs/hpc_v2/hpc4_assump1_migration.sbatch" -o "$CODE/hpc4_assump1_migration.sbatch"
chmod +x "$CODE"/*.sbatch

echo "=== Submitting HPC-1 .. HPC-4 ==="
J1=$(sbatch --parsable "$CODE/hpc1_rq1_controls_full.sbatch")
J2=$(sbatch --parsable "$CODE/hpc2_rq4_2314_full.sbatch")
J3=$(sbatch --parsable "$CODE/hpc3_simd_8k_steps.sbatch")
J4=$(sbatch --parsable "$CODE/hpc4_assump1_migration.sbatch")

echo "Submitted:"
echo "  HPC-1 (RQ1 25-draw full controls)      : job $J1"
echo "  HPC-2 (RQ4 2,314 nested CV + baselines): job $J2"
echo "  HPC-3 (RQ2 SIMD-0525 8k sep. steps)    : job $J3"
echo "  HPC-4 (RQ2 Assump. 1 + migration)      : job $J4"
echo ""
echo "Monitor : squeue -u \$USER"
echo "Outputs : $OUT/hpc{1,2,3,4}_*.json"
