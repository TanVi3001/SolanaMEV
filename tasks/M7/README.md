# M7 — Thay dữ liệu mock & hoàn thiện paper

**Notion status snapshot (2026-11-13):** Chưa làm.

This folder mirrors the milestone page in Notion. The checklist below is a task frame; it does not claim implementation or completion.

| ID | Subtask | Status | Notion page |
|---|---|---|---|
| M7-02 | Chuyển LaTeX từ data/mock sang data/real | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c81019206e632c86e8a9a) |
| M7-04 | Thay toàn bộ macro \\mock\{\} và cập nhật diễn giải | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c8118bb2dc83f7e6b60e4) |
| M7-03 | Biên dịch và rà soát trực quan từng hình standalone | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c8172941dd8b8442d96a2) |
| M7-06 | Đóng gói và nộp bản thảo + dữ liệu thật | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c817fbdbfc0370ca863b3) |
| M7-01 | Xuất đầy đủ CSV thật tương thích data/mock | Chờ kiểm chứng | Implemented automated 5-CSV schema, CI ordering, L01..L12 anonymization, replay row-order (`R0, R1, R3, R2 w50..w400, R4 k2..k8`), and LaTeX `\mock{}`/`common.tex` validator ([validate_m7_paper_artifacts.py](../../research/solana/validation/validate_m7_paper_artifacts.py)); 4/4 unit tests PASS. Pending real CSV exports from M4/M6. |
| M7-05 | Dọn placeholder, kiểm tra tham chiếu và biên dịch PDF | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c81a08d24f74f6dca2873) |

When work starts, add implementation links, evidence, methods, and limitations here. Keep task status aligned with the Notion tracker.
