# VERSIONS.md — SolanaMEV Reproducibility & Compute Environment Record

## 1. Execution Hardware & Platform (12/2026 Kaggle Fast-Track)
- **Data Ingestion (Step 1 / J1):** Kaggle Cloud CPU (`0` GPU hours; 4 vCPU, 30 GB RAM, `--unit-slots 5000`, `--compact-dex-mode`, 10 parallel workers `solanamev-j1-cpu-w1..w10`).
- **Detection, Graph, Causal & Replay (Steps 2, 4, 5 / nb2):** Kaggle Cloud CPU (`0` GPU hours; 4 vCPU, 30 GB RAM).
- **Bot Fingerprinting GNN Training (Step 3 / nb3):** Kaggle Cloud GPU **NVIDIA Tesla T4 (16 GB VRAM)** (`< 5M` parameter budget per 12/2026 spec).
- **Local Workstation (Annotation & Drafting):** Windows 11, Intel Core i5-12450HX, Python 3.11.

## 2. Software & Libraries
- **Python:** 3.11 / 3.13 (Kaggle container default)
- **Data Processing:** `pyarrow`, `duckdb`, `polars`, `numpy`
- **Deep Learning & Baselines:** `torch` (CUDA Tesla T4), `scikit-learn` (`HistGradientBoostingClassifier`)
- **Archive Reader:** `faithful-cli v0.7.34` (Old Faithful HTTP Range streaming; zero full CAR body downloads)

## 3. Data Sources & Endpoints
- **Historical Ledger:** Old Faithful Epoch CARs via HTTP Range (epochs `1019, 1020, 1023, 1024, 1036, 1037, 1052, 1053, 1063, 1064`)
- **Verification RPC:** Solana Mainnet-Beta Finalized JSON-RPC (`https://api.mainnet-beta.solana.com`)
- **Validator / BAM Metadata:** On-chain `ValidatorHistory` (`3,711` accounts × `349` epochs)

## 4. Deterministic Random Seeds
- **Tier-A / Tier-B Sampling & M3-04 Stratification Seed:** `20261127`
- **M3-04 Solo Blind Pass-2 Shuffle Seed:** `20261204`
- **M5 Multi-Seed Evaluation (`5` seeds):** `[42, 102, 202, 302, 402]` (defined in `m5_02_to_05_eval_harness.py`; this is the v3.1.0 checkpoint protocol)
- **M6 Counterfactual Replay (`R1` 100 permutations/slot, `R4` MCP):** `20261127`

## 5. Verified closure addendum (2026-12-08)

### M5 v3.1.0 result artifact
- **Run supplied in the task context:** Slurm job `307834`; the result JSON itself does not embed the job ID or producer commit.
- **Trainer:** `m5-j4-gpu-trainer-v3.1.0`; source-history anchor: commit `31cbe7b236f52f33cc2c8b03889f6039a9d7593c` (commit containing the v3.1.0 trainer/run recipe).
- **Device and scope recorded in JSON:** NVIDIA H200 MIG 2g.35gb; `195,560` wallets; 7 models × 4 splits = 28 summary rows.
- **Measured run metadata:** `7.9435` GPU hours (reported to paper key as `7.94`), `6,193.52 MB` peak allocated VRAM.
- **Source SHA-256:** `411d7c1301b8cb6e9d26bd21f7456e67704842972b52fc8f82108e24dac52482` (`table4_fingerprint_results.json`).
- **Approved mapped JSONL SHA-256:** recorded in `research/solana/data/results/step3_m5_real.jsonl.sha256`.
- **Scope limitation:** the artifact measures GBDT, GAT, R-GCN, HGT+SeqTransformer, HGT_no_pool, HGT_no_seq, and Seq_only. It does not contain heuristic or SandWatch model results. GAT/R-GCN were not aliased to those paper keys. The artifact's GBDT is scikit-learn `HistGradientBoostingClassifier`, so the manuscript's “XGBoost” wording needs correction.
- Across the six paired temporal-OOD tests, raw `p` values are `0.0625–0.3125` and Holm-adjusted `p` values are `0.375–0.50`; the observed means do not establish statistical superiority.

### Step 2 label audit
- Pass 2 blind vs. Annotator #2 (BlockChainist group member) 100-row label file (archived CSV `m3-04-manual-labels-codex-review-3class-100-20261208.csv`): 100/100 IDs, no metadata mismatches, 86.0% raw agreement, four-class Cohen's `κ = 0.753521` (rounded `0.75`), 14 disagreements.
- Author provenance update (2026-12-08): the second 100-row label set was completed by a second annotator from the **BlockChainist** group (`codex-review` was an archival filename artifact). The 14 disagreements remain pending adjudication, and the 1,000-case manuscript extension requires full two-rater/unflagged coverage.
- Annotator #2 (BlockChainist) input SHA-256: `f24d6be1d2565ef5aa0f47c000b380fccebe4bc3b5b8238e439fa46ed302cadb`.

### Approved result mapper
- Dry-run count before M5 v3.1.0: `112/165` paper keys mapped.
- Dry-run count after adding 17 directly supported Step 3 values: `129/165`; `values.tex` remains read-only and unchanged.
- The original Step 4/5 closure snapshot contained 57/36 approved result rows. The latest Step 4 result file contains 59 rows after the two supported launchpad snipe rows were added; Step 5 remains at 36 rows. Current files and sidecars are listed in the refreshed manifest.
- The saved M5 checkpoint was independently recomputed offline: all 28 model/split summaries (five seed rows each) and all six temporal-OOD paired Wilcoxon/Holm tests match the result JSON. The recomputation validates stored arithmetic, not training replication or label validity.
- Step 4/5 runtime claims `cost_causal_h` and `cost_replay_h` are excluded from the demo as UNMEASURED until their JSONL values are reconciled with closure elapsed-time fields. The Step 4 `e2_balance` value is a retail-swaps-per-slot flow difference, not token-mix balance, and is excluded from the demo's token-mix claim.
- Mapper coverage is syntactic only and not a paper-readiness score. Step 1's `e0_dune` comparison is against Solana Public RPC, not a Dune query engine; revise the manuscript label before finalizing.

### Offline closure audit (2026-12-08, v3)
- A fresh dry-run with the pinned project Python 3.11.9 runtime mapped **145/165** approved-result keys. The 14 E1 keys are all mapped (`0` E1 pending); the remaining 20 keys are grouped as `cost=8`, `e2=2`, `e3=2`, and `fp=8`. These are syntactic mappings, not a scientific readiness score.
- The updated approved Step 2 result JSONL now carries the eight P/R keys from `step2_union_pr_report.json`; an offline rerun from the retained inputs reproduced that report byte-for-byte, its three source hashes match, and its eight values match the JSONL rows. Its recorded annotation coverage is 299/301; broader candidate/ground-truth limits remain.
- The approved-result dry-run left the extracted paper's `values.tex` unchanged at SHA-256 `5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55`.
- `e2_tip50_est` and `e2_tip50_ci` remain `UNMEASURED_BLOCKED`: `hourly_panel_546.jsonl` contains 2,426 rows with `tip_share_pct` null in all 2,426, and no separate tip/fee numerator or denominator fields. The Step 4 closure likewise marks `tip_share_pct` unmeasured.
- `e3_rand_adapt` and `e3_rep_adapt` remain `UNMEASURED_BLOCKED`: R1/R3 adaptive frontier cells are null, the result JSONL has no adaptive keys, the replay source lacks an explicit adaptive optimizer, and R3's penalty/targeting rule is unspecified. The prior replay audit records no validated empirical case set for replay.
- The eight pending compute keys remain unmeasured: `cost_detect_h`, `cost_fetch_h`, `cost_fp_1g_h`, `cost_fp_cpu_h`, `cost_graph_h`, `cost_peak_ram`, `cost_total_days`, and `cost_total_days_gpu`. `cost_fp_2g_h=7.9435` GPU-hours remains supported by the M5 result artifact. The `cost_causal_h` (1.13 h vs 871.07 s) and `cost_replay_h` (0.2422 h vs 0.38 s) discrepancies remain flagged `CONFLICT_UNMEASURED`; retained local evidence does not establish matching timing scopes.
- The refreshed curated Drive manifest includes the Step 2 P/R report and sidecar, the updated Step 2 approved JSONL and sidecar, and the compact v3 closure evidence. CAR, Parquet, HPC bulk trees, secrets, and temporary outputs remain excluded.
