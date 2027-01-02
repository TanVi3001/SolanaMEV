# SolMEV Reproduced Tables 6-11 (Direct from Named Locked JSON Inputs)

## Table 6 — Strict-Rule 25-Draw Permutation Controls (12,546 Clusters + 39 Tier A)
| Band | Obs. | Label ctrl | Order ctrl | Obs./max | Verdict |
| :--- | ---: | ---: | ---: | ---: | :---: |
| Exploratory dev | 160 | 12.2 | 28.4 | 5.64x | PASS |
| Exploratory holdout | 163 | 12.2 | 26.8 | 6.08x | PASS |
| Early ext. (741-779) | 820 | 62.8 | 143.0 | 5.73x | PASS |
| Early ext. (780-919) | 544 | 35.4 | 93.9 | 5.79x | PASS |
| Confirmatory (940-963) | 111 | 13.8 | 28.0 | 3.97x | FAIL |
| Confirmatory (964-999) | 132 | 30.3 | 40.5 | 3.26x | FAIL |
| Confirmatory (1000-1039) | 279 | 18.4 | 87.5 | 3.19x | FAIL |
| Confirmatory (1040-1084) | 234 | 12.2 | 65.2 | 3.59x | FAIL |
| Tier A slice (39 ranges) | 395 | 18.7 | 115.1 | 3.43x | FAIL |
- Short-span distinct-pool Jito control: 57/180 (31.7%) across 180 distinct pools.
- Blinded tx_span=2 adjudication (n=40): 38/40 (95.0%), 3-class kappa=0.902, binary kappa=0.949, controls rejected=20/20.
- Tier A Lemma 1 unbroken-vs-64-slot slicing (4 shifts): 0/1165 divergences; 8-bin mod-64 chi2=7.72 (df=7, p=0.357).

## Table VII — Pre-Registered Causal Estimates & V3 Diagnostics (RQ2)
| Estimator / Check | Estimate | 95% CI | p-value |
| :--- | ---: | :--- | ---: |
| BAM FE Poisson (per executed swap; 75,608 turns, 216 leaders) | -8.54% | [-36.14%, +30.98%] | 0.626 |
| BAM FE Poisson (per scheduled turn; 75,608 turns) | -9.89% | [-36.44%, +27.77%] | 0.559 |
| BAM planned epoch-only sensitivity | +0.35% | — | — |
| Rambachan-Roth RM short [0,23] (Mbar=1.0) FLCI | +0.150 | [-1.104, +1.403] | includes 0 |
| Rambachan-Roth RM full [0,125] CS-wt (Mbar=1.0) FLCI | -0.216 | [-3.009, +2.577] | includes 0 |
| Sun-Abraham IW TWFE regression (unweighted OLS, pre-24) | -0.36 | [-1.30, +0.49] | 0.404 |
| Sun-Abraham IW TWFE regression (swap-weighted WLS, pre-24) | -0.47 | [-1.08, +0.12] | 0.131 |
| Validator disconnect rate (post-first turns off) | 13.75% | (4743/34491 turns) | — |
| SIMD-0525 priority-fee share (per 50 ms) | -0.92 pp | [-1.44, -0.40] (HAC6 p=0.0334) | Holm 0.0027 |
| SIMD-0525 failed-tx share (per 50 ms) | -7.01 pp | [-8.93, -5.09] (HAC6 p=0.0000) | Holm 0.0000 |
| Multi-sig 4-step mean shift (3,605 blocks, 14 epochs) | -0.141 pp (DEX+LP) | +0.378 pp (compact_dex_mode, opposite sign) | — |

## Tables VIII & IX — Parity-Fixed Counterfactual Replay v3 (Scenarios B & C)
### Scenario B (n=1265 cases, R0=173.02 SOL)
| Rule | Reduction [95% CI] | Common-sample | Ord. fail (All / Explicit) |
| :--- | :--- | ---: | :---: |
| R1_single_oos | 76.23% [67.8, 85.5] | 75.48% | 11.51% / 11.51% |
| R1_spam_oos | 38.37% [29.9, 47.5] | 36.13% | 13.07% / 13.07% |
| R2_50ms | 18.11% [14.5, 22.2] | 17.19% | 8.59% / 8.59% |
| R2_100ms | 22.00% [17.7, 27.4] | 20.67% | 9.96% / 9.96% |
| R2_200ms | 26.44% [22.1, 31.4] | 25.23% | 11.23% / 11.23% |
| R2_400ms | 38.85% [34.1, 44.6] | 37.78% | 11.57% / 11.57% |
| R4_k2_single_shuf | 72.33% [68.3, 76.2] | 71.66% | 10.10% / 10.10% |
| R4_k2_spam_shuf | 40.56% [32.7, 48.3] | 38.64% | 12.30% / 12.30% |
| R4_k4_single_shuf | 72.27% [68.3, 76.0] | 71.44% | 10.99% / 10.99% |
| R4_k4_spam_shuf | 34.83% [29.4, 40.2] | 32.68% | 12.87% / 12.87% |
| R4_k8_single_shuf | 72.93% [68.0, 77.8] | 72.13% | 11.32% / 11.32% |
| R4_k8_spam_shuf | 33.74% [28.1, 39.2] | 31.42% | 13.12% / 13.12% |
| R4_k8_single_det | 75.33% [69.3, 81.6] | 74.56% | 11.19% / 11.19% |
| R4_k8_spam_det | 35.83% [28.7, 42.7] | 33.63% | 12.89% / 12.89% |
- Paired attacker-bootstrap 95% CIs: `R2_400ms - R1_spam` = +0.48 pp [-9.48, +10.46]; `R2_400ms - R4_k8_spam_det` = +3.02 pp [-5.28, +11.48].
- Joint multi-case (pool, slot) replay (56 multi-case pairs, 1190 unique envs, joint R0=170.80 SOL): R1_spam=36.5%, R2_400ms=40.1%, R4_k8_shuf=33.0%, R4_k8_det=34.7%.
### Scenario C (n=1230 cases, R0=166.14 SOL)
| Rule | Reduction [95% CI] | Common-sample | Ord. fail (All / Explicit) |
| :--- | :--- | ---: | :---: |
| R1_single_oos | 77.50% [68.3, 87.2] | 76.99% | 7.99% / 10.07% |
| R1_spam_oos | 37.59% [28.7, 46.3] | 34.55% | 11.62% / 14.64% |
| R2_50ms | 15.93% [12.4, 19.9] | 15.26% | 4.58% / 5.77% |
| R2_100ms | 19.51% [15.2, 24.3] | 18.54% | 6.00% / 7.56% |
| R2_200ms | 24.04% [19.7, 28.9] | 23.10% | 7.19% / 9.06% |
| R2_400ms | 36.42% [31.7, 41.7] | 35.60% | 7.49% / 9.44% |
| R4_k2_single_shuf | 71.87% [67.9, 75.4] | 71.43% | 7.10% / 8.94% |
| R4_k2_spam_shuf | 36.03% [30.4, 41.2] | 33.27% | 11.25% / 14.17% |
| R4_k4_single_shuf | 72.80% [68.6, 76.6] | 72.23% | 7.52% / 9.48% |
| R4_k4_spam_shuf | 34.43% [28.2, 39.9] | 31.55% | 11.50% / 14.49% |
| R4_k8_single_shuf | 73.26% [67.0, 79.7] | 72.73% | 7.84% / 9.87% |
| R4_k8_spam_shuf | 34.10% [27.0, 40.7] | 31.08% | 11.59% / 14.61% |
| R4_k8_single_det | 72.95% [66.8, 78.6] | 72.38% | 7.60% / 9.58% |
| R4_k8_spam_det | 34.74% [28.2, 41.3] | 31.81% | 11.58% / 14.60% |
- Paired attacker-bootstrap 95% CIs: `R2_400ms - R1_spam` = -1.17 pp [-10.30, +9.12]; `R2_400ms - R4_k8_spam_det` = +1.68 pp [-5.38, +10.31].
- Joint multi-case (pool, slot) replay (52 multi-case pairs, 1159 unique envs, joint R0=165.06 SOL): R1_spam=37.6%, R2_400ms=38.9%, R4_k8_shuf=34.0%, R4_k8_det=35.1%.
- CLMM vault-balance pricing audit (2 cases): max single-tick CPMM residual = 8.25e-05.
- Dense 101-pt [0,16] scale-grid audit (Remark 2): R0 profit +4.05%, R1_single=76.1% (-0.12 pp), R1_spam=39.1% (+0.77 pp), R2_400ms=36.6% (-2.25 pp), R4_k8_shuf_spam=34.2% (+0.50 pp).
- Solana 12M-CU hot-vault write-lock audit: 150k CU/swap -> R1=38.3%, R4_k8_shuf=34.8%; 300k CU/swap -> R1=41.3%, R4_k8_shuf=36.3%.

## Table X — Five-Fold Strict Nested Wallet-Disjoint Recognition (Tie-Fixed AP & In-Fold Scaling)
### Regime `std` (sets=2996, wallets=330, chance set=4.79% / wallet=4.79%)
| Model | W-hit@1 | S-hit@1 | Rank | Raw AUPRC | Softmax AUPRC | Tie frac |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| gbdt | 87.7% | 71.7% | 2.02 | 0.706 | 0.783 | 4.86% |
| gbdt_ctx | 88.6% | 74.0% | 1.88 | 0.736 | 0.804 | 0.22% |
| hybrid | 87.9% | 73.6% | 2.08 | 0.697 | 0.792 | 0.31% |
| gbdt_ctx+hybrid_pooled | 89.4% | 76.0% | 1.90 | 0.740 | 0.826 | 0.14% |
| gbdt_ctx+hybrid_infold | 89.4% | 76.1% | 1.90 | 0.739 | 0.826 | 0.14% |
| ext_zheng2026_rf | 87.3% | 70.4% | 2.20 | 0.685 | 0.757 | 6.58% |
| ext_zheng2026_gbdt | 87.7% | 69.1% | 2.13 | 0.675 | 0.744 | 16.18% |
| ext_sandwatch_gnn | 87.3% | 73.5% | 2.04 | 0.700 | 0.793 | 0.38% |
### Regime `hard` (sets=2966, wallets=330, chance set=7.40% / wallet=5.35%)
| Model | W-hit@1 | S-hit@1 | Rank | Raw AUPRC | Softmax AUPRC | Tie frac |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| gbdt | 74.9% | 56.9% | 2.39 | 0.533 | 0.618 | 4.12% |
| gbdt_ctx | 77.7% | 60.7% | 2.30 | 0.571 | 0.649 | 1.33% |
| hybrid | 74.9% | 57.7% | 2.42 | 0.467 | 0.630 | 1.38% |
| gbdt_ctx+hybrid_pooled | 77.0% | 61.1% | 2.28 | 0.562 | 0.685 | 1.24% |
| gbdt_ctx+hybrid_infold | 77.0% | 61.1% | 2.29 | 0.558 | 0.684 | 1.24% |
| ext_zheng2026_rf | 74.1% | 52.7% | 2.72 | 0.496 | 0.600 | 6.41% |
| ext_zheng2026_gbdt | 74.9% | 54.0% | 2.56 | 0.518 | 0.596 | 9.43% |
| ext_sandwatch_gnn | 75.0% | 58.8% | 2.35 | 0.468 | 0.645 | 1.42% |

## Table XI — 2x2 Learner x Feature Cross & Proposed Models on Exact Table XI `otherbot` & `highfee`
### Control `otherbot`
| Variant | W-hit@1 | S-hit@1 | Mean Rank | AUPRC |
| :--- | ---: | ---: | ---: | ---: |
| gbdt_32feat | 76.2% | 38.5% | 4.46 | 0.424 |
| rf_32feat | 82.4% | 46.2% | 3.65 | 0.485 |
| gbdt_zheng_feat | 76.6% | 38.8% | 4.55 | 0.418 |
| rf_zheng_feat | 82.7% | 46.2% | 3.78 | 0.480 |
| GBDT + context | 81.4% | 44.3% | 3.79 | 0.477 |
| Hybrid (nested) | 83.5% | 46.2% | 3.84 | 0.461 |
| GBDT + ctx + Hybrid | 83.2% | 46.3% | 3.65 | 0.483 |
| GBDT + ctx + Hybrid (in-fold) | 83.2% | 46.6% | 3.64 | 0.478 |
### Control `highfee`
| Variant | W-hit@1 | S-hit@1 | Mean Rank | AUPRC |
| :--- | ---: | ---: | ---: | ---: |
| gbdt_32feat | 98.4% | 88.6% | 1.26 | 0.900 |
| rf_32feat | 98.6% | 87.8% | 1.35 | 0.888 |
| gbdt_zheng_feat | 98.5% | 88.5% | 1.27 | 0.902 |
| rf_zheng_feat | 98.6% | 87.0% | 1.41 | 0.884 |
| GBDT + context | 98.7% | 90.6% | 1.21 | 0.920 |
| Hybrid (nested) | 98.9% | 91.3% | 1.25 | 0.921 |
| GBDT + ctx + Hybrid | 98.9% | 91.7% | 1.17 | 0.929 |
| GBDT + ctx + Hybrid (in-fold) | 98.9% | 91.6% | 1.17 | 0.929 |
- Exact Table XI `otherbot` flip audit: pos=31.98% vs. neg=31.92% (zero leakage); mask-flip ensemble=83.0% W-hit@1, 45.7% S-hit@1, 0.479 AUPRC.

## Extended v5 Audits (RQ1-RQ4 TDSC Major Revision)
- RQ1 Jito tx_span=2: main 750/1146 (65.45%) vs. ctrl 56/80 (70.00%, Fisher p=0.465); MH OR=0.862.
- RQ2 BAM v5: debiased (rho=0.7074) -12.1% [-51.1, +43.8]; non-absorbing DID_M=+2.95 [+0.60, +5.95] (p=0.031); sec. failed_share=-1.12 pp (Holm p=0.017, placebo_95=[-1.20, -0.51]).
- RQ2 Confirmatory 756-case profile: n=756, tx_span=2: 34/756 (4.50%), median tx_span=249.5, pool_slot_swaps median=12.0, WSOL >=5x fee=95.12% (med 549.1x).
- RQ2 Confirmatory external RPC slippage (203 decoded): tx_span=2 20/33 (60.6%, <=0.1%: 57.6%) vs. tx_span>=3 17/170 (10.0%, CI [5.39, 15.34]), pop-weighted=12.28%.
- RQ2 SIMD/Alpenglow 5-tier ladder (corr swap_density=-0.6936, CEX vol=0.1664): M_exo failed=-6.57 pp (Holm 0.0000), priority=-1.13 pp (Holm 0.0004); Price-only=-7.09/-0.90 pp; No-swap-density=-5.54/-0.24 pp; Alpenglow M_exo failed=+5.34 pp (Holm 0.0104).
- RQ3 Welfare (SOL): Sc.B FM-AMM 400ms +164.53, Avg+arb +189.90, R4 k8 spam +24.57; Sc.C FM-AMM 400ms +160.11, R4 k8 spam -17.24; Cross-slot FM-AMM 400ms=90.14% (+141.39 SOL).
- RQ4 v5: hard+ fee_only=25.6%, without_fee=43.9%, gbdt_ctx=54.9%; 8.83M PU screening gbdt_ctx AUROC=0.952, AUPRC=0.121, Top-0.01% nom_prec=38.0%, unlabelled otherbot=30.0%, bot_sig=99.3%.
- RQ4 Post-940 zero-shot transfer (8,269,946 windows, 2,000 clusters): Top-0.01% otherbot=90.1% (5.00x bg), bot_sig=92.3%; AUROC early_att=0.895, unseen_p940=0.783, span2=0.478; band 1040-1084 otherbot=46.2% vs gbdt32 32.3%.
- RQ4 v4 Table X Logit-Space Ensemble (GBDT+ctx+Hyb.): std W-hit@1=89.2%, S-hit@1=76.1%, Rank=1.85, AUPRC=0.739; hard W-hit@1=76.8%, S-hit@1=61.0%, Rank=2.26, AUPRC=0.540; GBDT+context within-set softmax AUPRC=0.825 (std) / 0.717 (hard).
- v5.3 Closure Micro-Audits: BAM DID_M joiners zero=96.9% (4 pos cells = 95.1% num; drop top 3/5/10=+0.90/+0.16/-0.13); GBDT+cl.ctx(40) std=87.4%/73.8% (rk 1.96, AP 0.732), hard=76.3%/57.7% (rk 2.41, AP 0.544); R4 shuf Sc.B k2/k4/k8 NetW=+39.30/+30.24/+25.38 SOL, Sc.C k2/k4/k8 NetW=+10.82/-3.08/-9.23 SOL; FM-AMM 400ms revert-adj @0.01 SOL=+161.33/+158.55 SOL.

## Extended v6 Audits (Telemetry Provenance, Unified Common-Baseline Replay, Strict Ties & Rolling Cutoffs)
- RQ1 v6 Jito & Tier A: span 2-4 753/1205 (62.49%) vs. 57/180 (31.67%) (MH OR=0.862 [0.535, 1.388], std RD=-2.52 pp [-10.34, 5.3]); Tier A unique=298 (0/1165), boundary diff=-0.272 [-0.704, 0.16] (p=0.210).
- RQ2 v6 Clean BAM (0 forced zeros): Trillium 145-ep FE=+37.36% [-8.93, 107.18] (p=0.130), DID_M=+3.87 [-1.5378, 8.144] (p=0.105, LOVO=[2.4333, 4.8613]), CS pre24=+0.26; PDA 964+ FE=-2.08% [-35.83, 49.43] (p=0.922), DID_M=+3.02 [-0.0455, 6.5374] (p=0.082, LOVO=[1.9849, 3.5394]), CS pre24=-0.16.
- RQ2 v6 SIMD/Alpenglow Sensitivity (overlap 98.3% -> 0.0% lag-1): M_exo_lag1 Fail=-6.67 pp (Holm 0.0000), Prio=-1.23 pp (Holm 0.0013); Alpenglow Fail M_exo com=+5.23 (Holm 0.0914) vs sep=+5.34 (Holm 0.0104), lin com=-1.72.
- RQ3 v6 Unified Common-Baseline Sc.B: R1_spam=36.38% (Gain +33.28 SOL); R4_k8_shuf=35.35% (Gain [18.49, -9.65, 56.63]); R4_k8_det=35.72% (Gain [19.48, -8.46, 58.34]); FM-AMM 400ms=100.00% (Gain +131.13, c_miss 2%=+104.64); Avg+arb=99.96% (Gain +189.95).
- RQ3 v6 Unified Common-Baseline Sc.C: R1_spam=36.17% (Gain -6.27 SOL); R4_k8_shuf=33.11% (Gain [-24.57, -77.1, 22.06]); R4_k8_det=37.72% (Gain [-16.55, -72.82, 41.32]); FM-AMM 400ms=100.00% (Gain +128.71, c_miss 2%=+112.79); Avg+arb=99.96% (Gain +184.76).
- RQ3 v6 Stress Common-Baseline (Sc.B): Jitter Unif FM-AMM 200ms=94.86% (Gain +91.93, c2%=+61.53); Cross-slot FM-AMM 400ms=90.14% (Gain [108.0, 66.01, 167.74], c2%=+82.86) vs Avg=22.61% (Gain +17.71).
- RQ3 v6 Out-of-Sample Policy Learning (632 train -> 633 test, Sc.B): R1 past-global red=48.36% (Pi=26.23 vs full 48.11 SOL, 54.5% retained); R4 past-global red=47.96% (Pi=26.25 vs 50.40, 52.1%); Avg-FBA past-global red=76.73% (Pi=11.34 vs 44.22); FM-AMM=100.0% / 0.00 SOL.
- RQ4 v6 Strict Ties-as-Misses hard+ (327 common wal): ln1p Fee=6.4% / cl.ctx=50.0%; log10 Fee=14.8% / GBDT32=55.0% / cl.ctx=54.6%.
- RQ4 v6 Paired 8.83M Top-0.01% (883 alerts): GBDT32=338/883 (38.3%, 185 wal) vs cl.ctx(40)=326/883 (36.9%, 175 wal), diff=-12 [-31.0, 8.0]; Rolling cutoffs emerging W@1 (cl.ctx): 810=42.7%, 849=7.1%, 880=8.7%.
- RQ1 v6.2 Sampled-cluster boundary-vs-interior 95% CIs (/10^5 swaps): early_2000=+3.53 [-0.029, 7.097] (p=0.0519); exploratory_546=+1.22 [-3.629, 6.062]; confirmatory_2000=-0.07 [-0.679, 0.528].
- Local workstation single-pass benchmark (8 physical cores, 11.71 GiB RAM): 7 stages completed in 38.16 s wall-clock, max peak RSS=114.52 MiB (0.112 GiB).
- RQ1 v6.1 Same-pool cross-regime blinded audit (N=80, key SHA-256 verified): 3-class 73/80 (91.2%) kappa=0.792 [0.6466, 0.9195], binary kappa=0.865; Early HT TP=68.44% unan (70.08%-93.44%) vs. Late HT TP=3.66%-4.54% (BAM=1 0.38% vs. BAM=0 5.47%-6.83%); controls rejected: Late 20/20, Early 18/20.
- RQ1 v6.1 Overlap comparator audit (epochs 946-990, 3284 clusters, 17,438,835 swaps): 25-draw within-slot ratios: SolMEV=3.13x, Liu P2=1.90x, Heimbach H3=3.10x (all FAIL) vs. Heimbach Tight T=14/2.32=6.03x (PASS); Blinded N=30 disagreements: in-slot 8/10 unan reject, cross-slot 0/20 unan pos (kappa=-0.067).
- RQ2 v6.1 BAM-stratified b0/b1 & tight split: FE perm b1/b0 Trillium=1.205 (p=0.305), PDA=1.167 (p=0.364); tight tx_span=2: BAM=0 33/483 (6.83%) vs. BAM=1 1/266 (0.38%, Fisher p=1e-05).
- RQ2 v6.1 Confirmatory RPC slippage (tx v1, 379/379 found): BAM decode balance p=0.489; tight=60.61% (20/33), wide=9.21% (14/152, p=0.140 vs. contemp non-victims 4/99=4.04%); HT=12.24%, rho_slip=9.49%.
