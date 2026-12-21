# Task Tracker — Mirrors Notion (2026-12-20 Snapshot)

Milestones and supplementary checks mirror the [Notion Task Tracker (M1–M7)](https://app.notion.com/p/206849769b224a0398e87b7f38a4b138). All experimental milestones (`M1`–`M6`, `S`) and manuscript drafting/compilation (`M7-01`–`M7-05`) are **Hoàn thành** (**51/53** tasks done); only `M7-06` (*final journal submission*) remains **Chờ kiểm chứng** pending advisor sign-off and portal upload.

Master locked results: [LOCKED_RESULTS_ALL_RQS_20261219.md](../research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md) · Manuscript: [paper/](../paper/)

| ID | Milestone | Status | Subtasks | Local page |
|---|---|---|---|---|
| M1 | M1 — Môi trường & pipeline dữ liệu | Hoàn thành | 5/5 | [Open](./M1/README.md) |
| M2 | M2 — Thu thập dữ liệu lịch sử | Hoàn thành | 6/6 | [Open](./M2/README.md) |
| M3 | M3 — Phát hiện MEV & gán nhãn | Hoàn thành | 6/6 | [Open](./M3/README.md) |
| M4 | M4 — Đánh giá tác động nhân quả giao thức | Hoàn thành | 6/6 | [Open](./M4/README.md) |
| M5 | M5 — Bot fingerprinting & GNN | Hoàn thành | 5/5 | [Open](./M5/README.md) |
| M6 | M6 — Counterfactual replay R0–R4 | Hoàn thành | 5/5 | [Open](./M6/README.md) |
| M7 | M7 — Thay dữ liệu mock & hoàn thiện paper | Đang làm | 5/6 | [Open](./M7/README.md) |
| S | Kiểm tra bổ sung — Xác minh nguồn & hạ tầng | Hoàn thành | 6/6 | [Open](./S/README.md) |

## Verification

Run the automated integrity verifier from the repository root to verify all frozen `CODE.sha256` digests (`34/34`), Appendix B scripts (`15/15`), manuscript files (`paper/SHA256SUMS.txt`), and locked evidence manifests (`31/31`):

```bash
python scripts/verify_artifact.py
```
