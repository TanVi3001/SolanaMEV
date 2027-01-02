# Point-by-Point Response to Reviewer #1 (IEEE TDSC Major Revision — v6.4)

**Manuscript:** *Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay*  
**Authors:** Tan-Vi Le, Minh-Trong Tra, and Tuan-Dung Tran (UIT--VNUHCM; Corresponding Author: `dungtrt@uit.edu.vn`)  
**Synchronized Artifact & PDFs:** [https://github.com/TanVi3001/SolanaMEV](https://github.com/TanVi3001/SolanaMEV) (all 3 authors synchronized across local, Overleaf, GitHub `main`, and compiled PDFs: 19-page main manuscript + 6-page Supplemental Material, 0 errors / 0 warnings / 0 overfull `\hbox`).

---

We thank Reviewer #1 for an extraordinarily thorough, rigorous, and constructive review. Every statistical, methodological, and reproducibility critique was verified directly against our codebase and data. Below we summarize our complete, point-by-point revisions—including new large-scale HPC and archive RPC audits, two SHA-256 pre-committed blinded human adjudication studies, unified replay re-runs, and full sampling-frame restoration.

---

## 1. Construct Validity, Denominator Precision, Same-Pool Blinded Audit ($N=80$), and Jito Span Confounding

### Reviewer Comment
- Separate denominators for the 1,364 early cases, 90.4% slippage result (281 exploratory cases), and blinded $\kappa = 0.902$ (40 triplets) in Abstract & Conclusion.
- Repeat the blinded human audit on **same-pool** cases matched for activity, venue, and `tx_span`, spanning **both sides of the epoch-940 break** and **concealing BAM status**.
- Refine the Jito span-stratified analysis: report `753/1,205` vs. `57/180`, account separately for the `68` cases missing `tx_index`, and report a standardized risk difference with CI rather than claiming a proven Simpson reversal.

### Action Taken & Verified Evidence
1. **Explicit denominators everywhere:** Updated Abstract (`paper.tex`), Introduction (`01_intro.tex`), Section 6.2 (`06_eval.tex`), and Conclusion (`08_conclusion.tex`) so every validation statistic carries its exact sample denominator.
2. **Completed SHA-256 Pre-Committed Same-Pool Cross-Regime Blinded Human Audit ($N = 80$)** (`validation/rq1_v6_build_samepool_blind80.py`, `rq1_v6_export_samepool_excel.py`, `rq1_v6_score_samepool_blind80.py`; locked outputs `v6-20270101/samepool_blind_80_{blinded,summary,results}.json`, pre-committed key SHA-256 `ae83b941b239fd30...`):
   - **Design:** Four balanced arms ($N = 80$, seed `20270101`): 20 early strict cases (A1), 20 early same-pool matched controls (A2), 20 late strict cases (B1: 10 BAM, 10 non-BAM), and 20 late same-pool matched controls (B2: 10 BAM, 10 non-BAM). Controls were matched 1-to-1 on DEX venue (`40/40`), `tx_span` bin (`40/40`), BAM status (`20/20` late), and pool-activity bin (`39/40`), with `39/40` drawn from Tier-1 same-wallet same-pool non-strict round trips (`27` partial/unprofitable, `6` opposite-direction-mid, `5` multi-leg arbitrage, `1` same-slot distant) plus `1` opposite-direction different-wallet fallback. Epoch, slot, era, BAM status, leader, and detector labels were completely concealed.
   - **Inter-annotator agreement:** Two blinded annotators working independently (one author and one non-author annotator, both masked via the pre-committed SHA-256 key) achieved **91.2% (`73/80`)** 3-class agreement (**$\kappa = 0.792$**, 95% CI `[0.647, 0.920]`) and **94.8% (`73/77`)** binary agreement (**$\kappa = 0.865$**, `[0.712, 0.969]`; late 40: **97.5%**, $\kappa = 0.895$).
   - **Construct validity across regimes:** Horvitz--Thompson (HT) population-weighted precision across the `1,364` early strict cases reaches **68.4% unanimous** (`70.1%`--`93.4%` per annotator; `9/12` unanimous, `0/12` rejected on `tx_span = 2`), collapsing to **3.66% unanimous** (`3.66%`--`4.54%` per annotator) across the `749` known-BAM late cases (`5/6 = 83.3%` unanimous on tight `tx_span = 2` vs. **`0/14 = 0.0%`** [Wilson CI `0.0%--21.5%`] on wide `tx_span >= 3`).
   - **Same-pool control rejection:** Annotators unanimously rejected **`20/20` (100.0%)** non-strict late same-pool controls and **`18/20` (90.0%)** early same-pool controls (and `16/18` controls matched at `tx_span = 2`). Because `34/40` controls are non-profitable, opposite-direction, or fallback pairs rather than profitable same-direction round trips, we explicitly qualify this as *non-strict* control rejection across the manuscript and rely directly on the **`0/14` (`0.0%`, Wilson CI `0.0%--21.5%`)** confirmation rate among profitable wide late strict cases to quantify how often profitable same-pool round trips are incidental. Upon unblinding, the only two early controls unanimously flagged positive (`SPB_04`, `SPB_68`) were confirmed to be genuine 2-leg CPI-wrapped sandwiches (`ratio = 1.0`, `+0.0714` and `+0.0093` SOL) by one real sandwich bot excluded by our single-leg (`n_legs = 1`) rule—demonstrating both genuine on-chain inspection and transparent quantification of single-leg false negatives.
   - **BAM stratification:** Late HT human precision is **0.38%** on `BAM = 1` vs. **5.47%--6.83%** on `BAM = 0`.
3. **Jito span-stratified decomposition (`v6-20270101/rq1_v6_jito_and_boundary_ci.json`):** Updated Section 6.2 and Table S-I to report `753/1,205` (62.5%) within `tx_span in {2,3,4}` vs. `57/180` (31.7%) controls, `0/91` at `tx_span >= 5`, `28/68` missing `tx_index`, Mantel--Haenszel OR **`0.862`** (`[0.535, 1.388]`), and standardized risk difference **`-2.52 pp`** (`[-10.34, +5.30]`), removing all claims of a proven Simpson reversal.

---

## 2. Lemma 1 Run-History Condition, Unique Tier A Cases, and Modulo-64 Extrapolation CI

### Reviewer Comment
- Carry the run-history isolation condition into the preceding sentence in Section 4.1.
- Distinguish the `298` unique shift-0 Tier A cases from `1,165` comparisons across 4 shifts, and report a 95% CI for the boundary-vs.-interior rate difference.

### Action Taken & Verified Evidence
- Updated Section 4.1 (`04_pipeline.tex`), Section 6.2 (`06_eval.tex`), and Supplemental Table S-I (`supplemental.tex`), backed by `v6-20270101/rq1_v6_jito_and_boundary_ci.json`:
  - Explicitly qualified the sentence preceding Lemma 1 with run-history isolation, and added a concrete worked run-history example inside `scripts/reproduce_fixture.py` (RQ1 check).
  - Separated **`0/298` unique shift-0 Tier A cases** from **`0/1,165` comparisons across 4 shifts** `{0, 8, 16, 32}`.
  - Added paired boundary-vs.-interior rate-difference 95% CIs across ALL audited slices: **2,000 early clusters `+3.53 [-0.03, +7.10]` per $10^5$ swaps ($p = 0.052$; pooled 16.54 vs. 13.89)**, 546 exploratory (`+1.22 [-3.63, +6.06]`, $p = 0.622$), 2,000 confirmatory (`-0.08 [-0.68, +0.53]`, $p = 0.806$), and 39 unbroken Tier A ranges (`-0.272 [-0.704, +0.160]`, $p = 0.210$), and accordingly softened the periodicity wording in Section 4.1 and Supplemental Section S.1.2 to *"finds no statistically significant 64-slot periodicity at $\alpha = 0.05$"* while explicitly flagging the wide early-sample interval and bounding full-epoch generalization by sample-specific boundary-difference intervals.

---

## 3. Novelty Narrowing (Table 1) & Direct Overlap Comparison vs. Liu et al. [8] and Heimbach et al. [7] (Epochs 946--990)

### Reviewer Comment
- Narrow Table 1 (`CC` and `CI` columns) and Sections 2.1/2.5 to recognize Liu et al.'s intent filter & validator-shift permutation test and Heimbach et al.'s descriptive era analysis.
- Directly compare SolMEV, Liu et al. [8], and Heimbach et al. [7] on the `946--990` overlap without disadvantaging comparators via unscaled continuous-history thresholds, decompose losses (decoding vs. wallet restriction vs. adjacency/cross-slot), evaluate the same within-slot permutation gate, and examine a blinded sample of disagreements.

### Action Taken & Verified Evidence
1. **Table 1 & Section 2 narrowed (`02_related.tex`):** Defined `CC` explicitly as *within-slot chance-controlled detection*, updated Liu [8] (`CC = --`) and Heimbach [7] (`CI = --`), and corrected the Zheng et al. [9] description to reflect human, bot, and unknown accounts.
2. **Head-to-Head Overlap Comparison on Epochs 946--990 (`3,284` clusters, `17.44M` interior swaps, `0.811%` slot sampling fraction)** (`validation/rq1_v6_compare_liu_heimbach_946_990.py`, locked in `v6-20270101/rq1_v6_compare_liu_heimbach_946_990.json`, integrated into Section 6.2 & Table S-I):
   - **Cluster-scaled thresholds:** Scaled entity thresholds to `n_min = 2` (plus full sensitivity ladder `n_min in {1, 2, 3, 5, 10, 100}`).
   - **Agreement & loss decomposition:** SolMEV's `190` same-slot cases (`750` distinct pool--victim swaps) are **100.0%** recovered by Liu P1 (`299,003` shape), **54.3%** by Liu P2 (`2,198` cases, `255` entities), **85.9%** by Heimbach H1 (`124,510`), and **78.1%** by Heimbach H3 (`13,043`, `628` entities). Cross-slot spans (`> 0` slots) explain **87.4%** of Liu P2 (`1,921/2,198`) and **94.9%** of Heimbach H3 (`12,384/13,043`) missed by SolMEV; the single-wallet restriction accounts for **`0` in-slot cases** in either filtered comparator (`0/277` in-slot Liu P2 and `0/659` in-slot Heimbach H3; `0/2,198` and `0/13,043` total, vs. `123/299,003` Liu P1 and `15/124,510` Heimbach H1 before bot filtering); adjacency gap (`> 5` swaps) explains `136` Liu P2 and `349` Heimbach H3 cases; and multi-leg decoding accounts for just `1` case each.
   - **Identical 25-draw within-slot order-permutation gate (evaluated on same-slot subsets):** SolMEV (`190` vs. `60.72` = **`3.13x`**), same-slot Liu P1 (`0.64x`), same-slot Liu P2 (`232/2,198` vs. `122.32` = **`1.90x`**), same-slot Heimbach H1 Wide (`1.22x`), and same-slot Heimbach H3 (`533/13,043` vs. `171.96` = **`3.10x`**) **ALL fail the $5\times$ gate** (while cross-slot spans comprise `87.4%--94.9%` and are audited separately via blinded adjudication)—**only Heimbach Tight `T` (`tx_span = 2`, `14` vs. `2.32` = `6.03x`) clears $5\times$**.
   - **Pre-committed blinded $N = 30$ disagreement audit** (`v6-20270101/disagree_946_990_results.json`, key SHA-256 `e79817ff...`): On 10 wide in-slot SolMEV-only cases, annotators agreed **80% (`8/10` unanimous reject)**; on 20 cross-slot (`1--8` slot) disagreements (`10` Liu P2, `10` Heimbach H3), annotators achieved **`0/20` unanimous positives** (`30%` raw agreement, overall $\kappa = -0.067$: `0/20` conservative vs. `14/20` permissive, `6/20` rejected), empirically confirming high human adjudication ambiguity on cross-slot Solana brackets.

---

## 4. RQ2 BAM Telemetry Provenance, Unified $\mathrm{DID}_M$, BAM-Stratified $b_0/b_1$, 3D Calibration Uncertainty, and Contemporary Post-940 Slippage

### Reviewer Comment
- Withdraw the hard `-51.1%` exclusion claim; estimate $b_0, b_1$ separately by BAM status on the exact analysis sample, vary differential detection $\gamma_1/\gamma_0$, and carry calibration uncertainty into the intervals.
- Reconcile the `176` vs. `129` $\mathrm{DID}_M$ switcher discrepancy (`+2.95` vs. `+3.02`), use one unified transition panel, report untrimmed estimates + LOVO ranges without post-hoc outlier deletion.
- Explain wide-case selection in the confirmatory slippage audit, report coverage/decode balance by BAM and venue, report attacker-clustered uncertainty for the 6 tight attackers, and obtain contemporary post-940 non-victim controls.

### Action Taken & Verified Evidence
1. **Telemetry provenance & zero forced pre-964 zeros (`causal/rq2_v6_bam_audit.py`, `v6-20270101/rq2_v6_bam_audit.json`, Fig. 4, Table 7, Table S-II):**
   - Documented that on-chain `ValidatorHistory` `bam_raw` was 100% `unknown` during epochs 940--963 and activated at epoch 964. Rebuilding Eq. (3) with **zero forced pre-964 zeros** finds no statistically significant BAM reduction (with wide CIs) across both per-swap and unweighted per-scheduled-turn specifications: continuous 145-epoch Trillium (`+37.4%` per-swap `[-8.9%, +107.2%]`, $p = 0.130$; **`+35.9%` per-turn `[-9.3%, +103.6%]`, $p = 0.137$**), post-964 on-chain PDA (`-2.1%` per-swap `[-35.8%, +49.4%]`, $p = 0.923$; **`-4.9%` per-turn `[-37.2%, +44.0%]`, $p = 0.813$**), and left-censored-excluded subpanels (`+20.5%` / `+17.8%` Trillium; `-13.6%` / `-13.9%` PDA). Secondary diagnostic checks (Assumption 1 balance on 79,071 post-964 PDA turns, disconnect endogeneity on 15,153 PDA cells, and trade-size / high-uptime FE Poisson on the legacy 103k panel) are explicitly scoped and documented as a limitation in Section 7.2 rather than extrapolated to the Trillium 145-ep panel.
   - **Unified untrimmed $\mathrm{DID}_M$ + LOVO:** Removing the 47 forced-zero epoch $963\to964$ transitions fully reconciles the panels without post-hoc trimming: Trillium 145-ep (42/24 cells) gives **`+3.87 [-1.54, +8.14]`** ($p = 0.105$, LOVO `[+2.43, +4.86]`); PDA 964+ (129/51 cells) gives **`+3.02 [-0.05, +6.54]`** ($p = 0.082$, LOVO `[+1.98, +3.54]`). Legacy provenance (`176` joiners, `+2.95 [+0.52, +5.93]`) is retained transparently in Table S-II.
2. **BAM-stratified $b_0/b_1$ & 3D joint calibration-uncertainty bootstrap (`causal/rq2_v6_bam_stratified_b0_b1.py`, `v6-20270101/rq2_v6_bam_stratified_b0_b1.json`, Section 5.1.1, Section 6.3.1, Table S-II):**
   - Withdrew the hard `-51.1%` exclusion claim completely.
   - Aligned 25-draw per-turn within-slot permutations to all 3 FE turn panels: direct FE Poisson on permuted background gives $b_1/b_0 = \mathbf{1.205}$ (`[0.844, 1.721]`, $p = 0.305$) on Trillium, $\mathbf{1.167}$ (`[0.836, 1.630]`, $p = 0.364$) on PDA 964+, and $\mathbf{1.059}$ (`[0.792, 1.415]`, $p = 0.699$) on legacy.
   - 499-draw validator-clustered joint bootstraps co-resampling permutation draws yield wide true-effect intervals at $\gamma_1/\gamma_0 = 1.0$ (`+44.8% [-22.6%, +141.5%]` Trillium; `-9.8% [-72.3%, +61.5%]` PDA; `-14.2% [-64.5%, +32.4%]` legacy) and even wider bounds across the 3D grid $\gamma_1/\gamma_0 \in \{0.8, 0.9, 1.0, 1.1\}$.
   - **Tight `tx_span = 2` BAM decomposition:** Across `749` known-Trillium confirmatory cases, tight `tx_span = 2` cases concentrate descriptively (unadjusted for validator/epoch FE) on non-BAM turns: **`33/483` (6.83%)** on `BAM = 0` vs. **`1/266` (0.38%)** on `BAM = 1` (unadjusted case-level Fisher $p = 10^{-5}$; `34` cases across just `6` attackers, leaving validator-level causal inference on this residual underpowered).
3. **100%-Retrieved Confirmatory RPC Slippage Coverage & Contemporary Post-940 Non-Victims (`validation/rq2_v6_slippage_coverage_and_controls.py`, `v6-20270101/rq2_v6_slippage_coverage_and_controls.json`, Section 6.3.1, Table S-II):**
   - Diagnosed why v5 missed late non-victims (Solana Transaction Version 1 returned `-32015` under `maxSupportedTransactionVersion: 0`). Upgrading to `maxSupportedTransactionVersion: 1` achieved **100.0% RPC retrieval (`379/379` unique transactions found; 5 shared signatures across the 384 sampled swaps/cases)** across exhaustive tight (`34/34`, `33` decoded), pre-specified stratified wide (`200/722`, `152` decoded), and contemporary post-940 same-slot/same-pool non-victims (`150/150`, **`99` decoded = 66.0%**).
   - **Coverage balance:** Decode rates are balanced by BAM (`BAM=1` `82.7%` vs. `BAM=0` `78.3%`, $p = 0.489$) and reported transparently by venue (`PumpSwap` `83.4%`, `DAMM v2` `61.7%`, $p = 0.0022$) and epoch band.
   - **Contemporary calibration:** Contemporary post-940 non-victims hit $\le 0.5\%$ of limit in **`4/99` (4.04%, CI `[0.98%, 8.16%]`)**; wide `tx_span >= 3` victims sit at **`14/152` (9.21%, `[4.48%, 15.57%]`, $p = 0.140$ vs. non-victims)**; tight `tx_span = 2` victims hit **`20/33` (60.61%, 6 attackers, clustered CI `[0.0%, 88.5%]`; attacker-clustered tight-vs-wide diff `+51.4 pp [-10.3, +79.5]`, $p = 0.180$)**. HT post-stratified victim proximity (**`12.24%`** vs. **`4.04%`** contemporary non-victims) yields contemporary mixture purity **$\rho_{\text{slip}} = 9.49\%$** under early-era 90.4% true-attack sensitivity (or **14.5%** under the late tight 60.61% rate, with wide 6-attacker uncertainty), broadly consistent with our blinded human HT purity (`3.66%--4.54%`).

---

## 5. RQ2 SIMD-0525 & Alpenglow: Association Framing, Zero-Overlap Lag-1 Binance Controls, and Trend Functional-Form Sensitivity

### Reviewer Comment
- Carry "association" framing into Abstract & Conclusion; fix the median-date Binance description; test lagged zero-overlap market controls and linear/quadratic/cubic/calendar trends; show both common-slope (`+5.23`, $p = 0.091$) and separate-step (`+5.34`, $p = 0.010$) Alpenglow estimates in Table 7 and correct Fig. 5.

### Action Taken & Verified Evidence
- Built and ran `causal/rq2_v6_simd_sensitivity.py` (`v6-20270101/rq2_v6_simd_sensitivity.json`), regenerated Fig. 5 (`scripts/plot_paper_figures.py`), and updated Abstract, Intro, Section 5.1.2, Section 6.3.2, Table 7, Table S-III, and Conclusion:
  - Corrected the Binance control description to epoch-averaged distinct UTC dates (`mean 2.61 dates/epoch`, `98.3%` adjacent overlap) and added strict zero-overlap lag-1 pre-epoch controls (`M_exo_lag1`, `0.0%` overlap): SIMD-0525 associations remain invariant at **`-6.67 pp`** failed-tx share and **`-1.23 pp`** priority-fee share (Holm $p \le 0.0013$) across linear, quadratic, cubic, and calendar trends.
  - Table 7, Fig. 5, and text now report both common-slope (`+5.23 pp`, Holm $p = 0.091$) and separate-step (`+5.34 pp`, Holm $p = 0.010$) Alpenglow failure estimates alongside linear (`-1.72 pp`) and cubic (`+7.55 pp`) sensitivity, framing Alpenglow's failure shift strictly as trend-sensitive while noting its launch drop (`-5.51` to `-7.33 pp`) stays negative across all 10 specifications.

---

## 6. RQ3 Unified Single-Run Common-Baseline Replay, Opportunity Costs, Out-of-Sample Policy Learning, and Recent Literature

### Reviewer Comment
- Evaluate all rules in **one unified run** against a **common adaptive R0 baseline**, separating incremental attack harm from common-baseline user execution gain, reporting victim fill transitions, lost/new fills, and missed-fill opportunity costs ($c_{\mathrm{miss}}$).
- Keep Scenario, merge rule, seeds, and CIs strictly paired; reconcile deterministic vs. shuffled lane merges; distinguish `1,507` victim observations from `1,486` distinct signatures.
- Clarify Remark 2's searcher information set and finite-grid optimality, test a past-to-future learned policy, and cite Bartoletti et al. (2025) and BlindPerm (OPODIS 2025).

### Action Taken & Verified Evidence
1. **Unified single-run common-baseline harness (`replay/m6_replay_v6_unified_welfare.py`, `v6-20270101/rq3_v6_unified_welfare.json`, Tables 8--9, Fig. 6, Table S-IV):**
   - Re-ran all rules on `1,265` Sc.B / `1,230` Sc.C cases (`1,507` victim observations, `1,486` distinct signatures) in one unified run (`30` selection + `60` evaluation draws), diagnosing and fixing our earlier `make_r4_order` labeling reversal via explicit `shuf` vs. `det` lane-merge parameterization (paired `det - shuf = +0.37 pp [-0.26, +1.22]`).
   - Separated incremental attack harm from **common-baseline filled-both user gain** vs. adaptive R0 (`Table 8`, 1,265 cases; strictly distinguished from the `Comm.` common-sample harm-reduction column, while complete-case `Scenario C` in `Table 9` across 1,230 explicit-limit cases verifies identical common-baseline welfare conclusions across every rule): R1 spam (`36.4% / 36.2%`, `+33.3 / -6.3 SOL`) and R4 $k=8$ (`35.4% / 33.1%`, `+18.5 [-9.7, +56.6] / -24.6 [-77.1, +22.1] SOL`, CIs straddling zero) vs. **FM-AMM 400 ms** (`100.0%`, **`+131.13 / +128.71 SOL`**, `191 / 158` lost victim fills, retaining **`+104.6 / +112.8 SOL`** at `c_miss = 2%` and **`+64.9 / +88.9 SOL`** at `c_miss = 5%` opportunity cost across all net lost volume) and Avg-FBA + 50% arb (`99.96%`, `+189.95 / +184.76 SOL`).
   - Re-ran jitter and cross-slot stress tests under the exact same common-baseline metric (`replay/m6_replay_v6_stress_common_baseline.py`, `v6-20270101/rq3_v6_stress_common_baseline.json`): FM-AMM retains **`+91.93` to `+108.00 SOL`** (`+61.5` to `+82.9 SOL` at `c_miss = 2%`).
2. **Remark 2 information set, out-of-sample policy learning & citations (`replay/m6_replay_v6_outofsample_policy.py`, `v6-20270101/rq3_v6_outofsample_policy.json`, Section 2.4, 5.2, 6.4, `bib.tex`):**
   - Added the requested citations [36] BlindPerm (OPODIS 2025) and [37] Bartoletti et al. (arXiv:2510.14480), additionally incorporated [38] Marsh & Landers (Frontiers in Blockchain 2026) on MCP priority/duplicate spam rules, and updated `jito2025bamlaunch` [13] to Jito Foundation's dated September 2025 mainnet roundup.
   - Explicitly stated the searcher's case-level information set and finite-grid lower-bound interpretation in Section 5.2.
   - Fitted global & pre-slot-observable policies strictly on the first `632` chronological cases and tested on the later `633` cases: past-global R1 (`48.4%` red, `54.5%` profit retained) and R4 (`48.0%`, `52.1%` retained) remain potent, Avg-FBA drops 74% (`76.7%` red), while FM-AMM 400 ms remains **`100.0% / 0.00 SOL`** across all regimes.

---

## 7. RQ4 `hard+` Binning/Ties, Paired 8.83M Budgets, Rolling Cutoffs, and Inner-CV Documentation

### Reviewer Comment
- Reconcile `ln1p` 3-bin vs. `log10` 4-bin `hard+` conventions, report both strict ties-as-misses and fractional tie credit on identical sets, check cross-fold negative reuse, align wallet-macro vs. set-average chance baselines, report paired CIs & distinct wallets at 8.83M screening budgets, separate nominal precision from unlabelled `otherbot` overlap, distinguish 3-fold tree vs. 4-fold neural inner CV, and report point-in-time rolling cutoffs by wallet.

### Action Taken & Verified Evidence
- Built and ran `fingerprint/rq4_v6_hardplus_pu_rolling_audit.py` (`v6-20270101/rq4_v6_hardplus_pu_rolling.json`), updated Section 4.4, Section 6.5, Tables 10--11, and Table S-IV:
  - Evaluated both `ln1p` 3-bin (2,731 sets, wallet/set chance `16.9% / 14.0%`, reuse `7.49%`) and `log10` 4-bin (2,838 sets, chance `12.2% / 11.0%`, reuse `10.02%`) on 327 common wallets under both tie rules: strict ties-as-misses `fee_only` drops to **`6.4% / 14.8%`** while `GBDT-32` retains **`49.5% / 55.0%`** and `GBDT+cl. ctx (40)` retains **`50.0% / 54.6%`** (`no-fee 27`: `45.3% / 47.3%`).
  - Reported paired fixed-hyperparameter wallet-bootstrapped differences at 8.83M budgets (`Top-0.01%`, 883 alerts: `GBDT-32` `338` windows / `185` wallets = **`38.3%`** nominal vs. `cl.ctx(40)` `326` / `175` = **`36.9%`** nominal, diff `-12 [-31, +8]` windows, `-10 [-19, -2]` wallets), keeping nominal precision strictly separated from the inner-CV-tuned PU audit (`cl.ctx(40)` `336/883 = 38.0%` nominal, with `164/547 = 30.0%` unlabelled `otherbot`; `GBDT-32` `344/883 = 39.0%`, `138/539 = 25.6%` `otherbot`).
  - Evaluated strict point-in-time rolling cutoffs (`810 -> 849 -> 880`): unseen emerging wallets drift from **`46.4% / 42.7%`** (`GBDT-32` / `cl. ctx (40)`; `22` wallets, `878` sets) down to **`8.2% / 7.1%`** (`6` wallets, `209` sets) and **`6.8% / 8.7%`** (`2` wallets, `69` sets), clearly separated from post-940 transfer (`0.478` AUROC on 6 tight wallets).
  - Documented 3-fold tree vs. 4-fold neural inner CV in Section 4.4, Table 10, and Supplemental Section S.2.2.

---

## 8. Reproducibility, `bands -> groups` Bug Fix, Table 5 Separation, Workstation Benchmark, and Ethics Reconciliation

### Reviewer Comment
- Restore missing sampling exclusion inputs (`m2-02/*.json` and epoch configs), release realized 10k window lists & inclusion probabilities, and provide de-identified fixtures reproducing one check per RQ.
- Fix `rq2_bam_v5_nonabsorbing_attenuation.py` reading `bands` instead of `groups` and stop on schema mismatch.
- Separate raw archive transfer, retries, and peak storage in Table 5 and document a real 8-core / 32-GB run before promising that configuration in S.2.
- Reconcile Section 7.3 with public transaction links in blinded worksheets, and synchronize 3 authors across all PDFs and repo files.

### Action Taken & Verified Evidence
1. **Sampling frame, inclusion probabilities & RQ1--RQ4 fixtures restored:** Restored all **332 original sampling configs & exclusion inputs** (`m2-02/`, `rq2-20261213/`, `early-20261215/`), released `rq2_confirm_realized_windows_10k.csv.gz` (`10,000` realized clusters with explicit per-epoch inclusion probability column **`inclusion_prob_within_epoch`** = $n_e/N_e$, range `0.00977778`--`0.01244444`, matching the per-window **`sampling_probability`** field in both `rq2-confirm-source-windows.json` and `early-source-windows.json`), verified bit-exact SHA-256 reconstruction of BOTH `build_rq2_confirm_plan.py` (10k) and `build_early_plan.py` (2k), and expanded `scripts/reproduce_fixture.py` to execute one end-to-end check per RQ (**RQ1 + RQ2 + RQ3 + RQ4**).
2. **Strict `groups` parsing fix:** Fixed `causal/rq2_bam_v5_nonabsorbing_attenuation.py` lines 428--445 to strictly read `rq1_full["groups"]`, require all 4 confirmatory keys, and `raise ValueError` on any schema mismatch (zero hard-coded fallback).
3. **Table 5 separation & verified workstation benchmark (`scripts/benchmark_workstation_repro.py`, `v6-20270101/workstation_repro_bench_v6.json`, Section 6.1, Table 5, Supplemental S.2, `README.md`):**
   - Explicitly separated raw Old Faithful CAR transfer (`~185 GB`, `<= 3x` retry) and peak derived Parquet storage (`< 200 GB`) into a dedicated non-compute header block in Table 5.
   - Executed a timed single-pass local benchmark on **8 physical CPU cores with 11.71 GiB RAM** (strictly tighter than 8-core/32-GB): all 7 stages (`1` SHA-256 verification, `2` bit-exact 10k confirmatory plan rebuild, `3` bit-exact 2k early plan rebuild, `4` RQ1--RQ4 fixture replay, `5` Tables 6--11 regeneration, `6` vector Figs. 3--6 rendering, and `7` full 1,265-case RQ3 out-of-sample policy replay) complete in **38.16 s** with **114.52 MiB peak RSS**—while transparently reporting that full 10k confirmatory post-processing from raw CAR slices was measured on a **16-CPU, 64-GB** Slurm node (Table 5).
4. **Ethics, ledger-linkability scope & 3-author sync:** Reconciled Section 7.3 (`07_discussion.tex`) to explicitly state what a reader can link back to the public ledger: readers can inspect the **`150` audited triplets** (`40` short-span in `v3-20261228/blind_shortspan_40_for_human.csv`, `80` same-pool in `v6-20270101/samepool_blind_80_blinded.json`, and `30` comparator disagreements in `v6-20270101/disagree_946_990_blinded.json`) on-chain via their `solscan_tx1`/`solscan_tx2_mid`/`solscan_tx3` transaction links and pre-committed SHA-256 keys solely to verify rubric agreement (never naming validators or operators), whereas all main analysis panels, wallet-recognition scores, and de-identified fixtures (`fixtures/v6_mini_fixture/`) release only anonymized/aggregated records. Synchronized `README.md`, `paper/README.md`, `reproduce_tables.py`, `plot_paper_figures.py` (bit-exact `CreationDate=None`), `verify_artifact.py` (`80/80`, `34/34` frozen `CODE.sha256`, `20/20` `paper/SHA256SUMS.txt` covering `paper.pdf`, `supplemental.pdf`, `RESPONSE_LETTER_TDSC_v6.4.md`, LaTeX sources, and figures, `19/19` `v6-20270101/`, `0` failures), and compiled 3-author PDFs across all channels.
