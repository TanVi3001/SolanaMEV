# Day 07 — Order Flow & Observability trên Solana

> **Loại tài liệu:** Ghi chú học nhanh + thiết kế nghiên cứu.  
> **Sản phẩm:** `day07/order_flow_observability.md`  
> **Phạm vi:** Hai tuyến chuyển tiếp giao dịch đến leader validator; những gì có thể và không thể suy ra từ ledger / `getBlock`.  
> **Giới hạn:** Không phân tích transaction mainnet cụ thể; không gán nhãn sandwich attack hay xác nhận sử dụng Jito/BAM từ dấu hiệu on-chain đơn lẻ.

## 1. WHAT — Order flow và observability là gì?

- **Order flow:** Đường đi của transaction/bundle từ nơi gửi qua các lớp chuyển tiếp và lập lịch cho đến validator tạo block (leader).
- **Observability:** Mức độ có thể quan sát và kiểm chứng các sự kiện trên đường đi đó từ nguồn dữ liệu cụ thể.
- **Ledger / `getBlock`:** Chủ yếu cho biết *giao dịch nào đã được ghi vào block*, thứ tự hiển thị của chúng và metadata thực thi. Ledger **không ghi toàn bộ** lịch sử các yêu cầu đã gửi hoặc bị loại trước khi được đưa vào block.
- **Ngoài chuỗi (off-chain):** Các sự kiện nhận bundle, hàng đợi, kết quả đấu giá, trạng thái BAM Node, hoặc lý do từ chối có thể chỉ nằm trong hệ thống/log/API ngoài ledger.

**Quy tắc nghiên cứu:** `observed on-chain` ≠ `known submission path` ≠ `known intent`. Có sự xuất hiện của giao dịch trong block không chứng minh nó đến từ route nào.

## 2. HOW — Vẽ hai route tổng quát đến validator

```mermaid
flowchart TD
    subgraph R1["ROUTE 1 — Chuyển tiếp giao dịch thông thường"]
        A[Wallet / App / Bot] --> B[Solana RPC / RPC Provider]
        B --> C[Forwarding / TPU, có thể dùng QUIC]
        C --> D[Leader Validator]
    end

    subgraph R2["ROUTE 2 — Jito / BAM"]
        E[Searcher / App] --> F["Jito Block Engine\n(sendBundle / sendTransaction)"]
        F --> G["BAM Node (nếu leader dùng BAM)\nhoặc đường BE tới leader phù hợp"]
        E2["Searcher được cấp quyền DBI"] --> H["BAM Direct Bundle Ingest\n(QUIC hoặc JSON-RPC)"]
        H --> G
        G --> I[Leader Validator / BAM Validator]
    end

    D --> J[Thực thi và ghi nhận giao dịch đã land]
    I --> J
    J --> K[Ledger / finalized block]
    K --> L["getBlock: slot, danh sách tx, meta.fee, logs..."]
```

### Route 1 — RPC / chuyển tiếp thông thường

1. Người dùng hoặc ứng dụng ký transaction rồi gửi qua RPC.
2. Hạ tầng RPC chuyển tiếp transaction đến mạng/leader, có thể qua TPU và QUIC.
3. Leader validator tiếp nhận, kiểm tra, lên lịch và thực thi nếu transaction hợp lệ và được chọn.
4. Khi giao dịch land trong block, RPC có thể trả về thông tin của nó.

**Không suy diễn:** Hệ thống Solana không có một public mempool toàn cục, đầy đủ, giống giả định thường dùng trên Ethereum. Route này không bảo đảm người ngoài nhìn thấy transaction trước khi land.

### Route 2 — Jito Block Engine / BAM

1. Searcher/app có thể nộp bundle tới **Jito Block Engine (BE)**. Tùy loại leader, BE chuyển tiếp qua đường tương ứng; luồng BAM có thể đi qua **BAM Node**.
2. Một lựa chọn khác dành cho bên được cấp quyền là **Direct Bundle Ingest (DBI)**, gửi bundle thẳng tới BAM Node mà không qua BE. DBI áp dụng cho BAM leader, không phải mọi leader.
3. Thành phần ngoài chuỗi xác thực, mô phỏng và/hoặc xếp lịch bundle theo cơ chế liên quan; những bundle thắng/được chọn mới được chuyển tới validator để thực thi.
4. **Chỉ khi giao dịch land**, các transaction liên quan mới xuất hiện trên ledger. `bundle_id` và toàn bộ quá trình xét duyệt không trở thành các trường chuẩn của `getBlock`.

**Lưu ý:** Hai route là sơ đồ khái quát phục vụ học tập, **không phải** mô hình duy nhất cho mọi transaction. Các hạ tầng gửi và forwarding có thể khác nhau, và BAM là tầng lập lịch ngoài chuỗi, không phải một field có sẵn trong Solana RPC block.

## 3. Bảng observability: `field | source | observable? | confidence`

**Đọc bảng:** `observable?` được xét **khi chỉ có ledger / Solana RPC tiêu chuẩn**, đồng thời ghi rõ nguồn bổ sung nếu muốn xác minh off-chain. `confidence` mô tả độ tin cậy của phép quan sát/diễn giải, **không** phải xác suất transaction là MEV.

| field | source | observable? | confidence |
| --- | --- | --- | --- |
| `slot` | Slot gọi `getBlock`; hoặc `getTransaction(...).slot` | **Yes**, nếu block/tx truy xuất được | **High** — xác định slot chứa giao dịch; chỉ kết luận chắc sau khi dùng mức `finalized` phù hợp |
| `tx_index` | Vị trí trong `getBlock(...).transactions[]` | **Yes (derived)** — đánh số 0-based theo thứ tự mảng của block | **High** — khi lấy được **đầy đủ** danh sách giao dịch đúng block; đây là giá trị suy ra, không phải field riêng ở mỗi transaction |
| `fee` | `transactions[i].meta.fee`; metadata transaction | **Yes** — phí giao dịch on-chain tính bằng lamports | **High** — nếu metadata hiện diện; gồm phí cơ bản và phí ưu tiên, **không** mặc nhiên gồm Jito tip là một transfer riêng |
| `tip` | Token/SOL transfer trong transaction, `innerInstructions`, accounts nhận tip; đối chiếu `getTipAccounts` / dữ liệu Jito | **Partial** — có thể nhận ra transfer vào tip account; không có trường `tip` chuẩn trong `getBlock` | **Medium / conditional** — cần nhận diện đúng transfer, mục đích và trường hợp tip nằm ở transaction khác; không coi mọi chuyển khoản là Jito tip |
| `bundle ID` | Kết quả `sendBundle`, API `getBundleStatuses` / `getInflightBundleStatuses`, log của người gửi/BE | **No — UNKNOWN from ledger alone** | **High confidence in non-observability** — không tồn tại dưới dạng field chuẩn của `getBlock`; cần dữ liệu bổ sung mới liên hệ chắc chắn |
| `BAM status` | BAM Node / DBI / BE / telemetry vận hành, nếu có quyền truy cập | **No — UNKNOWN from ledger alone** | **High confidence in non-observability** — không có field RPC chuẩn cho việc bundle được BAM nhận, xét, xếp lịch, loại bỏ, v.v. |
| `rejected_bundle` / lý do bị loại | Log sender/BE/BAM, API trạng thái có phạm vi và thời hạn, nếu có | **No — UNKNOWN from ledger alone** | **High confidence in non-observability** — bundle không land không được ghi như một bản ghi từ chối trong block |
| `submission_route` / thời điểm đến leader | RPC/provider/BE/BAM/validator telemetry | **No — UNKNOWN from ledger alone** | **High confidence in non-observability** — ledger không cho biết chính xác first-seen time hay đường truyền off-chain |

### Ba khác biệt cần ghi nhớ

1. **`fee` ≠ `tip`:** `meta.fee` phản ánh phí mạng; Jito tip là cơ chế chuyển SOL bổ sung, có thể nằm trong transaction hoặc một transaction khác. Phân loại tip cần bằng chứng về transfer và ngữ cảnh.
2. **`tx_index` ≠ arrival time:** Vị trí giao dịch trong block không chứng minh giao dịch ấy đến validator đầu tiên hay được gửi trước ngoài chuỗi.
3. **Bundle land ≠ quan sát được bundle ID trong ledger:** Ngay cả khi thấy một chuỗi giao dịch liên tiếp, `getBlock` không chứng minh các giao dịch đó từng thuộc cùng một bundle.

## 4. Những trường buộc phải để `unknown` từ ledger đơn thuần

- **`bundle_id: unknown`** — chuẩn Solana `getBlock` không cung cấp ID của bundle từng được gửi tới Jito/BE/BAM.
- **`bam_status: unknown`** — ledger không công bố trạng thái nhận, lọc, đấu giá hay lên lịch bên trong BAM Node.
- **`rejected_bundle: unknown`** — không thể quan sát một bundle bị từ chối chỉ bằng danh sách giao dịch đã land.
- **`submission_route: unknown`** — không biết chắc transaction đi qua RPC thông thường, Block Engine, DBI hay tuyến chuyển tiếp khác.

**Không được biến `unknown` thành `no`.** Thiếu bằng chứng về bundle/BAM không có nghĩa chứng minh được chúng *không tồn tại* hoặc *không được sử dụng*.

## 5. Câu tự kiểm

**Hỏi: Có thể suy ra bundle bị từ chối từ `getBlock` không?**

**Đáp: Không.** `getBlock` chỉ trả dữ liệu block được ghi nhận, không liệt kê các bundle bị từ chối trước khi land. Một bundle không thấy trong block có thể chưa từng được gửi, chưa được chọn, hết hạn, thất bại trong mô phỏng, land ở slot khác, hoặc không đủ dữ liệu quan sát; **không thể chỉ từ `getBlock` kết luận “Rejected”**.

Muốn truy cứu một bundle cụ thể cần tối thiểu **bundle ID hoặc log gửi**, sau đó đối chiếu hệ thống trạng thái thích hợp. Ví dụ, `getInflightBundleStatuses` của Jito BE có các trạng thái `Pending`, `Failed`, `Landed`, `Invalid` trong **cửa sổ theo dõi giới hạn**. `Invalid` hoặc kết quả `null` không tự động đồng nghĩa bị từ chối vì cạnh tranh đấu giá. Với BAM DBI, khả năng quan sát khác BE; không áp dụng máy móc mọi API BE cho DBI.

## 6. Cách áp dụng khi phân tích sandwich candidates

Nếu đã giải mã được A, V, B và quan sát chúng cùng pool/cùng slot:

- Có thể ghi **thứ tự trong block**, `slot`, chữ ký và phí on-chain khi dữ liệu đầy đủ.
- Có thể xem đây là **structural candidate** theo bộ lọc của Day 06, nếu còn đáp ứng tiêu chí liên hệ A/B.
- **Không** được kết luận A/B cùng bundle, đi qua BAM, được ưu tiên bởi đấu giá, hoặc bundle nào đã bị từ chối chỉ từ thứ tự A–V–B.
- Khi thiếu quan sát off-chain, ghi `bundle_id=unknown`, `bam_status=unknown`, `submission_route=unknown`.
- Việc kết luận thiệt hại kinh tế/lợi nhuận cần một bước đánh giá **riêng**, không suy từ đường đi giao dịch.

**Record mẫu (minh họa schema; không phải mainnet):**

```yaml
case_id: toy_D07_01
source: toy
slot: fake
A_tx_index: 10
V_tx_index: 12
B_tx_index: 14
onchain_order: "A -> V -> B"
fee_lamports: unknown
tip_lamports: unknown
bundle_id: unknown
bam_status: unknown
submission_route: unknown
structural_label: ambiguous
economic_conclusion: not_measured
```

## 7. Checklist tự hoàn thành

- [x] Vẽ **hai route tổng quát** đến leader validator; chú thích nhánh BE và DBI trong route Jito/BAM.
- [x] Có bảng `field | source | observable? | confidence` cho `slot`, `tx_index`, `fee`, `tip`, `bundle ID`, `BAM status`.
- [x] Chỉ rõ **ít nhất hai trường** `unknown` từ ledger đơn thuần (đã nêu bốn).
- [x] Trả lời câu hỏi `getBlock` và rejected bundle đúng giới hạn quan sát.
- [x] Phân biệt structural candidate với bundle membership, BAM route và economic conclusion.

## 8. Nguồn tham khảo chính thức (truy cập 2026-11-09)

1. Solana — RPC JSON Structures: https://solana.com/docs/rpc/json-structures
2. Solana — RPC getBlock: https://solana.com/docs/rpc/http/getblock
3. Solana — Transaction Pipeline: https://solana.com/docs/core/transactions/transaction-pipeline
4. Solana — Fee Structure: https://solana.com/docs/core/fees/fee-structure
5. Jito — Low Latency Transaction Send / Bundle Statuses: https://docs.jito.wtf/lowlatencytxnsend/
6. Jito — Bundles (Block Engine vs BAM Direct Bundle Ingest): https://docs.jito.wtf/bundles/
7. BAM — Architecture / BAM Overview: https://bam.dev/docs/bam/bam-overview/
8. BAM — Direct Bundle Ingest: https://bam.dev/docs/bam/dbi/
9. BAM — Introducing Direct Bundle Ingest (2026-10-13): https://bam.dev/blog/introducing-bams-direct-bundle-ingest/

---

**Chốt Day 07:** Ledger mạnh ở quan sát **kết quả đã land**; yếu ở quan sát **quá trình off-chain trước khi land**. Không suy diễn bundle membership, rejected bundle hay BAM status từ `getBlock`.
