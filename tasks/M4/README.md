# M4 — Đánh giá tác động nhân quả giao thức

**Notion status (2026-12-20):** **Hoàn thành (6/6 subtasks).**

Pre-registered confirmatory evaluation executed once on **10,000 clusters** (epochs 940–1084; `103,066` leader turns, `851` leaders, `645` strict-rule cases, `43.97M` swaps) with frozen scripts locked in `rq2-prereg-20261213/CODE.sha256` (`8/8`) and `rq-supplement-20261215/CODE.sha256` (`26/26`).

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|---|
| M4-01 | Dựng panel leader × epoch với biến kết quả MEV | Hoàn thành | Built four-slot leader-turn panel (`causal/build_strict_turn_panel.py`) covering `103,066` turns and `851` validators with swap-count exposure offset. | [Open](https://app.notion.com/p/41696678cf8c8192a8d8cd6ca2a3a63d) |
| M4-02 | Ước lượng DiD so le cho BAM | Hoàn thành | Pre-registered FE Poisson (`causal/rq2_confirm_analysis.py`) + Callaway–Sant'Anna cohort check: `−8.5%` (95% CI `−36.1%` to `+31.0%`, `p = 0.626`), establishing a 95% equivalence bound ruling out strict-rule reductions beyond `36.1%` ([rq2_confirm_result.json](../../research/solana/validation/evidence/rq2-prereg-20261213/confirm_run_450151/rq2_confirm_result.json)). | [Open](https://app.notion.com/p/41696678cf8c8102bc11d5b344f3f361) |
| M4-03 | Hồi quy dose-response với 5 mức slot time | Hoàn thành | Cluster-level WLS across 8,000 post-BAM clusters: each 50-ms SIMD-0525 cut reduces priority-fee share by `−0.92 pp` (Holm `p = 0.003`) and failed-tx share by `−7.01 pp` (Holm `p < 0.001`), both outside shifted-step placebo bounds ([rq2_slot_time_rq2c.json](../../research/solana/validation/evidence/rq2-prereg-20261213/slot_time_run_451469/rq2_slot_time_rq2c.json)). | [Open](https://app.notion.com/p/41696678cf8c81a18977f123d049228c) |
| M4-04 | Event study Alpenglow trong cửa sổ epoch 1056–1072 | Hoàn thành | Descriptive event study around Alpenglow (epoch 1064): same-slot launch purchases drop `−6.91 pp` (Holm `p = 0.001`) and 1-second launches drop `−5.80 pp` (Holm `p = 0.039`). | [Open](https://app.notion.com/p/41696678cf8c81409d3df60760727b5a) |
| M4-05 | Placebo, pre-trend, balance và độ nhạy phân tích nhân quả | Hoàn thành | 999 leader-clustered bootstraps (`−39.0%` to `+27.2%`), 4-lead pre-trend Wald test (`p = 0.730`), 999 stake-matched placebos (`0.882` as extreme), sensitivity specs (`−8.8%`, `−12.4%`), and BAM secondary checks ([rq2_bam_secondary_rq2c.json](../../research/solana/validation/evidence/rq2-prereg-20261213/bam_secondary_run_452502/rq2_bam_secondary_rq2c.json)). | [Open](https://app.notion.com/p/41696678cf8c81af994fcacb4e52a744) |
| M4-06 | Lập heatmap top-12 leader ẩn danh theo 6 giai đoạn | Hoàn thành | Leader-level heterogeneity analyzed across confirmatory cohorts; BAM cohort event study visualized in `paper/figures/fig3_rq2_bam.pdf`. | [Open](https://app.notion.com/p/41696678cf8c81769f77dbac040b6176) |

Master summary: [LOCKED_RESULTS_ALL_RQS_20261219.md](../../research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md) · Paper Section VI-C, Table VII & Fig. 3 ([06_eval.tex](../../paper/sections/06_eval.tex)).
