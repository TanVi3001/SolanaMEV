#!/usr/bin/env bash
# Run once on login01 after the RQ2 post step has finished: 3 workers plus the follow-up job.
set -euo pipefail
B=/datastore/dungtrt/solanamev_early; cd $B
[ -f /datastore/dungtrt/solanamev_rq2c/post_outputs.sha256 ] || { echo "RQ2 chua xong: chua co post_outputs.sha256"; exit 1; }
[ -z "$(squeue -h -u dungtrt -n solmev_rq2c,solmev_rq2next -o %i)" ] || { echo "RQ2 van con job"; exit 1; }
[ ! -f submitted ] || { echo "da nop roi: $(cat submitted)"; exit 1; }
sha256sum -c CODE_EARLY.sha256 --quiet
J=""; for k in 1 2 3; do J="$J:$(sbatch --parsable early_fetch.sbatch)"; done
N=$(sbatch --parsable --dependency=afterany$J early_next.sbatch); echo "workers$J next:$N $(date -u +%FT%TZ)" | tee submitted
