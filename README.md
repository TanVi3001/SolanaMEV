# SolMEV: Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay

[![Target Venue](https://img.shields.io/badge/Target-IEEE%20TDSC-00629B.svg)](https://www.computer.org/csdl/journal/tq)
[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](requirements.txt)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![CPU-Only Reproducible](https://img.shields.io/badge/Artifact-CPU--Only%20Reproducible-brightgreen.svg)](#quick-start-kick-the-tires)

Official research artifact, reproducible source code, SHA-256 locked empirical evidence, and `IEEEtran` LaTeX manuscript for:

> **Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay**
>
> **Authors:** Tan-Vi Le and Tuan-Dung Tran (Corresponding Author: `dungtrt@uit.edu.vn`)
> **Affiliation:** University of Information Technology, Vietnam National University Ho Chi Minh City (UIT, VNU-HCM)

---

## 1. Overview

**SolMEV** is an end-to-end, CPU-only auditing framework for Solana sandwich MEV built on non-overlapping **64-slot cluster samples** (16 complete four-slot leader turns per cluster; 48 interior slots with $W=8$ slot margins) streamed directly from the public Old Faithful CAR archive. Across **12,546 clusters** and **60.50 million decoded analysis swaps** (epochs 741–1084), SolMEV integrates five modules:

1. **Sampling & Ingestion:** Stream 64-slot clusters via HTTP range requests, verify slot completeness, and decode ledger-only AMM swaps and token launches into partitioned Parquet tables.
2. **Verified Detection (RQ1):** Apply a frozen single-wallet strict sandwich rule (Algorithm 1) gated by 25-draw full-pool label and within-slot order permutation controls, cross-checked against Jito bundles, archive RPC victim slippage limits, dual-annotator labeling, and late-epoch bot migration tracking (60.74M interior swaps).
3. **Wallet Recognition (RQ4):** Evaluate out-of-attack attacker-wallet recognition under 5-fold wallet-disjoint CV (330 unseen attacker wallets), comparing CPU `GBDT+context`, listwise Newton GBDT, a 385-d neural Hybrid encoder, Ego Attention, a True 2-hop Cross-Wallet Bipartite GNN, strictly in-fold logit-space fusion, chronological temporal drift, and full-cluster base-rate triage (1:2,947).
4. **Causal Impact Estimation (RQ2):** Execute a pre-registered leader-and-epoch FE Poisson design (+ CS-DiD, saturated Sun–Abraham IW, Rambachan–Roth FLCIs, 145-epoch Trillium vote history, trade-size & signer/split controls) for staggered Jito **BAM** adoption, 4-step dose-response WLS with market-regime controls for **SIMD-0525** (400 ms → 200 ms), and an event study for **Alpenglow** (epoch 1064).
5. **Counterfactual Replay (RQ3):** Reconstruct pre-slot CPMM/bonding reserves and counterfactually replay **R0–R4** (random ordering, average-price FBA, FM-AMM marginal-price clearing, leader penalty, and MCP $k \in \{2,4,8\}$) under real RPC slippage limits, causal multi-copy spam, and 200-ms sub-slot coupling.

---

## 2. Quick Start ("Kick the Tires" — < 15 seconds, CPU-only)

### Environment Setup

```bash
git clone https://github.com/TanVi3001/SolanaMEV.git
cd SolanaMEV
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Three-Command End-to-End Verification

```bash
# 1. Verify all 34 pre-frozen CODE.sha256 scripts, 46 pipeline scripts,
#    17 manuscript digests, and all 9 locked evidence SHA256SUMS manifests:
python3 scripts/verify_artifact.py

# 2. Regenerate Tables VI–XI and robustness summaries directly from locked JSONs:
python3 scripts/reproduce_tables.py

# 3. Re-render quantitative vector PDF figures (Figs. 3, 5, and 6):
python3 scripts/plot_paper_figures.py
```

Expected output of `verify_artifact.py`: `OVERALL: ALL CHECKS PASSED (0 failures)`.

---

## 3. Mapping Paper Exhibits to Artifact Scripts & Locked Evidence

| Paper Exhibit | Description | Generating / Audit Script(s) (`research/solana/` or `scripts/`) | Locked Evidence |
|---|---|---|---|
| **Fig. 1 & Fig. 2** | SolMEV 5-module overview & RQ4 dual-backbone architecture | Vector PDFs in `paper/figures/Fig1.pdf`, `Fig2.pdf` | `paper/SHA256SUMS.txt` |
| **Table VI & Fig. 3** | RQ1 chance-controlled detection (12,546 clusters) & bot migration (60.74M swaps) | `validation/hpc_1_rq1_controls_full.py`, `causal/hpc_4_assump1_migration.py`, `scripts/plot_paper_figures.py` | `hpc-v2.1-20261227/hpc1_rq1_controls_full.json`, `hpc4_assump1_migration.json` |
| **Table VII & Fig. 4** | RQ2 BAM FE Poisson, CS-DiD, Sun–Abraham IW, Rambachan–Roth, 145-epoch Trillium | `causal/rq2_confirm_analysis.py`, `causal/rq2_historical_bam_audit.py`, `causal/rq2_bam_migration_tradesize_v4.py`, `plot_all_final_charts_20261219.py` | `rq2-prereg-20261213/`, `v3-20261228/`, `v4-20261229/` |
| **Table VII & Fig. 5** | RQ2 SIMD-0525 4-step cuts, M1/M2 market controls, 121-epoch series & Alpenglow | `causal/hpc_3_simd_8k_steps.py`, `causal/rq2_simd_market_controls_v4.py`, `causal/export_simd_epoch_series.py`, `scripts/plot_paper_figures.py` | `hpc-v2.1-20261227/hpc3_simd_8k_steps.json`, `v3-20261228/simd_epoch_series_v3.json`, `v4-20261229/rq2_simd_market_controls_v4.json` |
| **Tables VIII–IX & Fig. 6** | RQ3 parity-fixed replay (R0–R4, Avg-FBA vs. FM-AMM, 200-ms sub-slots, causal spam) | `replay/m6_replay_v3.py`, `replay/m6_replay_v4_fmamm_200ms.py`, `scripts/plot_paper_figures.py` | `v3-20261228/rq3_replay_v3_results.json`, `v4-20261229/rq3_fmamm_200ms_faildecomp_v4.json` |
| **Tables X–XI** | RQ4 5-fold wallet-disjoint CV (330 attackers), True GNN, Listwise GBDT, Logit Fusion, Drift & 1:2,947 Triage | `fingerprint/hpc_2_fast_split.py`, `fingerprint/rq4_part3_gnn_ranker_v4.py`, `fingerprint/rq4_part3_temporal_baserate_v4.py`, `fingerprint/rq4_otherbot_leakfree_v3.py` | `hpc-v2.1-20261227/hpc2_rq4_2314_full.json`, `v3-20261228/`, `v4-20261229/` |
| **Supplemental Tables S-I–S-IV** | Lemma 1 boundary audits, 39 Tier A ranges, 14-epoch multi-sig, 101-pt grid, 12M-CU write-lock, Holm checks | `validation/rq1_tier_a_p09_p10_audit.py`, `causal/rq2_simd_multisig_4steps_v3.py`, `replay/m6_replay_v3_grid_cu_audit.py`, `scripts/reproduce_tables.py` | `v3-20261228/`, `v4-20261229/` |

---

## 4. Key Verified Empirical Findings

| Research Question | Sample Scope | Main Verified Result |
|---|---|---|
| **RQ1: Detection & Migration** | 12,546 64-slot clusters (60.50M analysis / 60.74M interior swaps) | Early bands (epochs 741–919) pass 25-draw full-pool label & within-slot order gates (**5.73×–5.79×**; **1,364** cases; **57.3%** single Jito bundle vs. **31.7%** short-span controls, Fisher $p < 10^{-9}$; blinded `tx_span=2` $\kappa = 0.902$). All four late bands (940–1084) fail the order gate (**3.19×–3.97×**) as separate fee-payers surge **4.5×–6×** and signer-changing brackets rise from `0.00` to `0.87/10^5`. |
| **RQ2: BAM (Pre-registered)** | 10,000 confirmatory clusters (103,066 known-BAM turns) | FE Poisson strict-rule rate change **$-8.5\%$** (95% CI $-36.1\%$ to $+31.0\%$, $p = 0.626$), tightened to **$-4.1\%$** ($-30.9\%$ to $+33.2\%$, $p = 0.803$) at **99.2%** coverage via 145-epoch Trillium vote history; consistent across trade-size controls (**$-12.7\%$**, $p = 0.463$), late-epoch signer/split patterns (**$+13.9\%$**, $p = 0.170$), CS-DiD, Sun–Abraham IW, and Rambachan–Roth FLCIs. |
| **RQ2: SIMD-0525 & Alpenglow** | 8,000 post-BAM clusters (epochs 964–1084) | Failed-tx share drops **$-3.91$ pp / 50 ms** under five market-regime controls (Holm $p < 0.001$; uniform across 4 steps, Wald $p = 0.926$), whereas baseline priority-fee drop ($-0.92$ pp) attenuates to null (**$-0.18$ pp**, $p = 0.536$). Alpenglow (epoch 1064) coincides with **$-5.53$ pp** same-slot launch drop under M2 controls (Holm $p = 0.0076$). |
| **RQ3: Counterfactual Replay** | 1,265 rebuilt SOL cases (Scenario B; 1,230 explicit-limit Scenario C) | Causal multi-copy spam erodes **R1** (76.2% → **38.4%**) and **R4 MCP $k=8$** (72.9% → **33.7%**; **27.8%–28.6%** under 200-ms sub-slots). Average-price 400-ms FBA is spam-invariant at **38.9%** (rising to **99.96%** with 50% external exit arbitrage), while **FM-AMM marginal-price clearing** reaches **92.0%–100.0%** with zero attacker-induced ordinary-swap failures. |
| **RQ4: Wallet Recognition** | 2,314 pooled clusters (8.83M windows, 330 unseen attackers) | CPU **`GBDT+context`** delivers **88.6%** W-hit@1 (`std`) and **77.7%** W-hit@1 (`hard`, 0.571 raw / 0.717 softmax AUPRC); strictly in-fold logit fusion with `Hybrid` reaches **89.2%** W-hit@1 / **76.1%** S-hit@1 (`std`) and **61.0%** S-hit@1 (`hard`), outperforming Zheng et al. trees, Ego Attention, True 2-hop Bipartite GNN, and Listwise GBDT. Full-cluster 1:2,947 screening reaches **0.952 AUROC** and **37.9%** Top-0.01% precision ($1{,}118\times$ lift). |

---

## 5. Repository Structure

```text
SolanaMEV/
├── README.md                                  # Artifact description & reproduction guide
├── LICENSE                                    # MIT License
├── CITATION.cff                               # Structured citation metadata
├── requirements.txt                           # Python 3.12 CPU-only dependencies
├── scripts/
│   ├── verify_artifact.py                     # Full SHA-256 & manifest verifier
│   ├── reproduce_tables.py                    # Regenerates Tables VI–XI & audits from JSONs
│   └── plot_paper_figures.py                  # Renders Figs. 3, 5, and 6 vector PDFs
├── paper/                                     # Self-contained IEEE TDSC LaTeX source & PDFs
│   ├── paper.tex                              # Main manuscript (18 pages, compsoc IEEEtran)
│   ├── supplemental.tex                       # Supplemental Material (5 pages, S.1–S.3)
│   ├── Auditing_Solana_Sandwich_Attacks_v3.1.1_tdsc.pdf
│   ├── Supplemental_Material_v3.1.0_p22_tdsc.pdf
│   ├── SHA256SUMS.txt                         # 17 frozen LaTeX & figure digests
│   ├── sections/                              # 01_intro.tex .. 08_conclusion.tex, bib.tex
│   └── figures/                               # Embedded-font vector PDFs (Figs. 1–6)
└── research/solana/                           # Core SolMEV codebase & locked evidence
    ├── pipeline/                              # CAR HTTP-range reader, decoders, BAM status
    ├── detection/                             # Swap extractor v2, frozen strict rule (Alg. 1)
    ├── causal/                                # Pre-registered FE Poisson, CS-DiD, SA-IW, SIMD/M2
    ├── replay/                                # Vault reconstruction, R0–R4, Avg-FBA & FM-AMM
    ├── fingerprint/                           # Wallet windows, GBDT+ctx, Hybrid, Bipartite GNN
    ├── validation/                            # RQ1 controls & 10 locked evidence directories
    ├── jobs/                                  # Deterministic cluster samplers & v3 runners
    ├── programs/registry.json                 # SPL DEX program registry
    ├── environment/                           # Apptainer recipe (solmev.def), pyproject.toml, uv.lock
    └── plot_all_final_charts_20261219.py      # Reproduces Fig. 4 (BAM event study)
```

---

## 6. Full End-to-End Reproduction (From Public Ledger Archive)

Re-running the entire pipeline from raw Old Faithful CAR archives requires **8 CPU cores**, **32 GB RAM**, and **200 GB free disk space** (Python 3.12; an optional Apptainer container definition is provided in `research/solana/environment/solmev.def`). Full step-by-step script mapping and hyperparameters are documented in **Supplemental Material Section S.2** (`paper/supplemental.tex`):

1. **Pre-flight verification:** `python3 scripts/verify_artifact.py` verifies all 34 pre-frozen digests in `rq2-prereg-20261213/CODE.sha256` and `rq-supplement-20261215/CODE.sha256`.
2. **Cluster sampling & ingestion:** Generate non-overlapping 64-slot cluster manifests (`jobs/build_early_plan.py`, `jobs/build_rq2_confirm_plan.py`, seed `20261214`) and stream clusters from Old Faithful (`pipeline/run_pilot.py`, `pipeline/car_reader.py`, `detection/swap_extractor_v2.py`).
3. **RQ1 detection & migration:** Run `detection/m3_09_strict_round_trip.py`, `validation/hpc_1_rq1_controls_full.py`, `validation/rq1_tier_a_p09_p10_audit.py`, and `causal/hpc_4_assump1_migration.py`.
4. **RQ2 causal estimation:** Build turn panels (`causal/build_strict_turn_panel.py`, `pipeline/bam_status_for_leaders.py`) and run `causal/rq2_confirm_analysis.py`, `causal/rq2_historical_bam_audit.py`, `causal/rq2_bam_migration_tradesize_v4.py`, `causal/hpc_3_simd_8k_steps.py`, and `causal/rq2_simd_market_controls_v4.py`.
5. **RQ3 counterfactual replay:** Reconstruct pre-slot vault reserves (`replay/m6_reconstruct_strict.py`) and run `replay/m6_replay_v3.py` and `replay/m6_replay_v4_fmamm_200ms.py`.
6. **RQ4 out-of-attack recognition:** Build wallet windows (`fingerprint/m5v2_build_windows.py`, `m5v2_seq_extract.py`, `m5v2_static_f.py`) and run `fingerprint/hpc_2_fast_split.py`, `fingerprint/rq4_part3_gnn_ranker_v4.py`, and `fingerprint/rq4_part3_temporal_baserate_v4.py`.

---

## 7. Data Availability & Ethics

- **Public On-Chain Data Only:** All analyses use strictly public Solana ledger data streamed from the [Old Faithful archive](https://old-faithful.net) and public finalized RPC endpoints. No private keys, personally identifiable information, or off-chain user identities are collected.
- **Large Intermediates:** Raw Parquet/CAR intermediates (~102 GB) are excluded via `.gitignore` and can be deterministically re-streamed from the public archive using the locked cluster seeds.

---

## 8. Citation

```bibtex
@article{le2026solmev,
  author  = {Tan-Vi Le and Tuan-Dung Tran},
  title   = {Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay},
  journal = {IEEE Transactions on Dependable and Secure Computing},
  year    = {2026},
  note    = {Submitted manuscript; artifact v3.1.1-tdsc}
}
```
