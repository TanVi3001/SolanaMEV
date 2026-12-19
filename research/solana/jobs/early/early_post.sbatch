#!/usr/bin/env bash
#SBATCH --job-name=solmev_earlypost
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=8
#SBATCH --mem=28G
#SBATCH --time=1-00:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_early/logs/post_%j.out
#SBATCH --error=/datastore/dungtrt/solanamev_early/logs/post_%j.err
# 1. completeness and integrity check of every cluster; stops here if any cluster fails.
# 2. swap events; 3. strict rule, unchanged, with chance controls; 4. controls by epoch band.
set -euo pipefail
B=/datastore/dungtrt/solanamev_early; P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana
M=/datastore/dungtrt/m5v21/code; N=${SLURM_CPUS_PER_TASK:-8}
(cd $B && sha256sum -c CODE_EARLY.sha256 --quiet); (cd $M && sha256sum -c CODE_COPY.sha256 --quiet)
PLAN=$($P -c "import json;print(json.load(open('$B/plan.json'))['plan_sha256'])"); J1=$B/data/derived/j1_ranges/plan=$PLAN
$P $B/check_early_fetch.py --plan $B/plan.json --archive-check $B/archive_check.json --j1-root $J1 --out $B/qc_report.json --workers $N
cd $R
[ -f $B/events/manifest.json ] || $P jobs/cache_tierb_events_v2.py --workers $N --out-dir $B/events --j1-root $J1
for s in dev holdout; do
  [ -d $B/events/$s ] && [ ! -d $B/strict/$s ] && $P validation/evaluate_strict_rule.py --events $B/events --split $s --out-dir $B/strict/$s --reps 5 --workers $N > /dev/null
done
cd $M/research/solana
[ -f $B/bands/bands.json ] || $P validation/strict_controls_by_epoch.py run --events $B/events --out-dir $B/bands --reps 5 --workers $N
(cd $B && sha256sum qc_report.json events/manifest.json strict/*/cases.jsonl bands/bands.json > post_outputs.sha256)
echo "post done"
