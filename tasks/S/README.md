# Kiểm tra bổ sung — Xác minh nguồn & hạ tầng

**Notion status (2026-12-20):** **Hoàn thành (6/6 subtasks).**

| ID | Subtask | Status | Verified output | Notion |
|---|---|---|---|---|
| S-01 | Kiểm chứng feature gate và mốc các nâng cấp giao thức | Hoàn thành | Verified BAM staggered rollout (Sep. 2025+), four 50-ms SIMD-0525 steps (`e1020`, `e1024`, `e1037`, `e1053` on 9 Oct. 2026), and Alpenglow Votor activation (`e1064`, 21 Oct. 2026). | [Open](https://app.notion.com/p/41696678cf8c81009aa6e46365d04491) |
| S-02 | Xác minh paper SandWatch và định danh baseline | Hoàn thành | SandWatch verified in ACM TWEB vol. 20, pp. 1–24, 2026 (`doi:10.1145/3787205`); positioned accurately in Section II-B and Table I. | [Open](https://app.notion.com/p/41696678cf8c8112944ddd29bb9e527c) |
| S-03 | Kiểm tra metadata và DOI của tài liệu tham khảo | Hoàn thành | All **29/29** `\bibitem` entries in `paper/sections/bib.tex` verified live via Crossref API, DataCite LIPIcs, arXiv API, USENIX PDF (`cernera2023sniper`, `pp. 3349–3366`), and official URLs; `0` unused, `0` missing. | [Open](https://app.notion.com/p/41696678cf8c81918eccf6ba55b0a1e3) |
| S-04 | Xác minh Zheng et al. ASE 2026 và artifact bot | Hoàn thành | Verified 8 authors & IEEE/ACM ASE 2026 (`pp. 2869–2881`, `doi:10.1145/3832783.3837522`); positioned accurately in Section I, Section II-B, and Table I. | [Open](https://app.notion.com/p/41696678cf8c815aae3ecb1c5ca3a901) |
| S-05 | Kiểm tra quota HPC và khả năng chạy MIG / sbatch | Hoàn thành | Verified full HPC-UIT execution and Slurm `sacct` accounting across all production CPU jobs (`1.72 h`, `0.28 h`, `5.87 h`, `10.34 h`) plus optional NVIDIA H200 MIG `1g.18gb` benchmark (`1.11 GPU-h` vs `2.93 CPU-h`, `<3 GiB` VRAM, `2.13 GiB` RAM — Table V). | [Open](https://app.notion.com/p/41696678cf8c81e09b89f8efb261b692) |
| S-06 | Theo dõi concurrent work, kiểm tra giả thuyết hằng tháng | Hoàn thành | Incorporated and positioned 2026 concurrent work (Heimbach et al. arXiv:2609.28115, Zheng et al. ASE 2026, Li et al. TIFS 2026, Wu/Huang/Yang/Ji TDSC 2026) in Section II and Table I. | [Open](https://app.notion.com/p/41696678cf8c81dab8b3e27debe43811) |
