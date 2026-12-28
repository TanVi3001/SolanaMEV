# SolMEV — Locked Revision `v2.1.4-tdsc` Empirical Summary (2026-12-28)

This manifest locks all full-scale post-review empirical audits and revisions (`REV-01` through `REV-12`) alongside the pre-frozen v1 evidence (`CODE.sha256` 34/34 intact; `LOCKED_RESULTS_ALL_RQS_20261219.md` preserved as the pre-review baseline). Every number below matches **Tables V–XI** and **Figures 1–3** of [`paper/`](../../../paper/) verbatim.

---

## 1. Wave 1 — RQ3 Unified Counterfactual Replay (`rq3-v2-20261227/`)
- **Scripts:** `replay/m6_replay_v2.py`, `replay/m6_replay_v2_sensitivity.py`
- **Evidence:** `rq3-v2-20261227/rq3_replay_v2_results.json`, `rq3-v2-20261227/rq3_v2_sensitivity.json`
- **Formula:** Counterfactual input-unit loss $L_v = d_{\mathrm{in}}(1 - q_1/q_0) \le d_{\mathrm{in}}$ (0 assertion violations across all 1,265 rebuilt SOL cases, 371 attackers).
- **RPC Slippage Coverage (`limits.json`):** 1,433 / 1,507 victims (95.1%) and 2,323 / 2,921 other ordinary swaps (79.5%), totaling 3,756 / 4,428 swaps (84.8%).
- **Observed R0 Static Loss:** `158.91 SOL` (largest single case `5.26 SOL` = 3.3%).
- **Unified Adaptive R0 Baseline (Scenario B):** `173.03 SOL`, ordinary-swap failure `2.06% [1.36, 3.17]`, unified non-uniform 11-point scale grid ($\alpha \in \{0, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 5, 8\}$), 100 static / 60 adaptive draws, copy caps `32/32` (R1) and `8/8` per non-attacker lane (R4).
- **Single-Copy Adaptive (Real Limits, Scenario B, Table VIII):**
  - `R1 random`: `82.7% [80.9, 85.0]` (ord. fail `9.30% [8.01, 10.93]`)
  - `R2 FBA 50 / 100 / 200 / 400 ms`: `17.9% / 21.7% / 26.1% / 38.7% [33.9, 45.0]` (allowing $v_0 - 1$ cross-batch front-run; ord. fail `6.55%–9.89%`)
  - `R3 leader penalty`: static `33.1% [15.6, 48.6]` (48/1,264 leaders flagged), adaptive leader evasion `6.3% [2.0, 10.0]`
  - `R4 MCP k=2 / 4 / 8`: `53.7% / 77.3% / 88.5% [88.0, 89.0]` (ord. fail `7.22%–8.16%`)
- **Causal Multi-Copy State-Checking Spam (5,000 lamports/copy, zero future oracle, Table VIII):**
  - `R1`: `32.0% [28.0, 36.9]` (spam fail `11.58% [9.93, 13.68]`)
  - `R4 MCP k=2 / 4 / 8`: `28.2% / 31.4% / 31.3% [27.1, 36.8]` (spam fail `10.16%–11.02%`)
  - `R2 FBA 50 / 100 / 200 / 400 ms`: `17.4% / 20.1% / 25.6% / 38.7% [33.9, 45.0]` (monotonic, zero paradox; 400 ms invariant under single-batch Proposition 3)
- **Robustness (Table IX & Sensitivity):**
  - Drop top-1 / top-5 R0 cases shifts all rules **< 1.9 pp**.
  - **Scenario C complete-case (Table IX, 1,230 cases, `166.14 SOL` R0, `0.81%` R0 fail):** single-copy `R1 81.5%`, `R4 k=8 87.5%`, `R2 400 ms 36.4%`, `R3 6.4% [2.0, 10.3]`; causal spam `R1 32.2%`, `R4 k=8 30.5%`, `R2 400 ms 36.4%`.
  - **R2 arrival-time perturbations ($\pm 25\text{ ms}$, $\pm 50\text{ ms}$, front-loaded bursty $p=1.5$):** 50–200 ms shift only `0.6–3.2 pp`; 400-ms FBA strictly invariant (`39.0% [34.1, 45.3]` on independent Scenario B draw with `172.37 SOL` R0).
  - **10× congestion fee (50,000 lamports/copy):** causal spam shifts $\le 1.2\text{ pp}$ (`R1 33.2%`, `R4 k=8 30.5%`, `R2 400 ms 38.8%`).

---

## 2. Wave 2 — Full-Scale RQ1 Detection & RQ2 Causal Audits (`hpc-v2.1-20261227/`, `wave2-v2-20261227/`)
- **RQ1 Full 12,546-Cluster 25-Draw True Within-Slot / Full-Pool Controls (`hpc1_rq1_controls_full.json`, Table VI):**
  - **100% Pass/Fail invariance across all 12,546 clusters:**
    - Exploratory dev (`278` cl., `1.77M` swaps): `160` obs vs. `12.2` label / `28.4` order = **`5.64×`** (Pass)
    - Exploratory holdout (`268` cl., `1.68M` swaps): `163` obs vs. `12.2` label / `26.8` order = **`6.08×`** (Pass)
    - Early ext. 741–779 (`436` cl., `2.72M` swaps): `820` obs vs. `62.8` label / `143.0` order = **`5.73×`** (Pass)
    - Early ext. 780–919 (`1,564` cl., `10.35M` swaps): `544` obs vs. `35.4` label / `93.9` order = **`5.79×`** (Pass)
    - Confirmatory 940–963 / 964–999 / 1000–1039 / 1040–1084 (`10,000` cl., `67.92M` raw / `50.93M` interior swaps): `111 / 132 / 279 / 234` obs = **`3.97× / 3.26× / 3.19× / 3.59×`** (all Fail; `3.42×` pooled)
    - Tier A slice (`39†` long multi-thousand-slot boundary ranges, `20.61M` swaps; `tiera_rq1_controls_25draw.json`): `395` obs vs. `18.7` label / `115.1` order (same 25-draw audit, 95% MC CI `111.0–119.2`) = **`3.43×`** (Fail)
  - Non-WSOL entry asset share & SOL-equivalent fee-deduction audit (`hpc5_nonwsol_fee_audit.json`, `tiera_nonwsol_fee_audit.json`): `11/323` (`3.41%`) expl., `32/1,364` (`2.35%`) early, `59/756` (`7.80%`) confirm (`102/102` priced, **`102/102 = 100.0%` survive** with strictly positive net profit after conservative SOL fee deduction, min profit/fee `3.17×`, median `267.4×`, `0` dropped; plus `20/20` priced Tier A cases survive out of 21); single-swap legs = **`99.1%`**.
- **RQ2 BAM, Historical Vote-Account Resolution, Staggered DiD & Assumption 1 (`rq2_confirm_v2_audit.json`, `rq2_sa_fig3_ci_v2.json`, `rq2_historical_bam_audit.json`, `hpc4_assump1_migration.json`, Table VII & Fig. 3):**
  - Pre-registered primary FE Poisson (`103,066` known-BAM turns, `851` leaders, `216` active, `645` cases, `43.97M` swaps): **`-8.5%`** (`[-36.1%, +31.0%]`, $p = 0.626$; 999-boot `[-39.0%, +27.2%]`; 4-lead pre-trend $p = 0.730$).
  - Pre-registered sensitivities: `Unknown = 0` **`-8.8%`** ($p = 0.596$); `Pooled + expl.` (596 exploratory clusters: 546 primary + 50 extension-test, 1,001 cases) **`-12.4%`** ($p = 0.385$); `All strict tiers` **`+5.3%`** (`[+1.3%, +9.4%]`, $p = 0.009$, `135,594` cases).
  - **145-Epoch Trillium Historical BAM Recovery (`rq2_historical_bam_audit.json`):** `97.79%` exact agreement with on-chain Jito `ValidatorHistory` PDAs across `79,090` overlapping post-BAM turns; recovers **`105/111` unknown-BAM cases** (`85.3% → 99.2%` coverage, only 6 unknown); continuous `vote_account` FE Poisson gives **`-4.1%`** (`[-30.9%, +33.2%]`, $p = 0.803$; 999-boot `[-34.4%, +25.4%]`; pre-trend $p = 0.592$).
  - **Staggered DiD & Sensitivity (999 validator-clustered bootstraps, Fig. 3):** Callaway–Sant'Anna `[g-24, g-1]` ATT **`-0.22 / 10^5`** ($p = 0.587$), canonical `g-1` **`+0.37`** ($p = 0.621$); Sun–Abraham IW `[g-24, g-1]` **`-0.31`** ($p = 0.452$), `g-1` **`+0.31`** ($p = 0.691$); Rambachan–Roth bounds straddle zero ($\bar{M} \in \{0.5, 1.0, 2.0\}$); 5-stratum stake-quintile placebo median **`-1.4%`** (`[-38.5%, +55.0%]`).
  - **Expanded Assumption 1 Balance (`hpc4_assump1_migration.json`, `79,071` turns, `729` leaders):** Null balance across total swaps ($p=0.733$), retail ($p=0.943$), bot ($p=0.143$), distinct pools ($p=0.984$), pool HHI ($p=0.200$), PumpSwap ($p=0.100$), Meteora/DAMM ($p=0.916$), SOL-side ($p=0.128$), and six 4-hour UTC bins ($\chi^2 = 3.35, p=0.646$); modest imbalance in `mean_log_sol_size` ($\beta = +0.064, p < 0.001$, $\approx +6.6\%$) disclosed transparently.
  - **Early-vs.-Late Migration & Liu et al. [8] Audit (`60.74M` interior swaps, `12,000` clusters):** Separate fee-payer share surges **4.5×–6×** (`1.08%–1.46%` → `4.66%–6.57%`), multi-leg CPI reaches `28.69%`, Liu-style signer-changing brackets jump from `0.00` to `0.86–0.87 / 10^5` swaps (`235` patterns), and wide 2-slot multi-split patterns rise from `1.80–3.23` to `9.26–11.56 / 10^5` swaps.
- **RQ2 SIMD-0525 Full 8,000-Cluster Separate Steps & Multi-Sig Audit (`hpc3_simd_8k_steps.json`, `rq2_simd_v2_audit.json`, Table VII):**
  - Linear per-50ms slopes: `priority_share` **`-0.92 pp`** (`[-1.44, -0.40]`, Holm $p = 0.003$), `failed_share` **`-7.01 pp`** (`[-8.93, -5.09]`, Holm $p < 0.001$).
  - Four separate transition indicators (`1020, 1024, 1037, 1053`; equal-steps Wald $p \le 0.0014$): `failed_share` declines at every step (`-5.82`, `-9.69`, `-3.72`, `-1.23` pp); `priority_share` drops significantly at two separate steps (`-2.08` pp at 1024, `-1.75` pp at 1053, both Holm $p = 0.0005$).
  - Multi-sig audit on `3,157` raw blocks (`1.12M` ok non-vote txs): `6.77%` multi-sig, mean `1.119` sigs/tx, exact upper-bound inflation = **`+1.06 pp`** (`91.13%` vs `90.07%`).
  - Alpenglow (epoch 1064, descriptive): `launch_s0` **`-6.91 pp`** (Holm $p = 0.001$), `launch_1s` **`-5.80 pp`** (Holm $p = 0.039$).

---

## 3. Wave 3 — Full 2,314-Cluster (330 Wallets) RQ4 Nested CV, Same-Scale AUPRC & 330-Wallet CIs (`hpc-v2.1-20261227/`)
- **Scripts:** `fingerprint/hpc_2_fast_split.py`, `fingerprint/hpc2_ext_oof_export.py`, `fingerprint/rq4_samescale_wallet_ci_audit.py`
- **Evidence:** `hpc-v2.1-20261227/hpc2_rq4_2314_full.json`, `hpc-v2.1-20261227/rq4_samescale_wallet_ci_audit.json`
- **Table X (5-fold strict nested wallet-disjoint CV, 330 unseen wallets, `2,996 std` & `2,966 hard` sets, 5 seeds/fold, all AUPRC on identical global raw-score scale, ensembles via global z-score summation):**
  - `Chance baseline`: `std` `4.8%` W / `4.8%` S / `10.98` Rank / `0.048` AUPRC; `hard` `7.4%` W / `7.4%` S / `9.37` Rank / `0.056` AUPRC.
  - External 2026 baselines: **Zheng et al. [10] RF** (`87.3% / 70.4% / 0.685` std; `74.1% / 52.7% / 0.496` hard), **Zheng et al. [10] GBDT** (`87.7% / 69.1% / 0.675` std; `74.9% / 54.0% / 0.518` hard), **SandWatch GNN [19]** (`87.3% / 73.5% / 0.700` std; `75.0% / 58.8% / 0.468` hard).
  - Top internal & proposed models:
    - **`GBDT + context`**: `std` `88.6%` W / `74.0%` S / **`1.88`** Rank / `0.736` Raw AUPRC; `hard` **`77.7%`** W / `60.7%` S / `2.30` Rank / **`0.571`** Raw AUPRC.
    - **`Hybrid`**: `std` `87.9%` W / `73.6%` S / `2.08` Rank / `0.697` Raw AUPRC; `hard` `74.9%` W / `57.7%` S / `2.42` Rank / `0.467` Raw AUPRC.
    - **`GBDT + context + Hybrid` (z-raw)**: `std` **`89.4%`** W (paired 330-wallet $p=0.016$ vs `gbdt_ctx`) / **`76.0%`** S ($p=0.028$) / `1.90` Rank / **`0.740`** Raw AUPRC; `hard` `77.0%` W / **`61.1%`** S / **`2.28`** Rank / `0.562` Raw AUPRC.
- **Same-Scale Within-Set Complementarity & Direct Paired $p$-Values vs. External Baselines (1,000-draw 330-wallet-clustered bootstrap):**
  - Within-set softmax AUPRC (`GBDT + context + Hybrid` vs `gbdt_ctx`): `std` `0.804 → 0.826` (bootstrap mean $\Delta = +0.021$, $p = 0.020$); `hard` `0.649 → 0.685` ($\Delta = +0.033$, $p < 0.001$).
  - Within-set rank-averaged AUPRC: `hard` `0.600 → 0.626` ($\Delta = +0.025$, $p = 0.008$); `std` `0.774 → 0.788` ($\Delta = +0.011$, $p = 0.464$).
  - **Direct paired tests vs. External 2026 baselines:** on `std`, `GBDT + context + Hybrid` significantly beats **SandWatch GNN** on all 5 metrics (`W-hit@1` $+2.05\text{ pp}, p < 0.001$; `S-hit@1` $+2.48\text{ pp}, p < 0.001$; `Rank` $p = 0.042$; `Raw AP` $+0.038, p < 0.001$; `Softmax AP` `0.826` vs `0.793`, $p < 0.001$), beats **Zheng RF** on all 5 metrics ($p \le 0.010$), and beats **Zheng GBDT** on `S-hit@1` ($p = 0.012$), `Raw AP` ($p = 0.022$), and `Softmax AP` ($p < 0.001$); on `hard`, `gbdt_ctx` beats both **Zheng RF & GBDT** on `W-hit@1` ($p \le 0.020$), `S-hit@1` ($p < 0.001$), and `Raw AP` ($p < 0.001$), while `GBDT + context + Hybrid` beats **SandWatch GNN** on `S-hit@1` ($p = 0.002$), `Raw AP` (`0.562` vs `0.468`, paired bootstrap mean $+0.089, p < 0.001$), and `Softmax AP` (`0.685` vs `0.645`, $p < 0.001$, whereas `gbdt_ctx` alone has $p = 0.820$).
- **Table XI (Full 2,314-cluster 5-fold wallet-disjoint fee ablation & bot controls):**
  - Drop 5 fee features: `std` `-20.4 pp` W (`87.7% → 67.3%`), `-17.1 pp` S; `hard` `-15.5 pp` W (`74.9% → 59.4%`), `-5.7 pp` S.
  - `highfee`: GBDT `98.4%` W / `88.6%` S / `0.900` AUPRC (`93.6%` without fee); Zheng RF `98.6%` W.
  - `otherbot`: GBDT `76.2%` W / `38.5%` S / `0.424` AUPRC; Zheng RF leads at **`82.7%`** W / **`46.2%`** S / **`0.480`** AUPRC.
