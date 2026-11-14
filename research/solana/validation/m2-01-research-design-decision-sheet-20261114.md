# M2-01 — Research Design Decision Sheet

**Ngày:** 2026-11-14 · **Trạng thái:** `DRAFT — CHỜ NHÓM/GIẢNG VIÊN DUYỆT`

Tài liệu này nêu các lựa chọn cần được duyệt trước khi khóa manifest Tier-A. Không chọn thay nhóm, không cho phép full collection và không tuyên bố causal effect.

## Audit hai Definition of Done của Notion

| DoD gốc | Đã nghiệm thu kỹ thuật | Còn thiếu / bị chặn |
|---|---|---|
| Có dataset Tier-A thật và mô tả chính xác cửa sổ mỗi mốc. | Các feature gates/effect boundaries đã kiểm chứng; source metadata/header/index preflight 6/6; có pilot e1020 128 slot và Alpenglow 256 slot. | Chưa duyệt research window/estimand; chưa có Tier-A đầy đủ cho từng mốc. e854 không được coi là BAM treated/control vì adoption theo validator **unknown**. |
| Có completeness/provenance report, gắn cờ giai đoạn thiếu dữ liệu. | Manifest, QC, checkpoint, Parquet row counts/checksums được rà cho pilot; e1020 và Alpenglow đều có hai lần chạy cùng RPC spot-check 3/3. | Chưa có completeness/provenance cho các cửa sổ Tier-A cuối. Index vắng không tự phân biệt skipped slot với archive omission. |

**Blocker dung lượng:** E: còn `30,578,343,936` byte lúc review. Ước tính M1-05 cho một full epoch là `818,836,448,490` byte raw + Parquet (margin 25%, ngoại suy từ pilot M1 2.000 slot), xấp xỉ 26,8 lần dung lượng trống hiện tại. Đây là dự toán, không phải M2 measurement hay HPC quota. Local full-epoch retention = **NO-GO**; S-05 quota/quyền HPC chưa xác minh.

## Facts đã xác minh — tách khỏi thiết kế đề xuất

- SIMD-0525 gate/effect: e1019→e1020 tại slot `440640000` (350 ms); e1023→e1024 tại `442368000` (300 ms); e1036→e1037 tại `447984000` (250 ms); e1052→e1053 tại `454896000` (200 ms).
- Alpenglow gate ở đầu e1064, slot `459648000`; consensus handoff ở `459653000`, cách gate 5.000 slot.
- Source preflight metadata/header/index 6/6 cho e854, e1020, e1024, e1037, e1053, e1064. Không tải full CAR body hoặc tính lại full-CAR SHA-256. Pre-epochs 1019, 1023, 1036, 1052, 1063 chưa có trong preflight này.
- Pilot e1020 hiện có là **post-only** `[440640000,440640128)`: 128/128 block, 0 skip/fetch error; không có pre-side pilot e1020. Alpenglow pilot `[459652872,459653128)` có 128 slot mỗi phía handoff, 244 block và 12 slot vắng khớp source index.
- Jito công bố early-mainnet BAM ngày 2025-09-25; đây không phải adoption start theo validator. Panel survivor tại e854 ghi 0 connected, 0 disconnected, 699 unknown. BAM adoption vẫn **unknown**; unknown không phải control.

## Proposed design — cần nhóm/giảng viên duyệt

Full-epoch cặp liền kề dưới đây là phương án, không phải causal windows đã chốt. Epoch thông thường có 432.000 slot.

| Mốc | Candidate pre / post `[start,end)` | Outcome / denominator dự thảo | Unit | Estimand dự thảo |
|---|---|---|---|---|
| Slot time 350 ms | e1019 `[440208000,440640000)` / e1020 `[440640000,441072000)` | Chưa chốt. Có thể thử `decoded swap events / produced blocks`, phải công bố decoder coverage. | Block; slot không có block báo riêng. | Mô tả chênh lệch riêng step 350 ms; không gọi causal effect khi chưa duyệt identification strategy. |
| Slot time 300 ms | e1023 `[441936000,442368000)` / e1024 `[442368000,442800000)` | Chưa chốt; duyệt mẫu số produced blocks hay eligible transactions và failed-tx policy. | Block. | Mô tả riêng step 300 ms; không gộp các slot-time steps thành một treatment. |
| Slot time 250 ms | e1036 `[447552000,447984000)` / e1037 `[447984000,448416000)` | Chưa chốt; báo decoder unsupported/missingness, không âm thầm bỏ. | Block. | Mô tả riêng step 250 ms, có xét các bước trước và xu hướng thời gian. |
| Slot time 200 ms | e1052 `[454464000,454896000)` / e1053 `[454896000,455328000)` | Chưa chốt; xác nhận denominator block hay eligible transaction. | Block. | Mô tả riêng step 200 ms; duyệt concurrent-change/confounder plan. |
| Alpenglow | Epoch option: e1063 `[459216000,459648000)` / e1064 `[459648000,460080000)`. Handoff option: `[459652872,459653000)` / `[459653000,459653128)` đã có pilot. | Chưa chốt. e1064 là epoch chuyển tiếp: 5.000 slot từ gate đến handoff. Pilot ghi 176 decoded swaps nhưng còn 60.659 unsupported candidates. | Block cho epoch; block/slot-side cho pilot handoff. | Chọn estimand riêng theo gate hay consensus handoff; pilot cục bộ không tự chứng minh causal effect. |

**Đề xuất để xem xét, chưa phê duyệt:** nếu mục tiêu là MEV, chọn `validated swap/MEV event rate` chỉ sau khi protocol gắn nhãn và decoder coverage được xác định. Nếu chưa đạt, chỉ báo DEX activity giải mã được và coverage, không coi decoded rows là MEV ground truth. Contrast kề epoch là mô tả trước/sau; causal estimand cần design/assumptions/controls được duyệt.

### Exclusions và confounders cần quyết định trước

- Không gán e854 treated/control theo ngày công bố; BAM unknown không phải untreated. e854 chỉ có thể là descriptive candidate nếu nhóm duyệt.
- Chốt cách phân biệt skipped slot, archive omission, fetch failure, block rỗng; không kết luận từ một index đơn lẻ.
- Chốt trước cách xử lý failed transactions, ngoài registry, unsupported/failed decode, duplicates và missing windows. Báo counts/denominator; không loại âm thầm.
- Confounders: protocol/client releases cùng kỳ; validator/leader/stake composition; DEX demand, liquidity, venue/route; priority fee/congestion; skipped/present blocks; decoder/registry changes và missingness; các slot-time steps trước đó. Alpenglow cần tách gate, 5.000-slot transition và handoff.

## Quyết định nhóm/giảng viên cần đưa ra

1. Milestone nào là primary (bốn step slot-time riêng, Alpenglow gate/handoff); e854 có được giữ descriptive không?
2. Cửa sổ full-epoch hay hẹp quanh boundary; Alpenglow đo gate hay consensus handoff; bề rộng và cách xử lý epoch e1064 hỗn hợp?
3. Primary outcome, denominator, observational unit, horizon, failed-tx policy và tiêu chuẩn decode/label coverage là gì?
4. Estimand là mô tả hay causal? Nếu causal, design/assumptions, controls, spillover và confounder plan nào được chấp thuận?
5. Duyệt exclusions, missing/skip rules, venue/program scope, overlap và QC thresholds.
6. Sau khi chốt scope mới xin nguồn lực. Local không giữ nổi một full epoch theo dự toán; quyền/quota HPC thuộc S-05. Không có job HPC nào được gửi.

## Trạng thái hiện tại

Chưa duyệt window/estimand và chưa chọn option manifest. Không thu full epoch. M2-01 giữ `Chờ kiểm chứng`; hai DoD trong Notion giữ nguyên.

## Evidence

- [Protocol timeline](protocol-timeline-20261113.md), JSON SHA-256 `555b3ed73040054de6d3e9738f01456e2e268c32152c6645e3f3059904bb7423`.
- [S-01 window proposal](research-window-proposal-20261114.md), JSON SHA-256 `e2a4f99c81c08d874ba3ac55b9fd609c5c77e50b6e7f1640c555a34161e25df5`.
- [M2-01 audit evidence](../pipeline/evidence/m2-01/design-decision-audit-20261114.json); [draft collection alternatives](../pipeline/configs/m2-01/tier-a-draft-alternatives-20261114.json).
- Pilot/preflight/test evidence was reused. No pilot/test rerun, full CAR, full epoch or HPC job was run for this review.
