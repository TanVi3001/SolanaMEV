# M5 — Bot fingerprinting & GNN (Out-of-Attack Wallet Recognition)

**Notion status (2026-12-20):** **Hoàn thành (5/5 subtasks).**

Evaluated out-of-attack wallet recognition across **2,314 pooled early clusters** (`8.83 million` wallet windows, **330 unseen attacker wallets**, `2,996` test sets, 5-fold wallet-disjoint CV) with zero attack-window leakage.

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|---|
| M5-01 | J3: Dựng đồ thị dị thể có yếu tố thời gian | Hoàn thành | Built leak-free wallet windows, swap sequences (`≤128×34`), pool context (`≤16×18`), and 32 window statistics (`fingerprint/m5v2_build_windows.py`, `m5v2_seq_extract.py`, `m5v2_static_f.py`, seed `20261214`, `K = 20`). | [Open](https://app.notion.com/p/41696678cf8c81cd92aee386c563c83a) |
| M5-02 | J4: Huấn luyện HGT + Transformer chuỗi (<20M tham số) | Hoàn thành | Trained 385-d Hybrid sequence+pool+stats model (`fingerprint/m5v2_dual_train.py`, 5 seeds/fold on CPU): **88.4%** `hit@1` (`std`, chance `4.8%`) and **75.1%** (`hard`, chance `7.5%`). Optional H200 MIG `1g.18gb` benchmark: `1.11 GPU-h` vs `2.93 CPU-h` (`2.65×`, `<3 GiB` VRAM). | [Open](https://app.notion.com/p/41696678cf8c8121b1f4e1194b1fdf06) |
| M5-03 | Huấn luyện các baseline GBDT, GAT, R-GCN, heuristic | Hoàn thành | Full comparison across `Pool` (`47.0%`), `Sequence` (`78.5%`), `Dual` (`79.6%`), `Static MLP` (`85.1%`), `GBDT` (`87.2%`), `GBDT + context` (`87.0% std` / `76.6% hard`), and `GBDT + Hybrid` ensemble (`87.5% std` / `76.6% hard`, highest AUPRC `0.774` / `0.618`). | [Open](https://app.notion.com/p/41696678cf8c811a8293d0ef8fd202a9) |
| M5-04 | Chạy OOD và giao thức 3 mô hình × 4 split × 5 seed | Hoàn thành | Strict five-fold wallet-disjoint evaluation on both pooled (`2,314` clusters, `330` wallets, [m5_pooled_469189](../../research/solana/validation/evidence/early-sample-20261215/m5_pooled_469189/out/dualB_std.json)) and non-pooled (`2,000` clusters, `274` wallets, [m5_new_469188](../../research/solana/validation/evidence/early-sample-20261215/m5_new_469188/out/dualB_std.json)) splits. | [Open](https://app.notion.com/p/41696678cf8c81f19372e323c03521c9) |
| M5-05 | Ablation và kiểm định thống kê mô hình fingerprint | Hoàn thành | Bot-specificity checks: `76.1%` vs. `otherbot` (`71.5%–80.4%`), `98.6%` vs. `highfee` (`97.9%–99.3%`); fee-feature ablation drops holdout `hit@1` from `78.7%` to `57.7%` (`Δ = −21.0 pp`), confirming strong non-fee signal well above chance. | [Open](https://app.notion.com/p/41696678cf8c8190a6a6eeb9593a72c6) |

Master summary: [LOCKED_RESULTS_ALL_RQS_20261219.md](../../research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md) · Paper Section VI-E, Table IX & Fig. 2 ([06_eval.tex](../../paper/sections/06_eval.tex)).
