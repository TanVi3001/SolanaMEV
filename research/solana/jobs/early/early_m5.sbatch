#!/usr/bin/env bash
#SBATCH --job-name=solmev_earlym5
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=28G
#SBATCH --time=2-00:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_early/logs/m5_%x_%j.out
#SBATCH --error=/datastore/dungtrt/solanamev_early/logs/m5_%x_%j.err
# M5 v2.1 on passing bands (EARLY_SAMPLE_PLAN.md, points 3 and 6). MODE=new: early clusters alone; MODE=pooled: with the 546 exploratory
# clusters. Steps and settings of m5v21_after_rq2c.sbatch. Reads no RQ2 output.
set -euo pipefail
MODE=${MODE:-new}; B=${B:-/datastore/dungtrt/solanamev_early}; W=/datastore/dungtrt/m5v21; C=$W/code/research/solana; O=${O:-$B/m5_$MODE}
X=/datastore/dungtrt/solanamev_tierb_events_v2; PT=/datastore/dungtrt/zkfl-guard/venv/bin/python; N=${SLURM_CPUS_PER_TASK:-8}
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
(cd $B && sha256sum -c post_outputs.sha256 --quiet); (cd $W/code && sha256sum -c CODE_COPY.sha256 --quiet); cd $C; mkdir -p $O/out
SRC="early=$B/events"; BA="early=$B/bands/bands.json"; CA=""
for s in dev holdout; do [ ! -f $B/strict/$s/cases.jsonl ] || CA="$CA early=$B/strict/$s/cases.jsonl"; done
if [ $MODE = pooled ]; then SRC="x546=$X $SRC"; BA="x546=$W/inputs/bands_x546.json $BA"; CA="x546=$W/inputs/x546_dev_cases.jsonl x546=$W/inputs/x546_holdout_cases.jsonl $CA"; fi
[ -n "$($PT -c "import json;print(*json.load(open('$B/bands/bands.json'))['pass_bands'])")" ] || { echo "no early band passes; stop"; exit 0; }
[ -f $O/build/matched.parquet ] || $PT fingerprint/m5v2_build_windows_v21.py --source $SRC --cases $CA --bands $BA --out $O/build --workers $N
[ -d $O/seq ] || $PT fingerprint/m5v2_seq_extract.py --events $O/build/events_index --data $O/build --out $O/seq
[ -f $O/seq/static_f.parquet ] || $PT fingerprint/m5v2_static_f.py $O/build $O/seq
$PT fingerprint/m5v2_t2_importance.py $O/build; $PT fingerprint/m5v2_t2_hardneg.py $O/build; $PT fingerprint/m5v2_t2_botneg.py $O/build $O/out/t2_botneg.json
for s in std hard; do
  M5_THREADS=$((N/2)) OMP_NUM_THREADS=$((N/2)) $PT fingerprint/m5v2_dual_train.py --seq $O/seq --build $O/build --sets $s --out $O/out/dualB_$s.json --protocol_b > $O/out/dualB_$s.log 2>&1 &
  eval "Q$s=$!"
done
wait $Qstd; wait $Qhard
cp $O/build/t2_importance.json $O/build/t2_hardneg.json $O/build/build_meta.json $O/out/
$PT fingerprint/m5v2_paper_values.py $O/out $O/build $O/out/m5_values.tex
(cd $O && sha256sum out/* > SHA256SUMS); echo "m5 $MODE done"
