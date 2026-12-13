#!/usr/bin/env bash
# Clear claims of units that are not done, when no worker job is running (before a resubmit).
set -euo pipefail
B=/datastore/dungtrt/solanamev_rq2c; P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana
[ -z "$(squeue -h -u dungtrt -n solmev_rq2c)" ] || { echo "workers still running"; exit 1; }
for i in $($P $R/pipeline/j1_jobs.py pending-ids --plan $B/plan.json --data-root $B/data | tr , " "); do rmdir $B/claims/$i 2>/dev/null || true; done
echo cleared
