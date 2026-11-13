# Day 09 — Heuristic Sandwich Candidate Detection (TOY DATA)

> **Phạm vi:** Bài thực hành về nhận dạng **ứng viên theo cấu trúc** trên Solana, không phải bộ phát hiện tấn công đã kiểm chứng. Tất cả slot, pool và giao dịch bên dưới đều **giả lập**. Không có dữ liệu mainnet hay bằng chứng gây thiệt hại thực tế.
>
> **Đầu ra:** `heuristic_spec.md` + 8 tình huống thử nghiệm. Dữ liệu máy đọc kèm theo: `toy_cases.csv`.

## 1. Mục tiêu

- Viết tiêu chí `same-slot + same-pool + A–V–B` để tìm **candidate**, không gán nhãn **confirmed attack**.
- Xử lý minh bạch trường hợp **ambiguous** khi thiếu dữ liệu.
- Giải thích tại sao mở rộng sang **cross-slot** có thể tăng *false positives*.

## 2. Thuật ngữ và giả định

| Ký hiệu | Ý nghĩa |
|---|---|
| **A** | Swap xuất hiện phía trước V, một chân **có khả năng** thuộc chiến lược sandwich |
| **V** | Swap ở giữa, giao dịch được xem xét về khả năng bị tác động |
| **B** | Swap phía sau V, ngược chiều A trong mẫu sàng lọc |
| **slot** | Slot chứa block đang xét; pilot chỉ so sánh giao dịch trong cùng một slot/block đầy đủ |
| **tx_index** | Vị trí giao dịch trong **toàn bộ** danh sách `getBlock.transactions`, chỉ số bắt đầu từ 0; không đánh số lại sau khi lọc DEX |
| **pool_id** | Địa chỉ pool đã đối chiếu với DEX program/vault/mint; không suy luận chỉ bằng token pair |
| **direction** | Chiều swap đã decode, thí dụ `X→Y` hoặc `Y→X` trong cùng một pool |

**Giả định cho pilot:** mỗi chân A, V, B là một **transaction khác nhau** có đúng một swap thuộc phạm vi (DEX/pool được decoder hỗ trợ), transaction thành công, có signature/slot/tx_index, và chiều swap đã đối chiếu token flow. Giao dịch multi-hop hoặc nhiều swap trong một transaction được tách khỏi pilot cho đến khi có quy tắc mapping rõ ràng.

> Lưu ý: vị trí trong block là **bằng chứng thứ tự quan sát**; riêng mẫu A–V–B không chứng minh kiểm soát chung, ý định, lợi nhuận hay quan hệ nhân quả. Cần xét khả năng thực thi song song và phụ thuộc tài khoản của Solana khi diễn giải trạng thái.

## 3. Quy tắc heuristic v0.1

Đặt `valid(x)` = giao dịch có metadata cần thiết, thuộc phạm vi decoder, swap **decode thành công** và `meta.err == null`.

Một bộ ba `(A,V,B)` được gắn nhãn **`candidate` ở mức structural screening** nếu đồng thời:

1. `valid(A) and valid(V) and valid(B)`.
2. `A.signature`, `V.signature`, `B.signature` là **ba signature phân biệt**.
3. `A.slot == V.slot == B.slot`.
4. `A.pool_id == V.pool_id == B.pool_id` (địa chỉ pool đã xác minh).
5. `A.tx_index < V.tx_index < B.tx_index` (không bắt buộc liên tiếp).
6. `A.direction == V.direction` và `B.direction == reverse(A.direction)`.

**Công thức ngắn để ghi nhớ:**

```text
Cùng slot + cùng pool + ba swap đã decode + đúng thứ tự A < V < B
+ A/V cùng chiều, B đảo chiều
=> STRUCTURAL CANDIDATE (KHÔNG PHẢI CONFIRMED)
```

Đây là **bộ lọc đơn giản, cố ý thiên về recall**. Tín hiệu liên hệ A/B (ví dụ dấu vết chung quyền kiểm soát), tính hợp lý kinh tế, fee/tip, reserve và phản thực (*counterfactual*) được lưu thành **các cột chứng cứ bổ sung**, không được tự suy ra từ cấu trúc. Với một bộ quy tắc nghiêm ngặt hơn như casebook Day 06, trường hợp chưa có chứng cứ liên hệ A/B có thể bị chuyển sang `ambiguous` ở **bước xét duyệt nâng cao**; không đánh đồng hai mức nhãn.

### Nhãn đầu ra

| Nhãn | Khi nào dùng | Điều tuyệt đối không suy ra |
|---|---|---|
| `candidate` | Đáp ứng đầy đủ cấu trúc v0.1 | Không đồng nghĩa tấn công, lợi nhuận hay thiệt hại đã được xác nhận |
| `ambiguous` | Dữ liệu cần cho kiểm tra còn thiếu/không đáng tin; không thể kết luận có đáp ứng mẫu hay không | Không được coi thiếu dữ liệu là bằng chứng tấn công |
| `out-of-scope` | Có **đủ dữ liệu liên quan** để thấy sai một điều kiện trong pilot | Không loại trừ những chiến lược MEV khác |
| `validated` | Chỉ dùng trong workflow kiểm chứng độc lập, có quy trình và bằng chứng công bố | Không được gán cho bất cứ ví dụ toy nào |

**Quy tắc ưu tiên:** điều kiện được xác minh là *sai* → `out-of-scope`; nếu chưa phát hiện điều kiện sai nhưng thiếu trường thiết yếu để kiểm tra → `ambiguous`; nếu đủ các điều kiện trên → `candidate`.

### Pseudocode

```python
def reverse(direction: str) -> str | None:
    return {"X_to_Y": "Y_to_X", "Y_to_X": "X_to_Y"}.get(direction)

def label_triple(A, V, B, block_complete: bool) -> str:
    # Chỉ áp dụng sau QC, mapping giao dịch -> swap và xác thực pool.
    if A is None or V is None:
        return "ambiguous"
    if B is None:
        return "out-of-scope" if block_complete else "ambiguous"
    if not block_complete:
        return "ambiguous"  # Tránh kết luận khi chưa có block đầy đủ.

    # Nếu biết chắc không cùng slot/pool hoặc sai thứ tự/chiều -> ngoài pilot.
    known = lambda x, name: x is not None and x.get(name) is not None
    if all(known(x, "slot") for x in (A, V, B)) and not (A["slot"] == V["slot"] == B["slot"]):
        return "out-of-scope"
    if all(known(x, "pool_id") for x in (A, V, B)) and not (A["pool_id"] == V["pool_id"] == B["pool_id"]):
        return "out-of-scope"
    if all(known(x, "tx_index") for x in (A, V, B)) and not (A["tx_index"] < V["tx_index"] < B["tx_index"]):
        return "out-of-scope"
    if all(known(x, "direction") for x in (A, V, B)) and not (
        A["direction"] == V["direction"] and B["direction"] == reverse(A["direction"])
    ):
        return "out-of-scope"

    required = ("signature", "slot", "pool_id", "tx_index", "direction", "decode_status", "tx_success")
    if any(not known(x, field) for x in (A, V, B) for field in required):
        return "ambiguous"
    if any(x["decode_status"] != "decoded" for x in (A, V, B)):
        return "ambiguous"  # Trường hợp decode fail rõ nguyên nhân ngoài phạm vi nên loại riêng tại decoder.
    if any(x["tx_success"] is not True for x in (A, V, B)):
        return "out-of-scope"
    if len({A["signature"], V["signature"], B["signature"]}) != 3:
        return "out-of-scope"
    return "candidate"
```

Pseudocode mô tả cách phân loại khi **đã biết bộ ba cần kiểm tra**; bước tìm/bắt cặp toàn bộ block cần bổ sung giới hạn số lượng ứng viên và loại trùng tổ hợp. `reverse(X→Y)=Y→X` chỉ có nghĩa khi so cùng pool và thứ tự token đã chuẩn hóa.

## 4. Tám tình huống giả lập

**Quy ước:** `P1/P2` là pool giả định; `X→Y` và `Y→X` là chiều đã chuẩn hóa; `?` là không biết; số trong ngoặc là `tx_index`. Mọi signature trong CSV là mã toy, không phải signature Solana thật.

| ID | Quan sát | Nhãn v0.1 | Giải thích | Cần bổ sung / lưu ý |
|---|---|---|---|---|
| **H01** | Slot 510001, P1: A(10) X→Y, V(12) X→Y, B(14) Y→X; cả 3 decoded | `candidate` | Đủ điều kiện cấu trúc | Chưa kiểm chứng chung kiểm soát A/B, phí và tác động kinh tế |
| **H02** | Slot 510002, P1: A(21) X→Y, V(22) **chưa decode**, B(23) Y→X | `ambiguous` | Chưa biết V có là swap đúng chiều không | Instruction/CPI, token flow của V |
| **H03** | Slot 510003: A(5)/B(11) ở P1, V(9) ở P2; cả ba decoded | `out-of-scope` | Không cùng pool | Liên pool nằm ngoài định nghĩa pilot |
| **H04** | A ở slot 510004; V/B ở 510005; cùng P1, chiều phù hợp | `out-of-scope` | Mẫu *cross-slot* bị loại khỏi pilot | Không kết luận có hay không có MEV cross-slot |
| **H05** | Slot 510006, P1: A(8) X→Y, **V(10) Y→X**, B(13) Y→X | `out-of-scope` | V khác chiều A | Không đáp ứng mẫu taker–taker đang thử |
| **H06** | Slot 510007, P1: chỉ có A(2), V(7); quét **đầy đủ block**, không có B phù hợp | `out-of-scope` | Không đủ ba chân trong dữ liệu quan sát đầy đủ | Nếu block chưa tải đủ, nhãn sẽ phải đổi thành `ambiguous` |
| **H07** | Slot 510008, P1: A(3) X→Y, V(**?**) X→Y, B(20) Y→X | `ambiguous` | Thiếu `tx_index` của V nên chưa xác minh được thứ tự | Cần `getBlock` đầy đủ, không đánh lại chỉ số từ tập con DEX |
| **H08** | Slot 510009, P1: A(31) X→Y, V(34) X→Y, B(37) Y→X; V là **bot arbitrage** | `candidate` | Đạt cấu trúc, dù V không phải retail | Không mặc định victim retail; chưa chứng minh thiệt hại và lợi nhuận |

**Tổng hợp:** `candidate = 2` (H01, H08); `ambiguous = 2` (H02, H07); `out-of-scope = 4` (H03–H06); `validated = 0`.

## 5. Vì sao cross-slot có thể tăng báo nhầm?

Khi mở cửa sổ từ **một slot** sang **nhiều slot**, số swap có thể ghép thành A–V–B tăng. Những thay đổi về giá do swap độc lập, arbitrage hợp lệ, biến động thị trường hoặc các tương tác pool giữa nhiều thời điểm có thể vô tình tạo ra **cùng chiều → cùng chiều → đảo chiều**. Mối quan hệ giả định giữa A và B càng khó chứng minh, và các thay đổi trạng thái trung gian gây nhiễu việc quy trách nhiệm kinh tế. Vì thế **mở rộng cross-slot có thể làm tăng false positives** nếu vẫn dùng cùng heuristic mà không có điều kiện chặt hơn. Đây là lập luận về nguy cơ, **không phải số liệu đo được**.

> Ví dụ dễ nhớ: A đổi X→Y trong slot 100; V đổi X→Y ở slot 101; B đổi Y→X ở slot 102. Chúng có thể là ba giao dịch độc lập. Ghép chúng lại chỉ vì cùng pool và đúng chiều sẽ dễ báo động nhầm.

## 6. Checklist chất lượng và chứng cứ

- [ ] Ghi `source`, `slot`, **signature thật**, `tx_index` lấy từ toàn bộ block và trạng thái `block_complete`.
- [ ] Xác thực DEX program, pool, vault, mints, decimals, và đối chiếu input/output của từng swap.
- [ ] Kiểm tra thành công/thất bại và mapping `transaction ↔ swap`, đặc biệt CPI/multi-hop.
- [ ] Đánh dấu rõ trường `unknown` thay vì điền ước lượng; lưu lý do `ambiguous`.
- [ ] Không suy ra A/B cùng chủ từ thứ tự, cùng pool hoặc net token delta.
- [ ] Phân biệt `structural_label` với `economic_conclusion` và `independent_validation`.
- [ ] Không gọi `candidate` là confirmed attack khi chưa kiểm chứng thủ công/độc lập.

## 7. Câu tự kiểm — đáp án ngắn

1. **Quy tắc:** Cùng slot + cùng pool + 3 swap decode + A trước V trước B + chiều phù hợp → **candidate**, không phải confirmed.
2. **Ambiguous:** V chưa decode → chưa xác minh đủ 3 swap nên chưa thể gắn candidate.
3. **Cross-slot:** Cửa sổ rộng hơn làm tăng các bộ ba trùng mẫu ngẫu nhiên và trạng thái/giá trung gian gây nhiễu → có nguy cơ báo nhầm cao hơn.

## 8. Tài liệu đối chiếu

- Solana RPC — `getBlock`: https://solana.com/docs/rpc/http/getblock
- Solana RPC JSON Structures — block, transactions, metadata: https://solana.com/docs/rpc/json-structures
- Solana Transaction Pipeline — xử lý và phụ thuộc tài khoản: https://solana.com/docs/core/transactions/transaction-pipeline

**Trạng thái hoàn thành:** hoàn tất **thiết kế heuristic và 8 test case toy**; chưa chạy trên Solana mainnet, chưa đo precision/recall hay economic harm.
