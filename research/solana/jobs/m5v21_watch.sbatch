#!/usr/bin/env bash
#SBATCH --job-name=m5v21_watch
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=1
#SBATCH --mem=1G
#SBATCH --time=00:10:00
#SBATCH --output=/datastore/dungtrt/m5v21/logs/watch_%j.out
# Waits for the RQ2 post step without touching any RQ2 file: if $B/post_outputs.sha256 exists, submits
# m5v21_after_rq2c.sbatch once (marker $W/main_submitted) and stops; otherwise resubmits itself to start again in
# 4 hours, at most 30 times (5 days). Reads $B only.
set -euo pipefail
B=/datastore/dungtrt/solanamev_rq2c; W=/datastore/dungtrt/m5v21
S=$W/code/research/solana/jobs
N=$(( $(cat $W/watch_count 2>/dev/null || echo 0) + 1 )); echo $N > $W/watch_count
echo "$(date -u +%FT%TZ) check $N"
if [ -f $W/main_submitted ]; then echo "main job already submitted"; exit 0; fi
if [ -f $B/post_outputs.sha256 ]; then
  sbatch $S/m5v21_after_rq2c.sbatch && touch $W/main_submitted && echo "submitted m5v21_after_rq2c"
  exit 0
fi
if [ "$N" -ge 30 ]; then echo "gave up after $N checks; submit m5v21_after_rq2c.sbatch by hand"; exit 0; fi
sbatch --begin=now+4hours $S/m5v21_watch.sbatch
