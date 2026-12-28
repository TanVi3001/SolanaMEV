# Response to Peer-Review Report (`v1.0.0-tdsc` → `v2.1.2-tdsc`)

**Manuscript:** *Slot by Slot: Empirical and Causal Measurement of MEV on Solana Across BAM, 200 ms Slots, and Alpenglow, With Counterfactual Replay of Mitigations*  
**Target Venue:** IEEE Transactions on Dependable and Secure Computing (IEEE TDSC)  
**Artifact Tag:** `v2.1.2-tdsc` (`https://github.com/TanVi3001/SolanaMEV`, verified 100% PASS on clean clone via `python scripts/verify_artifact.py`)  

We thank the reviewer for an extraordinarily thorough, code-audited evaluation. Every single methodological, empirical, statistical, citation, and artifact concern has been addressed **at full production dataset scale** (`12,546` clusters for RQ1, `10,000` / `8,000` / `12,000` clusters for RQ2, `1,265` rebuilt SOL cases for RQ3, and `2,314` clusters / `330` unseen attacker wallets for RQ4), while preserving all 34/34 pre-frozen `CODE.sha256` scripts untouched. Below is our point-by-point summary mapping `REV-01` through `REV-12` to exact locked evidence files and manuscript updates.

---

## Wave 1 — P0 Critical Replay & Artifact Fixes

### REV-01: Unified Counterfactual Victim-Loss Formula & Outlier Verification (RQ3)
- **Resolution & Evidence:** Replaced post-manipulation valuation with counterfactual loss $L_v = d_{\mathrm{in}}(1 - q_1/q_0)$ (`0 <= L_v <= d_in` asserted on every swap; 0 violations) in [`replay/m6_replay_v2.py`](../research/solana/replay/m6_replay_v2.py) → [`rq3-v2-20261227/rq3_replay_v2_results.json`](../research/solana/validation/evidence/rq3-v2-20261227/rq3_replay_v2_results.json).
- Observed R0 static loss drops from `2,232.98 SOL` to **`158.91 SOL`** (max single case `5.26 SOL` = 3.3%); unified adaptive R0 is **`173.03 SOL`** (`2.06%` ordinary failure). Dropping top-1 or top-5 R0 cases shifts every mitigation reduction by **< 1.9 pp**.

### REV-02: Causal Multi-Copy Spam, Unified Grid, Arrival-Time Sensitivity & Scenario C Table (RQ3)
- **Resolution & Evidence:** Unified the 11-point entry-scale grid (`alpha in {0, 0.1, ..., 8}`), draw counts (`100` static / `60` real & spam), copy caps (`32/32` R1; `8/8` per non-attacker lane R4), R0 baseline (`173.03 SOL`), and slippage-limit draws in `replay/m6_replay_v2.py` + [`replay/m6_replay_v2_sensitivity.py`](../research/solana/replay/m6_replay_v2_sensitivity.py) → [`rq3-v2-20261227/rq3_v2_sensitivity.json`](../research/solana/validation/evidence/rq3-v2-20261227/rq3_v2_sensitivity.json).
- **Table VIII** now reports Static, Real limits, Ord. fail, Causal spam, and **Spam fail** with 95% attacker-bootstrap CIs, plus R3 adaptive leader evasion (`6.3% [2.0, 10.0]`) and a clear explanation of why full-slot 400-ms FBA stays invariant at `38.7%` under spam (single batch per slot; Proposition 3).
- Added dedicated **Scenario C complete-case table (`Table IX` / `tab:replay_scC`, 1,230 cases)** covering R0–R4, R3 static/adaptive, and causal spam (`R1 32.2%`, `R4 k=8 30.5%`, `R2 400 ms 36.4%`).
- Added **R2 arrival-time perturbation sensitivity** ($\pm 25\text{ ms}$, $\pm 50\text{ ms}$, front-loaded bursty $p=1.5$): R2 50–200 ms shifts by only `0.6–3.2 pp` and 400-ms FBA is strictly invariant (`39.0%`). Added 10× fee sensitivity (`50,000` lamports/copy, shift ≤ `1.2 pp`) and explicitly noted CU/write-lock contention in Discussion (`07_discussion.tex`).

### REV-03: 100% Clean-Clone Artifact Verification & `DEVIATIONS.md` Disclosure
- **Resolution & Evidence:** Restored the four `dualB_{hard,std}.log` files, normalized all text manifests to LF, registered `hpc-v2.1-20261227/SHA256SUMS` and all v2/HPC scripts in [`scripts/verify_artifact.py`](../scripts/verify_artifact.py), harmonized public URL wording, and documented all operational deviations (`DEVIATIONS.md`) in Appendix B. Clean `git clone --branch v2.1.2-tdsc` passes `python scripts/verify_artifact.py` with **0 failures**.

---

## Wave 2 — Full-Scale RQ1 Detection & RQ2 Causal Audits

### REV-04: Full 12,546-Cluster 25-Draw True Within-Slot / Full-Pool Controls, Lemma 1 & Liu et al. [8] Audit (RQ1)
- **Resolution & Evidence:** Ran **25 draws of full-pool label permutation + true within-slot order permutation across ALL 12,546 clusters** ([`validation/hpc_1_rq1_controls_full.py`](../research/solana/validation/hpc_1_rq1_controls_full.py) → [`hpc-v2.1-20261227/hpc1_rq1_controls_full.json`](../research/solana/validation/evidence/hpc-v2.1-20261227/hpc1_rq1_controls_full.json)).
- **Updated Table VI (`tab:detect`):** Added `Clusters` and `Swaps (M)` columns and replaced all counts with 25-draw true controls: **100% of Pass/Fail verdicts remain invariant** (`Expl. dev` `5.64×`, `Expl. holdout` `6.08×`, `Early 741–779` `5.73×`, **`Early 780–919` `5.79×`** Pass; all four `Confirmatory` bands Fail at `3.19×–3.97×`; `Tier A` `20.61M` swaps Fails at `2.11×`).
- Quantified non-WSOL entry assets across all three samples (`11/323` = `3.41%` expl., `32/1,364` = `2.35%` early, `59/756` = `7.80%` confirm) and single-swap leg share (`99.1%`).
- Tightened Lemma 1 strictly to same-slot sandwiches, aligned Algorithm 1 with code, audited multi-wallet heuristics comparable to Heimbach et al. [7], and added an empirical **Early-vs.-Late migration + Liu et al. [8] audit across 12,000 clusters / 60.74M interior swaps** ([`causal/hpc_4_assump1_migration.py`](../research/solana/causal/hpc_4_assump1_migration.py) → `hpc4_assump1_migration.json`): separate fee-payer share surges **4.5×–6×** (`1.08%–1.46%` → `4.66%–6.57%`), multi-leg CPI hits `28.69%`, Liu-style signer-changing brackets jump from `0.00` to `0.86–0.87 / 10^5` swaps (`235` patterns), and wide 2-slot multi-split patterns rise from `1.80–3.23` to `9.26–11.56 / 10^5` swaps.

### REV-05 & REV-06: Expanded Assumption 1 Balance, 99.2% Historical BAM Resolution, Sun–Abraham IW, CS-DiD, Rambachan–Roth & Full-Horizon Fig. 3 (RQ2)
- **Expanded Assumption 1 Balance (`hpc4_assump1_migration.json`, `79,071` post-BAM turns, `729` leaders, Epoch FE & Epoch×4h UTC FE):** Null balance across total swaps (`p=0.733`), **retail swaps** (`298.4` vs `300.8`, `p=0.943`), **bot swaps** (`120.7` vs `122.2`, `p=0.143`), distinct pools (`p=0.984`), **pool HHI** (`p=0.200`), PumpSwap (`p=0.100`), Meteora/DAMM (`p=0.916`), SOL-side share (`p=0.128`), and six 4-hour UTC bins ($\chi^2=3.35, p=0.646$). One modest imbalance in `mean_log_sol_size` ($\beta=+0.064, p<0.001$) is reported transparently.
- **Historical Per-Epoch BAM Recovery (`causal/rq2_historical_bam_audit.py` → `hpc-v2.1-20261227/rq2_historical_bam_audit.json`):** Audited all `111/756` (`14.7%`) unknown-BAM cases, finding 100% came from 197 validators that rotated/closed node-identity keys post-sample. Resolving all 145 epochs via public Trillium per-epoch snapshots (`97.79%` exact agreement with on-chain Jito `ValidatorHistory` PDAs across `79,090` overlapping turns) recovers **105/111 unknown cases (99.21% total coverage, only 6 unknown)** and yields an even tighter null bound of **`-4.1%` (`[-30.9%, +33.2%]`, `p=0.803`; 999-boot `[-34.4%, +25.4%]`; pre-trend `p=0.592`)** under continuous `vote_account` fixed effects!
- **Sun & Abraham (2021) IW [28] + Callaway–Sant'Anna [27] + Rambachan–Roth [30] + Stake-Matched Placebo (`rq2_confirm_v2_audit.json`, `rq2_sa_fig3_ci_v2.json`):** Added all BAM sensitivities (`-8.8%`, `-4.1%`, `-12.4%`, `+5.3%`), CS-DiD (`-0.22` / `+0.37`), **Sun–Abraham IW (`-0.31 [-1.02, +0.57]`, `p=0.452`)**, SIMD `launch_1s` (`+1.17`), and all five Alpenglow outcomes directly into **Table VII**. Regenerated **Fig. 3** with full `-144..+125` horizon and **95% validator-clustered bootstrap CI shaded bands**.

### REV-07: Full 8,000-Cluster Separate SIMD-0525 Step Indicators & Multi-Sig Bias Audit (RQ2)
- **Resolution & Evidence:** Audited 3,157 raw Solana blocks (`1.12M` ok non-vote txs) bounding multi-sig `priority_share` bias to **`+1.06 pp`** (`rq2_simd_v2_audit.json`).
- Ran **four separate SIMD-0525 transition indicators (`1020`, `1024`, `1037`, `1053`) + equal-steps Wald test on the FULL 8,000 post-BAM confirmatory clusters (121 epochs)** ([`causal/hpc_3_simd_8k_steps.py`](../research/solana/causal/hpc_3_simd_8k_steps.py) → `hpc-v2.1-20261227/hpc3_simd_8k_steps.json`): `failed_share` drops at every step (`-5.82 pp` at 1020, `-9.69 pp` at 1024, `-3.72 pp` at 1037, `-1.23 pp` at 1053; Wald `p=0.0005`), `priority_share` drops significantly at two separate steps (`-2.08 pp` at 1024, `-1.75 pp` at 1053; Wald `p=0.0014`), and Alpenglow `launch_s0`/`launch_1s` remain significant (`-5.76 pp` / `-5.03 pp`, Holm `p <= 0.009`).

---

## Wave 3 — Full 2,314-Cluster (330 Wallets) RQ4 Nested CV, Fee Ablation & External Baselines

### REV-08 & REV-09: Full-Scale Nested CV, Same-Scale AUPRC, 330-Wallet-Clustered CIs, Fee Ablation & External Baselines
- **Resolution & Evidence:** Ran **strict 5-fold outer × 4-fold inner nested wallet-disjoint CV (5 seeds/fold)** across **ALL 2,314 pooled clusters (330 unseen attacker wallets, `2,996 std` & `2,966 hard` sets)** ([`fingerprint/hpc_2_fast_split.py`](../research/solana/fingerprint/hpc_2_fast_split.py) → [`hpc-v2.1-20261227/hpc2_rq4_2314_full.json`](../research/solana/validation/evidence/hpc-v2.1-20261227/hpc2_rq4_2314_full.json)), followed by a dedicated **same-scale AUPRC & 1,000-draw 330-wallet-clustered bootstrap audit** ([`fingerprint/rq4_samescale_wallet_ci_audit.py`](../research/solana/fingerprint/rq4_samescale_wallet_ci_audit.py) → [`hpc-v2.1-20261227/rq4_samescale_wallet_ci_audit.json`](../research/solana/validation/evidence/hpc-v2.1-20261227/rq4_samescale_wallet_ci_audit.json)):
  - **Table X (Same-scale Raw AUPRC across all 12 rows, zero epoch leakage, zero within-set normalization asymmetry):** Ensembling `gbdt_ctx` and nested `Hybrid` via global z-score summation (`GBDT + context + Hybrid`) achieves #1 on `std` across **W-hit@1 (`89.4%`, paired 330-wallet $p=0.016$ over `gbdt_ctx`)**, **S-hit@1 (`76.0%`, $p=0.028$)**, and **Raw AUPRC (`0.740`, vs. `0.048` chance prevalence)**; on `hard`, `GBDT + context` leads W-hit@1 (`77.7%`) and Raw AUPRC (`0.571`, vs. `0.056` chance prevalence) while `GBDT + context + Hybrid` leads S-hit@1 (`61.1%`) and Mean Rank (`2.28`). Both outperform **Zheng et al. [10] RF/GBDT** (`87.3%–87.7% std` / `74.1%–74.9% hard`, Raw AUPRC `0.675–0.685` / `0.496–0.518`) and **SandWatch Bipartite GNN [19]** (`87.3% std` / `75.0% hard`, Raw AUPRC `0.700` / `0.468`).
  - **Same-Scale Within-Set Complementarity & 330-Wallet-Clustered CIs:** Comparing single models and ensembles on identical within-set scales confirms genuine ranking complementarity without score-scale distortion: **Within-set Softmax AUPRC** `0.804 → 0.826` (`std`, paired 330-wallet $p=0.020$) and `0.649 → 0.685` (`hard`, $p<0.001$); **Within-set Rank-Norm AUPRC** `0.774 → 0.788` (`std`, $p=0.464$) and `0.600 → 0.626` (`hard`, $p=0.008$). All reported S-hit@1 and AUPRC CIs in Section VI-E now use 330-wallet-clustered resampling rather than set-level resampling.
  - **Table XI (`tab:fp_controls`):** Full 2,314-cluster **5-fold wallet-disjoint fee ablation** (`std`: `-20.4 pp` W / `-17.1 pp` S; `hard`: `-15.5 pp` W / `-5.7 pp` S; `otherbot`: `-5.3 pp` W; `highfee`: `-4.8 pp` W) plus bot-specificity controls with wallet-clustered W-hit@1 CIs (including honest reporting that Zheng et al. RF leads `otherbot` at `82.7%` vs `76.2%` GBDT).

---

## Wave 4 — Documentation, References, Graphics & End-to-End Sync

### REV-10, REV-11 & REV-12
- **Appendix B & Table V:** Enumerated all **32 window, 34 sequence, and 18 pool-context feature column names**, explained 8 vs 9 DEX-product indicators, documented full RF/GNN/Transformer/GBDT hyperparameters, mapped steps 3–6 to both frozen and v2/HPC scripts, and added full v2/HPC measured compute runtimes to Table V.
- **References:** 32/32 verified real references in strict IEEE first-appearance order, including Canidio & Fritsch (AFT 2023), Zheng et al. (`arXiv:2504.18055`), Liu et al. (`arXiv:2612.13805`), and empirical application of both Callaway–Sant'Anna [27], Sun–Abraham [28], and Rambachan–Roth [30].
- **Figures & Sync:** Updated **Fig. 1**, **Fig. 2**, and **Fig. 3** (95% bootstrap CI band), compiled cleanly on Overleaf (0 Errors, 0 Warnings, 0 Overfull `\hbox`), tagged **`v2.1.2-tdsc`** on GitHub (clean-clone `verify_artifact.py` 100% PASS), archived to Google Drive, and closed 12/12 Notion items.
