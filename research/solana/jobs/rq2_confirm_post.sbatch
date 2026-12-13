#!/usr/bin/env bash
#SBATCH --job-name=solmev_rq2post
#SBATCH --account=uit
#SBATCH --partition=normal
#SBATCH --qos=mig2-35
#SBATCH --cpus-per-task=16
#SBATCH --mem=64G
#SBATCH --time=1-00:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_rq2c/logs/post_%j.out
#SBATCH --error=/datastore/dungtrt/solanamev_rq2c/logs/post_%j.err
# After the confirmatory fetch: swap events, strict rule (frozen m3_09), BAM snapshot, turn panel. Writes new paths only.
# The analysis itself (causal/rq2_confirm_analysis.py) is run once, by hand, after CODE.sha256 is checked.
set -euo pipefail
P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana; B=/datastore/dungtrt/solanamev_rq2c
PLAN=$($P -c "import json;print(json.load(open('$B/plan.json'))['plan_sha256'])"); J1=$B/data/derived/j1_ranges/plan=$PLAN
cd $R; T0=$(date +%s)
echo "ranges: $(find $J1 -name transactions.parquet | wc -l)  leader files: $(find $J1 -name leaders.jsonl | wc -l)"
$P jobs/cache_tierb_events_v2.py --workers 16 --out-dir $B/events --j1-root $J1; T1=$(date +%s)
for s in dev holdout; do [ -d $B/events/$s ] && $P validation/evaluate_strict_rule.py --events $B/events --split $s --out-dir $B/strict/$s --reps 1 --workers 16 > /dev/null; done; T2=$(date +%s)
$P - <<PY
import json, pathlib, collections as C
T = C.defaultdict(set)
for f in pathlib.Path("$J1").rglob("leaders.jsonl"):
    for l in open(f):
        r = json.loads(l)
        if r["leader"]: T[r["slot"] // 4].add(r["leader"])
json.dump({str(k): sorted(v)[0] for k, v in T.items() if len(v) == 1}, open("$B/leader_map_fetched.json", "w"))
print("turns", len(T), "conflicting", sum(len(v) > 1 for v in T.values()))
PY
$P pipeline/bam_status_for_leaders.py --leader-map $B/leader_map_fetched.json --out $B/leader_epoch_bam_rq2c.csv.gz; T3=$(date +%s)
$P causal/build_strict_turn_panel.py --events $B/events --cases $B/strict/*/cases.jsonl --leaders-j1-root $J1 --out $B/panel_confirm.csv
sha256sum $B/panel_confirm.csv $B/leader_epoch_bam_rq2c.csv.gz > $B/post_outputs.sha256
echo "timing_sec events=$((T1-T0)) strict=$((T2-T1)) bam=$((T3-T2))"
