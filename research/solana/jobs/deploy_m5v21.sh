#!/usr/bin/env bash
# Run on the local machine from research/solana: copies the code and inputs used by jobs/m5v21_after_rq2c.sbatch to
# HPC under /datastore/dungtrt/m5v21 (new directory; the HPC repo checkout and the RQ2 directories are not touched).
set -euo pipefail
K="$HOME/.ssh/hpc_uit_ed25519"; H=dungtrt@hpc.uit.edu.vn; W=/datastore/dungtrt/m5v21
FILES="detection/m3_09_strict_round_trip.py validation/evaluate_strict_rule.py validation/strict_controls_by_epoch.py
 validation/M5_LABEL_BANDS.md jobs/proc_map.py jobs/m5v21_after_rq2c.sbatch fingerprint/m5v2_build_windows.py
 fingerprint/m5v2_build_windows_v21.py fingerprint/m5v2_seq_extract.py fingerprint/m5v2_eval_baselines.py
 fingerprint/m5v2_t2_importance.py fingerprint/m5v2_t2_hardneg.py fingerprint/m5v2_t2_botneg.py
 fingerprint/m5v2_dual_train.py fingerprint/m5v2_paper_values.py"
TMP=$(mktemp -d); mkdir -p $TMP/code/research/solana $TMP/inputs
tar cf - $FILES | (cd $TMP/code/research/solana && tar xf -)
(cd $TMP/code && sha256sum $(cd $TMP/code && find research -type f | sort) > CODE_COPY.sha256)
cp validation/evidence/strict-rule-20261212/dev/cases.jsonl $TMP/inputs/x546_dev_cases.jsonl
cp validation/evidence/strict-rule-20261212/holdout/cases.jsonl $TMP/inputs/x546_holdout_cases.jsonl
cp validation/evidence/m5-label-bands-20261214/exploratory_546/bands.json $TMP/inputs/bands_x546.json
ssh -o BatchMode=yes -i "$K" $H "mkdir -p $W/logs && [ ! -e $W/code ] || { echo '$W/code exists; move it away first'; exit 1; }"
tar cf - -C $TMP code inputs | ssh -o BatchMode=yes -i "$K" $H "tar xf - -C $W"
ssh -o BatchMode=yes -i "$K" $H "cd $W/code && sha256sum -c CODE_COPY.sha256 --quiet && echo deployed-ok"
rm -rf $TMP
