#!/usr/bin/env bash
# Source inside the SolMEVBuilder WSL2 distro; all paths are Linux paths.

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  echo "Source this script: source activate-solana-wsl.sh" >&2
  exit 2
fi

if [[ -z "${HOME:-}" ]]; then
  echo "HOME is not set in the WSL session" >&2
  return 1
fi

_solana_env_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
export SOLANAMEV_ROOT="$(cd -- "${_solana_env_dir}/.." && pwd -P)"
_solana_cache_root="${HOME}/.cache/solana-mev"
_solana_project_cache="${SOLANAMEV_ROOT}/.cache"

# Apptainer build cache/temp use WSL's ext4 filesystem inside E:\WSL\SolMEVBuilder\ext4.vhdx.
export APPTAINER_CACHEDIR="${_solana_cache_root}/apptainer/cache"
export APPTAINER_TMPDIR="${_solana_cache_root}/apptainer/tmp"
export TMPDIR="${_solana_cache_root}/tmp"
export TMP="${TMPDIR}"
export TEMP="${TMPDIR}"

# Package/test/bytecode caches stay on the project volume mounted at /mnt/e.
export UV_CACHE_DIR="${_solana_project_cache}/uv-wsl"
export PIP_CACHE_DIR="${_solana_project_cache}/pip-wsl"
export PYTHONPYCACHEPREFIX="${_solana_project_cache}/pycache-wsl"
_solana_pytest_option="-o cache_dir=${_solana_project_cache}/pytest-wsl"
if [[ -z "${PYTEST_ADDOPTS:-}" ]]; then
  export PYTEST_ADDOPTS="${_solana_pytest_option}"
elif [[ "${PYTEST_ADDOPTS}" != *"cache_dir=${_solana_project_cache}/pytest-wsl"* ]]; then
  export PYTEST_ADDOPTS="${PYTEST_ADDOPTS} ${_solana_pytest_option}"
fi

mkdir -p \
  "${APPTAINER_CACHEDIR}" "${APPTAINER_TMPDIR}" "${TMPDIR}" \
  "${UV_CACHE_DIR}" "${PIP_CACHE_DIR}" "${PYTHONPYCACHEPREFIX}" \
  "${_solana_project_cache}/pytest-wsl" "${_solana_project_cache}/tmp/container"

unset _solana_env_dir _solana_cache_root _solana_project_cache _solana_pytest_option
