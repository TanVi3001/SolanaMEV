# Việc giao cho Antigravity (2026-12-14)

Đọc trước, bắt buộc: `HANDOFF_20261214.md` (cùng thư mục) và `E:\BlockChain\NCKH_BlockChain\AGENTS.md`.
Thư mục gốc: `E:\BlockChain\NCKH_BlockChain\research\solana\`. Bài báo local: `E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\`.

Sau khi xong, Claude sẽ kiểm tra từng việc theo mục **"Kiểm tra"**. Việc nào không qua sẽ bị trả lại.

## Luật chung (vi phạm = làm lại)

1. **Không bịa.** Mọi con số, tên file, kết quả phải lấy từ file hoặc lệnh đã chạy, và ghi rõ nguồn. Chưa chạy được thì ghi
   "CHƯA CHẠY" kèm lỗi thật. Không tìm thấy tài liệu thì ghi "KHÔNG TÌM THẤY".
2. **Không sửa** 8 file trong `validation/evidence/rq2-prereg-20261213/CODE.sha256` và không sửa `ANALYSIS_PLAN.md`.
   Trước khi nộp, chạy `sha256sum -c validation/evidence/rq2-prereg-20261213/CODE.sha256`: phải ra 8 dòng OK.
3. **Không chạy gì trên dữ liệu xác nhận RQ2** (10k cụm ở HPC `/datastore/dungtrt/solanamev_rq2c`), dù đã có một phần.
4. **HPC:** chỉ đọc và chạy job mới của mình (tên bắt đầu `aq_`). **Không** hold, release, scancel hay đổi ưu tiên bất kỳ
   job nào khác, kể cả `solmev_*`, `dv_*`, `pqcred-*`. Tài khoản chỉ chạy 3 job cùng lúc, và 3 chỗ đó đang dùng cho
   RQ2, nên việc 2 chạy trên máy local hoặc chạy `srun --overlap` bên trong job RQ2 (CPU ≤ 4, RAM ≤ 4 GB), không submit
   job chiếm chỗ.
5. **Không sửa Overleaf**, không sửa file trong `sections/`. Bài viết chỉ đặt trong `drafts/`.
6. Không xoá hay ghi đè kết quả cũ. Kết quả mới đặt trong `validation/evidence/antigravity-<việc>-<ngày>/`, gồm
   `README.md` (đã làm gì, lệnh, kết quả, giới hạn) và `SHA256SUMS`.
7. Ổ C gần đầy: file tạm để ở `E:\claude-tmp\antigravity\`.
8. Văn phong tiếng Anh trong bài: câu đơn giản, kiểu tạp chí, không dùng "delve", "crucial", "notably", "landscape",
   "furthermore", không liệt kê ba vế cho kêu, không tự khen.

---

## Việc 1. Chạy thử toàn bộ khâu RQ2 trên dữ liệu exploratory (ưu tiên cao nhất)

Mục đích: bảo đảm lúc chạy thật trên dữ liệu xác nhận (chỉ được chạy một lần) không bị lỗi.

- Dữ liệu: 546 cụm Tier B cũ (exploratory), xem `validation/evidence/strict-rule-20261212/README.md` và
  `ANALYSIS_PLAN.md` mục "Data already seen".
- Các bước, dùng đúng code đã khoá:
  1. `causal/build_strict_turn_panel.py`: build panel (cột: epoch, range, turn, leader, slots, swaps, cases, cases_all).
  2. `causal/rq2_confirm_analysis.py panel.csv <bam.csv.gz> out.json` (đọc file BAM đang được dùng; ghi rõ đường dẫn).
  3. `causal/plot_fig2_rq2_bam.py out.json <out_dir>`.
- Đọc `jobs/rq2_confirm_post.sbatch` và ghi lại: nó gọi những lệnh nào, theo thứ tự nào, với đường dẫn nào. Kiểm tra
  từng bước của nó có chạy được trên dữ liệu exploratory không.
- Nộp: `validation/evidence/antigravity-rq2-dryrun-20261214/` gồm `out.json`, hình, log đầy đủ, README.
- Ghi rõ trong README: số lượt (turn), số leader, số bị loại theo lý do, các mục `available: false` hoặc None, thời gian chạy.
- **Đây là chạy thử: không diễn giải kết quả, không đưa số nào vào bài.**
- Nếu gặp lỗi trong code đã khoá: **không sửa**, ghi lỗi, dòng code và input gây lỗi vào README.

**Kiểm tra:** Claude chạy lại đúng các lệnh trong README và phải ra cùng `out.json` (cùng hash); `CODE.sha256` vẫn 8 OK.

## Việc 2. Chuẩn bị build M5 trên ~10k cụm (không chạy thật)

- Code: `fingerprint/m5v2_build_windows.py`, `m5v2_seq_extract.py`, `m5v2_dual_train.py`, `m5v2_t2_botneg.py`,
  `m5v2_t2_importance.py`, `m5v2_paper_values.py`, `plot_fig5_fingerprint.py`. Kết quả 546 cụm ở
  `validation/evidence/m5-v2-20261214/` (README ghi cách chạy).
- Đo trên 546 cụm: thời gian và RAM cao nhất của từng bước (dùng `/usr/bin/time -v` hoặc tương đương; ghi số đo thật).
- Ngoại suy lên 10,000 cụm; nói rõ bước nào tăng tuyến tính, bước nào không, và giả định là gì.
- Viết `jobs/m5v2_10k.sbatch` (chưa submit) chạy chuỗi trên, đọc dữ liệu đầu vào từ đúng nơi job RQ2 ghi ra. Output
  vào thư mục evidence mới, không ghi đè `m5-v2-20261214`.
- Nộp: `validation/evidence/antigravity-m5-10k-prep-20261214/README.md` (bảng đo, ngoại suy, lệnh), cùng file sbatch.

**Kiểm tra:** sbatch dùng đúng đường dẫn có thật trên HPC; số đo khớp log; không có job nào được submit.

## Việc 3. Bản nháp các phần bài không phụ thuộc số mới

Viết vào `E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\drafts\`, mỗi phần một file `.tex`, kèm ghi chú thay cho
đoạn nào. Mọi số chưa có dùng `\mock{key}` với key mới (tiền tố `agv_`) và liệt kê key trong file. **Lấy nội dung hiện
tại trên Overleaf làm gốc**; local có thể cũ (ví dụ `paper.tex` local còn "7.9 GPU-hours").

- `abstract_intro_draft.tex`: abstract và đoạn đóng góp của intro theo hướng "đo lường có kiểm chứng": RQ1 quy tắc chặt,
  RQ2 BAM (đã pre-register, kết quả chưa có), RQ3 replay, M5 phép thử nhận diện (lấy từ
  `drafts/m5_rewrite_20261214.tex`, không viết lại phần đó).
- `cost_appendix_draft.tex`: bỏ dòng MIG/H200 ở bảng chi phí (`sections/06_eval.tex`) và mục appendix
  (`sections/09_appendix.tex`); M5 mới chạy CPU. Không bịa số giờ: dùng `\mock{}`.
- `limits_rq1_rq3_draft.tex`: đoạn giới hạn cho RQ1 và RQ3, chỉ dùng các giới hạn đã ghi trong
  `strict-rule-20261212/README.md` (quy tắc chỉ bắt sandwich cùng ví → cận dưới; Jito tip không trừ; gán nhãn 60 ca,
  Q2–Q4 bám ngưỡng của quy tắc; không đo được recall; replay chỉ một số loại pool, mỗi ca replay riêng…).
- Sửa keyword: bỏ "graph neural networks" nếu không còn phù hợp.

**Kiểm tra:** mỗi khẳng định có nguồn trong evidence; không còn nhắc HGT, 195k ví, AUPRC 0.305, SIMD/Alpenglow như kết
quả; không có câu khẳng định kết quả RQ2.

## Việc 4. Rà tài liệu tham khảo

- Với từng mục trong `sections/bib.tex` (lấy bản trên Overleaf): tác giả, tên bài, nơi đăng, năm, DOI hoặc arXiv id có
  đúng không. Ghi link nguồn đã dùng để kiểm tra.
- Tìm các bài 2025–2026 về Jito BAM, Solana MEV/sandwich, MCP, batch auction có thể cần trích. Mỗi bài: tên, tác giả,
  link, một câu nói nó liên quan thế nào.
- Nộp: `validation/evidence/antigravity-bib-check-20261214/README.md` (bảng: mục, trạng thái OK/SAI/KHÔNG TÌM THẤY,
  sửa đề xuất, link).
- **Không thêm bài nào mà không mở được link.** Không sửa `bib.tex`.

**Kiểm tra:** Claude mở ngẫu nhiên các link để đối chiếu.

## Việc 5. Viết test

- Test cho `fingerprint/m5v2_paper_values.py`, `fingerprint/plot_fig5_fingerprint.py`, `causal/plot_fig2_rq2_bam.py`
  (dữ liệu giả nhỏ trong thư mục tạm, kiểm tra định dạng output, các key, file hình được tạo).
- Đặt trong `fingerprint/test_m5v2_paper_values.py`, `causal/test_plot_fig2_rq2_bam.py`…; chạy bằng pytest.
- Không sửa code đang được test; thấy lỗi thì ghi vào README của việc.

**Kiểm tra:** `pytest` qua; test không ghi file vào thư mục evidence.

## Việc 6. Theo dõi tiến độ tải RQ2 (mỗi ngày một lần, chỉ đọc)

- Trên HPC: `logs/units.csv` (cột: task, job, start, end, exit), số dòng và số unit xong (exit 0, tính theo task duy
  nhất), số lỗi, tốc độ trong 6 giờ gần nhất; `squeue -u dungtrt` (dùng `bash -lc`), trạng thái các job `solmev_*`.
- Ghi thêm một dòng mỗi ngày vào `validation/evidence/antigravity-rq2-progress/LOG.md`. Không làm gì khác trên HPC.

---

## Thứ tự

Việc 1 → 2 → 6 (bắt đầu ngay) → 3 → 5 → 4. Xong việc nào thì báo việc đó, kèm đường dẫn thư mục nộp.
