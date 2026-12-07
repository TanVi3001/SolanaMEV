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
- Pass 2 blind vs. the `codex-review` 100-row label file: 100/100 IDs, no metadata mismatches, 86.0% raw agreement, four-class Cohen's `κ = 0.753521` (rounded `0.75`), 14 disagreements.
- This is **Pass 2 vs. a Codex-review label set**, not independent human-human inter-rater reliability. The manuscript statement about two human annotators labeling 1,000 cases remains unsupported by this audit.
- Codex-review input SHA-256: `f24d6be1d2565ef5aa0f47c000b380fccebe4bc3b5b8238e439fa46ed302cadb`.

### Approved result mapper
- Dry-run count before M5 v3.1.0: `112/165` paper keys mapped.
- Dry-run count after adding 17 directly supported Step 3 values: `129/165`; `values.tex` remains read-only and unchanged.
- Step 4/5 approved result files still contain 57/36 rows respectively; their hashes and sidecars are recorded in the overnight closure evidence.
- The saved M5 checkpoint was independently recomputed offline: all 28 model/split summaries (five seed rows each) and all six temporal-OOD paired Wilcoxon/Holm tests match the result JSON. The recomputation validates stored arithmetic, not training replication or label validity.
- Step 4/5 runtime claims `cost_causal_h` and `cost_replay_h` are excluded from the demo as UNMEASURED until their JSONL values are reconciled with closure elapsed-time fields. The Step 4 `e2_balance` value is a retail-swaps-per-slot flow difference, not token-mix balance, and is excluded from the demo's token-mix claim.
- Mapper coverage is syntactic only and not a paper-readiness score. Step 1's `e0_dune` comparison is against Solana Public RPC, not a Dune query engine; revise the manuscript label before finalizing.
