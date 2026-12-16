#!/usr/bin/env bash
#SBATCH --job-name=solmev_earlynext
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=1
#SBATCH --mem=2G
#SBATCH --time=00:30:00
#SBATCH --output=/datastore/dungtrt/solanamev_early/logs/next_%j.out
# Runs after the workers end. Unfinished units: clear their claims and resubmit workers (8 rounds at most).
# Nothing pending: submit the post step once.
set -euo pipefail
B=/datastore/dungtrt/solanamev_early; P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana
cd $B; IDS=$($P $R/pipeline/j1_jobs.py pending-ids --plan plan.json --data-root data | tr , ' ')
N=$(echo $IDS | wc -w); ROUND=$(( $(cat round 2>/dev/null || echo 1) + 1 )); echo $ROUND > round
echo "$(date -u +%FT%TZ) round=$ROUND pending=$N"
if [ "$N" -eq 0 ]; then [ -f post_submitted ] || { sbatch early_post.sbatch; touch post_submitted; }; exit 0; fi
if [ "$ROUND" -gt 8 ]; then echo "round limit; left for manual review: $IDS"; exit 0; fi
for i in $IDS; do rmdir claims/$i 2>/dev/null || true; done
K=3; [ "$N" -lt 60 ] && K=1
J=""; for k in $(seq $K); do J="$J:$(sbatch --parsable early_fetch.sbatch)"; done
sbatch --dependency=afterany$J early_next.sbatch
