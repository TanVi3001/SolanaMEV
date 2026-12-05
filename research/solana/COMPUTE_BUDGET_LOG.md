# Compute Budget Log — SolanaMEV (Bảng IV · Bản 12/2026)

Ghi nhận đầy đủ **thời gian chạy thực tế**, **phần cứng (`machine`)**, **RAM/VRAM đỉnh**, **dung lượng đĩa**, và **mã commit** cho từng bước để nạp trực tiếp vào **Bảng IV (`Compute budget`)** trong `paper.tex` (`manuscript/results/*.jsonl`).

## 1. Bảng tổng hợp thời gian & phần cứng đã đo thật

| Bước (`todo.docx` 12/2026) | Key Bảng IV | Phần cứng (`machine`) | Thời gian thực (Wall / CPU-h) | RAM / Disk đỉnh | Commit | Trạng thái |
|---|---|---|---|---|---|---|
| **Bước 1 — Ingest Tầng A (`w1–w5`, Gói 1: `20` units, `85k` slots, 9 epochs)** | `cost_fetch_h` (phần 1) | `kaggle-cpu-4vcpu-30gb` (5 workers song song, `0` GPU) | **~8,5h wall** (~`42,5` worker-h; ~2,1h/unit 5k) | Peak RAM ~`15 GB` (<30 GB) · ~`10–12 GB` Parquet | `09af2dc` | **COMPLETE (20/20)** |
| **Bước 1 — Ingest Tầng A (`w6–w10`, Gói 2: `19` units, `95k` slots, `e1064` + 8 giữa)** | `cost_fetch_h` (phần 2) | `kaggle-cpu-4vcpu-30gb` (5 workers song song, `0` GPU) | **~9,5–11h wall** (~`48,5` worker-h; ~2,5h/unit 5k) | Peak RAM ~`15 GB` · ~`12–14 GB` Parquet | `41c15d4` | **COMPLETE (19/19)** |
| **Bước 1 — Tổng Tầng A trên Kaggle (`w1–w10`: `39` units, `180k` slots, 10/10 epochs)** | `cost_fetch_h` | `kaggle-cpu-4vcpu-30gb` (5× song song) | **~19,5h wall** (**~`91,0` worker-h**, `0` GPU-h) | Peak RAM ~`15 GB` · ~`22–26 GB` Parquet | `41c15d4` | **COMPLETE (39/39)** |
| *(Tham chiếu benchmark OOM `u00396` 10k slots)* | *(engineering note)* | `kaggle-cpu-4vcpu-30gb` (1 worker) | `5,17h` → dừng OOM (`exit -9`) tại `9.350/10.000` slots | Chạm trần `30 GB` RAM → fix sang `--unit-slots 5000` | `09af2dc` | Đã khắc phục |
| **Bước 2 + 4 + 5 — Detection + Graph + Causal + Replay (`nb2` v6 trên `w1–w10`)** | `cost_detect_h`, `cost_graph_h`, `cost_causal_h`, `cost_replay_h` | `kaggle-cpu-4vcpu-30gb` (`0` GPU) | *(Đang chạy từ `22:25` 05/12; benchmark `nb2` v5 trên 16 ranges = `53,4` phút)* | Chờ đo từ `nb2` v6 | `41c15d4` | **RUNNING** |
| **Bước 3 — Train M5 GNN + Baselines + Ablations (`nb3` v2.0.0, `<5M` params, 140 runs)** | `cost_fp_gpu_h` | `kaggle-gpu-t4-16gb` (NVIDIA Tesla T4) | *(Chờ chạy ngay sau `nb2` v6; `m5_gpu_trainer.py` tự ghi `elapsed_seconds` & `peak_vram_mb`)* | Chờ đo tự động | `41c15d4`+ | Sẵn sàng |
| **Bước 1b — Ingest Tầng B (BAM) *(tùy chọn trên HPC-UIT)*** | `cost_fetch_b_h` | `uit-hpc-cpu` (`solmev.sif`) | *(Chờ chạy trên HPC-UIT)* | Chờ đo | — | Dự kiến |

## 2. Quy ước ghi nhận cho Bảng IV & Mục VI-A (`paper.tex`)
- Mọi giá trị thật sau khi hoàn tất từng bước sẽ được append vào [results/compute_budget.jsonl](file:///e:/BlockChain/NCKH_BlockChain/research/solana/results/compute_budget.jsonl) đúng 5 trường (`key`, `value`, `run`, `commit`, `machine`) theo hướng dẫn Mục 5 của `todo.docx` bản `12/2026`.
- Ghi rõ cả **Wall-clock time** (khi chạy song song 5 worker CPU trên Kaggle) và **Tổng CPU worker-hours** để minh bạch tuyệt đối với reviewer.
