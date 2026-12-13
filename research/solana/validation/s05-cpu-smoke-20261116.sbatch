#!/usr/bin/env bash
# One bounded S-05 CPU smoke test. No GPU, packages, network, or M2 data.
#SBATCH --job-name=solmev-s05-cpu-smoke
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=256M
#SBATCH --time=00:02:00
#SBATCH --chdir=/datastore/dungtrt/solanamev-s05-cpu-smoke-20261116
#SBATCH --output=/datastore/dungtrt/solanamev-s05-cpu-smoke-20261116/logs/cpu-%j.out
#SBATCH --error=/datastore/dungtrt/solanamev-s05-cpu-smoke-20261116/logs/cpu-%j.err

set -euo pipefail

host="$(hostname -s)"
printf 'timestamp='
date -Is
printf 'job_id=%s\n' "$SLURM_JOB_ID"
printf 'partition=%s\n' "$SLURM_JOB_PARTITION"
printf 'account=%s\n' "$SLURM_JOB_ACCOUNT"
printf 'compute_host=%s\n' "$host"
if [[ "$host" == login* ]]; then
  printf 'ERROR: job is running on a login node\n' >&2
  exit 3
fi

printf 'workdir='
pwd -P
printf 'python_path='
command -v python3
python3 --version

if [[ ! -w "$PWD" ]]; then
  printf 'ERROR: smoke working directory is not writable\n' >&2
  exit 4
fi

result_file="cpu-smoke-$SLURM_JOB_ID.txt"
printf 'status=PASS\njob_id=%s\ncompute_host=%s\n' "$SLURM_JOB_ID" "$host" > "$result_file"
printf 'result_file=%s/%s\n' "$PWD" "$result_file"
printf 'smoke_status=PASS\n'
