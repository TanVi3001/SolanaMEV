# SolanaMEV

Mã nguồn, tài liệu nghiên cứu và bằng chứng tái lập cho project Solana MEV. Repo tổ chức theo milestone Notion và giữ rõ ranh giới giữa kết quả đã đo với kế hoạch/dự toán.

**GitHub:** [TanVi3001/SolanaMEV](https://github.com/TanVi3001/SolanaMEV) · **Private repository**

## Tiến độ

Snapshot theo task tracker ngày 13/11/2026; Notion là nguồn chuẩn cho trạng thái mới nhất.

| Hạng mục | Trạng thái | Ghi chú |
|---|---|---|
| M1 — Môi trường và pipeline | Hoàn thành theo phạm vi đã ghi nhận | M1-01 đến M1-05 có trang kết quả và liên kết bằng chứng. |
| M1-03 — CAR pilot | Pilot 2.000 slot đã chạy | 1.988 block, 12 slot không có block, 0 lỗi fetch/parse; decoder chưa bao phủ mọi DEX. |
| M1-04 — Đối chiếu nguồn | Public RPC fallback | Dune view-only; chưa có kết quả SQL hoặc discrepancy Dune-specific. |
| M1-05 — Tài nguyên | Đo local và dự toán M2 | Quota, SSH/VPN, Slurm, GPU/MIG UIT chưa xác minh; theo dõi tại S-05. |
| M2 — Historical data | Đang làm theo gate | M2-04 history expanded to 3,711 ValidatorHistory accounts; e854 still has 0 observed BAM statuses. M2-01 and M2-02 now have bounded local pilots; the latest M2-06 QC verifies these pilot outputs, but neither full Tier-A/B dataset nor a Dune export exists. S-01/S-05 remain open. See [M2 task overview](./tasks/M2/README.md). |
| M3–M7 | Chưa triển khai | These folders are task frames, not completed results. |

Nghiên cứu hiện ở giai đoạn feasibility. Repo chưa tuyên bố research gap đã xác nhận, detector có ground truth, nhãn mù đôi, hay causal effect.

## Cây thư mục

Tóm tắt nội dung được quản lý trong Git. Các README cấp thư mục chứa chi tiết chạy và đường dẫn bằng chứng.

    SolanaMEV/
    ├── README.md
    ├── PROJECT_BRIEF.md                 # Mục tiêu, phạm vi và ranh giới nghiên cứu
    ├── AGENTS.md                        # Quy ước làm việc
    ├── .gitignore
    ├── .gitattributes
    ├── tasks/
    │   ├── README.md                    # Snapshot milestone và task bổ sung
    │   ├── M1/
    │   │   ├── README.md                # Bảng overview output M1
    │   │   ├── M1-01.md                 # Runtime Apptainer
    │   │   ├── M1-02.md                 # Registry program ID
    │   │   ├── M1-03.md                 # CAR reader và pilot
    │   │   ├── M1-04.md                 # Đối chiếu RPC / Dune
    │   │   └── M1-05.md                 # Đo tài nguyên local
    │   ├── M2/README.md
    │   ├── M3/README.md
    │   ├── M4/README.md
    │   ├── M5/README.md
    │   ├── M6/README.md
    │   ├── M7/README.md
    │   └── S/README.md                  # Xác minh nguồn và hạ tầng
    └── research/solana/
        ├── README.md                    # Research handoff và tiến độ
        ├── proposal-assessment-2026-11-02.md
        ├── environment/
        │   ├── README.md
        │   ├── BUILD_STATUS.md
        │   ├── pyproject.toml, uv.lock
        │   ├── solmev.def, build.sh
        │   ├── activate-solana-env.ps1
        │   ├── activate-solana-wsl.sh
        │   └── smoke scripts
        ├── programs/
        │   ├── README.md, registry.json
        │   ├── verify_programs.py
        │   └── evidence/                 # Program và transaction mẫu
        ├── pipeline/
        │   ├── README.md
        │   ├── run_pilot.py, car_reader.py, bam_history.py, m2_06_qc.py
        │   ├── decoders.py, schemas.py
        │   ├── configs/
        │   │   └── m2-02/                   # 40 pinned candidate source configs
        │   ├── audit_pilot.py
        │   ├── measure_storage.py, measure_tier_a_cars.py
        │   ├── j1_jobs.py, tier_b_sampling.py
        │   ├── plan_storage.py, plan_m2_resources.py
        │   ├── evidence/
        │   │   ├── m2-02/                   # Sampling/preflight report and limits
        │   │   ├── m2-04/                   # BAM history aggregate and epoch coverage
        │   │   └── m2-06/                   # QC report and quality-by-range table
        │   └── validation/                  # RPC/Dune comparison
        ├── learning/
        │   └── day02–day10/              # Bài thực hành và toy fixtures
        ├── validation/
        │   ├── explorer-ui-20261113/
        │   ├── M1-03 và M1-04 reports
        │   └── M1-05 measurements/projections
        └── data/
            ├── README.md
            └── .gitignore                # raw/ và derived/ lớn lưu local

## Bắt đầu

1. Đọc [PROJECT_BRIEF.md](PROJECT_BRIEF.md) và [đánh giá proposal](research/solana/proposal-assessment-2026-11-02.md).
2. Xem [task index](tasks/README.md) và [output overview M1](tasks/M1/README.md).
3. Chuẩn bị runtime theo [hướng dẫn môi trường](research/solana/environment/README.md).
4. Đọc [pipeline README](research/solana/pipeline/README.md) trước khi chạy ingestion.

Pilot hiện bao phủ epoch 1064, slot 459648000–459649999. CAR khoảng 466 GB được đọc theo HTTP range và checkpoint, không tải toàn bộ file. Hướng dẫn environment/pipeline ghi rõ lệnh và điều kiện tái lập.

## Bằng chứng và giới hạn

- M1-04 dùng finalized public RPC làm fallback; không được gọi đây là kết quả Dune.
- Decoder hiện xử lý một phạm vi instruction Raydium CPMM. Candidate ở program khác hoặc thiếu dữ liệu được giữ là unsupported/unknown.
- Giao dịch trong bài học chỉ là ví dụ đọc dữ liệu, không phải nhãn MEV hay ground truth.
- Chưa có reviewer đôi độc lập; chưa kết luận victim loss, attacker profit, novelty hoặc causal effect.

## Dữ liệu và file sinh ra

Git giữ source, lockfile, recipe, tài liệu và bằng chứng nhỏ. CAR, Parquet, response JSON nén, SIF, cache, log và output run lớn bị ignore để lưu local theo [data README](research/solana/data/README.md). Không commit API key, paper gốc hoặc todo.docx; các tài liệu đó được giữ ngoài repo.

## Liên kết nhanh

- [M1 details](tasks/M1/README.md)
- [Solana research handoff](research/solana/README.md)
- [Program registry](research/solana/programs/README.md)
- [Môi trường Apptainer](research/solana/environment/README.md)
- [CAR pilot và schema đầu ra](research/solana/pipeline/README.md)
