# SolMEV — Locked Revision v2.0.0-tdsc Empirical Summary (2026-12-27)

This manifest locks all post-review empirical audits and revisions (`REV-01` through `REV-12`) alongside the frozen v1 pre-registered evidence (`CODE.sha256` 34/34 intact).

## 1. Wave 1 — RQ3 Unified Counterfactual Replay (`rq3-v2-20261227/rq3_replay_v2_results.json`)
- **Formula:** Counterfactual input-unit loss $L_v = d_{\mathrm{in}}(1 - q_1/q_0) \le d_{\mathrm{in}}$ (0 assertion violations across all 1,265 rebuilt SOL cases, 371 attackers).
- **RPC Slippage Coverage (`limits.json`):** 1,433 / 1,507 victims (95.1%) and 2,323 / 2,921 other ordinary swaps (79.5%), totaling 3,756 / 4,428 swaps (84.8%).
- **Observed R0 Static Loss:** `158.91 SOL` (largest single case `5.26 SOL` = 3.3%).
- **Unified Adaptive R0 Baseline (Scenario B):** `173.03 SOL`, ordinary-swap failure `2.06% [1.36, 3.17]`.
- **Single-Copy Adaptive (Real Limits, Scenario B):**
  - `R1 random`: `82.7% [80.9, 85.0]` (ord. fail `9.30%`)
  - `R2 FBA 50 / 100 / 200 / 400 ms`: `17.9% / 21.7% / 26.1% / 38.7%` (allowing $v_0-1$ cross-batch front-run; ord. fail `6.55%–9.89%`)
  - `R3 leader penalty`: static `33.1% [15.6, 48.6]` (48/1,264 leaders flagged), adaptive evasion `6.3%`
  - `R4 MCP k=2 / 4 / 8`: `53.7% / 77.3% / 88.5% [88.0, 89.0]` (ord. fail `7.22%–8.16%`)
- **Causal Multi-Copy State-Checking Spam (5,000 lamports/copy, zero future oracle):**
  - `R1`: `32.0% [28.0, 36.9]` (ord. fail `11.58%`)
  - `R4 MCP k=2 / 4 / 8`: `28.2% / 31.4% / 31.3% [27.1, 36.8]` (ord. fail `10.16%–11.02%`)
  - `R2 FBA 50 / 100 / 200 / 400 ms`: `17.4% / 20.1% / 25.6% / 38.7% [33.9, 45.0]` (monotonic, zero paradox)
- **Robustness:** Drop top-1/top-5 R0 shifts all rules < 1.9 pp; Scenario C complete-case (1,230 cases, `166.14 SOL` R0) gives R1 `81.5%`, R4 $k=8$ `87.5%`, R2 400 ms `36.4%`; 50,000-lamport congestion fee shifts causal spam by ≤ 1.2 pp.

## 2. Wave 2 — RQ1 & RQ2 Audits (`wave2-v2-20261227/`)
- **RQ1 25-Draw Full-Pool Label & True Within-Slot Order Audit (`rq1_controls_v2.json`, 546 clusters):**
  - All Pass/Fail verdicts 100% invariant: dev `5.65x` (Pass), holdout `6.48x` (Pass), `741-779` `6.41x` (Pass), `780-919` `6.40x` (Pass), `920-1072` `2.67x` (Fail).
  - Run grouping: `323/323` (100.0%) single-swap legs; WSOL fee deduction `312/323` (96.6%); Lemma 1 boundary check `diff = 0` for `same_slot_adjacent` and `same_slot_distant`.
- **RQ2 BAM Audit (`rq2_confirm_v2_audit.json`, 10,000 confirmatory clusters):**
  - Total cases `756` (`50.93M` decoded swaps) vs known-BAM primary `645` (`43.97M` swaps, `103,066` turns, `851` leaders; `111` cases / `14.7%` dropped in `16,726` unknown-BAM turns; `216/851` = `25.4%` active leaders in FE Poisson).
  - Assumption 1 Balance Test (`79,090` turns, `729` leaders): `419.1` vs `423.0` swaps/turn (`p = 0.737`), `log(swaps/turn)` $\beta = +0.0070$ (`p = 0.677`).
  - Callaway–Sant'Anna (999 validator-clustered bootstraps): `pre24_mean` ATT `-0.216 / 10^5` (`[-0.900, +0.640]`, `p = 0.587`), Rambachan–Roth `Mbar=1.0` `[-1.048, +0.788]`; canonical `g-1` ATT `+0.374` (`[-1.306, +1.692]`, `p = 0.621`).
  - True Stake-Quintile-Matched Placebo (5 strata, 999 draws): median `-1.4%`, 95% `[-38.5%, +55.0%]`, `share_as_extreme = 0.704`.
  - All 3 pre-registered BAM sensitivities: `unknown_as_0` `-8.8%` (`p = 0.596`), `pooled` `-12.4%` (`p = 0.385`), `all_strict_tiers` `+5.3%` (`[+1.3%, +9.4%]`, `p = 0.009`, `135,594` cases).
- **RQ2 SIMD-0525 Audit (`rq2_simd_v2_audit.json`):**
  - Multi-sig audit on `3,157` raw blocks (`1,119,522` ok non-vote txs): `6.77%` multi-sig, mean `1.119` sigs/tx, exact upper-bound inflation **`+1.055 pp`** (`91.13%` vs `90.07%`).
  - Separate-step pilot (`187` clusters, `964-1072`): monotonic decline 300→250→200 ms (`priority_share` `91.60%→90.84%→88.03%`, `failed_share` `48.63%→42.41%→39.15%`; steps `1020/1024` and `1053` both $p \le 0.037$).

## 3. Wave 3 — RQ4 Nested CV, 5-Fold Fee Ablation & External Baselines (`wave3-v2-20261227/rq4_wave3_v2_audit.json`)
- **2,314 Pooled Clusters Concentration:** Top-1 wallet = `476` sets (`15.9%`), Top-5 = `1,337` (`44.6%`), Top-10 = `1,642` (`54.8%`), median `3.0` sets/wallet (`std` chance rank `10.98`, `hard` chance rank `9.37`).
- **Nested CV Audit (546 clusters):** `std` Hybrid fixed-ep20 `73.7%` w-hit@1 (`0.133` AUPRC) vs nested `75.1%` (`0.169` AUPRC); `hard` fixed-ep30 `69.4%` (`0.178`) vs nested `65.3%` (`0.161`), with `GBDT + Hybrid (nested)` leading `hard` AUPRC (`0.317`).
- **5-Fold Wallet-Disjoint Fee Ablation:** `-23.8 pp` (`std`), `-22.9 pp` (`hard`), `-7.0 pp` (`otherbot`), `-7.9 pp` (`highfee`) wallet-macro hit@1.
- **External 2024–2026 Baselines (5-fold wallet-disjoint):**
  - Zheng et al. (ASE 2026) RF / GBDT: `std` `78.2% / 74.2%` w-hit@1 (`0.278 / 0.255` AUPRC); `hard` `65.7% / 64.0%` (`0.257 / 0.262` AUPRC).
  - SandWatch-adapted (ACM TWEB 2026) 2-layer Bipartite GNN (nested CV): `std` `75.9%` (`0.214` AUPRC); `hard` `67.6%` (`0.177` AUPRC).
  - Our `gbdt_ctx` leads `std` (`80.0%` w-hit@1, `33.3%` set-hit@1, `0.350` AUPRC) and `hard` hit@1 (`68.6%` / `34.9%`), while `GBDT + Hybrid (nested)` leads `hard` AUPRC (`0.317`).
