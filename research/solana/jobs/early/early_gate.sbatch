#!/usr/bin/env bash
#SBATCH --job-name=solmev_gate
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=1
#SBATCH --mem=1G
#SBATCH --time=00:10:00
#SBATCH --output=/datastore/dungtrt/solanamev_early/logs/gate_%j.out
# Starts the early extension once the RQ2 fetch chain has ended. While that chain is still queued or running, it resubmits
# itself behind the chain's follow-up job (at most 8 times, no polling). Touches no RQ2 job and no other user's job.
set -euo pipefail
B=/datastore/dungtrt/solanamev_early; Q=/datastore/dungtrt/solanamev_rq2c; cd $B
[ ! -f submitted ] || { echo "already submitted: $(cat submitted)"; exit 0; }
IDS=$(squeue -h -u dungtrt -n solmev_rq2c,solmev_rq2next -o %A | sort -u | paste -sd:)
if [ -n "$IDS" ]; then
  N=$(( $(cat gate_round 2>/dev/null || echo 0) + 1 )); echo $N > gate_round
  [ "$N" -le 8 ] || { echo "gate limit; submit by hand"; exit 1; }
  sbatch --dependency=afterany:$IDS early_gate.sbatch; exit 0
fi
sha256sum -c CODE_EARLY.sha256 --quiet
POST=$(squeue -h -u dungtrt -n solmev_rq2post -o %A | paste -sd:)
F=$(sbatch --parsable ${POST:+--dependency=afterany:$POST} rq2c_fee_extract.sbatch)
J=""; for k in 1 2 3; do J="$J:$(sbatch --parsable early_fetch.sbatch)"; done
N=$(sbatch --parsable --dependency=afterany$J early_next.sbatch)
echo "workers$J next:$N fee:$F $(date -u +%FT%TZ)" | tee submitted
