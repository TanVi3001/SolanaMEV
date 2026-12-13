#!/usr/bin/env bash
#SBATCH --job-name=solmev_tb_ext
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --time=02:00:00
#SBATCH --array=0-49%4
#SBATCH --output=/home/dungtrt/solanamev/data/logs/tierb_ext_%A_%a.out
#SBATCH --error=/home/dungtrt/solanamev/data/logs/tierb_ext_%A_%a.err
set -euo pipefail
DATA_ROOT=/home/dungtrt/solanamev/data; T=${DATA_ROOT}/logs/tierb_ext_timing.csv
[ -f "$T" ] || echo "job_id,task,host,start_utc,end_utc,elapsed_sec,rc" > "$T"
S=$(date -u +%Y-%m-%dT%H:%M:%SZ); T0=$(date +%s); set +e
/datastore/dungtrt/solmev-py312/bin/python /home/dungtrt/solanamev/repo/research/solana/pipeline/j1_jobs.py run-unit \
  --plan ${DATA_ROOT}/raw/j1/tier-b-ext-20261213-plan.json --task-id ${SLURM_ARRAY_TASK_ID} --data-root ${DATA_ROOT} \
  --max-attempts 3 --compact-dex-mode --fetch-workers 8
RC=$?; set -e
echo "${SLURM_ARRAY_JOB_ID},${SLURM_ARRAY_TASK_ID},$(hostname),${S},$(date -u +%Y-%m-%dT%H:%M:%SZ),$(( $(date +%s)-T0 )),${RC}" >> "$T"
exit $RC
