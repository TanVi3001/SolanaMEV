# Response to Peer-Review Report (v1.0.0-tdsc → v2.0.0-tdsc)

**Manuscript:** *Slot by Slot: Empirical and Causal Measurement of MEV on Solana Across BAM, 200 ms Slots, and Alpenglow, With Counterfactual Replay of Mitigations*  
**Target Venue:** IEEE Transactions on Dependable and Secure Computing (IEEE TDSC)  
**Artifact Tag:** `v2.0.0-tdsc` (`https://github.com/TanVi3001/SolanaMEV`, verified 100% PASS on clean clone via `python scripts/verify_artifact.py`)  
**Overleaf Build:** 15 pages, **0 Errors, 0 Warnings, 0 Overfull `\hbox`**, 32/32 references in strict IEEE first-appearance order.

We thank the reviewer for an extraordinarily thorough, code-audited evaluation. Every single issue raised across RQ1–RQ4, theory, citations, and artifact reproducibility has been resolved through new verification code (`*_v2.py` preserving all 34/34 frozen `CODE.sha256` scripts intact), locked JSON evidence, regenerated vector graphics, and aligned manuscript prose. Below is our point-by-point response mapping each item (`REV-01` through `REV-12`) to exact commits, locked files, and manuscript sections.

---

## Wave 1 — P0 Critical Replay & Artifact Fixes

### REV-01: Unified Counterfactual Victim-Loss Formula & Outlier Verification (RQ3)
- **Reviewer critique:** `victim_loss()` in `m6_strict_r0_r4.py` valued lost tokens at the attacker-inflated price $p_{\mathrm{post}} = d_{\mathrm{in}} / q_1$, causing superlinear explosion when $q_1 \ll q_0$ (one single case produced 4,464.61 SOL out of 4,762.82 SOL = 93.7% of total R0 adaptive loss).
- **Resolution & Evidence:**
  - Implemented unified replay engine [`research/solana/replay/m6_replay_v2.py`](../research/solana/replay/m6_replay_v2.py) using the counterfactual unmanipulated price $L_v = (d_{\mathrm{in}}/q_0)(q_0 - q_1) = d_{\mathrm{in}}(1 - q_1/q_0)$ with an assertion enforcing $0 \le L_v \le d_{\mathrm{in}}$ on every swap (0 violations across all 1,265 rebuilt SOL cases).
  - Locked full results in [`research/solana/validation/evidence/rq3-v2-20261227/rq3_replay_v2_results.json`](../research/solana/validation/evidence/rq3-v2-20261227/rq3_replay_v2_results.json): observed R0 static loss drops from the inflated 2,232.98 SOL to **158.91 SOL** (largest single case **5.26 SOL** = 3.3%), and unified adaptive R0 baseline is **173.03 SOL** (ordinary-swap failure **2.06%**).
  - Dropping the top-1 or top-5 R0 cases shifts every mitigation reduction by **< 1.9 percentage points**; complete-case Scenario C (`1,230` cases, `166.14 SOL` R0) matches Scenario B within ~2 pp.
  - Updated `03_model.tex` (explicit formula), `05_causal.tex`, `06_eval.tex` (full-width **Table VIII** with 95% attacker-clustered bootstrap CIs), `07_discussion.tex`, `08_conclusion.tex`, and `paper.tex`.

### REV-02: Causal Multi-Copy Spam Attacker & Unified Strategy Grid (RQ3)
- **Reviewer critique:** `m6_spam_attacker.py` gave R1/R4 spam attackers a non-causal future oracle (`before_v` / `after_v`), used a different `alpha` grid than `m6_strict_real_limits.py`, omitted `v0 - 1` cross-batch front-running under R2, and caused a non-monotonic paradox where spam improved R2 reduction.
- **Resolution & Evidence:**
  - In `m6_replay_v2.py`, unified the `alpha` strategy grid (`{0, 0.1, ..., 8.0}`), R0 baseline (`173.03 SOL`), and slippage-limit draws across single-copy and spam regimes; allowed cross-batch front-running in batch $\max(0, v_0 - 1)$ under R2; replaced the future oracle with a **causal state-checking spam attacker** (entry executes on first landed copy; exit executes only if pool target-token reserve has dropped below post-entry reserve, confirming an intervening buy); and added a 10× congestion-fee sensitivity (50,000 lamports/copy).
  - **Locked results (`Table VIII`):** Single-copy adaptive reductions under real limits are **82.7%** (R1), **88.5%** (R4 $k=8$), and **17.9%–38.7%** (R2 50–400 ms); under causal spam, R1 drops to **32.0%** [28.0, 36.9] and R4 $k=8$ drops to **31.3%** [27.1, 36.8], while full-slot 400-ms R2 FBA retains **38.7%** [33.9, 45.0] (strictly monotonic, zero paradox; 50k congestion fee shifts reductions by ≤ 1.2 pp). Clarified Proposition 2 bounds single-copy attacker profit $\Pi^\star(R)$ (not victim loss).

### REV-03: 100% Clean-Clone Artifact Verification & `DEVIATIONS.md` Disclosure
- **Reviewer critique:** Four `.log` files referenced by `SHA256SUMS` were excluded by `.gitignore`, causing `verify_artifact.py` to fail on a clean clone; public release wording ("upon acceptance") conflicted with the public GitHub URL; `DEVIATIONS.md` was omitted from the manuscript.
- **Resolution & Evidence:**
  - Added `.gitignore` exception for the four `dualB_{hard,std}.log` files and committed them (commits `68bea3e`, `f755241`).
  - Verified `python scripts/verify_artifact.py` on a fresh `git clone --branch v2.0.0-tdsc` → **100% PASS (0 failures)** across `CODE.sha256` (8/8 + 26/26), Appendix B scripts (15/15), `paper/SHA256SUMS.txt` (15/15), and all 6 evidence `SHA256SUMS` manifests (37/37).
  - Harmonized public URL wording in `01_intro.tex` and summarized all operational deviations (`DEVIATIONS.md`) in Appendix B (`09_appendix.tex`).

---

## Wave 2 — RQ1 Detection & RQ2 Causal Audits

### REV-04: RQ1 Permutation Controls, Lemma 1, Algorithm 1 & Heimbach et al. [7] Comparison
- **Reviewer critique:** Frozen `evaluate_strict_rule.py` used 20-swap local label windows, 64-slot cluster order shuffles, and only 5 draws on extension/confirmatory bands; Algorithm 1 omitted multi-swap run grouping and WSOL-only fee deduction; Lemma 1 overstated exactness for cross-slot tiers; Table VI lacked Tier A `--` explanation and confirmatory band sizes.
- **Resolution & Evidence:**
  - Audited all 546 exploratory clusters with **25 draws of full-pool label permutation + true within-slot order permutation** ([`research/solana/validation/rq1_controls_v2.py`](../research/solana/validation/rq1_controls_v2.py) → [`wave2-v2-20261227/rq1_controls_v2.json`](../research/solana/validation/evidence/wave2-v2-20261227/rq1_controls_v2.json)): **every Pass/Fail verdict is 100% invariant** (dev `5.65×` Pass, holdout `6.48×` Pass, `741–779` `6.41×` Pass, `780–919` `6.40×` Pass, `920–1072` `2.67×` Fail).
  - Tightened **Lemma 1** strictly to same-slot sandwiches (verified `diff = 0` for `same_slot_adjacent` and `same_slot_distant`, while cross-slot tiers have boundary truncation and are excluded from main counts).
  - Updated **Algorithm 1** & Section IV-C to match code 100% (run grouping: `323/323` = 100.0% single-swap legs; WSOL fee deduction: `312/323` = 96.6%).
  - Added confirmatory band cluster/swap counts (`2,000/10.63M`, `2,381/13.14M`, `2,644/15.21M`, `2,975/11.95M`), Tier A `--` caption note, and explicit empirical comparison against multi-wallet/cross-slot heuristics comparable to [7] (fails order control across all spans, `53/644` = 8.2% all-three Jito bundle, `1.26%` vs `0.93%` control within 0.5% slippage limit).

### REV-05 & REV-06: RQ2 BAM Balance Test, Callaway–Sant'Anna, Rambachan–Roth, Stake-Matched Placebo & Full-Horizon Fig. 3
- **Reviewer critique:** Fig. 3 truncated `-102..-49` pre-adoption spikes; `756` vs `645` cases and `216/851` active leaders were unexplained; `all_strict_tiers` (`+5.3%`, $p=0.009$) was omitted; v1 uniform placebo was skewed (`-42.7%..+1.7%`); Assumption 1 lacked an empirical balance test; CS lacked bootstrap CIs and Rambachan–Roth bounds.
- **Resolution & Evidence:**
  - Ran full 10,000-cluster audit ([`research/solana/causal/rq2_confirm_v2_audit.py`](../research/solana/causal/rq2_confirm_v2_audit.py) → [`wave2-v2-20261227/rq2_confirm_v2_audit.json`](../research/solana/validation/evidence/wave2-v2-20261227/rq2_confirm_v2_audit.json)):
    - **Assumption 1 Balance Test** (`79,090` turns, `729` leaders): `419.1` (BAM) vs `423.0` (non-BAM) swaps/turn ($p = 0.737$); `log(swaps/turn)` $\beta = +0.0070$, SE `0.0167`, $p = 0.677$.
    - **Reconciliation:** `756` total cases (`50.93M` decoded swaps) vs `645` primary cases (`43.97M` known-BAM swaps; `111` cases = `14.7%` dropped in `16,726` unknown-BAM turns from current vote-account registry mapping; `216/851` = `25.4%` active leaders identify FE Poisson).
    - **All 3 BAM sensitivities reported transparently:** `unknown_as_0` `-8.8%` ($p=0.596$), `pooled` `-12.4%` ($p=0.385$), and **`all_strict_tiers` `+5.3%` (`[+1.3%, +9.4%]`, $p=0.009$, `135,594` cases)**.
    - **Callaway–Sant'Anna (999 validator-clustered bootstraps) + Rambachan–Roth bounds:** multi-epoch `[g-24, g-1]` post ATT `-0.22 / 10^5` (`[-0.90, +0.64]`, $p=0.587$, matching FE Poisson sign) with Rambachan–Roth bounds straddling zero at $\bar{M} = 0.5, 1.0, 2.0$; canonical `g-1` ATT `+0.37` (`[-1.31, +1.69]`, $p=0.621$).
    - **Five-stratum stake-quintile-matched placebo (999 draws):** median **`-1.4%`**, 95% **`[-38.5%, +55.0%]`**, share as extreme `0.704` (resolving v1 uniform skew).
    - **Regenerated Fig. 3** (`paper/figures/fig3_rq2_bam.pdf`) displaying the **full uncropped `-144` to `+125` horizon** comparing `pre24_mean` vs `canonical g-1`.

### REV-07: SIMD-0525 Multi-Signature Bias Audit & Separate-Step Check
- **Reviewer critique:** `priority_share` assumes 1 signature/tx; Eq. (4) forces a linear slope across 4 steps; `slot_time_fee_launch_analysis.py` was written post-extraction.
- **Resolution & Evidence:**
  - Audited **3,157 raw Solana blocks** (`1,119,522` ok non-vote txs across epochs `741–1064`) via [`research/solana/causal/rq2_simd_v2_audit.py`](../research/solana/causal/rq2_simd_v2_audit.py) → [`wave2-v2-20261227/rq2_simd_v2_audit.json`](../research/solana/validation/evidence/wave2-v2-20261227/rq2_simd_v2_audit.json): only **6.77%** multi-sig (mean **1.119** sigs/tx), bounding exact upward inflation of `priority_share` to **`+1.06` percentage points** (`91.13%` vs `90.07%`).
  - Separate-step pilot check (`187` clusters, `964–1072`) confirms monotonic declines across 300 → 250 → 200 ms (`priority_share` `91.60% → 90.84% → 88.03%`; `failed_share` `48.63% → 42.41% → 39.15%`, both 1020/1024 and 1053 steps negative at $p \le 0.037$). Explicitly disclosed post-extraction authoring in Section V-A and Appendix B.

---

## Wave 3 — RQ4 Nested CV, Ablations & External Baselines

### REV-08: Nested CV, 5-Fold Wallet-Disjoint Fee Ablation & Full Table IX Metrics
- **Reviewer critique:** Protocol B reused dev-selected neural epochs; fee ablation ran on non-wallet-disjoint dev/holdout; Table IX omitted set-level `hit@1` and mean rank, masking `otherbot` set-level drop (`39.0%`).
- **Resolution & Evidence:**
  - Expanded **Table IX** (`06_eval.tex`) to report **Wallet-macro `hit@1`, Set-level `hit@1`, Mean rank, and AUPRC** simultaneously across `std` (chance rank `10.98`) and `hard` (chance rank `9.37`), plus explicit reporting of `otherbot` (`76.1%` w-hit@1, **`39.0%`** set-level, rank `4.57`, AUPRC `0.418`) and `highfee` (`98.6%` / `88.6%` / `1.26` / `0.896`). Diagnosed the set-level divergence quantitatively: **top 5 attacker wallets generate 44.6% (`1,337/2,996`) of all sets** (top 10 = `54.8%`, median `3.0` sets/wallet).
  - Ran [`research/solana/fingerprint/m5v2_wave3_audit.py`](../research/solana/fingerprint/m5v2_wave3_audit.py) → [`wave3-v2-20261227/rq4_wave3_v2_audit.json`](../research/solana/validation/evidence/wave3-v2-20261227/rq4_wave3_v2_audit.json) on the 546-cluster dataset:
    - **Nested CV (inner 4-fold GroupKFold):** `std` Hybrid improves from `73.7%` (fixed dev-ep) to `75.1%` (`0.133 → 0.169` AUPRC); `hard` `69.4% → 65.3%` with `GBDT + Hybrid (nested)` achieving highest `hard` AUPRC (`0.317`).
    - **Exact 5-fold wallet-disjoint fee ablation:** `-23.8 pp` (`std`), `-22.9 pp` (`hard`), `-7.0 pp` (`otherbot`), `-7.9 pp` (`highfee`) wallet-macro `hit@1`.

### REV-09: Two External 2024–2026 Baselines & Objective Positioning
- **Reviewer critique:** Table IX lacked external 2024–2026 baselines, and Hybrid trailed `gbdt_ctx` on `hard` metrics.
- **Resolution & Evidence:**
  - Implemented and evaluated two external baselines on the exact same 5-fold wallet-disjoint splits (`m5v2_wave3_audit.py`):
    1. **Zheng et al. [10] (ASE 2026 Solana bot-fingerprint features, RF / GBDT):** `std` `78.2% / 74.2%` w-hit@1 (`0.278 / 0.255` AUPRC); `hard` `65.7% / 64.0%` (`0.257 / 0.262` AUPRC).
    2. **SandWatch-adapted [19] (ACM TWEB 2026 2-layer Bipartite Wallet–Pool GNN, nested CV):** `std` `75.9%` (`0.214` AUPRC); `hard` `67.6%` (`0.177` AUPRC).
  - `gbdt_ctx` outperforms both on `std` (`80.0%` w-hit@1, `33.3%` set-level, `0.350` AUPRC) and leads `hard` hit@1 (`68.6%` / `34.9%`), while `GBDT + Hybrid` achieves the highest AUPRC across both the 2,314-cluster benchmark (`0.774 / 0.618`) and `hard` nested CV (`0.317`). Repositioned Hybrid, `gbdt_ctx`, and `GBDT + Hybrid` objectively across Abstract, Intro, Section VI-E, Discussion, and Conclusion.

---

## Wave 4 — Documentation, References & Full Sync

### REV-10: Complete RQ4 Feature/Hyperparameter Inventory & RPC Slippage Coverage
- **Resolution:** Added exact RPC slippage decoding coverage (**1,433/1,507 victims = 95.1%**, **2,323/2,921 other swaps = 79.5%**, **3,756/4,428 total = 84.8%**), Scenario B imputation mechanics, and Scenario C complete-case numbers in Section VI-D (`06_eval.tex`), and enumerated all **32 window, 34 sequence, and 18 pool-context features** plus full **Transformer, Bipartite GNN, and GBDT** hyperparameters in Appendix B (`09_appendix.tex`).

### REV-11: Three Verified New References, Balanced [7] Discussion & Strict IEEE Order
- **Resolution:** Verified exact real metadata/DOIs/arXiv IDs and added:
  - **Canidio & Fritsch** (AFT 2023, `doi: 10.4230/LIPIcs.AFT.2023.24`) — cited in Section I, II-D, Table II, and Section V-B (Proposition 3).
  - **Zheng et al.** (`arXiv:2504.18055`, 2025) — cited in Section I, II-A, and VI-C (spam-driven Solana transaction failures).
  - **Liu et al.** (`arXiv:2612.13805`, 2026) — cited in Section I, II-A, Table II, and VII-A.
- Balanced framing of **Heimbach et al. [7]** across Sections I, II-A, Table II, and VII-A, empirically applied **Rambachan & Roth [30]**, and verified all **32/32 references** match strict IEEE first-appearance order (`0` missing, `0` uncited).

### REV-12: Full Overleaf–GitHub–Drive Synchronization & Verification
- **Overleaf:** All 12 modified files synced and compiled cleanly: **15 pages, 0 Errors, 0 Warnings, 0 Overfull `\hbox`**.
- **GitHub:** Synced on `main` (`d3ccbbd`), tagged `v2.0.0-tdsc`, and verified 100% PASS on a brand-new `git clone`.
- **Google Drive & Notion:** Final v2 bundle archived to Google Drive (`letanvi301@gmail.com`) and all 12/12 revision items marked **`Hoàn thành`** in Notion.
