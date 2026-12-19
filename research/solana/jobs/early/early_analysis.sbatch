#!/usr/bin/env bash
#SBATCH --job-name=solmev_earlyan
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=24G
#SBATCH --time=1-00:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_early/logs/analysis_%j.out
#SBATCH --error=/datastore/dungtrt/solanamev_early/logs/analysis_%j.err
# RQ1 outside checks (Jito bundles, victim limits) and RQ3 replay on the early clusters alone, passing bands only.
# Same scripts and settings as rq-supplement-20261215. Run after early_post.sbatch. Each step is skipped if its output exists.
set -euo pipefail
B=${B:-/datastore/dungtrt/solanamev_early}; EV=${EV:-$B/events}; SD=${SD:-$B/strict}; BD=${BD:-$B/bands/bands.json}; O=${O:-$B/analysis}
C=${C:-/datastore/dungtrt/solanamev_early/code_analysis}; P=/datastore/dungtrt/solmev-py312/bin/python; MAXC=${MAXC:-}
if [ -z "${J1:-}" ]; then (cd $B && sha256sum -c post_outputs.sha256 --quiet)
  J1=$B/data/derived/j1_ranges/plan=$($P -c "import json;print(json.load(open('$B/plan.json'))['plan_sha256'])"); fi
(cd $C && sha256sum -c CODE_ANALYSIS.sha256 --quiet); mkdir -p $O; cd $C; export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
t() { echo "$(date +%FT%T) $*"; }
[ -f $O/leader_map.json ] || { t prepare; $P jobs/early/early_prepare.py $EV $SD $BD $J1 $O; }
[ -s $O/strict_pass/dev/cases.jsonl ] || [ -s $O/strict_pass/holdout/cases.jsonl ] || { echo "no band passes; stop"; exit 0; }
if [ -z "${NONET:-}" ] && [ ! -f $O/jito.json ]; then t jito; $P validation/check_strict_cases_jito.py $O/strict_pass $O/jito.json > $O/jito.log 2>&1 & JP=$!; fi
[ -f $O/summary.json ] || { t rebuild; $P replay/m6_reconstruct_strict.py --cases $O/strict_pass/dev/cases.jsonl $O/strict_pass/holdout/cases.jsonl --events $O/events_pass --raw $J1 --out $O > /dev/null; }
[ -f $O/timing_leaders.json ] || { t timing; $P replay/m6_strict_timing_leaders.py $O/rebuilt.jsonl $O/events_pass ${LM:-$O/leader_map.json} $O/strict_pass $O/timing_leaders.json; }
if [ ! -f $O/limits.json ]; then t transactions
  $P - $O/rebuilt.jsonl $O/sigs.txt <<'PY'
import json, sys
S = {}
for r in map(json.loads, open(sys.argv[1])):
    if r["status"] == "ok" and r["asset"].startswith("So111"):
        for s in r["state"]["swaps"]: S[s["sig"]] = 1
open(sys.argv[2], "w").write("\n".join(S) + "\n"); print(len(S), "signatures")
PY
  if [ -z "${NONET:-}" ]; then for k in 1 2 3; do $P validation/fetch_transactions_rpc.py $O/sigs.txt $O/tx.jsonl | tee $O/rpc.log; grep -q "failed 0" $O/rpc.log && break; done; fi
  $P replay/real_limits_decode.py $O/rebuilt.jsonl $O/tx.jsonl $O/limits.json > $O/limits.log
fi
t replay
[ -f $O/victim_slack.json ] || $P validation/victim_slack_check.py $O/rebuilt.jsonl $O/limits.json $O/victim_slack.json > /dev/null || echo "slack check failed, see .err"
[ -f $O/replay_r0_r4.json ] || $P replay/m6_strict_r0_r4.py $O/rebuilt.jsonl $O/timing_leaders.json $O/replay_r0_r4.json 0 $MAXC > /dev/null & A1=$!
[ -f $O/real_limits.json ] || $P replay/m6_strict_real_limits.py $O/rebuilt.jsonl $O/timing_leaders.json $O/limits.json $O/real_limits.json $MAXC > $O/real_limits.log & A2=$!
[ -f $O/spam_attacker.json ] || $P replay/m6_spam_attacker.py $O/rebuilt.jsonl $O/timing_leaders.json $O/limits.json $O/spam_attacker.json $MAXC > $O/spam.log & A3=$!
R=0; for p in $A1 $A2 $A3 ${JP:-}; do wait $p || R=1; done; [ $R = 0 ] || { echo "a step failed"; exit 1; }
(cd $O && sha256sum *.json rebuilt.jsonl > SHA256SUMS); t "analysis done"
