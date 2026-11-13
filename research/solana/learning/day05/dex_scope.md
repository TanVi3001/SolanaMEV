# Bài B — Phạm vi DEX Decoder (Solana)

**Sản phẩm:** `day05/dex_scope.md`  
**Ngày thiết kế:** 2026-11-09  
**Trạng thái:** **Thiết kế phạm vi (design only)** — chưa có transaction Raydium CPMM thực tế được kiểm chứng và chưa triển khai decoder.

## 1. Mục tiêu

Xây dựng tiêu chuẩn bằng chứng để nhận diện **một lần swap hợp lệ** trên một DEX Solana. Trong giai đoạn đầu, ưu tiên độ đúng và khả năng truy vết; **không** suy diễn `swap` chỉ từ một số dư token thay đổi, token transfer hoặc tên ứng dụng trên explorer.

**Phạm vi MVP được chốt:**

- **Blockchain / cluster:** Solana **mainnet-beta**.
- **DEX:** **Raydium**.
- **Loại pool:** **CPMM (Constant Product Market Maker / Standard AMM)**; không phải Raydium AMM v4, CLMM hay các giao thức khác.
- **Loại instruction được decode:** `swap_base_input` (exact input), một swap CPMM đơn lẻ. Instruction có thể là top-level hoặc CPI nếu có đủ dữ liệu để quy chiếu chính xác.
- **Đơn vị đầu ra:** Một **swap event/instruction được xác minh**, không mặc định coi cả transaction chỉ có một swap.
- **Chưa hỗ trợ:** `swap_base_output`, nhiều swap trong cùng transaction, multi-hop, các hình thức swap không thể đối chiếu transfer.

## 2. Bảng thiết kế

| Hạng mục | Quyết định / điều kiện kiểm chứng |
| --- | --- |
| **DEX và pool type** | **Raydium CPMM**, pool loại constant product, **mainnet-beta**. Không trộn với AMM v4/CLMM. |
| **Program ID** | `CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C` — đối chiếu với **`declare_id!` trong repo Raydium** và tài liệu chương trình Raydium. **Đã xác minh theo mã nguồn/tài liệu, chưa độc lập kiểm chứng trạng thái triển khai on-chain trong buổi này.** |
| **Pool / vault** | Decode `pool_state` theo layout đúng phiên bản Raydium CPMM; đối chiếu program owner, `token_0_mint`, `token_1_mint`, `token_0_vault`, `token_1_vault`, `amm_config`. Hai vault của swap phải tương ứng hai vault trong pool, không trùng nhau; đối chiếu `mint` của SPL token account với mint trong pool. Nếu dùng PDA derivation, kiểm tra seeds/Program ID và lưu ý pool có thể dùng account được tạo theo phương án khác, nên không bắt buộc mọi pool state đều là PDA suy ra mặc định. |
| **Input / output** | Đọc hai token account và hai vault trong account list của instruction; map mint → decimals → raw amount → UI amount. Xác nhận hướng `token0→token1` hoặc `token1→token0` theo **input_vault/output_vault**, không theo tên token. Kiểm tra `amount_in`, `minimum_amount_out` trong instruction và transfer thực tế, bao gồm khả năng Token-2022 transfer fee. |
| **Các trường hợp loại trừ** | Program không xác định/khác CPMM, instruction ngoài `swap_base_input`, thiếu mapping account, CPI không xác định được, multi-hop hoặc nhiều swap cần phân rã, transaction thất bại. Các trường hợp ngoài mục tiêu **không được gắn `decoded`**. |
| **Trạng thái chứng cứ** | `decoded` / `ambiguous` / `missing` / `out-of-scope`, theo quy tắc ở mục 5. |

## 3. Quy trình xác minh một candidate swap

### Bước 1 — Đọc transaction thô

Thu thập tối thiểu: `signature`, `slot`, `version`, `transaction.message`, `meta.err`, `meta.innerInstructions`, `meta.preTokenBalances`, `meta.postTokenBalances`, và nếu có `meta.logMessages`.

- Duyệt **top-level instructions** và các **CPI inner instructions**.
- Resolve đầy đủ account indices. Với versioned transaction, phải tính cả địa chỉ tải từ **Address Lookup Tables (ALT)**; với dữ liệu `jsonParsed`, sử dụng danh sách account đã được RPC resolve đúng định dạng.
- Nếu `meta.err != null`: transaction **không phải một swap thực thi thành công** trong tập decoded.

### Bước 2 — Xác định DEX instruction

1. `programId` chính xác bằng Program ID CPMM mainnet đã nêu.
2. Decode **instruction discriminator** và đối chiếu với IDL/source phù hợp; chỉ chấp nhận `swap_base_input` trong MVP. **Không** chấp nhận chỉ vì có chữ “Raydium” trong nhãn explorer.
3. Trích `amount_in` và `minimum_amount_out` (số nguyên theo base units), cùng account list tương ứng.
4. Nếu một transaction chứa nhiều candidate swap hoặc CPI phức tạp, tách theo **instruction path/index**; ở MVP chưa có cơ chế phân bổ dòng token giữa nhiều hop thì đánh dấu ngoài phạm vi hoặc mơ hồ, không cộng net balance rồi gọi là một swap.

### Bước 3 — Đối chiếu pool và vault

1. Lấy `pool_state` từ account list instruction.
2. Đọc state theo layout CPMM phù hợp; `owner` của pool-state account phải là Program ID CPMM và dữ liệu state phải hợp lệ.
3. Đối chiếu `amm_config`, `token_0_mint`, `token_1_mint`, `token_0_vault`, `token_1_vault` với state.
4. `input_vault`/`output_vault` trong instruction phải khớp hai vault ở pool theo hai hướng ngược nhau; kiểm tra mint của từng vault, mint của token account người dùng và token program.
5. Nếu lấy account state bằng RPC ở **thời điểm hiện tại**, ghi rõ đó là **snapshot hiện tại**, không được ngầm coi là state tại slot giao dịch lịch sử. Muốn xác nhận state ở thời điểm lịch sử phải dùng bằng chứng archival/snapshot tương ứng hoặc phương pháp tái dựng đáng tin cậy.

### Bước 4 — Xác định lượng và hướng swap

- `input_mint` = mint của input vault; `output_mint` = mint của output vault.
- `direction` = `0_to_1` nếu input mint là `token_0_mint`, hoặc `1_to_0` trong trường hợp ngược lại.
- `raw_amount` là số nguyên nhỏ nhất của token; `ui_amount = raw_amount / 10^decimals`. Tránh dùng float để lưu giá trị nguyên chính xác.
- Từ **SPL Token / Token-2022 transfer instructions**, kiểm tra dòng tiền user input → pool input vault và pool output vault → user output. Phí giao dịch pool và **transfer fee của Token-2022** có thể làm `amount_in`, số lượng thực nhận bởi vault và số lượng thực nhận bởi user khác nhau.
- `preTokenBalances`/`postTokenBalances` là **net delta trên toàn transaction**, chỉ dùng hỗ trợ đối chiếu. Chúng **không** tự chứng minh amount/direction cho một swap riêng lẻ khi có nhiều thao tác trong cùng transaction.
- Event/log từ Raydium nếu có thể decode và gắn đúng instruction sẽ hỗ trợ cross-check, nhưng **không** được coi mọi log text là bằng chứng đáng tin độc lập.

### Bước 5 — Đánh nhãn và lưu chứng cứ

Chỉ đánh dấu `decoded` nếu đồng thời có: **giao dịch thành công; đúng Program ID; đúng instruction; mapping đầy đủ pool/vault/mint; hướng và lượng token khớp bằng chứng thực thi; không có xung đột hoặc thiếu dữ liệu ảnh hưởng kết luận.**

Lưu các trường truy vết tối thiểu: `signature`, `slot`, `parent_instruction_index`, `inner_instruction_index` (nếu có), `program_id`, `instruction_type`, `pool_id`, `input_vault`, `output_vault`, `input_mint`, `output_mint`, `input_decimals`, `output_decimals`, `amount_in_raw`, `amount_out_raw`, `direction`, `evidence_status`, `evidence_reason`, `source_snapshot_note`.

## 4. Pipeline tóm tắt

```text
Solana transaction (raw JSON)
       │
       ▼
Resolve account keys + ALT + top-level/CPI instructions
       │
       ▼
Đúng CPMM Program ID và swap_base_input?
       │
       ▼
Decode accounts ──► pool_state ──► token0/token1 + vault0/vault1
       │
       ▼
Kiểm tra mint + decimals + direction + instruction args
       │
       ▼
Đối chiếu token transfers / CPI / event / net balance (khi đủ)
       │
       ▼
Gắn evidence_status và lưu dấu vết chứng cứ
```

## 5. Chính sách trạng thái chứng cứ

| Trạng thái | Ý nghĩa | Ví dụ |
| --- | --- | --- |
| **`decoded`** | Đủ chứng cứ và kiểm tra nhất quán để xác minh **một swap CPMM exact-input đã thành công**. | ID, discriminator, pool/vault/mint, amount/direction và token transfers cùng khớp. |
| **`ambiguous`** | Có tín hiệu liên quan đến swap nhưng **chưa thể quyết định chắc chắn** hoặc bằng chứng mâu thuẫn. | Mapping account có xung đột; không tách được hai swap trong cùng transaction; không xác định chính xác transfer thuộc swap nào. |
| **`missing`** | Thiếu trường dữ liệu bắt buộc để đưa ra quyết định, kể cả khi giao dịch có vẻ liên quan. | Thiếu `meta`, missing resolved ALT keys, thiếu instruction data, thiếu bằng chứng chuyển token cần thiết. |
| **`out-of-scope`** | Nhận dạng được giao dịch/trường hợp **nằm ngoài phạm vi MVP**. | Star Atlas interaction; Raydium AMM v4/CLMM; `swap_base_output`; multi-hop chưa được hỗ trợ; tx thất bại (kèm `failed_tx`). |

**Quy tắc ưu tiên:** Đánh `out-of-scope` khi đã biết chắc giao dịch không thuộc đối tượng đang xét; `missing` nếu thiếu bằng chứng thiết yếu; `ambiguous` khi có chứng cứ nhưng không thể giải quyết nhất quán; chỉ `decoded` khi toàn bộ kiểm tra vượt qua. Không tự điền token mint, decimals, pool ID hoặc lượng token bị thiếu.

## 6. Ví dụ về record đầu ra (mẫu schema, KHÔNG phải giao dịch thực tế)

```json
{
  "signature": "<real_signature_required>",
  "slot": null,
  "program_id": "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C",
  "instruction_type": "swap_base_input",
  "pool_id": null,
  "input_mint": null,
  "output_mint": null,
  "amount_in_raw": null,
  "amount_out_raw": null,
  "direction": null,
  "evidence_status": "missing",
  "evidence_reason": "template_only_no_real_transaction"
}
```

## 7. Những điều không được kết luận quá mức

1. **Star Atlas không mặc nhiên là DEX swap.** Các transaction Star Atlas ở Buổi 2–4 chỉ là dữ liệu luyện đọc transaction, instruction/CPI/token balances; giữ nhãn **chưa xác minh swap** và không đưa vào tập ground truth `decoded swap`.
2. `decoded swap` **không đồng nghĩa** `sandwich attack` hay MEV. Kết luận về MEV cần quy tắc và bằng chứng bổ sung: nhóm giao dịch, quan hệ tác nhân, thứ tự, tác động giá và giả thuyết đối chứng.
3. AMM không phí ở **Bài A** chỉ là giả lập trực quan. **CPMM thực tế có fee, rounding, và có thể có Token-2022 transfer fee**; không dùng thẳng công thức không phí để xác nhận lượng token thực tế.
4. Tài liệu và mã nguồn hỗ trợ xác nhận địa chỉ/thiết kế, nhưng **chưa thay thế việc kiểm tra một transaction và account state thực tế**. Không ghi `tested` hay `verified on-chain` nếu chưa làm.

## 8. Checklist để hoàn thành bản MVP sau này

- [x] Chốt DEX, pool type, cluster và instruction được hỗ trợ.
- [x] Đối chiếu CPMM mainnet Program ID với mã nguồn chính thức.
- [x] Chốt tiêu chuẩn `decoded / ambiguous / missing / out-of-scope`.
- [ ] Kiểm tra deployment Program ID trên mainnet tại thời điểm chạy thí nghiệm; lưu RPC endpoint, slot/thời gian quan sát.
- [ ] Chọn **transaction CPMM thật** có `swap_base_input` thành công, lưu `signature`, slot và raw JSON.
- [ ] Đối chiếu pool/vault/mint/decimals theo bằng chứng tại slot phù hợp.
- [ ] Kiểm tra transfers, direction, raw amounts (bao gồm fee nếu có).
- [ ] Xây decoder và unit test ít nhất: 1 decoded; 1 missing; 1 ambiguous; 1 out-of-scope.
- [ ] Gắn mỗi kết luận với evidence record có khả năng kiểm tra lại.

## 9. Nguồn tham khảo chính thức

1. [Raydium CPMM source — `declare_id!` và các instruction](https://github.com/raydium-io/raydium-cp-swap/blob/master/programs/cp-swap/src/lib.rs)
2. [Raydium CPMM — cấu trúc `PoolState`](https://github.com/raydium-io/raydium-cp-swap/blob/master/programs/cp-swap/src/states/pool.rs)
3. [Raydium CPMM — `swap_base_input` accounts, events, fee và transfer](https://github.com/raydium-io/raydium-cp-swap/blob/master/programs/cp-swap/src/instructions/swap_base_input.rs)
4. [Raydium CPMM — khởi tạo pool/vault và PDA seeds](https://github.com/raydium-io/raydium-cp-swap/blob/master/programs/cp-swap/src/instructions/initialize.rs)
5. [Raydium program addresses](https://github.com/raydium-io/raydium-docs-v1/blob/main/reference/program-addresses.mdx)
6. [Solana RPC — JSON structures, innerInstructions, token balances, ALT](https://solana.com/docs/rpc/json-structures)

---

**Kết luận Bài B:** Phạm vi được **thiết kế rõ và có tham chiếu mã nguồn**, chưa có bằng chứng decode giao dịch Raydium CPMM thực tế. Khi có transaction thật, chỉ ghi `decoded` sau khi tất cả điều kiện nhận dạng và đối chiếu được thỏa mãn.
