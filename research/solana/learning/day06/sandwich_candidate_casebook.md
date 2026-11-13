# Day 06 — Sandwich Candidate Casebook (TOY DATA)

> **Cảnh báo phạm vi:** Cả năm tình huống trong tài liệu này là **dữ liệu giả lập (toy data)**, **không phải transaction Solana thật**, và không được dùng để khẳng định đã phát hiện sandwich attack. Bài tập tập trung vào **phân loại chất lượng bằng chứng và ứng viên cấu trúc**.
>
> **Trạng thái:** Bộ casebook học tập; chưa có `validated` case, chưa chạy decoder/replay trên dữ liệu mainnet.

## 1. Mục tiêu học tập

- Áp dụng một bộ quy tắc phân loại **nhất quán** cho mẫu giả định `A → V → B`.
- Phân biệt **mẫu hình cấu trúc** (`candidate`) với **kết luận về hành vi tấn công/lợi nhuận hoặc thiệt hại** (chưa chứng minh).
- Nêu rõ chứng cứ nào đã quan sát, chứng cứ nào mới suy luận, và dữ liệu nào còn thiếu.
- Thiết kế trường dữ liệu có thể mở rộng để ghi nhận các giao dịch DEX thực tế ở các buổi sau.

## 2. Phạm vi pilot và quy ước

**Mẫu đang thử nghiệm:** ba giao dịch phân biệt A, V, B thỏa thứ tự quan sát `A_index < V_index < B_index` **trong cùng slot, trên cùng một pool**, với A/V là swap cùng chiều và B là swap đảo chiều của A. Việc A và B có cùng chủ thể kiểm soát cần được kiểm tra bằng chứng riêng. Mẫu này chỉ là **bộ lọc ứng viên**.

- **A (front leg):** swap được nghi là đứng trước V.
- **V (middle transaction):** swap trung gian; không mặc định là người dùng retail hay nạn nhân bị hại.
- **B (back leg):** swap được nghi là đảo chiều A.
- **`tx_index`:** chỉ số thứ tự transaction trong một block/slot khi có dữ liệu thứ tự đáng tin cậy; không thay thế thứ tự thực thi instruction/CPI bên trong một transaction.
- **Cùng slot:** ràng buộc quan sát trên dữ liệu on-chain của pilot, không cung cấp thông tin trực tiếp về mempool, Jito, giao tiếp off-chain hoặc ý định của tác nhân.
- **Cùng pool:** phải xác minh bằng địa chỉ account/pool và chương trình DEX, không kết luận chỉ từ tên token hoặc net token balance.

> **Giới hạn áp dụng:** Day 05 chọn hướng decoder Raydium CPMM với `swap_base_input`. Các tiêu chí trong casebook là quy tắc **giả định để luyện tập**, không có nghĩa decoder thực tế đã hoàn thiện.

## 3. Quy ước nhãn

| Nhãn | Cách sử dụng | Có thể kết luận điều gì? |
| --- | --- | --- |
| `out-of-scope` | Dữ liệu quan sát **đủ để xác nhận** mẫu không đáp ứng định nghĩa pilot ba chân, cùng slot, cùng pool | Không thuộc phạm vi cấu trúc đã chọn; **không** loại trừ các chiến lược MEV khác |
| `ambiguous` | Thấy một phần mẫu nhưng thiếu dữ liệu hoặc chưa xác minh được quan hệ quan trọng | Chưa đủ chứng cứ để quyết định là ứng viên |
| `candidate` | Đạt các tiêu chí cấu trúc **đang thử nghiệm**, gồm dấu hiệu liên hệ A/B sơ bộ | Chỉ là **ứng viên cần điều tra**, không phải tấn công đã chứng minh |
| `validated` | Chỉ dùng sau khi đối chiếu thủ công/độc lập với tiêu chí công bố rõ ràng | Không áp dụng cho bất kỳ tình huống toy nào trong tài liệu này |

**Quy tắc chống gán nhãn quá mức:** Nếu **thiếu dữ liệu**, không suy diễn từ việc “không nhìn thấy B” thành “không có B”; ghi `ambiguous`/`missing` và nêu giới hạn quan sát. Ngược lại, `out-of-scope` được dùng khi đã có đủ quan sát để xác nhận vi phạm phạm vi pilot.

## 4. Casebook — 5 tình huống giả lập

| ID | Quan sát giả lập | Nhãn | Lý do phân loại | Còn thiếu / ngoài phạm vi |
| --- | --- | --- | --- | --- |
| **C1** | A, V, B cùng slot; V swap pool **Q**, còn A/B swap pool **P**; danh tính pool được xác minh | **`out-of-scope`** | Vi phạm điều kiện **cùng pool** của pilot | Không xét tác động liên pool/cross-pool |
| **C2** | A, V, B cùng slot và cùng pool theo quan sát ban đầu; thứ tự phù hợp, nhưng **V chưa decode được** | **`ambiguous`** | Chưa xác minh đủ ba chân đều là swap và chiều giao dịch | Instruction/CPI, token flows, account mapping của V |
| **C3** | A/V/B là ba swap cùng pool đã decode; A/V cùng chiều, B đảo chiều; có **dấu hiệu sơ bộ** A/B liên hệ | **`candidate`** | Đạt các tiêu chí sàng lọc cấu trúc đang thử nghiệm | Kiểm chứng A/B độc lập, phí, lợi nhuận và tác động kinh tế, có thể cần state replay |
| **C4** | Đã kiểm tra **đầy đủ** block/slot và pool thuộc phạm vi; thấy A rồi V, nhưng **không có B phù hợp** | **`out-of-scope`** | Không đáp ứng điều kiện **ba chân** của định nghĩa pilot, với quan sát đầy đủ | Không loại trừ hành vi khác ngoài pilot |
| **C5** | A–V–B cùng pool, thứ tự và chiều swap phù hợp; **chưa xác minh A/B cùng kiểm soát**; V là bot arbitrage | **`ambiguous`** | Chưa có đủ bằng chứng liên hệ A/B; không mặc định V là retail hoặc bị hại | Dấu vết liên hệ A/B; mục đích và kết quả kinh tế nếu muốn nghiên cứu sâu |

### 4.1. Giải thích ngắn từng trường hợp

**C1 — Khác pool:** Dù ba giao dịch xuất hiện theo thứ tự A–V–B và trong cùng slot, V giao dịch tại Q còn A/B tại P. Pilot giới hạn một pool nên kết luận `out-of-scope` là đủ; không khẳng định các giao dịch này hoàn toàn không liên quan về kinh tế.

**C2 — Chưa giải mã được V:** Chỉ nhìn thấy vị trí, account hoặc token delta là chưa đủ để coi V là swap cùng chiều với A. Không ép nhãn `candidate` khi cấu trúc ba chân chưa được xác minh.

**C3 — Ứng viên cấu trúc:** Có đủ điều kiện để **đưa vào danh sách kiểm chứng tiếp**. Dấu hiệu A/B liên hệ chỉ là sơ bộ; chưa đo lợi nhuận ròng, phí, tác động lên V hoặc kiểm tra giả thuyết đối chứng.

**C4 — Thiếu B, nhưng dữ liệu đầy đủ:** Khi đã thực sự có dữ liệu đầy đủ trong phạm vi và không tồn tại B thỏa điều kiện, case không khớp mô hình ba chân. Nếu dữ liệu chưa đầy đủ, cần thay nhãn này bằng `ambiguous`, không dùng `out-of-scope`.

**C5 — Chưa xác minh liên hệ A/B:** A–V–B thuận mắt không đồng nghĩa cùng một tác nhân. Việc V là bot arbitrage cũng không chứng minh hay phủ định các tiêu chí kinh tế; với dữ liệu hiện tại, giữ `ambiguous`.

## 5. Checklist đánh giá một trường hợp mới

- [ ] Có nguồn dữ liệu, `slot`, transaction signatures và `tx_index` có thể truy xuất lại.
- [ ] Xác minh độ đầy đủ của block/slot và đủ ba giao dịch trong phạm vi kiểm tra.
- [ ] Xác minh DEX Program ID, pool, token mint, decimals, vaults và account mapping.
- [ ] Đã decode instruction/CPI và token flows của A, V, B; xác định chiều từng swap.
- [ ] Xác nhận thứ tự A–V–B từ dữ liệu đáng tin cậy, không chỉ từ thời điểm RPC trả về.
- [ ] Kiểm tra quan hệ A/B; tách **bằng chứng trực tiếp** và **suy luận/heuristic**.
- [ ] Đối chiếu token flows, fees; không xem net token delta là bằng chứng duy nhất.
- [ ] Ghi nhãn `structural_label` **riêng** với `economic_conclusion` (profit/harm/chưa đo).
- [ ] Nếu thiếu hoặc mâu thuẫn dữ liệu, ghi `ambiguous`/`missing` và lý do, không gán nhãn tấn công.
- [ ] Chỉ xem xét `validated` nếu có quy trình kiểm chứng độc lập và tiêu chí công khai.

## 6. Decision log mẫu

Dưới đây là **nhật ký giả lập**, không có signature hoặc slot thật. Các index chỉ dùng để minh họa cho dữ liệu đồ chơi, không tương ứng transaction mainnet.

| case_id | dataset_source | slot | A_index | V_index | B_index | same_pool | decoded | A_B_link_evidence | structural_label | economic_conclusion | missing_data |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- | --- | --- | --- |
| C1 | toy | fake | 10 | 12 | 14 | no (P/Q) | yes | not_assessed | out-of-scope | not_measured | cross-pool relation outside scope |
| C2 | toy | fake | 10 | 12 | 14 | provisional | partial (V missing) | unknown | ambiguous | not_measured | V instruction/CPI/token flows |
| C3 | toy | fake | 10 | 12 | 14 | yes | yes | preliminary | candidate | not_measured | independent A/B check, fees, state replay |
| C4 | toy | fake | 10 | 12 | — | yes | partial (A,V) | not_assessed | out-of-scope | not_measured | B absent in fully checked scope |
| C5 | toy | fake | 10 | 12 | 14 | yes | yes | unverified | ambiguous | not_measured | A/B control link, economic outcome |

### 6.1. Gợi ý schema khi chuyển sang dữ liệu thực

Giữ các cột ở bảng trên, đồng thời bổ sung: `A_signature`, `V_signature`, `B_signature`, `program_id`, `pool_address`, `input_mint`, `output_mint`, `swap_direction`, `block_completeness`, `source_rpc_or_indexer`, `evidence_refs`, `annotation_version`, `reviewer`, `review_notes`.

Một bản ghi thật cần tách **giá trị thô có thể kiểm tra lại** khỏi **phán đoán nghiên cứu**. Nếu cột bắt buộc chưa có dữ liệu, giữ giá trị `null`/`missing` thay vì điền giả định.

## 7. Quy trình phân loại đề xuất

```text
Input: block/slot + decoded transactions + evidence
   |
   v
Đủ dữ liệu để đánh giá phạm vi pilot?
   |-- Không --> ambiguous (hoặc missing ở trường dữ liệu)
   |
   v
Có A–V–B cùng slot, cùng pool, đúng thứ tự?
   |-- Không, đã xác minh đầy đủ --> out-of-scope
   |
   v
Cả 3 leg được decode và chiều swap phù hợp?
   |-- Chưa rõ/thiếu --> ambiguous
   |-- Không phù hợp, đã xác minh --> out-of-scope
   |
   v
Có dấu hiệu liên hệ A/B đủ theo bộ lọc đã công bố?
   |-- Chưa xác minh --> ambiguous
   |
   v
candidate --> kiểm chứng độc lập + phân tích kinh tế
   |
   v
Chỉ khi đạt tiêu chí kiểm chứng được định nghĩa trước:
validated (không áp dụng cho 5 toy cases)
```

## 8. Ghi chú phương pháp và giới hạn

1. Mẫu **A–V–B** chỉ tạo **ứng viên**. Các giao dịch cùng chiều/đảo chiều có thể xuất hiện tự nhiên, do arbitrage hoặc nhiều tác nhân độc lập.
2. **Cùng slot** là ràng buộc quan sát on-chain; không khẳng định một giao dịch từng xuất hiện trong mempool công khai, được chuyển qua Jito hay xuất phát từ một đường truyền off-chain cụ thể.
3. **Thứ tự transaction** không tự phản ánh đầy đủ quan hệ thứ tự giữa những instruction/CPI trong các giao dịch phức tạp; cần kiểm tra mức thực thi khi mở rộng phạm vi.
4. Không lấy giao dịch **Star Atlas SAGE** ở Buổi 2–4 làm swap DEX đã decode khi chưa có bằng chứng phù hợp.
5. Một decoder được thiết kế **không có nghĩa** đã có transaction nào được giải mã/đối chiếu thành công.
6. Tài liệu tham khảo do đề bài cung cấp: Gerzon et al., *IMC 2025*, DOI: <https://doi.org/10.1145/3730567.3764493>. Nghiên cứu về dữ liệu Jito không mặc nhiên đại diện cho mọi luồng giao dịch Solana; cần kiểm tra chính xác phương pháp và phạm vi trước khi trích dẫn một kết luận cụ thể.

## 9. Kết quả buổi 06

- [x] Tạo 5 tình huống **toy**, bao phủ: khác pool, thiếu decode, ứng viên, thiếu chân B trong dữ liệu đầy đủ, thiếu liên hệ A/B.
- [x] Áp dụng nhất quán bốn nhãn: `out-of-scope`, `ambiguous`, `candidate`, `validated` (không có trường hợp nào đạt `validated`).
- [x] Lưu bảng **decision log** với nguyên nhân và dữ liệu cần bổ sung.
- [x] Tách quyết định cấu trúc khỏi kết luận về lợi nhuận/thiệt hại.
- [ ] **Chưa thực hiện:** khảo sát hay gắn nhãn transaction Solana thật.
- [ ] **Chưa thực hiện:** state replay, đo lường phí, lợi nhuận hoặc tác động lên V.

**Kết luận:** Trong 5 tình huống giả lập: **2 `out-of-scope` (C1, C4), 2 `ambiguous` (C2, C5), 1 `candidate` (C3), 0 `validated`**. Đây là kết quả **luyện tập logic phân loại**, không phải kết quả phát hiện MEV trên Solana.
