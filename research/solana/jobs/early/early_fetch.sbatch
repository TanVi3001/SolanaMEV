#!/usr/bin/env bash
#SBATCH --job-name=solmev_early
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=28G
#SBATCH --time=2-00:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_early/logs/worker_%j.out
#SBATCH --error=/datastore/dungtrt/solanamev_early/logs/worker_%j.err
# Early extension fetch (validation/EARLY_SAMPLE_PLAN.md). Same reader and settings as rq2_confirm_fetch.sbatch.
# Differences: own data root, units taken in a fixed random order (a stop midway leaves gaps spread over all epochs),
# and it refuses to start while the RQ2 fetch still has workers.
set -uo pipefail
PAR=${PAR:-4}; P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana
B=${EARLY_ROOT:-/datastore/dungtrt/solanamev_early}; PLAN=$B/plan.json; CL=$B/claims; mkdir -p $CL $B/logs
Q=$(squeue -h -u dungtrt -n solmev_rq2c,solmev_rq2next -o %i) || { echo "squeue failed"; exit 1; }
if [ -z "${EARLY_TEST:-}" ] && [ -n "$Q" ]; then echo "RQ2 fetch not finished ($Q)"; exit 1; fi
(cd $B && sha256sum -c CODE_EARLY.sha256 --quiet) || { echo "code or plan changed"; exit 1; }
export SOLMEV_CAPTURE_LEADER=1
one() {
  local i=$1 t0=$(date +%s)
  $P $R/pipeline/j1_jobs.py run-unit --plan $PLAN --task-id $i --data-root $B/data --max-attempts 3 --compact-dex-mode --fetch-workers 8 > $B/logs/unit_$i.log 2>&1
  local rc=$?
  echo "$i,${SLURM_JOB_ID:-test},$t0,$(date +%s),$rc" >> $B/logs/units.csv
}
ORDER=${UNITS:-$($P -c "import json,random;n=len(json.load(open('$PLAN'))['units']);x=list(range(n));random.Random(20261215).shuffle(x);print(*x)")}
for i in $ORDER; do
  mkdir $CL/$i 2>/dev/null || continue
  while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do sleep 2; done
  one $i &
done
wait
