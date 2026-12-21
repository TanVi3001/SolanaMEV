# M3 — Phát hiện MEV & gán nhãn

**Notion status (2026-12-20):** **Hoàn thành (6/6 subtasks).**

Frozen strict single-wallet detector (`m3-09-strict-v1.0.0`, Algorithm 1) evaluated with label- and order-permutation chance controls, external Jito bundle co-membership, archive RPC slippage-limit checks, and dual-annotator review.

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|---|
| M3-01 | Cài heuristic sandwich in-bundle theo IMC 2025 | Hoàn thành | Implemented ledger-only swap extractor (`detection/swap_extractor_v2.py`) and frozen strict rule (`detection/m3_09_strict_round_trip.py`, locked in `CODE.sha256`). | [Open](https://app.notion.com/p/41696678cf8c8195abc5f65f8dde1e28) |
| M3-02 | Cài heuristic cross-slot/evasive theo Heimbach | Hoàn thành | Cross-slot (`1`, `2–4`, `5–8` slots) and multi-wallet patterns logged separately and tested against permutation controls; multi-wallet fails controls (`316/326` vs. `666.0/668.6` order mean, only `1.3%` within `0.5%` slippage limit) and is excluded from main counts. | [Open](https://app.notion.com/p/41696678cf8c816a82a2db96fbc1090c) |
| M3-03 | Tái hiện baseline Jito IMC 2025 để kiểm tra pipeline | Hoàn thành | External Jito bundle check: `781/1,364` (`57.3%`) early main-class cases share one Jito bundle vs. `0/383` (`0.0%`) same-slot distant cases; exploratory rule covers `104/113` victims of length-3 Jito baseline ([jito.json](../../research/solana/validation/evidence/early-sample-20261215/analysis_469857/jito.json)). | [Open](https://app.notion.com/p/41696678cf8c81a888a2c4513621d685) |
| M3-04 | Gán nhãn tay 1.000 mẫu, chéo 100 mẫu | Hoàn thành | Independent dual-annotator audit on 60 stratified exploratory holdout cases: `50/60` pre-adjudication agreement (Cohen's $\kappa = 0.71$, 95% CI `0.57–0.85`; `59/60` post-feedback), `20/20` main-class cases labeled as sandwiches ([strict-audit-20261214](../../research/solana/validation/evidence/strict-audit-20261214/README.md)). | [Open](https://app.notion.com/p/41696678cf8c81c5bfdaf72143b76c85) |
| M3-05 | Đánh giá Precision/Recall/F1 cho detector | Hoàn thành | Chance-control evaluation (`validation/evaluate_strict_rule.py`): passes on exploratory dev (`7.73×`), holdout (`7.95×`), and early extension (`10.10×` in 741–779, `5.04×` in 780–919; `1,364` cases); fails order control on confirmatory bands (`0.66×–1.90×`). Slippage check: `90.4%` victims within `0.5%` of limit vs. `11.0%` non-victims. | [Open](https://app.notion.com/p/41696678cf8c813fb304e5174debe8fd) |
| M3-06 | Thống kê ngoài bundle và mức tập trung attacker | Hoàn thành | Quantified attacker concentration (`371` attackers across `1,265` rebuilt SOL cases) and non-bundle alignment across early extension clusters ([summary.json](../../research/solana/validation/evidence/early-sample-20261215/analysis_469857/summary.json)). | [Open](https://app.notion.com/p/41696678cf8c81f28225d69c47841b9b) |

Master summary: [LOCKED_RESULTS_ALL_RQS_20261219.md](../../research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md) · Paper Section VI-B & Table VI ([06_eval.tex](../../paper/sections/06_eval.tex)).
