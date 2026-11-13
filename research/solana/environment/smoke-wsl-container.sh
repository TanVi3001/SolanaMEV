#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=activate-solana-wsl.sh
source "${SCRIPT_DIR}/activate-solana-wsl.sh"

if ! command -v apptainer >/dev/null 2>&1; then
  echo "apptainer is unavailable in this WSL distro" >&2
  exit 127
fi

case "${APPTAINER_CACHEDIR}" in "${HOME}/"*) ;; *) echo "Apptainer cache is outside the WSL home" >&2; exit 2 ;; esac
case "${APPTAINER_TMPDIR}" in "${HOME}/"*) ;; *) echo "Apptainer temp is outside the WSL home" >&2; exit 2 ;; esac

SOLMEV_SIF="${SOLANAMEV_ROOT}/environment/build/solmev.sif"
ENV_REPORT="${SOLANAMEV_ROOT}/validation/m1-05-wsl-env-smoke-20261113.json"
CONTAINER_REPORT="${SOLANAMEV_ROOT}/validation/m1-05-container-smoke-20261113.json"
CONTAINER_TMP="/work/solana/.cache/tmp/container"
CONTAINER_PYCACHE="/work/solana/.cache/pycache-container"

if [[ ! -f "${SOLMEV_SIF}" ]]; then
  echo "Existing SIF not found; refusing to build or download it" >&2
  exit 2
fi
if [[ -e "${ENV_REPORT}" || -e "${CONTAINER_REPORT}" ]]; then
  echo "Smoke report already exists; refusing to overwrite evidence" >&2
  exit 2
fi
mkdir -p "${SOLANAMEV_ROOT}/.cache/tmp/container" "${SOLANAMEV_ROOT}/.cache/pycache-container"

apptainer exec --cleanenv \
  --bind "${SOLANAMEV_ROOT}:/work/solana" \
  --env "TMPDIR=${CONTAINER_TMP}" \
  --env "TMP=${CONTAINER_TMP}" \
  --env "TEMP=${CONTAINER_TMP}" \
  --env "PYTHONPYCACHEPREFIX=${CONTAINER_PYCACHE}" \
  "${SOLMEV_SIF}" \
  /opt/venv/bin/python /opt/solmev/smoke_test.py --output "${CONTAINER_REPORT}"

printf '{\n' > "${ENV_REPORT}"
printf '  "status": "PASS",\n' >> "${ENV_REPORT}"
printf '  "apptainer_version": "%s",\n' "$(apptainer --version)" >> "${ENV_REPORT}"
printf '  "apptainer_cachedir": "%s",\n' "${APPTAINER_CACHEDIR}" >> "${ENV_REPORT}"
printf '  "apptainer_tmpdir": "%s",\n' "${APPTAINER_TMPDIR}" >> "${ENV_REPORT}"
printf '  "tmpdir": "%s",\n' "${TMPDIR}" >> "${ENV_REPORT}"
printf '  "uv_cache_dir": "%s",\n' "${UV_CACHE_DIR}" >> "${ENV_REPORT}"
printf '  "pip_cache_dir": "%s",\n' "${PIP_CACHE_DIR}" >> "${ENV_REPORT}"
printf '  "python_bytecode_prefix": "%s",\n' "${PYTHONPYCACHEPREFIX}" >> "${ENV_REPORT}"
printf '  "apptainer_tmp_filesystem": "%s",\n' "$(stat -f -c '%T' "${APPTAINER_TMPDIR}")" >> "${ENV_REPORT}"
printf '  "wsl_home_filesystem": "%s",\n' "$(stat -f -c '%T' "${HOME}")" >> "${ENV_REPORT}"
printf '  "project_tmp_filesystem": "%s"\n' "$(stat -f -c '%T' "${SOLANAMEV_ROOT}/.cache/tmp")" >> "${ENV_REPORT}"
printf '}\n' >> "${ENV_REPORT}"

printf 'Wrote WSL environment probe: %s\n' "${ENV_REPORT}"
printf 'Wrote existing-image CPU smoke report: %s\n' "${CONTAINER_REPORT}"
