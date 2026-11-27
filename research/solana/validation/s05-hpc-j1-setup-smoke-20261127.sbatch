#!/usr/bin/env bash
#SBATCH --job-name=solmev-j1-setup
#SBATCH --account=uit
#SBATCH --partition=small
#SBATCH --qos=mig1-18
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --time=00:15:00
#SBATCH --output=/datastore/dungtrt/solanamev-hpc-setup-20261127/logs/setup-%j.out
#SBATCH --error=/datastore/dungtrt/solanamev-hpc-setup-20261127/logs/setup-%j.err

set -euo pipefail

ROOT=/datastore/dungtrt/solanamev-hpc-setup-20261127
VENV=/datastore/dungtrt/solmev-py312
export TMPDIR="$ROOT/tmp"
export PIP_CACHE_DIR="$ROOT/pip-cache"
mkdir -p "$ROOT/logs" "$TMPDIR" "$PIP_CACHE_DIR"

echo "=== 1. HOST & STORAGE CHECK ==="
echo "hostname=$(hostname)"
echo "job_id=${SLURM_JOB_ID:-unknown}"
echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
df -h /datastore
PY312="$(command -v python3.12 || echo /cm/local/apps/python3/bin/python3.12)"
echo "python_bin=$PY312"
"$PY312" --version

echo "=== 2. COMPUTE-NODE OUTBOUND HTTPS CHECK ==="
"$PY312" - <<'PY'
import urllib.request
for name, url in [
    ("old_faithful_cid", "https://files.old-faithful.net/1064/epoch-1064.cid"),
    ("pypi_simple", "https://pypi.org/simple/pyarrow/"),
]:
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "NCKH-BlockChain-SolanaMEV/0.1"})
        with urllib.request.urlopen(req, timeout=15) as r:
            print(f"{name}=OK status={r.status}")
    except Exception as exc:
        print(f"{name}=FAIL error={type(exc).__name__}: {exc}")
PY

echo "=== 3. PYTHON 3.12 VENV & J1 DEPENDENCIES ==="
if [[ ! -x "$VENV/bin/python" ]]; then
  "$PY312" -m venv "$VENV"
fi
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install "pyarrow>=18,<27" "polars>=1.20,<3" "duckdb>=1.1,<3"

"$VENV/bin/python" - <<'PY'
import pyarrow, polars, duckdb, sys
print("venv_python=", sys.version.split()[0])
print("pyarrow=", pyarrow.__version__)
print("polars=", polars.__version__)
print("duckdb=", duckdb.__version__)
PY

RESULT="$ROOT/setup-smoke-${SLURM_JOB_ID:-manual}.txt"
{
  echo "status=PASS"
  echo "hostname=$(hostname)"
  echo "job_id=${SLURM_JOB_ID:-manual}"
  echo "venv=$VENV"
  echo "completed_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$RESULT"
echo "setup_status=PASS result=$RESULT"
