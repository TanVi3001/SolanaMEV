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

### Single-Pass Workstation Reproduction & Verification

Run the commands below from the repository root on any CPU workstation (verified end-to-end in **38.2 s**, **114.5 MiB peak RSS** on an 8-physical-core Intel i5-12450HX with 11.71 GiB RAM; no GPU or RPC access required):

```bash
# 1. Verify all 34 pre-frozen CODE.sha256 scripts, 80 pipeline/audit/fixture/sampling artifacts,
#    19 manuscript digests (paper/SHA256SUMS.txt), and all 11 locked evidence manifests:
python3 scripts/verify_artifact.py

# 2. Reproduce both 10,000-cluster confirmatory & 2,000-cluster early sampling frames bit-for-bit:
python3 research/solana/jobs/build_rq2_confirm_plan.py
python3 research/solana/jobs/build_early_plan.py

# 3. Run the end-to-end de-identified mini-fixture check (reproducing one check per RQ: RQ1, RQ2, RQ3, RQ4):
python3 scripts/reproduce_fixture.py

# 4. Regenerate Tables 6-11 and all v5/v6 robustness summaries directly from locked JSONs:
python3 scripts/reproduce_tables.py

# 5. Re-render quantitative vector PDF figures (Figs. 3, 4, 5, and 6):
python3 scripts/plot_paper_figures.py

# (Optional) Run all stages above plus full 1,265-case RQ3 out-of-sample policy replay in one timed benchmark:
python3 scripts/benchmark_workstation_repro.py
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
| **Table 6 & Fig. 3** | RQ1 25-draw controls (`12,546` clusters), same-pool blinded `N=80` audit, `946–990` Liu/Heimbach comparator (`N=30` disagreements), Jito `tx_span` MH OR/RD | `validation/hpc_1_rq1_controls_full.py`, `validation/rq1_v6_jito_and_boundary_ci.py`, `validation/rq1_v6_build_samepool_blind80.py`, `validation/rq1_v6_compare_liu_heimbach_946_990.py`, `scripts/plot_paper_figures.py` | `hpc-v2.1-20261227/`, `v5-20261231/`, `v6-20270101/samepool_blind_80_*.json`, `v6-20270101/rq1_v6_*.json` |
| **Table 7 & Fig. 4** | RQ2 BAM telemetry-clean 145-ep Trillium/PDA FE Poisson (per-swap & per-turn), unified $\mathrm{DID}_M$, CS-DiD, RR FLCIs, BAM-stratified $b_0/b_1$ & 3D boot, contemporary post-940 slippage (`379/379` unique RPC txs) | `causal/rq2_v6_bam_audit.py`, `causal/rq2_v6_bam_stratified_b0_b1.py`, `validation/rq2_v6_slippage_coverage_and_controls.py`, `scripts/plot_paper_figures.py` | `rq2-prereg-20261213/`, `v5-20261231/`, `v6-20270101/rq2_v6_bam_*.json`, `v6-20270101/rq2_v6_slippage_*.json` |
| **Table 7 & Fig. 5** | RQ2 SIMD-0525 4-step cuts, exogenous Binance `M_exo` & zero-overlap `M_exo_lag1`, trend ladder & Alpenglow | `causal/rq2_v6_simd_sensitivity.py`, `causal/rq2_simd_exogenous_v5.py`, `causal/hpc_3_simd_8k_steps.py`, `scripts/plot_paper_figures.py` | `hpc-v2.1-20261227/`, `v5-20261231/`, `v6-20270101/rq2_v6_simd_sensitivity.json` |
| **Tables 8–9 & Fig. 6** | RQ3 unified single-run replay (R0–R4, Avg-FBA vs. FM-AMM, common-baseline user gain, jitter/cross-slot & out-of-sample policy) | `replay/m6_replay_v6_unified_welfare.py`, `replay/m6_replay_v6_stress_common_baseline.py`, `replay/m6_replay_v6_outofsample_policy.py`, `scripts/plot_paper_figures.py` | `v3-20261228/`, `v5-20261231/`, `v6-20270101/rq3_v6_*.json` |
| **Tables 10–11** | RQ4 5-fold CV (`330` attackers), strict ties-as-misses `hard+` (`ln1p` & `log10`), PU budgets & rolling cutoffs | `fingerprint/rq4_v6_hardplus_pu_rolling_audit.py`, `fingerprint/hpc_2_fast_split.py`, `fingerprint/rq4_v5_pu_hardplus_ctx_screen.py` | `hpc-v2.1-20261227/`, `v4-20261229/`, `v5-20261231/`, `v6-20270101/rq4_v6_hardplus_pu_rolling.json` |
| **Supplemental Tables S-I–S-IV & Table 5** | Lemma 1 boundary audits, 39 Tier A ranges, 14-epoch multi-sig, 101-pt grid, 12M-CU write-lock, workstation benchmark | `validation/rq1_tier_a_p09_p10_audit.py`, `causal/rq2_simd_multisig_4steps_v3.py`, `replay/m6_replay_v3_grid_cu_audit.py`, `scripts/benchmark_workstation_repro.py`, `scripts/reproduce_tables.py` | `v3-20261228/`, `v4-20261229/`, `v5-20261231/`, `v6-20270101/workstation_repro_bench_v6.json` |

---

## 4. Key Verified Empirical Findings (v6.1)

| Research Question | Sample Scope | Main Verified Result |
|---|---|---|
| **RQ1: Detection, Blind-80 & Comparators** | `12,546` 64-slot clusters (`84.45M` swaps) + `3,284` overlap (`946–990`) | Early bands (741–919) pass 25-draw controls (**5.73×–5.79×**; **1,364** cases; **90.4%** slippage pressure on 281 exploratory cases). Same-pool cross-regime blinded `N=80` audit ($\kappa = 0.792$/$0.865$) confirms **68.4%–93.4%** early vs. **3.66%–4.54%** late HT precision (**20/20** non-strict late & **18/20** early controls rejected; **0/14** wide late strict confirmations; 2/20 genuine 2-leg CPI wraps). On `946–990`, same-slot Liu P2 (**1.90×**) and same-slot Heimbach H3 (**3.10×**) likewise fail $5\times$ order controls (while cross-slot spans comprise `87.4%–94.9%`) and only tight `tx_span=2` passes (**6.03×**); blinded `N=30` disagreements confirm `0/20` unanimous cross-slot positives ($\kappa = -0.067$). |
| **RQ2: BAM, $b_0/b_1$ & Post-940 Slippage** | `10,000` confirmatory clusters (`145` epochs `940--1084`) | Resolving pre-964 `bam_raw` gaps via continuous 145-epoch Trillium (`+37.4%` per-swap / `+35.9%` per-turn, $p \ge 0.130$) and post-964 PDA (`-2.1%` / `-4.9%`, $p \ge 0.813$; zero forced zeros) finds no statistically significant BAM reduction (with wide CIs) across FE Poisson, CS-DiD (`+0.26 / -0.16`), unified untrimmed $\mathrm{DID}_M$ (`+3.87` / `+3.02`), and BAM-stratified $b_1/b_0$ (`1.205` / `1.167`, $p \ge 0.30$). Descriptively (34 cases across 6 attackers), tight `tx_span=2` cases concentrate on non-BAM turns (**6.83%** vs. **0.38%**), and 100%-retrieved contemporary post-940 RPC slippage (`379/379` unique tx v1; `99/150` non-victims at **4.04%**, BAM decode balance $p = 0.489$) gives **12.24%** HT victim proximity (**9.49%** implied purity vs. early 90.4%, or **14.5%** vs. late 60.6%; wide `9.2%`, $p = 0.140$ vs. non-victims). |
| **RQ2: SIMD-0525 & Alpenglow** | `8,000` post-964 clusters (epochs 964--1084) | Under exogenous Binance (`M_exo`) and zero-overlap lag-1 (`M_exo_lag1`) controls, 50-ms SIMD-0525 cuts associate robustly with **$-6.57 / -6.67$ pp/step** failed-tx share (diminishing to $+0.18$ pp by 200 ms) and **$-1.13 / -1.23$ pp/step** priority-fee share (Holm $p \le 0.0013$), invariant across linear/quadratic/cubic trends. Alpenglow (epoch 1064) associates with a **$-5.51$ to $-7.33$ pp** launch-slot drop across every trend alongside a trend-sensitive failure shift (`+5.34` pp sep. / `+5.23` pp com.; `-1.72` pp linear). |
| **RQ3: Unified Common-Baseline Replay** | `1,265` Sc.B / `1,230` Sc.C rebuilt SOL cases (`1,507` obs / `1,486` sigs) | In one unified single-run harness (30+60 draws, common adaptive R0 benchmark), causal multi-copy spam halves **R1** (73.7% $\to$ **36.4%**, `+33.3 / -6.3` SOL) and **R4 MCP $k=8$** (75.1% $\to$ **35.4%** Sc.B / **33.1%** Sc.C; user-gain CIs straddle zero at `+18.5 / -24.6` SOL). **FM-AMM marginal-price clearing** retains **92.0%–100.0%** and **`+131.1 / +128.7` SOL** common-baseline filled-both user gain (**`+104.6 / +112.8` SOL** at 2% and **`+64.9 / +88.9` SOL** at 5% missed-fill opportunity cost; **`+91.9`–`+108.0` SOL** under jitter and cross-slot front-running), and **100.0% / 0.00 SOL** across all out-of-sample policy regimes (vs. past-fitted R1 `48.4%`, R4 `48.0%`, Avg-FBA `76.7%`). |
| **RQ4: Wallet Recognition** | `2,314` early clusters (`8.83M` windows) + `2,000` post-940 clusters (`8.27M`) | CPU **`GBDT+context`** leads at **88.6%** W-hit@1 (`std`) and **77.7%** (`hard`, `0.571` AUPRC); under strict ties-as-misses four-way `hard+` matching (both `ln1p` and `log10` binning), `fee_only` drops to **6.4%–14.8%** while `GBDT+cl. ctx (40)` retains **50.0%–54.6%**. `8.83M`-window PU triage reaches **0.953 AUROC** and **36.9%–38.3%** paired nominal top-0.01% precision (`GBDT-32` 338 windows / 185 wallets vs. `cl.ctx` 326 / 175; inner-CV PU `38.0%`, `336/883` with `164/547 = 30.0%` unlabelled `otherbot`), while unseen emerging wallets drift from **42.7%** (`cut=810`) to **7.1%–8.7%** (`cut=849/880`). |

---

## 5. Repository Structure

```text
SolanaMEV/
├── README.md                                  # Artifact description & reproduction guide
├── LICENSE                                    # MIT License
├── CITATION.cff                               # Structured citation metadata
├── requirements.txt                           # Python 3.12 CPU-only dependencies
├── scripts/
│   ├── verify_artifact.py                     # Full SHA-256 & manifest verifier (80 scripts/fixtures, 11 evidence dirs)
│   ├── reproduce_fixture.py                   # End-to-end de-identified RQ1-RQ4 mini-fixture reproduction (< 1s)
│   ├── reproduce_tables.py                    # Regenerates Tables 6-11 & v5/v6 audits from locked JSONs
│   ├── plot_paper_figures.py                  # Renders Figs. 3 (RQ1), 4 (RQ2 BAM), 5 (SIMD), and 6 (RQ3) vector PDFs
│   └── benchmark_workstation_repro.py         # Timed single-pass workstation reproduction benchmark (38.2 s, 115 MiB RSS)
├── fixtures/v6_mini_fixture/                  # De-identified mini-panels for end-to-end RQ1-RQ4 verification
├── paper/                                     # Self-contained IEEE TDSC LaTeX source & compiled PDFs
│   ├── paper.tex                              # Main manuscript (19 pages, compsoc IEEEtran)
│   ├── paper.pdf                              # Pre-compiled 19-page main manuscript (v6.4, 3 authors, 0/0/0)
│   ├── supplemental.tex                       # Supplemental Material (6 pages, S.1-S.3)
│   ├── supplemental.pdf                       # Pre-compiled 6-page supplemental document (v6.4, 3 authors, 0/0/0)
│   ├── SHA256SUMS.txt                         # 20 frozen LaTeX, figure, response-letter & PDF digests
│   ├── sections/                              # 01_intro.tex .. 08_conclusion.tex, bib.tex
│   └── figures/                               # Embedded-font vector PDFs (Figs. 1-6)
└── research/solana/                           # Core SolMEV codebase & locked evidence
    ├── pipeline/                              # CAR HTTP-range reader, decoders, BAM status & 332 sampling configs
    ├── detection/                             # Swap extractor v2, frozen strict rule (Alg. 1)
    ├── causal/                                # FE Poisson, DID_M, CS-DiD, SA-IW, SIMD/M_exo/M2
    ├── replay/                                # Vault reconstruction, R0-R4, Avg-FBA, FM-AMM, welfare/jitter/OOS
    ├── fingerprint/                           # Wallet windows, GBDT+ctx, cl.ctx(40), Hybrid, Bipartite GNN, PU
    ├── validation/                            # RQ1 controls, slippage audits, v5.3/v6 audits & 11 evidence dirs
    ├── jobs/                                  # Deterministic cluster samplers (10k/2k) & Slurm runners
    ├── programs/registry.json                 # SPL DEX program registry
    ├── environment/                           # Apptainer recipe (solmev.def), pyproject.toml, uv.lock
    └── plot_all_final_charts_20261219.py      # Legacy Dec-2026 chart script (superseded by scripts/plot_paper_figures.py)
```

---

## 6. Full End-to-End Reproduction (Workstation vs. Archive Pipeline)

- **Verified Local Workstation Reproduction (`scripts/benchmark_workstation_repro.py`):** Measured end-to-end on **8 physical CPU cores** (Intel Core i5-12450HX, **11.71 GiB RAM**, strictly within an 8-core/32-GB envelope): SHA-256 verification, bit-exact 10k/2k sampling-plan reconstruction, RQ1–RQ4 de-identified fixture checks, Tables 6–11 regeneration, Figs. 3–6 vector rendering, and full 1,265-case RQ3 out-of-sample policy replay complete in **38.16 s** wall-clock with **114.52 MiB peak RSS** (`v6-20270101/workstation_repro_bench_v6.json`).
- **Full Archive-to-Paper Pipeline (Main Paper Table 5 & Supplemental Section S.2):** Streaming all 12,546 clusters from raw Old Faithful CAR archives transfers **$\approx$185 GB** (up to $3\times$ HTTP retry) and requires **$<200$ GB** peak derived Parquet disk space (an optional Apptainer container definition is provided in `research/solana/environment/solmev.def`). Early-2k post-processing, Jito/RPC + replay, RQ1 25-draw controls, RQ2 SIMD, and 5-fold RQ4 training were measured within **4–8 CPU cores / 24–28 GB RAM**, whereas full 10k confirmatory post-processing was measured on a **16-CPU, 64-GB** Slurm allocation (`1.72 h`, `27.5 CPU-h`).

1. **Pre-flight verification:** `python3 scripts/verify_artifact.py` verifies all 34 pre-frozen digests in `rq2-prereg-20261213/CODE.sha256` and `rq-supplement-20261215/CODE.sha256`.
2. **Cluster sampling & ingestion:** Reconstruct non-overlapping 64-slot cluster manifests (`jobs/build_rq2_confirm_plan.py`, seed `20261214`; `jobs/build_early_plan.py`, seed `20261215`) and stream clusters from Old Faithful (`pipeline/run_pilot.py`, `pipeline/car_reader.py`, `detection/swap_extractor_v2.py`).
3. **RQ1 detection & migration:** Run `detection/m3_09_strict_round_trip.py`, `validation/hpc_1_rq1_controls_full.py`, `validation/rq1_jito_txspan_audit_v5.py`, `validation/rq1_v6_jito_and_boundary_ci.py`, `validation/rq1_tier_a_p09_p10_audit.py`, and `causal/hpc_4_assump1_migration.py`.
4. **RQ2 causal estimation:** Build turn panels (`causal/build_strict_turn_panel.py`, `pipeline/bam_status_for_leaders.py`) and run `causal/rq2_confirm_analysis.py`, `causal/rq2_v6_bam_audit.py`, `causal/rq2_bam_v5_nonabsorbing_attenuation.py`, `causal/rq2_historical_bam_audit.py`, `validation/rq2_confirmatory_slippage_v5.py`, `causal/hpc_3_simd_8k_steps.py`, `causal/rq2_simd_exogenous_v5.py`, and `causal/rq2_v6_simd_sensitivity.py`.
5. **RQ3 counterfactual replay:** Reconstruct pre-slot vault reserves (`replay/m6_reconstruct_strict.py`) and run `replay/m6_replay_v6_unified_welfare.py`, `replay/m6_replay_v6_stress_common_baseline.py`, `replay/m6_replay_v6_outofsample_policy.py`, and `replay/m6_replay_v3_grid_cu_audit.py`.
6. **RQ4 out-of-attack recognition:** Build wallet windows (`fingerprint/m5v2_build_windows.py`, `m5v2_seq_extract.py`, `m5v2_static_f.py`) and run `fingerprint/hpc_2_fast_split.py`, `fingerprint/rq4_part3_gnn_ranker_v4.py`, `fingerprint/rq4_v5_pu_hardplus_ctx_screen.py`, `fingerprint/rq4_post940_transfer_v5.py`, `fingerprint/rq4_v6_hardplus_pu_rolling_audit.py`, and `validation/v53_closure_microaudits.py`.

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
  note    = {Submitted manuscript; artifact v6.0-tdsc}
}
```
