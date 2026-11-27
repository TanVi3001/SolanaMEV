# M6 — Counterfactual replay R0–R4

**Notion status snapshot (2026-11-13):** Chưa làm.

This folder mirrors the milestone page in Notion. The checklist below is a task frame; it does not claim implementation or completion.

| ID | Subtask | Status | Notion page |
|---|---|---|---|
| M6-03 | Chạy R2: FBA cửa sổ 50/100/200/400ms | Chờ kiểm chứng | Uniform clearing-price FBA (`w=50,100,200,400ms`) implemented & tested in [m6_replay_r0_r4.py](../../research/solana/replay/m6_replay_r0_r4.py); pending real M2 vault states. |
| M6-02 | Chạy R1: hoán vị giao dịch trong slot | Chờ kiểm chứng | 100-permutation in-slot random ordering (`R1`) implemented & tested in [m6_replay_r0_r4.py](../../research/solana/replay/m6_replay_r0_r4.py); pending real M2 slots. |
| M6-04 | Chạy R3 leader weighting và R4 MCP k=2/4/8 | Chờ kiểm chứng | Leader reputation penalty (`R3`) and MCP (`R4`, `k=2,4,8`) implemented & tested in [m6_replay_r0_r4.py](../../research/solana/replay/m6_replay_r0_r4.py); pending real M2 slots. |
| M6-05 | So sánh attacker tĩnh/thích nghi và bootstrap replay | Chờ kiểm chứng | Static vs adaptive bounds & exact `replay_frontier.csv` exporter (exact M7 row order `R0,R1,R3,R2x4,R4x3`) verified in [test_replay.py](../../research/solana/replay/test_replay.py); 2/2 PASS. |
| M6-01 | Tái dựng pool state và kiểm chứng replay cơ sở R0 | Chờ kiểm chứng | CPMM pool math (`x*y=k`, fee bps, slippage) & R0 `<0.1%` price-accuracy validator implemented in [m6_pool_math.py](../../research/solana/replay/m6_pool_math.py); 2/2 PASS. |

When work starts, add implementation links, evidence, methods, and limitations here. Keep task status aligned with the Notion tracker.
