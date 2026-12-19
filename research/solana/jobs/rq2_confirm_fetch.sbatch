#!/usr/bin/env bash
#SBATCH --job-name=solmev_rq2c
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=28G
#SBATCH --time=3-00:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_rq2c/logs/worker_%j.out
#SBATCH --error=/datastore/dungtrt/solanamev_rq2c/logs/worker_%j.err
# RQ2 confirmatory fetch. Each worker job claims units from a shared queue (atomic mkdir) and runs PAR at a time.
# Resubmitting is safe: done units are skipped by j1 checkpoints; stale claims of a dead job are cleared by rq2c_reset.sh.
set -uo pipefail
PAR=${PAR:-6}; P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana
B=/datastore/dungtrt/solanamev_rq2c; PLAN=$B/plan.json; CL=$B/claims; mkdir -p $CL $B/logs
export SOLMEV_CAPTURE_LEADER=1
N=$($P $R/pipeline/j1_jobs.py count --plan $PLAN)
one() {
  local i=$1 t0=$(date +%s)
  $P $R/pipeline/j1_jobs.py run-unit --plan $PLAN --task-id $i --data-root $B/data --max-attempts 3 --compact-dex-mode --fetch-workers 8 > $B/logs/unit_$i.log 2>&1
  local rc=$?
  echo "$i,$SLURM_JOB_ID,$t0,$(date +%s),$rc" >> $B/logs/units.csv
}
# Before each claim: stop taking units if 300 MB cannot be written (storage quota) or 8 of this job's last 20 units failed.
ok() {
  local t=$B/logs/.space_$SLURM_JOB_ID bad
  if ! dd if=/dev/zero of=$t bs=1M count=300 conv=fsync 2>/dev/null; then rm -f $t; echo "$(date +%FT%T) stop: no space"; return 1; fi
  rm -f $t; bad=$(awk -F, -v j=$SLURM_JOB_ID '$2==j' $B/logs/units.csv | tail -20 | awk -F, '$5!=0' | wc -l)
  [ "$bad" -lt 8 ] || { echo "$(date +%FT%T) stop: $bad of last 20 failed"; return 1; }
}
for i in $(seq 0 $((N-1))); do
  [ -d $CL/$i ] && continue
  while [ "$(jobs -rp | wc -l)" -ge "$PAR" ]; do sleep 2; done
  ok || break
  mkdir $CL/$i 2>/dev/null || continue
  one $i &
done
wait
