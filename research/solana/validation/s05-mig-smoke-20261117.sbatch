#!/usr/bin/env bash
# One bounded S-05 MIG allocation/visibility smoke test.
# No training, model download, M2 data access, or package installation.
# CR_CORE_MEMORY plus 2 threads/core may account one requested CPU as 2 logical CPUs.
#SBATCH --job-name=solmev-s05-mig-smoke
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=256M
#SBATCH --time=00:02:00
#SBATCH --gres=gpu:1g.18gb:1
#SBATCH --chdir=/datastore/dungtrt/solanamev-s05-mig-smoke-20261117
#SBATCH --output=/datastore/dungtrt/solanamev-s05-mig-smoke-20261117/logs/mig-%j.out
#SBATCH --error=/datastore/dungtrt/solanamev-s05-mig-smoke-20261117/logs/mig-%j.err

set -euo pipefail

host="$(hostname -s)"
printf 'timestamp='
date -Is
printf 'job_id=%s\n' "$SLURM_JOB_ID"
printf 'partition=%s\n' "$SLURM_JOB_PARTITION"
printf 'account=%s\n' "$SLURM_JOB_ACCOUNT"
printf 'compute_host=%s\n' "$host"
printf 'gpu_request=gpu:1g.18gb:1\n'
printf 'cuda_visible_devices=%s\n' "${CUDA_VISIBLE_DEVICES:-<unset>}"
printf 'slurm_job_gpus=%s\n' "${SLURM_JOB_GPUS:-<unset>}"

if [[ "$host" == login* ]]; then
  printf 'ERROR: job is running on a login node\n' >&2
  exit 3
fi
if ! command -v nvidia-smi >/dev/null 2>&1; then
  printf 'ERROR: nvidia-smi is unavailable inside the compute allocation\n' >&2
  exit 4
fi
if [[ -z "${CUDA_VISIBLE_DEVICES:-}" && -z "${SLURM_JOB_GPUS:-}" ]]; then
  printf 'ERROR: Slurm exposed no GPU allocation environment variable\n' >&2
  exit 5
fi

printf '\n=== MIG-visible devices ===\n'
gpu_listing="$(nvidia-smi -L)"
printf '%s\n' "$gpu_listing"
if ! grep -Eq 'MIG[[:space:]]+[^[:space:]]+[[:space:]]+Device[[:space:]]+[0-9]+' <<< "$gpu_listing"; then
  printf 'ERROR: no MIG device is listed inside the allocation\n' >&2
  exit 6
fi
printf '\n=== GPU visibility summary ===\n'
nvidia-smi

result_file="mig-smoke-$SLURM_JOB_ID.txt"
printf 'status=PASS\njob_id=%s\ncompute_host=%s\ngpu_request=gpu:1g.18gb:1\nmig_device_visible=yes\n' \
  "$SLURM_JOB_ID" "$host" > "$result_file"
printf 'result_file=%s/%s\n' "$PWD" "$result_file"
printf 'smoke_status=PASS\n'
