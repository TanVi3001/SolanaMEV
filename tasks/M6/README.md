# M6 — Counterfactual replay R0–R4

**Notion status (2026-12-20):** **Hoàn thành (5/5 subtasks).**

Reconstructed **1,296/1,364** (`95.0%`) early main-class cases from pre-slot vault reserves and replayed **1,265 SOL-denominated cases** (`371` attackers; observed R0 loss `2,233.4 SOL`; adaptive R0 baseline under real slippage limits `4,762.8 SOL`, `1.96%` ordinary-swap failure rate).

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|---|
| M6-01 | Tái dựng pool state và kiểm chứng replay cơ sở R0 | Hoàn thành | Pre-slot constant-product and bonding-curve reserve reconstruction (`replay/m6_reconstruct_strict.py`) covering `95.0%` of early cases with on-chain RPC slippage limits (`real_limits.json`). | [Open](https://app.notion.com/p/41696678cf8c81e8a6d0d082b721c624) |
| M6-02 | Chạy R1: hoán vị giao dịch trong slot | Hoàn thành | 100 uniform random permutations/slot (`replay/m6_strict_r0_r4.py`): `66.0%` static / `93.5%` real-limit adaptive reduction (`9.46%` ord. fail), collapsing to **`0.0%`** under multi-copy spam. | [Open](https://app.notion.com/p/41696678cf8c81638a57e1e2f0544b2d) |
| M6-03 | Chạy R2: FBA cửa sổ 50/100/200/400ms | Hoàn thành | Uniform-price FBA across `50–400 ms`: `98.6%–98.7%` static, `89.9%–90.2%` real-limit adaptive (`7.00%–10.28%` ord. fail), uniquely retaining **`92.5%–92.9%`** reduction under multi-copy spam. | [Open](https://app.notion.com/p/41696678cf8c811abeeacf84916a7a73) |
| M6-04 | Chạy R3 leader weighting và R4 MCP k=2/4/8 | Hoàn thành | R3 leader penalty achieves `93.8%` static (`48/1,264` flagged) but collapses to `0.5%` under adaptive evasion; R4 MCP (`k=2,4,8`) achieves `50.6% / 65.5% / 86.3%` under real limits (`7.33%–8.36%` ord. fail) but collapses to **`5.6% / 0.2% / 2.0%`** under multi-copy spam. | [Open](https://app.notion.com/p/41696678cf8c81db91f6e294e1d97e82) |
| M6-05 | So sánh attacker tĩnh/thích nghi và bootstrap replay | Hoàn thành | Full static vs. adaptive bounds (Proposition 2), real on-chain slippage limits, multi-copy state-checking spam ablations, and 95% attacker-bootstrap intervals locked in [replay_r0_r4.json](../../research/solana/validation/evidence/early-sample-20261215/analysis_469857/replay_r0_r4.json) & [spam_attacker.json](../../research/solana/validation/evidence/early-sample-20261215/analysis_469857/spam_attacker.json). | [Open](https://app.notion.com/p/41696678cf8c81e49531c1d81e6774a5) |

Master summary: [LOCKED_RESULTS_ALL_RQS_20261219.md](../../research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md) · Paper Section VI-D & Table VIII ([06_eval.tex](../../paper/sections/06_eval.tex)).
