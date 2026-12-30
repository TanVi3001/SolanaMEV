#!/bin/bash
#SBATCH -J solmev_slott
#SBATCH --qos=mig3-71
#SBATCH -c 4
#SBATCH --mem=64G
#SBATCH -t 1-00:00:00
#SBATCH -o /datastore/dungtrt/solanamev_rq2c/secondary_code/slott_%j.out
# SLOT_TIME_FEE_LAUNCH_PLAN.md on the 10,000-cluster sample: run once.
set -u
B=/datastore/dungtrt/solanamev_rq2c; S=$B/secondary_code; E=/datastore/dungtrt/solmev_exp_20261215; P=/datastore/dungtrt/zkfl-guard/venv/bin/python
O=$B/slot_time; OUT=$O/rq2_slot_time_rq2c.json
[ -e $OUT ] && exit 3; mkdir $O || exit 3
cd $S && sha256sum -c SLOT_TIME_FROZEN.sha256 || exit 5
head -1 $E/rq2c_turn_0.csv > $O/turn_fees.csv; for i in 0 1 2 3 4 5 6 7; do tail -n +2 $E/rq2c_turn_$i.csv >> $O/turn_fees.csv; done
sha256sum $O/turn_fees.csv $S/causal/slot_time_fee_launch_analysis.py > $O/inputs.sha256; ls $E/rq2c/*.json.gz | wc -l >> $O/inputs.sha256
cd $S/causal; $P slot_time_fee_launch_analysis.py $O/turn_fees.csv $E/rq2c $OUT > $O/run.log 2>&1; rc=$?
echo rc=$rc >> $O/run.log; sha256sum $OUT $O/run.log > $O/outputs.sha256 2>/dev/null; exit $rc
