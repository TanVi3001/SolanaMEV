#!/usr/bin/env bash
# Forward the locally configured Dune key to the clean Apptainer environment
# without putting the key in command arguments, logs, or the repository.
set -euo pipefail

if [[ -z "${DUNE_API_KEY:-}" ]]; then
  echo "DUNE_API_KEY is not available in this WSL login shell; no API request was sent." >&2
  if [[ "${BASH_SOURCE[0]}" != "${0}" ]]; then
    return 2
  else
    exit 2
  fi
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SOLANA_DIR="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"

export APPTAINERENV_DUNE_API_KEY="${DUNE_API_KEY}"
unset DUNE_API_KEY

exec apptainer exec --cleanenv \
  --bind "${SOLANA_DIR}:/work/solana" \
  "${SOLANA_DIR}/environment/build/solmev.sif" \
  /opt/venv/bin/python /work/solana/pipeline/validation/run_dune_query.py \
  --sql /work/solana/pipeline/validation/m1_04_dune.sql \
  --output-dir /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/dune \
  --performance small \
  --poll-seconds 2 \
  --timeout-seconds 900
