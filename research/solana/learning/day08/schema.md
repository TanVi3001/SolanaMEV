# Day 08 — Schema tối thiểu của transaction index

> **Phạm vi:** dữ liệu **giả lập (TOY DATA)** để học cách chuẩn hóa dữ liệu. Không có giao dịch Solana thật, và `decoded` trong file ví dụ không phải kết quả kiểm chứng on-chain.

## 1. Năm cột bắt buộc

| field | kiểu lưu đề xuất | có được rỗng? | ý nghĩa / cách lấy |
| --- | --- | --- | --- |
| `signature` | STRING | Không | Chữ ký đầu tiên của transaction, dùng làm mã định danh giao dịch. |
| `slot` | BIGINT (>= 0) | Không | Slot của block chứa transaction, lấy từ truy vấn block. |
| `tx_index` | INTEGER (>= 0) | Không | Thứ tự **0-based** trong mảng `getBlock.transactions[]`; không suy ra được chỉ từ `getTransaction`. |
| `program` | STRING | Không đối với bản ghi đủ dữ liệu | **Program ID mục tiêu** đang kiểm tra, ở đây là Raydium CPMM; không đồng nghĩa tất cả program transaction gọi. |
| `decode_status` | STRING (enum) | Không | Mức độ giải mã **swap**, khác với thành công/thất bại của transaction. |

**Giá trị `decode_status`:**

- `not_attempted`: chưa chạy decoder.
- `decoded`: decoder có bằng chứng phù hợp để xác minh thao tác swap trong phạm vi nghiên cứu.
- `ambiguous`: có dấu hiệu nhưng bằng chứng chưa đủ hoặc mâu thuẫn.
- `missing`: thiếu dữ liệu thiết yếu để kiểm tra.
- `out-of-scope`: không thuộc DEX/pool/instruction đã định nghĩa (không có nghĩa là giao dịch thất bại).

> Lưu ý: năm cột là **transaction index** chứ không phải chứng cứ đầy đủ của một swap. Khi dùng dữ liệu thật, muốn gắn `decoded` phải tham chiếu thêm instruction/CPI, pool/vault, mint, token amounts/flow và transaction metadata, đồng thời lưu provenance. Không được tự suy ra swap từ `preTokenBalances`/`postTokenBalances` đơn lẻ.

## 2. Transaction khác decoded swap

- **Transaction:** nhóm instruction được gửi và xử lý nguyên tử, xác định bằng `signature`; có thể chứa nhiều program call và nhiều swap.
- **Decoded swap:** một **sự kiện swap** bên trong transaction đã được xác minh đúng DEX program, instruction, pool và hướng token.
- `decode_status = decoded` là đánh giá **decoder**, không phải `meta.err = null`. Một transaction thành công vẫn có thể `missing` hoặc `out-of-scope`.

Ví dụ giả lập: `TOY_SIG_B` là transaction quan sát được nhưng swap vẫn `ambiguous` vì thiếu chứng cứ; không thể gọi là swap đã xác minh.

## 3. Khóa, quy tắc và giới hạn

1. **Đơn vị lưu:** 1 dòng / 1 transaction được chọn để lập chỉ mục. Trong một snapshot mainnet đã finalized, `signature` cần duy nhất; một chữ ký lặp lại là lỗi ingest/dedup.
2. `(slot, tx_index)` không được lặp giữa hai transaction trong cùng block nếu indexing đúng.
3. `signature`, `slot`, `tx_index`, `program`, `decode_status` cần đầy đủ để đưa bản ghi vào tập phân tích đã QC; bản ghi thiếu phải được báo lỗi/quarantine, **không đoán giá trị**.
4. `tx_index` phải tính trên **toàn block**, không phải thứ tự của các hàng sau khi lọc chỉ DEX.
5. Với multi-swap/multi-program, **không ép** tất cả vào một ô `program`: tạo bảng con `swap_events(signature, instruction_index, inner_instruction_index, dex_program, pool, input_mint, output_mint, ...)` khi mở rộng.
6. Quy ước phạm vi Day 05: **Raydium CPMM, `swap_base_input`**. Transaction Star Atlas Buổi 2–4 không tự động trở thành DEX swap được giải mã.
7. Phải giữ nguồn RPC, cấu hình truy vấn, thời điểm trích xuất và parser version trong manifest/provenance của dữ liệu thật.

## 4. Ví dụ CSV giả lập

```csv
signature,slot,tx_index,program,decode_status
TOY_SIG_A,465300001,0,CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C,decoded
TOY_SIG_B,465300001,1,CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C,ambiguous
TOY_SIG_C,465300001,2,,missing
```

`TOY_SIG_A` không phải Solana signature hợp lệ; **đây chỉ là tên giả lập**.

## 5. Checklist trước khi phân tích sandwich

- [ ] Có đủ 5 cột và kiểu dữ liệu phù hợp.
- [ ] Không trùng `signature` và không trùng `(slot, tx_index)`.
- [ ] Không có giá trị null/rỗng ở trường quan trọng trong tập đã QC.
- [ ] Các status nằm trong tập enum được công bố; `decoded` có bằng chứng truy xuất được.
- [ ] Không dùng `tx_index` từ tập đã lọc để kết luận thứ tự trong block.
- [ ] Dữ liệu thật phân biệt transaction index với swap-level evidence.

## 6. Tài liệu đối chiếu

- [Solana RPC JSON Structures](https://solana.com/docs/rpc/json-structures) — cấu trúc `getBlock.transactions[]`, signature, `meta`.
- [DuckDB: Parquet](https://duckdb.org/docs/data/parquet) — đọc/kiểm tra schema Parquet.
