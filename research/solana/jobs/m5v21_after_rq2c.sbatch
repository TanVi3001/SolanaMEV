#!/usr/bin/env bash
#SBATCH --job-name=m5v21
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=28G
#SBATCH --time=2-00:00:00
#SBATCH --output=/datastore/dungtrt/m5v21/logs/m5v21_%j.out
#SBATCH --error=/datastore/dungtrt/m5v21/logs/m5v21_%j.err
# M5 v2.1 after the confirmatory fetch and its post step (jobs/rq2_confirm_post.sbatch) have finished.
# Submit by hand once $B/post_outputs.sha256 exists. Writes only under $W; reads $B read-only. Touches no RQ2 analysis
# and reads no BAM status.
#   1. strict-rule chance controls by epoch band on the confirmatory events (validation/M5_LABEL_BANDS.md);
#   2. stop here if no confirmatory band passes (M5 then stays on the 546 exploratory clusters, nothing to rebuild);
#   3. build windows over the 546 exploratory clusters + confirmatory clusters in passing bands;
#   4. sequence/pool extraction, dual models (protocol B, std and hard), other-bot negatives, importance, values.
# Code is a copy of the repo files in $W/code (deployed with jobs/deploy_m5v21.sh), not the HPC repo checkout.
set -euo pipefail
B=/datastore/dungtrt/solanamev_rq2c          # confirmatory fetch (read-only here)
W=/datastore/dungtrt/m5v21                   # all outputs of this job
C=$W/code/research/solana                    # deployed code
X546=/datastore/dungtrt/solanamev_tierb_events_v2   # exploratory events, manifest sha256 b7fae207...
P=/datastore/dungtrt/solmev-py312/bin/python        # rule and bands (stdlib + pyarrow; same env as the post step)
PT=/datastore/dungtrt/zkfl-guard/venv/bin/python    # torch + sklearn + pyarrow; used read-only, nothing installed
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
N=${SLURM_CPUS_PER_TASK:-8}
cd $C
[ -f $B/post_outputs.sha256 ] || { echo "post step not finished ($B/post_outputs.sha256 missing)"; exit 1; }
(cd $W/code && sha256sum -c CODE_COPY.sha256 --quiet)
T0=$(date +%s)

# 1. bands on confirmatory events
if [ ! -f $W/bands_rq2c/bands.json ]; then
  $P validation/strict_controls_by_epoch.py run --events $B/events --out-dir $W/bands_rq2c --reps 5 --workers $N
fi
PASS=$($P -c "import json;print(' '.join(json.load(open('$W/bands_rq2c/bands.json'))['pass_bands']))")
echo "confirmatory pass bands: [$PASS]  ($(( $(date +%s) - T0 ))s)"
if [ -z "$PASS" ]; then echo "no confirmatory band passes; M5 stays on the exploratory clusters"; exit 0; fi

# 3. build
CASES=""
for s in dev holdout; do [ -f $B/strict/$s/cases.jsonl ] && CASES="$CASES rq2c=$B/strict/$s/cases.jsonl"; done
$PT fingerprint/m5v2_build_windows_v21.py \
  --source x546=$X546 rq2c=$B/events \
  --cases x546=$W/inputs/x546_dev_cases.jsonl x546=$W/inputs/x546_holdout_cases.jsonl $CASES \
  --bands x546=$W/inputs/bands_x546.json rq2c=$W/bands_rq2c/bands.json \
  --out $W/build --workers $N
echo "build done ($(( $(date +%s) - T0 ))s)"

# 4. models and tests (same scripts as m5-v2-20261214)
$PT fingerprint/m5v2_seq_extract.py --events $W/build/events_index --data $W/build --out $W/seq
$PT fingerprint/m5v2_static_f.py $W/build $W/seq
mkdir -p $W/out
$PT fingerprint/m5v2_t2_importance.py $W/build
$PT fingerprint/m5v2_t2_hardneg.py $W/build
$PT fingerprint/m5v2_t2_botneg.py $W/build $W/out/t2_botneg.json
for s in std hard; do
  M5_THREADS=$N OMP_NUM_THREADS=$N $PT fingerprint/m5v2_dual_train.py --seq $W/seq --build $W/build --sets $s \
    --out $W/out/dualB_$s.json --protocol_b > $W/out/dualB_$s.log 2>&1
done
cp $W/build/t2_importance.json $W/build/t2_hardneg.json $W/build/build_meta.json $W/out/
$PT fingerprint/m5v2_paper_values.py $W/out $W/build $W/out/m5_values_v21.tex
(cd $W && sha256sum out/* bands_rq2c/bands.json build/build_meta.json > SHA256SUMS)
echo "all done ($(( $(date +%s) - T0 ))s)"
