#!/usr/bin/env bash
#SBATCH --job-name=solmev_tb_bam
#SBATCH --partition=small
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=06:00:00
#SBATCH --array=0-39%4
#SBATCH --output=/datastore/dungtrt/solanamev-data/logs/tierb_bam_%A_%a.out
#SBATCH --error=/datastore/dungtrt/solanamev-data/logs/tierb_bam_%A_%a.err

set -euo pipefail

REPO_DIR="/datastore/dungtrt/SolanaMEV/research/solana"
DATA_ROOT="/datastore/dungtrt/solanamev-data"
PY_BIN="/datastore/dungtrt/solmev-py312/bin/python"
PLAN_PATH="${DATA_ROOT}/raw/j1/tier-b-bam-122026-plan.json"
TIMING_CSV="${DATA_ROOT}/logs/tierb_bam_timing.csv"

mkdir -p "${DATA_ROOT}/logs"
if [ ! -f "${TIMING_CSV}" ]; then
  echo "job_id,epoch_idx,host,start_utc,end_utc,elapsed_sec,ok_clusters,fail_clusters" > "${TIMING_CSV}"
fi

START_UID=$((SLURM_ARRAY_TASK_ID * 14))
END_UID=$((START_UID + 13))
START_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
T0="$(date +%s)"

echo "=== [solmev_tb_bam] epoch_idx=${SLURM_ARRAY_TASK_ID} units=${START_UID}..${END_UID} host=$(hostname) start=${START_UTC} ==="

OK=0
FAIL=0
for UID_IDX in $(seq "${START_UID}" "${END_UID}"); do
  set +e
  "${PY_BIN}" "${REPO_DIR}/pipeline/j1_jobs.py" run-unit \
    --plan "${PLAN_PATH}" \
    --task-id "${UID_IDX}" \
    --data-root "${DATA_ROOT}" \
    --max-attempts 3 \
    --compact-dex-mode \
    --fetch-workers 8
  RC=$?
  set -e
  if [ "${RC}" -eq 0 ]; then
    OK=$((OK + 1))
  else
    FAIL=$((FAIL + 1))
    echo "WARN: unit ${UID_IDX} exited with rc=${RC}"
  fi
done

T1="$(date +%s)"
ELAPSED=$((T1 - T0))
END_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "${SLURM_ARRAY_JOB_ID},${SLURM_ARRAY_TASK_ID},$(hostname),${START_UTC},${END_UTC},${ELAPSED},${OK},${FAIL}" >> "${TIMING_CSV}"
echo "=== DONE epoch_idx=${SLURM_ARRAY_TASK_ID} ok=${OK}/14 fail=${FAIL} elapsed=${ELAPSED}s ==="
[ "${FAIL}" -eq 0 ]
