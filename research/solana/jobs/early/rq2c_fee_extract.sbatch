#!/usr/bin/env bash
#SBATCH --job-name=solmev_fee
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=12:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_early/logs/fee_%j.out
# Fee and launch extraction on the 10,000 RQ2 clusters (causal/SLOT_TIME_FEE_LAUNCH_PLAN.md, causal/BAM_SECONDARY_PLAN.md). Extraction only: no estimate is
# computed. Needs the finished post step. Finished clusters are skipped, so it can be resubmitted.
set -euo pipefail
Q=/datastore/dungtrt/solanamev_rq2c; W=/datastore/dungtrt/solmev_exp_20261215; P=/datastore/dungtrt/solmev-py312/bin/python
[ -f $Q/post_outputs.sha256 ] || { echo "RQ2 post step not finished"; exit 1; }
mkdir -p $W/rq2c; find $Q/data/derived/j1_ranges/plan=* -name transactions.parquet -printf '%h\n' | sort > $W/rq2c.lst
[ -f $W/rq2c_turn.done ] || { for i in 0 1 2 3 4 5 6 7; do $P $W/turn_fee_extract.py $W/rq2c.lst $W/rq2c_turn_$i.csv $i 8 < /dev/null & done; wait; touch $W/rq2c_turn.done; }
xargs -a $W/rq2c.lst -P ${SLURM_CPUS_PER_TASK:-8} -I{} $P $W/boundary_fee_launch_extract.py {} $W/rq2c > /dev/null
echo "clusters $(wc -l < $W/rq2c.lst) extracted $(ls $W/rq2c | grep -c 'json.gz$')"
