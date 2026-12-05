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
- **M5 Multi-Seed Evaluation (`5` seeds):** `[42, 137, 256, 512, 1024]` (defined in `m5_02_to_05_eval_harness.py`)
- **M6 Counterfactual Replay (`R1` 100 permutations/slot, `R4` MCP):** `20261127`
