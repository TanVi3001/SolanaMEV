# SolMEV — Slot by Slot: Empirical and Causal Measurement of MEV on Solana

[![Target Venue](https://img.shields.io/badge/Target-IEEE%20TDSC-00629B.svg)](https://www.computer.org/csdl/journal/tq)
[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](requirements.txt)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![CPU-Only Reproducible](https://img.shields.io/badge/Reproducibility-CPU--Only-brightgreen.svg)](#reproduction-guide)

Official research artifact, source code, locked empirical evidence, and `IEEEtran` LaTeX manuscript for:

> **Slot by Slot: Empirical and Causal Measurement of MEV on Solana Across BAM, 200 ms Slots, and Alpenglow, With Counterfactual Replay of Mitigations**
>
> **Authors:** Tan-Vi Le and Tuan-Dung Tran (Corresponding Author: `dungtrt@uit.edu.vn`)
> **Affiliation:** University of Information Technology, Vietnam National University Ho Chi Minh City (UIT, VNU-HCM)

---

## Overview

**SolMEV** is an end-to-end, CPU-only framework for auditing maximal extractable value (MEV) on Solana using non-overlapping **64-slot cluster samples** (16 complete four-slot leader turns per cluster) streamed directly from the Old Faithful CAR archive without requiring full-ledger storage or GPU accelerators.

Across **12,546 clusters** and **60.50 million decoded swaps** (epochs 741–1084), SolMEV integrates five pipeline stages:

1. **Sample & Ingest:** Stream 64-slot clusters via HTTP range requests, run slot-completeness QC, and extract AMM swaps and token launches into partitioned Parquet files.
2. **Detect (RQ1):** Apply a frozen single-wallet strict sandwich rule (`m3-09-strict-v1.0.0`, Algorithm 1) gated by label- and order-permutation chance controls, cross-checked against Jito bundles, archive RPC victim slippage limits, and dual-annotator review.
3. **Recognize (RQ4):** Train five-fold wallet-disjoint out-of-attack recognition models (385-d Hybrid sequence + pool + statistics architecture, GBDT + context, and global z-score ensemble) on attack-free wallet windows.
4. **Estimate (RQ2):** Run a pre-registered leader-and-epoch fixed-effects Poisson design for staggered Jito **BAM** adoption, dose-response WLS for **SIMD-0525** (400 ms → 200 ms in four 50 ms steps), and a descriptive event study for **Alpenglow** (Votor, epoch 1064).
5. **Replay (RQ3):** Reconstruct pre-slot vault reserves and counterfactually replay ordering defenses (**R0–R4**: random order, frequent batch auctions, leader penalty, and multiple concurrent proposers) under real on-chain slippage limits and multi-copy spam attackers.

---

## Key Verified Results

All numbers below are locked in [`research/solana/validation/evidence/LOCKED_RESULTS_V2_20261227.md`](research/solana/validation/evidence/LOCKED_RESULTS_V2_20261227.md) (with frozen v1 baseline preserved in [`LOCKED_RESULTS_ALL_RQS_20261219.md`](research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md)) and match Tables V–XI of [`paper/`](paper/) verbatim.

| Research Question | Sample Scope | Main Verified Finding | Evidence |
|---|---|---|---|
| **RQ1: Detection & Chance Controls** | 12,546 64-slot clusters (epochs 741–1084; 2,000 early clusters = 13.08M swaps) | Under 25-draw full-pool label and true within-slot order permutation across all 12,546 clusters (`hpc_1_rq1_controls_full.py`), **1,364** early strict-rule cases pass at **5.73×** (741–779) and **5.79×** (780–919); **781/1,364** share one Jito bundle vs. **0/383** distant cases; exploratory dual-rater $\kappa = 0.71$. All four confirmatory bands (940–1084) fail the order gate (**3.19×–3.97×**), coinciding with a **4.5×–6×** surge in separate fee-payer swaps and Liu-style signer-changing brackets across 60.74M interior swaps (`hpc_4_assump1_migration.py`). | `hpc-v2.1-20261227/hpc1_rq1_controls_full.json`, `hpc4_assump1_migration.json` |
| **RQ2: BAM (Pre-registered)** | 10,000 confirmatory clusters (epochs 940–1084; 50.93M interior / 43.97M known-BAM swaps) | FE Poisson strict-rule case rate change: **$-8.5\%$** (95% CI: $-36.1\%$ to $+31.0\%$, $p = 0.626$), ruling out reductions exceeding **36.1%** (tightened to **$-4.1\%$**, $p = 0.803$, at **99.2%** coverage after recovering 105/111 unknown-BAM cases via 145-epoch Trillium snapshots). Stake-quintile placebo median **$-1.4\%$**; CS-DiD ATT **$-0.22 / 10^5$** ($p = 0.587$) and Sun–Abraham IW **$-0.31 / 10^5$** ($p = 0.452$) with Rambachan–Roth bounds straddling zero. | `rq2-prereg-20261213/`, `wave2-v2-20261227/`, `hpc-v2.1-20261227/rq2_historical_bam_audit.json` |
| **RQ2: SIMD-0525 (50 ms steps)** | 8,000 post-BAM clusters (epochs 964–1084) | Each 50 ms slot-time cut lowers priority-fee share by **$-0.92$ pp** (Holm $p = 0.003$; multi-sig bias bounded to $+1.06$ pp on 3,157 raw blocks) and failed-transaction share by **$-7.01$ pp** (Holm $p < 0.001$), both outside shifted-step placebo bounds; separate 4-step indicators (`hpc_3_simd_8k_steps.py`) confirm drops across multiple transitions (Wald $p \le 0.0014$). | `rq-supplement-20261215/`, `wave2-v2-20261227/`, `hpc-v2.1-20261227/hpc3_simd_8k_steps.json` |
| **RQ2: Alpenglow (Descriptive)** | Epoch 1064 activation (21 Oct. 2026) | Same-slot and 1-second token-launch purchases drop by **$-6.91$ pp** (Holm $p = 0.001$) and **$-5.80$ pp** (Holm $p = 0.039$). | `rq-supplement-20261215/` |
| **RQ3: Counterfactual Replay (v2 unified)** | 1,265 rebuilt SOL cases (95.0% of 1,364; 371 attackers; R0 static 158.91 SOL, adaptive 173.03 SOL) | Under counterfactual loss $d_{\mathrm{in}}(1 - q_1/q_0)$ and real slippage limits (84.8% RPC-decoded), **R1** (random) and **R4** (MCP, $k=8$) cut single-copy adaptive losses by **82.7%** and **88.5%** (raising ordinary-swap failure from **2.06%** to **6.55%–9.89%**), yet causal multi-copy spam erodes both to **32.0%** and **31.3%**. Full-slot 400 ms **R2 (FBA)** retains **38.7%** reduction. | `rq3-v2-20261227/rq3_replay_v2_results.json` |
| **RQ4: Wallet Recognition** | 2,314 pooled early clusters (330 unseen attacker wallets; strict 5-fold nested wallet-disjoint CV) | **GBDT + context + Hybrid (z-raw)** ranks **89.4%** of unseen attacker wallets first among 20 activity-matched wallets (`std`, **76.0%** set-level, **0.740** raw AUPRC vs. **0.048** chance; paired 330-wallet $p \le 0.028$ over `gbdt_ctx`). Under up to 20 fee-matched controls (`hard`, chance **7.4%** / **0.056** AUPRC), **GBDT + context** leads W-hit@1 (**77.7%**, **0.571** raw AUPRC) while **GBDT + context + Hybrid** leads S-hit@1 (**61.1%**), mean rank (**2.28**), and same-scale within-set softmax AUPRC (**0.685** vs. 0.649, $p < 0.001$). Outperforms external Zheng et al. RF/GBDT and SandWatch GNN baselines. | `hpc-v2.1-20261227/hpc2_rq4_2314_full.json`, `rq4_samescale_wallet_ci_audit.json` |

---

## Repository Structure

```text
SolanaMEV/
├── README.md                                  # This document
├── LICENSE                                    # MIT License
├── CITATION.cff                               # GitHub citation metadata
├── requirements.txt                           # Python 3.12 CPU-only dependencies
├── scripts/
│   └── verify_artifact.py                     # 1-command SHA-256 & artifact verifier
├── paper/                                     # Complete 12-page IEEE TDSC LaTeX source
│   ├── README.md                              # Build instructions for paper.pdf
│   ├── paper.tex                              # Root IEEEtran manuscript
│   ├── smev-macros.tex                        # Shared LaTeX macros
│   ├── SHA256SUMS.txt                         # Frozen manuscript file digests
│   ├── sections/                              # 01_intro.tex .. 09_appendix.tex, bib.tex
│   └── figures/                               # Vector PDFs: Fig1.pdf, Fig2.pdf, fig3_rq2_bam.pdf
└── research/solana/                           # Core SolMEV codebase & locked evidence
    ├── pipeline/                              # CAR HTTP-range reader, QC, BAM leader status
    ├── detection/                             # Swap extractor v2, frozen strict rule (Alg. 1)
    ├── causal/                                # Pre-registered FE Poisson, WLS, placebos
    ├── replay/                                # Vault reconstruction, R0–R4, real limits, spam
    ├── fingerprint/                           # Out-of-attack wallet windows, Hybrid & GBDT models
    ├── environment/                           # Apptainer recipe, pyproject.toml, uv.lock
    ├── plot_all_final_charts_20261219.py      # Reproduces Fig. 3 from locked JSON outputs
    └── validation/evidence/                   # Locked results, CODE.sha256, job artifacts
        ├── LOCKED_RESULTS_V2_20261227.md      # Master verified v2.1.3-tdsc result table
        ├── LOCKED_RESULTS_ALL_RQS_20261219.md # Frozen pre-review v1 baseline summary
        ├── rq2-prereg-20261213/CODE.sha256    # 8 frozen RQ2 scripts (SHA-256 locked)
        ├── rq-supplement-20261215/CODE.sha256 # 26 frozen supplementary scripts (SHA-256 locked)
        ├── early-sample-20261215/             # Locked RQ1/RQ3/RQ4 outputs + SHA256SUMS
        ├── rq3-v2-20261227/                   # Unified RQ3 counterfactual replay + sensitivity
        ├── wave2-v2-20261227/                 # Post-review RQ1/RQ2 causal & multisig audits
        ├── wave3-v2-20261227/                 # Exploratory RQ4 nested CV & baseline audit
        ├── hpc-v2.1-20261227/                 # Full-scale HPC v2.1.3 audits + DEVIATIONS_V2.md
        └── m5-gpu-bench-20261218/             # Optional NVIDIA H200 MIG 1g.18gb benchmark
```

---

## Quick Verification

Verify all frozen code hashes (`8/8` + `26/26`), Appendix B scripts (`29/29`), manuscript digests (`15/15`), and all locked evidence manifests in one command:

```bash
python scripts/verify_artifact.py
```

---

## Reproduction Guide

Every table and figure in the manuscript can be reproduced on a single workstation with **8 CPU cores**, **32 GB RAM**, and **200 GB free disk space** using Python 3.12 (`pip install -r requirements.txt`). This 6-step workflow mirrors **Appendix B** of the paper:

1. **Manifest verification:** Run `python scripts/verify_artifact.py` to verify all frozen script digests in `CODE.sha256` and load the three non-overlapping 64-slot cluster manifests (546 exploratory, 2,000 early extension, and 10,000 pre-registered confirmatory clusters, seed `20261214`).
2. **Ingestion and decoding:** Stream sampled clusters from the Old Faithful CAR archive (`research/solana/pipeline/run_pilot.py`, `car_reader.py`), run slot-completeness QC, and write partitioned Parquet files (`research/solana/detection/swap_extractor_v2.py`).
3. **RQ1 detection and external checks:** Run the frozen strict rule (`research/solana/detection/m3_09_strict_round_trip.py`) and label-/order-permutation controls (`research/solana/validation/evaluate_strict_rule.py`; 20 draws exploratory, 5 draws extension/confirmatory), followed by Jito bundle matching and archive RPC slippage-limit queries.
4. **RQ2 confirmatory analysis:** Build the four-slot leader-turn panel (`research/solana/causal/build_strict_turn_panel.py`, `research/solana/pipeline/bam_status_for_leaders.py`) and run the pre-registered FE Poisson regression (`research/solana/causal/rq2_confirm_analysis.py`; 999 leader bootstraps, 999 placebos, 4-lead pre-trend test), BAM secondary checks, and SIMD-0525/Alpenglow WLS models.
5. **RQ3 counterfactual replay:** Reconstruct pre-slot vault reserves (`research/solana/replay/m6_reconstruct_strict.py`) and replay R0–R4 (`research/solana/replay/m6_strict_r0_r4.py`; 100 random permutations/slot for R1) with real slippage limits and multi-copy spam ablations.
6. **RQ4 wallet recognition (and optional GPU check):** Build out-of-attack wallet windows (`research/solana/fingerprint/m5v2_build_windows.py`, `m5v2_seq_extract.py`, `m5v2_static_f.py`, seed `20261214`, $K=20$) and run five-fold wallet-disjoint training (`research/solana/fingerprint/m5v2_dual_train.py`, 5 seeds/fold on CPU). On the 546-cluster subset, an optional NVIDIA H200 MIG `1g.18gb` slice finishes in **1.11 GPU-h** vs. **2.93 CPU-h** (**2.65×** speedup, `< 3 GiB` VRAM, `2.13 GiB` peak host RAM) with identical tree scores and overlapping 95% neural CIs.

---

## Data Availability & Ethics

- **Public Ledger Source:** All measurements rely exclusively on public Solana ledger data streamed from the [Old Faithful archive](https://old-faithful.net) and public finalized RPC endpoints. No private keys, personally identifiable information, or off-chain user identities are collected or stored.
- **Large Derived Datasets:** Raw Parquet/CAR intermediates (~102 GB for confirmatory clusters) are excluded from Git via `.gitignore` and archived separately; all locked summary JSONs, manifests, and SHA-256 checksums required to verify every table and figure in the paper are committed in this repository.

---

## Citation

```bibtex
@article{le2026solmev,
  author  = {Tan-Vi Le and Tuan-Dung Tran},
  title   = {Slot by Slot: Empirical and Causal Measurement of {MEV} on {Solana} Across {BAM}, 200~ms Slots, and {Alpenglow}, With Counterfactual Replay of Mitigations},
  journal = {IEEE Transactions on Dependable and Secure Computing},
  year    = {2026},
  note    = {Submitted manuscript; artifact v2.1.3-tdsc}
}
```
