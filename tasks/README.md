# Task Tracker — Mirrors Notion (2026-12-28 · `v2.1.5-tdsc`)

Milestones, supplementary checks, and the full post-review revision plan (`REV-01`–`REV-12`) mirror the [Notion Task Tracker (M1–M7)](https://app.notion.com/p/206849769b224a0398e87b7f38a4b138) and the [Final Audit Log (`v2.1.5-tdsc`)](https://app.notion.com/p/44496678cf8c810196b3cea4175ab3f5). All experimental milestones (`M1`–`M6`, `S`), manuscript drafting/compilation (`M7-01`–`M7-05`), and **all 12/12 IEEE TDSC peer-review revision items (`REV-01`–`REV-12`)** are **Hoàn thành**; only `M7-06` (*final advisor sign-off & ScholarOne portal submission*) remains **Chờ kiểm chứng**.

- Master locked v2 results (`v2.1.5-tdsc`): [LOCKED_RESULTS_V2_20261227.md](../research/solana/validation/evidence/LOCKED_RESULTS_V2_20261227.md)
- Frozen v1 pre-review baseline: [LOCKED_RESULTS_ALL_RQS_20261219.md](../research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md)
- Manuscript & Response Letter: [paper/](../paper/) · [RESPONSE_TO_REVIEWERS_V2.md](../paper/RESPONSE_TO_REVIEWERS_V2.md)

## Milestones (M1–M7 & S)

| ID | Milestone | Status | Subtasks | Local page |
|---|---|---|---|---|
| M1 | M1 — Môi trường & pipeline dữ liệu | Hoàn thành | 5/5 | [Open](./M1/README.md) |
| M2 | M2 — Thu thập dữ liệu lịch sử | Hoàn thành | 6/6 | [Open](./M2/README.md) |
| M3 | M3 — Phát hiện MEV & gán nhãn (RQ1 + v2 25-draw / non-WSOL audit) | Hoàn thành | 6/6 | [Open](./M3/README.md) |
| M4 | M4 — Đánh giá tác động nhân quả giao thức (RQ2 + v2 Trillium/SA/SIMD steps) | Hoàn thành | 6/6 | [Open](./M4/README.md) |
| M5 | M5 — Bot fingerprinting & GNN (RQ4 + v2 nested CV, external baselines, same-scale CI) | Hoàn thành | 5/5 | [Open](./M5/README.md) |
| M6 | M6 — Counterfactual replay R0–R4 (RQ3 + v2 counterfactual loss, causal spam, Scenario C) | Hoàn thành | 5/5 | [Open](./M6/README.md) |
| M7 | M7 — Thay dữ liệu mock, hoàn thiện paper & post-review revision | Đang làm | 5/6 | [Open](./M7/README.md) |
| S | Kiểm tra bổ sung — Xác minh nguồn, DOI (32/32) & hạ tầng HPC-UIT | Hoàn thành | 6/6 | [Open](./S/README.md) |

## Post-Review Revision Plan (`report.docx` 56/100 → `v2.1.5-tdsc`: 12/12 Hoàn thành)

| ID | Wave | Scope & Verified Artifact | Status |
|---|---|---|---|
| REV-01 | Wave 1 (P0) | Counterfactual victim loss $L_v = d_{\mathrm{in}}(1 - q_1/q_0)$ (`R0` 158.91 SOL static / 173.03 SOL adaptive, max 3.3%, drop top-5 < 1.9 pp) + 95% CIs (`rq3_replay_v2_results.json`) | Hoàn thành |
| REV-02 | Wave 1 (P0) | Unified non-uniform 11-point grid, causal state-checking spam (no future oracle), $v_0 - 1$ FBA, R2 jitter, 10× fee, Scenario C Table IX (`rq3_v2_sensitivity.json`) | Hoàn thành |
| REV-03 | Wave 1 (P0) | Restored 4 `dualB_*.log`, LF manifests, `DEVIATIONS.md` summary in Appendix B, clean-clone `verify_artifact.py` `EXIT_CODE=0` | Hoàn thành |
| REV-04 | Wave 2 (P0) | 25-draw full-pool label & true within-slot order controls across all 12,546 clusters + 39† Tier A (`hpc1_rq1_controls_full.json`, `tiera_rq1_controls_25draw.json`), `102/102` non-WSOL fee survival (`hpc5_nonwsol_fee_audit.json`), Liu `[8]` migration (`hpc4_assump1_migration.json`) | Hoàn thành |
| REV-05 | Wave 2 (P1) | Scoped Lemma 1 to same-slot + run-merging note, expanded Assumption 1 balance across 79,071 turns (`hpc4_assump1_migration.json`), clarified Props. 2–3 | Hoàn thành |
| REV-06 | Wave 2 (P1) | Reported all BAM sensitivities (`+5.3%`, `-8.8%`, `-12.4%`), 145-epoch Trillium recovery (`105/111` → `99.2%`, `-4.1%`, $p=0.803$), CS-DiD, Sun–Abraham IW, Rambachan–Roth, stake-quintile placebo, full-horizon Fig. 3 + 95% CI | Hoàn thành |
| REV-07 | Wave 2 (P1) | Four separate SIMD-0525 step indicators on full 8,000 clusters (`hpc3_simd_8k_steps.json`) + multi-sig bias `+1.06 pp` on 3,157 raw blocks (`rq2_simd_v2_audit.json`) | Hoàn thành |
| REV-08 | Wave 3 (P0) | Strict 5-fold nested wallet-disjoint CV on all 2,314 clusters / 330 wallets, identical global raw AUPRC scale (Table X), 1,000-draw 330-wallet CIs & paired $p$-values, 5-fold fee ablation (Table XI) | Hoàn thành |
| REV-09 | Wave 3 (P0) | External 2026 baselines (Zheng et al. `[10]` RF/GBDT & SandWatch Bipartite GNN `[19]`) on full 2,314 clusters + direct paired 330-wallet bootstrap tests (`rq4_samescale_wallet_ci_audit.json`) | Hoàn thành |
| REV-10 | Wave 4 (P2) | Full 32 + 34 + 18 feature column names, full hyperparameters (Transformer/GNN/RF/GBDT), RPC slippage coverage (`84.8%`) documented in Appendix B & Section VI | Hoàn thành |
| REV-11 | Wave 4 (P2) | Added Canidio & Fritsch `[16]`, Zheng et al. `[9]`, Liu et al. `[8]` (32/32 verified IEEE refs in exact order); empirical use of Sun–Abraham `[28]` & Rambachan–Roth `[30]` | Hoàn thành |
| REV-12 | Wave 4 (P2) | Full 17-page IEEE TDSC polish (`0` Errors, `0` Warnings, 0 IEEE style lint issues), Response Letter, GitHub `v2.1.5-tdsc`, Overleaf, Google Drive, and Notion sync | Hoàn thành |

## Verification

Run the automated integrity verifier from the repository root to verify all pre-frozen `CODE.sha256` digests (`34/34`), Appendix B reproduction scripts (`30/30`), manuscript digests (`paper/SHA256SUMS.txt`, `14/14`), and all 7 locked evidence manifests (including `hpc-v2.1-20261227/SHA256SUMS`, `12/12`):

```bash
python scripts/verify_artifact.py
```
