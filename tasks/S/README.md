# Kiểm tra bổ sung — Xác minh nguồn & hạ tầng

**Notion status snapshot (2026-11-14):** S-01 Chờ kiểm chứng; other task statuses shown per row.

This folder mirrors the milestone page in Notion. The checklist below is a task frame; it does not claim implementation or completion.

| ID | Subtask | Status | Notion page |
|---|---|---|---|
| S-01 | Kiểm chứng feature gate và mốc các nâng cấp giao thức | Chờ kiểm chứng | Finalized RPC confirms slot-time gates/effects e1020/e1024/e1037/e1053 and Alpenglow handoff at slot 459,653,000. BAM launch announcement is verified, but e854 has 0/699 observed status; treatment window remains unresolved. [Timeline](../../research/solana/validation/protocol-timeline-20261113.md) |
| S-02 | Xác minh paper SandWatch và định danh baseline | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c8112944ddd29bb9e527c) |
| S-04 | Xác minh Zheng et al. ASE 2026 và artifact bot | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c815aae3ecb1c5ca3a901) |
| S-03 | Kiểm tra metadata và DOI của tài liệu tham khảo | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c81918eccf6ba55b0a1e3) |
| S-06 | Theo dõi concurrent work, kiểm tra giả thuyết hằng tháng | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c81dab8b3e27debe43811) |
| S-05 | Kiểm tra quota HPC và khả năng chạy MIG / sbatch | Chờ kiểm chứng | [Open](https://app.notion.com/p/41696678cf8c81e09b89f8efb261b692) |

When work starts, add implementation links, evidence, methods, and limitations here. Keep task status aligned with the Notion tracker.

## S-01 proposal update — 2026-11-14

The verified slot-time effect boundaries are 440,640,000 (e1020), 442,368,000
(e1024), 447,984,000 (e1037), and 454,896,000 (e1053). Alpenglow's feature
gate at 459,648,000 is separate from the verified consensus handoff at
459,653,000. The manifest proposes adjacent full-epoch pairs and separate
128-slot pre/post engineering pilots around each slot-time boundary. These are
not causal-window approvals. The existing 256-slot Alpenglow boundary pilot is
linked as collected evidence.

The 2025-09-25 BAM announcement is not a validator-level treatment date. The
candidate e854 panel has zero observed BAM status cells, so no BAM causal window
is proposed and e854 remains excluded as a treated/control boundary.

- [Proposed window manifest](../../research/solana/validation/research-window-proposal-20261114.json), SHA-256 `e2a4f99c81c08d874ba3ac55b9fd609c5c77e50b6e7f1640c555a34161e25df5`.
- [Human-readable proposal](../../research/solana/validation/research-window-proposal-20261114.md), SHA-256 `82916828e0dfa7b9b1de97d0121b575fe8c15ea4aa9d959dac82f5a20bbfb293`.
- [Run and independent-check report](../../research/solana/validation/research-window-proposal-verification-20261114.json), SHA-256 `3e34d8f0c731005b2d26cabd24b408ff03f4171aab2e6773e0e8a482d8722ecd`.
- Generation and four unit tests passed twice; independent PowerShell boundary/BAM checks returned zero errors.

**Status remains Chờ kiểm chứng.** Group approval, sampling-frame/outcome decisions, and S-05 resource/access verification are still required before full Tier-A collection.
