# M7 — Thay dữ liệu mock & hoàn thiện paper

**Notion status (2026-12-20):** **Đang làm (5/6 subtasks Hoàn thành; chỉ còn M7-06 Chờ kiểm chứng / nộp cổng IEEE TDSC).**

Complete 12-page `IEEEtran` manuscript synchronized 100% across Overleaf, GitHub ([paper/](../../paper/)), and Google Drive (`paper_ieee_tdsc_12pages_20261220_final.zip`).

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|---|
| M7-01 | Xuất đầy đủ CSV thật tương thích data/mock | Hoàn thành | All locked real empirical outputs exported and consolidated in [LOCKED_RESULTS_ALL_RQS_20261219.md](../../research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md) with SHA-256 manifests. | [Open](https://app.notion.com/p/41696678cf8c818c859ef2a8637317d1) |
| M7-02 | Chuyển LaTeX từ data/mock sang data/real | Hoàn thành | All 9 tables (`Table I`–`Table IX`) and prose in `paper/sections/01_intro.tex`–`09_appendix.tex` populated exclusively from verified real JSON outputs. | [Open](https://app.notion.com/p/41696678cf8c81019206e632c86e8a9a) |
| M7-03 | Biên dịch và rà soát trực quan từng hình standalone | Hoàn thành | Three non-redundant vector PDF figures verified visually (`Fig1.pdf`, `Fig2.pdf`, `fig3_rq2_bam.pdf` at full `\columnwidth`, Arial sans-serif, colorblind-safe); table-redundant bar charts removed per IEEE guidelines. | [Open](https://app.notion.com/p/41696678cf8c8172941dd8b8442d96a2) |
| M7-04 | Thay toàn bộ macro `\mock{}` và cập nhật diễn giải | Hoàn thành | `0` `\mock{}` macros remaining; every number in Abstract, Introduction, Evaluation, Discussion, Conclusion, and Appendix B verified against locked JSONs. | [Open](https://app.notion.com/p/41696678cf8c8118bb2dc83f7e6b60e4) |
| M7-05 | Dọn placeholder, kiểm tra tham chiếu và biên dịch PDF | Hoàn thành | **29/29** references verified live via Crossref/arXiv/USENIX/LIPIcs in exact `[1]`–`[29]` order; compiled cleanly to **12 pages**, **0 Errors**, **0 Warnings**, **0 Overfull `\hbox`**, with `hidelinks` hyperref. | [Open](https://app.notion.com/p/41696678cf8c81a08d24f74f6dca2873) |
| M7-06 | Đóng gói và nộp bản thảo + dữ liệu thật | Chờ kiểm chứng | Production GitHub release (`main`, tag `v1.0.0-tdsc`, `scripts/verify_artifact.py` 100% PASS) and Google Drive backup (`SolanaMEV_backup`) packaged; awaiting advisor final review and IEEE TDSC portal submission. | [Open](https://app.notion.com/p/41696678cf8c817fbdbfc0370ca863b3) |
