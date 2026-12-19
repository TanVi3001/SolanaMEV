#!/usr/bin/env bash
#SBATCH --job-name=solmev_rq2main
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig3-71
#SBATCH --cpus-per-task=16
#SBATCH --mem=64G
#SBATCH --time=1-00:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_rq2c/confirm_analysis_logs/main_%j.out
#SBATCH --error=/datastore/dungtrt/solanamev_rq2c/confirm_analysis_logs/main_%j.err
# The single pre-registered RQ2 analysis (validation/evidence/rq2-prereg-20261213). Runs once: it refuses to start if the
# result file or the run lock exists, if post_outputs.sha256 does not verify, or if any file of CODE.sha256 differs.
# Pooled sensitivity (c) uses the exploratory panel of 546 + 50 clusters (panel_596.csv, restored from the Drive backup).
set -uo pipefail
B=/datastore/dungtrt/solanamev_rq2c; R=/home/dungtrt/solanamev/repo/research/solana; P=/datastore/dungtrt/zkfl-guard/venv/bin/python
# solmev-py312 has no numpy (first attempts 450026 and 450139 stopped at "import numpy" before reading any data).
X=/datastore/dungtrt/solanamev_rq2_exploratory/panel_596.csv; O=$B/confirm_analysis; OUT=$O/rq2_confirm_result.json
echo "start $(date -Is) host $(hostname)"
[ -e $OUT ] && { echo "STOP: $OUT exists, the analysis was already run"; exit 3; }
mkdir $O 2>/dev/null || { echo "STOP: $O exists (lock), the analysis was already started"; exit 3; }
cd $B && sha256sum -c post_outputs.sha256 || { echo "STOP: post outputs do not verify"; exit 4; }
cd $R && sha256sum -c $B/CODE.sha256 || { echo "STOP: code differs from CODE.sha256"; exit 5; }
sha256sum $B/CODE.sha256 $B/panel_confirm.csv $B/leader_epoch_bam_rq2c.csv.gz $X > $O/inputs.sha256
cd $R/causal
$P rq2_confirm_analysis.py $B/panel_confirm.csv $B/leader_epoch_bam_rq2c.csv.gz $OUT --pool $X --draws 999 > $O/run.log 2>&1
rc=$?; echo "rc=$rc $(date -Is)" | tee -a $O/run.log
[ -f $OUT ] && sha256sum $OUT $O/run.log $O/inputs.sha256 > $O/outputs.sha256
exit $rc
