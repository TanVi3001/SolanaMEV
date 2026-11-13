#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=activate-solana-wsl.sh
source "${SCRIPT_DIR}/activate-solana-wsl.sh"
exec /usr/bin/python3 "${SOLANAMEV_ROOT}/validation/inventory_local_storage.py" --wsl-mode
