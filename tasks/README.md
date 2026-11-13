# Task frame — mirrors Notion

Milestones and supplementary checks mirror the Notion task tracker. Status below is a snapshot dated 2026-11-13; Notion remains the live status source.

| ID | Milestone | Status | Local page |
|---|---|---|---|
| M1 | M1 — Môi trường & pipeline dữ liệu | Hoàn thành | [Open](./M1/README.md) |
| M2 | M2 — Thu thập dữ liệu lịch sử | Chưa làm | [Open](./M2/README.md) |
| M3 | M3 — Phát hiện MEV & gán nhãn | Chưa làm | [Open](./M3/README.md) |
| M4 | M4 — Đánh giá tác động nhân quả giao thức | Chưa làm | [Open](./M4/README.md) |
| M5 | M5 — Bot fingerprinting & GNN | Chưa làm | [Open](./M5/README.md) |
| M6 | M6 — Counterfactual replay R0–R4 | Chưa làm | [Open](./M6/README.md) |
| M7 | M7 — Thay dữ liệu mock & hoàn thiện paper | Chưa làm | [Open](./M7/README.md) |
| S | Kiểm tra bổ sung — Xác minh nguồn & hạ tầng | Chưa làm | [Open](./S/README.md) |

## Project layout

- M1 contains one local page per verified subtask, with result summary, evidence mapping, and limitations.
- M2–M7 and S contain task lists and placeholders aligned to Notion; planned work is not represented as completed.
- Implementation stays in research/solana, grouped by environment, programs, pipeline, validation, learning, and data contracts. Task pages link to those components rather than moving code and breaking existing paths.
- Large datasets and machine-local runtime files are excluded from version control.
