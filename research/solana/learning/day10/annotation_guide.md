# Day 10 — Annotation Guide & Evaluation cho Solana Sandwich Candidate

> **Trạng thái:** Tài liệu học tập. Bảng `evaluation_sheet.csv` chứa **18 tình huống giả lập (TOY DATA)**, không có signature, slot hoặc giao dịch Solana mainnet thật. Không trường hợp nào được xác nhận là một vụ tấn công.

## 1. Mục tiêu của buổi 10

- Đánh giá bộ lọc của Day 09 có tìm đúng **structural candidate** hay không.
- Học gắn nhãn độc lập dựa trên bằng chứng, thay vì coi kết quả thuật toán là sự thật.
- Phân biệt **candidate** (ứng viên cấu trúc) với **validated attack** (kết luận sau kiểm chứng thêm).
- Phân tích lỗi, tránh rò rỉ dữ liệu khi chia train/test.

## 2. Giải thích bằng ví dụ cực ngắn

**Precision — “Báo 10, đúng 8”:** Bộ lọc báo 10 ứng viên; người đánh giá xác nhận 8 trong số đó thật sự đạt tiêu chí *candidate*. Có 2 trường hợp báo nhầm.

\[
\mathrm{Precision}=\frac{TP}{TP+FP}=\frac{8}{8+2}=0.80=80\%.
\]

**Recall — “Có 12, tìm 8”:** Trong tập dữ liệu đánh giá, người đánh giá xác định tổng cộng 12 ứng viên phù hợp tiêu chí; bộ lọc tìm ra 8 và bỏ sót 4.

\[
\mathrm{Recall}=\frac{TP}{TP+FN}=\frac{8}{8+4}\approx0.6667=66.67\%.
\]

**F1-score** dung hòa cả hai:

\[
F_1=\frac{2PR}{P+R}=\frac{2\times8}{2\times8+2+4}=\frac{16}{22}\approx72.73\%.
\]

| Giá trị | Số lượng TOY | Cách hiểu |
|---|---:|---|
| TP | 8 | Dự đoán candidate, nhãn tham chiếu cũng candidate |
| FP | 2 | Dự đoán candidate, nhãn tham chiếu không phải candidate |
| FN | 4 | Dự đoán không, nhưng nhãn tham chiếu là candidate |
| TN | 4 | Dự đoán không và nhãn tham chiếu cũng không |
| **Tổng** | **18** | Chỉ là ví dụ để học cách tính |

> **Điểm đặc biệt quan trọng:** “đúng” ở đây là **đúng theo tiêu chí structural candidate được công bố**, **KHÔNG** phải “đã chứng minh sandwich attack”. Không tính Precision/Recall tấn công thật nếu chưa có bộ nhãn tấn công được kiểm chứng độc lập.

## 3. Quy tắc gắn nhãn tham chiếu (gold structural candidate)

### 3.1. Điều kiện vào phạm vi

Một case thuộc phạm vi pilot nếu dữ liệu đầy đủ cho biết:

1. Có ba swap A, V, B được decode đáng tin cậy trên DEX/pool đã chọn (Day 05: phạm vi Raydium CPMM được giới hạn cụ thể).
2. Ba swap thuộc **cùng slot** và **cùng pool**.
3. `tx_index(A) < tx_index(V) < tx_index(B)` — index lấy từ toàn bộ block, không đánh lại sau khi lọc.
4. A và V cùng chiều; B ngược chiều với A.
5. Liên hệ A/B có bằng chứng sơ bộ theo quy tắc đã mô tả; không suy từ địa chỉ giống nhau hoặc token delta một cách máy móc.

**Gold = 1** khi hội đủ điều kiện *structural candidate* và có đủ chứng cứ để đánh giá. **Gold = 0** khi chứng cứ đầy đủ cho thấy ít nhất một điều kiện không được đáp ứng. Đây là quy ước đánh giá mô phỏng; chưa hề xác thực tấn công.

### 3.2. Khi nào không được ép về 0 hoặc 1?

- **ambiguous:** một phần mô hình xuất hiện nhưng thiếu quan hệ A/B, CPI chưa rõ hoặc hướng swap chưa giải được.
- **missing:** thiếu block, signature/slot/index, meta hoặc nội dung giao dịch cần thiết.
- **out-of-scope:** chứng cứ đầy đủ xác định không đạt định nghĩa pilot (ví dụ khác slot/khác pool).

Đối với **gold còn ambiguous/missing**, ghi `gold_structural_candidate` rỗng, `review_status=ambiguous` hoặc `missing`, **loại khỏi phép tính TP/FP/FN/TN** cho đến khi bổ sung được bằng chứng. Không tự động coi unknown là negative.

### 3.3. Thứ tự annotation thực tế

1. Ghi provenance: RPC/data source, slot, signature của A/V/B, thời điểm lấy dữ liệu, phiên bản decoder.
2. Kiểm tra tính đầy đủ của block và khả năng truy xuất lại.
3. Xác minh Program ID, instruction/CPI, pool, mint, vault, token decimals, hướng swap.
4. Kiểm tra thứ tự `tx_index` và bằng chứng liên hệ A/B.
5. Gắn `gold_structural_candidate` độc lập với `predicted_candidate` (người gắn nhãn không nên xem dự đoán trước).
6. Nếu còn bất đồng: reviewer thứ hai kiểm tra, ghi decision log và lý do.
7. Chỉ sau đó mới tổng hợp confusion matrix và metrics.

## 4. Schema của `evaluation_sheet.csv`

| Cột | Ý nghĩa |
|---|---|
| `case_id` | Mã case giả lập, E01–E18 |
| `dataset_source` | `toy`, tránh nhầm với mainnet |
| `slot` | Slot giả lập, **không** phải slot thật |
| `pool_id` | Mã pool minh họa |
| `a_index`, `v_index`, `b_index` | Vị trí ba giao dịch trong block giả lập |
| `bot_group` | Nhóm actor giả định, phục vụ minh họa leakage |
| `predicted_candidate` | 1: detector báo; 0: detector không báo |
| `gold_structural_candidate` | 1/0: kết quả gắn nhãn tham chiếu độc lập |
| `review_status` | `adjudicated_toy`; không có nhãn validated attack |
| `confusion_class` | TP, FP, FN hoặc TN |
| `evidence_note` | Lý do đánh giá bằng chứng |
| `split` | `toy_only`; không phải train/test thật |

## 5. Kiểm tra số liệu và công thức

Chỉ tính các dòng có `gold_structural_candidate` = 0 hoặc 1 và đã adjudicate. Công thức:

- `TP = count(predicted=1, gold=1)`
- `FP = count(predicted=1, gold=0)`
- `FN = count(predicted=0, gold=1)`
- `TN = count(predicted=0, gold=0)`
- `Precision = TP / (TP+FP)`
- `Recall = TP / (TP+FN)`
- `F1 = 2TP / (2TP+FP+FN)`

Nếu mẫu số bằng 0, báo **undefined / N/A**, không tự ý nói là 100%.

### Bảng confusion matrix của ví dụ

| | Gold candidate = 1 | Gold candidate = 0 |
|---|---:|---:|
| Predicted candidate = 1 | **TP = 8** | **FP = 2** |
| Predicted candidate = 0 | **FN = 4** | **TN = 4** |

**Kiểm tra chéo:** Predicted positive = 8+2 = **10**; Gold positive = 8+4 = **12**; tổng cases = **18**.

## 6. Vì sao chia random train/test có thể bị leakage?

Ví dụ: Một bot X thực hiện nhiều giao dịch với **cùng kiểu account/program**, cùng logic và nhiều giao dịch sát nhau trong một thời điểm biến động. Nếu chia ngẫu nhiên từng giao dịch, một phần hoạt động của X nằm trong train và phần còn lại nằm trong test. Mô hình có thể học **dấu vết của bot X** hoặc đặc trưng của đợt biến động đó, thay vì học mẫu sandwich tổng quát. Điểm test vì thế **cao giả tạo**.

**Cách chia đáng tin hơn (tùy câu hỏi nghiên cứu):**

- **Temporal holdout:** train ở giai đoạn trước, test ở giai đoạn sau; không trộn cửa sổ thời gian chồng nhau.
- **Group holdout theo actor/bot:** cùng nhóm địa chỉ/cluster liên hệ không được xuất hiện ở cả hai tập nếu đang đo generalization sang bot mới.
- **Group theo slot/block:** các case phát sinh từ cùng block/slot phải cùng một split để không rò rỉ ngữ cảnh.
- Nếu muốn đo **bot mới ở thời điểm mới**, cần kết hợp cả điều kiện thời gian và actor; báo cáo rõ mức độ đánh đổi kích thước mẫu.
- Không dùng nhãn suy đoán của detector làm ground truth để tự đánh giá chính nó.

> **Không thể đảm bảo chia sạch chỉ bằng signature:** Các signature khác nhau vẫn có thể cùng bot, pool, block hoặc chiến lược.

## 7. Từ kết quả Day 10 sang nghiên cứu thật

1. Dùng dataset thật đã qua QC của Day 08; chạy heuristic Day 09.
2. Chọn tập đánh giá bao gồm cả case bộ lọc **báo có** và **báo không**; nếu lấy mẫu theo tỉ lệ khác quần thể, phải báo rõ và thận trọng khi suy Precision/Recall toàn hệ thống.
3. Nhờ ít nhất một người gắn nhãn theo guideline, tốt hơn là có người thứ hai xử lý bất đồng.
4. Công bố số candidate, ambiguous, missing, out-of-scope; không gộp thành validated attack.
5. Đánh giá thêm theo pool, thời gian, actor chưa từng thấy, loại CPI và nguồn dữ liệu.
6. Muốn kết luận economic harm/profit cần phân tích phí, trạng thái pool trước/sau, hoặc replay/counterfactual phù hợp; A–V–B là chưa đủ.

## 8. Tự kiểm nhanh

- **Precision?** “Báo 10, đúng 8” → **80%**.
- **Recall?** “Có 12, tìm 8” → **66,67%**.
- **Một nguy cơ chia random?** Giao dịch của cùng bot hoặc cùng đợt biến động lọt vào cả train và test → leakage.

---

**Kết luận:** Day 10 chỉ hoàn thành bài tập và bộ dữ liệu đánh giá giả lập. Không có phép đo performance từ detector Solana mainnet thật trong hai file này.
