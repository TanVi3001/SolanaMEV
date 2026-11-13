# Day 08 — QC Report (TOY DATA)

> **Đây là báo cáo kiểm tra dữ liệu giả lập.** Không phải kết quả thống kê Solana mainnet.

## 1. Dữ liệu kiểm tra

- File: `toy_transactions.csv`
- Số dòng đọc: **6**
- Số `signature` duy nhất: **5**
- Phạm vi: bản ghi ví dụ, gồm lỗi được cài cố ý để tập phát hiện.
- Không có RPC call hay xác minh giao dịch thật.

## 2. Hai lỗi QC cần tìm

| Lỗi | Quy tắc phát hiện | Kết quả trên file ví dụ | Quyết định |
| --- | --- | --- | --- |
| Trùng transaction | `signature` xuất hiện hơn một dòng | **1 dòng dư** (`TOY_SIG_A` xuất hiện 2 lần) | **FAIL** — khử trùng sau khi so khớp raw record. |
| Thiếu metadata | Thiếu trường quan trọng | **1 dòng thiếu `program`** (`TOY_SIG_C`), **1 dòng thiếu `tx_index`** (`TOY_SIG_D`) | **FAIL** — bổ sung từ nguồn đáng tin hoặc quarantine. |

### Đếm các trường bị thiếu

| field | missing count |
| --- | ---: |
| `signature` | 0 |
| `slot` | 0 |
| `tx_index` | 1 |
| `program` | 1 |
| `decode_status` | 0 |

### Phân bố decode_status (giả lập)

| status | số dòng |
| --- | ---: |
| `not_attempted` | 1 |
| `decoded` | 2 |
| `ambiguous` | 1 |
| `missing` | 1 |
| `out-of-scope` | 1 |

## 3. Ví dụ câu lệnh DuckDB để chạy lại trên CSV

```sql
-- DuckDB: nạp CSV, cố ý đọc text để kiểm tra null/rỗng trước.
CREATE OR REPLACE VIEW tx AS
SELECT * FROM read_csv('toy_transactions.csv', all_varchar = true);

-- Lỗi 1: signature trùng.
SELECT signature, COUNT(*) AS occurrences
FROM tx
GROUP BY signature
HAVING COUNT(*) > 1;

-- Lỗi 2: các trường thiết yếu bị rỗng.
SELECT *
FROM tx
WHERE NULLIF(TRIM(signature), '') IS NULL
   OR NULLIF(TRIM(slot), '') IS NULL
   OR NULLIF(TRIM(tx_index), '') IS NULL
   OR NULLIF(TRIM(program), '') IS NULL
   OR NULLIF(TRIM(decode_status), '') IS NULL;

-- Tùy chọn: kiểm tra trùng vị trí trong block.
SELECT slot, tx_index, COUNT(*) AS occurrences
FROM tx
WHERE NULLIF(TRIM(slot), '') IS NOT NULL
  AND NULLIF(TRIM(tx_index), '') IS NOT NULL
GROUP BY slot, tx_index
HAVING COUNT(*) > 1;
```

## 4. Ý nghĩa kết quả

- **FAIL** không có nghĩa blockchain sai: đây là **lỗi chất lượng bộ dữ liệu đang tập hợp**.
- Không tự gán `decoded` cho giao dịch thiếu metadata; giữ `missing`/`ambiguous` khi chưa đủ bằng chứng.
- Không dùng dữ liệu lỗi để tính thống kê sandwich hoặc suy ra MEV.
- Sau xử lý, chạy lại QC, lưu số dòng trước/sau cùng quy tắc chỉnh sửa.

## 5. Tiêu chí hoàn thành

- [x] Nêu đúng 5 cột: `signature`, `slot`, `tx_index`, `program`, `decode_status`.
- [x] Phân biệt **transaction** và **swap đã decode**.
- [x] Ghi hai lỗi QC: **trùng giao dịch**, **thiếu metadata**.
- [x] Báo cáo được số lỗi trên file **TOY DATA**.
- [ ] **Chưa thực hiện** QC trên dữ liệu Solana mainnet thật.

## 6. Kết luận

**Kết quả mẫu: QC = FAIL.** Cần xử lý trùng `TOY_SIG_A`, điền/khôi phục metadata thiếu cho `TOY_SIG_C`, `TOY_SIG_D` từ nguồn có thể kiểm chứng, rồi chạy lại kiểm tra. Không đưa các dòng lỗi vào phân tích sandwich.
