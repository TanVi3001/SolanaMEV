# M2 — Thu thập dữ liệu lịch sử

**Notion status snapshot (2026-11-13):** Đang làm. M2-02 local evidence was refreshed on 2026-11-14; Notion task status remains Chờ kiểm chứng.

This page mirrors the M2 task order in Notion. “Chờ kiểm chứng” means a local artifact exists but a research or infrastructure gate is still open; it is not a completion claim.

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|
| M2-03 | Lấy leader schedule mỗi epoch | Chờ kiểm chứng | Source/export pilot for epochs 1037, 1053, 1064; 1,296,000 schedule rows. External provider sample: 849/849 producer identities match; e1064 provider block total is 590 below Old Faithful slot-index count. Epochs 1020/1024 and final window selection remain unresolved. [Evidence](../../research/solana/pipeline/evidence/m2-03/README.md) | [Open](https://app.notion.com/p/41696678cf8c81ebb0ebdf35235b094f) |
| M2-05 | J1 job array, checkpoint và manifest | Chờ kiểm chứng | Planner, bounded array units, retry/resume/checkpoint and atomic output validation; synthetic smoke passed. No UIT Slurm run. [Evidence](../../research/solana/pipeline/evidence/m2-05/README.md) | [Open](https://app.notion.com/p/41696678cf8c816fb4c9d4b14cd370b5) |
| M2-01 | Thu thập tầng A: epoch đầy đủ quanh mốc giao thức | Chờ kiểm chứng | CAR sidecar/header/range and slot-index preflight passed for 6/6 draft epochs; no CAR body or Tier-A Parquet collected. [Evidence](../../research/solana/pipeline/evidence/m2-01/README.md) | [Open](https://app.notion.com/p/41696678cf8c81a1b6aafe6454935450) |
| M2-02 | Thu thập tầng B: 10% slot theo cụm 64 slot | Chờ kiểm chứng | Seeded 40-epoch plan; source preflight 40/40; local pilot covers 4 sample clusters + 8 buffers, 768 slots, 12 ranges / 60 Parquet; audit PASS and RPC spot-check 4/4. Full 40-epoch dataset remains absent; S-01/S-05 open. [Evidence](../../research/solana/pipeline/evidence/m2-02/README.md) | [Open](https://app.notion.com/p/41696678cf8c81aeb2ebdce5f3776a61) |
| M2-04 | Xác minh trạng thái BAM và loại client từng validator | Chờ kiểm chứng | Giữ kết quả panel hiện tại 699 accounts (32,39% status coverage); mở rộng finalized ValidatorHistory program panel lên 3.711 accounts, 349 epochs, 28,55% coverage. E854 vẫn 0/3.711 observed; 236.971 ô chồng lắp khớp status/client; không có cohort DiD đủ điều kiện. [Evidence](../../research/solana/pipeline/evidence/m2-04/README.md) | [Open](https://app.notion.com/p/41696678cf8c812fac3be69497bfa096) |
| M2-06 | QC dữ liệu thu thập theo epoch/slot_range | Chờ kiểm chứng | Latest QC verifies the 256-slot M2-01 slice and 12 M2-02 pilot ranges / 60 Parquet alongside the M1 baseline, leader artifacts, and BAM panels. Full Tier-A/B samples and Dune export remain absent. [Evidence](../../research/solana/pipeline/evidence/m2-06/README.md) | [Open](https://app.notion.com/p/41696678cf8c81e3a73be6e439366d52) |

## M2-02 measured plan snapshot

- Eligible frame: 349 complete epochs (736–1084), with epoch 1085 excluded as incomplete.
- Sampling seed: `20261113`; 10 epochs selected from each of four chronological quartiles.
- Cluster rate: exactly 10% within selected epochs. Realized coverage across the full eligible frame: 1.1461%.
- J1 compilation: 73,185 non-overlapping 64-slot windows, 625 units, maximum 10,000 slots and 128 ranges per unit.
- Old Faithful source preflight: 40/40 passed; no whole-CAR download; the bounded local pilot processed 768 slot positions into 60 Parquet files; Slurm submissions 0. The full 40-epoch collection is not run.

## Open gates

S-01 has not established validator-level BAM adoption dates or approved treatment windows, so the time quartiles are only a draft sampling stratum. S-05 has not verified UIT SSH/VPN, quota, Slurm, storage or GPU/MIG. M2-04 history is incomplete and cannot provide valid M4 cohorts. M2-06's latest QC includes the bounded M2-01/02 pilots, but full Tier-A/Tier-B coverage and a Dune result are absent. Keep the milestone **Đang làm** until those gates and the actual deliverables are addressed.
