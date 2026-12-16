# RQ2 Confirmatory Fetch Progress Log (Read-Only)

Source: HPC-UIT (`dungtrt@hpc.uit.edu.vn`), `/datastore/dungtrt/solanamev_rq2c/logs/units.csv` (no header; columns `task, job, start, end, exit`) and `bash -lc "squeue -u dungtrt"` (read-only). Target: 10,000 clusters (`2,000` pre + `8,000` post).

| Timestamp (UTC) | Total rows | Unique OK (`exit=0`) | Errors (`exit!=0`) | 6h rate (OK/hr; all/hr) | `solmev_*` jobs (`squeue`) |
|---|---:|---:|---:|---|---|
| 2026-12-14 08:30 UTC | 2,921 | 2,345 | 576 (`exit=2`, retry) | 128.2 OK/hr (769/6h); 145.7 all/hr (874/6h) | `392751`, `392752`, `392753` (`solmev_rq2c`, `RUNNING`, 22:11:05, `h200node01`); `396780` (`solmev_rq2next`, `PENDING`, `Dependency`) |
