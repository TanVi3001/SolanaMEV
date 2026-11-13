#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="${ROOT}/build"
SIF="${1:-${OUT_DIR}/solmev.sif}"
mkdir -p "$(dirname "${SIF}")" "${OUT_DIR}"

if ! command -v apptainer >/dev/null 2>&1; then
  echo "apptainer is required; see README.md for WSL2/HPC setup." >&2
  exit 127
fi

UV_ARCHIVE="${OUT_DIR}/uv.tar.gz"
UV_ARCHIVE_SHA256="f68d291c75783122dad58ab77def0e13f3233f358731db5d6d7e8715603b928f"
UV_ARCHIVE_URL="https://github.com/astral-sh/uv/releases/download/0.13.5/uv-x86_64-unknown-linux-gnu.tar.gz"
SANDBOX_PATH="${APPTAINER_TMPDIR:-${TMPDIR:-/tmp}}/solmev-sandbox"
FAKEROOT_ARGS=()
if [[ "${SOLMEV_FAKEROOT:-0}" == "1" ]]; then
  FAKEROOT_ARGS+=(--fakeroot)
fi
if [[ ! -f "${UV_ARCHIVE}" ]] || ! printf '%s  %s\n' "${UV_ARCHIVE_SHA256}" "${UV_ARCHIVE}" | sha256sum --check --status; then
  curl --fail --location --retry 3 --output "${UV_ARCHIVE}.partial" "${UV_ARCHIVE_URL}"
  printf '%s  %s\n' "${UV_ARCHIVE_SHA256}" "${UV_ARCHIVE}.partial" | sha256sum --check
  mv "${UV_ARCHIVE}.partial" "${UV_ARCHIVE}"
fi

apptainer build --force --sandbox \
  "${FAKEROOT_ARGS[@]}" \
  "${SANDBOX_PATH}" "${ROOT}/solmev.def"
apptainer build --force "${FAKEROOT_ARGS[@]}" "${SIF}" "${SANDBOX_PATH}"
apptainer exec --cleanenv "${SIF}" \
  /opt/venv/bin/python /opt/solmev/smoke_test.py \
  --output "${OUT_DIR}/smoke.json"

{
  printf 'built_utc='; date -u +'%Y-%m-%dT%H:%M:%SZ'
  printf 'apptainer='; apptainer version
  printf 'uv_archive_sha256='; sha256sum "${UV_ARCHIVE}" | cut -d ' ' -f 1
  printf 'uv='; apptainer exec --cleanenv "${SIF}" uv --version
  printf 'definition_sha256='; sha256sum "${ROOT}/solmev.def" | cut -d ' ' -f 1
  printf 'pyproject_sha256='; sha256sum "${ROOT}/pyproject.toml" | cut -d ' ' -f 1
  printf 'uv_lock_sha256='; sha256sum "${ROOT}/uv.lock" | cut -d ' ' -f 1
  printf 'sif_sha256='; sha256sum "${SIF}" | cut -d ' ' -f 1
  printf '\n[pip-freeze]\n'
  apptainer exec --cleanenv "${SIF}" uv pip freeze --python /opt/venv/bin/python
} > "${OUT_DIR}/versions.txt"

printf 'Built %s\nVersion log: %s/versions.txt\n' "${SIF}" "${OUT_DIR}"
