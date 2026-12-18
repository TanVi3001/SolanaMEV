#!/usr/bin/env bash
# Adds EXTRA units at once inside a running solmev_rq2c job (srun --overlap). Same command and settings as rq2_confirm_fetch.sbatch.
# Stops claiming when: extra_stop exists, 4 or more of the last 20 units failed, or fewer than 40 units are unclaimed
# (the batch script ends the job when its own units are done, which would kill units still running here).
set -uo pipefail
EXTRA=${EXTRA:-2}; P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana
B=/datastore/dungtrt/solanamev_rq2c; PLAN=$B/plan.json; CL=$B/claims
export SOLMEV_CAPTURE_LEADER=1
N=$($P $R/pipeline/j1_jobs.py count --plan $PLAN)
one() {
  local i=$1 t0=$(date +%s)
  $P $R/pipeline/j1_jobs.py run-unit --plan $PLAN --task-id $i --data-root $B/data --max-attempts 3 --compact-dex-mode --fetch-workers 8 > $B/logs/unit_$i.log 2>&1
  local rc=$?
  echo "$i,$SLURM_JOB_ID,$t0,$(date +%s),$rc" >> $B/logs/units.csv
}
ok() {
  [ ! -f $B/extra_stop ] || { echo "$(date +%FT%T) stop file"; return 1; }
  local bad=$(tail -20 $B/logs/units.csv | awk -F, '$5!=0' | wc -l)
  [ "$bad" -lt 4 ] || { echo "$(date +%FT%T) $bad of last 20 failed"; touch $B/extra_stop; return 1; }
  local free=$(( N - $(ls $CL | wc -l) ))
  [ "$free" -ge 40 ] || { echo "$(date +%FT%T) $free unclaimed"; return 1; }
}
echo "$(date +%FT%T) start job=$SLURM_JOB_ID extra=$EXTRA"
for i in $(seq 0 $((N-1))); do
  [ -d $CL/$i ] && continue
  while [ "$(jobs -rp | wc -l)" -ge "$EXTRA" ]; do sleep 2; done
  ok || break
  mkdir $CL/$i 2>/dev/null || continue
  one $i &
done
wait; echo "$(date +%FT%T) end"
