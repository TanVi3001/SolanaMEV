# Buổi 2 — Phân tích transaction Solana thực tế từ `transaction_raw.json`

> **Loại tài liệu:** Ghi chú thực hành đọc dữ liệu on-chain (không phải báo cáo chứng minh MEV).
> **Dữ liệu gốc:** `transaction_raw.json` do người học thu thập bằng `getTransaction` (`encoding=jsonParsed`).
> **Phạm vi:** Chỉ phân tích các trường có trong JSON này; không giải mã bytes của instruction bằng IDL riêng và không xác minh nhãn program qua nguồn bên ngoài.

## 1. WHAT — Giao dịch này là gì?

Đây là transaction **thành công** có log gọi lệnh **`ScanForSurveyDataUnits`** tại sector **`[-6, -6]`** của chương trình SAGE và hai lời gọi nội bộ **`IncrementPoints`**. Những tên lệnh này cho thấy giao dịch gắn với thao tác quét tài nguyên/điểm của một ứng dụng game, **không thấy bằng chứng thực thi swap DEX** trong transaction được cung cấp.

| Trường | Giá trị từ JSON | Hiểu đơn giản |
| --- | --- | --- |
| Signature | `3GG18gRjTfg2dgy2em6KEmeG7tv5K4Sv5ciJHWkFfAyYsC29RRGo7XhgDogASqtC4g13TFUPr7fhKbfnuBTGwDFA` | Chữ ký định danh để tra cứu |
| Slot | **465.307.428** | Slot giao dịch được ghi nhận |
| Transaction index | **1** | Vị trí trong block (**đánh số từ 0**) |
| Block time (UTC) | 04/11/2026 12:48:03 | Thời gian ước tính của block |
| Giờ Việt Nam (UTC+7) | **04/11/2026 19:48:03** | Cùng thời điểm, đổi múi giờ |
| Transaction version | **0** | Format versioned transaction v0 |
| `meta.err` | `null` | Không có lỗi thực thi được báo cáo |
| Top-level instructions | **2** | Hai lệnh ở cấp ngoài |
| CPI/inner instructions | **2** | Hai lời gọi chương trình lồng nhau |
| `computeUnitsConsumed` | **113.546** | Compute units thực tế đã ghi nhận |
| `costUnits` | **118.382** | Chỉ số chi phí được RPC ghi thêm, không đồng nhất với CU |
| `meta.fee` | **5.102 lamports** = **0.000005102 SOL** | Phí giao dịch đã thu |

**Lưu ý:** `transactionIndex = 1` tức vị trí thứ hai nếu đánh số 0, không phải bằng chứng về sandwich hay giao dịch “mục tiêu”.

## 2. HOW — Transaction đã chạy những gì?

```text
Transaction (2 top-level instructions)
  │
  ├─ [0] ComputeBudget Program
  │      └─ Chương trình thiết lập compute budget; bytes chưa giải mã ở tài liệu này
  │
  └─ [1] SAGE Program
         ├─ Log: ScanForSurveyDataUnits
         ├─ Log: Sector [-6, -6]
         ├─ Log: SDU probability ≈ 0,05727
         │
         ├─ CPI #1 → Points Program: IncrementPoints
         │             └─ points_to_add = 0
         └─ CPI #2 → Points Program: IncrementPoints
                       └─ points_to_add = 0

⇒ Không có lỗi thực thi; state changes hợp lệ (nếu có) được commit.
```

### 2.1. Top-level instructions

| Index | Program ID | Vai trò quan sát được |
| --- | --- | --- |
| 0 | `ComputeBudget111111111111111111111111111111` | Compute Budget; cấu hình bằng dữ liệu mã hóa |
| 1 | `SAGE2HAwep459SNq61LHvjxPk4pLPEJLoMETef7f7EE` | Log báo `ScanForSurveyDataUnits` |

Lệnh SAGE ở cấp ngoài có **29 account tham chiếu**. Chỉ có một chữ ký top-level ở đây; **signer** trong `accountKeys[0]` là `VVpW4aBC7o83H6WvhquFk2aHkRjQFBEKJA5phMZGHb9`.

### 2.2. Hai CPI được ghi lại

`meta.innerInstructions[0].index = 1`: các lời gọi nội bộ thuộc top-level instruction ở **index 1** (SAGE). Cả hai đều gọi:

`Point2iBvz7j5TMVef8nEgpmz4pDr7tU7v3RjAfkQbM`

| CPI | Log | Points ban đầu | Points bổ sung | Points sau |
| --- | --- | --- | --- | --- |
| #1 | `IncrementPoints` | daily = **10.000**, earned = **8.260.000** | **0** | daily = **10.000**, earned = **8.260.000** |
| #2 | `IncrementPoints` | daily = **40.000**, earned = **37.731.883** | **0** | daily = **40.000**, earned = **37.731.883** |

> **Diễn giải đúng:** hai log **không cộng thêm điểm**. Điều đó **không** đồng nghĩa transaction thất bại, vì `meta.err = null` và các program đều báo `success`.

### 2.3. Ý nghĩa log `SDU probability`

```text
Program log: Instruction: ScanForSurveyDataUnits
Program log: Sector: [-6, -6]
Program log: SDU probability: 0.05727234873890726
```

Giá trị **0,0572723487 ≈ 5,73%** là xác suất do **chương trình ghi log** trong thao tác scan. Không được coi đó là **xác suất transaction thất bại** hoặc bằng chứng tài nguyên đã được trao thưởng. JSON này không đủ để xác minh chính xác cơ chế tính xác suất bên trong game.

## 3. Kết quả tài chính: SOL và token có thay đổi không?

### 3.1. SOL: account index 0 trả phí

| Phép đo | Lamports | SOL |
| --- | ---: | ---: |
| `preBalances[0]` | 1.256.894.794 | 1.256894794 |
| `postBalances[0]` | 1.256.889.692 | 1.256889692 |
| **Delta** | **-5.102** | **-0.000005102** |
| `meta.fee` | 5.102 | 0.000005102 |

**Nhận xét:** toàn bộ chênh lệch SOL tại account index 0 bằng đúng phí đã thu. Đối chiếu 31 cặp `preBalances/postBalances` không thấy account SOL nào khác có delta khác 0.

### 3.2. SPL token: ba balance records đều không đổi

| Account index | Token account address | Mint | Trước (raw) | Sau (raw) | Delta (raw) |
| ---: | --- | --- | ---: | ---: | ---: |
| 4 | `3HRyvVQep3ooNFGmcCG8SJAGFygRQQDFdiSXbDsdYX6w` | `SDUsgfSZaDhhZ76U3ZgvtFiXsfnHbf2VrzYxjBZ5YbM` | 3.426.153.295 | 3.426.153.295 | 0 |
| 5 | `7AnNeDXprEEy6YC5r1SYjADjkWoyxopfXBMMrg8SNAzW` | `SDUsgfSZaDhhZ76U3ZgvtFiXsfnHbf2VrzYxjBZ5YbM` | 45.588 | 45.588 | 0 |
| 6 | `E9zRjqPqu3FVZSRjFR5ffwSTRAxX6Prc8jXiiAobbC3S` | `foodQJAztMzX1DKpLaiounNe2BDMds5RNuPC6jsNrDG` | 0 | 0 | 0 |

Các bản ghi token này có `decimals = 0`, nên **raw amount bằng số lượng token hiển thị**. Tên **SDU/FOOD** được rút gọn từ chuỗi địa chỉ mint/log để dễ nhớ; chỉ dùng mint address làm khóa kỹ thuật, không coi nhãn này là metadata token đã xác minh ngoài chain.

**Kết luận có thể kiểm chứng:** ba token balance records được cung cấp có **delta = 0**. **Không được suy luận** từ đó rằng không hề có cập nhật trạng thái của account phi-token; các account game có thể thay đổi nội dung `data` mà các mảng token balances không phản ánh.

## 4. Một số chi tiết kỹ thuật đáng học từ JSON

- **31 `accountKeys`**, trong đó **15 địa chỉ trực tiếp** trong message và **16 địa chỉ được nạp qua Address Lookup Tables (ALT)**. Đây là ví dụ có thật về versioned transaction v0 sử dụng ALT.
- `source: "transaction"` và `source: "lookupTable"` trong `accountKeys` phân biệt địa chỉ được đưa trực tiếp so với địa chỉ từ bảng tra cứu.
- `stackHeight: 1` ở top-level và `stackHeight: 2` ở CPI cho thấy mức lồng lời gọi trong metadata; không phải độ sâu của cây Merkle.
- Các chuỗi `data` như `5k2cQw4xSusJjh` là **dữ liệu instruction đã mã hóa**. Muốn biết chính xác tham số byte-level phải dùng đúng IDL/decoder của program.
- **Không thấy token transfer instruction trong các CPI được ghi**; hai CPI chỉ được log là `IncrementPoints`. Vì vậy không có bằng chứng về swap DEX ở transaction này.

## 5. WHY — Có ích gì cho nghiên cứu Solana MEV?

| Câu hỏi nghiên cứu | Có kết luận được từ transaction này không? |
| --- | --- |
| Giao dịch thành công? | **Có:** `meta.err = null` |
| Có lời gọi CPI? | **Có:** 2 lần `IncrementPoints` |
| Người ký là địa chỉ nào? | **Có:** lấy từ `accountKeys`, có `signer=true` |
| Có biến động ròng ở 3 token records? | **Không:** cả 3 delta = 0 |
| Có gọi một DEX swap được giải mã? | **Không thấy bằng chứng** trong các instruction/log hiện có |
| Có thể kết luận đây là sandwich? | **Không** — một transaction này không đủ bằng chứng |
| Có biết ai đang điều hành signer? | **Không**, địa chỉ on-chain không tự cho danh tính |
| Có biết giao dịch đi qua kênh riêng nào? | **Không** từ JSON này |

**Đề xuất gán nhãn dữ liệu (cẩn trọng):**

```yaml
transaction_type_observed: "SAGE ScanForSurveyDataUnits"
execution_status: "success"
observed_dex_swap: false
sandwich_candidate_status: "not_assessed"
token_balance_delta_status: "zero_for_three_reported_accounts"
classification_basis: "instructions_and_logs"
```

**Vì sao `not_assessed` thay vì `sandwich=false`?** Vì muốn đánh giá sandwich cần **nhiều transaction, thứ tự trong block, cùng pool và bằng chứng kinh tế**, không chỉ bản JSON đơn lẻ. Giao dịch này phù hợp làm **case phi-DEX** cho bài học parser hơn là một case sandwich.

## 6. Bài tập tự kiểm tra (có đáp án)

1. **Tại sao transaction báo `Success` nhưng điểm không tăng?**
   Vì lệnh chính chạy thành công, còn hai log `IncrementPoints` có `points_to_add = 0`.
2. **Tại sao token delta bằng 0 vẫn không đủ kết luận "không có gì thay đổi"?**
   Vì dữ liệu của các account khác có thể thay đổi ngoài phạm vi token balances.
3. **Tại sao không thể gọi đây là sandwich attack?**
   Vì chưa có tập giao dịch liên quan, thứ tự, pool và bằng chứng theo tiêu chí phát hiện.

## 7. Checklist / nơi lưu bằng chứng

- [x] Xác định signature, slot, index, version, status.
- [x] Xác định 2 top-level instructions và 2 CPI.
- [x] Đối chiếu log scan và `IncrementPoints`.
- [x] Tính delta SOL, 3 token account có dữ liệu.
- [x] Phân biệt quan sát được với suy luận MEV.
- [ ] Nếu muốn giải mã tham số SAGE sâu hơn: cần tài liệu/IDL chính thức cho các program ID tương ứng.
- [ ] Buổi 3: dùng `getBlock` để tìm các transaction khác trong block và xác minh thứ tự.

**Tài liệu gốc cần giữ:** `transaction_raw.json`. Khi tái lập nghiên cứu, lưu thêm nơi truy vấn, thời gian truy vấn, mã nguồn parser, cấu hình RPC và checksum bản lưu.

**SHA256 của file JSON tải lên:** `db5fcdaa0cdef19c1243a0c9c21882117e7ff4f3c68afde88a985e9fdb68408a`
**Dữ liệu nguồn:** JSON đính kèm do người học cung cấp; mọi phép tính số liệu trong ghi chú này được đối chiếu từ file đó.

**Tài liệu tra cứu cấu trúc RPC:** [Solana — getTransaction](https://solana.com/docs/rpc/http/gettransaction) · [RPC JSON Structures](https://solana.com/docs/rpc/json-structures).
