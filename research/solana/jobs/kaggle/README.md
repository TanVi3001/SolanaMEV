# Kaggle Execution Setup (`SolanaMEV` — 30h/week GPU + Free CPU Ingestion)

Pipeline trên Kaggle được tách làm **3 Notebook** để **KHÔNG lãng phí 30 giờ GPU/tuần** vào việc tải dữ liệu hay xử lý Parquet:

| Thành phần | Slug Kaggle (`tvi3001/...`) | Tài nguyên | Tốn 30h GPU? | Nhiệm vụ chính |
|---|---|---|---|---|
| **Dataset code** | `tvi3001/solanamev-code` | Private Dataset (~1 MB) | Không | Chứa toàn bộ source code, `registry.json`, và config M2-01/M2-02 (không chứa raw/secrets) |
| **Notebook 1** | `tvi3001/solanamev-j1-ingest-cpu` | **CPU** + Internet ON | **0 giờ GPU** | Stream Old Faithful CAR (`--compact-dex-mode`), xuất Parquet (`slots`, `transactions`, `swaps`) |
| **Notebook 2** | `tvi3001/solanamev-m3-m6-detection-causal-replay-cpu` | **CPU** + Internet ON | **0 giờ GPU** | Chạy `M3-01/02/06`, rút `labels_manual.csv` (1.000 mẫu), xuất `m5_graph_bundle.json.gz`, kiểm tra `M6` |
| **Notebook 3** | `tvi3001/solanamev-m5-gnn-fingerprinting-gpu` | **GPU T4** + Internet ON | **Có (chỉ khi chạy train)** | Train `HGT + Sequence Transformer (<20M params)`, baselines (`GBDT/GAT/R-GCN`), 4 OOD splits × 5 seeds |

---

## Quy trình chạy từng bước trên Kaggle

### Bước 1 — Chạy Notebook 1 (`solanamev-j1-ingest-cpu`) trên CPU
1. Mở [solanamev-j1-ingest-cpu](https://www.kaggle.com/code/tvi3001/solanamev-j1-ingest-cpu) → kiểm tra **Accelerator = None (CPU)** và **Internet = On**.
2. Chạy thử **1 unit (`MODE = "smoke_e1064"` — unit `396`, 10.000 slots quanh Alpenglow handoff)** để đo tốc độ mạng & dung lượng thực tế (~vài chục phút).
3. Khi chạy ổn định, đổi sang **`MODE = "lean_boundary_batch1"`** (10 unit quanh 5 mốc nâng cấp = 100.000 slots) rồi bấm **Save Version → Save & Run All (Commit)**.
4. Khi chạy xong, vào tab **Output** của Notebook 1 → bấm **New Dataset** (đặt tên ví dụ `solanamev-j1-batch1`) để lưu Parquet vĩnh viễn trên Kaggle.
   - Nếu chạy thêm `lean_boundary_batch2` (10 unit giữa epoch = thêm 100.000 slots), tạo thêm dataset `solanamev-j1-batch2`.

### Bước 2 — Chạy Notebook 2 (`solanamev-m3-m6-detection-causal-replay-cpu`) trên CPU
1. Mở [solanamev-m3-m6-detection-causal-replay-cpu](https://www.kaggle.com/code/tvi3001/solanamev-m3-m6-detection-causal-replay-cpu) → giữ **Accelerator = None (CPU)**.
2. Ở cột phải **Input → + Add Input**, gắn thêm các Dataset output từ Bước 1 (`solanamev-j1-batch1`, ...).
3. Bấm **Save & Run All (Commit)**. Output sẽ sinh ra:
   - `m3_m6_out/m3-batch-summary.json` (kết quả heuristic M3-01, M3-02, HHI M3-06)
   - `m3_m6_out/labels_manual.csv` (1.000 mẫu phân tầng cho Vĩ gán solo `M3-04`) và `m3_m6_out/labels_manual_pass2_blind.csv` (100 mẫu xáo trộn ẩn nhãn để gán lại vòng 2 tính **intra-rater Cohen's κ**)
   - `m3_m6_out/m5_graph_bundle.json.gz` (đồ thị dị thể + chuỗi cho M5 GPU)
4. Lưu Output của Notebook 2 thành Dataset (ví dụ `solanamev-m3-m6-out`) và tải `labels_manual.csv` về local để gán nhãn tay.

### Bước 3 — Chạy Notebook 3 (`solanamev-m5-gnn-fingerprinting-gpu`) trên GPU T4 (dùng quỹ 30h GPU)
1. Mở [solanamev-m5-gnn-fingerprinting-gpu](https://www.kaggle.com/code/tvi3001/solanamev-m5-gnn-fingerprinting-gpu) → kiểm tra **Accelerator = GPU T4 x2** (hoặc P100).
2. Ở cột phải **Input → + Add Input**, gắn Dataset từ Bước 2 (`solanamev-m3-m6-out`, có file `m5_graph_bundle.json.gz`).
3. Bấm **Save & Run All (Commit)** → tự động train toàn bộ model chính, baselines, ablations × 4 OOD splits × 5 seeds và xuất `m5_out/table4_fingerprint_results.json`.

---

## Đồng bộ lại code từ máy local lên Kaggle
Mỗi khi sửa code trong `research/solana/`, chạy từ máy local:
```powershell
python research\solana\jobs\kaggle\package_kaggle_code_dataset.py --message "Update code"
```
