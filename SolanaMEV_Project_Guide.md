# SolanaMEV: trạng thái hiện tại và kế hoạch đến khi nộp bài

Cập nhật: 13/12/2026. Bản cũ (05/12/2026, hướng Elsevier) được giữ ở `SolanaMEV_Project_Guide_cu_20261205.md`.

| Mục | Nội dung |
|---|---|
| Bài báo | *Slot by Slot: ... MEV on Solana ...* (tiêu đề sẽ chỉnh lại khi chốt kết quả) |
| Tác giả | Tan-Vi Le, Tuan-Dung Tran (UIT, VNU-HCM; tác giả liên hệ: thầy Tran) |
| Tạp chí | IEEE Transactions on Dependable and Secure Computing (TDSC), mẫu IEEEtran, regular paper 12 trang (tối đa 18 trang có phí) |
| Bản thảo | Overleaf `6af595c489a23e91a2038e7d`. Thư mục `Slot_by_Slot__Solana_MEV_extracted/` trên máy là bản Elsevier cũ, không dùng nữa |
| Code | `NCKH_BlockChain/` (GitHub TanVi3001/SolanaMEV) |
| Bằng chứng mới nhất | `NCKH_BlockChain/research/solana/validation/evidence/strict-rule-20261212/README.md` và `.../rq2-prereg-20261213/ANALYSIS_PLAN.md` |

---

## 1. Chuyện gì đã thay đổi (12/12/2026)

Khi kiểm tra lại, nhóm thấy bộ phát hiện cũ (M3-02) phần lớn bắt các mẫu xuất hiện do ngẫu nhiên: số ca không vượt rõ đối chứng hoán vị. Kéo theo đó:

- Các con số chính của bản thảo cũ **không dùng được nữa** (xem mục 4).
- Nhãn ví dùng để huấn luyện mô hình nhận diện bot sinh ra từ bộ phát hiện cũ, nên kết quả AUPRC không còn cơ sở.
- Ước lượng BAM cũ không kết luận được gì, và replay cũ bị một vài slot chi phối.

**Quyết định:** giữ khung ba câu hỏi nghiên cứu (RQ1–RQ3) theo to-do của thầy, nhưng làm lại trên một luật phát hiện chặt hơn, có đối chứng ngẫu nhiên và kiểm chứng bên ngoài. Phần kiểm chứng trở thành điểm mạnh của RQ1. Mô hình nhận diện bot hạ xuống vai trò phụ hoặc bỏ.

> **Thầy Tran chưa đồng ý hướng này.** Phải trình bày và được thầy chấp nhận trước khi nộp.

---

## 2. Trạng thái từng phần

### 2.1. Dữ liệu và trích xuất swap: xong

- Mẫu Tier B: 546 cụm 64 slot, 3.448.667 pool swap. Tier A: 39 cụm, 20.609.742 swap (epoch 1019–1064).
- Bộ trích xuất swap v2.1.0 đọc vault của pool. Kiểm tra trên block gốc (`swap-extractor-v2-20261212/README.md`):
  - thu được khoảng 98–99% số chân swap thật;
  - độ chính xác 97,7–99,9% (nếu loại các chương trình chưa có trong danh sách);
  - bản v1 cũ chỉ bắt được 17–24% giao dịch có swap.

### 2.2. RQ1: đo sandwich có kiểm chứng: phần lõi xong

**Luật strict `m3-09-strict-v1.0.0`:** cùng một ví mua rồi bán 95–100% lượng đã mua trên cùng pool; chỉ swap một chân; còn lãi sau phí mạng; có ít nhất một swap của ví khác cùng chiều nằm giữa. Lớp chính là `same_slot_adjacent`: cả ba nằm trong một slot, nạn nhân đầu tiên cách lệnh vào tối đa 5 giao dịch.

**Thiết kế dev/holdout:**
- Chia 546 cụm theo hash thành 278 dev và 268 holdout.
- Chọn ngưỡng trên dev, đóng băng luật và tiêu chí đạt, rồi mở holdout đúng một lần.
- Tiêu chí đạt: số ca lớn hơn 5 lần mỗi đối chứng.

| Kết quả | Dev | Holdout |
|---|---:|---:|
| Ca lớp chính | 160 | 163 |
| Đối chứng hoán vị nhãn | 11,9 | 11,9 |
| Đối chứng hoán vị thứ tự | 20,7 | 20,5 |
| Đạt tiêu chí | có | có |

**Kiểm chứng bên ngoài (Jito):** dữ liệu bundle không được luật sử dụng.
- 194/323 ca có lệnh vào, nạn nhân và lệnh ra nằm chung một bundle.
- Lớp `same_slot_distant`: 0/108 ca.

**Kiểm chứng phủ:** 104/113 nạn nhân mà luật bundle độ dài 3 tìm được cũng nằm trong các lớp strict.

**Nhãn người, phiên bản 2:**
- 60 ca holdout mới, hai người gán tay. Đồng thuận 50/60, κ = 0,71 (bootstrap 0,57–0,85).
- Sau góp ý, nhãn cuối khớp 59/60.
- Ca strict cùng slot: 20/20 là SANDWICH.
- Câu hỏi 2–4 theo ngưỡng cố định gần với luật, nên kết quả này cho thấy ca của luật đáp ứng rubric, **không phải bằng chứng độc lập** rằng đó là tấn công.

**Nhãn người, phiên bản 1:** hai file trả về có dấu hiệu do công cụ sinh ra. Chỉ giữ làm bản nháp, **không được báo cáo** như đồng thuận giữa hai người.

**Tỷ lệ theo thời gian** (số ca trên 100.000 swap ở slot interior, khoảng tin cậy 95% bằng bootstrap):

| Nhóm epoch | Tỷ lệ |
|---|---:|
| Toàn bộ (323 ca) | 12,5 [5,0; 21,1] |
| 741–777 | 60,2 |
| 790–916 | 6,1 |
| 925–1072 | 1,3 |

**So với baseline đã công bố:** cấu trúc của Heimbach et al. (arXiv:2609.28115) được cài lại trong `heimbach_structure.json`. Luật M3-02 cũ **không phải** phương pháp của bài đó, vì thiếu bộ lọc persistence.

**Hạn chế đã biết:**
- Tier A không đạt tiêu chí: chênh lệch nạn nhân gần như phẳng, nhiều ca là trùng hợp ở pool đông.
- Cross-slot vượt đối chứng nhưng không chứng minh được là sandwich, nên **không báo cáo là sandwich**.
- Chưa trừ tip Jito khỏi lợi nhuận.
- Không bắt được tấn công khác ví, tấn công đi qua nhiều chặng (routed) và bonding curve, nên số ca chỉ là cận dưới.

### 2.3. RQ2: tác động của nâng cấp: đang chạy mẫu xác nhận

**BAM:**
- Đã ghép trạng thái BAM được 727/843 leader. Số ca dùng được trong giai đoạn BAM là 51/53, nhưng 38 ca rơi vào ba lượt leader, nên dữ liệu thăm dò không đủ để kết luận.
- Đã **đăng ký trước kế hoạch phân tích** (`rq2-prereg-20261213/ANALYSIS_PLAN.md`, có SHA-256) trước khi lấy mẫu xác nhận:
  - **Mẫu xác nhận:** 2.000 cụm ở epoch 940–963 và 8.000 cụm ở epoch 964–1084, seed 20261214. Không trùng với cụm đã xem.
  - **Mô hình chính:** hồi quy Poisson có hiệu ứng cố định theo leader và theo epoch, offset là log số swap, sai số chuẩn gom theo leader.
  - **Kiểm tra phụ:** so sánh cohort kiểu Callaway–Sant'Anna, kiểm định pre-trend, placebo hoán vị, độ nhạy.
  - **Quy tắc kết luận đã cố định:**
    - Khoảng tin cậy chứa 0: chỉ báo cáo cận, dạng "BAM không giảm tỷ lệ quá X%".
    - Pre-trend có p < 0,10: chỉ báo cáo là tương quan.
  - **Công suất thống kê:** với mức giảm 50% thì khoảng 0,6. Mức giảm từ 40% trở xuống nhiều khả năng không phát hiện được.
- Job lấy dữ liệu: `jobs/rq2_confirm_fetch.sbatch`, ước tính khoảng 3,5 ngày. **Cần kiểm tra trên HPC xem job đã chạy và còn bao nhiêu unit.**

**SIMD-0525 (dose-response) và Alpenglow (event study):** **chưa làm lại với luật strict.**
- Các số cũ (−21,64 cross-slot, +12,69 Alpenglow) dựa trên bộ phát hiện cũ nên không dùng được.
- Riêng tỷ lệ phí ưu tiên (priority-fee share) không phụ thuộc bộ phát hiện, có thể giữ nếu tính lại trên cùng mẫu.

### 2.4. RQ3: replay giảm thiểu: xong bản strict

- Dựng lại được 291/323 ca. Swap giữ lại để kiểm tra được dự đoán sai lệch dưới 0,1% ở cả 291 ca.
- 282 ca bằng SOL, 116 attacker: nạn nhân mất 75,6 SOL, attacker lãi 32,5 SOL. Ca lớn nhất chiếm 26,8% tổng thiệt hại.

**Mức giảm thiệt hại so với R0** (`replay_r0_r4.json`):

| Luật | Attacker tĩnh | Attacker thích ứng |
|---|---:|---:|
| R1 thứ tự ngẫu nhiên | 88,7% | 81,3% |
| R2 batch 100 ms | 94,5% | 28,9% |
| R2 batch 400 ms | 95,2% | 34,8% |
| R3 phạt leader | 20,3% | 4,3% |
| R4 MCP k=8 | 88,0% | 89,8% |

**Hạn chế:**
- Thời điểm đến là ước lượng (tx_index chia độ dài block nhân 400 ms), không phải số quan sát.
- Mỗi ca được replay riêng lẻ.
- Tập chiến lược thích ứng còn hẹp.
- Chỉ 34 ca nằm trong giai đoạn BAM.

### 2.5. Mô hình nhận diện bot (M5): tạm dừng

- Code chỉ là bộ phân loại nhị phân, dùng nhãn yếu sinh từ bộ phát hiện **cũ**.
- Nhánh đồ thị là attention theo quan hệ, đơn giản hơn HGT gốc, và không dùng thời gian của cạnh.
- Không có nhãn đáng tin để train lại. **Không đưa AUPRC cũ vào bài.**
- Có hai lựa chọn: bỏ hẳn khỏi bài, hoặc train lại trên nhãn strict và chỉ báo cáo như phần phụ. Phải ghi rõ giới hạn nhãn.
- Đã hủy các job train bằng CPU (340001–340006). Nếu giữ phần này, chỉ báo cáo GPU H200 MIG.

### 2.6. Bản thảo: phải viết lại theo số mới

| Phần | Trạng thái |
|---|---|
| Abstract, Intro, keywords, bib (đã gửi bản LaTeX trong chat ngày 11/12) | Văn phong và cấu trúc dùng được, **nhưng chứa số cũ** (93,2%, 97,0%, AUPRC 0,305, replay 61,1%/7,2%...). Phải viết lại |
| §IV mô tả M5 | Sai so với code (5 lớp, 128 hành động, 1.000 ví gán tay). Viết lại hoặc bỏ theo quyết định ở 2.5 |
| §VI Evaluation | Toàn bộ bảng cần thay bằng số strict. Bảng compute bỏ các dòng CPU-only và các dòng chưa đo |
| Hình 1 | Đã qua 7 vòng chỉnh. Còn lỗi ở nhánh B. Nên vẽ lại bằng draw.io, xuất PDF. Nếu bỏ M5 thì đơn giản hóa Phase II |
| Bib | Đã thêm `oldfaithful`, cần xác minh URL và tổ chức. Thứ tự từ `heimbach2023pbs` trở đi cần sắp lại |

---

## 3. Kế hoạch tiếp theo

### Giai đoạn A: chốt hướng với thầy (ưu tiên số 1)
1. Gửi thầy bản tóm tắt một trang gồm: lý do đổi luật, kết quả dev/holdout, Jito, nhãn v2, replay strict, kế hoạch RQ2 đã đăng ký trước.
2. Xin quyết định ba việc: (a) chấp nhận hướng "đo có kiểm chứng"; (b) giữ, train lại hay bỏ M5; (c) RQ2 chấp nhận kết quả dạng "cận" nếu không đủ công suất.

**Xong khi:** thầy trả lời bằng văn bản.

### Giai đoạn B: hoàn tất dữ liệu và phân tích
3. **RQ2 BAM:** theo dõi job `rq2_confirm_fetch` đến khi xong. Ghi số cụm bị loại theo QC. Ghi hash code phân tích (`CODE.sha256`), rồi chạy đúng một lần phân tích chính và phân tích phụ. Mọi thay đổi so với kế hoạch ghi vào `DEVIATIONS.md`.
4. **RQ2 SIMD-0525 và Alpenglow:** đăng ký trước kế hoạch tương tự (biến, mô hình, quy tắc kết luận), rồi chạy luật strict trên Tier A. Lưu ý Tier A không đạt tiêu chí ngẫu nhiên, nên có thể chỉ báo cáo chiều hướng hoặc cận.
5. **RQ1 bổ sung:** trừ tip Jito khỏi lợi nhuận; báo cáo cận dưới thiệt hại bằng USD; cập nhật bảng so sánh với Heimbach et al.
6. **RQ3:** thêm phân tích độ nhạy theo giả định thời điểm đến và trọng số proposer; báo cáo riêng 34 ca giai đoạn BAM.
7. **M5:** làm theo quyết định ở bước 2.

**Xong khi:** mọi khóa trong `values.tex` là `real` và có file bằng chứng đi kèm.

### Giai đoạn C: viết lại bản thảo
8. Viết lại Abstract và Intro, giữ cấu trúc và văn phong đã chốt, thay số và các contribution theo hướng mới.
9. Viết lại §IV (luật strict, dev/holdout, đối chứng), §V (kế hoạch RQ2 đã đăng ký trước) và §VI (các bảng mới).
10. §VII Limitations: các hạn chế ở mục 2.2–2.4.
11. Hình 1: vẽ lại bằng draw.io, xuất PDF. Hình 2–4: vẽ lại từ số mới.
12. Bảng compute: chỉ ghi các số đo được, kèm nguồn (`sacct`, log).

**Xong khi:** biên dịch được với `\PQFINAL` mà không lỗi, và không còn ô tô vàng.

### Giai đoạn D: kiểm tra trước khi nộp
13. Mỗi con số trong bài phải khớp với file bằng chứng. Mỗi `\ref` và `\cite` phải tồn tại. Danh mục tài liệu xếp theo thứ tự trích dẫn.
14. Kiểm tra giới hạn trang (12 trang tính cả tài liệu tham khảo và tiểu sử), tiểu sử và ảnh tác giả, Acknowledgment (khai báo nếu dùng AI tạo hình).
15. Đóng gói artifact công khai: code, danh sách slot mẫu, dữ liệu tổng hợp, file hash.
16. Thầy đọc duyệt bản cuối, rồi nộp qua ScholarOne của TDSC.

---

## 4. Số cũ không được dùng nữa

| Số cũ | Lý do |
|---|---|
| Precision 93,2% / recall 100% trên 299/301 ca | Đo cho bộ phát hiện cũ |
| 97,0% sandwich nằm ngoài bundle Jito | Bộ phát hiện cũ; luật strict cho kết quả ngược lại (194/323 ca nằm trong bundle) |
| 79,65% evasive, HHI, top-5 operator | Bộ phát hiện cũ |
| AUPRC 0,305 / 0,324 / 0,130, "leads 3 of 4 splits" | Nhãn yếu từ bộ phát hiện cũ |
| BAM −23,98 ± 52,61; cross-slot −21,64; Alpenglow +12,69 | Bộ phát hiện cũ |
| Replay R1 61,1%/7,2%, FBA 50,8%, MCP 80,7–86,4% | Replay cũ; thay bằng bảng ở mục 2.4 |
| κ = 0,75 (100 ca) | Đo trên bộ phát hiện cũ; thay bằng κ = 0,71 của nhãn v2 |
| `cost_fp_cpu_h`, `cost_total_days` | Đã bỏ train bằng CPU |

---

## 5. Rủi ro

- **Thầy không đồng ý hướng mới:** phải quay lại khung cũ, nhưng số cũ vẫn không dùng được. Cần trao đổi sớm.
- **RQ2 không đủ công suất:** rất có thể chỉ báo cáo được cận. Đây là kết quả hợp lệ theo kế hoạch đã đăng ký và theo to-do của thầy (yêu cầu báo cáo cả kết quả null).
- **Số ca ít và tập trung vào giai đoạn đầu:** cần nói rõ đây là cận dưới, không phải xu hướng toàn thị trường.
- **Đóng góp về mô hình yếu đi:** bài sẽ nghiêng về đo lường và kiểm chứng. Cần viết lại phần mở đầu để reviewer TDSC thấy rõ đóng góp về độ tin cậy (dependability) của phép đo.
