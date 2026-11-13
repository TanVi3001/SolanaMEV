# M2 — Thu thập dữ liệu lịch sử

**Notion status snapshot (2026-11-13):** Đang làm.

This page mirrors the M2 task order in Notion. “Chờ kiểm chứng” means a local artifact exists but a research or infrastructure gate is still open; it is not a completion claim.

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|
| M2-03 | Lấy leader schedule mỗi epoch | Chờ kiểm chứng | Source/export pilot for epochs 1037, 1053, 1064; 1,296,000 schedule rows. Epochs 1020/1024 and final window selection remain unresolved. [Evidence](../../research/solana/pipeline/evidence/m2-03/README.md) | [Open](https://app.notion.com/p/41696678cf8c81ebb0ebdf35235b094f) |
| M2-05 | J1 job array, checkpoint và manifest | Chờ kiểm chứng | Planner, bounded array units, retry/resume/checkpoint and atomic output validation; synthetic smoke passed. No UIT Slurm run. [Evidence](../../research/solana/pipeline/evidence/m2-05/README.md) | [Open](https://app.notion.com/p/41696678cf8c816fb4c9d4b14cd370b5) |
| M2-01 | Thu thập tầng A: epoch đầy đủ quanh mốc giao thức | Chờ kiểm chứng | CAR sidecar/header/range and slot-index preflight passed for 6/6 draft epochs; no CAR body or Tier-A Parquet collected. [Evidence](../../research/solana/pipeline/evidence/m2-01/README.md) | [Open](https://app.notion.com/p/41696678cf8c81a1b6aafe6454935450) |
| M2-02 | Thu thập tầng B: 10% slot theo cụm 64 slot | Chờ kiểm chứng | Seeded 40-epoch plan; source preflight 40/40; 1,728,000 sample slots plus 2,955,840 boundary-buffer slots; no Parquet collected. [Evidence](../../research/solana/pipeline/evidence/m2-02/README.md) | [Open](https://app.notion.com/p/41696678cf8c81aeb2ebdce5f3776a61) |
| M2-04 | Xác minh trạng thái BAM và loại client từng validator | Chưa làm | No validator–epoch BAM/client history with source-backed adoption labels yet. | [Open](https://app.notion.com/p/41696678cf8c812fac3be69497bfa096) |
| M2-06 | QC dữ liệu thu thập theo epoch/slot_range | Chưa làm | Final QC awaits collected and approved Tier-A/Tier-B Parquet. | [Open](https://app.notion.com/p/41696678cf8c81e3a73be6e439366d52) |

## M2-02 measured plan snapshot

- Eligible frame: 349 complete epochs (736–1084), with epoch 1085 excluded as incomplete.
- Sampling seed: `20261113`; 10 epochs selected from each of four chronological quartiles.
- Cluster rate: exactly 10% within selected epochs. Realized coverage across the full eligible frame: 1.1461%.
- J1 compilation: 73,185 non-overlapping 64-slot windows, 625 units, maximum 10,000 slots and 128 ranges per unit.
- Old Faithful source preflight: 40/40 passed; CAR body downloads 0; Parquet files 0; Slurm submissions 0.

## Open gates

S-01 has not established validator-level BAM adoption dates or approved treatment windows, so the time quartiles are only a draft sampling stratum. S-05 has not verified UIT SSH/VPN, quota, Slurm, storage or GPU/MIG. The M2 source plans and synthetic tests do not establish collected research data. Keep the milestone **Đang làm** until those gates and the actual deliverables are addressed.
