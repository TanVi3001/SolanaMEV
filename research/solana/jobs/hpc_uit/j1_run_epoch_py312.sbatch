#!/usr/bin/env bash
#SBATCH --job-name=solmev-j1-epoch
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig1-18
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=48:00:00
#SBATCH --open-mode=append

# Runs a contiguous range of J1 units sequentially inside ONE Slurm job.
# Designed for shared HPC accounts with a 3-concurrent-job cap so an entire
# epoch only needs 1 queue slot while preserving per-unit atomic checkpoints.
#
# Required env vars:
#   SOLMEV_PROJECT_ROOT  (e.g. /datastore/dungtrt/SolanaMEV)
#   SOLMEV_DATA_ROOT     (e.g. /datastore/dungtrt/solanamev-data)
#   SOLMEV_VENV_DIR      (e.g. /datastore/dungtrt/solmev-py312)
#   SOLMEV_J1_PLAN       (e.g. raw/j1/tier-a-job-plan.json)
#   SOLMEV_UNIT_START    (inclusive integer unit ID)
#   SOLMEV_UNIT_END      (inclusive integer unit ID)
set -euo pipefail

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }

[[ -n "${SOLMEV_PROJECT_ROOT:-}" && -d "$SOLMEV_PROJECT_ROOT" ]] || fail "set SOLMEV_PROJECT_ROOT"
[[ -n "${SOLMEV_DATA_ROOT:-}" && -d "$SOLMEV_DATA_ROOT" ]] || fail "set SOLMEV_DATA_ROOT"
[[ -n "${SOLMEV_VENV_DIR:-}" && -x "$SOLMEV_VENV_DIR/bin/python" ]] || fail "set SOLMEV_VENV_DIR"
[[ -n "${SOLMEV_J1_PLAN:-}" && -f "$SOLMEV_DATA_ROOT/$SOLMEV_J1_PLAN" ]] || fail "plan missing"
[[ "${SOLMEV_UNIT_START:-}" =~ ^[0-9]+$ ]] || fail "set integer SOLMEV_UNIT_START"
[[ "${SOLMEV_UNIT_END:-}" =~ ^[0-9]+$ ]] || fail "set integer SOLMEV_UNIT_END"
(( SOLMEV_UNIT_START <= SOLMEV_UNIT_END )) || fail "SOLMEV_UNIT_START must be <= SOLMEV_UNIT_END"

mkdir -p "$SOLMEV_DATA_ROOT"/{tmp,logs/j1}
JOB_TMP="$SOLMEV_DATA_ROOT/tmp/j1-epoch-${SLURM_JOB_ID:-local}"
mkdir -p "$JOB_TMP"
export TMP="$JOB_TMP" TEMP="$JOB_TMP" TMPDIR="$JOB_TMP"
export PYTHONDONTWRITEBYTECODE=1

echo "=== SOLMEV J1 SEQUENTIAL EPOCH RUNNER ==="
echo "hostname=$(hostname) job_id=${SLURM_JOB_ID:-local} units=${SOLMEV_UNIT_START}..${SOLMEV_UNIT_END} compact_dex_mode=${SOLMEV_COMPACT_DEX_MODE:-1}"
echo "started_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
df -h /datastore

COMPACT_FLAG=()
if [[ -n "${SOLMEV_FETCH_WORKERS:-}" ]]; then COMPACT_FLAG+=(--fetch-workers "$SOLMEV_FETCH_WORKERS"); fi
if [[ "${SOLMEV_COMPACT_DEX_MODE:-1}" == "1" ]]; then
  COMPACT_FLAG+=(--compact-dex-mode)
fi

for (( uid=SOLMEV_UNIT_START; uid<=SOLMEV_UNIT_END; uid++ )); do
  t0=$(date +%s)
  echo "--- [$(date -u +%H:%M:%SZ)] Running unit $uid ---"
  "$SOLMEV_VENV_DIR/bin/python" "$SOLMEV_PROJECT_ROOT/research/solana/pipeline/j1_jobs.py" run-unit \
    --plan "$SOLMEV_DATA_ROOT/$SOLMEV_J1_PLAN" \
    --task-id "$uid" \
    --data-root "$SOLMEV_DATA_ROOT" \
    --max-attempts "${SOLMEV_MAX_ATTEMPTS:-3}" \
    "${COMPACT_FLAG[@]}"
  t1=$(date +%s)
  echo "--- Unit $uid DONE in $((t1 - t0))s | derived_usage=$(du -sh "$SOLMEV_DATA_ROOT/derived" 2>/dev/null | awk '{print $1}') ---"
done

echo "completed_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
df -h /datastore
