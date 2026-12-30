# Post-Review Verification & Audit Scripts Log (`v2.1.3-tdsc`)

This addendum complements the pre-frozen deviation logs in [`../rq2-prereg-20261213/DEVIATIONS.md`](../rq2-prereg-20261213/DEVIATIONS.md) and [`../early-sample-20261215/DEVIATIONS.md`](../early-sample-20261215/DEVIATIONS.md) without modifying any of the 34 pre-frozen `CODE.sha256` scripts.

All 15 post-review scripts below are verified by `python scripts/verify_artifact.py` and match **Appendix B** of the IEEE TDSC manuscript verbatim:

1. `replay/m6_replay_v2.py` — Unified counterfactual loss $d_{\mathrm{in}}(1 - q_1/q_0)$, causal multi-copy state-checking spam, unified 11-point strategy grid, 5k/50k lamport fees, and attacker-bootstrap CIs (`rq3_replay_v2_results.json`).
2. `replay/m6_replay_v2_sensitivity.py` — R2 arrival-time perturbation sensitivity ($\pm 25/50\text{ ms}$, bursty $p=1.5$) and complete Scenario C causal spam (`rq3_v2_sensitivity.json`).
3. `validation/rq1_controls_v2.py` — 25-draw full-pool label & true within-slot order permutation audit on the 546 exploratory clusters (`wave2-v2-20261227/rq1_controls_v2.json`).
4. `validation/hpc_1_rq1_controls_full.py` — Full-scale 25-draw true within-slot order and full-pool label permutation audit across all 12,546 clusters (`hpc1_rq1_controls_full.json`).
5. `causal/rq2_confirm_v2_audit.py` — Pre-registered reconciliation (756 vs 645, 216/851 leaders), stake-quintile placebo, Callaway–Sant'Anna 999-bootstrap, and Rambachan–Roth bounds (`wave2-v2-20261227/rq2_confirm_v2_audit.json`).
6. `causal/rq2_local_sa_fig3_v2.py` — Sun–Abraham interaction-weighted (IW) event study and 95% validator-clustered bootstrap CI bands for Fig. 3 (`wave2-v2-20261227/rq2_sa_fig3_ci_v2.json`).
7. `causal/rq2_simd_v2_audit.py` — Multi-signature transaction header audit across 3,157 raw Solana blocks (`+1.06 pp` exact upper-bound inflation) and pilot step indicators (`wave2-v2-20261227/rq2_simd_v2_audit.json`).
8. `causal/rq2_historical_bam_audit.py` — 145-epoch Trillium historical vote-account BAM resolution (`97.79%` PDA agreement, recovering 105/111 unknown cases to 99.2% coverage, `-4.1%`, $p=0.803$) (`rq2_historical_bam_audit.json`).
9. `causal/hpc_3_simd_8k_steps.py` — Four separate SIMD-0525 transition indicators (epochs 1020, 1024, 1037, 1053) + equal-steps Wald test on all 8,000 post-BAM confirmatory clusters (`hpc3_simd_8k_steps.json`).
10. `causal/hpc_4_assump1_migration.py` — Expanded Assumption 1 balance tests across 79,071 turns (retail/bot/pools/HHI/size/UTC bins) and early-vs.-late migration + Liu et al. [8] audit across 60.74M interior swaps (`hpc4_assump1_migration.json`).
11. `fingerprint/m5v2_wave3_audit.py` — Exploratory 546-cluster nested CV, 5-fold fee ablation, and external baseline prototype (`wave3-v2-20261227/rq4_wave3_v2_audit.json`).
12. `fingerprint/hpc_2_fast_split.py` — Full-scale 2,314-cluster (330 unseen attacker wallets) strict 5-fold nested wallet-disjoint CV, 5-fold fee ablation, Zheng et al. [10] RF/GBDT, and SandWatch GNN [19] (`hpc2_rq4_2314_full.json`).
13. `fingerprint/hpc2_ext_oof_export.py` — Exports exact 5-fold wallet-disjoint OOF predictions for the three external 2026 baselines (`ext_zheng2026_rf`, `ext_zheng2026_gbdt`, `ext_sandwatch_gnn`) for direct paired 330-wallet bootstrap testing.
14. `fingerprint/rq4_samescale_wallet_ci_audit.py` — Same-scale AUPRC audit (raw, within-set rank-norm, within-set softmax) and 1,000-draw 330-wallet-clustered bootstrap CIs & paired two-sided $p$-values comparing internal and external models (`rq4_samescale_wallet_ci_audit.json`).
15. `validation/hpc_5_nonwsol_fee_audit.py` — Cross-asset SOL-equivalent network-fee deduction audit across all 102 non-WSOL main-class cases on 12,546 clusters plus 21 Tier A cases (`hpc5_nonwsol_fee_audit.json`, `tiera_nonwsol_fee_audit.json`; 102/102 = 100.0% survive, 0 dropped).
