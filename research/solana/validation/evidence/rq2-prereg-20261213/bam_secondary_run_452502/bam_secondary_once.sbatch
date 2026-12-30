#!/bin/bash
#SBATCH -J solmev_bamsec
#SBATCH --qos=mig2-35
#SBATCH -p normal
#SBATCH -t 03:00:00
#SBATCH -c 8
#SBATCH --mem=64G
#SBATCH -o /datastore/dungtrt/solanamev_rq2c/secondary_code/bamsec_%j.out
# BAM_SECONDARY_PLAN.md on the 10,000-cluster sample: run once, after the primary analysis (job 450151).
set -u
B=/datastore/dungtrt/solanamev_rq2c; S=$B/secondary_code; E=/datastore/dungtrt/solmev_exp_20261215; P=/datastore/dungtrt/zkfl-guard/venv/bin/python
O=$B/bam_secondary; OUT=$O/rq2_bam_secondary_rq2c.json
[ -e $OUT ] && exit 3; mkdir $O || exit 3
cd $S && grep -E "rq2_bam_secondary.py|BAM_SECONDARY_PLAN.md" $B/BAM_SECONDARY_FROZEN.sha256 | sha256sum -c || exit 5
cd $B && sha256sum -c post_outputs.sha256 || exit 4
grep -q rc=0 $E/rq2c_turn.done 2>/dev/null; head -1 $E/rq2c_turn_0.csv > $O/turn_fees.csv; for i in 0 1 2 3 4 5 6 7; do tail -n +2 $E/rq2c_turn_$i.csv >> $O/turn_fees.csv; done
sha256sum $O/turn_fees.csv $B/panel_confirm.csv $B/leader_epoch_bam_rq2c.csv.gz $S/causal/rq2_bam_secondary.py > $O/inputs.sha256; ls $E/rq2c/*.json.gz | wc -l >> $O/inputs.sha256
cd $S/causal; PYTHONPATH=/home/dungtrt/solanamev/repo/research/solana/causal $P rq2_bam_secondary.py $O/turn_fees.csv $B/panel_confirm.csv $B/leader_epoch_bam_rq2c.csv.gz $E/rq2c $OUT 940 999 > $O/run.log 2>&1; rc=$?
echo rc=$rc >> $O/run.log; sha256sum $OUT $O/run.log > $O/outputs.sha256 2>/dev/null; exit $rc
