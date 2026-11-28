# HPC-UIT Slurm Jobs (`SolanaMEV`)

All Slurm job scripts and batch runners tailored for **HPC-UIT** (`/datastore/dungtrt`, Python 3.12 venv `/datastore/dungtrt/solmev-py312`, account `uit`, `normal`/`small` partitions, `<= 72h/job`, `<= 3` concurrent jobs) are consolidated here.

## Files
- `j1_run_epoch_py312.sbatch` — **Primary J1 runner**: runs a contiguous range of J1 units sequentially inside 1 Slurm job with **`--compact-dex-mode` enabled by default** (`SOLMEV_COMPACT_DEX_MODE=1`: streams blocks without saving raw `.json.gz`, filters out pure Vote/non-DEX txs and `instructions.parquet` rows, keeps 100% of `slots.parquet`, `swaps.parquet`, and DEX/token-delta/Jito-tip `transactions.parquet` with `zstd` compression).
- `j1_fetch_filter_py312.sbatch` & `submit_j1_hpc_py312.sh` — Slurm array alternative for multi-unit array dispatch.
- `m3_m4_run_py312.sbatch` & `run_m3_m4_from_j1.py` — Downstream M3-01/02/06 + M4 batch detection over finalized J1 Parquet ranges.
- `j4_train_fp_mig.sbatch` — M5 (`J4`) HGT + Transformer bot-fingerprinting training harness on MIG `1g.18gb` (`small` partition).

## Quick Launch (Unit 396 Compact Test + `e1064` Chunks)
```bash
BASE="ALL,SOLMEV_PROJECT_ROOT=/datastore/dungtrt/SolanaMEV,SOLMEV_DATA_ROOT=/datastore/dungtrt/solanamev-data,SOLMEV_VENV_DIR=/datastore/dungtrt/solmev-py312,SOLMEV_J1_PLAN=raw/j1/tier-a-job-plan.json,SOLMEV_COMPACT_DEX_MODE=1"
SB="/datastore/dungtrt/SolanaMEV/research/solana/jobs/hpc_uit/j1_run_epoch_py312.sbatch"
LOG="/datastore/dungtrt/solanamev-data/logs/j1"

J0=$(sbatch --parsable --job-name=solmev-e1064-u396 --time=06:00:00 --export="$BASE,SOLMEV_UNIT_START=396,SOLMEV_UNIT_END=396" -o "$LOG/e1064-u396-%j.out" -e "$LOG/e1064-u396-%j.err" "$SB")
```
