# Solana MEV research handoff

**Cập nhật 2026-11-13:** M1-01 (môi trường Apptainer), M1-02 (registry program ID), M1-03 (CAR pilot 2.000 slot), M1-04 (đối chiếu public RPC fallback) và phần local của M1-05 đã hoàn tất theo bằng chứng hiện có. M1-03 qua kiểm định Parquet/QC và ba mẫu được kiểm tra trên giao diện Solana Beach; RPC finalized xác nhận riêng các token transfer/decimals. Dune-specific result/`<1%` vẫn chưa đo vì tài khoản view-only; không xem kết quả raw RPC là kết quả Dune. M1-05 có đo CAR/Parquet, throughput, CPU/RAM và dự toán M2 trên local; quota UIT, SSH/VPN, Slurm và GPU/MIG được chuyển sang S-05 và chưa xác minh. Proposal vẫn ở giai đoạn feasibility, chưa tuyên bố research gap hay causal effect.

**M1: Hoàn thành theo phạm vi có fallback được chấp thuận.** Cả năm subtasks đã có bằng chứng; M1-04 dùng public RPC cho cùng cửa sổ 2.000 slot vì Dune view-only. Dune-specific discrepancy vẫn chưa đo, và không được ghi như kết quả Dune. Quota, SSH/VPN, Slurm, GPU/MIG và hiệu chỉnh 48–60 MIG-hour vẫn thuộc S-05.

**M2: Đang triển khai theo gate.** M2-03 có pilot leader schedule cho ba epoch; M2-05 có planner/job-array/checkpoint và synthetic smoke; M2-01 preflight nguồn 6/6 epoch Tier A; M2-02 có sampling manifest cho 40 epoch và source preflight 40/40. M2-02 hiện có 1,728,000 slot mẫu (10% trong 40 epoch được chọn; 1.1461% trên toàn bộ frame 349 epoch), 2,955,840 slot buffer, nhưng chưa tải CAR body hay tạo Parquet. S-01 chưa chốt cửa sổ treatment; S-05 chưa xác minh HPC. Xem [M2-01 evidence](pipeline/evidence/m2-01/README.md), [M2-02 evidence](pipeline/evidence/m2-02/README.md), [M2-03 evidence](pipeline/evidence/m2-03/README.md), [M2-05 evidence](pipeline/evidence/m2-05/README.md) và [J1 job guide](jobs/README.md).

## Tiến độ pipeline

- **M1-01 — Môi trường:** hoàn thành; build Apptainer và smoke test dataset mẫu đã chạy trên máy local. HPC/GPU/MIG chưa được xác minh.
- **M1-02 — Program ID DEX/launchpad:** hoàn thành; [registry và bằng chứng RPC/sample](programs/README.md), [báo cáo explorer UI cho 14 ID](programs/evidence/explorer-ui-2026-11-13/program-explorer-verification.json).
- **M1-03 — CAR reader, schema Parquet, pilot 2.000 slot:** ingestion và QC hoàn tất. Có 1.988 block, 12 slot không có block, 2.369.349 transaction, 7.864.175 instruction, 1.319 swap được decoder CPMM giải mã, không có lỗi fetch/parse hoặc signature trùng. Trong 400 candidate có trạng thái `failed`, transaction tương ứng đều thất bại; 4 candidate còn `unknown` do payload 40 byte chưa giải thích. 522.931 candidate của venue khác chưa có decoder. Báo cáo và giới hạn nằm trong [CAR pipeline README](pipeline/README.md). Ba giao dịch mẫu khớp explorer UI về signature, slot, status, fee, fee payer và CPMM program; [báo cáo/hash](validation/explorer-ui-20261113/m1-03-explorer-ui-validation.json) và [ảnh chụp](validation/explorer-ui-20261113/). Token transfer amounts/decimals đối chiếu qua finalized RPC.
- **M1-04 — Đối chiếu nguồn độc lập (hoàn tất bằng fallback public RPC):** Dune UI vẫn view-only, chưa có query result. Đã hoàn tất đối chiếu raw-chain trên đủ 1.988 block (2.000 slot, 12 slot trống): 1.319 local `swap_base_input` so với 1.323 RPC; overlap khóa 1.319/1.319, không sai trường trên hàng khớp; bốn hàng RPC thêm đều có payload 40 byte ngoài quy tắc 24 byte của local decoder. Checksum 497/497 response hợp lệ. Sai khác raw RPC/local là 0,302343%, không phải sai khác Dune; Dune-specific `<1%` vẫn chưa đo. Xem [báo cáo M1-04 public RPC](pipeline/validation/m1_04_public_rpc.md), [tiến độ Dune](validation/m1-04-dune-progress.md) và [pipeline query README](pipeline/validation/README.md).
- **M1-05 — đo local và dự toán:** phần nghiệm thu local đã hoàn thành. Cached replay 2.000 slot qua audit với peak RSS 1,0254 GiB, elapsed 949,15 giây, CPU 612,29 giây. Dự toán M2 ghi riêng các giả định tuyến tính; quota HPC, SSH/VPN, Slurm và GPU/MIG chưa xác minh và thuộc S-05. Xem [báo cáo M1-05](validation/m1-05-storage-budget.md), [ước tính tài nguyên M2](validation/m1-05-m2-resource-estimate.json), [benchmark](validation/m1-05-resource-benchmark.json), [kiểm kê C/D/E trước](validation/m1-05-local-storage-before-retry-20261113.json) và [snapshot cuối](validation/m1-05-local-storage-after-final-20261113.json). Cấu hình cache/test/temp trên ổ E nằm trong [hướng dẫn môi trường](environment/README.md).

- **M1-05 phương án lưu trữ có điều kiện:** scenario một bản Parquet + manifest sau audit là 3.417 TB (hoặc 6.833 TB với một backup), ngoại suy từ pilot và chỉ áp dụng nếu CAR nguồn còn tải lại được. Đây là steady-state, không phải peak scratch; chưa bật xóa raw và chưa đối chiếu được quota thật. Quota/HPC được để ở S-05.

- **Thu thập quota UIT — S-05:** [collector read-only](validation/collect_hpc_capacity.py) ghi quota home/scratch, filesystem trống, Slurm limits và GPU nhìn thấy mà không gửi job. Probe lịch sử cho thấy TCP/22 tới UIT timeout; chưa có snapshot quota thật. M1-05 local không còn chờ phần xác minh này.

### M1-05 capacity planning update — 2026-11-13

A fresh inventory measured all six Tier A CARs at 4.445 TB total; sizes come from HTTP HEAD and CAR bodies were not downloaded. Combining those CARs with the pilot-extrapolated raw+Parquet plan gives 13.745 TB with a provisional 25% margin, or 27.490 TB with one backup copy. If CARs stay remote, the raw+Parquet-only estimate is 8.188 TB for one copy or 16.377 TB with a backup. The raw+Parquet values remain linear extrapolations from a 2,000-slot window; none of these scenarios establishes UIT quota sufficiency. See [the budget report](validation/m1-05-storage-budget.md), [dated pilot measurement](validation/m1-05-storage-measurement-20261113.json), [Tier A CAR measurements](validation/m1-05-tier-a-car-sizes-20261113.json), and [scenario JSON](validation/m1-05-tier-storage-scenarios.json).

## Tài liệu

- [Paper gốc](../../../Paper/Solana/14%20-%20SolanaMEV.pdf) — file được giữ ngoài repo nghiên cứu.
- [Đánh giá proposal](proposal-assessment-2026-11-02.md) — tổng hợp câu hỏi nghiên cứu, prior work, giới hạn causal identification, data gate và kế hoạch feasibility.
- [Bài thực hành transaction ngày 2](learning/day02/solana_day02_transaction_analysis.md) — phân tích một giao dịch game đã finalized; không phải case MEV.
- [Script lấy transaction mẫu](learning/day02/day02_read_transaction.py) và [JSON gốc](learning/day02/transaction_raw.json).

## Research feasibility gate

Kiểm tra lịch sử adoption BAM theo validator/epoch và đối chiếu với các slot thực tế do validator tạo. Đánh giá missingness, spillover, routing selection, coverage CAR/RPC, điều khoản dữ liệu, estimand và MDE trên một mẫu nhỏ có checksum. Chỉ mở rộng nếu các điều kiện này khả thi; chưa tuyên bố novelty hoặc causal effect.
