#!/usr/bin/env bash
#SBATCH --job-name=aq_m5v2_10k
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=16
#SBATCH --mem=64G
#SBATCH --time=2-00:00:00
#SBATCH --output=/datastore/dungtrt/m5v2_10k/logs/m5v2_10k_%j.out
#SBATCH --error=/datastore/dungtrt/m5v2_10k/logs/m5v2_10k_%j.err
#
# M5 v2 rebuild on the ~10,000 RQ2 confirmatory clusters (CPU-only).
# DO NOT SUBMIT until:
#   1. jobs/rq2_confirm_post.sbatch has completed (producing $B/events and $B/strict/*/cases.jsonl).
#   2. $R/fingerprint/ has been synced with the local M5 v2 scripts (m5v2_*.py).
#   3. mkdir -p /datastore/dungtrt/m5v2_10k/logs has been created before sbatch.
# Never overwrites validation/evidence/m5-v2-20261214.

set -euo pipefail

# Verified HPC paths (checked 2026-12-14):
P=/datastore/dungtrt/zkfl-guard/venv/bin/python   # has torch, pyarrow, sklearn, pandas, scipy
R=/home/dungtrt/solanamev/repo/research/solana
B=/datastore/dungtrt/solanamev_rq2c               # RQ2 post-processing outputs ($B/events, $B/strict)

RUN_TAG="${M5_RUN_TAG:-$(date +%Y%m%d)}"
WORK=/datastore/dungtrt/m5v2_10k
EV="${WORK}/evidence/m5-v2-10k-${RUN_TAG}"

mkdir -p "${WORK}/build" "${WORK}/seq" "${WORK}/logs" "${EV}"

# Preflight checks
test -f "${B}/events/manifest.json"
ls "${B}"/strict/*/cases.jsonl >/dev/null
test -f "${R}/fingerprint/m5v2_build_windows.py"

cd "${R}"
export M5_DEVICE=cpu
export M5_THREADS="${SLURM_CPUS_PER_TASK:-8}"

TIME_BIN=""
if [ -x /usr/bin/time ]; then TIME_BIN="/usr/bin/time -v"; fi

T0=$(date +%s)
echo "=== [1/7] m5v2_build_windows.py ==="
${TIME_BIN} "${P}" fingerprint/m5v2_build_windows.py \
  --events "${B}/events" \
  --cases "${B}"/strict/*/cases.jsonl \
  --out "${WORK}/build"
T1=$(date +%s)

echo "=== [2/7] m5v2_seq_extract.py ==="
${TIME_BIN} "${P}" fingerprint/m5v2_seq_extract.py \
  --events "${B}/events" \
  --data "${WORK}/build" \
  --out "${WORK}/seq"
T2=$(date +%s)

echo "=== [3/7] m5v2_dual_train.py (std, Protocol A + B) ==="
${TIME_BIN} "${P}" fingerprint/m5v2_dual_train.py \
  --seq "${WORK}/seq" \
  --build "${WORK}/build" \
  --sets std \
  --out "${EV}/dualB_std.json" \
  --protocol_b
T3=$(date +%s)

echo "=== [4/7] m5v2_dual_train.py (hard, Protocol A + B) ==="
${TIME_BIN} "${P}" fingerprint/m5v2_dual_train.py \
  --seq "${WORK}/seq" \
  --build "${WORK}/build" \
  --sets hard \
  --out "${EV}/dualB_hard.json" \
  --protocol_b
T4=$(date +%s)

echo "=== [5/7] m5v2_t2_botneg.py ==="
${TIME_BIN} "${P}" fingerprint/m5v2_t2_botneg.py \
  "${WORK}/build" \
  "${EV}/t2_botneg.json"
T5=$(date +%s)

echo "=== [6/7] m5v2_t2_importance.py ==="
${TIME_BIN} "${P}" fingerprint/m5v2_t2_importance.py \
  "${WORK}/build"
cp "${WORK}/build/t2_importance.json" "${EV}/t2_importance.json"
cp "${WORK}/build/build_meta.json" "${EV}/build_meta.json"
T6=$(date +%s)

echo "=== [7/7] m5v2_paper_values.py ==="
${TIME_BIN} "${P}" fingerprint/m5v2_paper_values.py \
  "${EV}" \
  "${WORK}/build" \
  "${EV}/m5_values_10k.tex" \
  --status real
T7=$(date +%s)

# NOTE on plot_fig5_fingerprint.py:
# fingerprint/plot_fig5_fingerprint.py currently hardcodes EV = validation/evidence/m5-v2-20261214
# and CHANCE = {0.048, 0.082}, and requires matplotlib (available in /datastore/dungtrt/chainfsl/venv/bin/python).
# Patch plot_fig5_fingerprint.py to accept <evidence_dir> <out_dir> CLI args before running it here so it never
# overwrites validation/evidence/m5-v2-20261214/fig5_fingerprint.pdf.

(cd "${EV}" && sha256sum $(ls -1 | grep -v '^SHA256SUMS$') > SHA256SUMS)
echo "timing_sec build=$((T1-T0)) seq=$((T2-T1)) dual_std=$((T3-T2)) dual_hard=$((T4-T3)) botneg=$((T5-T4)) importance=$((T6-T5)) values=$((T7-T6)) total=$((T7-T0))"
