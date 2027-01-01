# SolMEV: Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay

[![Target Venue](https://img.shields.io/badge/Target-IEEE%20TDSC-00629B.svg)](https://www.computer.org/csdl/journal/tq)
[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](requirements.txt)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![CPU-Only Reproducible](https://img.shields.io/badge/Artifact-CPU--Only%20Reproducible-brightgreen.svg)](#2-quick-start-kick-the-tires--15-seconds-cpu-only)

Official research artifact, CPU-reproducible source code, SHA-256 locked empirical evidence, and `IEEEtran` LaTeX manuscript for:

> **Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay**
>
> **Authors:** Tan-Vi Le, Minh-Trong Tra, and Tuan-Dung Tran (Corresponding Author: `dungtrt@uit.edu.vn`)
> **Affiliation:** University of Information Technology, Vietnam National University Ho Chi Minh City (UIT--VNUHCM)

---

## 1. Overview

**SolMEV** is an end-to-end, CPU-reproducible auditing framework for Solana sandwich MEV built on non-overlapping **64-slot cluster samples** (16 four-slot leader turns per cluster; 48 interior slots with $W = 8$ slot margins) streamed directly from the public Old Faithful CAR archive. Across **12,546 clusters** and **84.45 million decoded swaps** (epochs 741--1084), SolMEV unifies five modules:

1. **Sampling & Ingestion:** Stream 64-slot clusters via HTTP range requests, verify slot completeness and boundary isolation (Lemma 1), and decode ledger-only AMM swaps and token launches into partitioned Parquet tables.
2. **Verified Detection (RQ1):** Apply a frozen single-wallet strict sandwich rule (Algorithm 1) gated by 25-draw full-pool label and within-slot order permutation controls, cross-checked against span-stratified Jito bundles (exposing Simpson's paradox), archive RPC victim slippage limits, dual-annotator labeling, and late-epoch bot migration tracking (`60.74M` interior swaps).
3. **Wallet Recognition (RQ4):** Evaluate out-of-attack attacker-wallet recognition under 5-fold wallet-disjoint CV (`330` unseen attacker wallets, `2,314` pooled early clusters), comparing CPU `GBDT+context`, `GBDT+cl. ctx (40)`, listwise Newton GBDT, a 385-d neural Hybrid encoder, Ego Attention, a True 2-hop Cross-Wallet Bipartite GNN, strictly in-fold logit-space fusion, four-way strict fee matching (`hard+`), chronological temporal drift, `8.83M`-window PU triage (`1:2,947`), and zero-shot post-940 transfer (`8.27M` windows).
4. **Causal Impact Estimation (RQ2):** Execute a pre-registered leader-and-epoch FE Poisson design (+ optimistic noise-attenuation bounds, non-absorbing $\mathrm{DID}_M$ with joiner-outlier diagnostics, CS-DiD, Sun--Abraham IW, Rambachan--Roth FLCIs, 145-epoch Trillium vote history, and trade-size controls) for staggered Jito **BAM** adoption, 5-tier exogenous Binance CEX (`M_exo`) vs. on-chain mediator (`M2`) dose-response WLS for **SIMD-0525** (400 ms $\to$ 200 ms), and an event study for **Alpenglow** (epoch 1064).
5. **Counterfactual Replay (RQ3):** Reconstruct pre-slot CPMM/bonding-curve reserves and counterfactually replay **R0--R4** (random ordering, average-price FBA, FM-AMM marginal-price clearing, leader penalty, and MCP $k \in \{2, 4, 8\}$) under archive RPC slippage limits, net user welfare, causal multi-copy spam, local fee-market sweeps (`5k`--`5M` lamports/copy), arrival jitter, cross-slot front-running, and revert-cost sensitivity.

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

Run the three commands below from the repository root on any CPU workstation (no GPU or RPC access required):

```bash
# 1. Verify all 34 pre-frozen CODE.sha256 scripts, 55 pipeline/audit scripts,
#    20 manuscript digests (paper/SHA256SUMS.txt), and all 10 locked evidence manifests:
python3 scripts/verify_artifact.py

# 2. Regenerate Tables VI-XI and all v5/v5.3 robustness summaries directly from locked JSONs:
python3 scripts/reproduce_tables.py
# Optional: write Markdown summary
# python3 scripts/reproduce_tables.py --out-md research/solana/validation/evidence/v5-20261231/REPRODUCED_TABLES_V5.md

# 3. Re-render quantitative vector PDF figures (Figs. 3, 5, and 6):
python3 scripts/plot_paper_figures.py
```

**Expected output of `verify_artifact.py`:**
```text
OVERALL: ALL CHECKS PASSED (0 failures)
```

---

## 3. Mapping Paper Exhibits to Artifact Scripts & Locked Evidence

| Paper Exhibit | Description | Generating / Audit Script(s) (`research/solana/` or `scripts/`) | Locked Evidence |
|---|---|---|---|
| **Fig. 1 & Fig. 2** | SolMEV 5-module overview & RQ4 dual-backbone architecture | Vector PDFs in `paper/figures/Fig1.pdf`, `Fig2.pdf` | `paper/SHA256SUMS.txt` |
| **Table VI & Fig. 3** | RQ1 25-draw controls (`12,546` clusters), Jito `tx_span` paradox, bot migration | `validation/hpc_1_rq1_controls_full.py`, `validation/rq1_jito_txspan_audit_v5.py`, `causal/hpc_4_assump1_migration.py`, `scripts/plot_paper_figures.py` | `hpc-v2.1-20261227/hpc1_rq1_controls_full.json`, `v5-20261231/rq1_jito_txspan_audit_v5.json` |
| **Table VII & Fig. 4** | RQ2 BAM FE Poisson, $\rho$ bounds, $\mathrm{DID}_M$ & joiner audit, confirmatory slippage, 145-ep Trillium | `causal/rq2_confirm_analysis.py`, `causal/rq2_bam_v5_nonabsorbing_attenuation.py`, `validation/rq2_confirmatory_slippage_v5.py`, `validation/v53_closure_microaudits.py`, `plot_all_final_charts_20261219.py` | `rq2-prereg-20261213/`, `v3-20261228/`, `v5-20261231/` |
| **Table VII & Fig. 5** | RQ2 SIMD-0525 4-step cuts, exogenous Binance `M_exo` vs. `M2` ladder, 121-ep series & Alpenglow | `causal/hpc_3_simd_8k_steps.py`, `causal/rq2_simd_exogenous_v5.py`, `causal/rq2_simd_market_controls_v4.py`, `causal/export_simd_epoch_series.py`, `scripts/plot_paper_figures.py` | `hpc-v2.1-20261227/`, `v3-20261228/`, `v4-20261229/`, `v5-20261231/` |
| **Tables VIII–IX & Fig. 6** | RQ3 counterfactual replay (R0–R4, Avg-FBA vs. FM-AMM, `R4` shuf. welfare, revert-cost & jitter/cross-slot) | `replay/m6_replay_v3.py`, `replay/m6_replay_v4_fmamm_200ms.py`, `replay/m6_replay_v5_welfare_jitter_fees.py`, `validation/v53_closure_microaudits.py`, `scripts/plot_paper_figures.py` | `v3-20261228/`, `v4-20261229/`, `v5-20261231/` |
| **Tables X–XI** | RQ4 5-fold CV (`330` attackers), `GBDT+cl. ctx (40)`, True GNN, `hard+`, `8.83M` PU audit & post-940 transfer | `fingerprint/hpc_2_fast_split.py`, `fingerprint/rq4_part3_gnn_ranker_v4.py`, `fingerprint/rq4_v5_pu_hardplus_ctx_screen.py`, `fingerprint/rq4_post940_transfer_v5.py`, `validation/v53_closure_microaudits.py` | `hpc-v2.1-20261227/`, `v3-20261228/`, `v4-20261229/`, `v5-20261231/` |
| **Supplemental Tables S-I–S-IV** | Lemma 1 boundary audits, 39 Tier A ranges, 14-epoch multi-sig, 101-pt grid, 12M-CU write-lock, Holm checks | `validation/rq1_tier_a_p09_p10_audit.py`, `causal/rq2_simd_multisig_4steps_v3.py`, `replay/m6_replay_v3_grid_cu_audit.py`, `scripts/reproduce_tables.py` | `v3-20261228/`, `v4-20261229/`, `v5-20261231/` |

---

## 4. Key Verified Empirical Findings

| Research Question | Sample Scope | Main Verified Result |
|---|---|---|
| **RQ1: Detection & Migration** | `12,546` 64-slot clusters (`84.45M` full / `60.74M` interior swaps) | Early bands (epochs 741--919) pass 25-draw controls (**5.73×–5.79×**; **1,364** cases; **90.4%** slippage pressure vs. **11.0%** controls; blinded `tx_span=2` $\kappa = 0.902$). Span-stratified Jito checks expose Simpson's paradox (**65.45%** vs. **70.00%** at `tx_span=2`, MH OR **0.862**). Late bands (940--1084) fail order controls (**3.19×–3.97×**, **29.3%** noise) as delegated fee-payers surge **4.5×–6×** and multi-leg CPI reaches **28.69%**. |
| **RQ2: BAM (Pre-registered)** | `10,000` confirmatory clusters (`103,066` known-BAM turns) | FE Poisson yields **$-8.5\%$** ($p = 0.626$), widening to **$-12.1\%$** (CI $-51.1\%$ to $+43.8\%$) under optimistic noise debiasing ($\rho = 0.7074$), while sparse tight cases (**4.5%**, `20/33` = **60.6%** slippage vs. **10.0%** wide-span) limit residual power. Non-absorbing $\mathrm{DID}_M$ (`+2.95`, $p=0.031$) is driven by 4 positive joiner cells (**95.1%** numerator; trimming top 3/5/10 collapses to **`+0.90 / +0.16 / -0.13`**). High-uptime (`-14.2%`), trade-size (`-12.7%`), and 145-epoch Trillium (`-4.1%`) confirm null effect. |
| **RQ2: SIMD-0525 & Alpenglow** | `8,000` post-BAM clusters (epochs 964--1084) | Under strictly exogenous Binance SOL/USDT controls (`M_exo`), 50-ms SIMD-0525 cuts reduce failed-tx share by **$-6.57$ pp/step** (diminishing by 200 ms) and priority-fee share by **$-1.13$ pp/step** (Holm $p < 0.001$), whereas on-chain swap density (`M2`) causes mediator attenuation (`-3.91` / `-0.18` pp). Alpenglow (epoch 1064) pairs a **$+5.34$ to $+7.00$ pp** failure surge with a **$-5.51$ to $-6.91$ pp** launch-slot drop (Holm $p \le 0.010$). |
| **RQ3: Counterfactual Replay** | `1,265` Sc.B / `1,230` Sc.C rebuilt SOL cases | Causal multi-copy spam halves **R1** (76.2% $\to$ **38.4%**, `+39.1 / +1.7` SOL) and **R4 MCP $k=8$** (72.9% $\to$ **33.7%**, turning Sc.C net welfare negative at **`-9.2` SOL** shuf. / **`-17.2` SOL** det.). **FM-AMM marginal-price clearing** retains **92.0%–100.0%** and **`+164.5 / +160.1` SOL** net welfare (`+161.3 / +158.6` SOL even after `0.01 SOL/revert` cost sensitivity; **90.1%–94.9%** under cross-slot front-running and arrival jitter). |
| **RQ4: Wallet Recognition** | `2,314` early clusters (`8.83M` windows) + `2,000` post-940 clusters (`8.27M`) | CPU **`GBDT+context`** leads at **88.6%** W-hit@1 (`std`) and **77.7%** (`hard`, `0.571` AUPRC); `GBDT+cl. ctx (40)` retains **54.9%** under four-way `hard+` fee matching (`fee_only` drops to **25.6%**). `8.83M`-window PU triage reaches **0.952 AUROC** and **38.0%** top-0.01% precision (**30.0%** non-circular confirmed `otherbot`, $18.8\times$ bg; **99.3%** descriptive bot signatures). Zero-shot post-940 transfer preserves **90.1%** `otherbot` enrichment while brand-new tight wallets drift to **0.478 AUROC**. |

---

## 5. Repository Structure

```text
SolanaMEV/
├── README.md                                  # Artifact description & reproduction guide
├── LICENSE                                    # MIT License
├── CITATION.cff                               # Structured citation metadata
├── requirements.txt                           # Python 3.12 CPU-only dependencies
├── scripts/
│   ├── verify_artifact.py                     # Full SHA-256 & manifest verifier (55 scripts, 10 evidence dirs)
│   ├── reproduce_tables.py                    # Regenerates Tables VI–XI & v5/v5.3 audits from locked JSONs
│   └── plot_paper_figures.py                  # Renders Figs. 3, 5, and 6 vector PDFs
├── paper/                                     # Self-contained IEEE TDSC LaTeX source & compiled PDFs
│   ├── paper.tex                              # Main manuscript (18 pages, compsoc IEEEtran)
│   ├── paper.pdf                              # Pre-compiled 18-page main manuscript (v5.3.1, 0/0/0)
│   ├── supplemental.tex                       # Supplemental Material (5 pages, S.1–S.3)
│   ├── supplemental.pdf                       # Pre-compiled 5-page supplemental document (v5.3.1, 0/0/0)
│   ├── SHA256SUMS.txt                         # 20 frozen LaTeX, figure & PDF digests
│   ├── sections/                              # 01_intro.tex .. 08_conclusion.tex, bib.tex
│   └── figures/                               # Embedded-font vector PDFs (Figs. 1–6)
└── research/solana/                           # Core SolMEV codebase & locked evidence
    ├── pipeline/                              # CAR HTTP-range reader, decoders, BAM status
    ├── detection/                             # Swap extractor v2, frozen strict rule (Alg. 1)
    ├── causal/                                # FE Poisson, DID_M, CS-DiD, SA-IW, SIMD/M_exo/M2
    ├── replay/                                # Vault reconstruction, R0–R4, Avg-FBA, FM-AMM, welfare/jitter
    ├── fingerprint/                           # Wallet windows, GBDT+ctx, cl.ctx(40), Hybrid, Bipartite GNN, PU
    ├── validation/                            # RQ1 controls, slippage audits, v5.3 micro-audits & 10 evidence dirs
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
3. **RQ1 detection & migration:** Run `detection/m3_09_strict_round_trip.py`, `validation/hpc_1_rq1_controls_full.py`, `validation/rq1_jito_txspan_audit_v5.py`, `validation/rq1_tier_a_p09_p10_audit.py`, and `causal/hpc_4_assump1_migration.py`.
4. **RQ2 causal estimation:** Build turn panels (`causal/build_strict_turn_panel.py`, `pipeline/bam_status_for_leaders.py`) and run `causal/rq2_confirm_analysis.py`, `causal/rq2_bam_v5_nonabsorbing_attenuation.py`, `causal/rq2_historical_bam_audit.py`, `validation/rq2_confirmatory_slippage_v5.py`, `causal/hpc_3_simd_8k_steps.py`, and `causal/rq2_simd_exogenous_v5.py`.
5. **RQ3 counterfactual replay:** Reconstruct pre-slot vault reserves (`replay/m6_reconstruct_strict.py`) and run `replay/m6_replay_v3.py`, `replay/m6_replay_v4_fmamm_200ms.py`, and `replay/m6_replay_v5_welfare_jitter_fees.py`.
6. **RQ4 out-of-attack recognition:** Build wallet windows (`fingerprint/m5v2_build_windows.py`, `m5v2_seq_extract.py`, `m5v2_static_f.py`) and run `fingerprint/hpc_2_fast_split.py`, `fingerprint/rq4_part3_gnn_ranker_v4.py`, `fingerprint/rq4_v5_pu_hardplus_ctx_screen.py`, `fingerprint/rq4_post940_transfer_v5.py`, and `validation/v53_closure_microaudits.py`.

---

## 7. Data Availability, Ethics & Dual-Use Safeguards

- **Public On-Chain Data Only:** All analyses use strictly public Solana ledger data streamed from the [Old Faithful archive](https://old-faithful.net) and public finalized RPC endpoints. No private keys, personally identifiable information, or off-chain user identities are collected.
- **Reputational & Dual-Use Safeguards:** Public artifacts release only anonymized/aggregated statistical panels (never publishing heuristic matches or wallet scores as accusations of misconduct). The counterfactual replay engine operates strictly offline on historical vault snapshots with zero RPC transaction-submission or live mempool/leader-targeting logic.
- **Large Intermediates:** Raw Parquet/CAR intermediates (~102 GB) are excluded via `.gitignore` and can be deterministically re-streamed from the public archive using the locked cluster seeds.

---

## 8. Citation

```bibtex
@article{le2026solmev,
  author  = {Tan-Vi Le and Minh-Trong Tra and Tuan-Dung Tran},
  title   = {Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay},
  journal = {IEEE Transactions on Dependable and Secure Computing},
  year    = {2026},
  note    = {Submitted manuscript; artifact v5.3-tdsc}
}
```
