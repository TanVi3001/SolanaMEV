#!/usr/bin/env bash
#SBATCH --job-name=solmev_rq2next
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=1
#SBATCH --mem=2G
#SBATCH --time=00:30:00
#SBATCH --output=/datastore/dungtrt/solanamev_rq2c/logs/next_%j.out
# Runs after the worker jobs end: clears claims of unfinished units and resubmits workers (at most 4 rounds),
# or, when nothing is pending, submits the post-processing job once.
set -euo pipefail
B=/datastore/dungtrt/solanamev_rq2c; P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana
cd $B; ROUND=$(( $(cat round 2>/dev/null || echo 1) + 1 )); echo $ROUND > round
N=$($P $R/pipeline/j1_jobs.py pending-ids --plan plan.json --data-root data | tr , '\n' | grep -c . || true)
echo "$(date -u +%FT%TZ) round=$ROUND pending=$N"
if [ "$N" -eq 0 ]; then [ -f post_submitted ] || { sbatch rq2_confirm_post.sbatch; touch post_submitted; }; exit 0; fi
if [ "$ROUND" -gt 5 ]; then echo "round limit reached; $N units left for manual review"; exit 0; fi
for i in $($P $R/pipeline/j1_jobs.py pending-ids --plan plan.json --data-root data | tr , ' '); do rmdir claims/$i 2>/dev/null || true; done
J=""; for k in 1 2 3; do J="$J:$(sbatch --parsable rq2_confirm_fetch.sbatch)"; done
sbatch --dependency=afterany$J rq2c_next.sbatch
