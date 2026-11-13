# M1 — Environment and data pipeline

**Status:** Hoàn thành theo phạm vi được ghi trong Notion. Dune-specific comparison and actual UIT HPC capacity remain unverified.

| ID | Subtask | Kết quả ngắn | Evidence page |
|---|---|---|---|
| M1-01 | Dựng môi trường Apptainer solmev.sif | solmev.sif; danh sách phiên bản và hướng dẫn tái tạo | [Details](./M1-01.md) |
| M1-02 | Lập và xác minh danh sách program ID DEX/launchpad | Danh mục program ID đã xác minh | [Details](./M1-02.md) |
| M1-03 | Viết bộ đọc CAR, schema Parquet và chạy pilot 2.000 slot | Parquet pilot; log và QC 2.000 slot | [Details](./M1-03.md) |
| M1-04 | Đối chiếu số swap với nguồn độc lập (public RPC fallback; Dune view-only) | Bảng so sánh local vs public RPC, row-level mismatches và manifest SHA-256; Dune-specific delta chưa đo. | [Details](./M1-04.md) |
| M1-05 | Đo dung lượng CAR một epoch và dự toán quota HPC UIT | CAR/Parquet và throughput/CPU/RAM đo trên local; dự toán M2; quota HPC UIT, Slurm và GPU/MIG chưa xác minh (S-05). | [Details](./M1-05.md) |

Implementation is grouped under research/solana/environment, programs, pipeline, and validation. The raw pilot and large generated artifacts are local-only.
