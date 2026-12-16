# RQ2 Pipeline Dry-Run on Exploratory 546 Tier-B Clusters (2026-12-14)

> **Scope & Guardrail:** This is a technical dry-run of the frozen RQ2 confirmatory pipeline on the **exploratory** 546 Tier-B clusters (`seed 20261127`, see `validation/evidence/strict-rule-20261212/README.md` and `validation/evidence/rq2-prereg-20261213/ANALYSIS_PLAN.md` §"Data already seen"). **No confirmatory data (`/datastore/dungtrt/solanamev_rq2c`) were touched. Results are NOT interpreted and MUST NOT be quoted in the paper.**

## 1. Environment & Integrity Check

- **Repo root:** `E:\BlockChain\NCKH_BlockChain\research\solana`
- **Python:** `C:\Users\Le Tan Vi\AppData\Local\Programs\Python\Python312\python.exe` (Python 3.12.10; note `environment\.venv` lacks `pyarrow`/`numpy`/`matplotlib`).
- **Frozen code check (`validation/evidence/rq2-prereg-20261213/CODE.sha256`):** **8/8 OK** (none of the 8 locked files or `ANALYSIS_PLAN.md` were modified).

## 2. Inputs Used

| Input | Path (relative to repo root) | SHA-256 | Notes |
|---|---|---|---|
| Events (546 Tier-B ranges, extractor v2.1.0) | `data/derived/m5_v2/events/` (`dev/`, `holdout/`) | manifest `b7fae207...` | 546 `.parquet` files |
| Strict cases (`dev`) | `validation/evidence/strict-rule-20261212/dev/cases.jsonl` | `acbb887329665ce9b9d8fef2c4bb61cc34b7dbc0ec96f5e5d09a553596e2b645` | 160 main-class cases |
| Strict cases (`holdout`) | `validation/evidence/strict-rule-20261212/holdout/cases.jsonl` | — | 163 main-class cases |
| Leader map (exploratory) | `validation/evidence/antigravity-rq2-dryrun-20261214/leader_map_all.json` | `70028df002bdfb22e1e6d0eedd5b18a9128ee2fc412d2069e0151a338faa96f9` | Copied read-only from HPC `/datastore/dungtrt/solanamev_tier_a/rq2/leader_map_all.json` (not present locally) |
| BAM status snapshot | `data/derived/m2-04/leader-match-20261212/leader_epoch_bam.csv.gz` | `5c1211572268dec6e949ac715046be46b4f48bc16504d97c605c85adbb2793f1` | Same BAM file referenced in `strict-rule-20261212/README.md` |

## 3. Exact Reproducible Commands & Runtimes

Run from `E:\BlockChain\NCKH_BlockChain\research\solana`:

```powershell
$py  = "C:\Users\Le Tan Vi\AppData\Local\Programs\Python\Python312\python.exe"
$out = "validation\evidence\antigravity-rq2-dryrun-20261214"
$bam = "data\derived\m2-04\leader-match-20261212\leader_epoch_bam.csv.gz"

# Step 1: Build leader-turn panel (18.43 s)
& $py causal\build_strict_turn_panel.py `
  --events data\derived\m5_v2\events `
  --cases validation\evidence\strict-rule-20261212\dev\cases.jsonl validation\evidence\strict-rule-20261212\holdout\cases.jsonl `
  --leaders "$out\leader_map_all.json" `
  --out "$out\panel_546_dryrun.csv"

# Step 2: Run frozen confirmatory analysis script (292.27 s; 999 bootstrap + 999 placebo draws)
& $py causal\rq2_confirm_analysis.py "$out\panel_546_dryrun.csv" $bam "$out\out.json"

# Step 3: Plot Fig. 2 (4.68 s)
& $py causal\plot_fig2_rq2_bam.py "$out\out.json" "$out"
```

### Runtime & Exit Summary

| Step | Script | Exit Code | Wall Time (s) | Output File(s) |
|---|---|---|---|---|
| 1 | `causal/build_strict_turn_panel.py` | `0` | `18.43` | `panel_546_dryrun.csv` (exact SHA-256 match with existing `data/derived/rq2/panel_546_v2.csv`: `fb225740...`) |
| 2 | `causal/rq2_confirm_analysis.py` | `0` | `292.27` | `out.json` (`53191351a9a648a03786ebb2364e08150a211ea095f61091bb8b057ac5b039ea`) |
| 3 | `causal/plot_fig2_rq2_bam.py` | `0` | `4.68` | `fig2_rq2_bam.pdf`, `fig2_rq2_bam.png` |

## 4. Technical Diagnostics from `out.json` (No Interpretation)

- **Panel built (Step 1):** `546` ranges, `6,552` leader turns, `323` main-class cases, `11` turns without leader.
- **Turns kept in analysis (Step 2):** `6,179` (`bam`: `642` turns / `5` cases / `257,303` swaps; `not_bam`: `5,537` turns / `318` cases / `2,175,751` swaps; total `2,433,054` swaps; `first_bam_epoch`: `964`).
- **Leaders:** `818` distinct leaders across kept turns; `115` leaders (`1,587` rows, `323` cases) used in primary leader+epoch FE Poisson regression (leaders/epochs with zero cases drop out of FE Poisson).
- **Dropped turns by reason (`out["dropped"]`):**
  - `bam_unknown`: `362` (5.53% of 6,552 panel turns)
  - `no_or_conflicting_leader`: `11` (0.17% of 6,552 panel turns)
  - `no_swaps`: `0` (not emitted in `dropped` dict)
- **Bootstrap & Placebo completion:** `primary_bootstrap.draws_ok = 999/999`; `placebo.draws_ok = 999/999`.
- **Fields with `available: false` or `None`:**
  - **None.** Every top-level and nested metric in `out.json` was populated (`pretrend.available = true`, `primary != null`, `primary_bootstrap.ci95 != null`, `cohort_att_cases_per_100k_swaps != null`, `cohort_pre_mean_per_100k != null`, `placebo != null`, all 3 active `sensitivity` entries non-null).
  - Note on `pretrend`: `lead_bins_without_cases = ["13-18", "19-24"]`, so only `leads_used = ["1-6", "7-12"]` (`df = 2`) entered the joint Wald test.
  - Note on `sensitivity.pooled_with_exploratory`: omitted as expected because `--pool` was not passed during this exploratory dry-run.

## 5. Audit of `jobs/rq2_confirm_post.sbatch`

`jobs/rq2_confirm_post.sbatch` sets `P=/datastore/dungtrt/solmev-py312/bin/python`, `R=/home/dungtrt/solanamev/repo/research/solana`, `B=/datastore/dungtrt/solanamev_rq2c`, `PLAN=<plan_sha256 from $B/plan.json>`, `J1=$B/data/derived/j1_ranges/plan=$PLAN`, and executes in order:

| # | Exact Command in `rq2_confirm_post.sbatch` | Exploratory Check Result & Notes |
|---|---|---|
| 1 | `echo "ranges: $(find $J1 -name transactions.parquet \| wc -l)  leader files: $(find $J1 -name leaders.jsonl \| wc -l)"` | Read-only count. Exploratory 546 raw `j1_ranges` are not stored locally (only cached events in `data/derived/m5_v2/events`). |
| 2 | `$P jobs/cache_tierb_events_v2.py --workers 16 --out-dir $B/events --j1-root $J1` | CLI flags verified via `--help` (`--j1-root`, `--out-dir`, `--workers`). Raw exploratory `j1_ranges` not present locally, so skipped execution; cached output already exists in `data/derived/m5_v2/events`. |
| 3 | `for s in dev holdout; do [ -d $B/events/$s ] && $P validation/evaluate_strict_rule.py --events $B/events --split $s --out-dir $B/strict/$s --reps 1 --workers 16 > /dev/null; done` | **Tested on exploratory `dev` split** (`--reps 1 --workers 4`, output in `E:\claude-tmp\antigravity\rq2_post_check\strict\dev`): exit `0` in `107.26 s`; produced `cases.jsonl` with **identical SHA-256** (`acbb8873...`) to `validation/evidence/strict-rule-20261212/dev/cases.jsonl`. **Operational note:** `evaluate_strict_rule.py:86` uses `mkdir(parents=True, exist_ok=False)`, so `$B/strict/dev` and `$B/strict/holdout` must NOT exist before running (a retry after partial failure would raise `FileExistsError`). |
| 4 | Inline Python (`lines 20–29`): scans `$J1/**/leaders.jsonl`, maps `slot // 4 -> leader` (excluding turns with `len(v) > 1`), writes `$B/leader_map_fetched.json` | Verified logic against `build_strict_turn_panel.py`. Exploratory ranges did not record `leaders.jsonl`; `leader_map_all.json` was used instead. |
| 5 | `$P pipeline/bam_status_for_leaders.py --leader-map $B/leader_map_fetched.json --out $B/leader_epoch_bam_rq2c.csv.gz` | CLI flags verified via `--help` (`--leader-map`, `--out`, optional `--rpc`). Live RPC call not re-run to avoid unnecessary RPC load; existing snapshot `leader_epoch_bam.csv.gz` used. |
| 6 | `$P causal/build_strict_turn_panel.py --events $B/events --cases $B/strict/*/cases.jsonl --leaders-j1-root $J1 --out $B/panel_confirm.csv` | **Tested** (Step 1 above with `--leaders leader_map_all.json`; `--leaders-j1-root` is supported by the same script). Note: bash glob `$B/strict/*/cases.jsonl` expands cleanly when `dev/` and/or `holdout/` exist. |
| 7 | `sha256sum $B/panel_confirm.csv $B/leader_epoch_bam_rq2c.csv.gz > $B/post_outputs.sha256` | Standard hash recording. |

**Reminder:** As noted in line 12 of `rq2_confirm_post.sbatch`, `causal/rq2_confirm_analysis.py` is intentionally NOT inside `rq2_confirm_post.sbatch` — it must be invoked once by hand after verifying `CODE.sha256`.

## 6. Deliverables in This Directory

- `panel_546_dryrun.csv` — Turn panel built by Step 1 (identical SHA-256 to `data/derived/rq2/panel_546_v2.csv`).
- `leader_map_all.json` — Exploratory turn-to-leader map copied from HPC for local reproducibility.
- `out.json` — Full JSON output of `causal/rq2_confirm_analysis.py`.
- `fig2_rq2_bam.pdf`, `fig2_rq2_bam.png` — Dry-run plot from `causal/plot_fig2_rq2_bam.py`.
- `step1_build_panel.log`, `step2_confirm_analysis.log`, `step3_plot_fig2.log` — Full stdout/stderr logs.
- `SHA256SUMS` — SHA-256 checksums for all files in this directory.
