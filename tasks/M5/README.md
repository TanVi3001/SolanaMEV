# M5 — Bot fingerprinting & GNN

**Notion status snapshot (2026-11-13):** Chưa làm.

This folder mirrors the milestone page in Notion. The checklist below is a task frame; it does not claim implementation or completion.

| ID | Subtask | Status | Notion page |
|---|---|---|---|
| M5-03 | Huấn luyện các baseline GBDT, GAT, R-GCN, heuristic | Chờ kiểm chứng | Evaluation harness & AUPRC/Macro-F1/Recall metrics ready in [m5_02_to_05_eval_harness.py](../../research/solana/fingerprint/m5_02_to_05_eval_harness.py); pending M3-04 labels_manual.csv & full M2 data. |
| M5-02 | J4: Huấn luyện HGT + Transformer chuỗi (\<20M tham số) | Chờ kiểm chứng | `<20M` param budget guard + MIG `1g.18gb` Slurm harness ([j4_train_fp_mig.sbatch](../../research/solana/jobs/j4_train_fp_mig.sbatch)) ready; pending M3-04 labels. |
| M5-05 | Ablation và kiểm định thống kê mô hình fingerprint | Chờ kiểm chứng | Exact paired Wilcoxon signed-rank + Holm-Bonferroni + 95% CI + ablation toggles (`no_tip_edge`, `no_fund_edge`, `sequence_only`) verified in [m5_02_to_05_eval_harness.py](../../research/solana/fingerprint/m5_02_to_05_eval_harness.py); 2/2 M5 unit tests PASS. |
| M5-01 | J3: Dựng đồ thị dị thể có yếu tố thời gian | Chờ kiểm chứng | 5-node (`wallet/program/pool/tip_account/funder`), 4-edge (`invoke/swap/tip/fund`) temporal hetero graph + action sequence builder verified in [m5_01_hetero_graph.py](../../research/solana/fingerprint/m5_01_hetero_graph.py); 2/2 unit tests PASS. |
| M5-04 | Chạy OOD và giao thức 3 mô hình × 4 split × 5 seed | Chờ kiểm chứng | 4-split OOD registry, 5-seed protocol & temporal zero-leakage guard verified in [m5_02_to_05_eval_harness.py](../../research/solana/fingerprint/m5_02_to_05_eval_harness.py); pending real M2/M3 dataset. |

When work starts, add implementation links, evidence, methods, and limitations here. Keep task status aligned with the Notion tracker.
