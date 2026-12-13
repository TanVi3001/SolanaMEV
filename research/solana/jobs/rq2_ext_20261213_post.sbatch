#!/usr/bin/env bash
#SBATCH --job-name=solmev_rq2post
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=03:00:00
#SBATCH --output=/datastore/dungtrt/solanamev_tier_a/rq2/post_%j.out
#SBATCH --error=/datastore/dungtrt/solanamev_tier_a/rq2/post_%j.err
# After the 50-cluster fetch: swaps, strict rule, leaders, BAM status, turn panel. Nothing existing is overwritten.
set -euo pipefail
P=/datastore/dungtrt/solmev-py312/bin/python; R=/home/dungtrt/solanamev/repo/research/solana; D=/home/dungtrt/solanamev/data
X=/datastore/dungtrt/solanamev_tier_a/rq2; EV=/datastore/dungtrt/solanamev_tierb_events_ext20261213
PLAN=$(python3 -c "import json;print(json.load(open('$D/raw/j1/tier-b-ext-20261213-plan.json'))['plan_sha256'])")
J1=$D/derived/j1_ranges/plan=$PLAN; T0=$(date +%s); cd $R
echo "j1 ranges: $(find $J1 -name transactions.parquet | wc -l)"
$P jobs/cache_tierb_events_v2.py --workers 4 --out-dir $EV --j1-root $J1; T1=$(date +%s)
for s in dev holdout; do [ -d $EV/$s ] && $P validation/evaluate_strict_rule.py --events $EV --split $s --out-dir $X/strict_ext/$s --reps 5 --workers 4 > /dev/null; done; T2=$(date +%s)
$P jobs/run_did_common_leaders.py fetch --j1-root $J1 --caches $D/tierb_v2_common_379440/leader_map.json --out $X/leader_map_ext.json --max-minutes 60; T3=$(date +%s)
$P - <<PY
import json; a=json.load(open("$D/tierb_v2_common_379440/leader_map.json")); b=json.load(open("$X/leader_map_ext.json"))
a.update(b); json.dump(a, open("$X/leader_map_all.json","w")); print("turns", len(a), "leaders", len(set(a.values())))
PY
$P pipeline/bam_status_for_leaders.py --leader-map $X/leader_map_all.json --out $X/leader_epoch_bam_all.csv.gz; T4=$(date +%s)
CASES="$D/strict_rule_v1/dev/cases.jsonl $D/strict_rule_v1/holdout/cases.jsonl $(ls $X/strict_ext/*/cases.jsonl)"
$P $X/build_strict_turn_panel.py --events /datastore/dungtrt/solanamev_tierb_events_v2 $EV --cases $CASES --leaders $X/leader_map_all.json --out $X/panel_596.csv
echo "timing_sec events=$((T1-T0)) strict=$((T2-T1)) leaders=$((T3-T2)) bam=$((T4-T3))"
