# Unit Tests for M5 & RQ2 Value/Figure Scripts (2026-12-14)

## 1. Scope & Files Added

No code under test was modified. All tests run on tiny synthetic data in pytest's `tmp_path` and never write to `validation/evidence/`.

| Test file | Module tested | What is verified |
|---|---|---|
| `fingerprint/test_m5v2_paper_values.py` | `fingerprint/m5v2_paper_values.py` | CLI execution, `\pqdef{key}{status}{val}` syntax, exact set of 50 expected `fpv_*` keys, and computed scalar/model values on synthetic JSON/NPZ/Parquet inputs |
| `fingerprint/test_plot_fig5_fingerprint.py` | `fingerprint/plot_fig5_fingerprint.py` | End-to-end execution of a verbatim copy inside `tmp_path`, verifying non-empty valid `%PDF` and `\x89PNG` outputs in `tmp_path` without touching real `validation/evidence/` |
| `causal/test_plot_fig2_rq2_bam.py` | `causal/plot_fig2_rq2_bam.py` | Valid `%PDF` and `\x89PNG` generation both when `primary`/`primary_bootstrap` are present and when they are `None` |

## 2. Command & Result

Run from `E:\BlockChain\NCKH_BlockChain\research\solana`:

```powershell
& "C:\Users\Le Tan Vi\AppData\Local\Programs\Python\Python312\python.exe" -m pytest -v `
  fingerprint\test_m5v2_paper_values.py `
  fingerprint\test_plot_fig5_fingerprint.py `
  causal\test_plot_fig2_rq2_bam.py
```

Result: **4 passed in 11.48s** (`Python 3.12.10`, `pytest 9.1.1`).

## 3. Observations on Modules Under Test (Not Modified)

- `fingerprint/plot_fig5_fingerprint.py` executes at module top-level (no `main()` / `if __name__ == "__main__":`) and hardcodes `EV = ROOT / "validation/evidence/m5-v2-20261214"` plus `CHANCE = {"std": 0.048, "hard": 0.082}` with no CLI arguments. Before regenerating Fig. 5 on the 10k-cluster build, this script will need CLI arguments (for input evidence directory and output directory) and reading `chance_hit1` from the JSON files instead of hardcoding it.
- `causal/plot_fig2_rq2_bam.py` and `fingerprint/m5v2_paper_values.py` both accept explicit CLI paths and passed cleanly with no bugs observed.
