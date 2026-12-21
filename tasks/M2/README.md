# M2 — Thu thập dữ liệu lịch sử

**Notion status (2026-12-20):** **Hoàn thành (6/6 subtasks).**

All three non-overlapping 64-slot cluster samples totaling **12,546 clusters** and **60.50 million decoded swaps** across epochs 741–1084 (546 exploratory, 2,000 early extension, 10,000 pre-registered confirmatory, plus the 39-cluster high-density Tier-A slice) were streamed from Old Faithful CAR archives, quality-controlled, and archived.

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|---|
| M2-01 | Thu thập tầng A: epoch đầy đủ quanh mốc giao thức | Hoàn thành | High-density Tier-A slice (39 clusters, epochs 1019–1064) streamed and archived (`solanamev_tier_a`); evaluated under the order-permutation gate (`2.11×`, Fail — excluded from model training per quality gate). | [Open](https://app.notion.com/p/41696678cf8c81a1b6aafe6454935450) |
| M2-02 | Thu thập tầng B: 10% slot theo cụm 64 slot | Hoàn thành | 12,546 non-overlapping 64-slot clusters (`60.50M` decoded swaps): 546 exploratory (`3.45M`), 2,000 early extension (`13.08M`), 10,000 pre-registered confirmatory (`43.97M`, seed `20261214`). Raw 102 GB confirmatory archive backed up in 9 verified tar parts (`solanamev_rq2c_tar`). | [Open](https://app.notion.com/p/41696678cf8c81aeb2ebdce5f3776a61) |
| M2-03 | Lấy leader schedule mỗi epoch | Hoàn thành | Complete epoch leader schedules fetched via archive RPC `getLeaderSchedule` across all sampled epochs (`741–1084`) for turn-level causal panels (`103,066` leader turns, `851` leaders). | [Open](https://app.notion.com/p/41696678cf8c81ebb0ebdf35235b094f) |
| M2-04 | Xác minh trạng thái BAM và loại client từng validator | Hoàn thành | Validator-level BAM status mapped via `pipeline/bam_status_for_leaders.py` across all confirmatory epochs (`940–1084`), verified against public validator registries and sensitivity-checked (coding unknown BAM as zero). | [Open](https://app.notion.com/p/41696678cf8c812fac3be69497bfa096) |
| M2-05 | Triển khai J1 job array, checkpoint và manifest | Hoàn thành | Cluster-partitioned Parquet pipeline (`pipeline/run_pilot.py`, `pipeline/car_reader.py`) with HTTP 429/5xx retries, restart-safe unit skipping, and SHA-256 locked manifests. | [Open](https://app.notion.com/p/41696678cf8c816fb4c9d4b14cd370b5) |
| M2-06 | QC dữ liệu thu thập theo epoch/slot_range | Hoàn thành | Automated slot-completeness QC verified `100%` slot coverage across all 2,000 early clusters and full QC reports across confirmatory clusters ([qc_report.json](../../research/solana/validation/evidence/early-sample-20261215/analysis_469857/post_meta/qc_report.json)). | [Open](https://app.notion.com/p/41696678cf8c81e3a73be6e439366d52) |

Master summary: [LOCKED_RESULTS_ALL_RQS_20261219.md](../../research/solana/validation/evidence/LOCKED_RESULTS_ALL_RQS_20261219.md) · Paper Section IV & Table IV ([04_pipeline.tex](../../paper/sections/04_pipeline.tex)).
